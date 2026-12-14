"""Character and party ownership across editor transitions and failed writes."""

from pathlib import Path

import pytest

from exalted_builder import persistence
from exalted_builder.editor_context import EditorContext
from exalted_builder.models.character import Character
from exalted_builder.models.party import Party, PartyMember


def test_replacing_a_member_with_an_upload_resets_the_target(tmp_path):
    member = Character(id="member")
    ctx = EditorContext(Character(id="a"), Path("local/a.json"), home_dir=tmp_path)
    ctx.party.members.append(PartyMember(character=member))
    ctx.open_member(0)
    ctx.character.name = "Edited"
    assert ctx.party_dirty and ctx.character is member
    ctx.replace_character(Character(id="upload", name="New Name"))
    assert ctx.member_index is None
    assert ctx.save_path == tmp_path / "new-name.character.json"
    assert not ctx.character_dirty and ctx.party_dirty
    with pytest.raises(ValueError, match="no longer open"):
        ctx.save_current(member)
    assert not ctx.save_path.exists()


def test_party_replacement_keeps_character_and_clears_member(tmp_path):
    ctx = EditorContext(Character(id="a"))
    ctx.party.members.append(PartyMember(character=Character(id="b")))
    ctx.open_member(0)
    original = ctx.character
    ctx.replace_party(Party(id="next"), tmp_path / "next.party.json")
    assert ctx.character is original and ctx.member_index is None
    assert not ctx.party_dirty


@pytest.mark.parametrize("party", [False, True])
def test_refused_write_preserves_destination_definitions_and_edits(tmp_path, monkeypatch, party):
    char = Character(id="a", custom_definitions={"charms": [{"id": "custom.old"}]})
    ctx = EditorContext(char, tmp_path / "old.json", custom_dir=tmp_path / "lib",
                        party=Party(id="p", members=[PartyMember(character=char)]))
    char.name = "Edited"

    def refuse(*args):
        raise OSError("full")

    monkeypatch.setattr(persistence, "atomic_write", refuse)
    with pytest.raises(OSError, match="full"):
        (ctx.save_party_as if party else ctx.save_character_as)(tmp_path / "new.json")
    assert ctx.save_path == tmp_path / "old.json" and ctx.party_path is None
    assert ctx.character_dirty and ctx.party_dirty
    assert char.custom_definitions == {"charms": [{"id": "custom.old"}]}
