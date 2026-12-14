"""Shared dot tracks, selectors, cards and trait reference dialogs."""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QComboBox,
    QCompleter,
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from .theme import CARD, INPUT, MUTED
from .theme import accent as accent_light

# ⚠ The QSS gives `background:CARD` to every QPushButton. CARD is the shade of the _Panel
# below the button. Thus a small button on a card is INVISIBLE. An ancestor stylesheet
# beats a palette that you set on the widget. The correction is an inline stylesheet on the
# widget. INPUT is a clear step lighter than CARD.
_TINY_BUTTON = (f"background:{INPUT}; color:#e8e6e1; border:none; border-radius:3px; "
                f"padding:0px; font-weight:700;")


def _trait_reference_dialog(parent, info, accent_colour: str) -> None:
    """Open `_build_trait_dialog` as a modal. `_build_trait_dialog` is a separate function,
    thus a headless test can build the dialog. `exec()` stops a headless run."""
    _build_trait_dialog(parent, info, accent_colour).exec()


def _build_trait_dialog(parent, info, accent_colour: str) -> QDialog:
    """Build the read-only modal showing one trait's core-book text (`viewmod.TraitInfo`).

    This dialog agrees with `ui.catalogue.trait_reference_dialog`. It uses the same
    TraitInfo and the same order: the description, then the rung ladder with the rung of
    the character in bold, then the sections. Thus the two shells describe a trait in the
    same way.

    ⚠ Set the colour of each label that wraps inline. A parent stylesheet beats a palette
    that you set on the widget, and the stylesheet of the editor is on an ancestor of this
    dialog."""
    dialog = QDialog(parent)
    dialog.setWindowTitle(f"{info.title} — {info.subtitle}")
    dialog.resize(560, 620)
    outer = QVBoxLayout(dialog)

    title = QLabel(info.title)
    title.setStyleSheet(f"font-size:15px; font-weight:700; color:{accent_colour};")
    outer.addWidget(title)
    subtitle = QLabel(info.subtitle)
    subtitle.setStyleSheet(f"color:{MUTED};")
    outer.addWidget(subtitle)

    inner = QWidget()
    lay = QVBoxLayout(inner)
    lay.setSpacing(8)
    for para in info.description.split("\n\n"):
        if para.strip():
            text = QLabel(para)
            text.setWordWrap(True)
            lay.addWidget(text)
    for rating, rung, current in info.ladder:
        row = QHBoxLayout()
        # Rung 0 is "Unskilled". The page prints it as a cross, not as zero dots. An empty
        # cell reads as a missing value, not as a rung.
        pips = QLabel("●" * rating if rating else "✕")
        pips.setFixedWidth(64)
        pips.setAlignment(Qt.AlignTop)
        pips.setStyleSheet(f"color:{accent_colour};")
        row.addWidget(pips)
        text = QLabel(rung)
        text.setWordWrap(True)
        text.setStyleSheet("font-weight:700;" if current else "")
        row.addWidget(text, 1)
        lay.addLayout(row)
    for heading, body in info.sections:
        head = QLabel(heading)
        head.setStyleSheet(f"font-weight:700; color:{accent_colour};")
        lay.addWidget(head)
        text = QLabel(body)
        text.setWordWrap(True)
        lay.addWidget(text)
    lay.addStretch(1)

    scroll = QScrollArea()
    scroll.setWidgetResizable(True)
    scroll.setWidget(inner)
    outer.addWidget(scroll, 1)

    close = QPushButton("Close")
    close.clicked.connect(dialog.accept)
    outer.addWidget(close)
    return dialog


class _Pip(QLabel):
    """One clickable pip of a dot track. Emits its 1-based pip index on click."""

    clicked = Signal(int)

    def __init__(self, index: int, parent=None):
        super().__init__(parent)
        self._index = index
        self.setCursor(Qt.PointingHandCursor)

    def mousePressEvent(self, event):
        self.clicked.emit(self._index)


# ⚠ Set the spacing of a nested layout. A layout with unset spacing (-1) TAKES the spacing
# of its parent. Thus a 24px gap between the COLUMNS becomes the gap between the ROWS in
# each column. The Attribute rows are then 41px apart and the Virtue rows are 21px apart,
# and the card reads as too tall.
_ROW_SPACING = 4

class DotTrack(QWidget):
    """A clickable dot-track rating control. It is the buy control on both sides of the
    lock (decision 0013). `get` reads the rating, and `setv` writes it. Before the lock, a
    click sets the rating and costs nothing. After the lock, `buy` prices and validates the
    click, if the caller names a `target`. A click on the current top pip decreases the
    rating. `refresh()` reads `get()` again and rebuilds the pips. It always shows enough
    pips to decrease a rating that is too high."""

    def __init__(self, get, setv, lo, hi, *, accent, target=None, detail="",
                 buy=None, on_change=None, parent=None):
        super().__init__(parent)
        self._get, self._setv = get, setv
        self._lo, self._hi = lo, hi
        self._accent = accent
        self._target, self._detail = target, detail
        self._buy = buy
        self._on_change = on_change
        self._pips: list[_Pip] = []
        self._layout = QHBoxLayout(self)
        self._layout.setContentsMargins(0, 0, 0, 0)
        self._layout.setSpacing(3)
        self.refresh()

    def refresh(self):
        value = self._get()
        top = max(self._hi, value)
        for pip in self._pips:
            pip.hide()
            pip.setParent(None)
            pip.deleteLater()
        self._pips.clear()
        for i in range(1, top + 1):
            pip = _Pip(i, self)
            pip.setText("●" if i <= value else "○")
            pip.setStyleSheet("color:%s;" % self._accent if i <= value else "color:#aaaaaa;")
            pip.clicked.connect(self._click)
            self._layout.addWidget(pip)
            self._pips.append(pip)

    def _click(self, i: int) -> None:
        current = self._get()
        wanted = max(self._lo, min(self._hi, i - 1 if i == current else i))
        # ⚠ After the lock, a click is a purchase, a refund or a curse. It is never a
        # direct write. `buy` returns True when it accepts the click.
        if self._buy is not None and self._target is not None:
            if self._buy(self._target, current, wanted, self.refresh, self._detail):
                return
        self._setv(wanted)
        self.refresh()
        if self._on_change is not None:
            self._on_change()


class _FilterCombo(QComboBox):
    """An editable combo box that opens its list on a click. The user types to filter the
    list with the completer, or clicks to see all of it. ⚠ A plain QComboBox opens its list
    from the arrow only. A click on its text area sets the focus and does nothing else."""

    def mousePressEvent(self, event):
        super().mousePressEvent(event)
        if event.button() == Qt.MouseButton.LeftButton and not self.view().isVisible():
            self.showPopup()


class _FavoredPicker(QWidget):
    """A multiple-selection control with chips and a type-to-filter box.

    Input: every option, in an editable combo box. The completer filters the labels while
    the user types, and a click opens the full list. A selection from the dropdown, the
    completer or the Enter key adds the option as a chip, up to `cap`. `on_change` sends
    the current selections after the user adds or removes a chip. The control is disabled
    when it is frozen, because the lock fixes the chargen choices.

    ⚠ **`cap=None` means NO LIMIT.** It is not the same as a large number. The placeholder
    PRINTS the cap. Thus a caller that passes 999 to mean "no limit" shows "Type a name…
    (pick 999)". The models put no limit on the lists of the Custom tab: prerequisites,
    extra-requirement traits and open-to tiers."""

    def __init__(self, options: dict, current: list, cap: int | None, accent: str,
                 on_change, *, frozen: bool = False, parent=None):
        super().__init__(parent)
        self._options = options
        self._picked = list(current)
        self._cap = cap
        self._accent = accent
        self._on_change = on_change
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(4)
        self.combo = _FilterCombo()
        self.combo.setEditable(True)
        for key, label in options.items():
            self.combo.addItem(label, key)
        self.combo.setCurrentText("")          # blank so the placeholder shows
        completer = QCompleter(sorted(options.values()), self.combo)
        completer.setFilterMode(Qt.MatchFlag.MatchContains)
        completer.setCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)
        self.combo.setCompleter(completer)
        self.combo.lineEdit().setPlaceholderText(
            "Type a name…" if cap is None else f"Type a name… (pick {cap})")
        self.combo.lineEdit().returnPressed.connect(self._add_current)
        # Connect both signals: `activated(int)` for a dropdown selection, and
        # `textActivated(str)` for the completer. `_add_current` gives the same result on a
        # second call, thus two signals for one selection are safe.
        self.combo.activated[int].connect(lambda _i: self._add_current())
        self.combo.textActivated.connect(lambda _s: self._add_current())
        self.combo.setEnabled(not frozen)
        lay.addWidget(self.combo)
        self._chips_row = QHBoxLayout()
        self._chips_row.setContentsMargins(0, 0, 0, 0)
        self._chips_row.setSpacing(4)
        self._chips_row.addStretch(1)
        lay.addLayout(self._chips_row)
        self._render_chips()

    def _add_current(self):
        text = self.combo.currentText().strip()
        self.combo.setCurrentText("")
        key = next((k for k, v in self._options.items() if v.lower() == text.lower()), None)
        if key is None or key in self._picked:
            return
        if self._cap is not None and len(self._picked) >= self._cap:
            return
        self._picked.append(key)
        self._render_chips()
        self._on_change(list(self._picked))

    def _render_chips(self):
        while self._chips_row.count():
            item = self._chips_row.takeAt(0)
            w = item.widget()
            if w is not None:
                w.hide()
                w.setParent(None)
                w.deleteLater()
        for key in self._picked:
            chip = QFrame()
            chip.setStyleSheet(f"QFrame {{ background:{self._accent}; border-radius:8px; }}")
            h = QHBoxLayout(chip)
            h.setContentsMargins(8, 2, 6, 2)
            h.setSpacing(4)
            label = QLabel(self._options.get(key, key))
            label.setStyleSheet("color:#1a1a1a;")
            h.addWidget(label)
            remove = QPushButton("✕")
            remove.setStyleSheet("background:transparent; color:#1a1a1a; border:none; padding:0;")
            remove.clicked.connect(lambda _, k=key: self._remove(k))
            h.addWidget(remove)
            self._chips_row.addWidget(chip)
        self._chips_row.addStretch(1)

    def _remove(self, key):
        if key not in self._picked:
            return
        # ⚠ Move the focus to the combo box BEFORE you delete the chip. The ✕ that the user
        # clicked holds the focus. When you delete it, Qt gives the focus to the next
        # focusable widget, which can be a QSpinBox at the end of the form, and the scroll
        # area scrolls to that widget. The combo box is part of this picker and is on the
        # screen.
        self.combo.setFocus()
        self._picked.remove(key)
        self._render_chips()
        self._on_change(list(self._picked))


class _Panel(QFrame):
    """A card with a title. It is the section container of the editor. It has a `node_bg`
    fill and a border in the accent colour."""

    def __init__(self, title: str, pal, parent=None):
        super().__init__(parent)
        self.setStyleSheet(
            f"QFrame {{ background:{CARD}; border:none; border-radius:6px; }}")
        # ⚠ A card takes the height of its content, and it never expands vertically.
        # Without this rule, a card next to a taller card, for example the caste card next
        # to the Identity panel, becomes as tall as that card, and the extra height goes
        # between its labels. The stretch at the end of the body takes the free space.
        self.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Maximum)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(10, 8, 10, 10)
        lay.setSpacing(4)
        heading = QLabel(title)
        heading.setStyleSheet(f"font-weight:bold; color:{accent_light(pal)};")
        lay.addWidget(heading)
        self._lay = lay

    def body(self) -> QVBoxLayout:
        return self._lay
