"""The Qt Identity + Traits pages (exalted_builder/qt/editor.py) — retained-mode
trait surface.

Covers the DotTrack control (chargen free setter, post-lock XP buyer), the two pages
(Identity's structural + bio + caste info; Traits' favoured picks + dot tracks), the
structural cascades and the scroll-hold. The decrease tests drive the real dialog controls without entering a modal loop.
"""

import pytest

# ⚠ PySide6 is the OPTIONAL `qt` extra (pyproject), so it is legitimately absent on a
# machine that only runs the webapp. Skip the module rather than letting a bare import
# turn into a COLLECTION ERROR — that kills the whole run, not just these tests.
pytest.importorskip("PySide6", reason="the optional [qt] extra is not installed")

from PySide6.QtWidgets import QApplication, QDialog, QLineEdit, QPushButton

from exalted_builder.editor_context import EditorContext
from exalted_builder.engine import advancement, lifecycle
from exalted_builder.ui import view as viewmod
from exalted_builder.models.character import AbilityName, AttributeName, Character
from exalted_builder.qt.editor import DotTrack, IdentityPage, TraitsPage, _FavoredPicker


def _identity(ruleset, character, **kw):
    return IdentityPage(ruleset, EditorContext(character),
                        notify=lambda *a, **k: None,
                        on_theme_change=lambda: None, **kw)


def _traits(ruleset, character, **kw):
    return TraitsPage(ruleset, EditorContext(character),
                      notify=lambda *a, **k: None, **kw)


# --------------------------------------------------------------------------- #
# DotTrack
# --------------------------------------------------------------------------- #

def test_dot_track_renders_pips_and_clicks_set(qtbot):
    value = {"v": 1}
    track = DotTrack(lambda: value["v"], lambda v: value.__setitem__("v", v),
                     0, 5, accent="#000000")
    qtbot.addWidget(track)
    assert len(track._pips) == 5
    track._click(4)
    assert value["v"] == 4
    assert len(track._pips) == 5


def test_dot_track_shows_enough_pips_to_step_a_too_high_value_down(qtbot):
    value = {"v": 7}
    track = DotTrack(lambda: value["v"], lambda v: value.__setitem__("v", v),
                     0, 5, accent="#000000")
    qtbot.addWidget(track)
    # hi is 5 but the value is 7 — the row must offer pip 7 so it can be clicked down.
    assert len(track._pips) == 7
    track._click(7)          # stepping down clamps to the hard ceiling of 5
    assert value["v"] == 5


def test_dot_track_clicking_current_top_steps_down(qtbot):
    value = {"v": 3}
    track = DotTrack(lambda: value["v"], lambda v: value.__setitem__("v", v),
                     0, 5, accent="#000000")
    qtbot.addWidget(track)
    track._click(3)
    assert value["v"] == 2


def test_dot_track_clamps_to_lo(qtbot):
    value = {"v": 2}
    track = DotTrack(lambda: value["v"], lambda v: value.__setitem__("v", v),
                     1, 5, accent="#000000")
    qtbot.addWidget(track)
    track._click(1)          # step down from 2 → 1
    assert value["v"] == 1
    track._click(1)          # step down from 1 → clamped at lo 1
    assert value["v"] == 1


def test_favored_picker_adds_and_removes_chips(qtbot):
    changes = []
    picker = _FavoredPicker({"melee": "Melee", "dodge": "Dodge", "brawl": "Brawl"},
                            ["melee"], 3, "#000000", lambda p: changes.append(list(p)))
    qtbot.addWidget(picker)
    # The combo holds every option (so clicking shows the list) and starts blank.
    assert picker.combo.count() == 3
    assert picker.combo.currentText() == ""
    # typing a valid name + Enter adds it as a chip and fires on_change.
    picker.combo.lineEdit().setText("Dodge")
    picker.combo.lineEdit().returnPressed.emit()
    assert changes[-1] == ["melee", "dodge"]
    assert picker._picked == ["melee", "dodge"]
    # removing a chip fires on_change again.
    picker._remove("melee")
    assert changes[-1] == ["dodge"]


def test_dot_track_fires_on_change(qtbot):
    calls = []
    value = {"v": 1}
    track = DotTrack(lambda: value["v"], lambda v: value.__setitem__("v", v),
                     0, 5, accent="#000000", on_change=lambda: calls.append(1))
    qtbot.addWidget(track)
    track._click(3)
    assert calls == [1]


# --------------------------------------------------------------------------- #
# The two pages — chargen side
# --------------------------------------------------------------------------- #

def test_pages_build_for_a_fresh_character(qtbot, ruleset):
    from PySide6.QtWidgets import QLabel
    char = Character(id="char.new")
    idp = _identity(ruleset, char)
    trp = _traits(ruleset, char)
    qtbot.addWidget(idp)
    qtbot.addWidget(trp)
    id_text = " | ".join(l.text() for l in idp.findChildren(QLabel))
    tr_text = " | ".join(l.text() for l in trp.findChildren(QLabel))
    assert "Identity" in id_text and "Biography" in id_text and "Caste" in id_text
    assert "Favoured Picks" in tr_text and "Attributes" in tr_text


def test_identity_bio_fields_bind_to_the_model(qtbot, ruleset):
    from PySide6.QtWidgets import QLineEdit, QTextEdit
    char = Character(id="char.new")
    page = _identity(ruleset, char)
    qtbot.addWidget(page)
    edits = page.findChildren(QLineEdit)
    # the bio fields are the trailing seven (Name/Concept/Anima and Nature's internal
    # line edit come first); Sex is the first of them
    edits[-7].setText("M")
    assert char.sex == "M"
    backs = page.findChildren(QTextEdit)      # Description, Backstory, Notes
    backs[1].setPlainText("Born in the River Province")
    assert char.backstory == "Born in the River Province"


def test_traits_changed_updates_ability_tally(qtbot, ruleset):
    char = Character(id="char.new")
    page = _traits(ruleset, char)
    qtbot.addWidget(page)
    before = _ability_tally_text(page)
    char.abilities[AbilityName.MELEE] = 3
    page._changed()
    after = _ability_tally_text(page)
    assert before != after


def test_identity_structural_switch_cascades(qtbot, ruleset):
    char = Character(id="char.new")
    page = _identity(ruleset, char)
    qtbot.addWidget(page)
    page.set_exalt_type("Dragon-Blooded")
    assert char.exalt_type == "Dragon-Blooded"
    assert char.caste in {cd.id for cd in ruleset.castes.values()
                          if cd.exalt_type == "Dragon-Blooded"}
    assert char.origin == "dynastic"
    # Mortal has no castes — switching clears the stale one.
    page.set_exalt_type("Mortal")
    assert char.exalt_type == "Mortal"
    assert char.caste == ""
    assert char.origin == "heroic"


def test_traits_post_lock_buy_spends_xp(qtbot, ruleset):
    char = Character(id="char.new")
    advancement.add_xp(char, 50)
    lifecycle.lock_chargen(char, ruleset)
    page = _traits(ruleset, char)
    qtbot.addWidget(page)
    available = advancement.xp_available(char)
    page._buy("attributes.strength", 1, 2, lambda: None)
    assert char.attributes[AttributeName.STRENGTH] == 2
    assert advancement.xp_available(char) < available


@pytest.mark.parametrize("refund", [True, False])
def test_confirm_trait_decrease(qtbot, ruleset, monkeypatch, refund):
    char = Character(id="char.new")
    advancement.add_xp(char, 50)
    lifecycle.lock_chargen(char, ruleset)
    page = _traits(ruleset, char)
    qtbot.addWidget(page)
    page._buy("attributes.strength", 1, 2, lambda: None)
    cost = advancement.xp_spent(char)
    assert cost > 0

    def confirm(dialog):
        dialog.findChild(QLineEdit).setText("  a curse  ")
        prefix = "Undo purchase" if refund else "Permanent loss"
        button = next(b for b in dialog.findChildren(QPushButton) if b.text().startswith(prefix))
        assert button.isEnabled()
        if refund:
            assert f"refund {cost} XP" in button.text()
        button.click()
        assert dialog.result() == QDialog.DialogCode.Accepted

    monkeypatch.setattr(QDialog, "exec", confirm)
    page._buy("attributes.strength", 2, 1, lambda: None)
    assert char.attributes[AttributeName.STRENGTH] == 1
    assert advancement.xp_spent(char) == (0 if refund else cost)
    if not refund:
        assert char.xp_log[-1].detail == "a curse"


def test_traits_pre_lock_buy_falls_through(qtbot, ruleset):
    char = Character(id="char.new")
    page = _traits(ruleset, char)
    qtbot.addWidget(page)
    # Pre-lock the buy handler returns False so the track free-sets instead.
    assert page._buy("attributes.strength", 1, 2, lambda: None) is False


def test_traits_reload_holds_scroll_position(qtbot, ruleset):
    # A body rebuild (here: adding a craft) can yank the scrollbar, so reload must
    # hold the scroll position where it was.
    char = Character(id="c", exalt_type="Solar")
    page = _traits(ruleset, char)
    qtbot.addWidget(page)
    page.resize(1000, 700)
    page.show()
    QApplication.processEvents()
    qtbot.wait(250)                         # let the construction scroll-hold release
    bar = page._body_scroll.verticalScrollBar()
    assert bar.maximum() > 0                # the form really overflows
    bar.setValue(bar.maximum() // 2)
    saved = bar.value()
    # ⚠ Without the wait above, the construction hold puts the bar back to 0, and the
    # test compares 0 with 0.
    assert saved > 0
    page.add_craft()                        # a body reload
    for _ in range(6):
        QApplication.processEvents()
    assert bar.value() == saved


def test_traits_removing_a_favored_chip_holds_scroll(qtbot, ruleset):
    # The nasty one: deleting a FOCUSED chip (its ✕) makes Qt's focus handling
    # scroll the body to whatever focusable widget it picks next — a QSpinBox deep
    # in the form. The picker parks focus on its combo before deleting, and the
    # reload's scroll-hold catches the residue, so the view must stay put.
    char = Character(id="c", exalt_type="Solar")
    char.favored_abilities = [AbilityName.MELEE, AbilityName.DODGE,
                              AbilityName.ARCHERY]
    page = _traits(ruleset, char)
    qtbot.addWidget(page)
    page.resize(1000, 700)
    page.show()
    QApplication.processEvents()
    qtbot.wait(250)                       # let the construction scroll-hold release
    bar = page._body_scroll.verticalScrollBar()
    assert bar.maximum() > 0
    bar.setValue(bar.maximum() // 2)
    QApplication.processEvents()
    saved = bar.value()
    picker = page.findChildren(_FavoredPicker)[0]
    picker.findChildren(QPushButton)[0].setFocus()     # as a real click would
    QApplication.processEvents()
    picker._remove("melee")                # the whole removal path
    for _ in range(8):
        QApplication.processEvents()
    assert bar.value() == saved


# --------------------------------------------------------------------------- #
# helpers
# --------------------------------------------------------------------------- #

def _ability_tally_text(page) -> str:
    from PySide6.QtWidgets import QLabel
    for label in page._body_container.findChildren(QLabel):
        if "dots spent" in label.text():
            return label.text()
    return ""


def test_trait_columns_do_not_inherit_the_column_gap_as_row_spacing(ruleset, qtbot):
    """⚠ A nested layout whose spacing is unset (-1) INHERITS its parent's.

    The Attributes and Abilities panels put three columns in a QHBoxLayout with a 24px
    gap between them; each column is a bare QVBoxLayout, which silently took that 24 as
    its ROW spacing. Attribute rows sat 41px apart against the Virtues' 21, which reads
    as the card trying to fill itself vertically (human's ruling).

    Pins the MECHANISM — every column's spacing is the deliberate row spacing and none
    is the column gap — rather than a pixel measurement, which would rot the first time
    a font changed.
    """
    from PySide6.QtWidgets import QVBoxLayout
    from exalted_builder.qt.editor import _ROW_SPACING, _Panel

    page = TraitsPage(ruleset, EditorContext(Character(id="c.sp", exalt_type="Solar",
                                                  caste="dawn")))
    qtbot.addWidget(page)
    columns = []
    for card in page.findChildren(_Panel):
        for lay in card.findChildren(QVBoxLayout):
            # A trait column: a vertical layout holding rows, nested inside a card.
            if lay.count() > 1 and lay is not card.layout():
                columns.append(lay)
    assert columns, "no nested trait columns found — has the layout changed?"
    assert all(lay.spacing() == _ROW_SPACING for lay in columns), \
        [lay.spacing() for lay in columns]
    assert _ROW_SPACING != 24, "the column gap must not double as the row spacing"


# --------------------------------------------------------------------------- #
# the shell hook contract
# --------------------------------------------------------------------------- #

def test_a_structural_change_pings_the_shell(qtbot, ruleset):
    """⚠ `reload()` is what a structural change does, and it has to move the shell's
    readout bar.

    Species 1 of the house bug: `_changed()` pinged `on_change`, `reload()` did not,
    and the ten reload call sites — Exalt type, caste, origin, upbringing, the two
    favoured setters, add/remove craft, `_do_trait`, `_lower_willpower` — all changed
    the bonus-point spend while the bar kept showing the previous answer. Asserting on
    the PAGE would have passed: its own body rebuilt correctly every time.
    """
    pings = []
    char = Character(id="char.new")
    page = _identity(ruleset, char, on_change=lambda: pings.append(1))
    qtbot.addWidget(page)
    before = len(pings)
    page.set_exalt_type("Dragon-Blooded")
    assert len(pings) > before, "a structural change left the shell readout stale"


# --------------------------------------------------------------------------- #
# permanent Resonance
# --------------------------------------------------------------------------- #

_DEATH_TAINT = "mf.death-taint"


def _tainted_abyssal(*, xp=0, permanent=0):
    from exalted_builder.models.character import MeritFlawPurchase as MP
    char = Character(id="c.ab", exalt_type="Abyssal", caste="dusk", essence_rating=3,
                     merits_flaws=[MP(merit_id=_DEATH_TAINT, points=4)])
    char.limit_permanent = permanent
    char.chargen_locked = True
    advancement.add_xp(char, xp)
    return char


def _button(page, prefix: str):
    return next((b for b in page._body_container.findChildren(QPushButton)
                 if b.text().startswith(prefix)), None)


def test_traits_offers_permanent_resonance_only_where_the_cap_is_nonzero(qtbot, ruleset):
    """The panel is gated on `permanent_limit_cap`, which is the engine's way of asking
    "does this character hold Death's Taint" without any caller naming a Merit id."""
    plain = Character(id="c.s", exalt_type="Solar", caste="dawn")
    lifecycle.lock_chargen(plain, ruleset)
    assert _button(_traits(ruleset, plain), "Gain") is None
    assert _button(_traits(ruleset, _tainted_abyssal()), "Gain") is not None


def test_permanent_resonance_is_not_offered_before_the_lock(qtbot, ruleset):
    """It is gained and shed through the XP ledger, so it has no pre-lock gesture."""
    from exalted_builder.models.character import MeritFlawPurchase as MP
    char = Character(id="c.ab", exalt_type="Abyssal", caste="dusk", essence_rating=3,
                     merits_flaws=[MP(merit_id=_DEATH_TAINT, points=4)])
    assert _button(_traits(ruleset, char), "Gain") is None


def test_gaining_permanent_resonance_from_the_panel_is_free(qtbot, ruleset):
    char = _tainted_abyssal()
    page = _traits(ruleset, char)
    qtbot.addWidget(page)
    available = advancement.xp_available(char)
    _button(page, "Gain").click()
    assert char.limit_permanent == 1
    assert advancement.xp_available(char) == available


def test_shedding_permanent_resonance_from_the_panel_spends_xp(qtbot, ruleset):
    from exalted_builder.engine import merits as merits_engine
    char = _tainted_abyssal(xp=10, permanent=2)
    page = _traits(ruleset, char)
    qtbot.addWidget(page)
    available = advancement.xp_available(char)
    _button(page, "Shed").click()
    assert char.limit_permanent == 1
    assert available - advancement.xp_available(char) == \
        merits_engine.PERMANENT_RESONANCE_SHED_XP


def test_shedding_past_zero_warns_instead_of_raising(qtbot, ruleset):
    """`_do_trait` catches AdvancementError and notifies — the panel must not let an
    engine refusal escape as a crash."""
    warnings = []
    char = _tainted_abyssal(xp=10)
    page = TraitsPage(ruleset, EditorContext(char),
                      notify=lambda text, kind="info": warnings.append((text, kind)))
    qtbot.addWidget(page)
    _button(page, "Shed").click()
    assert char.limit_permanent == 0
    assert warnings and warnings[0][1] == "warning"


# --------------------------------------------------------------------------- #
# the Virtue Flaw
# --------------------------------------------------------------------------- #
# ⚠ Every lookup below is BY OBJECT NAME. The first draft of these tests located the
# sample-Flaw dropdown by walking out to the label's parent widget and taking the first
# QComboBox it held — which is the Flawed Virtue box, because a QHBoxLayout does not
# reparent, so every combo in the panel shares one parent. It asserted a true thing
# about the wrong widget and failed on a Virtue id.

from PySide6.QtWidgets import QComboBox, QLineEdit

from exalted_builder.models.character import VirtueName


def _named(page, name: str, kind):
    return page._body_container.findChild(kind, name)


def test_virtue_flaw_panel_is_splat_gated(qtbot, ruleset):
    """⚠ Having a Virtue Flaw is NOT the same question as having a Limit track — a
    Sidereal has Paradox and no flawed Virtue, so a gate written on the limit label
    would offer them one."""
    solar = Character(id="c.s", exalt_type="Solar", caste="dawn")
    assert _named(_traits(ruleset, solar), "virtue_flaw.virtue", QComboBox) is not None
    sid = Character(id="c.sid", exalt_type="Sidereal", caste="journeys")
    assert _named(_traits(ruleset, sid), "virtue_flaw.virtue", QComboBox) is None


def test_virtue_flaw_starts_unset_rather_than_defaulting(qtbot, ruleset):
    """Qt has no empty state for a combo, so an unset Flaw needs an explicit blank —
    landing on Compassion would write a pick the player never made."""
    char = Character(id="c.s", exalt_type="Solar", caste="dawn")
    page = _traits(ruleset, char)
    qtbot.addWidget(page)
    assert _named(page, "virtue_flaw.virtue", QComboBox).currentData() is None
    assert char.virtue_flaw is None


def test_picking_a_flawed_virtue_rebuilds_the_sample_list(qtbot, ruleset):
    """⚠ The sample list is built from the flawed Virtue, so setting the Virtue has to
    rebuild — otherwise the dropdown keeps offering the OLD Virtue's Flaws and is wrong
    exactly while it is being read."""
    char = Character(id="c.s", exalt_type="Solar", caste="dawn")
    page = _traits(ruleset, char)
    qtbot.addWidget(page)
    page.set_virtue_flaw_virtue(VirtueName.VALOR)
    assert char.virtue_flaw.virtue == VirtueName.VALOR
    samples = _named(page, "virtue_flaw.sample", QComboBox)
    if samples is None:
        pytest.skip("no sample Flaws are authored for Valor")
    offered = {samples.itemData(i) for i in range(samples.count())} - {None}
    assert offered
    assert all(ruleset.virtue_flaw_catalog[fid].virtue == VirtueName.VALOR
               for fid in offered), "the sample list offers another Virtue's Flaws"
    # and it moves with the Virtue rather than sticking
    page.set_virtue_flaw_virtue(VirtueName.COMPASSION)
    moved = _named(page, "virtue_flaw.sample", QComboBox)
    if moved is not None:
        now = {moved.itemData(i) for i in range(moved.count())} - {None}
        assert now != offered


def test_a_sample_flaw_copies_its_text_rather_than_its_id(qtbot, ruleset):
    """Decision 0007's line: the player edits this text, so storing the id would make an
    edited Flaw claim to be the printed one."""
    char = Character(id="c.s", exalt_type="Solar", caste="dawn")
    page = _traits(ruleset, char)
    qtbot.addWidget(page)
    page.set_virtue_flaw_virtue(VirtueName.VALOR)
    sample = next((f for f in ruleset.virtue_flaw_catalog.values()
                   if f.virtue == VirtueName.VALOR and f.description), None)
    if sample is None:
        pytest.skip("no Valor sample Flaw carries printed text")
    page.set_virtue_flaw_sample(sample.id)
    assert char.virtue_flaw.description == sample.description
    assert sample.id not in char.model_dump_json()


def test_the_flawed_virtue_freezes_at_the_lock(qtbot, ruleset):
    """One of the eight chargen choices frozen once locked — greyed but readable."""
    char = Character(id="c.s", exalt_type="Solar", caste="dawn")
    lifecycle.lock_chargen(char, ruleset)
    page = _traits(ruleset, char)
    qtbot.addWidget(page)
    combo = _named(page, "virtue_flaw.virtue", QComboBox)
    assert combo is not None, "the panel must stay READABLE after the lock"
    assert not combo.isEnabled()


def test_editing_the_description_does_not_rebuild_under_the_cursor(qtbot, ruleset):
    """A per-keystroke reload would take the focused QLineEdit out from under the
    typist, so the description writes straight to the model. Asserts widget IDENTITY
    survives the edit — asserting the text would pass either way."""
    char = Character(id="c.s", exalt_type="Solar", caste="dawn")
    page = _traits(ruleset, char)
    qtbot.addWidget(page)
    page.set_virtue_flaw_virtue(VirtueName.VALOR)
    box = _named(page, "virtue_flaw.description", QLineEdit)
    box.setText("Charges the biggest thing in the room")
    assert char.virtue_flaw.description == "Charges the biggest thing in the room"
    assert _named(page, "virtue_flaw.description", QLineEdit) is box


# --------------------------------------------------------------------------- #
# bonus health levels
# --------------------------------------------------------------------------- #

def test_health_tier_boxes_show_the_printed_track_on_a_fresh_character(qtbot, ruleset):
    """⚠ The stored list is a DELTA, so an untouched character holds NO entries — the
    boxes must still read the printed counts, not zero."""
    from PySide6.QtWidgets import QSpinBox
    from exalted_builder.engine import health_actions
    char = Character(id="c.s", exalt_type="Solar", caste="dawn")
    page = _traits(ruleset, char)
    qtbot.addWidget(page)
    assert not char.health_bonus_levels
    for penalty, base in health_actions.BASE_COUNTS.items():
        if penalty not in health_actions.EDITABLE_TIERS:
            continue
        spin = _named(page, f"health.{penalty}", QSpinBox)
        assert spin is not None and spin.value() == base


def test_raising_a_health_tier_adds_levels_and_lowering_removes_them(qtbot, ruleset):
    from PySide6.QtWidgets import QSpinBox
    from exalted_builder.engine import derive, health_actions
    char = Character(id="c.s", exalt_type="Solar", caste="dawn")
    page = _traits(ruleset, char)
    qtbot.addWidget(page)
    base = health_actions.BASE_COUNTS[-1]
    before = len(derive.health_track(char))
    _named(page, "health.-1", QSpinBox).setValue(base + 2)
    assert health_actions.level_total(char, -1) == base + 2
    assert len(derive.health_track(char)) == before + 2
    _named(page, "health.-1", QSpinBox).setValue(base - 1)
    assert health_actions.level_total(char, -1) == base - 1
    assert len(derive.health_track(char)) == before - 1


def test_editing_one_health_tier_leaves_the_others_alone(qtbot, ruleset):
    from PySide6.QtWidgets import QSpinBox
    from exalted_builder.engine import health_actions
    char = Character(id="c.s", exalt_type="Solar", caste="dawn")
    page = _traits(ruleset, char)
    qtbot.addWidget(page)
    _named(page, "health.-2", QSpinBox).setValue(9)
    _named(page, "health.0", QSpinBox).setValue(4)
    assert health_actions.level_total(char, -2) == 9
    assert health_actions.level_total(char, 0) == 4
    assert health_actions.level_total(char, -4) == health_actions.BASE_COUNTS[-4]


# --------------------------------------------------------------------------- #
# specialties
# --------------------------------------------------------------------------- #

def _spec_add(page, ability):
    from PySide6.QtWidgets import QPushButton
    return _named(page, f"specialty.add.{ability.value}", QPushButton)


def _spec_names(page, ability):
    """The specialty child rows under one Ability, by their own object names."""
    from PySide6.QtWidgets import QLineEdit
    prefix = f"specialty.name.{ability.value}."
    return [w for w in page._body_container.findChildren(QLineEdit)
            if w.objectName().startswith(prefix)]


def test_a_specialty_is_an_instance_not_a_rated_track(qtbot, ruleset):
    """⚠ The ruling (human's ruling): you do not RAISE a specialty, you take the
    same one again. So two "Swords" are ONE group taken twice — shown ×2, never as a
    dot track — and `view.specialty_groups` is what says so."""
    from exalted_builder.models.character import Specialty
    char = Character(id="c.s", exalt_type="Solar", caste="dawn")
    char.specialties = [Specialty(ability=AbilityName.MELEE, name="Swords", rating=1),
                        Specialty(ability=AbilityName.MELEE, name="Swords", rating=1),
                        Specialty(ability=AbilityName.MELEE, name="Parrying", rating=1)]
    page = _traits(ruleset, char)
    qtbot.addWidget(page)
    assert viewmod.specialty_groups(char, AbilityName.MELEE) == [("Swords", 2),
                                                                 ("Parrying", 1)]
    assert len(_spec_names(page, AbilityName.MELEE)) == 2      # two GROUPS, three rows


def test_specialties_hang_off_their_own_ability(qtbot, ruleset):
    """⚠ The panel is GONE (human's ruling). A specialty belongs to one Ability, so
    it is a child row under that Ability — and the add control is per-Ability, which is
    what removes the old blank-row-on-Melee-then-retarget dance."""
    char = Character(id="c.s", exalt_type="Solar", caste="dawn")
    page = _traits(ruleset, char)
    qtbot.addWidget(page)
    assert _spec_add(page, AbilityName.DODGE) is not None
    assert _panel_titled(page, "Specialties") is None, "the old panel is still drawn"
    page.add_spec_to(AbilityName.DODGE, "Rolling")
    assert [(sp.ability, sp.name) for sp in char.specialties] == [
        (AbilityName.DODGE, "Rolling")]
    assert _spec_names(page, AbilityName.DODGE)


def test_the_add_button_knows_its_own_ability(qtbot, ruleset):
    """A + on Archery adds a row on Archery, not on Melee."""
    char = Character(id="c.s", exalt_type="Solar", caste="dawn")
    page = _traits(ruleset, char)
    qtbot.addWidget(page)
    _spec_add(page, AbilityName.ARCHERY).click()
    assert [sp.ability for sp in char.specialties] == [AbilityName.ARCHERY]


def test_the_cap_is_not_enforced_on_the_add(qtbot, ruleset):
    """⚠ Deliberately permissive, and this is NOT the old reason (there is no retarget
    any more). Chargen writes the list straight and `validate.check_specialties`
    reports an over-capped Ability — enforcing here would invent a rule the engine does
    not ask for, and would also have to cover a save that arrives over the cap."""
    from exalted_builder.engine import validate
    char = Character(id="c.s", exalt_type="Solar", caste="dawn")
    page = _traits(ruleset, char)
    qtbot.addWidget(page)
    for i in range(4):
        page.add_spec_to(AbilityName.MELEE, f"S{i}")
    assert len(char.specialties) == 4
    codes = {i.code for i in validate.check_specialties(ruleset, char)}
    assert "specialty-cap" in codes, "the engine stopped reporting the over-cap"


def test_renaming_a_group_renames_every_instance_in_it(qtbot, ruleset):
    """⚠ The group IS the specialty — two rows named "Swords" are one specialty taken
    twice. Renaming one and not the other would silently split it in half."""
    char = Character(id="c.s", exalt_type="Solar", caste="dawn")
    page = _traits(ruleset, char)
    qtbot.addWidget(page)
    page.add_spec_to(AbilityName.MELEE, "Swords")
    page.add_spec_to(AbilityName.MELEE, "Swords")
    page.rename_spec_group(AbilityName.MELEE, "Swords", "Blades")
    assert [sp.name for sp in char.specialties] == ["Blades", "Blades"]


def test_dropping_an_instance_leaves_the_rest_of_the_group(qtbot, ruleset):
    char = Character(id="c.s", exalt_type="Solar", caste="dawn")
    page = _traits(ruleset, char)
    qtbot.addWidget(page)
    for _ in range(3):
        page.add_spec_to(AbilityName.MELEE, "Swords")
    page.drop_spec_instance(AbilityName.MELEE, "Swords")
    assert viewmod.specialty_groups(char, AbilityName.MELEE) == [("Swords", 2)]
    page.drop_spec_instance(AbilityName.MELEE, "Swords")
    page.drop_spec_instance(AbilityName.MELEE, "Swords")
    assert viewmod.specialty_groups(char, AbilityName.MELEE) == []


def test_specialty_rows_go_read_only_at_the_lock(qtbot, ruleset):
    """Removal in play is undo, not deletion — the rule the Charms rows follow."""
    from exalted_builder.models.character import Specialty
    char = Character(id="c.s", exalt_type="Solar", caste="dawn")
    char.specialties = [Specialty(ability=AbilityName.MELEE, name="Swords", rating=1)]
    lifecycle.lock_chargen(char, ruleset)
    page = _traits(ruleset, char)
    qtbot.addWidget(page)
    assert not _spec_names(page, AbilityName.MELEE), "still editable post-lock"
    assert _spec_add(page, AbilityName.MELEE) is not None, "no way to buy one"


def test_buying_a_specialty_post_lock_spends_xp(qtbot, ruleset):
    """Post-lock the + prices and buys instead of appending — an empty row would
    already have cost XP. Driven through the engine call the dialog makes, since
    QDialog.exec() would block a headless test."""
    char = Character(id="c.s", exalt_type="Solar", caste="dawn")
    advancement.add_xp(char, 50)
    lifecycle.lock_chargen(char, ruleset)
    page = _traits(ruleset, char)
    qtbot.addWidget(page)
    available = advancement.xp_available(char)
    advancement.add_specialty(ruleset, char, AbilityName.MELEE, "Swords")
    page.reload()
    assert [sp.name for sp in char.specialties] == ["Swords"]
    assert advancement.xp_available(char) < available
    assert not _spec_names(page, AbilityName.MELEE)


# --------------------------------------------------------------------------- #
# Astrological Colleges
# --------------------------------------------------------------------------- #

def _panel_titled(page, prefix: str):
    from PySide6.QtWidgets import QLabel
    from exalted_builder.qt.editor import _Panel
    for card in page._body_container.findChildren(_Panel):
        for label in card.findChildren(QLabel):
            if label.text().startswith(prefix):
                return card
    return None


def test_colleges_are_offered_only_to_splats_that_ship_them(qtbot, ruleset):
    """Gated on the BUDGET (`college_dots`), not on the splat name — a Solar has no
    college pool and must not be shown an empty one."""
    sid = Character(id="c.sid", exalt_type="Sidereal", caste="journeys")
    assert _panel_titled(_traits(ruleset, sid), "Astrological Colleges") is not None
    solar = Character(id="c.s", exalt_type="Solar", caste="dawn")
    assert _panel_titled(_traits(ruleset, solar), "Astrological Colleges") is None


def test_a_new_college_row_defaults_to_the_characters_own_house(qtbot, ruleset):
    """It counts toward the own-house minimum immediately rather than landing the
    character in violation of a budget they have not spent yet."""
    char = Character(id="c.sid", exalt_type="Sidereal", caste="journeys")
    page = _traits(ruleset, char)
    qtbot.addWidget(page)
    page.add_college()
    assert len(char.colleges) == 1
    college = ruleset.colleges[char.colleges[0].college_id]
    assert college.house == char.caste


def test_a_college_row_can_be_reduced_to_zero(qtbot, ruleset):
    """⚠ Colleges can be REDUCED — a usability escape hatch, not a printed rule
    (docs/status/edit-xp-merge.md). The track's floor is 0, not 1."""
    from exalted_builder.qt.editor import DotTrack
    char = Character(id="c.sid", exalt_type="Sidereal", caste="journeys")
    page = _traits(ruleset, char)
    qtbot.addWidget(page)
    page.add_college()
    panel = _panel_titled(page, "Astrological Colleges")
    track = panel.findChild(DotTrack)
    assert track is not None and track._lo == 0


def test_an_off_catalogue_college_id_keeps_its_own_row(qtbot, ruleset):
    """⚠ An old save naming a college that no longer exists must still show that id —
    snapping the row to another college would silently rewrite the character."""
    from exalted_builder.models.character import CollegeRating
    char = Character(id="c.sid", exalt_type="Sidereal", caste="journeys")
    char.colleges = [CollegeRating(college_id="college.not-a-real-id", rating=2)]
    page = _traits(ruleset, char)
    qtbot.addWidget(page)
    panel = _panel_titled(page, "Astrological Colleges")
    combo = panel.findChild(QComboBox)
    assert combo.currentText() == "college.not-a-real-id"
    assert char.colleges[0].college_id == "college.not-a-real-id"


def test_removing_a_college_drops_that_row(qtbot, ruleset):
    from exalted_builder.models.character import CollegeRating
    char = Character(id="c.sid", exalt_type="Sidereal", caste="journeys")
    ids = list(ruleset.colleges)[:2]
    char.colleges = [CollegeRating(college_id=cid, rating=1) for cid in ids]
    page = _traits(ruleset, char)
    qtbot.addWidget(page)
    page.remove_college(0)
    assert [cr.college_id for cr in char.colleges] == ids[1:]


# --------------------------------------------------------------------------- #
# Training Camp & Calling
# --------------------------------------------------------------------------- #

def _illuminated(ruleset, camp="kether-rock", **kw):
    """A legal Illuminated Solar: Kether Rock / Deacon, meeting every camp floor
    (p.89). Mirrors tests/test_illuminated.py's fixture."""
    A = AbilityName
    abilities = {A.BRAWL: 1, A.ENDURANCE: 1, A.MEDICINE: 1, A.MELEE: 2,
                 A.PRESENCE: 1, A.RESISTANCE: 1, A.SURVIVAL: 3}
    abilities.update(kw.pop("abilities", {}))
    camp_def = ruleset.camps[camp]
    data = dict(id="ill", name="Illuminated", exalt_type="Solar", caste="dawn",
                origin="illuminated", camp=camp_def.id, calling="deacon",
                essence_rating=3, abilities=abilities,
                granted_charms=kw.pop("granted_charms", list(camp_def.granted_charms)))
    data.update(kw)
    return Character(**data)


def test_the_camp_panel_appears_only_for_an_origin_that_uses_camps(qtbot, ruleset):
    """Driven by the BUDGET via build_camp_view, so no splat or origin is named in the
    widget layer and no other splat grows an empty panel."""
    page = _identity(ruleset, _illuminated(ruleset))
    assert _named(page, "camp.camp", QComboBox) is not None
    plain = Character(id="c.s", exalt_type="Solar", caste="dawn")
    assert _named(_identity(ruleset, plain), "camp.camp", QComboBox) is None


def test_changing_the_camp_reseeds_the_package_and_clears_a_stale_calling(qtbot, ruleset):
    """The camp determines both the Calling list and the free Charms, so switching must
    not leave the old camp's Calling or grants behind."""
    char = _illuminated(ruleset)
    page = _identity(ruleset, char)
    qtbot.addWidget(page)
    other = next(cid for cid in ruleset.camps
                 if cid != char.camp
                 and ruleset.camps[cid].exalt_type == ruleset.camps[char.camp].exalt_type)
    page.set_camp(other)
    assert char.camp == other
    assert set(char.granted_charms) == set(ruleset.camps[other].granted_charms)
    assert char.calling in {c.id for c in ruleset.callings_for(other)} or not \
        ruleset.callings_for(other)


def test_the_camp_freezes_at_the_lock_but_stays_readable(qtbot, ruleset):
    char = _illuminated(ruleset)
    lifecycle.lock_chargen(char, ruleset)
    page = _identity(ruleset, char)
    qtbot.addWidget(page)
    combo = _named(page, "camp.camp", QComboBox)
    assert combo is not None and not combo.isEnabled()


def test_a_category_choice_draws_both_controls(qtbot, ruleset):
    """⚠ The Tabernacle package is "two Charms from ONE of four martial arts" (p.90) —
    choosing the STYLE is only half of it, so a style select alone is an incomplete
    control."""
    from PySide6.QtWidgets import QListWidget
    char = _illuminated(ruleset, camp="sequestered-tabernacle", calling="exemplar",
                        abilities={AbilityName.MARTIAL_ARTS: 4})
    page = _identity(ruleset, char)
    qtbot.addWidget(page)
    assert _named(page, "camp.choice.0", QComboBox) is not None
    page.set_camp_choice(0, _named(page, "camp.choice.0", QComboBox).itemData(0)
                         or list(ruleset.camps["sequestered-tabernacle"]
                                 .granted_charm_choices[0].from_categories)[0])
    assert _named(page, "camp.charms.0", QListWidget) is not None


def test_over_picking_a_camp_package_is_refused_and_the_control_snaps_back(qtbot, ruleset):
    """⚠ The package is exactly `pick` Charms. Silently truncating would misreport the
    grant, so the write is refused — and the caller must BOTH warn and redraw, or the
    control keeps showing a selection the character does not hold."""
    warnings = []
    char = _illuminated(ruleset, camp="sequestered-tabernacle", calling="exemplar",
                        abilities={AbilityName.MARTIAL_ARTS: 4})
    page = IdentityPage(ruleset, EditorContext(char),
                        notify=lambda text, kind="info": warnings.append((text, kind)),
                        on_theme_change=lambda: None)
    qtbot.addWidget(page)
    cv = ruleset.camps["sequestered-tabernacle"].granted_charm_choices[0]
    category = list(cv.from_categories)[0]
    page.set_camp_choice(0, category)
    pool = [c.id for c in ruleset.charms.values() if c.category == category]
    held_before = list(char.granted_charms)
    assert len(pool) > cv.pick, "the style pool is too small to over-pick"
    page.set_camp_choice_charms(0, pool[:cv.pick + 1])
    assert warnings and warnings[-1][1] == "warning"
    assert "grants only" in warnings[-1][0], warnings
    assert char.granted_charms == held_before, "an over-pick was written anyway"


def test_a_camp_with_no_calling_does_not_title_the_panel_after_one(qtbot, ruleset):
    """Cult p.96 gives a Dragon-Blooded a camp but no Calling — the heading follows what
    the panel CONTAINS rather than naming an absent control."""
    from exalted_builder.qt.editor import _Panel
    A = AbilityName
    char = Character(id="cdb", name="Cult DB", exalt_type="Dragon-Blooded",
                     caste="fire", origin="illuminated", camp="kether-rock-db",
                     calling="", essence_rating=2,
                     abilities={A.BRAWL: 1, A.ENDURANCE: 1, A.MEDICINE: 1, A.MELEE: 2,
                                A.PRESENCE: 1, A.RESISTANCE: 1, A.SURVIVAL: 3},
                     granted_charms=list(ruleset.camps["kether-rock-db"].granted_charms))
    page = _identity(ruleset, char)
    qtbot.addWidget(page)
    assert _named(page, "camp.camp", QComboBox) is not None
    assert _named(page, "camp.calling", QComboBox) is None
    assert _panel_titled(page, "Training Camp & Calling") is None
    assert _panel_titled(page, "Training Camp") is not None


# --------------------------------------------------------------------------- #
# camp choices
# --------------------------------------------------------------------------- #

def test_an_unresolved_choice_does_not_announce_a_pick(qtbot, ruleset):
    """⚠ Qt has no empty state for a combo: given a value that is not among the keys it
    sits on index 0, so the control ANNOUNCES a pick the character does not hold.

    FOUND IN THE CLICK-THROUGH. The camp style select displayed the first martial art
    with no Charm list beneath it, which read as "a style is chosen and its Charms
    failed to load" — the character had simply not resolved the choice. Every offscreen
    test passed, because the MODEL was right the whole time."""
    char = _illuminated(ruleset, camp="sequestered-tabernacle", calling="exemplar",
                        abilities={AbilityName.MARTIAL_ARTS: 4})
    from exalted_builder.engine.camp import build_camp_view
    assert not any(c in char.granted_charms
                   for o in build_camp_view(ruleset, char).choices[0].options
                   for c in o.charm_ids), "fixture already resolved the choice"
    page = _identity(ruleset, char)
    qtbot.addWidget(page)
    combo = _named(page, "camp.choice.0", QComboBox)
    assert combo.currentData() is None, (
        f"an unresolved style choice displays {combo.currentText()!r}")


def test_a_resolved_choice_carries_no_blank_option(qtbot, ruleset):
    """The placeholder row exists only while the value is missing — a resolved control
    must not offer "— choose one —" as something you can go back to."""
    char = _illuminated(ruleset, camp="sequestered-tabernacle", calling="exemplar",
                        abilities={AbilityName.MARTIAL_ARTS: 4})
    page = _identity(ruleset, char)
    qtbot.addWidget(page)
    category = list(ruleset.camps["sequestered-tabernacle"]
                    .granted_charm_choices[0].from_categories)[0]
    page.set_camp_choice(0, category)
    combo = _named(page, "camp.choice.0", QComboBox)
    assert combo.currentData() == category
    assert all(combo.itemData(i) is not None for i in range(combo.count()))


def test_resolving_the_style_opens_the_charm_list(qtbot, ruleset):
    """The "Which N?" list shows when a style is chosen."""
    from PySide6.QtWidgets import QListWidget
    char = _illuminated(ruleset, camp="sequestered-tabernacle", calling="exemplar",
                        abilities={AbilityName.MARTIAL_ARTS: 4})
    page = _identity(ruleset, char)
    qtbot.addWidget(page)
    assert _named(page, "camp.charms.0", QListWidget) is None
    category = list(ruleset.camps["sequestered-tabernacle"]
                    .granted_charm_choices[0].from_categories)[0]
    page.set_camp_choice(0, category)
    assert _named(page, "camp.charms.0", QListWidget) is not None


def test_a_camp_without_a_calling_does_not_hold_an_empty_column_open(qtbot, ruleset):
    """⚠ FOUND IN THE CLICK-THROUGH. A Cult Dragon-Blooded has a camp and no Calling
    (p.96); the two-column panel held its right half open and empty, which reads as
    something failing to load. Asserts the SHAPE — the camp column is a direct child of
    the panel body, not one side of a splitter row."""
    from exalted_builder.qt.editor import _Panel
    A = AbilityName
    char = Character(id="cdb", name="Cult DB", exalt_type="Dragon-Blooded",
                     caste="fire", origin="illuminated", camp="kether-rock-db",
                     calling="", essence_rating=2,
                     granted_charms=list(ruleset.camps["kether-rock-db"].granted_charms))
    for ability, rating in {A.BRAWL: 1, A.ENDURANCE: 1, A.MEDICINE: 1, A.MELEE: 2,
                            A.PRESENCE: 1, A.RESISTANCE: 1, A.SURVIVAL: 3}.items():
        char.abilities[ability] = rating
    page = _identity(ruleset, char)
    qtbot.addWidget(page)
    panel = _panel_titled(page, "Training Camp")
    assert panel is not None
    from PySide6.QtWidgets import QHBoxLayout
    body = panel.body()
    two_col = [body.itemAt(i).layout() for i in range(body.count())
               if isinstance(body.itemAt(i).layout(), QHBoxLayout)
               and body.itemAt(i).layout().count() == 2]
    assert not two_col, "the panel still builds a two-column row with nothing in one"


def test_an_illuminated_solar_still_gets_both_columns(qtbot, ruleset):
    """The negative control for the above — the single-column path must not swallow the
    Calling for a character who has one."""
    page = _identity(ruleset, _illuminated(ruleset))
    qtbot.addWidget(page)
    assert _named(page, "camp.calling", QComboBox) is not None


# --------------------------------------------------------------------------- #
# the _combo contract
# --------------------------------------------------------------------------- #
# ⚠ These two were nearly LOST. The original was written against the Specialties
# panel's Ability dropdown; when specialties moved under their Abilities that dropdown
# went away, and deleting the test with it would have retired a live trap — `_combo`
# still carries enum keys for the Virtue Flaw and the camp selects. Rebuilt on a
# synthetic subject so the next surface to move cannot take it down again.

def test_a_combo_hands_back_the_key_object_not_a_qt_degraded_copy(qtbot, ruleset):
    """⚠ Qt stores item data as a QVariant, and a `str`-valued Enum comes back out of
    `currentData()` as a plain `str`. `Character` has no `validate_assignment`, so a
    handler writing that onto an enum-typed field succeeds SILENTLY and fails later at
    the first `.value`. `_combo` indexes the caller's own dict to avoid it."""
    got = []
    page = _traits(ruleset, Character(id="c.s", exalt_type="Solar", caste="dawn"))
    qtbot.addWidget(page)
    options = {v: _label_of(v) for v in VirtueName}
    combo = page._combo(options, VirtueName.COMPASSION, frozen=False,
                        on_change=got.append)
    combo.setCurrentIndex(list(options).index(VirtueName.VALOR))
    assert got == [VirtueName.VALOR]
    assert type(got[0]) is VirtueName, f"degraded to {type(got[0]).__name__}"


def test_a_combo_placeholder_appears_only_while_the_value_is_missing(qtbot, ruleset):
    """The other half of the contract: Qt has no empty state for a combo, so an unset
    value must get an explicit blank rather than silently sitting on index 0."""
    page = _traits(ruleset, Character(id="c.s", exalt_type="Solar", caste="dawn"))
    qtbot.addWidget(page)
    options = {v: _label_of(v) for v in VirtueName}
    unset = page._combo(options, None, frozen=False, on_change=lambda _v: None,
                        placeholder="— none —")
    assert unset.currentData() is None and unset.currentText() == "— none —"
    setv = page._combo(options, VirtueName.VALOR, frozen=False,
                       on_change=lambda _v: None, placeholder="— none —")
    # ⚠ Assert the INDEX, not `currentData()`. currentData is still the degraded copy
    # — Qt gives no way around that — which is the whole reason `_combo` resolves the
    # key by index instead. An identity assertion on currentData fails here even
    # though the widget is correct, and this test caught exactly that mistake.
    assert setv.currentIndex() == list(options).index(VirtueName.VALOR)
    assert setv.count() == len(options), "a resolved combo still carries a blank row"


def _label_of(value) -> str:
    return value.value.replace("_", " ").title()


# --------------------------------------------------------------------------- #
# PG p.114 — the human ceiling, explained in-world
# --------------------------------------------------------------------------- #

def _mastery_mortal(cid: str) -> Character:
    """A mortal whose Essence pool is unlocked and whose CAP the Merits raise to 3."""
    from exalted_builder.models.character import MeritFlawPurchase
    char = Character(id=cid, exalt_type="Mortal", caste="", origin="heroic",
                     essence_rating=1)
    char.abilities[AbilityName.MARTIAL_ARTS] = 3
    char.abilities[AbilityName.OCCULT] = 3
    char.merits_flaws = [MeritFlawPurchase(merit_id="thaum.essence-awareness"),
                         MeritFlawPurchase(merit_id="thaum.essence-mastery")]
    return char


def _ceiling_note(page) -> str:
    from PySide6.QtWidgets import QLabel
    label = page.findChild(QLabel, "essence.mortal_ceiling")
    return label.text() if label is not None else ""


def test_a_mortal_at_the_human_ceiling_is_told_why(ruleset, qtbot):
    """PG p.114 — the one Merit-raised cap the book explains in-world rather than
    mechanically. Without it the dot track simply stops at 3 and nothing on screen says
    why the next pip does nothing; the webapp has had the line since Mortals shipped."""
    char = _mastery_mortal("c.ceiling")
    char.essence_rating = 3
    page = _traits(ruleset, char)
    qtbot.addWidget(page)
    assert "become gods" in _ceiling_note(page)


def test_the_ceiling_note_fires_only_at_the_ceiling(ruleset, qtbot):
    """The same mortal below the cap has not hit the wall — the note is tied to the
    ceiling, not to the splat."""
    page = _traits(ruleset, _mastery_mortal("c.below"))       # essence 1
    qtbot.addWidget(page)
    assert _ceiling_note(page) == ""


def test_the_ceiling_note_does_not_fire_for_an_awareness_only_mortal(ruleset, qtbot):
    """⚠ The trigger is `essence_cap_override`, not "the pool is unlocked". Essence
    Awareness alone leaves the cap at 1, thus a mortal clicked to 3 is at an ILLEGAL
    rating, and the god-transition clause must not take the blame."""
    from exalted_builder.models.character import MeritFlawPurchase
    char = Character(id="c.aware", exalt_type="Mortal", caste="", origin="heroic")
    char.abilities[AbilityName.OCCULT] = 3
    char.merits_flaws = [MeritFlawPurchase(merit_id="thaum.essence-awareness")]
    char.essence_rating = 3
    page = _traits(ruleset, char)
    qtbot.addWidget(page)
    assert _ceiling_note(page) == ""


def test_the_ceiling_note_is_a_mortals_only_clause(ruleset, qtbot):
    """⚠ The predicate checks the SPLAT as well as the cap, and the check is
    LOAD-BEARING — "True, not applicable" outside its subject is a grant waiting to
    happen.

    God-Blooded is the real subject: its printed Essence cap is 1, which is the
    condition `engine/merits.py` raises to 3, so a God-Blood holding Essence Mastery
    carries the same `essence_cap_override` a mortal does. The clause it would print
    says "mortals that exceed Essence 3 become gods" — of a character who is already
    part god.

    ⚠ This test named a SOLAR first and passed against the defect: a Solar has no
    override at all, so removing the splat check changed nothing and the control was
    green either way."""
    from exalted_builder.models.character import MeritFlawPurchase
    char = Character(id="c.gb", exalt_type="God-Blooded", caste="", essence_rating=3)
    char.abilities[AbilityName.OCCULT] = 3
    char.merits_flaws = [MeritFlawPurchase(merit_id="thaum.essence-awareness"),
                         MeritFlawPurchase(merit_id="thaum.essence-mastery")]
    from exalted_builder.engine import merits
    assert merits.merits_and_flaws_calc(ruleset, char).essence_cap_override == 3, \
        "the subject must actually carry the override, or this proves nothing"
    page = _traits(ruleset, char)
    qtbot.addWidget(page)
    assert _ceiling_note(page) == ""


# --------------------------------------------------------------------------- #
# the trait reference ⓘ (core ch.4 text)
# --------------------------------------------------------------------------- #

def _info_buttons(page):
    return [b for b in page.findChildren(QPushButton)
            if b.toolTip() == "What this rating means (core rulebook)"]


def test_traits_page_offers_an_info_button_on_every_rated_trait(ruleset, qtbot):
    # 9 Attributes + 25 Abilities (Craft included, per-focus though it is) + 4 Virtues.
    char = Character(id="c.info", exalt_type="Solar", caste="dawn")
    page = _traits(ruleset, char)
    qtbot.addWidget(page)
    assert len(_info_buttons(page)) == 38


def test_the_info_button_disappears_without_trait_text(ruleset, qtbot):
    """The negative control for the button's own switch: the feature is optional data,
    so a ruleset lacking the file must render no ⓘ rather than an empty dialog."""
    char = Character(id="c.noinfo", exalt_type="Solar", caste="dawn")
    page = _traits(ruleset.model_copy(update={"trait_descriptions": None}), char)
    qtbot.addWidget(page)
    assert _info_buttons(page) == []


def test_the_trait_dialog_shows_the_ladder_and_bolds_the_characters_rung(ruleset, qtbot):
    from PySide6.QtWidgets import QLabel
    from exalted_builder.qt.editor import _build_trait_dialog

    info = viewmod.attribute_info(ruleset, AttributeName.STRENGTH, 3)
    dialog = _build_trait_dialog(None, info, "#000000")
    qtbot.addWidget(dialog)
    texts = [w.text() for w in dialog.findChildren(QLabel)]
    assert "Doughty laborer" in " ".join(texts)
    bolded = [w.text() for w in dialog.findChildren(QLabel)
              if "font-weight:700" in w.styleSheet() and w.text().startswith("Good:")]
    assert len(bolded) == 1, "exactly the character's own rung is bolded"


def test_switching_exalt_type_clears_the_previous_upbringing(qtbot, ruleset):
    char = Character(id="db", exalt_type="Dragon-Blooded", caste="air", origin="lookshy",
                     upbringing="foreign", essence_rating=2)
    page = _identity(ruleset, char)
    qtbot.addWidget(page)
    page.set_exalt_type("Mortal")
    assert not char.upbringing and not char.caste
    assert char.essence_rating == 1
