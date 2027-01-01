# Legacy AnkiMCP fixtures (P1 compatibility baseline)

These fixtures capture how the current Python addon behaves at
`1817ee5a8e93d852dcd3b1d9f2266862e856cf71` (repository `main`). They exist so a
changed tool name, default, schema, error envelope, transport frame or packaged
metadata fails `tests/contract/test_legacy_fixtures.py` instead of breaking
legacy clients silently.

## Provenance

- Generated from the in-process `SimpleHTTPServer` with `MockAnkiInterface`
  on an ephemeral loopback port; each case gets a fresh mock so captures are
  order-independent.
- `tools.json` is `get_tool_schemas()` in declaration order.
- `http_transport.json` covers `POST /mcp` envelopes (success, tool-level
  errors, JSON-RPC errors, ids, missing/null distinctions) and `GET /health`.
- `sse_transport.json` covers `GET /sse` endpoint negotiation,
  `POST /messages?session_id=...`, per-message 202 responses and the SSE
  message frames. The volatile session UUID is normalized to
  `{session_id}`; everything else is literal.
- `manifest.json` captures `src/ankimcp/manifest.json`, `src/ankimcp/config.json`,
  the `meta.json` template written by `install_addon.sh`, and the archive
  policy constants used by `package_for_ankiweb.py`.
- Regeneration is intentionally manual. Re-run the capture only after a
  reviewed behavior change, and review the fixture diff as product evidence.

## Harness completion

`MockAnkiInterface` did not implement `list_note_types`, `delete_deck` or
`update_deck`; without them those three tools fell through to `AnkiInterface`
methods that require a real `col`. The mock now mirrors the interface's return
shapes for those three methods so all fifteen tools can be replayed. This is a
test-harness completion, not a product change; the captured shapes match
`src/ankimcp/anki_interface.py`.

## Findings that need a live profile

`live_profile_findings.json` lists every behavior this replay cannot prove
(real collection reads, real search semantics, live permission outcomes,
installed-addon lifecycle, Anki manifest acceptance, packaging/AnkiWeb install)
with the missing evidence. None of those is asserted as green by the fixtures.

## Intentional manifest-author re-pin (T1.3 / ANKIMCP-9)

The captured manifest author is now `shivros` instead of the historical
`Matthew White`. COD-509 ruling 7 requires the manifest author to be
`Shiv` or `shivros`; T1.3 applied that correction to
`src/ankimcp/manifest.json`, and this fixture is re-pinned in the same commit so
it keeps pinning the manifest that actually ships. The homepage remains
`https://ankimcp.com` because COD-509 does not change it in this task (the
ankimcp.com / ankimcp.ai migration belongs to the unrelated fork). This is an
intentional reviewed re-pin, not regeneration to mask a behavior change.
