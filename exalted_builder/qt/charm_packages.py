"""Choose and confirm variant packages for one Charm."""

from __future__ import annotations

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import (
    QCheckBox,
    QDialog,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from exalted_builder.engine import charm_actions
from exalted_builder.qt.layout import clear_layout
from exalted_builder.ui import theme
from exalted_builder.ui.view import build_package_menu, prune_package_selection

from .theme import MUTED
from .theme import accent as accent_light


def build_package_dialog(parent: QWidget, charm_id: str, ruleset, character,
                         act, refresh) -> QDialog | None:
    """Build the package chooser and do NOT run it. `exec()` stops a headless run, thus
    this is the seam that the tests drive. The Gear page and the Advantages page use the
    same shape. Returns None when `charm_id` is not a variant-menu Charm.

    The dialog shows the packages that the character owns, and the user can remove each
    one before the lock. Below them it shows one checkbox for each pick, then Add or
    Buy. The selection stays in the dialog, and it reaches the character on a confirm
    only. Thus Cancel changes nothing. ⚠ This dialog does not decide legality.
    `view.build_package_menu` supplies the reasons of the picks, and
    `engine.charm_actions` makes the purchase. That module refuses a purchase above the
    limit, and a purchase that the character cannot pay for.

    Handles for tests and for the rebuild: `.selection`, `.checks` (keyed by pick
    key — never index a `findChildren` list), `.confirm`, `.rebuild`."""
    first = build_package_menu(ruleset, character, charm_id)
    if first is None:
        return None
    dialog = QDialog(parent)
    dialog.setWindowTitle(first.name)
    dialog.setMinimumWidth(560)
    outer = QVBoxLayout(dialog)
    scroll = QScrollArea()
    scroll.setWidgetResizable(True)
    inner = QWidget()
    body = QVBoxLayout(inner)
    scroll.setWidget(inner)
    outer.addWidget(scroll, 1)
    selection: list[str] = []
    # The shape of the live menu, in lists of one element. Thus the handlers below read
    # the values of the LAST rebuild, not a copy from before a purchase.
    menu_needed = [1]
    menu_kind = [""]
    sync_parts: list = []    # [the "Choose N" label, {pick key: its reason label}]

    buttons = QHBoxLayout()
    buttons.addStretch(1)
    cancel = QPushButton("Cancel")
    cancel.clicked.connect(dialog.reject)
    confirm = QPushButton("Add")
    buttons.addWidget(cancel)
    buttons.addWidget(confirm)
    outer.addLayout(buttons)

    def flip(key: str, checked: bool) -> None:
        if checked:
            if menu_needed[0] == 1:
                # A one-pick menu reads as radio buttons: picking replaces.
                selection[:] = [key]
            elif key not in selection:
                selection.append(key)
        else:
            if key in selection:
                selection.remove(key)
            selection[:] = prune_package_selection(
                ruleset, character, charm_id, selection)
        # ⚠ SYNC the rows. Never rebuild them. A pick adds no row and removes no row. A
        # rebuild below the click moves the scroll area to its bottom, because a delete
        # of the focused checkbox gives the focus to another widget, and a QScrollArea
        # scrolls to that widget. Only a purchase or a removal changes the shape of this
        # dialog.
        sync()

    def buy() -> None:
        # ⚠ Each kind writes to its OWN list on the Character. Thus `menu.kind` selects
        # the dispatcher. Never select it from the shape of the selection.
        if menu_kind[0] == "gift":
            ok = act(charm_actions.add_gift_purchase, ruleset,
                           character, sorted(selection))
        elif menu_kind[0] == "variant":
            ok = act(charm_actions.add_variant_purchase, ruleset,
                           character, charm_id, sorted(selection))
        else:
            ok = act(charm_actions.add_ox_body, ruleset,
                           character, selection[0])
        if ok:
            refresh()
            dialog.accept()

    def remove(index: int) -> None:
        action = {"gift": charm_actions.remove_gift_purchase,
                  "variant": charm_actions.remove_variant_purchase}.get(
                      menu_kind[0], charm_actions.remove_ox_body)
        if act(action, character, index):
            selection.clear()
            refresh()
            rebuild()

    def rebuild() -> None:
        # A removal changes the list of owned packages above the picks. Thus this code
        # rebuilds the rows. Keep the scroll position of the user.
        at = scroll.verticalScrollBar().value()
        QTimer.singleShot(0, lambda: scroll.verticalScrollBar().setValue(at))
        clear_layout(body)
        char = character
        menu = build_package_menu(ruleset, char, charm_id, selection)
        if menu is None:                      # the Charm left the rule set
            dialog.reject()
            return
        menu_needed[0] = menu.needed
        menu_kind[0] = menu.kind
        pal = theme.palette(char.exalt_type)
        # ⚠ Do NOT repeat the description of the Charm here. The detail pane that opened
        # this dialog shows it. The description of Deadly Beastman is eleven lines, and
        # it moves the picks off the first screen.
        if menu.note:
            note = QLabel(menu.note)
            note.setWordWrap(True)
            note.setStyleSheet(f"color:{MUTED};")
            body.addWidget(note)
        # ⚠ The limit on the purchases comes from the data of the splat. Never write it
        # in the code. Lunar Ox-Body counts Stamina, and every other splat counts
        # Endurance. A unique-version menu takes its limit from its versions.
        # `cap_phrase` is the ONE place that builds that sentence.
        head = QLabel(f"Bought {menu.bought} / {menu.cap}  ·  {menu.cap_phrase}")
        head.setStyleSheet(f"font-weight:bold; color:{accent_light(pal)};")
        body.addWidget(head)
        for h in menu.held:
            row = QHBoxLayout()
            row.addWidget(QLabel("• " + h.label), 1)
            if not char.chargen_locked:
                drop = QPushButton("Remove")
                drop.clicked.connect(lambda _=None, i=h.index: remove(i))
                row.addWidget(drop)
            body.addLayout(row)
        if menu.bought >= menu.cap:
            over = QLabel(f"Raise {menu.cap_trait} to buy more." if menu.cap
                          else f"Needs at least 1 {menu.cap_unit} of "
                               f"{menu.cap_trait}.")
            over.setStyleSheet(f"color:{MUTED};")
            body.addWidget(over)
        choose = QLabel("")
        choose.setStyleSheet("font-weight:bold;")
        body.addWidget(choose)
        dialog.checks = {}
        reasons = {}
        for pick in menu.picks:
            row = QHBoxLayout()
            cb = QCheckBox(pick.label)
            dialog.checks[pick.key] = cb
            cb.toggled.connect(lambda checked, k=pick.key: flip(k, checked))
            row.addWidget(cb)
            if pick.max_purchases > 1:
                rep = QLabel(f"repeatable ×{pick.max_purchases}")
                rep.setStyleSheet(f"color:{MUTED};")
                row.addWidget(rep)
            # Build this label empty, also when the pick has no reason now. The reason
            # appears and goes away as the selection changes, and `sync` writes text
            # only.
            why = QLabel("")
            why.setStyleSheet("color:#b45309; font-style:italic;")
            reasons[pick.key] = why
            row.addWidget(why)
            row.addStretch(1)
            body.addLayout(row)
            if pick.description:
                text = QLabel(pick.description)
                text.setWordWrap(True)
                text.setContentsMargins(24, 0, 0, 4)
                text.setStyleSheet(f"color:{MUTED};")
                body.addWidget(text)
        body.addStretch(1)
        sync_parts[:] = [choose, reasons]
        sync()

    def sync() -> None:
        """Update the pick rows in place from the current selection. It sets the ticks,
        the rows that the user can pick, the reason of each row, and the confirm button.
        ⚠ It creates no widget and deletes no widget. Thus the scroll position stays."""
        menu = build_package_menu(ruleset, character, charm_id, selection)
        if menu is None:
            return
        choose, reasons = sync_parts
        choose.setText(f"Choose {menu.needed} — {len(selection)}/{menu.needed} "
                       f"selected")
        full = len(selection) >= menu.needed
        for pick in menu.picks:
            cb = dialog.checks[pick.key]
            picked = pick.key in selection
            cb.blockSignals(True)
            cb.setChecked(picked)
            cb.blockSignals(False)
            # ⚠ A menu with one pick never disables a row that the user did not pick. A
            # new pick replaces the old one. Thus its variants stay clickable, as radio
            # buttons do.
            blocked = bool(pick.reason) or (full and menu.needed > 1)
            cb.setEnabled(picked or not blocked)
            reasons[pick.key].setText(pick.reason)
        confirm.setText(f"Buy · {menu.price} XP" if menu.price else "Add")
        confirm.setEnabled(len(selection) == menu.needed)

    confirm.clicked.connect(buy)
    dialog.selection = selection
    dialog.confirm = confirm
    dialog.rebuild = rebuild
    rebuild()
    return dialog
