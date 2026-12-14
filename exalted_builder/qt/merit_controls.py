"""Merit and Flaw purchase controls."""

from __future__ import annotations

from PySide6.QtWidgets import (
    QComboBox,
    QHBoxLayout,
    QLabel,
    QSpinBox,
)

from exalted_builder.editor_context import EditorContext
from exalted_builder.engine import merits as meritsmod
from exalted_builder.engine import validate
from exalted_builder.models.character import MeritFlawPurchase
from exalted_builder.ui import view as viewmod

from .theme import MUTED


def muted_label(text: str, *, italic: bool = False) -> QLabel:
    label = QLabel(text)
    label.setWordWrap(True)
    label.setStyleSheet(f"color:{MUTED};" + (" font-style:italic;" if italic else ""))
    return label


class MeritControls:
    """Render the same purchase options during character creation and play."""

    def __init__(self, ruleset, ctx: EditorContext):
        self._ruleset = ruleset
        self._ctx = ctx

    def rules_text(self, lay, definition, *, with_description: bool = True) -> None:
        """The printed cost line, the restrictions, the requirements and the rules text
        below a row. ⚠ Always show the cost line. The engine cannot price some qualifiers,
        for example a rate for each caste or a relative rate. Thus the Storyteller must read
        what the book states.

        `with_description=False` removes the rules text at the end. The catalogue dialog
        uses that form, because its detail pane already shows the same text in full. ⚠ The
        same text two times, one copy scrollable and one copy cut, is a defect. The cost
        line, the restriction line and the requires line are NOT in the detail pane, thus
        they stay."""
        if definition.cost_note:
            lay.addWidget(muted_label(definition.cost_note))
        if definition.exalt_types:
            lay.addWidget(muted_label("Restricted to: " + ", ".join(definition.exalt_types),
                                      italic=True))
        # The requirements of the entry. Thus the user reads them BEFORE the issues panel
        # reports a failure. ⚠ `ui/view/` builds this text. Thus the two shells state the
        # same requirements. Both shells omitted `prerequisites` when each built its own.
        wants = viewmod.merit_requirement_line(
            self._ruleset, definition,
            meritsmod.merits_and_flaws_calc(self._ruleset, self._ctx.character))
        if wants:
            lay.addWidget(muted_label("Requires: " + wants, italic=True))
        if with_description and definition.description:
            # ⚠ Show the WHOLE text. Do not cut it. This detail pane is a scrolling half of
            # a splitter, and the Backgrounds pane next to it prints its description in
            # full. A cut rules text with the rest in a TOOLTIP reads as a defect (human's
            # ruling).
            lay.addWidget(muted_label(" ".join(definition.description.split())))

    def price(self, definition, state) -> tuple[int, int]:
        """Input: a definition and a pending-purchase `state` dict. Output:
        `(points, xp)` for that entry at the selected tier / point value / side."""
        char = self._ctx.character
        price = validate.merit_points(
            definition,
            MeritFlawPurchase(merit_id=definition.id, tier=state.get("tier", ""),
                              points=state.get("points", 0),
                              taken_as=state.get("taken_as", ""),
                              detail=state.get("detail", "")),
            char.exalt_type, char.caste)
        xp = price * self._ruleset.xp_costs_for(char.exalt_type).new_merit_bp_multiplier
        return price, xp

    def side_needed(self, definition, state) -> bool:
        """True when the entry has two sides and the user has selected no side. ⚠ The side
        makes the transaction a cost or a grant. Thus a purchase in this state is not fully
        specified, and the program must refuse it."""
        return definition.kind == "either" and not state.get("taken_as")

    def purchase_block(self, definition, lay, state, on_sync=None):
        """Build the entry-specific purchase controls into `lay`, driving the mutable
        `state` dict (taken_as / tier / points / detail). Input: the definition, a
        layout, the state, and an optional callback fired after each change. Output:
        a `sync()` callable that refreshes the banner and the price line from `state`.

        ⚠ `sync()` writes the text IN PLACE. It never rebuilds a widget. The controls call
        it from their own change signals. A delete of a widget inside its own handler causes
        a Qt crash.

        The in-play card and the catalogue dialog both use this function. Thus the two
        surfaces always give the same price for the same purchase.
        """
        char = self._ctx.character
        head = QHBoxLayout()
        name = QLabel(definition.name)
        name.setStyleSheet("font-weight:600;")
        head.addWidget(name)
        head.addWidget(muted_label(definition.cost_note or ""))
        head.addStretch(1)
        lay.addLayout(head)

        banner = QLabel("")
        banner.setWordWrap(True)
        lay.addWidget(banner)
        price_line = muted_label("")
        controls = QHBoxLayout()

        def sync() -> None:
            # For an entry with two sides, the selected side decides if the transaction is a
            # cost or a grant. Thus it also sets this text. ⚠ With no side selected, the text
            # says so. It must not show the Merit side.
            effective = (state.get("taken_as", "") if definition.kind == "either"
                         else definition.kind)
            banner.setText(viewmod.merit_side_label(effective))
            banner.setStyleSheet("font-weight:600; color:%s;" % (
                "#4ade80" if effective == "flaw"
                else "#d19a3a" if effective == "merit" else "#f87171"))
            points, xp = self.price(definition, state)
            price_line.setText(f"At the selected tier: {points} points = {xp} XP")
            if on_sync is not None:
                on_sync()

        if definition.kind == "either":
            controls.addWidget(QLabel("Take it"))
            side = QComboBox()
            side.addItem("", "")
            side.addItem("as Merit", "merit")
            side.addItem("as Flaw", "flaw")
            side.setCurrentIndex(max(0, side.findData(state.get("taken_as", ""))))
            side.currentIndexChanged.connect(
                lambda _i, s=side: (state.update(taken_as=s.currentData() or ""), sync()))
            controls.addWidget(side)
        # The value controls. They read the entry, and they are the set that chargen offers.
        # ⚠ Do not use one free-text box for two purposes: a tier key for a menu-priced
        # entry, and a point value for a variable-cost entry. That shape caused a defect in
        # the splat filter.
        if definition.cost_options:
            opts = validate.merit_cost_options(definition, char.exalt_type, char.caste)
            tiers = validate.merit_tiers_available(definition, char.exalt_type, char.caste)
            controls.addWidget(QLabel("Oath" if meritsmod.uses_arena(definition)
                                      else "Buying"))
            tier = QComboBox()
            for key, value in opts.items():
                if key in tiers:
                    tier.addItem(f"{viewmod.merit_tier_label(key)} ({value})", key)
            tier.setCurrentIndex(max(0, tier.findData(state.get("tier") or "")))
            state["tier"] = tier.currentData() or ""
            tier.currentIndexChanged.connect(
                lambda _i, t=tier: (state.update(tier=t.currentData() or ""), sync()))
            controls.addWidget(tier)
        elif definition.variable_cost:
            # ⚠ A variable-cost entry STARTS AT ONE. It never starts at zero (human's
            # ruling). At zero, its price is nothing. A confirm then adds a row that costs
            # nothing and gives nothing, and the purchase appears to succeed. ⚠ Write the
            # start value into `state` and into the spin box. The confirm button prices
            # `state`, not the widget.
            rate = meritsmod.forfeit_rate(definition)
            spin = QSpinBox()
            spin.setRange(0, 20)
            if rate:
                controls.addWidget(QLabel(
                    f"{meritsmod.forfeit_trait_label(definition)} dots"))
                dots = (state.get("points", 0) // rate) or 1
                state["points"] = dots * rate
                spin.setValue(dots)
                spin.valueChanged.connect(
                    lambda v, r=rate: (state.update(points=v * r), sync()))
            else:
                controls.addWidget(QLabel("Points"))
                state["points"] = state.get("points", 0) or 1
                spin.setValue(state["points"])
                spin.valueChanged.connect(lambda v: (state.update(points=v), sync()))
            controls.addWidget(spin)
        choices = meritsmod.detail_choices(definition)
        if choices:
            controls.addWidget(QLabel("Applies to"))
            detail = QComboBox()
            detail.addItem("", "")
            for c in choices:
                detail.addItem(c, c)
            detail.setCurrentIndex(max(0, detail.findData(state.get("detail") or "")))
            detail.currentIndexChanged.connect(
                lambda _i, d=detail: (state.update(detail=d.currentData() or ""), sync()))
            controls.addWidget(detail)
        controls.addStretch(1)
        lay.addLayout(controls)
        lay.addWidget(price_line)
        sync()
        return sync
