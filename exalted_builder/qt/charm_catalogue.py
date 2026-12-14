"""Catalogue grouping, per-build caches and augmentation summaries."""

from __future__ import annotations

from exalted_builder.engine import validate
from exalted_builder.ui.view import (
    CIRCLE_DISPLAY_ORDER,
    CharmGraph,
    CharmNode,
    augmentation_category,
    build_charm_graph,
    build_spell_picker,
    charm_on_splat_page,
    virtue_split,
)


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


def group_of(category, ruleset, cache=None):
    """The picker group a category belongs to: 'styles' / 'arcanoi' / 'abilities'.

    ⚠ This function must agree with `picker._group_of`. A prefix names a martial-arts
    category. A category is an arcanos when its base name, before a `:virtue` part, is one
    of the Virtue-keyed categories that are not spirit categories. Every other category is
    an ability Charm."""
    if category.startswith("martial_arts:"):
        return "styles"
    return ("arcanoi" if category.split(":", 1)[0] in _arcanoi_categories(ruleset, cache)
            else "abilities")


def trees_for(ruleset, character, splat, group, cache=None):
    """[(category_key, node_count)] for one splat's page in `group`, biggest first.

    `cache` is an optional memo for one build. The other calls in the same rebuild share it
    (see `_cached`). Each helper below is a pure function of the ruleset, and the
    augmentation category also reads the splat of the character. ⚠ Each helper SCANS the
    full Charm catalogue, and one rebuild calls them thousands of times.
    """
    found: set[str] = set()
    for c in ruleset.charms.values():
        if not charm_on_splat_page(ruleset, character, c, splat):
            continue
        split = _cached(cache, ("virtue_split", c.category),
                        lambda cat=c.category: virtue_split(ruleset, cat))
        for key in (split or [c.category]):
            if group_of(key, ruleset, cache) == group:
                found.add(key)
    out = []
    for key in found:
        graph = build_charm_graph(ruleset, character, key, splat)
        graph = _collapse_augment_nodes(ruleset, character, graph, cache)
        if graph.nodes:
            out.append((key, len(graph.nodes)))
    return sorted(out, key=lambda t: -t[1])


def splats_for(ruleset, character, group, cache=None):
    """[exalt_type] the Splat dropdown offers on one tree group: the character's own
    always first, then every other Exalt type with Charms in `group` while the caste
    generalist privilege is open (core p.127).

    One entry means the dropdown has nothing to choose and the caller hides it.

    ⚠ Scan the catalogue. Do not call `trees_for` for each splat. `trees_for` builds the
    graph of every category. One call for each Exalt type in each group lays out the full
    Charm tree of every splat, and it does that to fill a dropdown.
    """
    own = character.exalt_type
    if not validate.foreign_charms_open(ruleset, character):
        return [own]
    found: set[str] = set()
    for c in ruleset.charms.values():
        if not c.exalt_type or c.exalt_type == own:
            continue
        if not charm_on_splat_page(ruleset, character, c, c.exalt_type):
            continue
        split = _cached(cache, ("virtue_split", c.category),
                        lambda cat=c.category: virtue_split(ruleset, cat))
        if any(group_of(key, ruleset, cache) == group for key in (split or [c.category])):
            found.add(c.exalt_type)
    return [own] + sorted(found)


def _collapse_augment_nodes(ruleset, character, graph, cache=None):
    """Collapse the Alchemical augmentation templates into ONE node for each type,
    Transitory and Sustained, and route the prerequisite edges to those nodes. ⚠ The 18
    '<Type> Augmentation of <Attribute>' ids stay separate in the data, because other Charms
    name one of them as a prerequisite. The tree shows two summary nodes, and a selection on
    one offers 'Pick Attributes'. Without this collapse, eighteen unconnected nodes appear
    in every tree that depends on them. For example, a close-combat Charm names 'Transitory
    Augmentation of Dexterity'."""
    # ⚠ This function is the slow one. It reads every Charm through `charm_matches_splat`,
    # and one rebuild collapses approximately 90 trees. Without the cache, one page build
    # makes 180,000 calls.
    aug_cat = _cached(cache, "augmentation_category",
                      lambda: augmentation_category(ruleset, character))
    if aug_cat is None:
        return graph
    owned = set(character.charms)
    types: dict[str, list[CharmNode]] = {}
    for n in graph.nodes:
        c = ruleset.charms.get(n.id)
        if c is None or c.category != aug_cat:
            continue
        title = c.name.split(" Augmentation of ", 1)[0] + " Augmentation"
        types.setdefault(title, []).append(n)
    if not types:
        return graph
    drop = {n.id for ns in types.values() for n in ns}
    title_of = {n.id: title for title, ns in types.items() for n in ns}

    summaries: list[CharmNode] = []
    summary_id: dict[str, str] = {}
    for title, ns in types.items():
        s = CharmNode(
            id=f"augment:{title.split()[0].lower()}",
            label=title,
            state="owned" if any(n.id in owned for n in ns) else "available",
            min_ability=0, min_essence=0,
            external=True)
        summaries.append(s)
        summary_id[title] = s.id

    nodes = [n for n in graph.nodes if n.id not in drop] + summaries
    edges = []
    for prereq, charm_id in graph.edges:
        if prereq in title_of:
            edges.append((summary_id[title_of[prereq]], charm_id))
        elif prereq not in drop and charm_id not in drop:
            edges.append((prereq, charm_id))
    roots = [rid for rid in graph.roots if rid not in drop]
    with_incoming = {child for _, child in edges}
    for s in summaries:
        if s.id not in with_incoming:
            roots.append(s.id)
    return CharmGraph(graph.category, nodes, edges, roots)


def spell_circles(ruleset, character):
    """Spell-circle display values this splat could ever reach, in display order."""
    reachable = {r.circle for r in build_spell_picker(ruleset, character)}
    return [c.value for c in CIRCLE_DISPLAY_ORDER if c.value in reachable]


def spells_in_circle(ruleset, circle_value):
    """(name, Spell) pairs in one circle, sorted by name."""
    spells = [s for s in ruleset.spells.values() if s.circle.value == circle_value]
    spells.sort(key=lambda s: s.name)
    return [(s.name, s) for s in spells]
