"""
ui/picker.py — NiceGUI charm-tree picker (Cytoscape).

Renders the prerequisite graph of a Charm category with Cytoscape.js. Nodes are
owned / available / locked (view.build_charm_graph asks the engine). A node tap
learns an available Charm or drops an owned one. A locked Charm shows a notice. The
readout re-runs validation on each change.

**Two modes.** Before the lock: a chargen sheet, with free and reversible picks.
After the lock: a shop. Purchases go through engine.advancement, the price is on the
button, and nothing can be dropped: the only refund is undo of the last purchase, on
the Edit tab.

No game logic here. Cytoscape is VENDORED (`ui/assets.cytoscape_head_html` inlines
`ui/vendor/cytoscape.min.js`): never add a CDN dependency.

Run:
    python -m exalted_builder.ui.picker [path/to/foo.character.json] [--show] [--port N]
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from nicegui import ui

from ..editor_context import load_with_rules
from ..engine import advancement, charm_actions, costs, refit, validate
from ..models.character import Character
from ..models.rules import Orientation, RuleSet, circle_kind
from . import theme
from . import view as viewmod
from .assets import cytoscape_head_html
from .picker_graph import _elements, _node_classes, _style
from .picker_powers import (
    make_augment_panel,
    make_elemental_panel,
    make_forms_panel,
    make_panoply_panel,
    make_paths_panel,
)
from .picker_thaumaturgy import make_thaum_panel
from .saving import SaveFn, save_to_path

_REPO_ROOT = Path(__file__).resolve().parents[2]
_DATA_DIR = _REPO_ROOT / "exalted_builder" / "data"
_EXAMPLE = _REPO_ROOT / "examples" / "ashes-of-dawn.character.json"



# --------------------------------------------------------------------------- #
# Thaumaturgy purchases — RE-EXPORTS from engine/thaum_actions.py
# Defined in the engine (no nicegui) and re-exported: build_picker,
# tests/_ui_main.py and tests/test_thaumaturgy_ui.py call `picker.buy_thaum_art(...)`.
#
# ⚠ They raise `advancement.AdvancementError`, which build_picker catches to turn a
# refusal into a notification. Keep it that way.
# --------------------------------------------------------------------------- #

from ..engine.thaum_actions import (  # noqa: F401  (re-export for existing callers)
    add_thaum_orientation,
    buy_custom_ritual,
    buy_thaum_art,
    buy_thaum_entry,
    buy_thaum_specialty,
    drop_thaum_art,
    drop_thaum_entry,
    drop_thaum_specialty,
    find_thaum_entry,
    lower_thaum_science,
    raise_thaum_science,
    thaum_state_of,
)

# Charm, spell and variant-menu purchases got the same treatment for the same reason
# — `engine/charm_actions.py`. It is reached as a MODULE (`charm_actions.add_ox_body`)
# rather than re-exported: several of build_picker's button handlers share a name with
# the dispatcher they wrap, and importing both names into one file is how the wrapper
# and the wrapped come to be confused for each other.


def build_picker(ruleset: RuleSet, character: Character, save_fn: SaveFn,
                 *, with_header: bool = True, register_events: bool = True,
                 initial_group: str = "", initial_category: str = ""):
    """Render the picker. Return its `toggle(charm_id)`, for a host that owns the
    charm_toggle event (then pass register_events=False). with_header=False omits the
    title/Save bar and the head <script>.

    `initial_group` opens another page ('spells', 'thaum', 'styles', 'forms',
    'panoply'). `initial_category` opens one Charm tree. Each is ignored if the
    character does not have it."""
    pal = theme.palette(character.exalt_type)

    def in_play() -> bool:
        """True once chargen is locked: picks become XP purchases (see the module
        docstring). Read live rather than captured, so the same picker is correct
        either side of a lock."""
        return character.chargen_locked

    def _buy(action) -> bool:
        """Run an engine.advancement purchase; surface its refusal (unaffordable,
        prerequisites, cap) as a notice. True when the character changed."""
        try:
            action()
        except advancement.AdvancementError as ex:
            ui.notify(str(ex), type="warning")
            return False
        return True

    def _act(action, *args, kind: str = "positive") -> bool:
        """Run an `engine.charm_actions` dispatcher and show what it says — its return
        value on success, its `AdvancementError` as a warning on refusal. True when the
        character changed, so a caller can skip its refresh."""
        try:
            ui.notify(action(*args), type=kind)
        except advancement.AdvancementError as ex:
            ui.notify(str(ex), type="warning")
            return False
        return True

    def _afford(cost: int) -> bool:
        return cost <= advancement.xp_available(character)

    def _pretty(cat: str) -> str:
        if ":" in cat:                          # 'martial_arts:snake' -> 'Martial Arts: Snake'
            base, style = cat.split(":", 1)
            # ⚠ Use `view._style_label`, the ONE label generator: the AUTHORED name
            # wins over the slug ("Mantis Style", Caste Book: Eclipse p.73). Then
            # remove the " Style" suffix for the dropdown.
            name = viewmod._style_label(cat, ruleset).removesuffix(" Style")
            return f"{base.replace('_', ' ').title()}: {name}"
        return cat.replace("_", " ").title()

    # A toggle splits the picker into pages: the ability Charm trees, the
    # martial-arts trees (each `martial_arts:*` category, enlightenment included),
    # and the spell list. The ghost Arcanoi have their own page (human's ruling).
    #
    # ⚠ An Arcanos is identified by `min_virtue`, never by a list of categories.
    #
    # ⚠ Except the spirit Charms (exalt_type "Spirit"): they are Virtue-keyed too but
    # are not Arcanoi. The exalt_type exclusion keeps them off the Arcanoi page.
    _arcanoi_categories = {c.category for c in ruleset.charms.values()
                           if c.min_virtue and c.exalt_type != "Spirit"}

    def _group_of(cat: str) -> str:
        if cat.startswith("martial_arts:"):
            return "styles"
        # Resolve the raw category before a `:virtue` split, as for `martial_arts:`.
        # ⚠ A guard: `view.virtue_split` does not split ghost paths. `spirit_templates:*`
        # falls through to the Charms page.
        if cat.split(":", 1)[0] in _arcanoi_categories:
            return "arcanoi"
        return "abilities"

    def _visible_category_options(group: str | None = None) -> dict[str, str]:
        """Return the category options of the selected splat page and group, minus the
        categories a rule hides now: the Dragon-Path gate (DB p241). That gate belongs
        to the character's own splat: it does not apply on a foreign splat page."""
        want = state["group"] if group is None else group
        # A category whose Charms span several Virtues (the spirit Charms) is split
        # into one entry per Virtue so each gets its own tree -- see view.virtue_split.
        cats = sorted(
            sub for cat in {c.category for c in ruleset.charms.values()
                            if viewmod.charm_on_splat_page(ruleset, character, c, state["splat"])
                            and validate.category_available(ruleset, character, c.category)
                            and _group_of(c.category) == want}
            for sub in (viewmod.virtue_split(ruleset, cat) or [cat]))
        return {c: _pretty(c) for c in cats}

    # ---- Splat page (Eclipse generalist rule, core p.127) ------------------- #
    def _foreign_open() -> bool:
        return validate.foreign_charms_open(ruleset, character)

    def _splat_options() -> dict[str, str]:
        """The Splat dropdown's options: the character's own Exalt type always, plus —
        while the caste privilege is open — every other Exalt type with Charms to
        show. One entry means the dropdown is pointless and it stays hidden."""
        opts = {character.exalt_type: character.exalt_type}
        if _foreign_open():
            others = {c.exalt_type for c in ruleset.charms.values()
                      if c.exalt_type and c.exalt_type != character.exalt_type}
            opts.update({s: s for s in sorted(others)})
        return opts

    # The caste privilege is a property of the caste, so whether the Splat control
    # exists at all is fixed for this render; whether it OFFERS anything depends on
    # the Storyteller-permission flag, which is live pre-lock.
    _foreign_caste = validate.foreign_charms_caste(ruleset, character) is not None

    # The spirit Charms live under ONE data category but span all four Virtues; the
    # picker presents them as four trees (one per Virtue, see view.virtue_split), so
    # the category list is expanded the same way -- otherwise _start would land on the
    # un-split 'spirit_templates', which is not an option the dropdown offers.
    _all_categories = sorted(
        sub for cat in {c.category for c in ruleset.charms.values()
                        if validate.charm_matches_splat(character, c, ruleset)}
        for sub in (viewmod.virtue_split(ruleset, cat) or [cat]))
    _start = ("melee" if "melee" in _all_categories
              else (_all_categories[0] if _all_categories else ""))
    state = {"category": _start, "group": _group_of(_start) if _start else "abilities",
             "circle": "", "splat": character.exalt_type,
             # Thaumaturgy page: which sub-tab, the orientation new rituals and
             # formulas are learned in, and the not-yet-bought narrowing intents
             # keyed "art_id:aspect" (see set_thaum_narrow).
             "thaum_tab": "arts", "orientation": Orientation.REALM.value,
             "thaum_narrow": {}}
    _has_abilities = any(_group_of(c) == "abilities" for c in _all_categories)
    _has_styles = any(_group_of(c) == "styles" for c in _all_categories)
    _has_arcanoi = any(_group_of(c) == "arcanoi" for c in _all_categories)
    # Which circles this character could ever reach is fixed by their splat's Occult
    # tree, so the Spells page — and its Circle dropdown — either exists for them or
    # never does. Ordered globally (sorcery Terrestrial→Solar, then necromancy
    # Shadowlands→Void); an Abyssal reaches both tracks, a plain Solar only sorcery.
    _spell_circles = [ce for ce in viewmod.CIRCLE_DISPLAY_ORDER
                      if ce.value in {r.circle for r in viewmod.build_spell_picker(ruleset, character)}]
    _has_spells = bool(_spell_circles)
    _exalt_def = ruleset.exalt_for(character.exalt_type)
    _has_forms = bool(_exalt_def and _exalt_def.form_library)
    # ⚠ Each page exists only when this character has categories IN THAT GROUP. Asking
    # `_all_categories` instead is true for a splat with Charms of ANY kind, which gives
    # a ghost an Abilities page listing nothing — and an empty Charm-tree page is not
    # merely blank: its Category dropdown raises outright when its options are empty,
    # taking the whole picker down with it (adding-a-splat.md trap #3).
    GROUPS: dict[str, str] = {}
    if _has_abilities:
        # Labelled "Charms" (human's ruling): the page holds the main Charm trees of
        # the splat, which can be Attribute-keyed (Lunar).
        #
        # The GROUP KEY stays "abilities": `_group_of`, `_GRAPH_GROUPS` and the page
        # state use it.
        GROUPS["abilities"] = "Charms"
    if _has_styles:
        GROUPS["styles"] = "Martial Arts"
    if _has_arcanoi:
        GROUPS["arcanoi"] = "Arcanoi"
    if _has_spells:
        GROUPS["spells"] = "Spells"
        state["circle"] = _spell_circles[0].value
    if _has_forms:
        GROUPS["forms"] = "Form Library"
    # Thaumaturgy is on each splat (p.114). The dead hold it and cannot use it. The
    # Fair Folk are barred and not playable.
    GROUPS["thaum"] = "Thaumaturgy"
    # The Slot/Panoply manager, for a Charm-Slot splat or an Eclipse who crossed over.
    _has_panoply = refit.supports_refit(ruleset, character)
    if _has_panoply:
        GROUPS["panoply"] = "Vat Refit"
    # The Dragon-King Paths page: a rated-track subsystem with its own pool — not
    # Charms at all (PG pp.175-177). Shown only for a splat that ships paths.
    if ruleset.budgets_for(character.exalt_type, character.origin, character.upbringing).path_dots > 0:
        GROUPS["paths"] = "Paths"
    # The Elemental Powers page (Core p.296 + GoD p.56, PG p.68): Elemental-origin
    # God-Blooded only.
    if validate.elemental_powers_available(ruleset, character):
        GROUPS["elemental"] = "Elemental Powers"

    # The Alchemical "general" category (the 18 Augmentation templates) renders as two
    # per-type pop-ups instead of an 18-node graph. None for every other splat.
    _augment_category = viewmod.augmentation_category(ruleset, character)

    def _is_augment_page() -> bool:
        """True when the current page is the collapsed Augmentation view (Alchemical
        'general'), which replaces the Cytoscape canvas with two pop-up cards."""
        return (_augment_category is not None and state["group"] == "abilities"
                and state["category"] == _augment_category)

    # Every group that renders the Charm-tree canvas and owns the category dropdown.
    # ⚠ Named ONCE. Hardcoding the set at its four use sites means a new page added to
    # three of them renders as a blank tab at the fourth.
    _GRAPH_GROUPS = ("abilities", "styles", "arcanoi")

    def _is_graph_page() -> bool:
        """The Charm-tree groups (Abilities / Martial Arts / Arcanoi) own the category
        dropdown; the Spells and Form Library groups render a plain panel in its place.
        The Augmentation category is still an Abilities page (so it keeps the dropdown)
        but swaps the CANVAS for pop-up cards — see _is_augment_page."""
        return state["group"] in _GRAPH_GROUPS

    # `state["group"]` defaulted to "abilities" before GROUPS was known. If this splat
    # has no Charm-tree page, land on whatever its first real page is (Thaumaturgy for
    # a mortal) rather than a group that does not exist.
    if state["group"] not in GROUPS:
        state["group"] = next(iter(GROUPS))

    # Open on a page other than the Charm trees, when the caller asked for one and
    # this character has it. Applied here rather than at `state` because the page
    # list is not known until GROUPS is complete.
    if initial_group and initial_group in GROUPS:
        state["group"] = initial_group
        if _is_graph_page():
            # A Charm-tree page needs a category that exists in it, or the dropdown
            # would render a value outside its own options.
            options = _visible_category_options()
            # ⚠ `initial_category` is honoured ONLY if it is genuinely on offer for
            # this character. A caller-supplied value that is not in the options is
            # the `ui.select` build-time crash that blanks every sibling tab
            # (adding-a-splat.md trap #3) — so it falls back rather than trusting
            # the caller.
            if initial_category and initial_category in options:
                state["category"] = initial_category
            else:
                state["category"] = next(iter(options), state["category"])

    widgets: dict = {}                          # holds the live group toggle + category <select>

    # ---- Immaculate-vs-standard chargen path banner (Dragon-Blooded) ------- #
    def _immaculate_path_banner() -> None:
        """For a Dragon-Blooded, spell out which chargen Charm path they are on.
        The Immaculate path is triggered by any *Immaculate* Charm — the five
        Dragon-style trees (Air/Earth/Fire/Water/Wood Dragon), NOT Martial Arts in
        general: Five-Dragon Style is Martial Arts but a normal Charm and does not
        switch paths. Counts come from the budget, never hardcoded."""
        if character.exalt_type != "Dragon-Blooded":
            return
        b = ruleset.budgets_for(character.exalt_type, character.origin, character.upbringing)
        if validate.immaculate_martial_artist(ruleset, character):
            msg = (f"Immaculate path — {b.immaculate_charm_count} Charms from one "
                   f"Dragon style; Aspect/Favored minimum waived.")
        else:
            msg = (f"Standard path — {b.charm_count} Charms, ≥{b.charm_min_caste_favored} "
                   f"Aspect/Favored. Pick a Dragon-style (Immaculate) Charm to switch "
                   f"to the Immaculate path.")
        ui.label(msg).classes("text-xs italic").style(f"color:{pal.accent}")

    # ---- live readout ----------------------------------------------------- #
    @ui.refreshable
    def readout() -> None:
        view = viewmod.build_sheet_view(ruleset, character)
        bp = next((i.message for i in view.issues if i.code == "bonus-points"), "")
        errors = [i for i in view.issues if i.severity == "error"]
        if in_play():
            # In play the budget that matters is experience, not the chargen pool
            # (which the snapshot has frozen anyway).
            available = advancement.xp_available(character)
            ui.label(f"{available} XP available").classes("text-sm font-bold").style(
                f"color:{'#15803d' if available >= 0 else '#b91c1c'}")
            ui.label(f"earned {character.xp_earned} · spent {advancement.xp_spent(character)}"
                     ).classes("text-xs text-gray-600")
            ui.label("Undo a purchase in the Experience card on the Edit tab."
                     ).classes("text-xs text-gray-500")
        else:
            slots = viewmod.charm_slot_budget(ruleset, character)
            if slots is not None:
                # Alchemical: you pay for SLOTS, not picks. Show occupancy + the two
                # ceilings the chargen check enforces (General-slot fit, install motes).
                over = slots.over_slots or slots.over_general
                ui.label(
                    f"Slots: {slots.installed}/{slots.general + slots.dedicated} used "
                    f"(General {slots.general} · Dedicated {slots.dedicated}) · "
                    f"Spells: {len(character.spells)}"
                ).classes("text-sm font-semibold").style(
                    f"color:{'#b91c1c' if over else pal.accent}")
                ui.label(
                    f"non-Caste/Favored {slots.noncf}/{slots.general} (General only) · "
                    f"install {slots.motes}/{slots.personal} Personal motes"
                ).classes("text-xs").style(
                    f"color:{'#b91c1c' if slots.over_personal else pal.accent}")
            else:
                # Each Ox-Body and Deadly Beastman Transformation purchase uses a Charm
                # pick from the shared pool. The count comes from the engine
                # enumeration, not from a sum of lists here.
                charm_picks = validate.charm_pick_count(ruleset, character)
                noun = ruleset.exalt_for(character.exalt_type).charm_noun
                ui.label(f"{noun}: {charm_picks} · Spells: {len(character.spells)}").classes(
                    "text-sm font-semibold").style(f"color:{pal.accent}")
            _immaculate_path_banner()
            ui.label(bp).classes("text-xs text-gray-600")
        ui.separator()
        ui.label("✓ Legal" if not errors else f"✗ {len(errors)} error(s)").classes("text-sm font-bold").style(
            "color:#15803d" if not errors else "color:#b91c1c")
        for issue in view.issues:
            if issue.code == "bonus-points":
                continue
            color = {"error": "text-red-600", "warning": "text-amber-600"}.get(issue.severity, "text-gray-500")
            ui.label(f"• {issue.message}").classes(f"text-xs {color}")

    # ---- selected-charm detail panel -------------------------------------- #
    selected = {"id": None}

    @ui.refreshable
    def detail() -> None:
        if selected["id"] and selected["id"] == validate.ox_body_charm_id(ruleset, character):
            ox_body_detail()
            return
        if selected["id"] and selected["id"] == validate.gift_charm_id(ruleset, character):
            gift_detail()
            return
        # Every OTHER variant-menu Charm, keyed off the DATA rather than a third
        # hardcoded id (Environmental Hazard-Resisting Meditation, Zenith p.72-73).
        if selected["id"] and viewmod.package_menu_kind(
                ruleset, character, selected["id"]) == "variant":
            variant_menu_detail(selected["id"])
            return
        d = viewmod.build_charm_detail(ruleset, character, selected["id"]) if selected["id"] else None
        if d is None:
            ui.label("Tap a charm to see its details.").classes("text-xs text-gray-400")
            return
        ui.label(d.name).classes("text-sm font-bold").style(f"color:{pal.accent}")
        ui.label(f"{d.type} · {d.cost}").classes("text-xs text-gray-600")
        # Homebrew is called out wherever a Charm is read, not only on the sheet: a
        # player picking Charms should know which of them no book backs up.
        if d.custom:
            ui.label("✎ Custom (homebrew) Charm — not from a rulebook").classes(
                "text-xs font-semibold text-violet-700")
        _charm = ruleset.charms.get(d.id)
        if d.foreign_splat:
            ui.label(f"{d.foreign_splat} Charm — needs a willing tutor; costs double "
                     "to learn and to use (p.127)").classes("text-xs font-semibold") \
                .style(f"color:{pal.accent}")
        if _charm is not None and validate.is_immaculate_charm(_charm):
            ui.label("Immaculate Order Charm (Fivefold Dragon Method)").classes(
                "text-xs font-semibold").style(f"color:{pal.accent}")
        # A Calling Charm is discounted at both chargen and in play (p.90/p.102), so
        # the card says so where the price is shown.
        if viewmod.is_calling_charm(ruleset, character, d.id):
            ui.label("✧ Calling Charm — discounted").classes(
                "text-xs font-semibold").style(f"color:{pal.accent}")
        # Granted by the training camp: owned, but free — it cost no pick.
        if d.id in character.granted_charms:
            ui.label("Granted by your training camp — no Charm pick spent").classes(
                "text-xs font-semibold").style(f"color:{pal.accent}")
        if d.description:
            ui.label(d.description).classes("text-xs")
        ui.separator()
        ui.label(f"Requires: {d.requirement}").classes("text-xs font-semibold")
        if d.duration:
            ui.label(f"Duration: {d.duration}").classes("text-xs font-semibold")
        if d.prerequisite_groups:
            ui.label("Prerequisite Charms:").classes("text-xs font-semibold")
            for group in d.prerequisite_groups:
                ui.label("• " + " or ".join(group)).classes("text-xs ml-2")
        else:
            ui.label("No prerequisite Charms.").classes("text-xs text-gray-500")
        ui.separator()
        if in_play():
            _charm_buy_button(d)
        elif d.owned:
            # A generic repeatable Charm is owned-but-not-full while the copy count
            # is under its trait cap — offer another purchase alongside Remove (the
            # Mountain Folk Satiation / Stone-Still, CH6 pp.245-246).
            _charm = ruleset.charms.get(d.id)
            _cap = validate._repeatable_purchase_cap(_charm, character) if _charm else 0
            if _cap and character.charms.count(d.id) < _cap:
                ui.button("Add another", icon="add",
                          on_click=lambda: add_another(d.id)).props("dense color=positive")
            ui.button("Remove", icon="remove", on_click=lambda: toggle(d.id)).props("dense color=negative")
        elif d.available:
            ui.button("Add", icon="add", on_click=lambda: toggle(d.id)).props("dense color=positive")
        else:
            ui.button("Add", icon="lock").props("dense disable").tooltip("Prerequisites not met")
        submodule_section(d.id)

    # ---- Submodules (Alchemical, p.89) ------------------------------------ #
    # A submodule permanently upgrades ONE Charm, so it is bought on that Charm's
    # detail card rather than from a catalogue. Dual cost: bonus points at chargen,
    # experience post-lock — the page prints both. Most Charms have none, in which
    # case this renders nothing at all.
    def add_submodule(charm_id: str, key: str) -> None:
        if _act(charm_actions.learn_submodule, ruleset, character, charm_id, key):
            detail.refresh(); readout.refresh()  # spends BP: the budget readout moves

    def remove_submodule(charm_id: str, key: str) -> None:
        if _act(charm_actions.drop_submodule, character, charm_id, key,
                kind="negative"):
            detail.refresh(); readout.refresh()

    def buy_submodule(charm_id: str, key: str) -> None:
        # Post-lock the same dispatcher runs the XP purchase — `learn_submodule`
        # branches on the lock, so this and `add_submodule` are one code path.
        if _act(charm_actions.learn_submodule, ruleset, character, charm_id, key):
            detail.refresh(); readout.refresh()

    def submodule_section(charm_id: str) -> None:
        rows = viewmod.build_submodule_rows(ruleset, character, charm_id)
        if not rows:
            return
        ui.separator()
        ui.label("SUBMODULES").classes("text-xs font-bold tracking-widest").style(
            f"color:{pal.accent}")
        for r in rows:
            with ui.column().classes("w-full gap-0 mb-1"):
                with ui.row().classes("w-full items-center justify-between no-wrap gap-1"):
                    ui.label(r.name).classes("text-xs font-semibold")
                    ui.label(f"{r.xp_cost} XP" if in_play()
                             else f"{r.bp_cost} BP").classes("text-xs text-gray-600")
                if r.requirement:
                    ui.label(f"Requires {r.requirement}").classes("text-xs text-gray-500")
                if r.description:
                    ui.label(r.description).classes("text-xs text-gray-600")
                if r.owned:
                    if in_play():
                        # After the lock the only refund is the LIFO undo on the Edit
                        # tab.
                        ui.label("Purchased.").classes("text-xs text-gray-500")
                    else:
                        ui.button("Remove", icon="remove",
                                  on_click=lambda _=None, c=r.charm_id, k=r.key:
                                  remove_submodule(c, k)).props("dense flat size=sm color=negative")
                elif r.block_reason:
                    ui.button("Add", icon="lock").props("dense flat size=sm disable").tooltip(
                        r.block_reason)
                    ui.label(r.block_reason).classes("text-xs text-amber-700")
                elif in_play():
                    btn = ui.button(f"Buy · {r.xp_cost} XP", icon="shopping_cart",
                                    on_click=lambda _=None, c=r.charm_id, k=r.key:
                                    buy_submodule(c, k)).props("dense flat size=sm color=positive")
                    if not _afford(r.xp_cost):
                        btn.props("disable")
                else:
                    ui.button("Add", icon="add",
                              on_click=lambda _=None, c=r.charm_id, k=r.key:
                              add_submodule(c, k)).props("dense flat size=sm color=positive")

    def _charm_buy_button(d) -> None:
        """The in-play detail-card action: buy at the engine price. A known Charm has
        no Remove (undo is in the XP ledger). A repeatable Charm under its cap offers
        ANOTHER copy (CH6 pp.245-246)."""
        charm = ruleset.charms.get(d.id)
        if charm is None:
            return
        if d.owned:
            # ⚠ Only the LAST XP purchase can be handed back — the log is append-only
            # and undo is LIFO (decision 0004). Offered here rather than only on the
            # Edit tab so the mistake can be fixed where it was made.
            _undo_block = charm_actions.undo_charm_reason(character, d.id)
            if not _undo_block:
                ui.button("Remove — refund XP", icon="undo",
                          on_click=lambda: undo_charm(d.id)).props("dense color=negative")
            _cap = validate._repeatable_purchase_cap(charm, character)
            if not _cap or character.charms.count(d.id) >= _cap:
                if _undo_block:
                    ui.label("Known.").classes("text-xs text-gray-500")
                return
            _price = costs.charm_cost(ruleset, character, charm)
            _btn = ui.button(f"Add another · {_price} XP", icon="add",
                             on_click=lambda: add_another(d.id)).props(
                                 "dense color=positive")
            if not _afford(_price):
                _btn.props("disable")
            ui.label(f"{character.charms.count(d.id)} of {_cap} copies").classes(
                "text-xs text-gray-500")
            return
        cost = costs.charm_cost(ruleset, character, charm)
        if not d.available:
            ui.button(f"Buy · {cost} XP", icon="lock").props("dense disable").tooltip(
                "Prerequisites not met")
            return
        btn = ui.button(f"Buy · {cost} XP", icon="shopping_cart",
                        on_click=lambda: toggle(d.id)).props("dense color=positive")
        if not _afford(cost):
            btn.props("disable")
            ui.label(f"Only {advancement.xp_available(character)} XP available.").classes(
                "text-xs text-gray-500")

    def select(charm_id: str) -> None:
        selected["id"] = charm_id
        detail.refresh()

    # ---- Ox-Body Technique (repeatable, variant menu; chargen) ------------- #
    def add_ox_body(variant_key: str) -> None:
        if _act(charm_actions.add_ox_body, ruleset, character, variant_key):
            detail.refresh(); update_graph()

    def remove_ox_body(index: int) -> None:
        # Post-lock this refuses with a notice rather than doing nothing: the button is
        # still on screen beside an XP-bought package, and a dead button reads as a bug.
        if _act(charm_actions.remove_ox_body, character, index, kind="info"):
            detail.refresh(); update_graph()

    def ox_body_detail() -> None:
        charm = validate.ox_body_charm(ruleset, character)
        if charm is None:
            ui.label("Ox-Body Technique is not in the rule set.").classes("text-xs text-red-600")
            return
        cap = validate.ox_body_cap(ruleset, character)
        bought = len(character.ox_body)
        labels = {v.key: v.label for v in charm.variants}
        ui.label(charm.name).classes("text-sm font-bold").style(f"color:{pal.accent}")
        ui.label(charm.description).classes("text-xs")
        ui.separator()
        # Which trait caps the purchases is per-splat data, never a literal: Lunar
        # Ox-Body counts Stamina where every other splat counts Endurance (p.132).
        cap_trait, cap_unit = viewmod.repeatable_cap_trait(charm)
        ui.label(f"Bought {bought} / {cap}  ·  once per {cap_unit} of {cap_trait}").classes(
            "text-xs font-semibold")
        if bought:
            for i, p in enumerate(character.ox_body):
                with ui.row().classes("w-full items-center justify-between no-wrap gap-1"):
                    ui.label(f"• {labels.get(p.variant, p.variant)}").classes("text-xs")
                    if not in_play():     # in play, undo the purchase from the XP ledger
                        ui.button(icon="remove", on_click=lambda _=None, i=i: remove_ox_body(i)).props(
                            "dense flat round size=sm color=negative")
        ui.separator()
        ox_cost = costs.ox_body_cost(ruleset, character) if in_play() else 0
        ui.label(f"Buy a package  ·  {ox_cost} XP each:" if in_play()
                 else "Add a package:").classes("text-xs font-semibold")
        for v in charm.variants:
            label = f"{v.label}" if not in_play() else f"{v.label} · {ox_cost} XP"
            btn = ui.button(label, icon="add" if not in_play() else "shopping_cart",
                            on_click=lambda _=None, k=v.key: add_ox_body(k)).props("dense color=positive")
            if bought >= cap or (in_play() and not _afford(ox_cost)):
                btn.props("disable")
        if in_play() and bought < cap and not _afford(ox_cost):
            ui.label(f"Only {advancement.xp_available(character)} XP available.").classes(
                "text-xs text-gray-500")
        if bought >= cap:
            ui.label(f"Raise {cap_trait} to buy more." if cap else
                     f"Needs at least 1 {cap_unit} of {cap_trait}.").classes(
                "text-xs text-gray-500")

    # ---- Generic variant-menu Charms (Zenith p.72-73) ---------------------- #
    # Driven entirely off `view.build_package_menu`, so a second Charm of this shape
    # needs data and nothing else — no panel per Charm, unlike Ox-Body's bespoke card.

    def add_variant_purchase(charm_id: str, key: str) -> None:
        if _act(charm_actions.add_variant_purchase, ruleset, character,
                charm_id, [key]):
            _after_charm_change(); readout.refresh()

    def remove_variant_purchase(index: int) -> None:
        if _act(charm_actions.remove_variant_purchase, character, index, kind="info"):
            _after_charm_change(); readout.refresh()

    def variant_menu_detail(charm_id: str) -> None:
        menu = viewmod.build_package_menu(ruleset, character, charm_id)
        if menu is None:
            return
        ui.label(menu.name).classes("text-sm font-bold").style(f"color:{pal.accent}")
        ui.label(menu.description).classes("text-xs")
        ui.separator()
        ui.label(f"Bought {menu.bought} / {menu.cap}  ·  {menu.cap_phrase}").classes(
            "text-xs font-semibold")
        for h in menu.held:
            with ui.row().classes("w-full items-center justify-between no-wrap gap-1"):
                ui.label(f"• {h.label}").classes("text-xs")
                if not in_play():   # in play, undo the purchase from the XP ledger
                    ui.button(icon="remove",
                              on_click=lambda _=None, i=h.index:
                              remove_variant_purchase(i)).props(
                        "dense flat round size=sm color=negative")
        ui.separator()
        ui.label(f"Buy a version  ·  {menu.price} XP each:" if in_play()
                 else "Add a version:").classes("text-xs font-semibold")
        for pick in menu.picks:
            label = pick.label if not in_play() else f"{pick.label} · {menu.price} XP"
            btn = ui.button(label, icon="add" if not in_play() else "shopping_cart",
                            on_click=lambda _=None, k=pick.key:
                            add_variant_purchase(charm_id, k)).props("dense color=positive")
            if (pick.reason or menu.bought >= menu.cap
                    or (in_play() and not _afford(menu.price))):
                btn.props("disable")
            if pick.reason:
                ui.label(pick.reason).classes("text-xs text-gray-500")
        if menu.bought >= menu.cap:
            ui.label(f"Raise {menu.cap_trait} to buy more." if menu.cap else
                     f"Needs at least 1 {menu.cap_unit} of {menu.cap_trait}.").classes(
                "text-xs text-gray-500")

    # ---- Deadly Beastman Transformation Gifts (repeatable, multi-pick; Lunar) -- #
    # Each purchase grants a fixed number of Gift picks (2 first, 1 after, p.124).
    # The Gifts (p.126-127) have prerequisite chains, thus the choice is in a dialog.
    # The detail card shows the purchases and an Add button.

    def remove_gift_purchase(index: int) -> None:
        if _act(charm_actions.remove_gift_purchase, character, index, kind="info"):
            detail.refresh(); update_graph()

    def commit_gift_purchase(keys: list[str]) -> bool:
        """Apply one purchase of the Gift Charm. True when the character changed."""
        if not _act(charm_actions.add_gift_purchase, ruleset, character, keys):
            return False
        detail.refresh(); update_graph()
        return True

    def open_gift_dialog() -> None:
        """The Gift chooser: every Gift on p.126-127 as its own row — name, whether it
        repeats, its description, and (when it cannot be picked) the reason why. The
        selection is local to the dialog and only lands on the character on Confirm,
        so Cancel is a true cancel."""
        charm = validate.gift_charm(ruleset, character)
        if charm is None:
            return
        bought = len(character.beastman_gifts)
        needed = validate.gifts_per_purchase(charm, bought)
        selection: list[str] = []          # ordered, so the cascade prune is stable
        gift_xp = costs.gift_cost(ruleset, character) if in_play() else 0

        # Which Gifts are pickable given the pending selection, and the cascade that
        # drops a chain whose root is unchecked, both live in viewmod.build_package_menu
        # / prune_package_selection — the Qt chooser runs the SAME two.
        def _flip(key: str, on: bool) -> None:
            if on:
                if key not in selection:
                    selection.append(key)
            else:
                if key in selection:
                    selection.remove(key)
                selection[:] = viewmod.prune_package_selection(
                    ruleset, character, charm.id, selection)
            body.refresh()

        with ui.dialog() as dialog, ui.card().classes(
                f"w-[46rem] max-w-full p-4 gap-2 {pal.card_solid}"):
            ui.label(charm.name).classes("text-base font-bold tracking-widest").style(
                f"color:{pal.accent}")
            # p.126 heads the list "Sample Gifts … these are not the only possible
            # gifts": the roster is illustrative, and anything else is an ST call, so
            # say so rather than implying the listed ones are the whole rule.
            ui.label("Sample Gifts (p.126-127) — the book's list is not exhaustive; "
                     "anything else is a Storyteller call.").classes("text-xs text-gray-500")

            @ui.refreshable
            def body() -> None:
                menu = viewmod.build_package_menu(ruleset, character, charm.id,
                                                  selection)
                ui.label(f"Choose {needed} Gift{'s' if needed != 1 else ''} for this "
                         f"purchase — {len(selection)}/{needed} selected.").classes(
                    "text-xs font-semibold")
                with ui.column().classes("w-full gap-0 max-h-[55vh] overflow-y-auto pr-2"):
                    for v in menu.picks:
                        picked = v.key in selection
                        reason = v.reason
                        full = len(selection) >= needed
                        disabled = not picked and bool(reason or full)
                        with ui.row().classes("w-full items-start no-wrap gap-2 py-1"):
                            cb = ui.checkbox(
                                value=picked,
                                on_change=lambda e, k=v.key: _flip(k, e.value)).props("dense")
                            if disabled:
                                cb.props("disable")
                            with ui.column().classes("flex-1 min-w-0 gap-0"):
                                with ui.row().classes("items-baseline gap-2 no-wrap"):
                                    ui.label(v.label).classes(
                                        "text-sm " + ("text-gray-400" if disabled else "font-medium"))
                                    if v.max_purchases > 1:
                                        ui.label(f"repeatable ×{v.max_purchases}").classes(
                                            "text-xs text-gray-400")
                                    if reason:
                                        ui.label(reason).classes("text-xs text-amber-700 italic")
                                if v.description:
                                    ui.label(v.description).classes("text-xs text-gray-500")
                ui.separator()
                with ui.row().classes("w-full items-center justify-end gap-2 no-wrap"):
                    ui.button("Cancel", on_click=dialog.close).props("flat dense no-caps")
                    confirm = ui.button(
                        f"Buy · {gift_xp} XP" if in_play() else "Add",
                        icon="shopping_cart" if in_play() else "add",
                        on_click=lambda: (commit_gift_purchase(sorted(selection))
                                          and dialog.close())).props("dense no-caps color=positive")
                    if len(selection) != needed or (in_play() and not _afford(gift_xp)):
                        confirm.props("disable")

            body()
        dialog.open()

    def gift_detail() -> None:
        charm = validate.gift_charm(ruleset, character)
        if charm is None:
            ui.label("Deadly Beastman Transformation is not in the rule set.").classes(
                "text-xs text-red-600")
            return
        cap = validate.gift_purchase_cap(ruleset, character)
        bought = len(character.beastman_gifts)
        labels = {v.key: v.label for v in charm.variants}
        ui.label(charm.name).classes("text-sm font-bold").style(f"color:{pal.accent}")
        ui.label(charm.description).classes("text-xs")
        ui.separator()
        cap_trait, cap_unit = viewmod.repeatable_cap_trait(charm)
        ui.label(f"Bought {bought} / {cap}  ·  once per {cap_unit} of {cap_trait}").classes(
            "text-xs font-semibold")
        if not character.beastman_gifts:
            ui.label("No Gifts yet.").classes("text-xs text-gray-400")
        for i, p in enumerate(character.beastman_gifts):
            with ui.row().classes("w-full items-center justify-between no-wrap gap-1"):
                ui.label("• " + ", ".join(labels.get(k, k) for k in p.gifts)).classes("text-xs")
                if not in_play():
                    ui.button(icon="remove", on_click=lambda _=None, i=i: remove_gift_purchase(i)).props(
                        "dense flat round size=sm color=negative")
        ui.separator()
        if bought >= cap:
            ui.label(f"Raise {cap_trait} to buy more." if cap else
                     f"Needs at least 1 {cap_unit} of {cap_trait}.").classes(
                "text-xs text-gray-500")
            return
        needed = validate.gifts_per_purchase(charm, bought)
        gift_xp = costs.gift_cost(ruleset, character) if in_play() else 0
        add = ui.button(f"Add Gifts · {gift_xp} XP" if in_play() else "Add Gifts",
                        icon="add", on_click=open_gift_dialog).props("dense no-caps color=positive")
        if in_play() and not _afford(gift_xp):
            add.props("disable")
            ui.label(f"Only {advancement.xp_available(character)} XP available.").classes(
                "text-xs text-gray-500")
        ui.label(f"{needed} Gift{'s' if needed != 1 else ''} with this purchase "
                 f"({len(charm.variants)} to choose from, p.126-127).").classes(
            "text-xs text-gray-500")

    # ---- spell picker (spells share the Charm pool; core p.100) ----------- #
    def toggle_spell(spell_id: str) -> None:
        """Pre-lock a pick, post-lock an XP purchase — the split lives in
        engine.charm_actions so the Qt picker takes the same one."""
        if not _act(charm_actions.toggle_spell, ruleset, character, spell_id):
            return
        spells_panel.refresh()
        readout.refresh()

    def _spell_button(r) -> None:
        if in_play():
            _spell_buy_button(r)
            return
        if r.owned:
            ui.button(icon="remove", on_click=lambda _=None, sid=r.id: toggle_spell(sid)).props(
                "dense flat round size=sm color=negative")
        elif r.available:
            ui.button(icon="add", on_click=lambda _=None, sid=r.id: toggle_spell(sid)).props(
                "dense flat round size=sm color=positive")
        else:
            ui.button(icon="lock").props("dense flat round size=sm disable").tooltip(r.reason)

    def _spell_buy_button(r) -> None:
        """The in-play spell button: buy at the engine's price, or say why not."""
        if r.owned:
            ui.button(icon="check").props(
                "dense flat round size=sm disable").tooltip("Known")
            return
        if not r.available:
            ui.button(icon="lock").props("dense flat round size=sm disable").tooltip(r.reason)
            return
        cost = costs.spell_cost(ruleset, character, ruleset.spells.get(r.id))
        btn = ui.button(icon="shopping_cart",
                        on_click=lambda _=None, sid=r.id: toggle_spell(sid)).props(
            "dense flat round size=sm color=positive")
        if _afford(cost):
            btn.tooltip(f"Buy · {cost} XP")
        else:
            btn.props("disable").tooltip(
                f"{cost} XP — only {advancement.xp_available(character)} available")

    @ui.refreshable
    def style_panel() -> None:
        """The style text above a martial-arts tree: the printed `Type:`, the prose,
        and the "Weapons and Armor" rules.

        Renders NOTHING for a category that is not an authored style (a homebrew style).
        """
        style = viewmod.style_for_category(ruleset, state["category"])
        if style is None or not _is_graph_page():
            return
        # ⚠ Both are conditional: a book can print neither, and a homebrew style has
        # neither. Show nothing, never an empty label with a dangling dash.
        with ui.expansion(style.heading).classes(
                f"w-full {pal.card_soft} rounded").props("dense"):
            with ui.column().classes("w-full gap-2 p-2"):
                # `whitespace-pre-line` or NiceGUI eats the paragraph breaks —
                # see docs/status/backgrounds.md, which learned this the hard way.
                if style.preamble:
                    ui.label(style.preamble).classes(
                        "text-sm whitespace-pre-line").style("max-width:60rem")
                for rule in style.mechanics:
                    with ui.row().classes("w-full items-start gap-2 no-wrap"):
                        ui.icon("gavel", size="0.9rem").classes("mt-1").style(
                            f"color:{pal.accent}")
                        ui.label(rule).classes("text-sm flex-1")
                if style.source_label:
                    ui.label(style.source_label).classes("text-xs text-gray-500 italic")

    @ui.refreshable
    def spells_panel() -> None:
        # Spells share the Charm pool (p.100) and have their own page: a Circle
        # dropdown and one full-width row per spell. Rebuilt on each Charm change,
        # thus a new Circle Charm unlocks its spells at once.
        if state["group"] != "spells":
            return
        rows = [r for r in viewmod.build_spell_picker(ruleset, character)
                if r.circle == state["circle"]]
        if not rows:
            return
        # The Circle dropdown picks which one shows; the header names its track, since
        # an Abyssal's list spans sorcery AND necromancy circles (p.223).
        selected = next(ce for ce in viewmod.CIRCLE_DISPLAY_ORDER if ce.value == state["circle"])
        kind = circle_kind(selected)
        # Track name for the header, and the thing you learn to unlock it: sorcery/
        # necromancy have Circle-initiation Charms; Alchemical weaving has Weaving Engines.
        magic_noun = {"necromancy": "Necromancy", "weaving": "Weaving Protocols"}.get(kind, "Sorcery")
        unlock_noun = ("the matching Weaving Engine" if kind == "weaving"
                       else f"the matching Circle {magic_noun} Charm")
        # Per-circle cost: weaving protocols differ by circle (Man-Machine 12, God-Machine
        # 14), so price from a spell of the shown circle rather than the flat rate.
        circle_cost = costs.spell_cost(ruleset, character, ruleset.spells.get(rows[0].id))
        with ui.card().classes(f"w-full p-3 gap-3 {pal.card}"):
            with ui.row().classes("w-full items-baseline gap-3"):
                ui.label(magic_noun).classes("text-sm font-bold tracking-widest").style(f"color:{pal.accent}")
                if in_play():
                    caption = f"{circle_cost} XP each; install {unlock_noun} to unlock it."
                elif kind == "weaving":
                    # Protocols don't take up Charm Slots (CH4); they are gated purely by
                    # having the Weaving Engine installed.
                    caption = f"Install {unlock_noun} to unlock these protocols."
                else:
                    caption = f"A spell takes a Charm pick (p.100); install {unlock_noun} to unlock it."
                ui.label(caption).classes("text-xs text-gray-500")
            owned = sum(1 for r in rows if r.owned)
            with ui.column().classes("w-full gap-0"):
                with ui.row().classes(f"w-full items-baseline gap-2 border-b {pal.rule}"):
                    ui.label(f"{state['circle']} Circle").classes(
                        "text-xs font-semibold").style(f"color:{pal.accent}")
                    ui.label(f"{owned}/{len(rows)} known").classes("text-xs text-gray-400")
                for r in rows:
                    locked = not r.owned and not r.available
                    with ui.row().classes("w-full items-start no-wrap gap-2 py-1"):
                        _spell_button(r)
                        with ui.column().classes("flex-1 min-w-0 gap-0"):
                            with ui.row().classes("items-baseline gap-2 no-wrap"):
                                ui.label(r.name).classes(
                                    "text-sm " + ("text-gray-400" if locked else "font-medium"))
                                if r.cost:
                                    ui.label(r.cost).classes("text-xs text-gray-400")
                            # Description inline, never on hover — and the lock reason
                            # ADDS a line rather than replacing it, since on a fresh
                            # character every spell is locked and would otherwise be
                            # undescribed.
                            if r.description:
                                ui.label(r.description).classes("text-xs text-gray-500")
                            if locked:
                                ui.label(r.reason).classes("text-xs text-amber-700 italic")

    thaum_panel = make_thaum_panel(ruleset, character, state, pal, readout, in_play)
    elemental_panel = make_elemental_panel(ruleset, character, state, pal, readout,
                                           in_play, _buy, _afford)
    forms_panel = make_forms_panel(character, state, pal)
    panoply_panel = make_panoply_panel(ruleset, character, state, pal, readout)
    paths_panel = make_paths_panel(ruleset, character, state, pal, readout, in_play, _buy)
    augment_panel = make_augment_panel(ruleset, character, pal, readout, in_play, _is_augment_page)

    # ---- graph (re)build / update ---------------------------------------- #
    def init_graph() -> None:
        if _is_augment_page():
            return                      # the Augmentation page has no Cytoscape canvas
        graph = viewmod.build_charm_graph(ruleset, character, state["category"], state["splat"])
        ui.run_javascript(f"""
        (function() {{
          var tries = 0;
          function go() {{
            tries += 1;
            var el = document.getElementById('charm-graph');
            if (!window.cytoscape) {{
              if (tries > 100) {{
                if (el) el.innerHTML = '<div style="padding:1rem;color:#b91c1c">'
                  + 'Could not load Cytoscape (the bundled copy failed to '
                  + 'initialise).</div>';
                return;
              }}
              return setTimeout(go, 50);
            }}
            // wait until the container is mounted AND visible (non-zero height),
            // so the graph never renders into a hidden/collapsed tab panel
            if (!el || el.offsetHeight === 0) {{
              if (tries > 200) return;
              return setTimeout(go, 50);
            }}
            if (window.cy) {{ window.cy.destroy(); }}
            window.cy = cytoscape({{
              container: el,
              elements: {json.dumps(_elements(graph))},
              style: {json.dumps(_style(pal))},
              pixelRatio: Math.max(2, window.devicePixelRatio || 1),
              wheelSensitivity: 0.25, minZoom: 0.3, maxZoom: 3, textureOnViewport: false,
            }});
            window.cy.on('tap', 'node', function(e) {{ emitEvent('charm_select', {{id: e.target.id()}}); }});
            var lay = window.cy.layout({{name: 'breadthfirst', directed: true,
              roots: {json.dumps(graph.roots)}, spacingFactor: 1.5, padding: 30,
              avoidOverlap: true, fit: false}});
            // Fit, but never zoom below a readable level — that is what blurred the
            // labels (they render at font-size x zoom). Overflow becomes pannable.
            lay.one('layoutstop', function() {{
              window.cy.fit(undefined, 30);
              if (window.cy.zoom() < 0.85) {{ window.cy.zoom(0.85); window.cy.center(); }}
            }});
            lay.run();
          }}
          go();
        }})();
        """)

    def update_graph() -> None:
        if _is_augment_page():
            augment_panel.refresh(); readout.refresh()
            return
        graph = viewmod.build_charm_graph(ruleset, character, state["category"], state["splat"])
        # `classes()` replaces the whole class list, so the repaint must send the FULL
        # list (state + external + custom), not just the state — see _node_classes.
        states = {n.id: _node_classes(n) for n in graph.nodes}
        ui.run_javascript(f"""
        if (window.cy) {{
          var s = {json.dumps(states)};
          Object.keys(s).forEach(function(id) {{
            var n = window.cy.getElementById(id);
            if (n) n.classes(s[id]);
          }});
        }}
        """)
        readout.refresh()

    def _after_charm_change() -> None:
        update_graph()
        detail.refresh()
        spells_panel.refresh()        # a new/removed Sorcery Charm changes spell access
        _refresh_categories()         # learning/dropping DB enlightenment reveals/hides Dragon styles

    def toggle(charm_id: str) -> None:
        """Learn an unowned Charm, drop an owned one; post-lock, buy. The whole
        dispatch is engine.charm_actions.toggle_charm — this is its notification and
        repaint wrapper."""
        if _act(charm_actions.toggle_charm, ruleset, character, charm_id):
            _after_charm_change()

    def undo_charm(charm_id: str) -> None:
        """Hand back the most recent XP-bought Charm, reversing its ledger row."""
        if _act(charm_actions.undo_charm, ruleset, character, charm_id,
                kind="negative"):
            _after_charm_change(); readout.refresh()

    def add_another(charm_id: str) -> None:
        """Pre-lock: buy ONE MORE copy of a generic repeatable Charm the character
        already owns (the Mountain Folk Essence Satiation Method / Stone-Still Lungs,
        CH6 pp.245-246). Owned-but-under-cap is the one case `toggle` cannot express —
        it would REMOVE, not append — so the detail card's "Add another" calls the
        learn half directly."""
        if _act(charm_actions.learn_charm, ruleset, character, charm_id):
            _after_charm_change()

    def set_category(value: str) -> None:
        state["category"] = value
        _apply_group()                # sync canvas-vs-Augmentation-cards for the new category
        if not _is_augment_page():
            init_graph()
        style_panel.refresh()
        readout.refresh()

    def set_circle(value: str) -> None:
        state["circle"] = value
        spells_panel.refresh()

    def set_splat(value: str) -> None:
        """Switch the Charm pages to another Exalt type's trees (p.127). Category
        names collide across splats, so the current category is almost never valid on
        the new page — land on the new page's first category. A splat with no
        martial-arts trees (Lunar) would leave the Martial Arts page empty, so fall
        back to Abilities when the current group has nothing to show."""
        if value == state["splat"]:
            return
        state["splat"] = value
        if _is_graph_page() and not _visible_category_options():
            # Fall back to whichever OTHER graph page this character actually has —
            # naming "abilities" outright strands a splat that has no Abilities page
            # (a ghost has only Arcanoi and Martial Arts).
            other = next((g for g in _GRAPH_GROUPS
                          if g in GROUPS and g != state["group"]), "")
            if other:
                set_group(other)        # re-enters here for the categories below
                return
        opts = _visible_category_options()
        first = next(iter(opts), "")
        sel = widgets.get("category")
        if sel is not None:
            sel.set_options(opts, value=first)
        if first:
            set_category(first)
        _apply_group()                  # the Martial Arts page may have just vanished

    def _apply_group() -> None:
        """Show the graph furniture (category dropdown, legend, canvas, detail card)
        on the two Charm-tree pages and hide it on the Spells and Form Library pages,
        which are plain panels with no selected node to describe. The Circle dropdown
        swaps in for the Category one on the Spells page only."""
        graph_page = _is_graph_page()
        augment = _is_augment_page()
        # The category dropdown stays on any Charm-tree page (you navigate away from the
        # Augmentation view with it); the canvas/legend/detail hide on the Augmentation
        # page, which shows its own pop-up cards instead.
        if widgets.get("category") is not None:
            widgets["category"].set_visibility(graph_page)
        for key in ("legend", "graph", "detail_card"):
            widget = widgets.get(key)
            if widget is not None:
                widget.set_visibility(graph_page and not augment)
        # The Splat dropdown pages the Charm trees only — spells are gated by circle
        # and the Form Library is the character's own, so neither is splat-paged.
        if widgets.get("splat") is not None:
            widgets["splat"].set_visibility(graph_page and not augment and len(_splat_options()) > 1)
        if widgets.get("circle") is not None:
            widgets["circle"].set_visibility(state["group"] == "spells")
        spells_panel.refresh()
        forms_panel.refresh()
        augment_panel.refresh()
        panoply_panel.refresh()
        paths_panel.refresh()
        thaum_panel.refresh()
        elemental_panel.refresh()

    def set_group(value: str) -> None:
        """Switch between the ability pages, the martial-arts styles and the spell
        list, landing on the first category of the group."""
        if value == state["group"]:
            return
        state["group"] = value
        toggle = widgets.get("group")
        if toggle is not None:
            toggle.set_value(value)   # re-entrant call returns early (value == state)
        _apply_group()
        if not _is_graph_page():
            return
        opts = _visible_category_options()
        first = next(iter(opts), "")
        sel = widgets.get("category")
        if sel is not None:
            sel.set_options(opts, value=first)
        if first:
            set_category(first)      # rebuilds the graph into the now-visible canvas

    def _refresh_categories() -> None:
        """Re-evaluate the visible category dropdown after a Charm change. Learning both
        Dragon-Blooded enlightenment Charms reveals the elemental Dragon styles;
        dropping one hides them again (falling back to a still-visible style, or to the
        Abilities group if the whole styles group just vanished)."""
        sel = widgets.get("category")
        if sel is None or not _is_graph_page():
            return                     # only the graph pages own a category dropdown
        opts = _visible_category_options()
        if not opts:                   # every category in this group just got hidden
            other = next((g for g in _GRAPH_GROUPS
                          if g in GROUPS and g != state["group"]), "")
            if other:
                set_group(other)
            return
        if state["category"] in opts:
            sel.set_options(opts, value=state["category"])
        else:                          # current style just got hidden — fall back
            fallback = next(iter(opts), "")
            sel.set_options(opts, value=fallback)
            set_category(fallback)

    def save() -> None:
        save_fn(character)

    if register_events:
        ui.on("charm_select", lambda e: select(e.args["id"]))

    # ---- layout ----------------------------------------------------------- #
    if with_header:
        ui.add_head_html(cytoscape_head_html())
        ui.add_head_html(pal.head_style())

    with ui.row().classes("w-full max-w-7xl mx-auto gap-4 p-4 items-start no-wrap"):
        # `min-w-0` lets this column shrink below its content's intrinsic width — a
        # flex item defaults to min-width:auto, so the long Path-power prose would
        # otherwise force the whole picker row to overflow the viewport no matter how
        # the text itself is told to wrap.
        with ui.column().classes("flex-1 gap-2 min-w-0"):
            with ui.row().classes("w-full items-center justify-between"):
                if with_header:
                    ui.label("Charm-Tree Picker").classes("text-xl font-bold")
                with ui.row().classes("items-center gap-2"):
                    if len(GROUPS) > 1:
                        widgets["group"] = ui.toggle(
                            GROUPS, value=state["group"],
                            on_change=lambda e: set_group(e.value)
                        ).props(f"no-caps dense unelevated toggle-color={pal.button}")
                    if _foreign_caste:
                        # Eclipse/Moonshadow only (CasteDefinition.foreign_charms).
                        # The Storyteller permission is on the ST Options tab. This
                        # shows the Splat dropdown, and a pointer if it is empty.
                        if not in_play() and not _foreign_open():
                            ui.label("ST permission needed — see the ST Options tab") \
                                .classes("text-xs italic").style(f"color:{pal.accent}") \
                                .tooltip("An Eclipse or Moonshadow may not START play "
                                         "knowing another Exalt type's Charms without "
                                         "Storyteller permission (p.127).")
                        widgets["splat"] = ui.select(
                            _splat_options(), value=state["splat"], label="Splat",
                            on_change=lambda e: set_splat(e.value)).classes("w-40")
                        widgets["splat"].set_visibility(len(_splat_options()) > 1)
                    # Seeded from the Charm-tree group even when the picker opened on
                    # another page: the dropdown is HIDDEN there but still built, and
                    # a NiceGUI select whose value is absent from its options raises
                    # at build time. `state["category"]` always belongs to _start's
                    # group, so that is the group to offer.
                    _cat_opts = _visible_category_options(
                        state["group"] if _is_graph_page() else _group_of(_start))
                    # Belt and braces: the value must be among the options or ui.select
                    # raises at BUILD time, killing every sibling tab on the page (this
                    # is how a mortal blanked Abilities *and* Thaumaturgy at once). The
                    # page-level guard above should mean this never fires, but a select
                    # that can take the whole picker down does not get to be clever.
                    _cat_opts.setdefault(state["category"], _pretty(state["category"]))
                    widgets["category"] = ui.select(
                        _cat_opts, value=state["category"], label="Category",
                        on_change=lambda e: set_category(e.value)).classes("w-48")
                    if _has_spells:
                        widgets["circle"] = ui.select(
                            {ce.value: f"{ce.value} Circle" for ce in _spell_circles},
                            value=state["circle"], label="Circle",
                            on_change=lambda e: set_circle(e.value)).classes("w-48")
                        widgets["circle"].set_visibility(state["group"] == "spells")
                if with_header:
                    ui.button("Save", icon="save", on_click=save).props(
                        f"color={pal.button}").mark("tab-save")
            widgets["legend"] = ui.row().classes("w-full gap-4 text-xs items-center justify-between")
            with widgets["legend"]:
                with ui.row().classes("gap-4 items-center"):
                    for color, text in [(pal.accent, "owned"), ("#15803d", "available"),
                                        ("#9ca3af", "locked (tap to see why)")]:
                        with ui.row().classes("items-center gap-1"):
                            ui.icon("circle", size="0.7rem").style(f"color:{color}")
                            ui.label(text)
                ui.label("scroll to zoom · drag to pan").classes("text-gray-400 italic")
            style_panel()
            # A real element (not ui.html, whose inline style gets sanitised away),
            # with an explicit DOM id for Cytoscape to mount into.
            widgets["graph"] = (ui.element("div").props("id=charm-graph")
                                .style(f"height:720px;width:100%;border:1px solid {pal.graph_border};"
                                       f"border-radius:8px;background:{pal.node_bg}"))
            # The Spells, Form Library, Augmentation and Thaumaturgy pages render
            # here, in place of the graph.
            spells_panel()
            forms_panel()
            augment_panel()
            panoply_panel()
            paths_panel()
            thaum_panel()
            elemental_panel()
        with ui.column().classes("w-72 gap-2 sticky top-4"):
            with ui.card().classes(f"w-full p-3 {pal.card}"):
                ui.label("Live Validation").classes("text-sm font-bold tracking-widest").style(f"color:{pal.accent}")
                readout()
            widgets["detail_card"] = ui.card().classes(f"w-full p-3 {pal.card}")
            with widgets["detail_card"]:
                ui.label("Charm Details").classes("text-sm font-bold tracking-widest").style(f"color:{pal.accent}")
                detail()

    # Sync initial canvas-vs-panel visibility (in case the character opens on the
    # Augmentation category or a Spells/Forms group), then defer the first graph build
    # until the client is connected and the div exists.
    _apply_group()
    ui.timer(0.1, init_graph, once=True)
    return select


def load(character_path: Path | str | None = None) -> tuple[RuleSet, Character, Path]:
    path = Path(character_path) if character_path else _EXAMPLE
    return load_with_rules(path, _DATA_DIR)


def main() -> None:
    parser = argparse.ArgumentParser(description="Exalted 1e charm-tree picker")
    parser.add_argument("character", nargs="?", help="path to a .character.json (defaults to the example)")
    parser.add_argument("--port", type=int, default=8080)
    parser.add_argument("--show", action="store_true")
    args = parser.parse_args()

    ruleset, character, path = load(args.character)

    @ui.page("/")
    def index() -> None:
        build_picker(ruleset, character, save_to_path(path))

    ui.run(title=f"Exalted 1e — charms: {character.name or path.stem}",
           reload=False, show=args.show, port=args.port)


if __name__ in {"__main__", "__mp_main__"}:
    main()
