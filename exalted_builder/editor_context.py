"""Mutable editor state shared by the desktop and browser frontends."""

from __future__ import annotations

from collections.abc import Callable
from copy import deepcopy
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING

from . import persistence, rules_db
from .models.adversary import Adversary
from .models.character import Character, new_character_id
from .models.party import Party
from .models.rules import RuleSet

if TYPE_CHECKING:
    from .server.characters import CharacterRow


def load_with_rules(path: Path, data_dir: Path) -> tuple[RuleSet, Character, Path]:
    """Import the save's homebrew before building the first ruleset."""
    character = persistence.load_character(path)
    return rules_db.load_app_ruleset(data_dir), character, path


@dataclass(slots=True, eq=False)
class EditorContext:
    """One editor and its roster. A selected character can be owned by the party."""

    character: Character
    save_path: Path | None = None
    # The file that holds this character. None before the first save or load.
    # ⚠ `save_path` is not the same: it can be a suggestion for a file that does not exist,
    # or for a file of a different character.
    saved_path: Path | None = None
    home_dir: Path = field(default_factory=persistence.default_save_dir)
    directory: Path = field(init=False)
    party: Party = field(default_factory=lambda: Party(id="party.new"))
    party_path: Path | None = None
    member_index: int | None = None
    adversary_catalog: dict[str, Adversary] = field(default_factory=dict)
    ruleset: RuleSet | None = None
    custom_dir: Path | None = None
    notify: Callable[[str], None] | None = None

    _saved_character: str = field(init=False, repr=False)
    _saved_party: str = field(init=False, repr=False)

    def __post_init__(self) -> None:
        self.directory = self.save_path.parent if self.save_path else self.home_dir

        self._saved_character = persistence.document_digest(self.character)
        self._saved_party = persistence.document_digest(self.party)

    @property
    def character_dirty(self) -> bool:
        return self._saved_character != persistence.document_digest(self.character)

    @property
    def party_dirty(self) -> bool:
        return self._saved_party != persistence.document_digest(self.party)

    def save_current(self, target: Character) -> None:
        """A queued callback must still own the editor and its destination."""
        if target is not self.character or self.save_path is None:
            raise ValueError("This character is no longer open. Reload the page.")
        self.save_character_as(self.save_path)

    def save_character_as(self, path: Path) -> None:
        persistence.save_character(self.character, path, custom_dir=self.custom_dir)
        self.save_path, self.directory = path, path.parent
        self.saved_path = path
        self._saved_character = persistence.document_digest(self.character)

    def save_party_as(self, path: Path) -> None:
        persistence.save_party(self.party, path, custom_dir=self.custom_dir)
        self.party_path = path
        self._saved_party = persistence.document_digest(self.party)

    def import_homebrew(self, document: persistence.Document, ruleset: RuleSet) -> list[str]:
        added = persistence.absorb_definitions(document, custom_dir=self.custom_dir)
        if added:
            rules_db.reload_custom_layer(ruleset, self.custom_dir)
        return added

    def fork(self, ruleset: RuleSet | None) -> EditorContext:
        """Copy editable objects together so a member and the editor keep their alias."""
        character, party = deepcopy((self.character, self.party))
        return EditorContext(character, self.save_path, saved_path=self.saved_path,
                             home_dir=self.home_dir,
                             party=party, party_path=self.party_path,
                             member_index=self.member_index, ruleset=ruleset,
                             adversary_catalog=self.adversary_catalog)

    def open_member(self, index: int) -> None:
        member = self.party.members[index].character
        if member is not self.character:
            self.saved_path = None
        self.character = member
        self._saved_character = persistence.document_digest(self.character)
        self.member_index = index
        self.save_path = self.directory / persistence.suggested_filename(self.character)

    def close_member(self) -> None:
        self.member_index = None

    def replace_party(self, party: Party, path: Path | None = None) -> None:
        self.party, self.party_path = party, path
        self._saved_party = persistence.document_digest(party)
        self.close_member()

    def replace_character(self, character: Character, path: Path | None = None) -> None:
        self.character = character
        self._saved_character = persistence.document_digest(character)
        self.close_member()
        self.directory = path.resolve().parent if path else self.home_dir
        self.saved_path = path
        self.save_path = path or self.directory / persistence.suggested_filename(character)

    def new_character(self) -> None:
        self.replace_character(Character(id=new_character_id()))


@dataclass(slots=True, eq=False, kw_only=True)
class HostedContext(EditorContext):
    """One stored character. Campaign copies have no writable personal library."""

    row: CharacterRow
    binding: tuple[str | None, str | None]
    library_dir: Path | None
    reload_library: Callable[[], object]
    ruleset: RuleSet
    custom_dir: Path
