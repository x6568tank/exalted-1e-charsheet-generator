"""Thaumaturgy controls for one web picker."""

from __future__ import annotations

from nicegui import ui

from ..engine import advancement
from ..engine.thaum_actions import (
    add_thaum_orientation,
    buy_custom_ritual,
    buy_thaum_art,
    buy_thaum_entry,
    buy_thaum_specialty,
    drop_thaum_art,
    drop_thaum_entry,
    drop_thaum_specialty,
    lower_thaum_science,
    raise_thaum_science,
)
from ..models.character import Character
from ..models.rules import Orientation, RuleSet
from . import view as viewmod


def make_thaum_panel(ruleset: RuleSet, character: Character, state, pal, readout, in_play):
    # ---- Thaumaturgy (Player's Guide CH3) --------------------------------- #
    # Not a splat: each character has this page (p.114). Four sub-tabs for four
    # shapes: Art (binary), Science (rated), ritual (levelled), formula (flat). See
    # docs/status/thaumaturgy.md.
    #
    # view.build_thaum_picker gives each gate, price and label. Purchases edit the
    # chargen lists before the lock and go through engine.advancement after it.

    THAUM_TABS = {"arts": "Arts", "sciences": "Sciences",
                  "rituals": "Rituals", "formulas": "Formulas"}

    def _thaum_changed() -> None:
        thaum_panel.refresh()
        readout.refresh()

    def _thaum_do(action) -> None:
        """Run one purchase or drop and report it. The module-level thaum_* functions
        own the state change and raise on refusal; this only surfaces the outcome."""
        try:
            ui.notify(action(), type="positive")
        except advancement.AdvancementError as ex:
            ui.notify(str(ex), type="warning")
            return
        _thaum_changed()

    def _no_thaum_drop() -> None:
        ui.notify("Bought with experience — undo it on the Edit tab.", type="info")

    def set_thaum_tab(value: str) -> None:
        if not value or value == state["thaum_tab"]:
            return                      # the echo from rebuilding the tab bar
        state["thaum_tab"] = value
        thaum_panel.refresh()

    def set_orientation(value: str) -> None:
        """The regional version new rituals and formulas are learned in (p.124).
        One page-level choice rather than a control per row: a thaumaturge learns in
        the tradition they were taught, so it is a mode, not a per-purchase decision."""
        state["orientation"] = value
        thaum_panel.refresh()

    def _orientation() -> Orientation:
        return Orientation(state["orientation"])

    def set_thaum_narrow(art_id: str, name: str, value: bool) -> None:
        """Remember the intent to narrow an aspect before it is bought. Narrowing is
        Summoning's alone (p.127) and halves the cost, so it must be decided at
        purchase time — `ArtSpecialty.narrowed` is stored, not inferred."""
        state["thaum_narrow"][f"{art_id}:{name}"] = bool(value)

    def toggle_thaum_art(row) -> None:
        if row.owned and in_play():
            _no_thaum_drop()
        elif row.owned:
            _thaum_do(lambda: drop_thaum_art(ruleset, character, row.id))
        else:
            _thaum_do(lambda: buy_thaum_art(ruleset, character, row.id))

    def toggle_thaum_specialty(row) -> None:
        if row.owned and in_play():
            _no_thaum_drop()
        elif row.owned:
            _thaum_do(lambda: drop_thaum_specialty(character, row.art_id, row.name))
        else:
            _thaum_do(lambda: buy_thaum_specialty(
                ruleset, character, row.art_id, row.name,
                narrowed=bool(state["thaum_narrow"].get(f"{row.art_id}:{row.name}"))))

    def add_custom_specialty(art_id: str, name: str) -> None:
        _thaum_do(lambda: buy_thaum_specialty(ruleset, character, art_id, name))

    def raise_science(row) -> None:
        _thaum_do(lambda: raise_thaum_science(ruleset, character, row.id))

    def lower_science(row) -> None:
        if in_play():
            _no_thaum_drop()
            return
        _thaum_do(lambda: lower_thaum_science(ruleset, character, row.id))

    def toggle_thaum_entry(row) -> None:
        if row.owned and in_play():
            _no_thaum_drop()
        elif row.owned:
            _thaum_do(lambda: drop_thaum_entry(character, row.kind, row.key))
        else:
            _thaum_do(lambda: buy_thaum_entry(
                ruleset, character, row.kind, row.key, _orientation()))

    def add_orientation(row, value: str) -> None:
        _thaum_do(lambda: add_thaum_orientation(
            ruleset, character, row.kind, row.key, Orientation(value)))

    def add_custom_ritual(name: str, level) -> None:
        _thaum_do(lambda: buy_custom_ritual(
            ruleset, character, name, level, _orientation()))

    def _thaum_price_label(price: int, currency: str) -> str:
        return f"{price} {currency}"

    def _thaum_buy_button(*, owned: bool, available: bool, reason: str,
                          price: int, currency: str, on_add, on_drop) -> None:
        """One purchase control, in whichever of the three states a row can be in:
        owned (droppable at chargen, frozen in play), available (priced), or locked
        (the engine's reason on the tooltip)."""
        if owned:
            if in_play():
                ui.label("owned").classes("text-xs text-gray-500 w-20 text-right")
            else:
                ui.button(icon="remove", on_click=lambda _=None: on_drop()).props(
                    "flat dense round color=grey").tooltip("Drop")
        elif available:
            ui.button(_thaum_price_label(price, currency),
                      on_click=lambda _=None: on_add()).props(
                f"dense unelevated color={pal.button}")
        else:
            ui.button(icon="lock", on_click=lambda _=None: ui.notify(
                reason, type="warning")).props("flat dense round color=grey") \
                .tooltip(reason)

    @ui.refreshable
    def thaum_panel() -> None:
        if state["group"] != "thaum":
            return
        v = viewmod.build_thaum_picker(ruleset, character)
        with ui.card().classes(f"w-full p-3 gap-3 {pal.card}"):
            # ---- header: sub-tabs, orientation, what it costs --------------- #
            with ui.row().classes("w-full items-center gap-3 no-wrap"):
                # Real ui.tabs rather than a ui.toggle: four named sub-pages is what
                # tabs are for, and unlike a toggle's options each tab is its own
                # element — which is also the only way a click on one is reachable.
                with ui.tabs(value=state["thaum_tab"],
                             on_change=lambda e: set_thaum_tab(e.value)) \
                        .props("dense no-caps").style(f"color:{pal.accent}"):
                    for _key, _label in THAUM_TABS.items():
                        ui.tab(_key, label=_label)
                ui.space()
                if state["thaum_tab"] in ("rituals", "formulas"):
                    ui.select({o.value: o.value for o in Orientation},
                              value=state["orientation"], label="Learn as",
                              on_change=lambda e: set_orientation(e.value)) \
                        .classes("w-36").tooltip(
                        "The regional tradition a new ritual or formula is learned "
                        "in (p.124). Further versions cost a flat point each.")
                ui.label(f"Occult {v.occult}").classes("text-xs text-gray-500")
            if not v.usable:
                ui.label(v.usable_note).classes("text-xs italic text-amber-700")
            if v.free_note:
                ui.label(v.free_note).classes("text-xs italic").style(
                    f"color:{pal.accent}")
            ui.separator()

            if state["thaum_tab"] == "arts":
                _thaum_arts(v)
            elif state["thaum_tab"] == "sciences":
                _thaum_sciences(v)
            else:
                _thaum_entries_ui(v, state["thaum_tab"][:-1])   # 'rituals' -> 'ritual'

            # ---- what has been bought -------------------------------------- #
            # From the engine enumeration and its prices, thus the free grants shown
            # are the ones charged. Do not recalculate from the rows above.
            if v.owned:
                ui.separator()
                with ui.row().classes("w-full items-baseline gap-2"):
                    ui.label("Bought").classes(
                        "text-xs font-bold tracking-widest").style(f"color:{pal.accent}")
                    ui.label(f"{v.total} {v.currency} total").classes(
                        "text-xs text-gray-600")
                for row in v.owned:
                    with ui.row().classes("w-full items-center gap-2 no-wrap"):
                        ui.label(row.label).classes("text-xs flex-1 truncate")
                        if row.free:
                            ui.label("free").classes("text-xs italic").style(
                                f"color:{pal.accent}")
                        ui.label(f"{row.cost} {v.currency}").classes(
                            "text-xs font-mono text-gray-600 w-16 text-right")

    def _thaum_arts(v) -> None:
        for art in v.arts:
            with ui.expansion(art.name).classes("w-full").props("dense"):
                with ui.row().classes("w-full items-center gap-2 no-wrap"):
                    ui.label(f"Occult {art.min_occult}"
                             f"{' · ' + art.roll if art.roll else ''}"
                             f"{' · ' + art.cost_text if art.cost_text else ''}"
                             ).classes("text-xs text-gray-600 flex-1")
                    _thaum_buy_button(
                        owned=art.owned, available=art.available, reason=art.reason,
                        price=art.price, currency=v.currency,
                        on_add=lambda a=art: toggle_thaum_art(a),
                        on_drop=lambda a=art: toggle_thaum_art(a))
                if art.owned:
                    ui.label("Trained: +2 dice to attempts in this Art.").classes(
                        "text-xs").style(f"color:{pal.accent}")
                if art.description:
                    ui.label(art.description).classes("text-xs text-gray-600")
                ui.label("Specialties — +1 die each, at most two applied to any one "
                         "roll. The Art itself is not required to buy one (p.126).") \
                    .classes("text-xs text-gray-500 mt-1")
                for spec in art.specialties:
                    with ui.row().classes("w-full items-center gap-2 no-wrap"):
                        label = spec.name if spec.printed else f"{spec.name} (custom)"
                        ui.label(label).classes("text-xs flex-1 truncate").tooltip(
                            spec.description or "")
                        if spec.min_occult:
                            ui.label(f"Occult {spec.min_occult}").classes(
                                "text-xs text-gray-400")
                        if spec.narrowed:
                            ui.label("narrowed").classes("text-xs italic").style(
                                f"color:{pal.accent}")
                        elif art.allows_narrowing and not spec.owned and spec.printed:
                            # Summoning alone (p.127): narrowing halves the cost and
                            # is recorded on the sheet, so it is chosen before buying.
                            ui.checkbox(
                                "narrow",
                                value=bool(state["thaum_narrow"].get(
                                    f"{spec.art_id}:{spec.name}")),
                                on_change=lambda e, s=spec: set_thaum_narrow(
                                    s.art_id, s.name, e.value)) \
                                .props(f"dense color={pal.button}").tooltip(
                                "Further limit this aspect (e.g. 'War Gods') for half "
                                "cost, noted on the sheet (p.127).")
                        # ⚠ The button price follows the narrow checkbox (p.127,
                        # `narrowed_price`).
                        will_narrow = bool(state["thaum_narrow"].get(
                            f"{spec.art_id}:{spec.name}")) and not spec.owned
                        _thaum_buy_button(
                            owned=spec.owned, available=spec.available,
                            reason=spec.reason,
                            price=spec.narrowed_price if will_narrow else spec.price,
                            currency=v.currency,
                            on_add=lambda s=spec: toggle_thaum_specialty(s),
                            on_drop=lambda s=spec: toggle_thaum_specialty(s))
                # Player-invented specialties are explicitly invited (p.126).
                with ui.row().classes("w-full items-center gap-2 no-wrap mt-1"):
                    custom = ui.input(placeholder="Own specialty, e.g. Local Fair Folk") \
                        .props("dense outlined").classes("flex-1")
                    ui.button("Add", on_click=lambda _=None, a=art, c=custom: (
                        add_custom_specialty(a.id, c.value), c.set_value(""))) \
                        .props(f"dense flat color={pal.button}")

    def _thaum_sciences(v) -> None:
        for sci in v.sciences:
            with ui.expansion(f"{sci.name}  {'●' * sci.rating}"
                              f"{'○' * (sci.max_rating - sci.rating)}") \
                    .classes("w-full").props("dense"):
                with ui.row().classes("w-full items-center gap-2 no-wrap"):
                    ui.label(f"{sci.rating} / {sci.max_rating}"
                             f"{' · ' + sci.roll if sci.roll else ''}"
                             f"{' · ' + sci.cost_text if sci.cost_text else ''}"
                             ).classes("text-xs text-gray-600 flex-1")
                    if sci.rating and not in_play():
                        ui.button(icon="remove",
                                  on_click=lambda _=None, s=sci: lower_science(s)) \
                            .props("flat dense round color=grey").tooltip("Lower")
                    if sci.can_raise:
                        ui.button(f"+1 · {sci.next_price} {v.currency}",
                                  on_click=lambda _=None, s=sci: raise_science(s)) \
                            .props(f"dense unelevated color={pal.button}")
                    else:
                        ui.button(icon="lock", on_click=lambda _=None, s=sci: ui.notify(
                            s.reason, type="warning")).props(
                            "flat dense round color=grey").tooltip(sci.reason)
                for extra in ((sci.time, "Time"), (sci.duration, "Duration")):
                    if extra[0]:
                        ui.label(f"{extra[1]}: {extra[0]}").classes(
                            "text-xs text-gray-600")
                if sci.description:
                    ui.label(sci.description).classes("text-xs text-gray-600")
                # Rendered 1..max_rating, so Alchemy's undescribed five-dot rung shows
                # as an empty rung instead of pulling the six-dot text down (p.136).
                for rung in sci.levels:
                    held = rung.rating <= sci.rating
                    text = rung.description or "(no description printed at this level)"
                    with ui.row().classes("w-full items-start gap-2 no-wrap"):
                        ui.label("●" * rung.rating).classes(
                            "text-xs font-mono w-16").style(
                            f"color:{pal.accent if held else '#9ca3af'}")
                        ui.label(text).classes(
                            f"text-xs flex-1 {'' if rung.description else 'italic'} "
                            f"{'text-gray-700' if held else 'text-gray-400'}")

    def _thaum_entries_ui(v, kind: str) -> None:
        rows = v.rituals if kind == "ritual" else v.formulas
        if kind == "ritual":
            ui.label("A thaumaturge must have Occult equal to the ritual's level "
                     "(p.148).").classes("text-xs text-gray-500")
        else:
            ui.label("Formulas and procedures are a flat point each, whatever their "
                     "level.").classes("text-xs text-gray-500")
        for row in rows:
            with ui.column().classes("w-full gap-0"):
                with ui.row().classes("w-full items-center gap-2 no-wrap"):
                    ui.label(f"{row.name}").classes("text-sm flex-1 truncate")
                    ui.label(f"level {row.level}").classes("text-xs text-gray-500")
                    if row.custom:
                        ui.label("custom").classes("text-xs italic text-gray-400")
                    if row.owned:
                        ui.label(", ".join(row.orientations)).classes(
                            "text-xs").style(f"color:{pal.accent}")
                        remaining = [o.value for o in Orientation
                                     if o.value not in row.orientations]
                        if remaining:
                            with ui.button(icon="add_location_alt").props(
                                    "flat dense round color=grey").tooltip(
                                    f"Add another regional version — "
                                    f"{row.orientation_price} {v.currency}"):
                                with ui.menu():
                                    for value in remaining:
                                        ui.menu_item(
                                            value,
                                            lambda _=None, r=row, o=value:
                                                add_orientation(r, o))
                    _thaum_buy_button(
                        owned=row.owned, available=row.available, reason=row.reason,
                        price=row.price, currency=v.currency,
                        on_add=lambda r=row: toggle_thaum_entry(r),
                        on_drop=lambda r=row: toggle_thaum_entry(r))
                for label, value in row.detail:
                    ui.label(f"{label}: {value}").classes("text-xs text-gray-600")
                if row.description:
                    ui.label(row.description).classes("text-xs text-gray-500")
                ui.separator()
        if kind == "ritual":
            # Catalogue + custom by decision: the chapter prints five rituals and
            # expects STs to write more (p.148).
            with ui.row().classes("w-full items-center gap-2 no-wrap mt-1"):
                name = ui.input(placeholder="Custom ritual name").props(
                    "dense outlined").classes("flex-1")
                level = ui.number(label="Level", value=1, min=1, max=5,
                                  format="%d").props("dense outlined").classes("w-24")
                ui.button("Add ritual", on_click=lambda _=None, n=name, l=level: (
                    add_custom_ritual(n.value, l.value), n.set_value(""))) \
                    .props(f"dense flat color={pal.button}")

    return thaum_panel
