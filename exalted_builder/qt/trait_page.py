"""Common trait editing, advancement, and scroll handling."""

from __future__ import annotations

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from exalted_builder.editor_context import EditorContext
from exalted_builder.engine import advancement, camp_actions, costs, validate
from exalted_builder.models.character import (
    AbilityName,
    AttributeName,
    Character,
    CollegeRating,
    CraftRating,
    Specialty,
    VirtueFlaw,
    VirtueName,
)
from exalted_builder.ui import theme
from exalted_builder.ui import view as viewmod

from .layout import clear_layout
from .trait_widgets import _TINY_BUTTON, DotTrack, _Panel, _trait_reference_dialog

# The XP-log targets that move the maximum of OTHER rows. A purchase of one of these must
# rebuild the full body, not its own dot row. ⚠ If you omit a target here, the rows that
# depend on it keep their old pips until the user opens the tab again. Essence is the one
# member. Above 5, Essence IS the maximum of every Ability and Attribute (`engine.elder`).
BODY_REBUILD_TARGETS = {"essence"}

class _EditorPage(QWidget):
    """The shared parts of the Identity page and the Traits page. It supplies a scrollable
    body that it builds one time, the dot-track purchase path, the decrease dialog, the
    scroll hold and the layout teardown. `reload()` rebuilds the body from the character in
    ctx. The `_build_body()` of a subclass supplies the content. `notify` shows a temporary
    message. `on_change` sends a signal after the character changes, thus the shell can
    refresh its readout and its status strip. The popover of the shell holds the side
    column."""

    def __init__(self, ruleset, ctx: EditorContext, *, notify=None, on_change=None, parent=None):
        super().__init__(parent)
        self._ruleset = ruleset
        self._ctx = ctx
        self._notify = notify or (lambda text, kind="info": None)
        self._on_change = on_change
        self._tallies: list[callable] = []
        self._body_container = QWidget()
        self._body_lay = QVBoxLayout(self._body_container)
        self._body_lay.setContentsMargins(0, 0, 0, 0)
        self._body_lay.setSpacing(8)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setWidget(self._body_container)
        self._body_scroll = scroll
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(scroll)
        self.reload()

    def reload(self) -> None:
        """Rebuild the body from the character in ctx, then call the shell. Hold the height
        of the body across the rebuild, because a cleared layout makes the content shorter
        than the scrollbar and limits the saved value. Then apply the scroll position again
        for a short period (see `_hold_scroll`).

        ⚠ Call `on_change` HERE, not at the call sites. Every structural change does a full
        reload: Exalt type, caste, origin, favoured picks, a craft row, the purchases of
        `_do_trait`, and `_lower_willpower`. All ten sites move the bonus-point spend or
        the validation errors. One call in this wrapper is a mechanism. Ten call sites are
        the house bug, and an eleventh site will omit the call. A second entry is not a
        risk, because the `_refresh` of the shell writes labels and never reloads a
        page."""
        saved = self._body_scroll.verticalScrollBar().value()
        self._body_container.setMinimumHeight(self._body_container.height())
        self._clear_lay(self._body_lay)
        self._tallies.clear()
        self._build_body()
        self._body_lay.addStretch(1)
        self._body_container.setMinimumHeight(0)
        self._hold_scroll(saved)
        if self._on_change is not None:
            self._on_change()

    def _build_body(self) -> None:
        raise NotImplementedError

    def _char(self) -> Character:
        return self._ctx.character

    # ------------------------------------------------------------------ #
    # panels
    # ------------------------------------------------------------------ #

    def _panel(self, title: str, parent_lay=None) -> QVBoxLayout:
        pal = theme.palette(self._char().exalt_type)
        card = _Panel(title, pal)
        (parent_lay if parent_lay is not None else self._body_lay).addWidget(card)
        return card.body()

    def _row(self, parent_lay) -> QHBoxLayout:
        row = QHBoxLayout()
        row.setSpacing(6)
        parent_lay.addLayout(row)
        return row

    def _vsep(self) -> QFrame:
        """A vertical divider of 1px between two columns."""
        line = QFrame()
        line.setFixedWidth(1)
        line.setStyleSheet("background:#55535a;")
        return line

    def _combo(self, options: dict, value, *, frozen: bool, on_change,
               placeholder: str | None = None) -> QComboBox:
        """A select over `options` {key: label}, calling `on_change(key)` with the key
        the caller supplied.

        ⚠ **Index the key. NEVER read it back from the widget.** Qt stores item data as a
        QVariant, and `currentData()` returns an Enum with a `str` value as a plain `str`.
        Thus a handler that calls `setattr(row, "ability", …)` writes "dodge" onto a field
        of type `AbilityName`. The model has no `validate_assignment`, thus it accepts the
        write. The failure occurs later, at the first `.value` on a value that is no longer
        an enum. An index into the original dict returns the same object for every key type.

        ⚠ **Supply a `placeholder` where "nothing chosen" is a real state.** A Qt combo box
        has no empty state. With a `value` that is not one of the keys, it shows index 0.
        Thus the control REPORTS a selection that the character does not hold. The camp
        style select showed the first martial art while the package was unresolved, and it
        showed no Charm list below it. This code adds the placeholder row only while the
        value is absent. Thus a resolved control has no blank option.
        """
        combo = QComboBox()
        keys = list(options)
        if placeholder is not None and value not in keys:
            keys.insert(0, None)
            combo.addItem(placeholder, None)
        for key in (k for k in keys if k is not None):
            combo.addItem(options[key], key)
        combo.setCurrentIndex(keys.index(value) if value in keys else 0)
        combo.setEnabled(not frozen)
        combo.currentIndexChanged.connect(
            lambda i: on_change(keys[i] if 0 <= i < len(keys) else None))
        return combo

    def _trait_row(self, lay, mark: str, label: str, accent: str, track: DotTrack,
                   extra: QWidget | None = None):
        row = self._row(lay)
        m = QLabel(mark)
        m.setFixedWidth(12)
        m.setStyleSheet(f"color:{accent};")
        row.addWidget(m)
        name = QLabel(label)
        row.addWidget(name, 1)
        if extra is not None:
            row.addWidget(extra)
        row.addWidget(track)

    # ------------------------------------------------------------------ #
    # side column
    # ------------------------------------------------------------------ #

    def _clear_lay(self, lay) -> None:
        """Empty `lay`, and detach every descendant immediately. ⚠ Call `qt/layout.py`.
        That module holds the two traps in this operation."""
        clear_layout(lay)

    def _buy(self, target: str, current: int, wanted: int, refresh, detail: str = "") -> bool:
        """Handle a dot click after the lock. Returns False before the lock. The track then
        sets the rating directly, at no cost."""
        if not self._char().chargen_locked:
            return False
        if wanted > current:
            try:
                advancement.raise_to(self._ruleset, self._char(), target, wanted, detail)
            except advancement.AdvancementError as ex:
                self._notify(str(ex), "warning")
            else:
                self._refresh_after(target, refresh)
                self._changed()
            return True
        if wanted < current:
            self._downward_dialog(target, current, wanted, refresh, detail)
        return True

    def _refresh_after(self, target: str, refresh) -> None:
        """Draw what the change moved. A dot click draws its own row. ⚠ ESSENCE is the
        exception. Above 5, Essence is the maximum of every other track, thus the full body
        must rebuild. ⚠ Do one or the other, never both. A rebuild of the body replaces the
        row that `refresh` belongs to."""
        if target in BODY_REBUILD_TARGETS:
            self.reload()
        else:
            refresh()

    def _downward_dialog(self, target: str, current: int, wanted: int, refresh,
                         detail: str = "") -> None:
        """Ask the user which decrease this is. A refund of XP and a curse move the same
        dots, and they differ in price, in the log entry and in the floor.
        `refundable_depth` limits a refund, because an undo takes the last entry of the
        full log. A curse can remove chargen dots, thus its only limit is the floor of the
        trait. This method finds that floor on a copy of the character."""
        char = self._char()
        dots_down = current - wanted
        depth = advancement.refundable_depth(char, target, detail)
        can_refund = depth >= dots_down
        try:
            advancement.lower_to(char.model_copy(deep=True), target, wanted, "probe", detail)
            can_reduce = True
        except advancement.AdvancementError:
            can_reduce = False
        if not can_refund and not can_reduce:
            self._notify("Nothing to take back here — no recent purchase of this trait, "
                         "and it is already at its minimum.", "warning")
            refresh()
            return
        refund_xp = sum(e.cost for e in char.xp_log[len(char.xp_log) - dots_down:]) \
            if can_refund else 0
        noun = "dot" if dots_down == 1 else "dots"

        dialog = QDialog(self)
        dialog.setWindowTitle(f"Lower by {dots_down} {noun}")
        lay = QVBoxLayout(dialog)
        intro = QLabel("Taking experience back and suffering a permanent loss are "
                       "different events. Which is this?")
        intro.setWordWrap(True)
        lay.addWidget(intro)

        def _go(action) -> None:
            try:
                action()
            except advancement.AdvancementError as ex:
                self._notify(str(ex), "warning")
                return
            dialog.accept()
            self._refresh_after(target, refresh)
            self._changed()

        refund = QPushButton(f"Undo purchase — refund {refund_xp} XP")
        refund.setEnabled(can_refund)
        refund.clicked.connect(lambda: _go(
            lambda: advancement.refund_to(self._ruleset, char, target, wanted, detail)))
        lay.addWidget(refund)
        if not can_refund:
            note = QLabel(f"Only {depth} recent purchase(s) of this trait can be refunded — "
                          f"undo is last-in-first-out, so anything bought since must go first.")
            note.setWordWrap(True)
            note.setStyleSheet("color:#a8a5a0; font-style:italic;")
            lay.addWidget(note)
        reason = QLineEdit()
        reason.setPlaceholderText("reason (e.g. a curse, a Charm's permanent cost)")
        lay.addWidget(reason)
        curse = QPushButton("Permanent loss — free, refunds no XP")
        curse.setEnabled(can_reduce)
        curse.clicked.connect(lambda: _go(
            lambda: advancement.lower_to(self._ruleset, char, target, wanted,
                                         reason.text().strip(), detail)))
        lay.addWidget(curse)
        if not can_reduce:
            note = QLabel("A permanent loss is logged and undoable, reaches chargen "
                          "dots, and gives back no experience.")
            note.setWordWrap(True)
            note.setStyleSheet("color:#a8a5a0;")
            lay.addWidget(note)
        cancel = QPushButton("Cancel")
        cancel.clicked.connect(dialog.reject)
        lay.addWidget(cancel)
        dialog.exec()

    # ------------------------------------------------------------------ #
    # structural mutators
    # ------------------------------------------------------------------ #

    def _reset_camp_for_origin(self) -> None:
        camp, calling, granted = validate.default_camp_and_calling(self._ruleset, self._char())
        char = self._char()
        char.camp, char.calling = camp, calling
        char.granted_charms = granted

    def _drop_orphaned_elemental_powers(self) -> None:
        char = self._char()
        legal = validate.legal_elemental_powers(self._ruleset, char)
        if char.elemental_powers != legal:
            n = len(char.elemental_powers)
            char.elemental_powers = legal
            self._notify(f"Cleared {n} Elemental Power{'s' if n != 1 else ''} — they belong "
                         "to the Elemental heritage (PG p.68).", "warning")

    def set_exalt_type(self, value: str) -> None:
        char = self._char()
        char.exalt_type = value
        valid = [cd.id for cd in self._ruleset.castes.values() if cd.exalt_type == value]
        if char.caste not in valid:
            char.caste = valid[0] if valid else ""
        origins = viewmod._origin_options(self._ruleset, char)
        char.origin = next(iter(origins)) if origins else ""
        nb = self._ruleset.budgets_for(value, char.origin, char.upbringing)
        if char.essence_rating < nb.essence_start:
            char.essence_rating = nb.essence_start
        elif nb.essence_start_cap and char.essence_rating > nb.essence_start_cap:
            char.essence_rating = nb.essence_start
        self._reset_camp_for_origin()
        self._drop_orphaned_elemental_powers()
        self.reload()
        if self._on_theme_change is not None:
            self._on_theme_change()

    def set_caste(self, value: str) -> None:
        char = self._char()
        char.caste = value
        origins = viewmod._origin_options(self._ruleset, char)
        if char.origin not in origins:
            char.origin = next(iter(origins)) if origins else ""
            char.upbringing = ""
            self._reset_camp_for_origin()
        self._drop_orphaned_elemental_powers()
        self.reload()

    def set_origin(self, value: str) -> None:
        char = self._char()
        char.origin = value
        char.upbringing = ""
        self._reset_camp_for_origin()
        self._drop_orphaned_elemental_powers()
        self.reload()

    def set_upbringing(self, value: str) -> None:
        self._char().upbringing = value
        self.reload()

    def set_favored(self, values: list) -> None:
        self._char().favored_abilities = list(values)
        self.reload()

    def set_favored_attributes(self, values: list) -> None:
        self._char().favored_attributes = list(values)
        self.reload()

    def add_craft(self) -> None:
        self._char().crafts.append(CraftRating(focus="", rating=1))
        self.reload()

    def remove_craft(self, idx: int) -> None:
        del self._char().crafts[idx]
        self.reload()

    def set_camp(self, camp_id: str) -> None:
        camp_actions.set_camp(self._ruleset, self._char(), camp_id)
        self.reload()

    def set_calling(self, calling_id: str) -> None:
        camp_actions.set_calling(self._char(), calling_id)
        self.reload()

    def set_camp_choice(self, choice_index: int, key: str) -> None:
        self._camp_write(camp_actions.set_camp_choice(
            self._ruleset, self._char(), choice_index, key))

    def set_camp_choice_charms(self, choice_index: int, ids: list) -> None:
        self._camp_write(camp_actions.set_camp_choice_charms(
            self._ruleset, self._char(), choice_index, ids))

    def _camp_write(self, refusal) -> None:
        """⚠ A refusal needs BOTH actions: show the reason, and RELOAD in every case. After
        a refusal, the control shows a value that the character does not hold. The rebuild
        returns the control to the correct value. Without it, the dropdown looks broken."""
        if refusal:
            self._notify(refusal, "warning")
        self.reload()

    def add_college(self) -> None:
        """A new College row. Its default is a house of the character's own Maiden. Thus the
        row counts toward the own-house minimum, and it does not start as an error."""
        ruleset, char = self._ruleset, self._char()
        own = next((cid for cid, col in ruleset.colleges.items()
                    if col.house == char.caste), None)
        char.colleges.append(
            CollegeRating(college_id=own or next(iter(ruleset.colleges), ""), rating=1))
        self.reload()

    def remove_college(self, idx: int) -> None:
        del self._char().colleges[idx]
        self.reload()

    def _info_button(self, row, make_info, accent_colour: str) -> None:
        """Append the ⓘ that opens a trait's core-book reference text to `row`.

        `make_info` returns a `viewmod.TraitInfo` or None. This method calls it now, to
        decide if the button exists. A ruleset with no trait text gets no button. ⚠ It
        calls `make_info` AGAIN on the click. Thus the marked rung is the rating at the
        time of the click."""
        if make_info() is None:
            return
        btn = QPushButton("i")
        btn.setFixedSize(18, 18)
        btn.setStyleSheet(_TINY_BUTTON)
        btn.setToolTip("What this rating means (core rulebook)")
        btn.clicked.connect(
            lambda _=False: _trait_reference_dialog(self, make_info(), accent_colour))
        row.addWidget(btn)

    def _specialty_rows(self, group, ability: AbilityName, locked: bool) -> None:
        """One indented child row per specialty GROUP under its Ability's dot row.

        Before the lock, the user can edit the name, and ✕ removes one instance. After the
        lock, the row is read-only, because a removal in play is an undo, not a delete. The
        Charms rows follow the same rule."""
        char = self._char()
        for name, count in viewmod.specialty_groups(char, ability):
            row = QHBoxLayout()
            row.setContentsMargins(24, 0, 0, 0)
            if locked:
                label = QLabel(f"{name or '(unnamed)'}{f'  ×{count}' if count > 1 else ''}")
                label.setStyleSheet("color:#a8a5a0; font-size:9pt;")
                row.addWidget(label, 1)
            else:
                edit = QLineEdit(name)
                edit.setObjectName(f"specialty.name.{ability.value}.{name}")
                edit.setPlaceholderText("specialty")
                edit.setMaximumWidth(150)
                edit.setStyleSheet("font-size:9pt;")
                edit.editingFinished.connect(
                    lambda a=ability, old=name, e=edit:
                    e.text() != old and self.rename_spec_group(a, old, e.text()))
                row.addWidget(edit)
                if count > 1:
                    tally = QLabel(f"×{count}")
                    tally.setStyleSheet("color:#a8a5a0; font-size:9pt;")
                    row.addWidget(tally)
                drop = QPushButton("✕")
                drop.setFixedSize(18, 18)
                drop.setStyleSheet(_TINY_BUTTON)
                drop.setToolTip("Remove one instance")
                drop.clicked.connect(
                    lambda _=False, a=ability, n=name: self.drop_spec_instance(a, n))
                row.addWidget(drop)
                row.addStretch(1)
            group.addLayout(row)

    def _add_specialty(self, ability: AbilityName) -> None:
        """Before the lock, add a blank row, and the user names it in place. After the lock,
        a specialty is a PURCHASE. Thus the user names it and the engine prices it first. An
        empty row after the lock has already cost XP."""
        if not self._char().chargen_locked:
            self.add_spec_to(ability)
            return
        ruleset, char = self._ruleset, self._char()
        dialog = QDialog(self)
        dialog.setWindowTitle(f"Buy a specialty in {_label(ability.value)}")
        lay = QVBoxLayout(dialog)
        lay.addWidget(QLabel(f"{_label(ability.value)} — "
                             f"{costs.specialty_cost(ruleset, char)} XP"))
        name = QLineEdit()
        name.setObjectName("specialty.new")
        name.setPlaceholderText("specialty name")
        lay.addWidget(name)
        note = QLabel("Max 3 per Ability; take the same one twice to stack it.")
        note.setWordWrap(True)
        note.setStyleSheet("color:#a8a5a0;")
        lay.addWidget(note)

        def _go() -> None:
            try:
                advancement.add_specialty(ruleset, char, ability, name.text().strip())
            except advancement.AdvancementError as ex:
                self._notify(str(ex), "warning")
                return
            dialog.accept()
            self.reload()

        buy = QPushButton("Buy")
        buy.clicked.connect(_go)
        lay.addWidget(buy)
        cancel = QPushButton("Cancel")
        cancel.clicked.connect(dialog.reject)
        lay.addWidget(cancel)
        dialog.exec()

    def add_spec_to(self, ability: AbilityName, name: str = "") -> None:
        """Append one instance of a specialty to a NAMED Ability.

        The control of each Ability knows its Ability. Thus the user does not add a blank
        row and then change its target. ⚠ Do NOT apply the limit here. Chargen writes the
        list, and `validate.check_specialties` reports an Ability above the limit. That
        check also covers a save that arrives above the limit. A limit on the add is a rule
        that the engine does not state."""
        self._char().specialties.append(
            Specialty(ability=ability, name=name, rating=1))
        self.reload()

    def rename_spec_group(self, ability: AbilityName, old: str, new: str) -> None:
        """Rename every instance in a group. ⚠ The group IS the specialty. Two rows named
        "Swords" are one specialty that the character took two times. If you rename one row
        and not the other, the group divides into two specialties."""
        for sp in self._char().specialties:
            if sp.ability == ability and sp.name == old:
                sp.name = new
        self._changed()

    def drop_spec_instance(self, ability: AbilityName, name: str) -> None:
        """Remove ONE instance from a group. The row goes away with the last instance."""
        specialties = self._char().specialties
        for i, sp in enumerate(specialties):
            if sp.ability == ability and sp.name == name:
                del specialties[i]
                break
        self.reload()

    def set_virtue_flaw_virtue(self, virtue: VirtueName) -> None:
        """Set which Virtue is flawed, keeping any description already written.

        ⚠ Reload the page. Do not draw the control in place. The sample-Flaw dropdown next
        to this control is built from the flawed Virtue. Without the rebuild, it offers the
        Flaws of the OLD Virtue, at the moment when the user reads it."""
        char = self._char()
        desc = char.virtue_flaw.description if char.virtue_flaw else ""
        char.virtue_flaw = VirtueFlaw(virtue=virtue, description=desc)
        self.reload()

    def set_virtue_flaw_sample(self, flaw_id: str) -> None:
        """Copy a sample Flaw's printed text into the free-text description.

        ⚠ Store a COPY, not a reference (decision 0007: ids for invariant content, inline
        copies for variable content). The user edits this text, because the book gives
        these Flaws as a guide to severity. A stored id makes an edited Flaw report that it
        is the printed Flaw."""
        flaw = self._ruleset.virtue_flaw_catalog.get(flaw_id or "")
        if flaw is None:
            return
        self.set_virtue_flaw_desc(flaw.description)
        self.reload()

    def set_virtue_flaw_desc(self, text: str) -> None:
        char = self._char()
        if char.virtue_flaw is None:
            char.virtue_flaw = VirtueFlaw(virtue=VirtueName.COMPASSION, description=text)
        else:
            char.virtue_flaw.description = text

    def _do_trait(self, action) -> None:
        try:
            action()
        except advancement.AdvancementError as ex:
            self._notify(str(ex), "warning")
            return
        self.reload()

    def _lower_willpower(self) -> None:
        dialog = QDialog(self)
        dialog.setWindowTitle("Permanent Willpower loss")
        lay = QVBoxLayout(dialog)
        intro = QLabel("Free, refunds no XP, logged and undoable. To take back a "
                       "PURCHASE instead, use Undo in the Experience card.")
        intro.setWordWrap(True)
        lay.addWidget(intro)
        reason = QLineEdit()
        reason.setPlaceholderText("reason (e.g. a curse)")
        lay.addWidget(reason)

        def _go() -> None:
            try:
                advancement.lower_willpower(self._char(), reason.text().strip(),
                                            ruleset=self._ruleset)
            except advancement.AdvancementError as ex:
                self._notify(str(ex), "warning")
                return
            dialog.accept()
            self.reload()

        go = QPushButton("Lower by 1")
        go.clicked.connect(_go)
        lay.addWidget(go)
        cancel = QPushButton("Cancel")
        cancel.clicked.connect(dialog.reject)
        lay.addWidget(cancel)
        dialog.exec()

    # ------------------------------------------------------------------ #
    # body
    # ------------------------------------------------------------------ #

    def _cap_for(self, mf_effects, a: AttributeName, b, attr_trait_cap) -> int:
        cap = mf_effects.attribute_caps.get(a.value, attr_trait_cap)
        origin_cap = b.attribute_caps.get(a.value)
        return min(cap, origin_cap) if origin_cap else cap

    def _hold_scroll(self, saved: int) -> None:
        """Keep the body scrolled where it was across the rebuild just done.

        This method operates with the height hold above. The layout pass of a rebuild can
        move the scrollbar with a direct `setValue`, not with a range change only. Thus
        this method applies the saved position again on each range change and each value
        change, for a short period. It then releases the scrollbar, and the user controls
        it again. ⚠ Drop a previous hold first. `reload()` runs more than one time at
        start, and an old hold restores an old position."""
        bar = self._body_scroll.verticalScrollBar()
        self._drop_scroll_hold()
        self._scroll_hold_saved = saved

        def restore(*_args) -> None:
            bar.setValue(min(saved, bar.maximum()))

        self._scroll_hold_restore = restore
        bar.rangeChanged.connect(restore)
        bar.valueChanged.connect(restore)
        bar.setValue(min(saved, bar.maximum()))

        def release() -> None:
            if self._scroll_hold_restore is restore:
                self._drop_scroll_hold()

        QTimer.singleShot(120, release)

    def _drop_scroll_hold(self) -> None:
        hold = getattr(self, "_scroll_hold_restore", None)
        self._scroll_hold_restore = None
        if hold is None:
            return
        try:
            bar = self._body_scroll.verticalScrollBar()
            bar.rangeChanged.disconnect(hold)
            bar.valueChanged.disconnect(hold)
        except (RuntimeError, TypeError):
            pass

    def _changed(self) -> None:
        """Apply a change that moves the readouts only, for example a dot click, a name
        edit or an XP adjustment. This method runs the registered totals again, and it
        calls `on_change` for the readout and the status strip of the shell. The dot tracks
        of the body have already refreshed themselves."""
        for tally in self._tallies:
            tally()
        if self._on_change is not None:
            self._on_change()


def _label(value: str) -> str:
    return value.replace("_", " ").title()
