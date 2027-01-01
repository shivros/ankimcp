# AnkiMCP

[![CI](https://github.com/shivros/ankimcp/actions/workflows/ci.yml/badge.svg)](https://github.com/shivros/ankimcp/actions/workflows/ci.yml)
[![Test Matrix](https://github.com/shivros/ankimcp/actions/workflows/test-matrix.yml/badge.svg)](https://github.com/shivros/ankimcp/actions/workflows/test-matrix.yml)
[![Python 3.10+](https://img.shields.io/badge/python-3.10+-blue.svg)](https://www.python.org/downloads/)
[![Code style: black](https://img.shields.io/badge/code%20style-black-000000.svg)](https://github.com/psf/black)
[![Ruff](https://img.shields.io/endpoint?url=https://raw.githubusercontent.com/charliermarsh/ruff/main/assets/badge/v2.json)](https://github.com/astral-sh/ruff)

Integrate your Anki decks with your choice of AI through the Model Context Protocol (MCP).

AnkiMCP is an Anki addon that exposes your Anki collection data (decks, notes, cards, and review statistics) via an MCP server, allowing AI assistants to help you study, create cards, and analyze your learning progress.

## Features

- List all available decks with card counts
- Search notes using Anki's powerful search syntax
- Get detailed information about specific notes and cards
- View review statistics for decks or your entire collection
- Access card scheduling information and review history
- Create, update, and delete notes and decks
- Comprehensive permission system to control AI access
- Protect sensitive decks and notes from modification

## Installation

### As an Anki Addon

1. In Anki, open Tools → Add-ons → Get Add-ons… and enter the AnkiMCP addon code, then restart Anki; this one-step AnkiWeb install needs no toolchain, install-time build or runtime download (COD-509 ruling 1).
2. The MCP server will start automatically when you open your profile.

For local development from a source checkout, `./install_addon.sh` copies `src/ankimcp` into the Anki addons directory and writes `meta.json` with port 4473; it does not vendor dependencies — the runtime dependencies `anki` and `aqt` are declared in `pyproject.toml` and provided by Anki.

### Packaging for AnkiWeb

Use the helper script to generate a distributable `.ankiaddon` archive that
matches the [AnkiWeb sharing requirements](https://addon-docs.ankiweb.net/sharing.html):

```bash
python package_for_ankiweb.py --version 1.0.0
```

The resulting file is written to the `dist/` directory (e.g.
`dist/ankimcp-1.0.0-YYYYmmdd-HHMMSS.ankiaddon`, per `package_for_ankiweb.py`).
The script reads metadata from `src/ankimcp/manifest.json` and filters out
common build artifacts (`.pyc`, `.pyo` and cache directories) so the archive is
ready to upload to AnkiWeb; it does not vendor dependencies and has no
`--skip-deps` flag — the runtime dependencies `anki` and `aqt` are declared in
`pyproject.toml` and provided by Anki.

### Development Setup

```bash
# Clone the canonical repository
git clone https://github.com/shivros/ankimcp.git
cd ankimcp

# Install dependencies with Rye, as CI does in .github/workflows/ci.yml
rye sync

# Print endpoint and client-configuration info; the server itself runs inside Anki (src/ankimcp/__main__.py)
rye run python -m ankimcp
```

## Usage

Once installed, the MCP server runs automatically when Anki is open. You can then connect to it from any MCP-compatible AI assistant.

### Available MCP Tools

- `list_decks` - List all available Anki decks
- `get_deck_info` - Get detailed information about a specific deck
- `search_notes` - Search for notes using Anki's search syntax
- `get_note` - Get detailed information about a specific note
- `get_cards_for_note` - Get all cards associated with a note
- `get_review_stats` - Get review statistics for a deck or overall
- `list_note_types` - List all note types with their fields and templates
- `create_deck` - Create a new deck
- `create_note_type` - Create a new note type (card template)
- `create_note` - Create a new note in a deck
- `update_note` - Update an existing note's fields or tags
- `update_deck` - Update a deck's name or description
- `delete_note` - Delete a note and all its cards
- `delete_deck` - Delete a deck and all its cards
- `get_permissions` - View current permission settings

## Permissions

AnkiMCP includes a comprehensive permission system to control AI access to your collection. You can:

- Set global read/write/delete permissions
- Use allowlists or denylists for deck access
- Protect specific decks from modification
- Restrict access based on note tags
- Control which note types can be created

See [PERMISSIONS.md](PERMISSIONS.md) for detailed configuration options.

## Configuration

Edit the addon configuration in Anki (Tools → Add-ons → AnkiMCP → Config):

```json
{
    "host": "localhost",
    "port": 4473,
    "permissions": {
        "global": {
            "read": true,
            "write": true,
            "delete": false
        },
        "mode": "denylist",
        "deck_permissions": {
            "denylist": ["Personal::*"]
        },
        "protected_decks": ["Default"]
    }
}
```

## Testing & Acceptance

- Run `rye run test` to exercise the automated suite.
- COD-73 acceptance: `package_for_ankiweb.py` archives `src/ankimcp` as-is and `install_addon.sh` copies it as-is (neither script vendors dependencies); runtime dependencies `anki` and `aqt` are declared in `pyproject.toml` and provided by Anki; the automated tests pass.

## More Information

Visit https://ankimcp.com for more details and documentation.
