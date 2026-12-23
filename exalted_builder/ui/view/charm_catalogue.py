"""Picker choices shared by the browser and desktop Charm trees."""

from __future__ import annotations

from ...engine import validate
from ...engine.labels import _style_label
from ...models.character import Character
from ...models.rules import RuleSet
from .charm_trees import charm_on_splat_page, virtue_split
from .spell_picker import CIRCLE_DISPLAY_ORDER, build_spell_picker

GRAPH_GROUPS = {"abilities": "Charms", "styles": "Martial Arts", "arcanoi": "Arcanoi"}


def _cached(cache, key, compute):
    """Memoize `compute()` under `key` in `cache`, or just run it when `cache` is None.

    ⚠ The cache belongs to ONE build. Never store it on the page, and never key it on the
    RuleSet. `rules_db.reload_custom_layer` changes `ruleset.charms` IN PLACE. Thus a new
    homebrew Charm appears on every page that holds that object. A cache that stays after
    one build then supplies a catalogue that the user has changed.
    """
    if cache is None:
        return compute()
    if key not in cache:
        cache[key] = compute()
    return cache[key]


def _arcanoi_categories(ruleset, cache=None):
    """The category names whose Charms are Arcanoi. They are keyed on a Virtue. ⚠ They are
    not the spirit Charms. A spirit Charm uses the same `min_virtue` axis, and it is a
    different class with the `exalt_type` "Spirit"."""
    return _cached(cache, "arcanoi_categories", lambda: {
        c.category for c in ruleset.charms.values()
        if c.min_virtue and c.exalt_type != "Spirit"})


def group_of(category: str, ruleset: RuleSet, cache=None) -> str:
    """The picker group a category belongs to: 'styles' / 'arcanoi' / 'abilities'.

    Spirit Charms are Virtue-keyed like Arcanoi but have their own trees."""
    if category.startswith("martial_arts:"):
        return "styles"
    return ("arcanoi" if category.split(":", 1)[0] in _arcanoi_categories(ruleset, cache)
            else "abilities")


def categories_for(ruleset: RuleSet, character: Character, splat: str, group: str | None = None,
                   cache=None) -> list[str]:
    """Filter raw categories before splitting the Spirit trees by Virtue."""
    if cache is None:
        cache = {}
    categories = {c.category for c in ruleset.charms.values()
                  if charm_on_splat_page(ruleset, character, c, splat)}
    found: list[str] = []
    for category in categories:
        if group and group_of(category, ruleset, cache) != group:
            continue
        if not validate.category_available(ruleset, character, category):
            continue
        split = _cached(cache, ("virtue_split", category),
                        lambda cat=category: virtue_split(ruleset, cat))
        found.extend(split or [category])
    return sorted(found)


def splats_for(ruleset: RuleSet, character: Character, group: str, cache=None) -> list[str]:
    """Offer foreign pages only when the selected group has a visible tree there."""
    own = character.exalt_type
    if not validate.foreign_charms_open(ruleset, character):
        return [own]
    if cache is None:
        cache = {}
    found: set[str] = set()
    for charm in ruleset.charms.values():
        splat = charm.exalt_type
        if not splat or splat == own or splat in found:
            continue
        if (group_of(charm.category, ruleset, cache) == group
                and charm_on_splat_page(ruleset, character, charm, splat)
                and validate.category_available(ruleset, character, charm.category)):
            found.add(splat)
    return [own] + sorted(found)


def category_label(ruleset: RuleSet, category: str, *, include_group: bool = False) -> str:
    base, _, sub = category.partition(":")
    title = base.replace("_", " ").title()
    if not sub:
        return title
    if base == "martial_arts":
        style = _style_label(category, ruleset).removesuffix(" Style")
        return f"{title}: {style}" if include_group else style
    return f"{title}: {sub.replace('_', ' ').title()}"


def spell_circles(ruleset: RuleSet, character: Character) -> list[str]:
    """Spell-circle display values this splat could ever reach, in display order."""
    reachable = {r.circle for r in build_spell_picker(ruleset, character)}
    return [c.value for c in CIRCLE_DISPLAY_ORDER if c.value in reachable]
