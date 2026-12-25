"""Shared NiceGUI trait controls and catalogue tooltips."""

from __future__ import annotations

from nicegui import ui

from . import catalogue as cataloguemod


def _label(value: str) -> str:
    return value.replace("_", " ").title()


def _opts_with(names: list[str], current: str | None) -> list[str]:
    """Return the options of an add-unique select, with the current value included.

    ⚠ NiceGUI 3.x raises ``ValueError: Invalid value`` for a value not in the
    options. A custom name must stay in the list."""
    if current and current not in names:
        return [*names, current]
    return names


# Quasar's QSelect renders each dropdown entry through its scoped `option` slot. The
# default slot shows the label alone, so a catalog description has nowhere to appear;
# this replaces it with the same item plus a QTooltip. `props` is the scope variable
# NiceGUI exposes to a slot template.
_OPTION_TOOLTIP_SLOT = """
<q-item v-bind="props.itemProps">
  <q-item-section>
    <q-item-label>{{ props.opt.label }}</q-item-label>
  </q-item-section>
  <q-tooltip v-if="props.opt.description"
             anchor="center right" self="center left"
             class="text-body2"
             style="max-width:32rem; white-space:normal">
    {{ props.opt.description }}
  </q-tooltip>
</q-item>
"""


class DescribedSelect(ui.select):
    """A ``ui.select`` whose options show the catalogue description as a hover
    tooltip.

    ⚠ NiceGUI builds each option as ``{'value': <index>, 'label': <name>}``, and
    ``ChoiceElement.update()`` rebuilds the options from the labels. Thus a
    description written after construction is lost. ``_update_options`` is
    overridden to add the descriptions each time the options are built.

    Descriptions are keyed by option NAME. A name with no description gets no
    tooltip."""

    def __init__(self, options, *, descriptions: dict[str, str], **kwargs) -> None:
        self._descriptions = descriptions or {}
        super().__init__(options, **kwargs)
        self.add_slot("option", _OPTION_TOOLTIP_SLOT)

    def _update_options(self) -> None:
        super()._update_options()
        # `_labels` is what super() built the option dicts from, so it lines up 1:1.
        described = []
        for option, name in zip(self._props["options"], self._labels):
            text = self._descriptions.get(str(name), "")
            described.append({**option, "description": text} if text else option)
        with self._props.suspend_updates():      # already inside an update
            self._props["options"] = described


class DotTrack(ui.html):
    """The pips of one trait, as ONE element. `rating` pips of `pips` are filled.

    `on_pip` receives the 1-based number of the clicked pip.

    ⚠ Do not use one `ui.icon` for each pip. A page has more than 200 pips, and each
    element and its listener cost build time on the single worker of the hosted site.

    ⚠ The markup of a pip is the markup of `ui.icon`, thus the look is the same."""

    def __init__(self, on_pip) -> None:
        # The content comes from two integers, thus there is nothing to sanitize.
        super().__init__(sanitize=False)
        self.rating = self.pips = 0
        self._on_pip = on_pip
        self.classes("flex flex-nowrap items-center")
        self.on("click", self._clicked, js_handler="""(e) => {
            const pip = e.target.closest("[data-pip]");
            if (pip) emit(Number(pip.dataset.pip));
        }""")

    def show(self, rating: int, pips: int) -> None:
        """Paint `rating` filled pips of `pips`."""
        self.rating, self.pips = rating, pips
        self.set_content("".join(
            f'<i class="q-icon notranslate material-icons cursor-pointer" aria-hidden="true" '
            f'style="font-size:1rem" data-pip="{i}">'
            f'{"circle" if i <= rating else "radio_button_unchecked"}</i>'
            for i in range(1, pips + 1)))

    def _clicked(self, e) -> None:
        # ⚠ The number comes from the browser. Accept a pip of this track only.
        if type(e.args) is int and 1 <= e.args <= self.pips:
            self._on_pip(e.args)


def dot_track(pal, on_change=None, *, buy=None):
    """Build the clickable dot-track rating control, bound to a palette.

    Module-level: the Advantages tab uses the same control. `on_change` fires after
    each click.

    Returns `dots(get, setv, lo, hi, target=None)`. `get`/`setv` read and write
    the rating. A click on the current top pip steps it down.

    `buy` is the post-lock mode of decision 0013: a stepper that spends XP. Opt-in
    per CALL: only a track with a `target` (an `XpEntry` target such as
    `attributes.strength`) uses it. This control decides nothing: it gives the click
    to `buy`.
    """
    def dots(get, setv, lo: int, hi: int, target: str | None = None,
             detail: str = ""):
        def show() -> None:
            v = get()
            track.show(v, max(hi, v))   # always enough pips to step a too-high value down

        def click(i: int) -> None:
            cur = get()
            new = max(lo, min(hi, i - 1 if i == cur else i))
            # Post-lock, the click is a purchase, a refund or a curse — never a write.
            # `buy` returns True when it has taken responsibility for it.
            if buy is not None and target is not None:
                if buy(target, cur, new, show, detail):
                    return
            setv(new)
            show()
            if on_change is not None:
                on_change()

        track = DotTrack(click).style(f"color:{pal.accent}")
        show()

    return dots


def bonus_points(pal, bd) -> None:
    with ui.row().classes("w-full items-baseline justify-between gap-1"):
        ui.label("Bonus Points").classes("text-sm font-bold").style(f"color:{pal.accent}")
        color = "text-red-800" if bd.over_budget else "text-green-800"
        ui.label(f"{bd.total} / {bd.available} spent").classes(f"text-sm font-semibold {color}")
    for line in bd.lines:
        if line.points:
            with ui.row().classes("w-full justify-between text-xs"):
                ui.label(line.domain)
                ui.label(str(line.points))


def panel_card(pal, title: str):
    card = ui.card().classes(f"w-full p-3 gap-2 {pal.card_soft}")
    with card:
        ui.label(title).classes("text-sm font-bold tracking-wide").style(f"color:{pal.accent}")
    return card


def trait_info_button(pal, make_info, key: str) -> None:
    """The ⓘ beside a dot row, which opens the reference text of the trait.

    `make_info` is a no-arg callable that returns a `viewmod.TraitInfo` or None.
    Called now (None: no button) and on each click, thus the marked rung is the
    rating at click time.

    `key` gives the `trait-info-<key>` marker: an icon button has no text for a
    test to find."""
    if make_info() is None:
        return
    def _open(_=None) -> None:
        info = make_info()
        if info is not None:
            cataloguemod.trait_reference_dialog(pal, info)
    ui.button(icon="info_outline", on_click=_open).props(
        "flat dense round size=sm color=grey-6").classes("shrink-0").mark(f"trait-info-{key}")
