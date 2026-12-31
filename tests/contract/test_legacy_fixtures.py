"""Replay captured legacy AnkiMCP behavior against the in-process server.

The fixtures under tests/fixtures/legacy/ are deterministic captures of the
current Python addon (tool inventory, HTTP JSON-RPC envelopes, SSE session
behavior and packaged metadata). A change in a tool name, default, schema,
error envelope or transport frame fails these tests so legacy clients cannot
be broken silently.

Behaviors that cannot be replayed without a live Anki profile are recorded in
tests/fixtures/legacy/live_profile_findings.json; no live behavior is asserted
from a mock.
"""

from __future__ import annotations

import copy
import json
from pathlib import Path
from typing import Any, Dict

import pytest

from ankimcp.tools import get_tool_schemas
from package_for_ankiweb import EXCLUDE_PARTS, EXCLUDE_SUFFIXES, load_manifest
from tests.contract.legacy_client import (
    collect_sse_events,
    get_json,
    normalize_endpoint,
    post_json,
    post_message,
    serve,
    sse_session,
)
from tests.test_utils import MockAnkiInterface

FIXTURE_DIR = Path(__file__).resolve().parents[1] / "fixtures" / "legacy"


def load_fixture(name: str) -> Dict[str, Any]:
    with (FIXTURE_DIR / name).open(encoding="utf-8") as handle:
        return json.load(handle)


def assert_tools_match(expected: Any, actual: Any) -> None:
    """Fail when the declared tool inventory differs from the capture."""
    if expected != actual:
        raise AssertionError("tool inventory mismatch against legacy fixture")


def assert_http_match(
    expected: Dict[str, Any], actual_status: int, actual_body: Any
) -> None:
    """Fail when an HTTP/JSON-RPC response differs from the capture."""
    if expected["status"] != actual_status or expected["body"] != actual_body:
        raise AssertionError(
            f"HTTP/envelope mismatch: expected {expected!r}, "
            f"got status={actual_status} body={actual_body!r}"
        )


def test_tools_manifest_matches_fixture() -> None:
    fixture = load_fixture("tools.json")
    actual = get_tool_schemas()
    assert_tools_match(fixture["tools"], actual)

    names = [tool["name"] for tool in actual]
    assert names == [
        "get_permissions",
        "list_decks",
        "get_deck_info",
        "search_notes",
        "get_note",
        "get_cards_for_note",
        "get_review_stats",
        "list_note_types",
        "create_deck",
        "create_note_type",
        "create_note",
        "update_note",
        "delete_note",
        "delete_deck",
        "update_deck",
    ]

    with serve(MockAnkiInterface()) as port:
        status, body = post_json(
            port, {"jsonrpc": "2.0", "id": "tools", "method": "tools/list"}
        )
    assert status == 200
    assert body["result"]["tools"] == fixture["tools"]


def test_manifest_and_installation_metadata_match_fixture() -> None:
    fixture = load_fixture("manifest.json")
    source = Path("src/ankimcp")
    assert load_manifest(source) == fixture["manifest"]
    with (source / "config.json").open(encoding="utf-8") as handle:
        assert json.load(handle) == fixture["config_defaults"]

    installation = fixture["installation"]
    assert sorted(EXCLUDE_PARTS) == sorted(installation["package_excludes_parts"])
    assert sorted(EXCLUDE_SUFFIXES) == sorted(installation["package_excludes_suffixes"])
    # Native extensions are deliberately kept by the packaging script.
    assert ".so" not in EXCLUDE_SUFFIXES
    assert ".dylib" not in EXCLUDE_SUFFIXES
    assert ".pyd" not in EXCLUDE_SUFFIXES

    install_script = Path("install_addon.sh").read_text(encoding="utf-8")
    meta = installation["meta_json_template"]
    assert f'"name": "{meta["name"]}"' in install_script
    assert f'"host": "{meta["config"]["host"]}"' in install_script
    assert f'"port": {meta["config"]["port"]}' in install_script


def test_http_transport_cases_replay() -> None:
    fixture = load_fixture("http_transport.json")
    for case in fixture["cases"]:
        request = case["request"]
        with serve(MockAnkiInterface()) as port:
            if request["path"] == "/health":
                status, body = get_json(port, request["path"])
            elif "raw_body" in request:
                status, body = post_json(port, request["raw_body"])
            else:
                status, body = post_json(port, request["body"])
        assert_http_match(case["expected"], status, body)


def test_http_tool_call_fixtures_cover_all_fifteen_tools() -> None:
    fixture = load_fixture("http_transport.json")
    called = set()
    for case in fixture["cases"]:
        request = case["request"]
        body = request.get("body")
        if isinstance(body, dict) and body.get("method") == "tools/call":
            name = body.get("params", {}).get("name")
            if name:
                called.add(name)
    declared = {tool["name"] for tool in load_fixture("tools.json")["tools"]}
    assert declared <= called


def test_sse_transport_cases_replay() -> None:
    fixture = load_fixture("sse_transport.json")
    with serve(MockAnkiInterface()) as port:
        status, body = get_json(port, "/health")
    assert status == fixture["health"]["status"]
    assert body == fixture["health"]["body"]

    valid = next(
        case for case in fixture["cases"] if case["id"] == "sse-initialize-and-ping"
    )
    with serve(MockAnkiInterface()) as port:
        with sse_session(port) as client:
            assert normalize_endpoint(client.endpoint_event) == (
                valid["endpoint_event_template"]
            )
            for message, expected_post in zip(
                valid["messages"], valid["expected_post_responses"]
            ):
                status, body = client.post(message)
                assert status == expected_post["status"]
                assert body == expected_post["body"]
            events = collect_sse_events(client, len(valid["expected_events"]))
    assert events == valid["expected_events"]

    invalid = next(
        case for case in fixture["cases"] if case["id"] == "sse-invalid-session"
    )
    with serve(MockAnkiInterface()) as port:
        status, body = post_message(port, invalid["session_id"], invalid["message"])
    expected = invalid["expected_post_response"]
    assert status == expected["status"]
    assert body == expected["body"]


def test_live_profile_findings_are_recorded() -> None:
    findings = load_fixture("live_profile_findings.json")["findings"]
    areas = {entry["area"] for entry in findings}
    assert {
        "real Anki collection reads",
        "real Anki search semantics",
        "real permission outcomes on a live collection",
        "installed addon lifecycle",
        "manifest acceptance by Anki",
        "packaging and AnkiWeb install",
    } <= areas
    for entry in findings:
        assert entry["missing_evidence"].strip()


def test_fixture_mutations_are_detected() -> None:
    """Regression sensitivity: a mutated name/default/envelope must fail."""
    tools = load_fixture("tools.json")["tools"]

    mutated_name = copy.deepcopy(tools)
    mutated_name[0]["name"] = "get_everything"
    with pytest.raises(AssertionError):
        assert_tools_match(tools, mutated_name)

    mutated_default = copy.deepcopy(tools)
    search = next(tool for tool in mutated_default if tool["name"] == "search_notes")
    assert search["inputSchema"]["properties"]["limit"]["default"] == 50
    search["inputSchema"]["properties"]["limit"]["default"] = 25
    with pytest.raises(AssertionError):
        assert_tools_match(tools, mutated_default)

    http_cases = load_fixture("http_transport.json")["cases"]
    parse_error = next(case for case in http_cases if case["id"] == "parse-error")
    mutated_envelope = copy.deepcopy(parse_error["expected"])
    mutated_envelope["body"]["error"]["code"] = -32603
    with pytest.raises(AssertionError):
        assert_http_match(
            mutated_envelope,
            parse_error["expected"]["status"],
            parse_error["expected"]["body"],
        )
