# AnkiMCP template qfmt/afmt observation (T1.4)

Status: no-reproduction record for ANKIMCP-10, executed 2026-12-31 against
worktree base `af80f18f95976cb7e6c56041e96de1354531e478` (current `main`).
This document records observed behavior only. It changes no policy, packaging or
runtime code, and it does not touch any file under `tests/fixtures/`.

Task: COD-509 T1.4 at `openspec/changes/ankimcp-v2-embedded-rust/tasks.md:19`
— reproduce the template qfmt/afmt observation against a real isolated Anki
profile, or record a no-reproduction result with the missing evidence.

## Outcome

- **No reproduction of dropped or altered qfmt/afmt values at the real Anki
  collection layer.** The product `AnkiInterface.create_note_type` was driven
  with explicit HTML, escaping, cloze and multiple-template inputs against a
  real, isolated `anki.collection.Collection` (Anki 25.02.7 Rust backend, not
  `MockAnkiInterface` or any fake collection). Every created model retained the
  exact requested template strings in-session and after close/reopen, and
  generated cards rendered from the requested templates.
- **A full aqt-profile reproduction was not possible on this host.** Each
  missing prerequisite is named with its probe command and literal output below.
- **One client-naming caveat was reproduced.** A requested note-type name of
  `Cloze` is disambiguated by Anki to `Cloze-<suffix>` because a stock `Cloze`
  model exists in a fresh collection. Reading back by the requested name returns
  the stock model's fields/templates, not the created model's. This is a lookup
  naming effect, not dropped input or a persistence failure; see the dedicated
  section below.

## Method

The observation used only supported Anki APIs through the product code path:
`AnkiInterface.create_note_type(name, fields, templates)`, which calls
`col.models.new`, `add_field`, `new_template`, `add_template` and `save`.

- Isolated profile directory: `/opt/data/tmp/ankimcp-t14-profile2`, created fresh
  for the run and deleted/recreated by the harness (never the user's Anki data
  directory, never the repository).
- Collection: real `anki.collection.Collection` at
  `/opt/data/tmp/ankimcp-t14-profile2/collection.anki2`.
- Cases: HTML markup, HTML escaping (`&amp;`, `&lt;`, `&quot;`), a cloze-token
  model, a requested model name colliding with the stock `Cloze` model, and two
  templates in one model.
- Read-back was performed by the **created model name returned by the API**, not
  the requested name, both in-session and after `close()` + reopen.
- Generated-card behavior was checked with the real backend via
  `note.cards()[0].question()` / `.answer()`.

## Host and tool versions

Commands and literal output:

```
$ uname -srmo
Linux 6.8.0-139-generic aarch64 GNU/Linux

$ /opt/data/tools/ankimcp-venv/bin/python -c "import sys,importlib.metadata as m;print('python',sys.version.split()[0]);print('anki',m.version('anki'));print('aqt',m.version('aqt'));print('PyQt6',m.version('PyQt6'))"
python 3.12.9
anki 25.02.7
aqt 25.02.7
PyQt6 6.9.1
```

`ANKIMCP-6` recorded Anki 25.02.7 buildhash `1b882285` for the same installed
packages. This run re-read the installed package versions above; it did not
re-probe the buildhash.

## Missing prerequisites for a full-profile reproduction

### 1. Qt/EGL shared libraries

```
$ /opt/data/tools/ankimcp-venv/bin/python -c 'import aqt; print("aqt import OK", aqt.__version__)'
Traceback (most recent call last):
  File "<string>", line 1, in <module>
  File "/opt/data/tools/ankimcp-venv/lib/python3.12/site-packages/aqt/__init__.py", line 63, in <module>
    from aqt import gui_hooks
  File "/opt/data/tools/ankimcp-venv/lib/python3.12/site-packages/aqt/gui_hooks.py", line 11, in <module>
    from _aqt.hooks import *
  File "/opt/data/tools/ankimcp-venv/lib/python3.12/site-packages/_aqt/hooks.py", line 18, in <module>
    from aqt.qt import QDialog, QEvent, QMenu, QModelIndex, QWidget, QMimeData
  File "/opt/data/tools/ankimcp-venv/lib/python3.12/site-packages/aqt/qt/__init__.py", line 22, in <module>
    from .qt6 import *
  File "/opt/data/tools/ankimcp-venv/lib/python3.12/site-packages/aqt/qt/qt6.py", line 15, in <module>
    from PyQt6.QtGui import *  # type: ignore[misc,assignment]
    ^^^^^^^^^^^^^^^^^^^^^^^^^
ImportError: libEGL.so.1: cannot open shared object file: No such file or directory
exit=1
```

The `anki` console script fails on the same import:

```
$ /opt/data/tools/ankimcp-venv/bin/anki --version
Traceback (most recent call last):
  File "/opt/data/tools/ankimcp-venv/bin/anki", line 4, in <module>
    from aqt import run
  ...
ImportError: libEGL.so.1: cannot open shared object file: No such file or directory
exit=1
```

The loader cache has no `libEGL.so` or `libGL.so`:

```
$ ldconfig -p 2>/dev/null | grep -E 'lib(EGL|GL)\.so' || echo 'libEGL.so/libGL.so: not found in ldconfig cache'
libEGL.so/libGL.so: not found in ldconfig cache
```

The PyQt6 platform plugins are present in the venv (`libqoffscreen.so`,
`libqxcb.so`, ...), but they cannot be used without the EGL/GL libraries.

### 2. Display server

```
$ env | grep -E '^(DISPLAY|WAYLAND_DISPLAY|QT_QPA_PLATFORM)=' || echo 'DISPLAY/WAYLAND_DISPLAY/QT_QPA_PLATFORM: unset'
DISPLAY/WAYLAND_DISPLAY/QT_QPA_PLATFORM: unset

$ command -v Xvfb || echo 'Xvfb: not found on PATH'
Xvfb: not found on PATH
$ pgrep -a Xvfb || echo 'Xvfb: no running process'
Xvfb: no running process
```

No display or virtual framebuffer is available, so an aqt/Qt profile cannot be
opened even if the EGL libraries were present.

### 3. Anki profile state

```
$ for d in "$HOME/.local/share/Anki2" "$HOME/Anki2" "$HOME/.anki2"; do if [ -e "$d" ]; then echo "EXISTS $d"; else echo "ABSENT $d"; fi; done
ABSENT /home/hermes/.hermes/home/.local/share/Anki2
ABSENT /home/hermes/.hermes/home/Anki2
ABSENT /home/hermes/.hermes/home/.anki2

$ find "$HOME" -maxdepth 6 -name prefs21.db -print 2>/dev/null | head -5; echo "(end)"
(end)
```

There is no existing Anki profile or `prefs21.db` in the hosted HOME. The
isolated collection created for this observation is a real backend collection,
but it is not a full aqt profile (no profile manager, no addon loader).

### 4. Host platform

The host is Linux `aarch64`. The v2 spec's proposed target matrix is Windows
x86_64, macOS x86_64/arm64 and Linux x86_64 (proposal, not a support claim).
This run makes no aarch64 or cross-platform acceptance claim for aqt/Qt or
packaged-addon behavior.

### 5. Installed addon lifecycle

No addon archive was installed and no addon loader ran: `import aqt` fails
before `mw`, `mw.addonManager`, `profile_did_open` or `profile_will_close` can
exist. This is the P1 inventory's `installed addon lifecycle` gap; the
collection-layer probe below exercises the model APIs, not the installed-addon
lifecycle.

## Collection-layer results

The harness ran the product `AnkiInterface.create_note_type` and read the model
back by the created name. All five created models round-tripped exactly:

| Requested note type | Created name | qfmt | afmt | Same session | After reopen |
| --- | --- | --- | --- | --- | --- |
| `T1.4 HTML basic` | `T1.4 HTML basic` | `{{Front}}<br><b>{{Back}}</b>` | `<div class="answer">{{FrontSide}}<hr id=answer>{{Back}}</div>` | exact | exact |
| `T1.4 Escaping` | `T1.4 Escaping` | `{{Front}} &amp; &lt;tag&gt; &quot;q&quot;` | `{{FrontSide}}<hr id=answer>{{Back}} &amp; {{Front}}` | exact | exact |
| `T1.4 Cloze Custom` | `T1.4 Cloze Custom` | `{{cloze:Text}}` | `{{cloze:Text}}<br>{{Extra}}` | exact | exact |
| `Cloze` | `Cloze-6ba31` | `{{cloze:Text}}` | `{{cloze:Text}}<br>{{Extra}}` | exact | exact |
| `T1.4 Multiple templates` | `T1.4 Multiple templates` | template 1 `{{Term}}`; template 2 `{{Definition}}<br>{{Example}}` | template 1 `{{FrontSide}}<hr id=answer>{{Definition}}<br>{{Example}}`; template 2 `{{FrontSide}}<hr id=answer>{{Term}}` | exact, ord 0/1 | exact, ord 0/1 |

The harness printed:

```
all exact after reopen: True
```

No mock object was used. The comparison was exact string equality on the
supported model read-back, including HTML entities and inner newlines.

Generated-card rendering from the real backend also used the requested HTML
template. The literal values were:

```
question() value: '<style>.card {\n    font-family: arial;\n    font-size: 20px;\n    text-align: center;\n    color: black;\n    background-color: white;\n}\n</style>front text<br><b>back text</b>'
answer() value: '<style>.card {\n    font-family: arial;\n    font-size: 20px;\n    text-align: center;\n    color: black;\n    background-color: white;\n}\n</style><div class="answer">front text<br><b>back text</b><hr id=answer>back text</div>'
```

## Client-naming observation

A fresh Anki collection already contains a stock note type named `Cloze`
(type 1: fields `Text` and `Back Extra`; qfmt `{{cloze:Text}}`; afmt
`{{cloze:Text}}<br>\n{{Back Extra}}`).

Calling the product path with a requested name of exactly `Cloze` succeeded, but
Anki disambiguated the created model to `Cloze-6ba31` (the random suffix varies;
an earlier run produced `Cloze-3134b`). The created model itself retained the
requested templates exactly.

The apparent failure mode appears only when a caller reads back with the
requested name instead of the created name:

- `col.models.by_name("Cloze-6ba31")` returned the created model with
  `{{cloze:Text}}<br>{{Extra}}`.
- `col.models.by_name("Cloze")` returned the stock model with
  `{{cloze:Text}}<br>\n{{Back Extra}}` and fields `Text`/`Back Extra`.

`AnkiInterface.create_note_type` correctly returns the created model name
(`Cloze-6ba31`), so a client using the response will read the created model. This
is a client-naming/read-back distinction, not evidence of dropped input or an
API persistence failure. It also explains how an observation made by requested
name could record different qfmt/afmt values than were submitted.

## Cross-reference to ANKIMCP-6 and the P1 inventory

- ANKIMCP-6 exploration findings, Plane comment
  `17caba1f-3fc7-4a1c-9849-f978c6d38926`, recorded the same host facts:
  Anki 25.02.7 (buildhash `1b882285`), aqt 25.02.7, PyQt6 6.9.1, no Anki2
  profile or `prefs21.db`, `import aqt` failing on missing `libEGL.so.1` /
  `libGL.so.1`, and no display/Xvfb.
- P1 inventory: `tests/fixtures/legacy/live_profile_findings.json` at PR #33
  head `bc369726b734054db7aa56e580c3c3c58c3b6138` (merged to `main` as squash
  commit `15115681a81714718516c0eb0b8d5092962690dc`). The corresponding entries
  are `installed addon lifecycle` (the `profile_did_open`/`profile_will_close`
  hooks, addon config loading via `mw.addonManager` and Anki's addon loader were
  not run) and `real Anki collection reads` (no live Anki/Qt profile was opened;
  fixture replay still uses `MockAnkiInterface`).

This collection-layer observation does not resolve the inventory's
`real Anki collection reads` entry for the fixture layer, because the fixtures
were not regenerated or validated here. It also does not resolve
`installed addon lifecycle`. Follow-up, outside this ticket: rerun the full
template case on an authorized Anki/Qt profile host when the prerequisites above
exist (Qt/EGL runtime, display or Xvfb, a disposable profile), and update the
inventory only under its own ticket.

## Reproduction command

The harness lived under `/opt/data/tmp/ankimcp-t14-repro2.py` and was invoked as:

```
TMPDIR=/opt/data/tmp /opt/data/tools/ankimcp-venv/bin/python /opt/data/tmp/ankimcp-t14-repro2.py
```

Its essential method is:

```python
from anki.collection import Collection
from ankimcp.anki_interface import AnkiInterface

col = Collection("/opt/data/tmp/ankimcp-t14-profile2/collection.anki2")
iface = AnkiInterface(collection=col)
created = await iface.create_note_type(
    "T1.4 HTML basic",
    ["Front", "Back"],
    [{
        "name": "Card 1",
        "qfmt": "{{Front}}<br><b>{{Back}}</b>",
        "afmt": '<div class="answer">{{FrontSide}}<hr id=answer>{{Back}}</div>',
    }],
)
model = col.models.by_name(created["name"])  # use the created name, not the request
assert model["tmpls"][0]["qfmt"] == "{{Front}}<br><b>{{Back}}</b>"
col.close()
col = Collection("/opt/data/tmp/ankimcp-t14-profile2/collection.anki2")
assert col.models.by_name(created["name"])["tmpls"][0]["qfmt"] == "{{Front}}<br><b>{{Back}}</b>"
col.close()
```

The full harness also ran the escaping, custom-cloze, colliding-`Cloze` and
two-template cases, and rendered the generated card. Its output is summarized in
the table above.

## Limits

- No aqt/Qt profile, `mw` object, addon loader, `profile_did_open` /
  `profile_will_close` hook, AnkiWeb install or sync path was exercised.
- No real user collection, credentials, syncKey or personal data was read or
  written; the only collection was the isolated file under `/opt/data/tmp`.
- No `src/` change, no `tests/fixtures/` change, no packaging or release change.
- The observation is at Anki 25.02.7 on Linux aarch64 only. It is not evidence
  for Windows, macOS, other Anki versions or packaged-addon behavior.
