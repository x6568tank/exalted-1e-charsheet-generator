"""Qt scene, node painting, zoom and selection for Charm trees."""

from __future__ import annotations

import math

from PySide6.QtCore import QPointF, Qt, QTimer
from PySide6.QtGui import QColor, QFont, QFontMetricsF, QPainter, QPainterPath, QPen, QPolygonF
from PySide6.QtWidgets import (
    QGraphicsItem,
    QGraphicsPathItem,
    QGraphicsRectItem,
    QGraphicsScene,
    QGraphicsView,
    QStyle,
)

from exalted_builder.ui import theme
from exalted_builder.ui.view import build_charm_graph

from .charm_catalogue import _collapse_augment_nodes
from .charm_layout import _route_edge, _tree_positions
from .theme import TREE

NODE_H = 56
MIN_W = 150            # smallest node box
MAX_NODE_W = 260       # largest node box; longer labels elide with an ellipsis


class NodeItem(QGraphicsRectItem):
    """One Charm box: name + minimum line, coloured by the node's owned/available/locked
    state. `external` (a prerequisite drawn in from another category) gets a dashed
    border. Selectable so the scene's selectionChanged drives the detail panel."""

    def __init__(self, node, pal, font):
        super().__init__()
        self.node = node
        fm = QFontMetricsF(font)
        w = min(MAX_NODE_W, max(MIN_W, fm.horizontalAdvance(node.label) + 28))
        self.setRect(0, 0, w, NODE_H)
        self.setFlags(QGraphicsItem.ItemIsSelectable)
        self.setZValue(1)
        self._pal = pal
        self._font = font
        self._label = fm.elidedText(node.label, Qt.ElideRight, w - 20)
        self._min_font = QFont(font)
        self._min_font.setPointSizeF(max(6.5, font.pointSizeF() - 1.5))

    def paint(self, painter, option, widget=None):
        state = self.node.state
        if state == "owned":
            fill, border, text = self._pal.accent, self._pal.accent_dark, "#ffffff"
        elif state == "available":
            fill, border, text = self._pal.node_bg, self._pal.accent, self._pal.ink
        else:
            fill, border, text = "#ececec", "#b8b8b8", "#8a8a8a"
        path = QPainterPath()
        path.addRoundedRect(self.rect(), 7, 7)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.fillPath(path, QColor(fill))
        selected = bool(option.state & QStyle.State_Selected)
        pen = QPen(QColor(border), 2 if selected else 1)
        if self.node.external:
            pen.setStyle(Qt.DashLine)
        painter.setPen(pen)
        painter.drawPath(path)
        painter.setPen(QColor(text))
        painter.setFont(self._font)
        painter.drawText(self.rect().adjusted(10, 6, -10, -22), Qt.AlignLeft, self._label)
        painter.setFont(self._min_font)
        painter.drawText(
            self.rect().adjusted(10, 28, -10, -6), Qt.AlignLeft,
            f"Ab {self.node.min_ability} · Ess {self.node.min_essence}")


class EdgeItem(QGraphicsPathItem):
    """A prerequisite edge drawn as a polyline with an arrowhead at the target.

    Straight when it clears every node box; a crossing edge gets a U detour down the
    side of the band of boxes it would pass through. Semi-transparent so overlaps
    read as lines rather than a solid blob. The arrowhead points along the last
    segment, from prerequisite to Charm — the direction the graph reads."""

    def __init__(self, points, color: str):
        super().__init__()
        self._color = QColor(color)
        self._points = points
        path = QPainterPath(QPointF(*points[0]))
        for pt in points[1:]:
            path.lineTo(QPointF(*pt))
        self.setPath(path)
        self.setZValue(0)
        pen_color = QColor(self._color)
        pen_color.setAlpha(170)
        self.setPen(QPen(pen_color, 1.2))

    def paint(self, painter, option, widget=None):
        super().paint(painter, option, widget)
        x1, y1 = self._points[-2]
        x2, y2 = self._points[-1]
        dx, dy = x2 - x1, y2 - y1
        norm = math.hypot(dx, dy)
        if norm == 0:
            return
        ux, uy = dx / norm, dy / norm
        length, half = 9.0, 4.0
        tip = QPointF(x2, y2)
        base = QPointF(x2 - ux * length, y2 - uy * length)
        px, py = -uy, ux
        p1 = base + QPointF(px * half, py * half)
        p2 = base - QPointF(px * half, py * half)
        painter.save()
        painter.setPen(Qt.NoPen)
        arrow = QColor(self._color)
        arrow.setAlpha(170)
        painter.setBrush(arrow)
        painter.drawPolygon(QPolygonF([tip, p1, p2]))
        painter.restore()


def populate(scene, graph, pal, font):
    """Add node and edge items for `graph` to `scene`; returns {id: NodeItem}.

    `_tree_positions` gives the position of each node. Each node is centred over its
    children, and the leaves pack by their own width. An edge runs from the bottom centre of
    each prerequisite in the graph to the top centre of the node. The route avoids each node
    box that the straight path crosses."""
    items = {n.id: NodeItem(n, pal, font) for n in graph.nodes}
    width_of = {nid: items[nid].rect().width() for nid in items}
    height_of = {nid: items[nid].rect().height() for nid in items}
    pos = _tree_positions(graph, width_of)
    boxes = {nid: (pos[nid][0] - width_of[nid] / 2, pos[nid][1],
                   pos[nid][0] + width_of[nid] / 2, pos[nid][1] + height_of[nid])
             for nid in pos}
    for nid, (x, y) in pos.items():
        item = items[nid]
        item.setPos(x - item.rect().width() / 2, y)
        scene.addItem(item)
    rails: list[tuple[float, float, float]] = []
    for p, c in graph.edges:
        if p not in items or c not in items:
            continue
        s, e = items[p], items[c]
        start = s.pos() + QPointF(s.rect().width() / 2, s.rect().height())
        end = e.pos() + QPointF(e.rect().width() / 2, 0)
        obstacles = [box for nid, box in boxes.items() if nid != p and nid != c]
        scene.addItem(EdgeItem(_route_edge(start.toTuple(), end.toTuple(), obstacles, rails, boxes[c]),
                               pal.graph_border))
    return items


class CharmTreeView(QGraphicsView):
    """The Charm tree of one category. It fills its scene again from `build_charm_graph`.

    `graph` is the CharmGraph that this view rendered last. The detail panel and the tests
    read it. `category_combo` and `splat_combo` are the dropdowns of the owning tab, and
    `reload_tree` reads them."""

    def __init__(self, ruleset, character, cache=None):
        super().__init__()
        self._ruleset = ruleset
        self._character = character
        # The memo of the owning rebuild (see `_cached`). The view can hold it for its full
        # life, because `_tree_page` builds a NEW view on each reload. Thus the two have the
        # same life. ⚠ Put only splat-derived values in this memo. Never put a value that
        # depends on the Charms that the character OWNS. A purchase changes that set while
        # the view exists.
        self._cache = cache
        self.graph = None
        self.category_combo = None
        self.splat_combo = None
        self.style_head = None          # the martial-arts style panel, when the tab
        self.style_body = None          # has one — see CharmsPage._style_panel
        self._pending_fit = False
        self._fit_attempts = 0
        self._just_zoomed = False
        self._scene = QGraphicsScene(self)
        self.setScene(self._scene)
        self.setRenderHint(QPainter.Antialiasing)
        self.setTransformationAnchor(QGraphicsView.AnchorUnderMouse)
        self.setResizeAnchor(QGraphicsView.AnchorViewCenter)
        self.setDragMode(QGraphicsView.ScrollHandDrag)
        self.setBackgroundBrush(QColor(TREE))

    def reload_tree(self):
        """Re-render from the two dropdowns this view owns.

        ⚠ This method is the ONE place that reads the (category, splat) pair. Do not pass
        `character.exalt_type` to `show_tree`. A call site on the purchase path that does
        that shows no fault until the user buys something. A tree of a different splat then
        changes back to the splat of the character on the next click."""
        category = (self.category_combo.currentData()
                    if self.category_combo is not None else "")
        splat = self.splat_combo.currentData() if self.splat_combo is not None else ""
        self.show_tree(category or "", splat or self._character.exalt_type)

    def show_tree(self, category, splat):
        graph = build_charm_graph(self._ruleset, self._character, category, splat)
        graph = _collapse_augment_nodes(self._ruleset, self._character, graph,
                                        self._cache)
        self.graph = graph
        self._scene.clear()
        if not graph.nodes:
            self._pending_fit = False
            return
        font = QFont(self.font())
        font.setPointSizeF(9.5)
        populate(self._scene, graph, theme.palette(splat or self._character.exalt_type), font)
        self._scene.setSceneRect(self._scene.itemsBoundingRect().adjusted(-40, -40, 40, 40))
        # Fit the scene at the smallest zoom that shows every node. ⚠ The viewport of a new
        # tab starts at 0x0, and it grows in stages during the layout. Thus one immediate
        # `fitInView` runs against a small size and leaves the tree at a small zoom. Defer
        # the fit, and fit again until the viewport size stops to change. Then leave the
        # transform to the user.
        self._pending_fit = True
        self._fit_attempts = 0
        QTimer.singleShot(0, self._fit_attempt)

    def _fit_attempt(self):
        if not self._pending_fit:
            return
        self._fit_attempts += 1
        try:
            sized = self.viewport().width() > 0 and self.viewport().height() > 0
        except RuntimeError:
            self._pending_fit = False                    # view destroyed — stop
            return
        if sized:
            self.fitInView(self._scene.sceneRect(), Qt.KeepAspectRatio)
            # The layout completes over several event cycles. Fit again a limited number of
            # times, thus the transform reaches the final viewport size.
            if self._fit_attempts < 6:
                QTimer.singleShot(0, self._fit_attempt)
            else:
                self._pending_fit = False
        else:
            if self._fit_attempts >= 60:                 # never got a size — give up
                self._pending_fit = False
            else:
                QTimer.singleShot(0, self._fit_attempt)  # still no size — keep waiting

    def resizeEvent(self, event):
        super().resizeEvent(event)
        # Fit again when the view changes size, for example on a window resize or a
        # splitter drag. Thus the tree fills the current view. ⚠ A wheel zoom makes the
        # scrollbars appear, which makes the VIEW smaller for several frames and sends
        # resize events. A fit on those events removes the zoom. Thus skip a resize while
        # the user turns the wheel. The deferred fit sets the initial size.
        if self._just_zoomed or event.size() == event.oldSize():
            return
        if self.graph is not None and self._scene.items():
            self.fitInView(self._scene.sceneRect(), Qt.KeepAspectRatio)

    def _clear_zoom_flag(self):
        self._just_zoomed = False

    def wheelEvent(self, event):
        # Zoom in proportion to the delta. One full mouse notch (delta 120) scales by
        # approximately 1.2. The small smooth-scroll deltas of a trackpad scale less. Thus
        # the same physical scroll distance gives the same zoom on each device. ⚠ Do not use
        # a fixed factor for each event. A trackpad then zooms much faster than a mouse.
        # ⚠ A Wayland touchpad sends `pixelDelta` only. Read that value as a fallback, and
        # treat a delta of zero as no action. Do not treat it as "scroll down".
        delta = event.angleDelta().y()
        if delta == 0:
            delta = event.pixelDelta().y()
        if delta == 0:
            event.accept()
            return
        # A zoom makes the scrollbars appear. That makes the view smaller and sends resize
        # events for several frames. ⚠ A fit on those events removes the zoom. Set this flag,
        # thus `resizeEvent` ignores a resize until the wheel action ends.
        self._just_zoomed = True
        QTimer.singleShot(250, self._clear_zoom_flag)
        factor = 1.0015 ** delta
        if 0.05 <= self.transform().m11() * factor <= 10:
            self.scale(factor, factor)
        event.accept()
