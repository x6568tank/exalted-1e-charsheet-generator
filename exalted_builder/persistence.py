"""
persistence.py — load and save a Character (or a GM's Party) to/from JSON.

An edge module: pure I/O plus pydantic (de)serialisation, no game logic. It does
NOT validate legality — that is engine.validate's job — only structural validity,
which pydantic enforces on load. Rules data is loaded separately by rules_db.

Saves are written atomically (temp file + os.replace) so a crash mid-write cannot
truncate an existing save. JSON is indented for hand-editing. Enum-keyed dicts
(attributes/abilities/virtues) round-trip through their string values, e.g.
{"strength": 3} — see models.character.

A Party save embeds full Character copies, so it round-trips through exactly the
same machinery; the party helpers below mirror the character ones one for one.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import sys
import tempfile
from collections.abc import Callable
from pathlib import Path
from typing import Any, TypeVar

from pydantic import TypeAdapter

from .models.character import Character
from .models.party import Party

# Conventional extension for character saves (see .gitignore). Not enforced; any
# path is accepted.
SAVE_SUFFIX = ".character.json"

# Conventional extension for a GM party bundle.
PARTY_SUFFIX = ".party.json"


def slugify_name(name: str) -> str:
    """Filesystem-safe stem from a character name: lower-cased, runs of
    non-alphanumerics collapsed to single hyphens, trimmed. A blank/symbol-only
    name falls back to 'new-character' so a file always has a sensible stem."""
    slug = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")
    return slug or "new-character"


def suggested_filename(character: Character) -> str:
    """The save filename a character should use, derived from its name —
    e.g. 'Ashes-of-Dawn' -> 'ashes-of-dawn.character.json'."""
    return f"{slugify_name(character.name)}{SAVE_SUFFIX}"


def normalize_save_filename(text: str, character: Character) -> str:
    """The save filename to use given free-text user input. Blank falls back to the
    character-derived name; a name that already ends in '.json' is kept verbatim
    (so 'hero.character.json' or 'hero.json' are honoured); anything else is treated
    as a bare stem and slugified with the conventional suffix appended."""
    text = (text or "").strip()
    if not text:
        return suggested_filename(character)
    if text.endswith(".json"):
        return text
    return f"{slugify_name(text)}{SAVE_SUFFIX}"


def default_save_dir() -> Path:
    """Where new saves should land by default: next to the executable in a
    packaged (PyInstaller) build, otherwise the current working directory. So a
    double-clicked ExaltedBuilderQt writes its .character.json beside itself, in
    whatever folder it was launched from."""
    if getattr(sys, "frozen", False):          # PyInstaller bundle
        return Path(sys.executable).resolve().parent
    return Path.cwd()


Document = Character | Party
_Document = TypeVar("_Document", Character, Party)
_SAVE_VERSION = 1
_DOCUMENT = TypeAdapter(dict[str, Any])
_PARTY_FIELDS = Party.model_fields.keys() - Character.model_fields.keys()
_CHARACTER_FIELDS = Character.model_fields.keys() - Party.model_fields.keys()


def document_digest(document: Document) -> str:
    """Fingerprint the editable state without reading the homebrew library."""
    return hashlib.sha256(document.model_dump_json().encode("utf-8")).hexdigest()


def _characters(document: Document) -> list[Character]:
    if isinstance(document, Character):
        return [document]
    return [member.character for member in document.members]


def _serialize(document: Document) -> str:
    kind = "character" if isinstance(document, Character) else "party"
    # Keep fields at the top level so older readers can still open new saves.
    return json.dumps({"document_type": kind, "schema_version": _SAVE_VERSION,
                       **document.model_dump(mode="json")}, ensure_ascii=False, indent=2)


def _check_document(raw: dict, expected: str) -> None:
    tagged = "document_type" in raw
    if tagged or "schema_version" in raw:
        version = raw.get("schema_version")
        if type(version) is not int or version != _SAVE_VERSION:
            raise ValueError(f"Unsupported save version {version!r}.")
        if raw.get("document_type") != expected:
            raise ValueError(f"Expected a {expected} save, got {raw.get('document_type')!r}.")

    # Older writers always emitted members, even for an empty party. Minimal
    # legacy characters may have only id and name. Never infer from a filename.
    party_fields = bool(_PARTY_FIELDS.intersection(raw))
    character_fields = bool(_CHARACTER_FIELDS.intersection(raw))
    if expected == "party":
        if character_fields or (not tagged and not party_fields):
            raise ValueError("Expected a party file. Choose a party save.")
    elif party_fields:
        raise ValueError("Expected a character file. Choose a character save.")


def _parse(data: str, model: type[_Document]) -> _Document:
    raw = _DOCUMENT.validate_json(data)
    _check_document(raw, "party" if model is Party else "character")
    if model is Party and isinstance(raw.get("members"), list):
        for member in raw["members"]:
            if isinstance(member, dict) and isinstance(member.get("character"), dict):
                _check_document(member["character"], "character")
    document = model.model_validate(raw)
    for character in _characters(document):
        _split_rated_specialties(character)
    return document


def character_to_json(character: Character) -> str:
    """Serialise a Character to an indented JSON string."""
    return _serialize(character)


def _split_rated_specialties(character: Character) -> None:
    """Convert a rated specialty into instances, in place.

    A specialty is not a rated trait (human's ruling): a saved `Daiklaves 3` becomes
    three `Daiklaves` rows, with the same dice.

    `validate.check_specialties` reports a rating > 1 from any other route.
    """
    if not any(s.rating > 1 for s in character.specialties):
        return
    split = []
    for spec in character.specialties:
        for _ in range(max(1, spec.rating)):
            split.append(spec.model_copy(update={"rating": 1}))
    character.specialties = split


def character_from_json(data: str) -> Character:
    """Parse a Character from a JSON string. Raises pydantic.ValidationError if
    the data is structurally invalid."""
    return _parse(data, Character)


# A check that runs before each write, or None. It takes the path and the size of
# the payload in bytes, and raises to refuse the write. The hosted server installs
# `server/quota.FolderQuota`; the desktop installs nothing.
_write_guard: Callable[[Path, int], None] | None = None


def set_write_guard(guard: Callable[[Path, int], None] | None) -> None:
    """Install `guard` as the check before each write. None removes the check.

    ⚠ This is process-wide. The hosted server runs one process and installs it one
    time, in `server/main.main`.
    """
    global _write_guard  # noqa: PLW0603
    _write_guard = guard


def atomic_write(path: str | os.PathLike, payload: str) -> Path:
    """Write `payload` to `path`, atomically. Creates parent directories if needed.
    Returns the path written.

    Writes to a temp file in the same directory then os.replace()s it, so the
    destination is never observed as a partially written file.

    Run the write guard first, if one is installed. Its error propagates, and the
    file is not changed.
    """
    return atomic_write_bytes(path, payload.encode("utf-8"))


def atomic_write_bytes(path: str | os.PathLike, payload: bytes) -> Path:
    """Write the bytes `payload` to `path`, as `atomic_write` does. Return the path.

    Run the write guard first, if one is installed. Its error propagates, and the
    file is not changed.
    """
    path = Path(path)
    if _write_guard is not None:
        _write_guard(path, len(payload))
    path.parent.mkdir(parents=True, exist_ok=True)

    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=path.name, suffix=".tmp")
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(payload)
        os.replace(tmp, path)
    except BaseException:
        # Best-effort cleanup of the temp file on any failure.
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise
    return path


def _custom_content():
    """custom_content, imported lazily to break the cycle — it imports this module
    for `atomic_write` and `default_save_dir`. The builder does the same for ui.gm."""
    from . import custom_content
    return custom_content


def absorb_definitions(document: Document, *, custom_dir: str | os.PathLike | None) -> list[str]:
    """Import carried homebrew from every character after the whole document validates."""
    library = _custom_content()
    return [key for character in _characters(document)
            for key in library.absorb_definitions(character, custom_dir=custom_dir)]


def _prepare(document: Document, custom_dir: str | os.PathLike | None) -> Document:
    # A download or a failed write must leave live definitions untouched.
    snapshot = document.model_copy(deep=True)
    library = _custom_content()
    for character in _characters(snapshot):
        library.embed_definitions(character, custom_dir=custom_dir)
    return snapshot


def export_json(document: Document, *, custom_dir: str | os.PathLike | None) -> str:
    """Prepare a portable download without changing the editor or its save target."""
    return _serialize(_prepare(document, custom_dir))


def _save(document: Document, path: str | os.PathLike, embed_custom: bool,
          custom_dir: str | os.PathLike | None) -> Path:
    snapshot = _prepare(document, custom_dir) if embed_custom else document
    written = atomic_write(path, _serialize(snapshot))
    if embed_custom:
        for live, saved in zip(_characters(document), _characters(snapshot), strict=True):
            live.custom_definitions = saved.custom_definitions
    return written


def save_character(character: Character, path: str | os.PathLike, *,
                   embed_custom: bool = True,
                   custom_dir: str | os.PathLike | None = None) -> Path:
    """Write `character` to `path` as JSON, atomically. Create the parent
    directories if needed. Return the path written.

    Refresh the homebrew definitions that the character carries
    (custom_content.embed_definitions), thus a shared save brings its custom Charms.
    ⚠ Do it HERE, the one choke point, not in each UI save handler.

    `embed_custom=False` writes the character as it is, with no library read.
    """
    return _save(character, path, embed_custom, custom_dir)


def load_character(path: str | os.PathLike, *, absorb_custom: bool = True,
                   custom_dir: str | os.PathLike | None = None) -> Character:
    """Read and parse a Character from `path`. FileNotFoundError and
    pydantic.ValidationError propagate as they are.

    Absorb the homebrew definitions of the save into the local library
    (custom_content.absorb_definitions). Only ids that the library lacks are written:
    the local copy wins. To report the imported ids, pass `absorb_custom=False` and
    call `custom_content.absorb_definitions`, which returns them.
    """
    text = Path(path).read_text(encoding="utf-8")
    character = character_from_json(text)
    if absorb_custom:
        absorb_definitions(character, custom_dir=custom_dir)
    return character


# --------------------------------------------------------------------------- #
# Party bundles (the GM's table copy — see models.party)
# --------------------------------------------------------------------------- #

def suggested_party_filename(party: Party) -> str:
    """The save filename a party should use, derived from its name — e.g.
    'Tuesday Game' -> 'tuesday-game.party.json'. An unnamed party falls back to
    'party.party.json' rather than the character-flavoured 'new-character'."""
    slug = slugify_name(party.name) if party.name.strip() else "party"
    return f"{slug}{PARTY_SUFFIX}"


def normalize_party_filename(text: str, party: Party) -> str:
    """Return the party filename for free-text user input. Blank gives the
    party-derived name. An explicit '.json' is kept as typed. Else the input is a bare
    stem to slugify."""
    text = (text or "").strip()
    if not text:
        return suggested_party_filename(party)
    if text.endswith(".json"):
        return text
    return f"{slugify_name(text)}{PARTY_SUFFIX}"


def party_to_json(party: Party) -> str:
    """Serialise a Party to an indented JSON string."""
    return _serialize(party)


def party_from_json(data: str) -> Party:
    """Parse a Party from a JSON string. Raises pydantic.ValidationError if the
    data is structurally invalid."""
    return _parse(data, Party)


def save_party(party: Party, path: str | os.PathLike, *, embed_custom: bool = True,
               custom_dir: str | os.PathLike | None = None) -> Path:
    """Write `party` to `path` as JSON, atomically. Returns the path written.

    A party embeds full Character copies, so each member gets the same homebrew
    treatment a standalone save does — otherwise the GM's party file would be the one
    save format that loses custom Charms."""
    return _save(party, path, embed_custom, custom_dir)


def load_party(path: str | os.PathLike, *, absorb_custom: bool = True,
               custom_dir: str | os.PathLike | None = None) -> Party:
    """Read and parse a Party from `path`. FileNotFoundError and
    pydantic.ValidationError propagate as they are. Absorb the homebrew of each
    member."""
    party = party_from_json(Path(path).read_text(encoding="utf-8"))
    if absorb_custom:
        absorb_definitions(party, custom_dir=custom_dir)
    return party
