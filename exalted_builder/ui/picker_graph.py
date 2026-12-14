"""Cytoscape styles and graph elements for the browser picker."""

from __future__ import annotations

from . import theme
from . import view as viewmod


def _style(pal: theme.Palette) -> list[dict]:
    """Cytoscape stylesheet themed to `pal`. Uniform size/font for every node;
    owned / available / locked differ only by fill and border colour. Labels sit
    below the node on the parchment background, so the label outline is the page
    background and the owned fill is the splat accent (gold Solar / red DB)."""
    return [
        {"selector": "node", "style": {
            "label": "data(label)", "font-size": "14px", "font-weight": 600, "text-wrap": "wrap",
            "text-max-width": "130px", "text-valign": "bottom", "text-margin-y": 6,
            "text-outline-color": pal.bg, "text-outline-width": 3,
            "color": pal.ink, "width": 40, "height": 40,
            "background-color": "#cbd5e1", "border-width": 2, "border-color": "#94a3b8"}},
        {"selector": "node.owned", "style": {
            "background-color": pal.accent, "border-color": pal.accent_dark}},
        {"selector": "node.available", "style": {
            "background-color": "#86efac", "border-color": "#15803d", "border-width": 3}},
        {"selector": "node.locked", "style": {
            "background-color": "#e5e7eb", "border-color": "#cbd5e1"}},
        # Prerequisites pulled in from another category: same owned/available/locked
        # fill, but drawn smaller with a dashed border so it is obvious they are
        # context for this tree rather than members of it.
        {"selector": "node.external", "style": {
            "width": 30, "height": 30, "border-style": "dashed",
            "font-style": "italic", "font-weight": 400}},
        # Homebrew from the user's custom library: keeps its owned/available/locked
        # fill (the state still matters) but takes a violet double border, matching
        # the ✎ marker the sheet and the detail card use. Listed AFTER .external so a
        # custom external prerequisite still reads as custom.
        {"selector": "node.custom", "style": {
            "border-color": "#6d28d9", "border-width": 4, "border-style": "double"}},
        # The Charm on the Custom page's form, drawn into its tree (the preview of
        # `view.custom_charm_preview`). Listed after .custom so it wins.
        {"selector": "node.draft", "style": {
            "background-color": pal.accent, "border-color": pal.accent_dark,
            "border-width": 4, "border-style": "solid", "width": 50, "height": 50}},
        {"selector": "edge", "style": {
            "width": 2, "line-color": "#9ca3af", "target-arrow-color": "#9ca3af",
            "target-arrow-shape": "triangle", "curve-style": "bezier", "arrow-scale": 1.1}},
    ]


def _node_classes(n: viewmod.CharmNode) -> str:
    """The Cytoscape class list for one node. ONE definition on purpose: the graph is
    built once and then repainted by `classes()`, which replaces the whole list, so
    two copies of this logic means a repaint silently drops whatever the second copy
    forgot (it has happened once already, with `external`)."""
    return " ".join([n.state] + ["external"] * n.external + ["custom"] * n.custom)


def _elements(graph: viewmod.CharmGraph) -> list[dict]:
    # A Charm gated only on breadth ("any 3 Occult Charms") has no edge to draw, so its
    # requirement goes into the node label — otherwise it sits among the roots looking
    # like an entry-level pick.
    nodes = [{"data": {"id": n.id,
                       "label": (f"{n.label}\n({n.count_requirement})"
                                 if n.count_requirement else n.label)},
              "classes": _node_classes(n)}
             for n in graph.nodes]
    edges = [{"data": {"id": f"{s}__{t}", "source": s, "target": t}} for s, t in graph.edges]
    return nodes + edges
