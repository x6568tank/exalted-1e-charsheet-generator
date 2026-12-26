"""exalted_builder/qt/party.py — the Storyteller's Party window (a SECOND window).

Input: a RuleSet and the builder's shared context (`party`, `party_path`,
`adversary_catalog`). Output: a top-level window — a toolbar (the party name, Add
character, Save / Load party, Print all, New party) over three tabs: **Party** (a live
card per member), **Adversaries** (`qt/adversaries.py`) and **Reference** (the ST
screen). Mechanism: `reload()` redraws the cards from `view.build_party_card_view`;
every play-state click goes through `engine.play`, every roster mutation through
`engine.adversaries`; "Open in builder" calls back into the MainWindow, which re-points
itself at that member's Character — the same object, so nothing needs syncing.

⚠ **The Party tab also holds the ADVERSARY blocks**, below the members, because the user
runs a fight from one screen. Thus two tabs draw the roster, and a change on one tab must
reach the other. A discrete event goes through `on_roster_change` or `on_change`. A
keystroke edit reaches the other tab when the user next opens it (`_tab_shown`). ⚠ The user
edits an adversary on the Adversaries tab only. The "Edit" control on a roster block raises
that tab. Do not build a second editor here.

⚠ **A tracker click REPAINTS. It never rebuilds.** `_sync_card` restyles the boxes of one
card and writes its heading text again. A rebuild deletes the box below the pointer, Qt
gives the focus to a different widget, and the scroll area follows that widget. The
measured jump is 354px to 463px, with the focus in the toolbar. `trackers.restyle` holds
the full note.

⚠ **This is a WINDOW, not a tab** (human's ruling). A Storyteller uses the builder and the
party at the same time. A QDialog is also refused, for the same reason: the user must read
a character sheet and the party together.

⚠ **The Party tab is the THIRD written exception to the collection layout.** It has the
same reason as Play: these blocks are live TRACKERS. There is nothing to select, and a
detail pane hides the health tracks that this surface must show. The Adversaries tab IS a
collection, because the user edits its entries and tracks them. The two halves of this
window have different shapes, and that is correct.

⚠ **Use a LIST and a fixed rail. Do not use a card grid** (human's ruling). A card grid
uses too much space and needs too much scrolling for this task. Each member is a two-line
block, one for each row. The adversaries go below them, two for each row. The batch roller
and the session notes are in a fixed-width rail OUTSIDE the scroll area. Measured with ten
combatants at 1250x950: the scrolling content went from 2,097px to 505px, thus a full
table fits on one screen. ⚠ **This tab is still not a collection.** There is nothing to
select, and there is no detail pane.

⚠ **Play state stays isolated (decision 0006).** No value on this window enters chargen
validation, the XP audit or a permanent derivation. This module has ZERO game logic.
`view.build_party_card_view` supplies every number.

⚠ **The window holds each member BY REFERENCE.** A card and the builder edit one Character
object. Thus "Open in builder" needs no synchronising code. ⚠ Thus a member that you remove
from the roster leaves the builder pointing at a character that the roster does not hold.
Call `on_close_member` on every path that removes or replaces the roster.
"""

from __future__ import annotations

import html as _html
from pathlib import Path

from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QTabWidget,
    QTextBrowser,
    QToolBar,
    QVBoxLayout,
    QWidget,
)

from exalted_builder import persistence
from exalted_builder.editor_context import EditorContext
from exalted_builder.models.character import Character, new_character_id
from exalted_builder.models.party import Party, PartyMember
from exalted_builder.ui import pdf, theme
from exalted_builder.ui import view as viewmod

from . import theme as qtheme
from . import unsaved, window_state
from .adversaries import AdversariesPage
from .layout import add_action
from .party_page import _BOXES_PER_ROW as _BOXES_PER_ROW
from .party_page import PartyPage
from .sheet import (
    SheetColors,
    build_document,
    print_colors,
    screen_colors,
    screen_colors_for,
    sheet_html,
)
from .theme import MUTED

# --------------------------------------------------------------------------- #
# The Reference tab — the ST screen
# --------------------------------------------------------------------------- #

class ReferencePage(QWidget):
    """The reference screen of the Storyteller (`RuleSet.st_screen`), as one scrollable
    document. It is read-only. The tables are ready to render, thus this class has no
    logic.

    ⚠ This screen is on THIS window, not on the ST Options tab of the builder (human's
    ruling). The Storyteller uses it at the table, thus it belongs next to the party and
    the adversaries. When the app has no `st_screen.json`, this tab shows a note."""

    def __init__(self, ruleset, parent=None):
        super().__init__(parent)
        self._ruleset = ruleset
        self.view = QTextBrowser()
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(self.view, 1)
        self.apply_colors(theme.palette(None))

    def apply_colors(self, pal) -> None:
        """Draw the screen again, in the accent of `pal` on the dark base. `apply_chrome`
        of the window calls this. Thus a party that becomes one splat re-tints this
        reference with the other surfaces.

        ⚠ Set the widget background here, and the colours of the document. The shell QSS
        gives the card shade to every QTextBrowser, and an ancestor stylesheet beats the
        page colour of the document."""
        colors = screen_colors_for(pal)
        self.view.setStyleSheet(
            f"QTextBrowser {{ background:{colors.paper}; color:{colors.ink}; }}")
        self.view.setDocument(build_document(reference_html(self._ruleset, colors)))


def reference_html(ruleset, colors: SheetColors | None = None) -> str:
    """The ST screen as HTML. It has one heading for each group, and one table for each
    RefTable. A table with no `columns` renders as a list of rows, which is a sequence of
    steps.

    The default of `colors` is the PAPER set, as in `sheet_html`. The tab supplies the
    screen set."""
    screen = ruleset.st_screen
    esc = _html.escape
    if screen is None:
        return ("<p>No Storyteller reference screen is loaded "
                "(<code>data/st_screen.json</code> is absent).</p>")
    c = colors if colors is not None else print_colors(None)
    accent = c.accent
    parts = [f"<h1 style='color:{accent};font-size:18pt;margin:0'>"
             f"{esc(screen.title)}</h1>"]
    for group in screen.groups:
        parts.append(f"<h2 style='color:{accent};border-bottom:2px solid {accent};"
                     f"font-size:13pt;margin:10px 0 4px 0'>{esc(group.title)}</h2>")
        for table in group.tables:
            parts.append(f"<h3 style='font-size:11pt;margin:6px 0 2px 0'>"
                         f"{esc(table.title)}</h3>")
            if table.columns:
                head = "".join(f"<th align='left' style='border-bottom:1px solid "
                               f"{accent}'>{esc(c)}</th>" for c in table.columns)
                rows = "".join(
                    "<tr>" + "".join(f"<td style='padding-right:12px'>{esc(cell)}</td>"
                                     for cell in row) + "</tr>"
                    for row in table.rows)
                parts.append(f"<table width='100%' style='border-collapse:collapse'>"
                             f"<tr>{head}</tr>{rows}</table>")
            else:
                for row in table.rows:
                    parts.append(f"<p style='margin:1px 0'>"
                                 f"{esc('  ·  '.join(row))}</p>")
            if table.note:
                parts.append(f"<p style='font-style:italic;color:{c.label};margin:2px 0'>"
                             f"{esc(table.note)}</p>")
    return "".join(parts)


# --------------------------------------------------------------------------- #
# The window
# --------------------------------------------------------------------------- #

class PartyWindow(QMainWindow):
    """The Storyteller's second window. `on_open_member(index)` re-points the builder;
    `on_close_member()` tells it to stop pointing at one."""

    def __init__(self, ruleset, ctx: EditorContext, *, on_open_member, on_close_member,
                 settings=None, parent=None):
        super().__init__(parent)
        self._settings = settings
        self._ruleset = ruleset
        self._ctx = ctx
        self._on_open_member = on_open_member
        self._on_close_member = on_close_member
        # ⚠ Take no `notify` hook from the builder. This window has its own status bar. A
        # second messaging channel with no caller becomes a dead field.

        self.resize(1180, 860)
        window_state.restore(self, settings, "party/geometry")
        self._build_toolbar()

        self.party_page = PartyPage(
            ruleset, ctx, on_open=self._open_member, on_sheet=self._show_sheet,
            on_pdf=lambda c: self._export_pdf(c), on_remove=self._remove_member,
            on_edit_adversary=self._edit_adversary,
            on_roster_change=self._roster_changed)
        self.adversaries_page = AdversariesPage(ruleset, ctx, notify=self._notify_status,
                                                on_change=self._adversaries_changed)
        self.reference_page = ReferencePage(ruleset)

        self.tabs = QTabWidget()
        self.tabs.setDocumentMode(True)
        self.tabs.addTab(self.party_page, "Party")
        self.tabs.addTab(self.adversaries_page, "Adversaries")
        self.tabs.addTab(self.reference_page, "Reference")
        # ⚠ TWO tabs draw the roster, and the editor writes on each keystroke. An
        # `on_change` call from each keystroke rebuilds every roster block while the user
        # types a name. Thus a discrete event sends the signal, and a keystroke reaches the
        # other tab when the user next SHOWS it.
        self.tabs.currentChanged.connect(self._tab_shown)
        self.setCentralWidget(self.tabs)
        self.statusBar().showMessage("")
        self.apply_chrome()

    # ---- chrome ---------------------------------------------------------- #

    def _party(self) -> Party:
        return self._ctx.party

    def _pal(self):
        """The chrome of the party. It takes the shared splat when every member has the
        same Exalt type, and the default palette in any other case. A mixed party shows its
        identity on the blocks, which always take the colour of their character."""
        splats = {m.character.exalt_type for m in self._party().members}
        return theme.palette(splats.pop() if len(splats) == 1 else None)

    def apply_chrome(self) -> None:
        """Theme the window again for the current party.

        ⚠ Call `qtheme.apply` on THIS window. It is a top-level window. Thus it does not
        get the palette of the builder, and it does not get the stylesheet of the builder.
        A QDialog has the same behaviour, and it draws the light grey of the platform."""
        name = self._party().name or "(unnamed)"
        self.setWindowTitle(f"Exalted 1e — Party: {name}")
        qtheme.apply(self, self._pal())
        self.reference_page.apply_colors(self._pal())

    # ---- the roster, drawn on two tabs ----------------------------------- #

    def _tab_shown(self, index: int) -> None:
        widget = self.tabs.widget(index)
        if widget is self.party_page:
            self.party_page.reload_roster()
        elif widget is self.adversaries_page:
            self.adversaries_page.reload()

    def _roster_changed(self) -> None:
        """Apply a change from the roster blocks of the Party tab. Refresh the table of the
        Adversaries tab. Thus the two surfaces always agree."""
        self.adversaries_page.reload()

    def _adversaries_changed(self) -> None:
        """Apply a change from the Adversaries tab to the blocks of the Party tab.

        ⚠ Draw the ROSTER only. A full `party_page.reload()` deletes the member block whose
        notes box the user types into. A member block shows nothing that an adversary edit
        changes."""
        self.party_page.reload_roster()

    def _edit_adversary(self, entry_id: str) -> None:
        """Apply "Edit" on a roster block. Show the Adversaries tab, with that entry
        selected.

        ⚠ A block has no editor. Two editors for one model cause a dead field, as the
        `powers` and `combat_pool` fields show."""
        self.adversaries_page.select(entry_id)
        self.tabs.setCurrentWidget(self.adversaries_page)

    def _notify_status(self, text: str, kind: str = "info") -> None:
        if kind == "warning":
            QMessageBox.warning(self, "Exalted 1e — Party", text)
        else:
            self.statusBar().showMessage(text, 8000)

    def _build_toolbar(self) -> None:
        tb = QToolBar("Party")
        tb.setMovable(False)
        self.addToolBar(tb)
        label = QLabel("Party  ")
        tb.addWidget(label)
        self.name_edit = QLineEdit(self._ctx.party.name)
        self.name_edit.setObjectName("party.name")
        self.name_edit.setPlaceholderText("Party name")
        self.name_edit.setFixedWidth(220)
        self.name_edit.textChanged.connect(self._rename)
        tb.addWidget(self.name_edit)
        tb.addSeparator()
        tb.addAction("Add character", self._add_character)
        add_action(tb, "Save party", self._save_party, "Ctrl+S")
        add_action(tb, "Save party as…", self._save_party_as, "Ctrl+Shift+S")
        add_action(tb, "Load party", self._load_party, "Ctrl+O")
        add_action(tb, "Print all", lambda: self._export_pdf(None), "Ctrl+P")
        add_action(tb, "New party", self._confirm_new_party, "Ctrl+N")

    def _rename(self, text: str) -> None:
        # ⚠ Write the title only. A re-theme here rebuilds the line edit of the toolbar on
        # each keystroke. The palette does not depend on the name.
        self._party().name = text
        self.setWindowTitle(f"Exalted 1e — Party: {text or '(unnamed)'}")

    def reload(self) -> None:
        """Draw both live tabs again. The builder calls this after it changes a character
        that the party holds. The two windows share the objects, thus only the DRAWING is
        old."""
        if self.name_edit.text() != self._party().name:
            self.name_edit.blockSignals(True)
            self.name_edit.setText(self._party().name)
            self.name_edit.blockSignals(False)
        self.party_page.reload()
        self.adversaries_page.reload()
        self.apply_chrome()

    # ---- members --------------------------------------------------------- #

    def add_character(self, character: Character) -> PartyMember:
        """Add a character to the roster BY REFERENCE. Thus an edit in the builder appears
        on the block, and no code synchronises them."""
        member = PartyMember(character=character)
        self._party().members.append(member)
        self.party_page.reload()
        self.apply_chrome()
        return member

    def build_add_character_dialog(self) -> QDialog:
        """⚠ Offer three sources, not the file picker only. If this action opens the file
        dialog of the operating system directly, the user cannot add the character that the
        builder holds. At a table, that is the usual case.

        This function BUILDS the dialog and does not run it, as the other modals here do.
        `exec()` stops a headless run, thus the tests drive this seam."""
        dialog = QDialog(self)
        dialog.setWindowTitle("Add a character to the party")
        lay = QVBoxLayout(dialog)
        note = QLabel("Stored in the party bundle — the character's own file is "
                      "untouched.")
        note.setStyleSheet(f"color:{MUTED};")
        lay.addWidget(note)

        def finish(character: Character, label: str) -> None:
            self.add_character(character)
            dialog.accept()
            self._notify_status(f"Added {character.name or label} to the party")

        browse = QPushButton("Browse for a .character.json…")
        browse.clicked.connect(lambda: self._browse_for_character(finish, dialog))
        lay.addWidget(browse)

        open_char = self._ctx.character
        # ⚠ Compare the objects, not their values. Two characters can have the same name.
        if not any(m.character is open_char for m in self._party().members):
            take = QPushButton(f"Add “{open_char.name or 'the character in the builder'}”")
            take.setObjectName("party.addOpen")
            take.setToolTip("The character currently open on the builder tabs")
            take.clicked.connect(lambda: finish(open_char, "the open character"))
            lay.addWidget(take)

        blank = QPushButton("Add a blank character")
        blank.setObjectName("party.addBlank")
        blank.clicked.connect(lambda: finish(Character(id=new_character_id()), "a blank character"))
        lay.addWidget(blank)

        cancel = QPushButton("Cancel")
        cancel.clicked.connect(dialog.reject)
        lay.addWidget(cancel)
        return dialog

    def _add_character(self) -> None:
        self.build_add_character_dialog().exec()

    def _browse_for_character(self, finish, dialog) -> None:
        path, _ = QFileDialog.getOpenFileName(
            dialog, "Add a character", str(self._ctx.directory),
            "Character files (*.json);;All files (*)")
        if not path:
            return
        try:
            loaded = persistence.load_character(path, absorb_custom=False)
            self._ctx.import_homebrew(loaded, self._ruleset)
        except Exception as ex:               # noqa: BLE001 - surface any load error
            self._notify_status(f"Load failed: {ex}", "warning")
            return
        finish(loaded, Path(path).stem)

    def _open_member(self, index: int) -> None:
        """Give this member to the builder window, and show that window. The two windows
        share the Character object. Thus each change in the builder appears on this
        block."""
        self._on_open_member(index)
        self.party_page.reload()

    def _remove_member(self, index: int) -> None:
        member = self._party().members[index]
        name = member.character.name or "(unnamed)"
        answer = QMessageBox.question(
            self, "Remove from the party?",
            f"Remove {name} from the party?\n\nTheir notes and tracked play-state in "
            f"this party are lost. Any separately saved .character.json is untouched.")
        if answer != QMessageBox.StandardButton.Yes:
            return
        del self._party().members[index]
        # ⚠ The builder can point at the member that this code removed, or at a member
        # whose index moved. Drop the pointer. Do not leave an old pointer.
        self._on_close_member()
        self.party_page.reload()
        self.apply_chrome()
        self._notify_status(f"Removed {name} from the party")

    # ---- the read-only sheet --------------------------------------------- #

    def build_sheet_dialog(self, character: Character) -> QDialog:
        """The sheet of one member, as a document. This function BUILDS the dialog and does
        not run it. `exec()` stops a headless run, thus the tests drive this seam."""
        dialog = QDialog(self)
        dialog.setWindowTitle(f"Sheet — {character.name or '(unnamed)'}")
        dialog.resize(900, 800)
        view = QTextBrowser()
        colors = screen_colors(character.exalt_type)
        view.setStyleSheet(
            f"QTextBrowser {{ background:{colors.paper}; color:{colors.ink}; }}")
        view.setDocument(build_document(sheet_html(
            viewmod.build_sheet_view(self._ruleset, character), colors)))
        lay = QVBoxLayout(dialog)
        lay.addWidget(view, 1)
        close = QPushButton("Close")
        close.clicked.connect(dialog.accept)
        lay.addWidget(close)
        return dialog

    def _show_sheet(self, character: Character) -> None:
        self.build_sheet_dialog(character).exec()

    # ---- save / load / new ----------------------------------------------- #

    def closeEvent(self, event):              # noqa: N802 - Qt override
        window_state.remember(self, self._settings, "party/geometry")
        super().closeEvent(event)

    def can_replace_party(self) -> bool:
        # Closing this window only hides it. The main window calls this on exit.
        unsaved.commit_pending(self)
        party = self._party()
        if not self._ctx.party_dirty:
            return True
        label = f"party “{party.name}”" if party.name else "the unnamed party"
        return unsaved.confirm_replace(self, label, self._save_party)

    def _save_party(self) -> bool:
        """Save to the file of this party. A party with no file yet goes to
        `_save_party_as`. Returns false when nothing was written."""
        path = self._ctx.party_path
        return self._save_party_as() if path is None else self._write_party(path)

    def _save_party_as(self) -> bool:
        """Ask for a file, then save to it. Later saves go to that file."""
        default = persistence.suggested_party_filename(self._party())
        start = self._ctx.party_path or (self._ctx.directory / default)
        path, _ = QFileDialog.getSaveFileName(self, "Save party", str(start),
                                              "Party files (*.json)")
        return bool(path) and self._write_party(Path(path))

    def _write_party(self, path: Path) -> bool:
        unsaved.commit_pending(self)
        try:
            self._ctx.save_party_as(path)
        except Exception as ex:               # noqa: BLE001 - surface write errors
            self._notify_status(f"Save failed: {ex}", "warning")
            return False
        self._notify_status(f"Saved party to {path}")
        return True

    def _load_party(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "Load a party", str(self._ctx.directory),
                                              "Party files (*.json);;All files (*)")
        if not path or not self.can_replace_party():
            return
        try:
            loaded = persistence.load_party(path, absorb_custom=False)
            self._ctx.import_homebrew(loaded, self._ruleset)
        except Exception as ex:               # noqa: BLE001 - surface any load error
            self._notify_status(f"Load failed: {ex}", "warning")
            return
        self.apply_party(loaded, Path(path))
        self._notify_status(f"Loaded party {loaded.name or '(unnamed)'} "
                            f"({len(loaded.members)} character(s))")

    def apply_party(self, loaded: Party, path: Path | None) -> None:
        """Replace the full party. ⚠ The builder points at a member of the party that this
        method removed. Drop that pointer. If it stays, a later save goes to a member of a
        roster that the program no longer holds."""
        self._ctx.replace_party(loaded, path)
        self._on_close_member()
        self.reload()

    def _confirm_new_party(self) -> None:
        if not self.can_replace_party():
            return
        self.apply_party(Party(id="party.new"), None)
        self._notify_status("Started a new party")

    # ---- PDF ------------------------------------------------------------- #

    def build_export_dialog(self, character: Character | None) -> QDialog | None:
        """The export dialog for one member. With `character` as None, it exports the full
        party. This function BUILDS the dialog and does not run it, as the other modals
        here do. It returns None when the party holds nothing to export."""
        members = ([character] if character is not None
                   else [m.character for m in self._party().members])
        if not members:
            self._notify_status("The party is empty.")
            return None
        views = [viewmod.build_sheet_view(self._ruleset, c) for c in members]
        default = (pdf.suggested_filename(views[0]) if character is not None
                   else f"{(self._party().name or 'party').replace(' ', '-')}-sheets.pdf")

        dialog = QDialog(self)
        dialog.setWindowTitle("Export character sheet" if character is not None
                              else f"Export {len(views)} character sheets")
        lay = QVBoxLayout(dialog)
        if character is None:
            lay.addWidget(QLabel("One party member per page."))
        lay.addWidget(QLabel("Paper size:"))
        paper = QComboBox()
        paper.addItems(list(pdf.PAPER_SIZES))
        paper.setCurrentText("A4")
        lay.addWidget(paper)

        def go() -> None:
            path, _ = QFileDialog.getSaveFileName(dialog, "Export sheets",
                                                  str(self._ctx.directory / default),
                                                  "PDF (*.pdf)")
            if not path:
                return
            try:
                # ⚠ A party export is NOT a loop over single-sheet exports. `build_pdf` and
                # `build_party_pdf` make two different documents, and the party document
                # takes the name of the party, not the name of its first member.
                data = (pdf.build_pdf(views[0], paper=paper.currentText())
                        if len(views) == 1
                        else pdf.build_party_pdf(views, paper=paper.currentText(),
                                                 party_name=self._party().name))
                Path(path).write_bytes(data)
            except Exception as ex:           # noqa: BLE001 - surface render/write errors
                self._notify_status(f"Export failed: {ex}", "warning")
                return
            self._notify_status(f"Sheets written to {path}")
            dialog.accept()

        buttons = QHBoxLayout()
        cancel = QPushButton("Cancel")
        cancel.clicked.connect(dialog.reject)
        buttons.addWidget(cancel)
        export = QPushButton("Export PDF")
        export.clicked.connect(go)
        buttons.addWidget(export)
        lay.addLayout(buttons)
        return dialog

    def _export_pdf(self, character: Character | None) -> None:
        dialog = self.build_export_dialog(character)
        if dialog is not None:
            dialog.exec()
