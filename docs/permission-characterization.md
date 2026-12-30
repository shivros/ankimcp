# AnkiMCP permission characterization (P1 baseline)

Status: characterization of the CURRENT Python addon at `1817ee5a8e93d852dcd3b1d9f2266862e856cf71`.
This document records observed behavior; it does not change policy. Corrections are
reserved to an owner-reviewed security contract (design.md:115, spec.md:105) and are
not part of this ticket.

## Method and limits

- The product interface `AnkiInterface` was driven through the real `ToolExecutor`
  dispatch with a deterministic fake collection that implements only the collection
  surface the interface touches today (`tests/fakes.py`).
- Enforcement is therefore characterized at the exact Python code path level. It is
  not live Anki proof: real note/card objects, protected-deck subtree behavior,
  collection-level failures and Qt lifecycle were not exercised. See
  `tests/fixtures/legacy/live_profile_findings.json`.
- "Enforced" means the documented layered checks run on the path and denial was
  observed. "Partially enforced" means only some layers run. "Absent" means no
  permission check runs before the collection operation.
- The observed most-restrictive outcome is the first failing check in the order the
  code evaluates them; order varies by path.

## Path matrix

| Path (tool / helper) | Checks actually invoked | Status | Observed most-restrictive outcome |
| --- | --- | --- | --- |
| `get_permissions` | none (returns configured policy summary) | Not gated (diagnostic) | Works with global read/write/delete all false; returns the configured values. |
| `list_decks` | deck READ per deck: global read, deck allow/deny; `filter_decks` drops denied decks | Enforced (read filter) | `global.read=false` => `[]`; allowlist => only allowed deck; denylist => denied deck omitted. Protected decks remain readable. |
| `get_deck_info` | deck READ: global read, deck allow/deny | Enforced | `Global read permission denied` or `not in the allowlist` / `in the denylist`. Protected decks remain readable. |
| `search_notes` | none | Absent | Returns notes from decks excluded by global read, allowlist or denylist. No tag/deck post-filter. |
| `get_note` | none | Absent | Returns a note from any deck regardless of read policy. |
| `get_cards_for_note` | none | Absent | Returns cards (including `deck_name`) for a note in any deck, including denied decks. |
| `get_review_stats` | none; optional `deck_name` is looked up without a READ check | Absent | `get_review_stats(deck_name="Default")` returns counts for a deck denied by allowlist/global read. |
| `list_note_types` | none; `allowed_types` is not applied to listing | Absent (metadata) | Lists `Cloze` even when `allowed_types=["Basic"]`. |
| `create_deck` | deck CREATE => global WRITE, protected decks, deck allow/deny | Enforced | `Global write permission denied`; `protected from modifications`; `not in the allowlist`. |
| `create_note_type` | none in `AnkiInterface` | Absent | Succeeds with `note_type_permissions.allow_create=false` and even with global write false. `PermissionManager.check_note_type_permission` exists and the test mock calls it, but the product path never does. |
| `create_note` | deck WRITE (global, protected, allow/deny), tag WRITE for provided tags, note-type READ + `allowed_types` | Enforced | Denial order: global write => protected/allowlist => tag => note type. |
| `update_note` | tag WRITE on current tags and on new tags only | Partially enforced | Field/tag update succeeds with `global.write=false` and in a protected/denied deck; protected/readonly tags still deny. |
| `delete_note` | tag DELETE on current tags; deck DELETE per card (global delete, protected, allow/deny) | Enforced | `Global delete permission denied` via the per-card deck check; protected/readonly tags deny. |
| `delete_deck` | deck DELETE: global delete, protected, allow/deny | Enforced | `Global delete permission denied`; protected decks deny; allowlist mismatch denies. |
| `update_deck` | deck WRITE on current name and on the new name when renaming | Enforced | Denied by global write, protected deck, or allow/deny on either name. |
| `PermissionManager.filter_notes` | READ tag check | Not a gate | Defined but unused by every current path; even if called, READ never raises for protected/readonly tags, so it returns input unchanged. |
| `PermissionManager.check_tag_permission(..., READ)` | protected/readonly only block WRITE and DELETE | By design | READ of protected/readonly-tagged notes is allowed. |

## Mismatches against current docs (recorded, not corrected)

1. `PERMISSIONS.md` "Permission Precedence" says global permissions gate operations.
   In the product path, `search_notes`, `get_note`, `get_cards_for_note`,
   `get_review_stats`, `list_note_types`, `update_note` and `create_note_type` do not
   consult the global layer at all.
2. `PERMISSIONS.md` documents note-type permissions as controlling note-type creation.
   `AnkiInterface.create_note_type` performs no permission check; enforcement exists
   only in `PermissionManager` and the test mock.
3. `PERMISSIONS.md` says protected decks cannot be modified. Deck operations and
   `create_note` enforce this, but `update_note` of an existing note in a protected
   deck succeeds because the deck is never re-checked.
4. Deck allow/deny and global read do not filter note-level reads today. A future
   paginated search must filter before totals (spec requirement); the legacy
   `search_notes` behavior is captured as-is and must not be silently changed.
5. `update_note` writes fields with `global.write=false`; this is the largest
   observed write-layer gap.
6. `filter_notes` is dead code; tag READ checks are a no-op by design and cannot serve
   as a read filter.

These mismatches are pinned by `tests/test_permissions_characterization.py`; any
behavior change fails those tests so the owner can review it together with this
document. Do not "fix" the tests without the owner-reviewed security contract.
