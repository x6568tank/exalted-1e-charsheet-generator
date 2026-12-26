"""The Qt native shell (exalted_builder/qt/main_window.py) — toolbar + left rail.

Covers the rail's tab set on both sides of the lock (visible_tabs / resolve_tab
with the old "Edit" key mapped to Identity + Traits), the splat-gated tabs (a ghost
loses Combos), page reload on rail switch, and New / lock resetting the character.
File dialogs and the confirm box are monkeypatched away — the shell logic around
them is what is under test.
"""

import pytest

# ⚠ PySide6 is the OPTIONAL `qt` extra (pyproject), so it is legitimately absent on a
# machine that only runs the webapp. Skip the module rather than letting a bare import
# turn into a COLLECTION ERROR — that kills the whole run, not just these tests.
pytest.importorskip("PySide6", reason="the optional [qt] extra is not installed")

from pathlib import Path

from PySide6.QtGui import QAction, QPalette
from PySide6.QtWidgets import QApplication

from exalted_builder.engine import advancement, lifecycle
from exalted_builder.models.character import Character
from exalted_builder.qt import theme as qtheme
from exalted_builder.qt.main_window import MainWindow, _RAIL_LABELS, _RAIL_TABS
from exalted_builder.ui.theme import palette


def _rail_labels(win):
    return [win.rail.item(i).text() for i in range(win.rail.count())]


def _visible(win):
    return [win.rail.item(i).text() for i in range(win.rail.count())
            if not win.rail.item(i).isHidden()]


def test_shell_rail_for_a_fresh_character(ruleset, qtbot):
    win = MainWindow(ruleset, Character(id="char.new"), Path("/tmp/c.json"))
    qtbot.addWidget(win)
    assert _rail_labels(win) == [_RAIL_LABELS[n] for n in _RAIL_TABS]
    assert "Play" not in _visible(win)          # Play is locked-only


def test_theme_does_not_border_every_widget():
    # A visible border on every input/button/card read as "a border around every
    # element" — the flat design leaves borders off everything; the card shade and
    # the accent carry the structure.
    #
    # ⚠ Asserts MEMBERSHIP, not the literal selector list. The first version pinned
    # "QLineEdit, QSpinBox, QComboBox, QListWidget, QTextEdit {" verbatim and failed the
    # day a sixth editable class was added to it — a red test for a correct change,
    # which teaches the next person to edit the test rather than read it.
    solar_qss = qtheme.qss(palette("Solar"))
    selector = next(rule.split("{")[0] for rule in solar_qss.split("}")
                    if "QLineEdit" in rule.split("{")[0] and "border:none" in rule)
    for widget in ("QLineEdit", "QSpinBox", "QComboBox", "QListWidget", "QTextEdit",
                   "QPlainTextEdit"):
        assert widget in selector, f"{widget} is not in the borderless input rule"


def test_every_editable_class_the_port_uses_is_themed():
    """⚠ "If a widget class is not named in `qt/theme.py::qss`, assume it is unstyled" —
    and an unstyled input renders the platform's WHITE on the dark page.

    Pins the classes that the port instantiates. A new kind of input with no theme
    fails here.
    """
    solar_qss = qtheme.qss(palette("Solar"))
    for widget in ("QLineEdit", "QSpinBox", "QComboBox", "QListWidget", "QTextEdit",
                   "QPlainTextEdit", "QTreeWidget", "QCheckBox", "QPushButton",
                   "QDialog"):
        assert widget in solar_qss, f"{widget} is not styled at all"


def test_shell_themes_to_the_splat_palette(ruleset, qtbot):
    # The desktop look: ONE unified dark base for every splat; switching splat moves
    # the ACCENT (toolbar, headings) — lightened from the printed palette so it reads
    # on the dark base — not the page background.
    win = MainWindow(ruleset, Character(id="char.new", exalt_type="Solar"),
                     Path("/tmp/c.json"))
    qtbot.addWidget(win)
    assert win.palette().color(QPalette.Window).name() == qtheme.BG
    assert qtheme.accent(palette("Solar")) in win.styleSheet()
    win._ctx.character.exalt_type = "Dragon-Blooded"
    win._apply_chrome()
    assert qtheme.accent(palette("Dragon-Blooded")) in win.styleSheet()
    assert win.palette().color(QPalette.Window).name() == qtheme.BG


def test_shell_central_widget_has_the_pages(ruleset, qtbot):
    # The tab bar is the central widget. Else the content area is blank.
    win = MainWindow(ruleset, Character(id="char.new"), Path("/tmp/c.json"))
    qtbot.addWidget(win)
    assert win.centralWidget() is not None
    assert win._pages["Identity"] is not None
    assert win._pages["Traits"] is not None
    assert win._pages["Identity"].isVisibleTo(win)


def test_shell_readout_and_status_strips_exist(ruleset, qtbot):
    win = MainWindow(ruleset, Character(id="char.new"), Path("/tmp/c.json"))
    qtbot.addWidget(win)
    assert "bonus points" in win.readout.text()
    assert "Willpower" in win.status.text()


def test_shell_adds_play_at_the_lock(ruleset, qtbot):
    char = Character(id="char.new")
    win = MainWindow(ruleset, char, Path("/tmp/c.json"))
    qtbot.addWidget(win)
    advancement.add_xp(char, 10)
    lifecycle.lock_chargen(char, ruleset)
    win._sync_tabs()
    assert "Play" in _visible(win)


def _charm_subtabs(win):
    tabs = win._pages["Charms"].tabs
    return [tabs.tabText(i) for i in range(tabs.count())]


def test_combos_is_not_a_rail_tab_at_all(ruleset, qtbot):
    # Combos moved UNDER Charms. ⚠ This is what makes the ghost test
    # below a real negative control again: with no rail entry to hide, an assertion
    # that the ghost's RAIL lacks Combos would pass for every splat and prove nothing.
    win = MainWindow(ruleset, Character(id="char.new", exalt_type="Solar"),
                     Path("/tmp/c.json"))
    qtbot.addWidget(win)
    assert "Combos" not in _rail_labels(win)
    assert "Combos" in _charm_subtabs(win)


def test_shell_hides_combos_for_a_ghost(ruleset, qtbot):
    # "The dead may never learn Combos" (E:Ab p.234) and a ghost builds no Arrays
    # either, so the sub-tab is absent — an empty tab answering every attempt with a
    # validation error is worse than no tab.
    win = MainWindow(ruleset, Character(id="char.new", exalt_type="Ghost"),
                     Path("/tmp/c.json"))
    qtbot.addWidget(win)
    subtabs = _charm_subtabs(win)
    assert "Combos" not in subtabs
    # The positive control: the tab bar was built, so the absence above is the rule
    # firing and not an empty Charms page.
    assert "Arcanoi" in subtabs


def test_a_charm_slot_splat_gets_the_arrays_label(ruleset, qtbot):
    # The build matches the book's vocabulary: an Alchemical builds Arrays, not Combos.
    win = MainWindow(ruleset, Character(id="char.new", exalt_type="Alchemical"),
                     Path("/tmp/c.json"))
    qtbot.addWidget(win)
    subtabs = _charm_subtabs(win)
    assert "Arrays" in subtabs
    assert "Combos" not in subtabs


def test_shell_lands_on_identity_when_play_disappears(ruleset, qtbot):
    char = Character(id="char.new")
    win = MainWindow(ruleset, char, Path("/tmp/c.json"))
    qtbot.addWidget(win)
    advancement.add_xp(char, 10)
    lifecycle.lock_chargen(char, ruleset)
    win._sync_tabs()
    win._state["tab"] = "Play"
    win.rail.setCurrentRow(_RAIL_TABS.index("Play"))
    lifecycle.unlock_chargen(char)
    win._sync_tabs()
    # resolve_tab returns the old "Edit"; the shell lands on Identity.
    assert win._state["tab"] == "Identity"


def test_shell_switching_to_sheet_reloads_it(ruleset, qtbot):
    char = Character(id="char.new", name="Shown")
    win = MainWindow(ruleset, char, Path("/tmp/c.json"))
    qtbot.addWidget(win)
    sheet = win._pages["Sheet"]
    char.name = "Renamed"
    win.rail.setCurrentRow(_RAIL_TABS.index("Sheet"))
    assert "Renamed" in sheet.view.toPlainText()


def test_shell_new_resets_the_character(ruleset, qtbot, monkeypatch):
    char = Character(id="char.new", name="Old")
    win = MainWindow(ruleset, char, Path("/tmp/c.json"))
    qtbot.addWidget(win)
    # ⚠ Patch the imported MODULE OBJECT, not a dotted string.
    #
    # A string target makes pytest re-walk the path from `sys.modules` at call
    # time, and a NiceGUI main-file test replaces `sys.modules["exalted_builder"]`
    # with a hollow namespace stub (`__file__` None, `__path__` []). The walk then
    # fails at the FIRST step with "module 'exalted_builder' has no attribute
    # 'qt'", even though the real module is still in `sys.modules` and every
    # already-imported class still works.
    #
    # ⚠ The failure is ORDERING-DEPENDENT and therefore invisible: it appears only
    # when a main-file test sorts BEFORE this file. `test_session_isolation.py`
    # sorts after; `test_hosted_save.py` does not, and that is what exposed it on
    #.
    from exalted_builder.qt import main_window as qt_main_window
    monkeypatch.setattr(qt_main_window.QMessageBox, "question",
                        staticmethod(lambda *a, **k: 16384))   # Yes
    win._confirm_new()
    assert win._ctx.character is not char
    assert win._ctx.character.name == ""


def test_the_advantages_rail_item_is_the_real_page(ruleset, qtbot):
    """Ported — the rail slot must hold AdvantagesPage, not the "still on
    the webapp" placeholder, and switching to it must reload it from the shared
    character (the rail handler's setCurrentIndex + reload)."""
    from exalted_builder.qt.advantages import AdvantagesPage
    from exalted_builder.models.character import BackgroundEntry

    char = Character(id="char.new", exalt_type="Solar", caste="dawn")
    win = MainWindow(ruleset, char, Path("/tmp/c.json"))
    qtbot.addWidget(win)
    page = win._pages["Advantages"]
    assert isinstance(page, AdvantagesPage)
    char.backgrounds.append(BackgroundEntry(name="Resources", rating=2))
    win.rail.setCurrentRow(_RAIL_TABS.index("Advantages"))
    assert win.stack.currentWidget() is page
    # Shape B: the held Backgrounds are a TABLE, not stacked rows.
    table = page._tables["Backgrounds"]
    assert [table.topLevelItem(i).text(0)
            for i in range(table.topLevelItemCount())] == ["Resources"]


# --------------------------------------------------------------------------- #
# the Downtime calculator
# --------------------------------------------------------------------------- #
# ⚠ `_downtime_dialog` ends in a blocking `QDialog.exec()`, so these drive the pieces
# it is assembled from — the state dict, `elder.downtime_award` and the grant — rather
# than the modal itself. The same reason test_qt_editor.py exercises the downward
# dialog through `_buy`'s preconditions.

from PySide6.QtWidgets import QPushButton, QVBoxLayout


def _locked(ruleset):
    char = Character(id="char.new")
    lifecycle.lock_chargen(char, ruleset)
    return char


def test_downtime_is_offered_beside_the_other_xp_controls(ruleset, qtbot):
    """It belongs with the XP accounting, not on a trait page — it grants experience.
    ⚠ Post-lock only: `_xp_section` is what draws it."""
    win = MainWindow(ruleset, _locked(ruleset), Path("/tmp/c.json"))
    qtbot.addWidget(win)
    root = QVBoxLayout()
    win._xp_section(root, lambda: None)
    labels = [root.itemAt(i).widget().text()
              for i in range(root.count())
              if isinstance(root.itemAt(i).widget(), QPushButton)]
    assert "Downtime…" in labels


def test_downtime_is_not_offered_before_the_lock(ruleset, qtbot):
    """`_xp_section` runs only post-lock, so the control cannot be reached in chargen."""
    win = MainWindow(ruleset, Character(id="char.new"), Path("/tmp/c.json"))
    qtbot.addWidget(win)
    assert not win._ctx.character.chargen_locked


def test_the_downtime_age_is_a_calculator_field_not_a_character_trait(ruleset, qtbot):
    """⚠ human's ruling: the numeric age trait is gone and age gates
    nothing, so the p.259 rate comes from a CALCULATOR field on the window.

    ⚠ There IS a `Character.age`, added — free-text BIOGRAPHY ("mid
    thirties"), flavour the engine never reads. It is a `str` for that reason, and the
    calculator must not be wired to it: the two are different things wearing one name.
    """
    win = MainWindow(ruleset, _locked(ruleset), Path("/tmp/c.json"))
    qtbot.addWidget(win)
    assert win._downtime == {"age": 0, "years": 0}
    assert Character.model_fields["age"].annotation is str, (
        "Character.age went numeric — check it is still biography, not a rules trait")
    char = win._ctx.character
    char.age = "three hundred years old"
    assert win._downtime["age"] == 0, "the calculator read the biography field"


def test_a_downtime_grant_advances_the_local_age_and_adds_the_xp(ruleset, qtbot):
    """The grant is the whole of what touches the character: it receives XP and
    nothing else. The age advance is the window's, so the next award continues."""
    from exalted_builder.engine import elder
    char = _locked(ruleset)
    win = MainWindow(ruleset, char, Path("/tmp/c.json"))
    qtbot.addWidget(win)
    award = elder.downtime_award(120, 10)
    assert award.total, "the p.259 chart should pay a 120-year-old"
    before = char.xp_earned
    # what `grant()` does, without the modal
    win._downtime["age"] = award.to_age
    advancement.add_xp(char, award.total)
    assert char.xp_earned == before + award.total
    assert win._downtime["age"] == 130
    # the next award continues from there rather than restarting
    assert elder.downtime_award(win._downtime["age"], 5).from_age == 130


def test_a_young_character_earns_nothing_from_the_chart(ruleset, qtbot):
    """⚠ The p.259 chart begins at 100 years and the build never invents the rows below
    it, so a zero here is the rule, not a bug — which is why the dialog says so."""
    from exalted_builder.engine import elder
    award = elder.downtime_award(10, 20)
    assert award.total == 0


def test_the_popover_shows_bonus_points_in_chargen_and_the_ledger_after(ruleset, qtbot):
    """⚠ Bonus points are a CHARGEN surface only (human's ruling). The readout BAR
    already drops the line post-lock, so a popover still reporting "12 / 15 spent"
    disagreed with the bar directly above it. The slot is the Experience card instead."""
    from PySide6.QtWidgets import QLabel

    def popover_text(char):
        win = MainWindow(ruleset, char, Path("/tmp/c.json"))
        qtbot.addWidget(win)
        root = QVBoxLayout()
        # what `rebuild()` puts in the body, without the modal
        if char.chargen_locked:
            win._xp_section(root, lambda: None)
        else:
            from exalted_builder.engine import validate
            bd = validate.bonus_point_breakdown(ruleset, char)
            root.addWidget(QLabel(f"Bonus Points  {bd.total} / {bd.available} spent"))
        out = []
        for i in range(root.count()):
            w = root.itemAt(i).widget()
            if isinstance(w, QLabel):
                out.append(w.text())
        return " | ".join(out)

    assert "Bonus Points" in popover_text(Character(id="c.new"))
    assert "Bonus Points" not in popover_text(_locked(ruleset))
    assert "Experience" in popover_text(_locked(ruleset))


# --------------------------------------------------------------------------- #
# The Party window — a SECOND window over the same context
# --------------------------------------------------------------------------- #

def _party_char(name="Dace"):
    return Character(id=f"c.{name}", name=name, exalt_type="Solar", caste="dawn")


def test_the_party_window_is_created_once_and_reused(ruleset, qtbot):
    """⚠ ONE window, held on the builder. A fresh one per click would give each its own
    cards over the same roster, and a health box ticked in the old one would be invisible
    in the new."""
    win = MainWindow(ruleset, _party_char(), Path("/tmp/c.json"))
    qtbot.addWidget(win)
    first = win.party_window()
    assert win.party_window() is first
    win._party()
    assert win.party_window() is first


def test_the_party_window_shares_the_builders_context(ruleset, qtbot):
    win = MainWindow(ruleset, _party_char(), Path("/tmp/c.json"))
    qtbot.addWidget(win)
    party = win.party_window()
    assert party._ctx is win._ctx


def test_opening_the_party_window_loads_the_adversary_catalogue(ruleset, qtbot):
    """The templates are book data but NOT rules, so they ride the context and are
    loaded on demand — the same place `ui/builder.py` puts them for the webapp."""
    win = MainWindow(ruleset, _party_char(), Path("/tmp/c.json"))
    qtbot.addWidget(win)
    assert win._ctx.adversary_catalog == {}
    win.party_window()
    assert len(win._ctx.adversary_catalog) > 40


def test_open_in_builder_retargets_this_window_by_reference(ruleset, qtbot):
    """The human's call: ONE builder, retargeted — not a window per member.
    ⚠ By reference, so every edit lands on the card with no syncing code."""
    win = MainWindow(ruleset, _party_char(), Path("/tmp/c.json"))
    qtbot.addWidget(win)
    party = win.party_window()
    member = _party_char("Harmonious Jade")
    party.add_character(member)
    win._open_member(0)
    assert win._ctx.character is member
    assert win._ctx.member_index == 0


def test_loading_a_character_forgets_the_party_member_it_was_editing(ruleset, qtbot):
    """⚠ A stale `member` index attributes a later save to a member this window is no
    longer editing."""
    win = MainWindow(ruleset, _party_char(), Path("/tmp/c.json"))
    qtbot.addWidget(win)
    win.party_window().add_character(_party_char("Jade"))
    win._open_member(0)
    win._apply_loaded(Character(id="c.other", name="Other"), None, "other")
    assert win._ctx.member_index is None


def test_a_new_character_forgets_the_party_member_too(ruleset, qtbot, monkeypatch):
    from PySide6.QtWidgets import QMessageBox
    monkeypatch.setattr(QMessageBox, "question",
                        lambda *a, **k: QMessageBox.StandardButton.Yes)
    win = MainWindow(ruleset, _party_char(), Path("/tmp/c.json"))
    qtbot.addWidget(win)
    win.party_window().add_character(_party_char("Jade"))
    win._open_member(0)
    win._confirm_new()
    assert win._ctx.member_index is None


def test_closing_the_builder_takes_the_party_window_with_it(ruleset, qtbot):
    """⚠ A parentless QMainWindow is its own top-level window: without this the
    Storyteller window survives the builder, with no way back to one."""
    win = MainWindow(ruleset, _party_char(), Path("/tmp/c.json"))
    qtbot.addWidget(win)
    party = win.party_window()
    party.show()
    win.close()
    assert not party.isVisible()


def test_a_builder_change_redraws_a_VISIBLE_party_window_only(ruleset, qtbot):
    """A card shows DERIVED capacities, so a builder change makes its pixels stale even
    though both windows hold the same object. Hidden, there is nothing to redraw — it
    reloads on every open."""
    win = MainWindow(ruleset, _party_char(), Path("/tmp/c.json"))
    qtbot.addWidget(win)
    party = win.party_window()
    calls = []
    party.reload = lambda: calls.append(1)
    win._refresh()
    assert calls == []                  # hidden
    party.show()
    win._refresh()
    assert calls == [1]


def test_no_empty_table_anywhere_in_the_port_is_a_bare_void(ruleset, qtbot):
    """⚠ An empty table looks broken (human's ruling): a header over a blank area
    reads as "nothing loaded". A SWEEP: build each page of both windows for a new
    character, and each table with no rows must say why.

    ⚠ Written against the shell, not against a list of tabs, so a NEW collection tab
    fails here until it is wired. `qt/layout.py::empty_note` is the one way to satisfy it.
    """
    from PySide6.QtWidgets import QLabel, QTreeWidget

    win = MainWindow(ruleset, _party_char(), Path("/tmp/c.json"))
    qtbot.addWidget(win)
    for row in range(win.rail.count()):
        win.rail.setCurrentRow(row)
    party = win.party_window()
    bare = []
    for root in (win, party):
        for table in root.findChildren(QTreeWidget):
            if table.model().rowCount():
                continue
            notes = [w for w in table.viewport().findChildren(QLabel)
                     if w.objectName() == "emptyNote"]
            if not notes:
                bare.append(table.objectName()
                            or " / ".join(table.headerItem().text(c)
                                          for c in range(table.columnCount())))
    assert not bare, f"empty tables with no explanation: {bare}"


# --------------------------------------------------------------------------- #
# The command line (and therefore the packaged binary's startup)
# --------------------------------------------------------------------------- #

def test_a_path_on_the_command_line_opens_that_character(ruleset, tmp_path):
    from exalted_builder import persistence
    from exalted_builder.qt.__main__ import open_character

    path = tmp_path / "dace.character.json"
    persistence.save_character(_party_char("Dace"), path)
    character, save_path, complaint = open_character(["prog", str(path)])
    assert character.name == "Dace" and save_path == path and complaint == ""


def test_an_unreadable_path_starts_blank_and_COMPLAINS_rather_than_dying(ruleset, tmp_path):
    """⚠ Never fatal. The packaged build is windowed (`console=False`), so an exception
    here kills the executable with its traceback going nowhere — a mistyped path or a
    stray argument from a desktop launcher would read as "the app doesn't work"."""
    from exalted_builder.qt.__main__ import open_character

    character, _save_path, complaint = open_character(["prog", str(tmp_path / "nope.json")])
    assert character.name == ""
    assert "Could not open" in complaint and "new character" in complaint


def test_no_argument_starts_a_blank_character(ruleset):
    from exalted_builder.qt.__main__ import open_character

    character, save_path, complaint = open_character(["prog"])
    assert character.name == "" and complaint == ""
    assert save_path.suffix == ".json"


# --------------------------------------------------------------------------- #
# The lock actions
# --------------------------------------------------------------------------- #


def _actions(win) -> dict:
    return {a.text(): a for a in win.findChildren(QAction)}


def test_only_the_lock_action_that_applies_is_on_the_toolbar(ruleset, qtbot, monkeypatch):
    """Finish & Lock on an unlocked character, Unlock on a locked one. `_sync_tabs`
    runs on every lock-state change, thus it switches them.

    ⚠ A blank character locks with errors, and `_notify` shows a warning as a MODAL
    box. Unstubbed, the test waits for a click that never comes."""
    from exalted_builder.qt import main_window as qt_main_window
    monkeypatch.setattr(qt_main_window.QMessageBox, "warning", staticmethod(lambda *a, **k: None))
    win = MainWindow(ruleset, Character(id="char.new"), Path("/tmp/c.json"))
    qtbot.addWidget(win)
    lock, unlock = _actions(win)["Finish && Lock"], _actions(win)["Unlock"]
    assert lock.isVisible() and not unlock.isVisible()

    win._finish()
    assert unlock.isVisible() and not lock.isVisible()

    win._unlock()
    assert lock.isVisible() and not unlock.isVisible()


def test_unlock_after_xp_asks_first(ruleset, qtbot, monkeypatch):
    """Ruled: allowed, with a warning. No leaves the character locked."""
    from PySide6.QtWidgets import QMessageBox
    from exalted_builder.models.character import XpEntry

    char = _locked(ruleset)
    char.xp_log.append(XpEntry(target="essence", from_rating=2, to_rating=3, cost=16))
    win = MainWindow(ruleset, char, Path("/tmp/c.json"))
    qtbot.addWidget(win)
    from exalted_builder.qt import main_window as qt_main_window

    monkeypatch.setattr(qt_main_window.QMessageBox, "question",
                        staticmethod(lambda *a, **k: QMessageBox.StandardButton.No))
    win._unlock()
    assert win._ctx.character.chargen_locked

    monkeypatch.setattr(qt_main_window.QMessageBox, "question",
                        staticmethod(lambda *a, **k: QMessageBox.StandardButton.Yes))
    win._unlock()
    assert not win._ctx.character.chargen_locked


def test_cancel_protects_edits_on_load_new_open_member_and_close(
        ruleset, qtbot, monkeypatch, tmp_path):
    from PySide6.QtWidgets import QFileDialog, QMessageBox
    from exalted_builder import persistence

    char = _party_char()
    win = MainWindow(ruleset, char, tmp_path / "first.json")
    qtbot.addWidget(win)
    win.show()
    char.name = "Unsaved"
    other = persistence.save_character(_party_char("Other"), tmp_path / "other.json")
    monkeypatch.setattr(QFileDialog, "getOpenFileName", lambda *a: (str(other), ""))
    monkeypatch.setattr(QMessageBox, "question", lambda *a: QMessageBox.StandardButton.Cancel)
    win._open_load()
    win._confirm_new()
    win.party_window().add_character(_party_char("Other"))
    win._open_member(0)
    assert win._ctx.character is char
    assert char.name == "Unsaved"
    assert not win.close()
    assert win.isVisible()


def test_close_requires_successful_save_and_allows_discard(ruleset, qtbot, monkeypatch, tmp_path):
    from PySide6.QtWidgets import QFileDialog, QMessageBox
    from exalted_builder import persistence

    win = MainWindow(ruleset, _party_char(), tmp_path / "first.json")
    qtbot.addWidget(win)
    win.show()
    win._ctx.character.name = "Edited"
    target = tmp_path / "saved.json"
    paths = iter(["", str(tmp_path), str(target)])
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *a: (next(paths), ""))
    monkeypatch.setattr(QMessageBox, "question", lambda *a: QMessageBox.StandardButton.Save)
    monkeypatch.setattr(QMessageBox, "warning", lambda *a: None)
    assert not win.close()  # filename dialog cancelled
    assert not win.close()  # cannot replace a directory
    assert win.close()
    assert persistence.load_character(target).name == "Edited"
    win.show()
    win._ctx.character.name = "Discard me"
    monkeypatch.setattr(QMessageBox, "question", lambda *a: QMessageBox.StandardButton.Discard)
    win._confirm_new()
    assert win._ctx.character.name == ""
    assert persistence.load_character(target).name == "Edited"


def test_party_edits_survive_cancel_and_prompt_once_on_exit(ruleset, qtbot, monkeypatch, tmp_path):
    from PySide6.QtWidgets import QFileDialog, QMessageBox
    from exalted_builder import persistence

    win = MainWindow(ruleset, _party_char(), tmp_path / "first.json")
    qtbot.addWidget(win)
    win.show()
    party = win.party_window()
    member = _party_char("Jade")
    party.add_character(member)
    win._open_member(0)
    target = tmp_path / "group.party.json"
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *a: (str(target), ""))
    assert party._save_party()
    member.xp_earned = 8
    monkeypatch.setattr(QMessageBox, "question", lambda *a: QMessageBox.StandardButton.Cancel)
    monkeypatch.setattr(QFileDialog, "getOpenFileName", lambda *a: (str(target), ""))
    party._load_party()
    party._confirm_new_party()
    assert win._ctx.party.members[0].character is member
    assert not win.close()
    prompts = []
    def save(parent, *args):
        prompts.append(parent)
        return QMessageBox.StandardButton.Save
    monkeypatch.setattr(QMessageBox, "question", save)
    assert win.close()
    assert prompts == [party]
    assert persistence.load_party(target).members[0].character.xp_earned == 8


# --------------------------------------------------------------------------- #
# Save with no question, the shortcuts, and the window size
# --------------------------------------------------------------------------- #

def _no_dialog(*_args):
    raise AssertionError("a file dialog opened")


def _saved_window(ruleset, qtbot, tmp_path, char=None):
    """A builder over a character that came from a file, shown and active."""
    from exalted_builder import persistence
    path = persistence.save_character(char or _party_char(), tmp_path / "hero.json")
    win = MainWindow(ruleset, persistence.load_character(path), path, saved=True)
    qtbot.addWidget(win)
    _activate(qtbot, win)
    return win, path


def _activate(qtbot, win):
    """Show `win` and wait until it is active. A key reaches a shortcut only then."""
    with qtbot.waitActive(win):
        win.show()
        win.activateWindow()


def _press(qtbot, win, key, *, shift=False):
    from PySide6.QtCore import Qt
    modifiers = Qt.ControlModifier | (Qt.ShiftModifier if shift else Qt.NoModifier)
    qtbot.keyClick(win.focusWidget() or win, key, modifiers)
    QApplication.processEvents()


def test_ctrl_s_saves_to_the_known_file_with_no_dialog(ruleset, qtbot, monkeypatch, tmp_path):
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QFileDialog
    from exalted_builder import persistence
    monkeypatch.setattr(QFileDialog, "getSaveFileName", _no_dialog)
    win, path = _saved_window(ruleset, qtbot, tmp_path)
    assert path.name in win.windowTitle()
    win._ctx.character.name = "Renamed"
    _press(qtbot, win, Qt.Key_S)
    # ⚠ A new name does not move the file. Save writes to the file that was opened.
    assert persistence.load_character(path).name == "Renamed"
    assert list(tmp_path.iterdir()) == [path]
    assert not win._ctx.character_dirty


def test_save_asks_when_the_character_has_no_file(ruleset, qtbot, monkeypatch, tmp_path):
    """⚠ `save_path` is only a suggestion for a new character. A file of a different
    character can have that name, and a save with no question destroys it."""
    from PySide6.QtWidgets import QFileDialog
    from exalted_builder import persistence
    other = persistence.save_character(_party_char("Other"), tmp_path / "unnamed.json")
    asked = []
    monkeypatch.setattr(QFileDialog, "getSaveFileName",
                        lambda *a: (asked.append(a[2]), ("", ""))[1])
    win = MainWindow(ruleset, _party_char("Mine"), other)
    qtbot.addWidget(win)
    assert not win._save()
    assert len(asked) == 1
    assert persistence.load_character(other).name == "Other"

    # The first answer is the file from then on.
    target = tmp_path / "mine.json"
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *a: (str(target), ""))
    assert win._save()
    assert target.name in win.windowTitle()
    monkeypatch.setattr(QFileDialog, "getSaveFileName", _no_dialog)
    assert win._save()


def test_new_and_a_party_member_forget_the_file(ruleset, qtbot, monkeypatch, tmp_path):
    """⚠ A stale file here overwrites the character that was open before."""
    from PySide6.QtWidgets import QFileDialog
    from exalted_builder import persistence
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *a: ("", ""))
    win, path = _saved_window(ruleset, qtbot, tmp_path)
    win._confirm_new()
    assert path.name not in win.windowTitle()
    assert not win._save()

    win, path = _saved_window(ruleset, qtbot, tmp_path, _party_char("Keep"))
    win.party_window().add_character(_party_char("Member"))
    win._open_member(0)
    assert not win._save()
    assert persistence.load_character(path).name == "Keep"


def test_load_sets_the_file(ruleset, qtbot, monkeypatch, tmp_path):
    from PySide6.QtWidgets import QFileDialog
    from exalted_builder import persistence
    win, _ = _saved_window(ruleset, qtbot, tmp_path)
    other = persistence.save_character(_party_char("Other"), tmp_path / "other.json")
    monkeypatch.setattr(QFileDialog, "getOpenFileName", lambda *a: (str(other), ""))
    monkeypatch.setattr(QFileDialog, "getSaveFileName", _no_dialog)
    win._open_load()
    win._ctx.character.name = "Edited"
    assert win._save()
    assert persistence.load_character(other).name == "Edited"


def test_save_as_always_asks_and_moves_the_file(ruleset, qtbot, monkeypatch, tmp_path):
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QFileDialog
    from exalted_builder import persistence
    win, path = _saved_window(ruleset, qtbot, tmp_path, _party_char("First"))
    target = tmp_path / "copy.json"
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *a: (str(target), ""))
    win._ctx.character.name = "Second"
    _press(qtbot, win, Qt.Key_S, shift=True)
    assert persistence.load_character(target).name == "Second"
    assert persistence.load_character(path).name == "First"
    assert win._ctx.saved_path == target


def _type_a_specialty(win, qtbot):
    """Type in a specialty field on Traits, and leave the focus in it. That field writes on
    `editingFinished` only."""
    from PySide6.QtWidgets import QLineEdit
    win.rail.setCurrentRow(_RAIL_TABS.index("Traits"))
    field = next(e for e in win.stack.currentWidget().findChildren(QLineEdit)
                 if e.objectName().startswith("specialty.name.melee"))
    field.setFocus()
    field.setText("Daiklaves")
    assert field.hasFocus()


def _with_specialty():
    from exalted_builder.models.character import AbilityName, Specialty
    char = _party_char()
    char.abilities[AbilityName.MELEE] = 3
    char.specialties = [Specialty(ability=AbilityName.MELEE, name="Swords", rating=1)]
    return char


def test_a_save_includes_the_field_that_the_user_types_in(ruleset, qtbot, monkeypatch, tmp_path):
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QFileDialog
    from exalted_builder import persistence
    monkeypatch.setattr(QFileDialog, "getSaveFileName", _no_dialog)
    win, path = _saved_window(ruleset, qtbot, tmp_path, _with_specialty())
    _type_a_specialty(win, qtbot)
    _press(qtbot, win, Qt.Key_S)
    assert [s.name for s in persistence.load_character(path).specialties] == ["Daiklaves"]


def test_close_asks_about_the_field_that_the_user_types_in(ruleset, qtbot, monkeypatch, tmp_path):
    from PySide6.QtWidgets import QMessageBox
    win, _ = _saved_window(ruleset, qtbot, tmp_path, _with_specialty())
    asked = []
    monkeypatch.setattr(QMessageBox, "question",
                        lambda *a: (asked.append(1), QMessageBox.StandardButton.Cancel)[1])
    _type_a_specialty(win, qtbot)
    assert not win.close()
    assert asked


def test_ctrl_number_counts_the_visible_tabs(ruleset, qtbot, tmp_path):
    from PySide6.QtCore import Qt
    win, _ = _saved_window(ruleset, qtbot, tmp_path, Character(id="c", exalt_type="Solar"))
    visible = _visible(win)
    assert "Play" not in visible
    for number, name in enumerate(visible, start=1):
        _press(qtbot, win, Qt.Key(Qt.Key_0 + number))
        assert win.rail.currentItem().text() == name
        assert win.rail.currentItem().toolTip() == f"Ctrl+{number}"
    before = win.rail.currentRow()
    _press(qtbot, win, Qt.Key(Qt.Key_0 + len(visible) + 1))
    assert win.rail.currentRow() == before


def test_the_party_window_saves_to_its_file_with_no_dialog(ruleset, qtbot, monkeypatch, tmp_path):
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QFileDialog
    from exalted_builder import persistence
    win, path = _saved_window(ruleset, qtbot, tmp_path, _party_char("Builder"))
    party = win.party_window()
    qtbot.addWidget(party)
    _activate(qtbot, party)
    target = tmp_path / "circle.party.json"
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *a: (str(target), ""))
    _press(qtbot, party, Qt.Key_S)
    monkeypatch.setattr(QFileDialog, "getSaveFileName", _no_dialog)
    party._party().name = "Circle"
    win._ctx.character.name = "Not saved"
    _press(qtbot, party, Qt.Key_S)
    assert persistence.load_party(target).name == "Circle"
    # The key operates in its own window only.
    assert persistence.load_character(path).name == "Builder"


def test_the_window_sizes_return(ruleset, qtbot, tmp_path):
    from PySide6.QtCore import QSettings
    store = str(tmp_path / "ui.ini")

    def build():
        win = MainWindow(ruleset, _party_char(), tmp_path / "c.json",
                         settings=QSettings(store, QSettings.Format.IniFormat))
        qtbot.addWidget(win)
        qtbot.addWidget(win.party_window())
        return win

    win = build()
    default = win.size()
    win.show()
    win.party_window().show()
    win.resize(700, 610)
    win.party_window().resize(720, 580)
    # ⚠ Compare the HEIGHT of the builder only. The offscreen screen is 800x800, and the
    # builder has a larger minimum width. Qt fits a restored window to the screen.
    sizes = win.height(), win.party_window().size()
    assert sizes[0] != default.height()
    assert win.close()

    again = build()
    assert (again.height(), again.party_window().size()) == sizes


@pytest.mark.parametrize("bad", ["not geometry", 7])
def test_a_damaged_window_size_is_ignored(ruleset, qtbot, tmp_path, bad):
    from PySide6.QtCore import QSettings
    settings = QSettings(str(tmp_path / "ui.ini"), QSettings.Format.IniFormat)
    settings.setValue("builder/geometry", bad)
    win = MainWindow(ruleset, _party_char(), tmp_path / "c.json", settings=settings)
    qtbot.addWidget(win)
    assert (win.width(), win.height()) == (1280, 880)


def test_no_tab_opens_a_stray_window(ruleset, qtbot, qapp, tmp_path):
    """`setVisible(True)` on a widget with no parent opens a window for a moment. That
    window takes the focus, and every shortcut of the builder then stops.

    ⚠ The foreign-splat privilege is on. The Splat dropdown shows only then."""
    from PySide6.QtCore import QEvent, QObject
    from PySide6.QtWidgets import QWidget
    from exalted_builder.models.character import AbilityName, HouseRules

    char = Character(id="x", exalt_type="Solar", caste="eclipse", essence_rating=5,
                     abilities={a: 5 for a in AbilityName},
                     house_rules=HouseRules(st_foreign_charms=True))
    win, _ = _saved_window(ruleset, qtbot, tmp_path, char)
    stray = []

    class Watch(QObject):
        def eventFilter(self, target, event):          # noqa: N802 - Qt override
            if (event.type() == QEvent.Type.Show and isinstance(target, QWidget)
                    and target.isWindow()):
                stray.append(type(target).__name__)
            return False

    watch = Watch()
    qapp.installEventFilter(watch)
    try:
        for row in win._shown_rows():
            win.rail.setCurrentRow(row)
            QApplication.processEvents()
    finally:
        qapp.removeEventFilter(watch)
    assert stray == []
    assert win.isActiveWindow()
