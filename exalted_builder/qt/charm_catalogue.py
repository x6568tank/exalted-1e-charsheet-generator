"""Catalogue grouping, per-build caches and augmentation summaries."""

from __future__ import annotations

from exalted_builder.ui.view import (
    CharmGraph, CharmNode, augmentation_category, build_charm_graph, categories_for,
)
from exalted_builder.ui.view.charm_catalogue import _cached


def trees_for(ruleset, character, splat, group, cache=None):
    """[(category_key, node_count)] for one splat's page in `group`, biggest first.

    `cache` is an optional memo for one build. The other calls in the same rebuild share it
    (see `_cached`). Each helper below is a pure function of the ruleset, and the
    augmentation category also reads the splat of the character. ⚠ Each helper SCANS the
    full Charm catalogue, and one rebuild calls them thousands of times.
    """
    out = []
    for key in categories_for(ruleset, character, splat, group, cache):
        graph = build_charm_graph(ruleset, character, key, splat)
        graph = _collapse_augment_nodes(ruleset, character, graph, cache)
        if graph.nodes:
            out.append((key, len(graph.nodes)))
    return sorted(out, key=lambda t: -t[1])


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


def spells_in_circle(ruleset, circle_value):
    """(name, Spell) pairs in one circle, sorted by name."""
    spells = [s for s in ruleset.spells.values() if s.circle.value == circle_value]
    spells.sort(key=lambda s: s.name)
    return [(s.name, s) for s in spells]
