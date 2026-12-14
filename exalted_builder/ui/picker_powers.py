"""Browser panels for powers and forms specific to character types."""

from __future__ import annotations

from nicegui import ui

from ..engine import advancement, costs, refit, validate
from ..engine import paths as engine_paths
from ..models.character import AnimalForm, Character, PathRating
from ..models.rules import RuleSet
from . import view as viewmod


def make_elemental_panel(ruleset: RuleSet, character: Character, state, pal, readout,
                         in_play, _buy, _afford):
    # ---- Elemental Powers (Core p.296 + GoD p.56, PG p.68) ------------------ #
    # Elemental-origin God-Blooded: 7 BP each at chargen, 14 XP in play. The engine
    # gives each gate and price. As spells: chargen list before the lock,
    # engine.advancement after it.
    def _elemental_buy_button(row) -> None:
        if in_play():
            if row.owned:
                ui.button(icon="check").props(
                    "dense flat round size=sm disable").tooltip("Known")
                return
            if not row.available:
                ui.button(icon="lock").props(
                    "dense flat round size=sm disable").tooltip(row.reason)
                return
            btn = ui.button(icon="shopping_cart",
                            on_click=lambda _=None, rid=row.id: toggle_elemental_power(rid)) \
                .props("dense flat round size=sm color=positive")
            if _afford(row.price):
                btn.tooltip(f"Buy · {row.price} XP")
            else:
                btn.props("disable").tooltip(
                    f"{row.price} XP — only {advancement.xp_available(character)} available")
        elif row.owned:
            ui.button(icon="remove",
                      on_click=lambda _=None, rid=row.id: toggle_elemental_power(rid)) \
                .props("dense flat round size=sm color=negative")
        elif row.available:
            ui.button(icon="add",
                      on_click=lambda _=None, rid=row.id: toggle_elemental_power(rid)) \
                .props("dense flat round size=sm color=positive")
        else:
            ui.button(icon="lock").props("dense flat round size=sm disable").tooltip(row.reason)

    def toggle_elemental_power(power_id: str) -> None:
        if in_play():
            power = ruleset.elemental_powers.get(power_id)
            if power is None:
                return
            if not _buy(lambda: advancement.learn_elemental_power(
                    ruleset, character, power_id)):
                return
            ui.notify(f"Learned {power.name} — {costs.elemental_power_xp(ruleset, character, power)} XP",
                      type="positive")
        elif power_id in character.elemental_powers:
            character.elemental_powers.remove(power_id)
            ui.notify(f"Dropped {ruleset.elemental_powers[power_id].name}", type="info")
        else:
            power = ruleset.elemental_powers.get(power_id)
            if power is None:
                return
            if validate.meets_elemental_power_requirements(ruleset, character, power):
                character.elemental_powers.append(power_id)
                ui.notify(f"Learned {power.name}", type="positive")
            else:
                reason = "; ".join(validate.elemental_power_shortfalls(
                    ruleset, character, power))
                ui.notify(f"{power.name}: {reason}", type="warning")
                return
        elemental_panel.refresh()
        readout.refresh()

    @ui.refreshable
    def elemental_panel() -> None:
        if state["group"] != "elemental":
            return
        v = viewmod.build_elemental_power_picker(ruleset, character)
        with ui.card().classes(f"w-full p-3 gap-3 {pal.card}"):
            with ui.row().classes("w-full items-baseline gap-3"):
                ui.label("Elemental Powers").classes(
                    "text-sm font-bold tracking-widest").style(f"color:{pal.accent}")
                if in_play():
                    caption = "14 XP each in play (7 bonus points doubled, PG p.68)."
                else:
                    caption = "7 bonus points each (PG p.68)."
                ui.label(caption).classes("text-xs text-gray-500")
            with ui.column().classes("w-full gap-0"):
                for r in v.powers:
                    locked = not r.owned and not r.available
                    with ui.row().classes("w-full items-start no-wrap gap-2 py-1"):
                        _elemental_buy_button(r)
                        with ui.column().classes("flex-1 min-w-0 gap-0"):
                            with ui.row().classes("items-baseline gap-2 no-wrap"):
                                ui.label(r.name).classes(
                                    "text-sm " + ("text-gray-400" if locked else "font-medium"))
                                ui.label(f"Requires {r.requires}").classes(
                                    "text-xs text-gray-400")
                            if r.activation:
                                ui.label(r.activation).classes("text-xs italic text-gray-500")
                            if r.description:
                                ui.label(r.description).classes("text-xs text-gray-500")
                            if locked:
                                ui.label(r.reason).classes("text-xs text-amber-700 italic")
            # What this character has bought, straight off the engine's enumeration.
            if v.owned:
                ui.separator()
                with ui.row().classes("w-full items-baseline gap-2"):
                    ui.label("Owned").classes(
                        "text-xs font-bold tracking-widest").style(f"color:{pal.accent}")
                    ui.label(f"{v.total} {v.currency} total").classes(
                        "text-xs text-gray-600")
                for r in v.owned:
                    with ui.row().classes("w-full items-center gap-2 no-wrap"):
                        ui.label(r.name).classes("text-xs flex-1 truncate")
                        ui.label(f"{r.price} {v.currency}").classes(
                            "text-xs font-mono text-gray-600 w-16 text-right")

    return elemental_panel


def make_forms_panel(character: Character, state, pal):
    # ---- Form Library ----------------------------------------------------- #
    def add_form() -> None:
        character.animal_forms.append(AnimalForm())
        forms_panel.refresh()

    def remove_form(index: int) -> None:
        del character.animal_forms[index]
        forms_panel.refresh()

    @ui.refreshable
    def forms_panel() -> None:
        """The Lunar Form Library: the Totem and each animal shape. Free text: no
        cost, no cap, no validation, not in the chargen budget or the XP audit.
        Editable before and after the lock."""
        if state["group"] != "forms":
            return
        with ui.card().classes(f"w-full p-3 gap-3 {pal.card}"):
            with ui.row().classes("w-full items-baseline gap-3"):
                ui.label("Form Library").classes(
                    "text-sm font-bold tracking-widest").style(f"color:{pal.accent}")
                ui.label("Narrative record — no cost, no limit checked here.").classes(
                    "text-xs text-gray-500")
            ui.input("Totem", value=character.totem,
                     on_change=lambda e: setattr(character, "totem", e.value)).classes("w-full")
            ui.separator()
            if not character.animal_forms:
                ui.label("No forms recorded yet.").classes("text-sm text-gray-400")
            for i, form in enumerate(character.animal_forms):
                with ui.row().classes("w-full items-center no-wrap gap-2"):
                    ui.input("Animal", value=form.name,
                             on_change=lambda e, f=form: setattr(f, "name", e.value)).classes("w-56")
                    ui.input("Notes", value=form.notes,
                             on_change=lambda e, f=form: setattr(f, "notes", e.value)).classes("flex-1")
                    ui.button(icon="delete", on_click=lambda _=None, i=i: remove_form(i)).props(
                        "dense flat round size=sm color=negative")
            ui.button("Add form", icon="add", on_click=add_form).props(
                f"dense flat no-caps color={pal.button}")

    return forms_panel


def make_panoply_panel(ruleset: RuleSet, character: Character, state, pal, readout):
    # ---- Vat refit: Charm Slots vs the Panoply (Alchemical, p.88-89) ------- #
    # Moves Charms between the Slots and the Panoply. Play state: no BP, no XP, not
    # in chargen validation or the XP audit. engine.refit checks Slot fit and the
    # committed Essence.
    def do_uninstall(charm_id: str) -> None:
        try:
            refit.uninstall(ruleset, character, charm_id)
        except refit.RefitError as ex:
            ui.notify(str(ex), type="warning")
            return
        panoply_panel.refresh(); readout.refresh()

    def do_install(charm_id: str) -> None:
        try:
            refit.install(ruleset, character, charm_id)
        except refit.RefitError as ex:
            ui.notify(str(ex), type="warning")
            return
        panoply_panel.refresh(); readout.refresh()

    def _refit_row(charm_id: str, *, installed: bool) -> None:
        charm = ruleset.charms.get(charm_id)
        name = charm.name if charm is not None else charm_id
        reason = (refit.uninstall_block_reason(ruleset, character, charm_id) if installed
                  else refit.install_block_reason(ruleset, character, charm_id))
        with ui.row().classes("w-full items-center justify-between no-wrap gap-2"):
            with ui.column().classes("flex-1 min-w-0 gap-0"):
                ui.label(name).classes("text-sm")
                bits = []
                if charm is not None:
                    if charm.min_attribute:
                        bits.append(f"{charm.min_attribute.title()} {charm.min_ability}")
                    if charm.installation_cost:
                        bits.append(f"{charm.installation_cost}m install")
                    if not validate.charm_fits_dedicated_slot(ruleset, character, charm):
                        bits.append("General Slot only")
                if bits:
                    ui.label(" · ".join(bits)).classes("text-xs text-gray-500")
                if reason:
                    ui.label(reason).classes("text-xs text-amber-700 italic")
            if installed and reason:
                ui.button("To Panoply", icon="lock").props(
                    "dense flat no-caps size=sm disable").tooltip(reason)
            elif installed:
                ui.button("To Panoply", icon="archive",
                          on_click=lambda _=None, c=charm_id: do_uninstall(c)).props(
                    "dense flat no-caps size=sm color=negative")
            elif reason:
                ui.button("Install", icon="lock").props(
                    "dense flat no-caps size=sm disable").tooltip(reason)
            else:
                ui.button("Install", icon="memory",
                          on_click=lambda _=None, c=charm_id: do_install(c)).props(
                    "dense flat no-caps size=sm color=positive")

    @ui.refreshable
    def panoply_panel() -> None:
        if state["group"] != "panoply":
            return
        load = refit.slot_load(ruleset, character)
        with ui.card().classes(f"w-full p-3 gap-2 {pal.card}"):
            with ui.row().classes("w-full items-baseline gap-3"):
                ui.label("Vat Refit").classes(
                    "text-sm font-bold tracking-widest").style(f"color:{pal.accent}")
                ui.label("Swap Charms between your Slots and your Panoply. Costs "
                         "nothing — they are already bought.").classes(
                    "text-xs text-gray-500")
            with ui.row().classes("w-full items-baseline gap-4"):
                over = load.installed > load.total_slots or load.motes > load.personal
                ui.label(f"Slots {load.installed}/{load.total_slots} "
                         f"({load.general} General · {load.dedicated} Dedicated)").classes(
                    "text-xs font-semibold").style(
                    f"color:{'#b91c1c' if over else pal.accent}")
                ui.label(f"General used {load.noncf}/{load.general}").classes(
                    "text-xs text-gray-600")
                ui.label(f"Committed {load.motes}m of {load.personal}m Personal").classes(
                    "text-xs text-gray-600")
            if character.ox_body:
                # Ox-Body purchases occupy Slots but live on their own list, so they
                # count against the budget above yet cannot be swapped here.
                ui.label(f"{len(character.ox_body)} Strain Resistant Chassis purchase(s) "
                         "occupy Slots and are not refittable.").classes(
                    "text-xs text-gray-500 italic")
            ui.separator()
            ui.label("INSTALLED").classes("text-xs font-bold tracking-widest").style(
                f"color:{pal.accent}")
            slotted = [cid for cid in character.charms
                       if (ch := ruleset.charms.get(cid)) is not None
                       and validate.charm_occupies_slot(ruleset, character, ch)]
            if not slotted:
                ui.label("No Charms installed.").classes("text-sm text-gray-400")
            for cid in slotted:
                _refit_row(cid, installed=True)
            ui.separator()
            ui.label("PANOPLY").classes("text-xs font-bold tracking-widest").style(
                f"color:{pal.accent}")
            if not character.retainer_charms:
                ui.label("Panoply empty — nothing on retainer.").classes(
                    "text-sm text-gray-400")
            for cid in character.retainer_charms:
                _refit_row(cid, installed=False)

    return panoply_panel


def make_paths_panel(ruleset: RuleSet, character: Character, state, pal, readout, in_play, _buy):
    # ---- Dragon-King Paths (PG pp.175-177) ---------------------------------- #
    # A rated track, not Charms: each Path 1-6, in fixed order, gated by Essence. Before
    # the lock a free setter into character.paths, after it XP +/- through advancement.
    # The two breed Paths are Favoured (★). The player chooses one more (✚).

    def _set_path_rating(pid: str, rating: int) -> None:
        """Pre-lock free setter into character.paths (validation via validate_chargen)."""
        existing = next((p for p in character.paths if p.path_id == pid), None)
        if rating <= 0:
            if existing:
                character.paths.remove(existing)
        elif existing:
            existing.rating = rating
        else:
            character.paths.append(PathRating(path_id=pid, rating=rating))
        paths_panel.refresh(); readout.refresh()

    def _path_adv(pid: str, direction: int) -> None:
        """Post-lock XP raise/lower of one Path dot."""
        def action() -> None:
            if direction > 0:
                if any(p.path_id == pid for p in character.paths):
                    advancement.raise_path(ruleset, character, pid)
                else:
                    advancement.learn_path(ruleset, character, pid)
            else:
                advancement.lower_path(ruleset, character, pid)
        if _buy(action):
            paths_panel.refresh(); readout.refresh()

    @ui.refreshable
    def paths_panel() -> None:
        if state["group"] != "paths":
            return
        b = ruleset.budgets_for(character.exalt_type, character.origin, character.upbringing)
        ratings = {p.path_id: p.rating for p in character.paths}
        breed_el = engine_paths.breed_element(ruleset, character)
        breed_path_ids = {p.id for p in ruleset.paths.values() if p.element == breed_el}
        fav_opts = {p.id: p.name for p in ruleset.paths.values() if p.id not in breed_path_ids}
        with ui.card().classes(f"w-full p-3 gap-2 {pal.card}"):
            with ui.row().classes("w-full items-baseline gap-3"):
                ui.label("Paths of Prehuman Mastery").classes(
                    "text-sm font-bold tracking-widest").style(f"color:{pal.accent}")
                ui.label(f"{b.path_dots} free dots · ≥{b.path_min_breed_favored} from "
                         f"Breed/Favoured Paths · none above {b.path_cap_pre_bp} without "
                         "bonus points").classes("text-xs text-gray-500")
            with ui.row().classes("w-full items-center gap-3"):
                ui.label("Favoured Path").classes("text-xs font-semibold")
                if in_play():
                    chosen = ruleset.paths.get(character.favored_path)
                    ui.label(chosen.name if chosen else "—").classes("text-xs text-gray-600")
                else:
                    # Trap #3 guard: a saved `favored_path` that is one of the breed's
                    # two (an illegal-but-possible state) must not be a value the select
                    # cannot offer — a ui.select whose value is absent from its options
                    # raises at BUILD time and takes every sibling tab with it.
                    _fav_opts = {**{"": "— none —"}, **fav_opts}
                    _fav_opts.setdefault(character.favored_path or "",
                                         character.favored_path or "— none —")
                    ui.select(_fav_opts,
                              value=character.favored_path or "", label="Favoured Path",
                              on_change=lambda e: (setattr(character, "favored_path",
                                                           e.value or ""),
                                                   paths_panel.refresh(),
                                                   readout.refresh())).classes("w-56")
                ui.label("★ breed · ✚ your choice").classes("text-xs text-gray-400 italic")
            ui.separator()
            for path in ruleset.paths.values():
                rating = ratings.get(path.id, 0)
                marker = "★ " if (path.element and path.element == breed_el) \
                    else ("✚ " if path.id == character.favored_path else "")
                with ui.row().classes("w-full items-center gap-3 no-wrap"):
                    ui.label(f"{marker}{path.name}").classes("text-sm font-semibold flex-1")
                    ui.label(path.element_label).classes("text-xs text-gray-400 w-12")
                    if in_play():
                        with ui.row().classes("items-center gap-1"):
                            ui.button(icon="remove", on_click=lambda pid=path.id:
                                      _path_adv(pid, -1)).props(f"dense flat round color={pal.button}")
                            ui.label(str(rating)).classes("text-sm font-mono w-6 text-center")
                            ui.button(icon="add", on_click=lambda pid=path.id:
                                      _path_adv(pid, +1)).props(f"dense flat round color={pal.button}")
                    else:
                        ui.select({str(i): str(i) for i in range(0, 7)},
                                  value=str(rating), label="",
                                  on_change=lambda e, pid=path.id:
                                  _set_path_rating(pid, int(e.value))).classes("w-16")
                if rating:
                    # `pl-5` (padding) not `ml-5` (margin): a `w-full` column with a
                    # margin is 100% + margin wide and overruns the card. The label
                    # gets an explicit wrap style — `overflow-wrap: anywhere` breaks
                    # even inside long runs, which the prose needs.
                    with ui.column().classes("w-full gap-0 pl-5 min-w-0"):
                        for power in path.powers[:rating]:
                            with ui.column().classes("w-full gap-0 min-w-0"):
                                ui.label(f"• {power.name} — {power.duration}").classes(
                                    "text-xs font-semibold")
                                if power.text:
                                    ui.label(power.text).classes(
                                        "text-xs text-gray-600 mb-1").style(
                                        "overflow-wrap:anywhere; word-break:break-word")

    return paths_panel


def make_augment_panel(ruleset: RuleSet, character: Character, pal, readout, in_play,
                       _is_augment_page):
    # ---- Augmentation pop-ups (Alchemical 'general') ---------------------- #
    # The 18 Augmentation Charms stay distinct ids (other Charms name a specific one
    # as a prerequisite); the picker just collapses them into two per-type cards, each
    # opening a dialog to install/remove per Attribute — like the Deadly Beastman dialog.

    def toggle_augment(charm_id: str) -> None:
        """Install/remove one Augmentation (pre-lock only). Each is an independent Slot
        install, so this is an immediate add/remove, not a bundled purchase."""
        if in_play():
            return
        if charm_id in character.charms:
            blockers = validate.charms_depending_on(ruleset, character, charm_id)
            if blockers:
                ui.notify(f"{ruleset.charms[charm_id].name}: can't remove — needed by "
                          f"{', '.join(blockers)}", type="warning")
                return
            character.charms.remove(charm_id)
        else:
            character.charms.append(charm_id)
        augment_panel.refresh(); readout.refresh()

    def open_augment_dialog(group) -> None:
        """A checkbox per Attribute for one Augmentation type; toggling installs/removes
        it immediately (with the same removal-blocker guard the graph uses)."""
        with ui.dialog() as dialog, ui.card().classes(
                f"w-[34rem] max-w-full p-4 gap-2 {pal.card_solid}"):
            ui.label(group.title).classes("text-base font-bold tracking-widest").style(
                f"color:{pal.accent}")
            ui.label("Each installed Augmentation occupies a Charm Slot.").classes(
                "text-xs text-gray-500")

            @ui.refreshable
            def body() -> None:
                # Re-read the group each paint so install state and Slot budget update.
                grp = next((g for g in viewmod.build_augmentation_view(ruleset, character)
                            if g.title == group.title), group)
                with ui.column().classes("w-full gap-0 max-h-[55vh] overflow-y-auto pr-2"):
                    for e in grp.entries:
                        disabled = not e.owned and not e.available
                        with ui.row().classes("w-full items-start no-wrap gap-2 py-1"):
                            cb = ui.checkbox(
                                value=e.owned,
                                on_change=lambda _e, cid=e.charm_id: (
                                    toggle_augment(cid), body.refresh())).props("dense")
                            if disabled:
                                cb.props("disable")
                            with ui.column().classes("flex-1 min-w-0 gap-0"):
                                ui.label(e.attribute).classes(
                                    "text-sm " + ("text-gray-400" if disabled else "font-medium"))
                                if e.reason:
                                    ui.label(e.reason).classes("text-xs text-amber-700 italic")
                ui.separator()
                ui.button("Done", on_click=dialog.close).props("flat dense no-caps")

            body()
        dialog.open()

    @ui.refreshable
    def augment_panel() -> None:
        if not _is_augment_page():
            return
        groups = viewmod.build_augmentation_view(ruleset, character)
        with ui.column().classes("w-full gap-3"):
            ui.label("Two Augmentation templates, one per Attribute — each installed "
                     "copy takes a Charm Slot.").classes("text-xs text-gray-500")
            for g in groups:
                with ui.card().classes(f"w-full p-3 gap-1 {pal.card}"):
                    installed = [e.attribute for e in g.entries if e.owned]
                    with ui.row().classes("w-full items-center justify-between no-wrap"):
                        ui.label(g.title).classes("text-sm font-bold tracking-widest").style(
                            f"color:{pal.accent}")
                        if not in_play():
                            ui.button("Pick Attributes", icon="tune",
                                      on_click=lambda _=None, grp=g: open_augment_dialog(grp)).props(
                                f"dense no-caps color={pal.button}")
                    ui.label("Installed: " + ", ".join(installed) if installed
                             else "None installed.").classes(
                        "text-xs" + ("" if installed else " text-gray-400"))
            if in_play():
                ui.label("Buy Augmentations post-lock via the Charm-Slot flow (an "
                         "Augmentation occupies a Slot).").classes("text-xs text-gray-500")

    return augment_panel
