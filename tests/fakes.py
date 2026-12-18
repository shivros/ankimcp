"""Minimal fake Anki collection objects for interface-level characterization.

These fakes implement exactly the collection surface that
``ankimcp.anki_interface.AnkiInterface`` touches today, so tests exercise the
real interface and permission code paths without a live Anki profile. They do
not emulate Anki's search engine or database.
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional


class FakeCard:
    def __init__(self, card_id: int, note_id: int, deck_id: int) -> None:
        self.id = card_id
        self.nid = note_id
        self.did = deck_id
        self.type = 0
        self.queue = 0
        self.due = 0
        self.ivl = 0
        self.factor = 2500
        self.reps = 0
        self.lapses = 0
        self.last_review = 0

    def note(self) -> None:
        return None


class FakeNote:
    def __init__(self, note_id: int, model: Dict[str, Any], fields: List[str]) -> None:
        self.id = note_id
        self._model = model
        self.fields = fields
        self.tags: List[str] = []
        self._card_ids: List[int] = []

    def note_type(self) -> Optional[Dict[str, Any]]:
        return self._model

    def card_ids(self) -> List[int]:
        return self._card_ids

    def _field_index(self, name: str) -> int:
        for index, field in enumerate(self._model["flds"]):
            if field["name"] == name:
                return index
        raise KeyError(name)

    def __getitem__(self, name: str) -> str:
        return self.fields[self._field_index(name)]

    def __setitem__(self, name: str, value: str) -> None:
        self.fields[self._field_index(name)] = value


class FakeDeckManager:
    def __init__(self, collection: "FakeCollection") -> None:
        self.col = collection
        self._decks: Dict[int, Dict[str, Any]] = {}
        self._next_id = 1

    def add(self, deck_id: int, name: str) -> None:
        self._decks[deck_id] = {"id": deck_id, "name": name, "dyn": 0}
        self._next_id = max(self._next_id, deck_id + 1)

    def all_names_and_ids(self):
        return [
            type("DeckNameId", (), {"id": deck["id"], "name": deck["name"]})()
            for deck in sorted(self._decks.values(), key=lambda item: item["id"])
        ]

    def get(self, deck_id: int) -> Optional[Dict[str, Any]]:
        return self._decks.get(deck_id)

    def cids(self, deck_id: int) -> List[int]:
        return [card.id for card in self.col.cards.values() if card.did == deck_id]

    def id_for_name(self, name: str) -> Optional[int]:
        for deck in self._decks.values():
            if deck["name"] == name:
                return deck["id"]
        return None

    def name(self, deck_id: int) -> str:
        return self._decks[deck_id]["name"]

    def id(self, name: str) -> int:
        existing = self.id_for_name(name)
        if existing is not None:
            return existing
        deck_id = self._next_id
        self._next_id += 1
        self.add(deck_id, name)
        return deck_id

    def save(self, deck: Dict[str, Any]) -> None:
        self._decks[deck["id"]] = deck

    def remove(self, deck_ids: List[int]) -> None:
        for deck_id in deck_ids:
            self._decks.pop(deck_id, None)
            for card_id in [
                card.id for card in self.col.cards.values() if card.did == deck_id
            ]:
                del self.col.cards[card_id]

    def card_count(self, deck_id: int, include_subdecks: bool = False) -> int:
        return len(self.cids(deck_id))


class FakeModelManager:
    def __init__(self) -> None:
        self._models: Dict[int, Dict[str, Any]] = {}
        self._next_id = 1

    def add_model(self, model: Dict[str, Any]) -> None:
        self._models[model["id"]] = model
        self._next_id = max(self._next_id, model["id"] + 1)

    def all(self) -> List[Dict[str, Any]]:
        return list(self._models.values())

    def id_for_name(self, name: str) -> Optional[int]:
        for model in self._models.values():
            if model["name"] == name:
                return model["id"]
        return None

    def get(self, model_id: int) -> Optional[Dict[str, Any]]:
        return self._models.get(model_id)

    def new(self, name: str) -> Dict[str, Any]:
        return {"id": None, "name": name, "flds": [], "tmpls": []}

    def new_field(self, name: str) -> Dict[str, Any]:
        return {"name": name}

    def add_field(self, model: Dict[str, Any], field: Dict[str, Any]) -> None:
        model["flds"].append(field)

    def new_template(self, name: str) -> Dict[str, Any]:
        return {"name": name, "qfmt": "", "afmt": ""}

    def add_template(self, model: Dict[str, Any], template: Dict[str, Any]) -> None:
        model["tmpls"].append(template)

    def save(self, model: Dict[str, Any]) -> None:
        if model["id"] is None:
            model["id"] = self._next_id
            self._next_id += 1
        self._models[model["id"]] = model


class FakeCollection:
    def __init__(self) -> None:
        self.decks = FakeDeckManager(self)
        self.models = FakeModelManager()
        self.notes: Dict[int, FakeNote] = {}
        self.cards: Dict[int, FakeCard] = {}
        self._next_note_id = 1
        self._next_card_id = 1

    def add_deck(self, deck_id: int, name: str) -> None:
        self.decks.add(deck_id, name)

    def add_model(self, model: Dict[str, Any]) -> None:
        self.models.add_model(model)

    def seed_note(
        self, note_id: int, model_name: str, deck_name: str, fields: List[str]
    ) -> FakeNote:
        model = self.models.get(self.models.id_for_name(model_name))  # type: ignore[arg-type]
        assert model is not None
        note = FakeNote(note_id, model, list(fields))
        deck_id = self.decks.id_for_name(deck_name)
        assert deck_id is not None
        for _ in model["tmpls"]:
            card = FakeCard(self._next_card_id, note_id, deck_id)
            self._next_card_id += 1
            self.cards[card.id] = card
            note._card_ids.append(card.id)
        self.notes[note_id] = note
        self._next_note_id = max(self._next_note_id, note_id + 1)
        return note

    def find_notes(self, query: str) -> List[int]:
        del query
        return sorted(self.notes)

    def find_cards(self, query: str) -> List[int]:
        del query
        return sorted(self.cards)

    def get_note(self, note_id: int) -> FakeNote:
        if note_id not in self.notes:
            raise ValueError(f"Note not found: {note_id}")
        return self.notes[note_id]

    def get_card(self, card_id: int) -> FakeCard:
        return self.cards[card_id]

    def new_note(self, model: Dict[str, Any]) -> FakeNote:
        return FakeNote(0, model, ["" for _ in model["flds"]])

    def add_note(self, note: FakeNote, deck_id: int) -> None:
        """The AnkiInterface collection API: add a prepared note."""
        note.id = self._next_note_id
        self._next_note_id += 1
        for _ in note.note_type()["tmpls"]:  # type: ignore[index]
            card = FakeCard(self._next_card_id, note.id, deck_id)
            self._next_card_id += 1
            self.cards[card.id] = card
            note._card_ids.append(card.id)
        self.notes[note.id] = note

    def update_note(self, note: FakeNote) -> None:
        self.notes[note.id] = note

    def remove_notes(self, note_ids: List[int]) -> None:
        for note_id in note_ids:
            note = self.notes.pop(note_id, None)
            if note is None:
                continue
            for card_id in list(note._card_ids):
                self.cards.pop(card_id, None)


def make_collection() -> FakeCollection:
    """A small deterministic collection covering allowed and denied content."""
    col = FakeCollection()
    col.add_deck(1, "Default")
    col.add_deck(2, "Spanish")
    col.add_deck(3, "Personal::Private")
    col.add_model(
        {
            "id": 1,
            "name": "Basic",
            "flds": [{"name": "Front"}, {"name": "Back"}],
            "tmpls": [
                {
                    "name": "Card 1",
                    "qfmt": "{{Front}}",
                    "afmt": "{{FrontSide}}<hr id=answer>{{Back}}",
                }
            ],
        }
    )
    col.add_model(
        {
            "id": 2,
            "name": "Cloze",
            "flds": [{"name": "Text"}, {"name": "Extra"}],
            "tmpls": [{"name": "Cloze", "qfmt": "{{Text}}", "afmt": "{{Text}}"}],
        }
    )
    note1 = col.seed_note(1, "Basic", "Spanish", ["Hello", "Hola"])
    note1.tags = ["spanish"]
    note2 = col.seed_note(2, "Basic", "Default", ["Secret", "Secreto"])
    note2.tags = ["private"]
    note3 = col.seed_note(3, "Basic", "Personal::Private", ["Diary", "Diario"])
    note3.tags = ["exam"]
    return col
