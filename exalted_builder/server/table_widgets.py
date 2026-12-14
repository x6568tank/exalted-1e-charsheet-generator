"""Reusable table controls and display rows. Callbacks own mutations."""

from __future__ import annotations

import time
from collections.abc import Callable
from dataclasses import dataclass

from nicegui import ui

from ..engine import validate
from ..models.adversary import ALLY, ENEMY
from ..models.character import Character, HouseRules, PlayState
from ..models.rules import RuleSet
from ..ui import play as play_mod
from ..ui import theme
from ..ui import view as viewmod
from . import chrome, db
from .characters import CharacterRow, CharacterStore
from .rulesets import Rulesets
from .table_initiative import PARTY
from .table_log import InitiativeLine, LogEntry
from .table_st import Award
from .tables import TableRow, TableStore

_GOLD, _WHITE, _BORDER = play_mod._GOLD, play_mod._WHITE, play_mod._BORDER
_MARK_COLOR = play_mod._MARK_COLOR


def _username(tables: TableStore, user_id: int) -> str:
    return db.username_for(tables.db_path, user_id) or "(a deleted account)"


@dataclass
class _Shown:
    """One copy as the page reads it. `character` is None for a file that does
    not read."""

    row: CharacterRow
    character: Character | None
    ruleset: RuleSet


def _rule_control(row: viewmod.HouseRuleRow, pal, marker: str,
                  on_change: Callable[[object], None]) -> None:
    """One house rule: a select for a rule with options, else a checkbox. The
    description is the tooltip."""
    tip = f"{row.description} ({row.citation})"
    if row.options:
        ui.label(row.label).classes("text-sm").tooltip(tip)
        ui.select(row.options, value=row.value,
                  on_change=lambda e: on_change(e.value)).props(
            "dense outlined options-dense").classes("w-full").mark(marker)
    else:
        ui.checkbox(row.label, value=row.value,
                    on_change=lambda e: on_change(e.value)).props(
            f"dense color={pal.button}").classes("text-sm").mark(marker).tooltip(tip)


def _npc_badge(pal, marker: str) -> None:
    """The NPC badge of a character of the Storyteller."""
    ui.badge("NPC").props("outline").classes("text-[10px] shrink-0").style(
        f"color:{pal.accent}").mark(marker)


def _heading(pal, text: str) -> None:
    ui.label(text).classes("text-xs font-bold tracking-widest").style(
        f"color:{pal.accent}")


def _health_box(mark, pal, size: float, label: str, label_marker: str) -> ui.label:
    """One health box with its label above it: the penalty, or "Incap"
    (`PlayHealthBox.label`). Return the box. The box shows the mark, and has no handler.
    """
    with ui.column().classes("items-center gap-0"):
        ui.label(label).classes("opacity-60 leading-none whitespace-nowrap").style(
            f"font-size:{max(0.5, size * 0.42):.2f}rem").mark(label_marker)
        return _box(mark, pal, size)


def _box(mark, pal, size: float) -> ui.label:
    return ui.label(mark.value if mark else "").style(
        f"width:{size}rem;height:{size}rem;line-height:{size}rem;text-align:center;"
        f"font-size:{size * 0.6}rem;font-weight:700;border-radius:3px;"
        f"border:1px solid {_BORDER};background:{_GOLD if mark else _WHITE};"
        f"color:{_MARK_COLOR[mark] if mark else pal.accent}")


def _dots(filled: int, total: int, size: float) -> list[ui.element]:
    boxes = []
    with ui.row().classes("gap-0.5 no-wrap"):
        for i in range(total):
            boxes.append(ui.element("div").style(
                f"width:{size}rem;height:{size}rem;border-radius:2px;"
                f"border:1px solid {_BORDER};background:{_GOLD if i < filled else _WHITE}"))
    return boxes


def _pool_line(play, cur: PlayState, spent_p: int, spent_pp: int) -> ui.label:
    """One line of Willpower and motes left, as THE OTHERS shows them."""
    bits = [f"WP {play.willpower_max - cur.willpower_spent}/{play.willpower_max}"]
    if play.single_pool:
        bits.append(f"Motes {play.peripheral_max - spent_pp}/{play.peripheral_max}")
    elif play.personal_max or play.peripheral_max:
        bits.append(f"Motes {play.personal_max - spent_p}/{play.personal_max} · "
                    f"{play.peripheral_max - spent_pp}/{play.peripheral_max}")
    return ui.label("  ·  ".join(bits))


def _track(label: str, marker: str, total: int, filled: int,
           on_click: Callable[[int], None]) -> None:
    """A dot track with a label. A click on box i calls `on_click(i)`."""
    with ui.row().classes("w-full items-center no-wrap gap-1"):
        ui.label(label).classes("text-xs shrink-0").mark(f"{marker}-label")
        with ui.row().classes("gap-0.5 flex-wrap"):
            for i in range(total):
                ui.element("div").classes("cursor-pointer select-none").style(
                    f"width:.9rem;height:.9rem;border-radius:2px;"
                    f"border:1px solid {_BORDER};"
                    f"background:{_GOLD if i < filled else _WHITE}").mark(
                    f"{marker}-{i}").on("click", lambda _=None, i=i: on_click(i))


def _fatigue(points: int, difficulties: list[str], pal, prefix: str,
             step: Callable[[int], None]) -> None:
    """The armour fatigue counter, with − and +. `step` takes −1 or +1.
    `difficulties` names the fatigue roll difficulty of each worn piece. `prefix`
    starts each marker."""
    with ui.row().classes("w-full items-center no-wrap gap-1"):
        text = f"Fatigue {points}" + (f" (-{points} to all actions)" if points else "")
        ui.label(text).classes("text-xs shrink-0").mark(f"{prefix}-fatigue-label")
        ui.button(icon="remove", on_click=lambda: step(-1)).props(
            f"flat dense round size=xs color={pal.button}").mark(f"{prefix}-fatigue-minus")
        ui.button(icon="add", on_click=lambda: step(1)).props(
            f"flat dense round size=xs color={pal.button}").mark(f"{prefix}-fatigue-plus")
        if difficulties:
            ui.label("Roll difficulty: " + ", ".join(difficulties)).classes(
                "text-xs opacity-70 truncate")


def _mote_bar(label: str, key: str, spent: int, cap: int, pal,
              set_spent: Callable[[int], None]) -> None:
    """One pool as a bar of what is left, with − and + at its ends. A click on the
    bar opens a box: type an amount, then Spend, Regain or Full.

    `set_spent` takes the new number of spent motes. The engine clamps it. `key`
    starts each marker, for example "you-motes-peripheral".
    """
    left = cap - spent
    pct = 0 if cap == 0 else 100 * left / cap
    with ui.row().classes("w-full items-center no-wrap gap-1"):
        ui.label(label).classes("text-xs w-16 shrink-0")
        ui.button(icon="remove", on_click=lambda: set_spent(spent + 1)).props(
            f"flat dense round size=xs color={pal.button}").mark(
            f"{key}-minus").tooltip("Spend 1")
        with ui.element("div").classes("relative flex-1 cursor-pointer rounded").style(
                f"height:1.25rem;border:1px solid {_BORDER};background:{_WHITE}"):
            ui.element("div").classes("absolute inset-y-0 left-0 rounded-sm").style(
                f"width:{pct}%;background:{_GOLD}")
            ui.label(f"{left}/{cap}").classes(
                "absolute inset-0 text-center text-xs font-bold").style(
                "line-height:1.2rem").mark(f"{key}-left")
            ui.tooltip("Click to spend or regain an amount")
            with ui.menu().props("anchor='bottom middle' self='top middle'") as menu:
                with ui.column().classes("p-2 gap-1"):
                    amount = ui.number(f"{label}", value=None, min=0, format="%d").props(
                        "dense outlined autofocus").classes("w-32").mark(
                        f"{key}-amount")

                    def apply(sign: int) -> None:
                        menu.close()
                        set_spent(spent + sign * int(amount.value or 0))

                    amount.on("keydown.enter", lambda: apply(1))
                    with ui.row().classes("gap-1 no-wrap"):
                        ui.button("Spend", on_click=lambda: apply(1)).props(
                            f"dense no-caps size=sm color={pal.button}").mark(
                            f"{key}-spend")
                        ui.button("Regain", on_click=lambda: apply(-1)).props(
                            "dense no-caps size=sm outline").mark(f"{key}-regain")
                        ui.button("Full", on_click=lambda: (menu.close(), set_spent(0))) \
                            .props("dense no-caps size=sm flat").mark(f"{key}-full")
        ui.button(icon="add", on_click=lambda: set_spent(spent - 1)).props(
            f"flat dense round size=xs color={pal.button}").mark(
            f"{key}-plus").tooltip("Regain 1")


def _log_entry(entry: LogEntry, name: str, pal, *, mine: bool, storyteller: bool,
               viewer_is_st: bool = False) -> None:
    """One entry of the Log: the name, the time, the text, the dice of a roll, and
    the turn order of an initiative roll. `viewer_is_st` is True on the page of the
    Storyteller of the table.

    ⚠ `ui.label` only. A member types the text.
    """
    with ui.column().classes("w-full gap-0 px-2 py-1 rounded").style(
            f"background:{'#c9a22722' if mine else 'transparent'}").mark(
            f"log-entry-{entry.id}"):
        with ui.row().classes("w-full items-baseline gap-1 no-wrap min-w-0"):
            ui.label(name).classes("text-xs font-bold truncate min-w-0").style(
                f"color:{pal.accent if storyteller else pal.ink}").mark(
                f"log-name-{entry.id}")
            if storyteller:
                ui.icon("star", size="0.7rem").style(f"color:{pal.accent}").mark(
                    f"log-star-{entry.id}")
            ui.label(time.strftime("%H:%M", time.localtime(entry.at))).classes(
                "text-xs opacity-40 shrink-0")
        if entry.text:
            ui.label(entry.text).classes(
                "text-sm leading-snug whitespace-pre-wrap break-words").mark(
                f"log-body-{entry.id}")
        if entry.roll is not None:
            with ui.row().classes("items-center gap-1 no-wrap"):
                ui.icon("casino", size="1rem").style(f"color:{pal.accent}")
                ui.label(f"{entry.roll.count} {'die' if entry.roll.count == 1 else 'dice'}"
                         f" → {entry.roll.summary}").classes(
                    "text-sm font-bold").mark(f"log-roll-{entry.id}")
            ui.label(" ".join(str(f) for f in sorted(entry.roll.faces, reverse=True))
                     ).classes("text-xs font-mono opacity-60 break-words").mark(
                f"log-faces-{entry.id}")
        if entry.initiative is not None:
            _initiative_lines(entry.id, entry.initiative, pal, viewer_is_st=viewer_is_st)


def _initiative_lines(entry_id: int, lines: tuple[InitiativeLine, ...], pal, *,
                      viewer_is_st: bool) -> None:
    """The turn order of an initiative roll: the total and the name of each
    combatant, the highest first.

    ⚠ The page of a player gets the rating, the bonus and the d10 of the party only:
    the stats of an ally or an enemy are for the Storyteller (R4, R7). "first" is
    for each member, because the order shows it.
    """
    with ui.row().classes("items-center gap-1 no-wrap"):
        ui.icon("bolt", size="1rem").style(f"color:{pal.accent}")
        ui.label("Initiative").classes("text-sm font-bold").mark(
            f"log-initiative-{entry_id}")
    for i, ln in enumerate(lines):
        with ui.row().classes("w-full items-baseline gap-2 no-wrap min-w-0").mark(
                f"log-init-{entry_id}-{i}"):
            ui.label(str(ln.total)).classes(
                "text-sm font-bold font-mono w-7 text-right shrink-0")
            ui.label(ln.name).classes("text-sm truncate min-w-0").mark(
                f"log-init-name-{entry_id}-{i}")
            ui.space()
            if ln.first:
                ui.label("first").classes("text-xs font-bold shrink-0").style(
                    f"color:{pal.accent}").mark(f"log-init-first-{entry_id}-{i}")
            if ln.tied:
                ui.label("tied").classes("text-xs font-bold shrink-0").style(
                    f"color:{pal.accent}").mark(f"log-init-tied-{entry_id}-{i}")
            if viewer_is_st or ln.group == PARTY:
                bonus = f" {ln.bonus:+d}" if ln.bonus else ""
                ui.label(f"{ln.rating}{bonus} + {ln.d10}").classes(
                    "text-xs font-mono opacity-50 shrink-0")
    if any(ln.tied for ln in lines):
        ui.label("A tie that Dexterity + Wits does not break: roll off (p.227).").classes(
            "text-xs opacity-60")


def _in_hand(ruleset: RuleSet, character: Character, prefix: str,
             on_change: Callable[[str], None]) -> None:
    """The weapon in hand (`PlayState.in_hand`) and the initiative rating that it
    gives. The initiative roll of the table reads the same field.

    ⚠ A rating, not a pool (decision 0019). Nothing here rolls.
    """
    options = {"": "Unarmed"} | {w.name: w.name for w in character.weapons if w.name}
    index = viewmod.wielded_index(character)
    iv = viewmod.build_initiative(ruleset, character, weapon_index=index)
    value = character.weapons[index].name if index is not None else ""
    with ui.row().classes("w-full items-center no-wrap gap-2"):
        ui.select(options, value=value, label="In hand",
                  on_change=lambda e: on_change(e.value or "")).props(
            "dense outlined options-dense").classes("flex-1 min-w-0").mark(
            f"{prefix}-in-hand")
        ui.label(f"Init {iv.total}").classes("text-xs font-bold shrink-0").mark(
            f"{prefix}-init").tooltip(f"{iv.compact}. A rating: the table adds 1d10 "
                                      "each turn.")


def _award_row(award: Award) -> None:
    """One award: the amount, the copies, the note and the date."""
    with ui.column().classes("w-full gap-0 py-0.5").mark(f"st-award-{award.id}"):
        with ui.row().classes("w-full items-baseline gap-1 no-wrap min-w-0"):
            ui.label(f"{award.amount:+d} XP").classes("text-sm font-bold shrink-0")
            ui.label(", ".join(r.name for r in award.recipients)).classes(
                "text-xs truncate min-w-0")
            ui.space()
            ui.label(time.strftime("%d %b %H:%M", time.localtime(award.at))).classes(
                "text-xs opacity-40 shrink-0")
        if award.note:
            ui.label(award.note).classes("text-xs opacity-70 break-words")


def _other_row(shown: _Shown, player: str, *, mine: bool, npc: bool,
               extra: Callable[[], None] | None = None) -> None:
    """One copy that the viewer does not play now, read-only (R3): the name, the
    player, the identity line, the health strip, the motes and the Willpower.
    `extra` draws more controls at the end of the row.

    ⚠ No element here has a handler. The Storyteller cannot mark a player's row.
    """
    row, character = shown.row, shown.character
    if character is None:
        with ui.row().classes("w-full px-2 py-1.5 rounded").style(
                "background:#00000008").mark(f"other-{row.id}"):
            ui.label(f"(unreadable: {row.id})").classes("text-sm opacity-70")
        return
    cv = viewmod.build_party_card_view(shown.ruleset, character)
    cpal = theme.palette(character.exalt_type)
    cur = character.play or PlayState()
    n = len(cv.play.health_boxes)
    marks = list(cur.health)[:n] + [None] * max(0, n - len(cur.health))
    with ui.row().classes(
            f"w-full no-wrap gap-0 rounded overflow-hidden {cpal.card_soft}").mark(
            f"other-{row.id}"):
        ui.element("div").classes("w-1 self-stretch").style(f"background:{cpal.accent}")
        with ui.column().classes("gap-1 px-2 py-1.5 min-w-0 flex-1"):
            with ui.row().classes("w-full items-baseline justify-between no-wrap gap-2"):
                ui.label(cv.name).classes("text-sm font-bold truncate").style(
                    f"color:{cpal.accent}")
                if npc:
                    _npc_badge(cpal, f"npc-badge-{row.id}")
                ui.space()
                ui.label(player + (" (you)" if mine else "")).classes(
                    "text-xs opacity-60 shrink-0")
            ui.label(cv.identity_line).classes("text-xs opacity-70 truncate -mt-1")
            with ui.row().classes("gap-0.5"):
                for i, (health, mark) in enumerate(zip(cv.play.health_boxes, marks)):
                    _health_box(mark, cpal, 0.95, health.label,
                                f"other-health-label-{row.id}-{i}").mark(
                        f"other-health-{row.id}-{i}")
            spent_p, spent_pp = viewmod.spent_motes(cv.play, cur)
            wp_left = cv.play.willpower_max - cur.willpower_spent
            with ui.row().classes("items-center gap-x-3 gap-y-0 text-xs"):
                if cv.play.single_pool:
                    ui.label(f"Motes {cv.play.peripheral_max - spent_pp}/"
                             f"{cv.play.peripheral_max}")
                elif cv.play.personal_max or cv.play.peripheral_max:
                    ui.label(f"Motes {cv.play.personal_max - spent_p}/"
                             f"{cv.play.personal_max} · "
                             f"{cv.play.peripheral_max - spent_pp}/"
                             f"{cv.play.peripheral_max}")
                with ui.row().classes("items-center gap-1 no-wrap"):
                    ui.label(f"WP {wp_left}/{cv.play.willpower_max}")
                    _dots(wp_left, cv.play.willpower_max, 0.7)
            if extra is not None:
                extra()


def _side_switch(value: str, marker: str, on_change: Callable[[str], None]) -> None:
    """The Enemy / Ally switch of an NPC or a roster entry (R6)."""
    ui.toggle({ENEMY: "Enemy", ALLY: "Ally"}, value=value,
              on_change=lambda e: on_change(e.value)).props(
        "dense no-caps size=sm").mark(marker)


def _ally_row(view: viewmod.AllyView, pal) -> None:
    """One ally on the page of a player: the name and the health track (R7).

    ⚠ `view` is all that this row reads. No stat of the ally reaches the page.
    """
    with ui.column().classes("w-full gap-0.5 px-2 py-1.5 rounded").style(
            "background:#00000008").mark(f"ally-{view.key}"):
        ui.label(view.name).classes("text-sm font-bold truncate").style(
            f"color:{pal.accent}")
        with ui.row().classes("gap-0.5"):
            for i, box in enumerate(view.boxes):
                _health_box(box.mark, pal, 0.95, box.label,
                            f"ally-health-label-{view.key}-{i}").mark(
                    f"ally-health-{view.key}-{i}")


def _requests(pal, tables: TableStore, store: CharacterStore, rulesets: Rulesets,
              user_id: int, table: TableRow, approve: Callable[[int], None],
              reject: Callable[[int], None]) -> None:
    """Draw the requests of `table` for its Storyteller, with what each base carries."""
    requests = tables.pending(user_id, table.id)
    with ui.column().classes("w-full gap-2").mark("table-requests"):
        _heading(pal, f"REQUESTS ({len(requests)})")
        if not requests:
            ui.label("No requests are waiting.").classes("text-sm opacity-70")
        for request in requests:
            who = _username(tables, request.user_id)
            base = store.row(request.base_id) if request.base_id else None
            with ui.card().classes(f"w-full px-2 py-1.5 gap-0 {pal.card_soft}").mark(
                    f"table-request-{request.id}"):
                ui.label(who).classes("text-sm font-bold")
                if base is None:
                    ui.label("Asks to watch.").classes("text-xs opacity-80")
                else:
                    character = _request_base(store, rulesets.for_table(table.id), base,
                                              tables.house_rules(table.id),
                                              f"table-request-rules-{request.id}")
                    _request_homebrew(tables.homebrew_preview(user_id, request.id),
                                      request.id)
                    if character is not None:
                        _request_views(rulesets, table, base, character, request.id)
                with ui.row().classes("gap-1 justify-end w-full"):
                    ui.button("Approve", icon="check",
                              on_click=lambda _=None, r=request.id: approve(r)).props(
                        f"dense no-caps size=sm color={pal.button}").mark(
                        f"table-approve-{request.id}")
                    ui.button("Reject", icon="close",
                              on_click=lambda _=None, r=request.id: reject(r)).props(
                        "flat dense no-caps size=sm color=negative").mark(
                        f"table-reject-{request.id}")


def _row_buttons(ruleset: RuleSet, kind: str, rows: list[dict], marker: str) -> None:
    """Draw one line for each row of `rows`: its name and a View button. The button
    opens the row. Its mark is `marker` and the id of the row."""
    for row in rows:
        row_id = str(row.get("id") or "")
        if not row_id:
            continue
        with ui.row().classes("w-full items-center gap-1 no-wrap"):
            ui.label(str(row.get("name") or row_id)).classes("text-xs truncate min-w-0")
            ui.button("View", icon="visibility",
                      on_click=lambda _=None, i=row_id: chrome.homebrew_dialog(
                          ruleset, kind, rows, i)).props(
                "flat dense no-caps size=sm").mark(f"{marker}-{row_id}")


def _request_homebrew(preview, request_id: int) -> None:
    """Draw what the approval of a request adds to the homebrew of the campaign, and
    each carried row that differs from the row of the campaign (section 14)."""
    if preview.adds:
        ui.label("Approving adds to the campaign homebrew: "
                 + ", ".join(preview.adds)).classes("text-xs").mark(
            f"table-request-adds-{request_id}")
    if preview.differs:
        ui.label("Different from the campaign's version, which stays: "
                 + ", ".join(preview.differs)).classes(
            "text-xs font-bold text-amber-800").mark(f"table-request-differs-{request_id}")


def _request_views(rulesets: Rulesets, table: TableRow, base: CharacterRow,
                   character: Character, request_id: int) -> None:
    """Draw the View character button, and one View button for each homebrew row
    that the base carries (human's ruling).

    The sheet uses the RuleSet of the base, thus it shows the base as its owner
    sees it. A carried row shows the copy that the base holds.
    """
    carried = character.custom_definitions or {}
    table_rules = rulesets.for_table(table.id)
    for kind in ("charms", "spells", "rituals"):
        if carried.get(kind):
            _row_buttons(table_rules, kind, carried[kind],
                         f"table-request-row-view-{request_id}")
    ui.button("View character", icon="description",
              on_click=lambda: chrome.sheet_dialog(
                  rulesets.for_row(base), character, f"table-request-sheet-{request_id}")
              ).props("flat dense no-caps size=sm").mark(f"table-request-view-{request_id}")


def _request_base(store: CharacterStore, ruleset: RuleSet, base: CharacterRow,
                  table_rules: HouseRules, marker: str) -> Character | None:
    """Draw what a request brings: the base, and the TABLE-WIDE house rules under
    which it was made, where they differ from the table's (human's ruling). The
    copy keeps its creation rules unless the Storyteller unlocks it.

    Return the character of the base, or None if its file does not read."""
    shown = chrome.entry(store, ruleset, base)
    ui.label(f"Asks to bring {shown.name} ({shown.kind}).").classes("text-xs opacity-80")
    try:
        character = store.load(base)
    except Exception:                               # noqa: BLE001 - the entry says unreadable
        return None
    differences = viewmod.house_rule_differences(
        validate.chargen_house_rules(character), table_rules)
    if differences:
        with ui.column().classes("w-full gap-0 pt-1"):
            ui.label("ST house rules are different on this character").classes(
                "text-xs font-bold text-amber-800").mark(marker)
            for line in differences:
                ui.label(line).classes("text-xs")
    return character
