"""Characterization tests for current permission enforcement.

Every test pins what the CURRENT Python addon does; it does not endorse the
behavior and must not change policy. The companion document
docs/permission-characterization.md records the same observations, including
mismatches against PERMISSIONS.md, for the owner-reviewed security contract
required before any correction (design.md:115, spec.md:105).
"""

from __future__ import annotations

from typing import Any, Dict, Optional

import pytest

from ankimcp.anki_interface import AnkiInterface
from ankimcp.permissions import PermissionAction, PermissionManager
from ankimcp.tools import ToolExecutor
from tests.fakes import make_collection


def make_anki(config: Optional[Dict[str, Any]] = None) -> AnkiInterface:
    return AnkiInterface(collection=make_collection(), permission_config=config)


def perms(**overrides: Any) -> Dict[str, Any]:
    base: Dict[str, Any] = {
        "global": {"read": True, "write": True, "delete": True},
        "mode": "denylist",
        "deck_permissions": {"allowlist": [], "denylist": []},
        "protected_decks": [],
        "tag_restrictions": {"protected_tags": [], "readonly_tags": []},
        "note_type_permissions": {
            "allow_create": True,
            "allow_modify": False,
            "allowed_types": [],
        },
    }
    base.update(overrides)
    return {"permissions": base}


async def call(anki: AnkiInterface, name: str, arguments: Dict[str, Any]) -> str:
    results = await ToolExecutor(anki).execute(name, arguments)
    assert len(results) == 1
    return results[0].text


@pytest.mark.asyncio
async def test_permissive_baseline_reads() -> None:
    anki = make_anki()
    decks = await call(anki, "list_decks", {})
    assert "Default" in decks and "Spanish" in decks
    assert "Hello" in await call(anki, "search_notes", {"query": "spanish"})
    assert "Hola" in await call(anki, "get_note", {"note_id": 1})
    assert "Spanish" in await call(anki, "get_cards_for_note", {"note_id": 1})
    assert "'total_cards': 3" in await call(anki, "get_review_stats", {})
    assert "Basic" in await call(anki, "list_note_types", {})


@pytest.mark.asyncio
async def test_global_read_denial_reaches_only_deck_aware_paths() -> None:
    anki = make_anki(
        perms(**{"global": {"read": False, "write": True, "delete": True}})
    )
    assert "Error:" not in await call(anki, "get_permissions", {})
    assert await call(anki, "list_decks", {}) == "[]"
    assert "Global read permission denied" in await call(
        anki, "get_deck_info", {"deck_name": "Spanish"}
    )
    # These read paths perform no read-permission check today.
    assert "Hello" in await call(anki, "search_notes", {"query": "x"})
    assert "Hola" in await call(anki, "get_note", {"note_id": 1})
    assert "Spanish" in await call(anki, "get_cards_for_note", {"note_id": 1})
    assert "'total_cards': 3" in await call(anki, "get_review_stats", {})


@pytest.mark.asyncio
async def test_allowlist_filters_deck_listing_but_not_note_reads() -> None:
    anki = make_anki(
        perms(
            mode="allowlist",
            deck_permissions={"allowlist": ["Spanish"], "denylist": []},
        )
    )
    decks = await call(anki, "list_decks", {})
    assert "Spanish" in decks
    assert "Default" not in decks
    assert "not in the allowlist" in await call(
        anki, "get_deck_info", {"deck_name": "Default"}
    )
    # Note-level reads do not apply the deck allowlist.
    assert "Secreto" in await call(anki, "search_notes", {"query": "secret"})
    assert "Secreto" in await call(anki, "get_note", {"note_id": 2})
    assert "Default" in await call(anki, "get_cards_for_note", {"note_id": 2})
    assert "'deck_name': 'Default'" in await call(
        anki, "get_review_stats", {"deck_name": "Default"}
    )


@pytest.mark.asyncio
async def test_global_write_denial_skips_update_note_and_note_type_creation() -> None:
    anki = make_anki(
        perms(**{"global": {"read": True, "write": False, "delete": True}})
    )
    assert "Global write permission denied" in await call(
        anki, "create_deck", {"deck_name": "New"}
    )
    assert "Global write permission denied" in await call(
        anki,
        "create_note",
        {
            "model_name": "Basic",
            "fields": {"Front": "a", "Back": "b"},
            "deck_name": "Spanish",
        },
    )
    assert "Global write permission denied" in await call(
        anki, "update_deck", {"deck_name": "Spanish", "description": "x"}
    )
    # Characterized gap: update_note only checks tags, not the deck/global write layer.
    updated = await call(
        anki, "update_note", {"note_id": 1, "fields": {"Back": "Hola!"}}
    )
    assert "Hola!" in updated and "Error:" not in updated
    # Characterized gap: AnkiInterface.create_note_type has no permission check.
    created = await call(
        anki,
        "create_note_type",
        {
            "name": "Custom",
            "fields": ["Q", "A"],
            "templates": [{"name": "Card 1", "qfmt": "{{Q}}", "afmt": "{{A}}"}],
        },
    )
    assert "'created': True" in created


@pytest.mark.asyncio
async def test_protected_deck_blocks_mutations_but_not_note_updates() -> None:
    anki = make_anki(perms(protected_decks=["Default"]))
    assert "Default" in await call(anki, "get_deck_info", {"deck_name": "Default"})
    assert "protected" in await call(anki, "create_deck", {"deck_name": "Default"})
    assert "protected" in await call(
        anki,
        "create_note",
        {
            "model_name": "Basic",
            "fields": {"Front": "a", "Back": "b"},
            "deck_name": "Default",
        },
    )
    assert "protected" in await call(
        anki, "update_deck", {"deck_name": "Default", "description": "x"}
    )
    assert "protected" in await call(anki, "delete_deck", {"deck_name": "Default"})
    # Characterized gap: note updates do not re-check the owning deck.
    updated = await call(
        anki, "update_note", {"note_id": 2, "fields": {"Back": "Leak"}}
    )
    assert "Leak" in updated and "Error:" not in updated


@pytest.mark.asyncio
async def test_tag_restrictions_block_writes_and_deletes_but_not_reads() -> None:
    anki = make_anki(
        perms(
            tag_restrictions={
                "protected_tags": ["exam"],
                "readonly_tags": ["archive"],
            }
        )
    )
    assert "protected tags" in await call(
        anki,
        "create_note",
        {
            "model_name": "Basic",
            "fields": {"Front": "a", "Back": "b"},
            "deck_name": "Spanish",
            "tags": ["exam"],
        },
    )
    assert "readonly tags" in await call(
        anki,
        "create_note",
        {
            "model_name": "Basic",
            "fields": {"Front": "a", "Back": "b"},
            "deck_name": "Spanish",
            "tags": ["archive"],
        },
    )
    assert "protected tags" in await call(
        anki, "update_note", {"note_id": 3, "tags": ["exam"]}
    )
    assert "protected tags" in await call(
        anki, "update_note", {"note_id": 1, "tags": ["spanish", "exam"]}
    )
    assert "protected tags" in await call(anki, "delete_note", {"note_id": 3})
    # Reads of protected-tagged notes remain allowed and unfiltered.
    assert "Diary" in await call(anki, "search_notes", {"query": "exam"})
    assert "Diary" in await call(anki, "get_note", {"note_id": 3})


@pytest.mark.asyncio
async def test_note_type_rules_apply_to_note_creation_not_type_creation() -> None:
    anki = make_anki(
        perms(
            note_type_permissions={
                "allow_create": False,
                "allow_modify": False,
                "allowed_types": ["Basic"],
            }
        )
    )
    # Characterized gap: create_note_type bypasses allow_create entirely in
    # AnkiInterface (the enforcement exists only in the test mock / manager).
    created = await call(
        anki,
        "create_note_type",
        {"name": "Custom", "fields": ["Q", "A"], "templates": []},
    )
    assert "'created': True" in created
    assert "not in the allowed types list" in await call(
        anki,
        "create_note",
        {"model_name": "Cloze", "fields": {"Text": "x"}, "deck_name": "Spanish"},
    )
    assert "Error:" not in await call(
        anki,
        "create_note",
        {
            "model_name": "Basic",
            "fields": {"Front": "a", "Back": "b"},
            "deck_name": "Spanish",
        },
    )
    # list_note_types does not apply allowed_types.
    assert "Cloze" in await call(anki, "list_note_types", {})


@pytest.mark.asyncio
async def test_denylist_mode_filters_deck_paths_but_not_note_reads() -> None:
    anki = make_anki(
        perms(deck_permissions={"allowlist": [], "denylist": ["Personal::*"]})
    )
    decks = await call(anki, "list_decks", {})
    assert "Spanish" in decks and "Personal::Private" not in decks
    assert "denylist" in await call(
        anki, "get_deck_info", {"deck_name": "Personal::Private"}
    )
    assert "denylist" in await call(anki, "create_deck", {"deck_name": "Personal::New"})
    assert "Diario" in await call(anki, "search_notes", {"query": "diary"})
    assert "Diario" in await call(anki, "get_note", {"note_id": 3})


@pytest.mark.asyncio
async def test_update_deck_checks_the_rename_target_and_delete_note_checks_card_decks() -> (
    None
):
    allowlisted = make_anki(
        perms(
            mode="allowlist",
            deck_permissions={"allowlist": ["Spanish"], "denylist": []},
        )
    )
    assert "not in the allowlist" in await call(
        allowlisted,
        "update_deck",
        {"deck_name": "Spanish", "new_name": "Personal::New"},
    )
    protected = make_anki(perms(protected_decks=["Spanish"]))
    assert "protected" in await call(protected, "delete_note", {"note_id": 1})


@pytest.mark.asyncio
async def test_global_delete_denial_covers_note_and_deck_deletion() -> None:
    anki = make_anki(
        perms(**{"global": {"read": True, "write": True, "delete": False}})
    )
    assert "Global delete permission denied" in await call(
        anki, "delete_note", {"note_id": 1}
    )
    assert "Global delete permission denied" in await call(
        anki, "delete_deck", {"deck_name": "Spanish"}
    )


def test_read_tag_checks_never_deny_and_filter_notes_is_unused() -> None:
    manager = PermissionManager(
        perms(
            tag_restrictions={
                "protected_tags": ["exam"],
                "readonly_tags": ["archive"],
            }
        )
    )
    # READ never raises for protected/readonly tags, so filter_notes is a no-op.
    manager.check_tag_permission(["exam", "archive"], PermissionAction.READ)
    notes = [
        {"id": 1, "tags": ["exam"]},
        {"id": 2, "tags": ["archive"]},
        {"id": 3, "tags": ["normal"]},
    ]
    assert manager.filter_notes(notes) == notes
    assert "filter_notes" not in AnkiInterface.search_notes.__code__.co_names


@pytest.mark.asyncio
async def test_most_restrictive_order_first_failure_wins() -> None:
    anki = make_anki(
        perms(
            **{"global": {"read": True, "write": False, "delete": False}},
            mode="allowlist",
            deck_permissions={"allowlist": ["Spanish"], "denylist": []},
            protected_decks=["Default"],
            tag_restrictions={"protected_tags": ["exam"], "readonly_tags": []},
        )
    )
    # Global write is evaluated before deck allowlist/protection.
    assert "Global write permission denied" in await call(
        anki,
        "create_note",
        {
            "model_name": "Basic",
            "fields": {"Front": "a", "Back": "b"},
            "deck_name": "Default",
        },
    )
    # With write allowed, the deck allowlist fires before the tag check.
    write_ok = make_anki(
        perms(
            mode="allowlist",
            deck_permissions={"allowlist": ["Spanish"], "denylist": []},
            tag_restrictions={"protected_tags": ["exam"], "readonly_tags": []},
        )
    )
    assert "not in the allowlist" in await call(
        write_ok,
        "create_note",
        {
            "model_name": "Basic",
            "fields": {"Front": "a", "Back": "b"},
            "deck_name": "Default",
            "tags": ["exam"],
        },
    )
    assert "protected tags" in await call(
        write_ok,
        "create_note",
        {
            "model_name": "Basic",
            "fields": {"Front": "a", "Back": "b"},
            "deck_name": "Spanish",
            "tags": ["exam"],
        },
    )
