# Installed add-on lifecycle harness

This harness installs the built AnkiMCP archive into a disposable Anki profile
and exercises the real Anki/Qt lifecycle headlessly. It exists so the P2
installed-archive and real-Anki lifecycle acceptance (T2.4/T2.5) has a
repeatable, machine-checkable proof instead of depending on an operator host.

## What it proves

- The `.ankiaddon` archive built from `src/ankimcp` can be unpacked into
  `addons21` and loaded by a real Anki profile.
- The add-on's `profile_did_open` hook ran: the process log contains the
  `MCP server started on 127.0.0.1:4473` marker.
- The HTTP server listens on `127.0.0.1:4473` only; a wildcard bind fails the
  check.
- `POST /mcp` answers the canonical MCP-over-HTTP flow (initialize,
  initialized, tools/list, tools/call), and `list_decks` returns the decks the
  harness created.
- The legacy surfaces still answer: `GET /health`, `GET /sse` endpoint
  negotiation, `POST /messages` for that SSE session, and `POST /mcp`.
- The negative control: the identical readiness probe fails when no add-on is
  present in `addons21`, while Anki itself stays up.
- The negative control is isolated from the positive run: the harness owns its
  Xvfb display, waits on Anki's own PID (not the `xvfb-run` wrapper), and polls
  the per-user single-instance socket (`anki<sha1(login)>`, independent of
  `ANKI_BASE`) until it is released. A leftover instance is reported as
  exactly that, never as an Anki startup failure.

Profile and deck setup goes through Anki's own APIs only
(`aqt.profiles.ProfileManager` and `anki.collection.Collection`). The harness
never writes collection SQLite directly.

## What it does not prove

- Only `ubuntu-latest` x86_64 with the GitHub Actions runner image is covered.
  No macOS, Windows or native-add-on claim is made.
- No AnkiWeb account, sync, credential or real user collection is used.
- No product behaviour beyond loading the current Python add-on archive and
  serving the existing HTTP surfaces is claimed.
- It does not regenerate the legacy fixtures or change the permission matrix.

## Files

- `tests/lifecycle/anki_lifecycle.py` — reusable helpers: profile/deck
  provisioning, archive install, private Xvfb plus tracked Anki process
  spawn/stop, and the readiness, loopback, MCP and legacy-surface assertions.
- `tests/lifecycle/run_lifecycle.py` — CLI used by the workflow for the
  positive run and the negative control.
- `.github/workflows/anki-lifecycle.yml` — the CI venue. It installs the
  distro GL/EGL and XCB packages plus Xvfb, syncs the existing
  `requirements-dev.lock` through Rye, builds and hashes the archive, uploads
  the archive and digest, then runs both harness modes.

## Run locally

The harness needs the same system packages the workflow installs
(`.github/workflows/anki-lifecycle.yml` is the source of truth for this list;
the last three XCB/xkb packages are Qt 6 `libqxcb.so` link-time dependencies
that the named packages do not pull in):

```sh
sudo apt-get install -y --no-install-recommends \
  libegl1 libgl1 libxcb-cursor0 libxcb-icccm4 libxcb-image0 \
  libxcb-keysyms1 libxcb-render-util0 libxcb-shape0 libxcb-xkb1 \
  libxkbcommon-x11-0 xvfb xauth
```

Then, from the repository root:

```sh
rye sync
.venv/bin/python package_for_ankiweb.py \
  --source src/ankimcp --output /tmp/ankimcp.ankiaddon
ANKI_BIN="$PWD/.venv/bin/anki" .venv/bin/python tests/lifecycle/run_lifecycle.py \
  --archive /tmp/ankimcp.ankiaddon \
  --base "$(mktemp -d)/anki-base" \
  --expect-addon
```

The negative control uses the same command with `--expect-no-addon` and no
`--archive`. Both modes leave their Anki process log next to the disposable
base unless `--log` names another path.

Anki's single-instance key is per user, not per base: stop any other Anki
instance running as the same user first (the harness refuses to attach to it),
and give each run its own disposable base.
