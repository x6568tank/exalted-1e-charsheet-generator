"""Tree coordinates and edge routing in scene units."""

from collections import defaultdict

ROW_H = 160            # vertical space between tree levels
GAP_X = 40             # horizontal gap between sibling subtrees
MAX_LEVEL_NODES = 6    # cap nodes in one tree-level row; wider levels sub-row


def _tree_positions(graph, width_of):
    """{id: (x_centre, y)} for a tidy-tree layout of the Charm DAG.

    Each node is centred over its children; leaves pack left-to-right by their own
    width; a subtree reserves `max(own width, children's combined width)` so a wide
    parent never overlaps the next subtree. A level wider than MAX_LEVEL_NODES
    sub-rows (Prismatic Arrangement of Creation roots eleven Charms — 6+5, each in
    its own column, next row down), bounding width without overlapping. A node with
    several prerequisites hangs off its FIRST parent (this is a tree, not a full
    DAG); the rest draw as ordinary edges. Roots form a left-to-right forest; roots
    with NO children (isolated entry Charms — nothing in the tree needs them) move to
    their own row below the forest so they do not clutter the fan."""
    primary: dict[str, str] = {}
    for p, c in graph.edges:
        primary.setdefault(c, p)
    children: dict[str, list[str]] = defaultdict(list)
    for c, p in primary.items():
        children[p].append(c)
    for subs in children.values():
        subs.sort()
    roots = [n.id for n in graph.nodes if n.id not in primary]

    def subtree_width(nid):
        subs = children[nid]
        if not subs:
            return width_of[nid]
        span = sum(subtree_width(c) for c in subs) + GAP_X * (len(subs) - 1)
        return max(width_of[nid], span)

    pos: dict[str, tuple[float, float]] = {}

    def place(nid, x_left, y):
        w = subtree_width(nid)
        subs = children[nid]
        if not subs:
            pos[nid] = (x_left + width_of[nid] / 2, y)
            return
        child_span = sum(subtree_width(c) for c in subs) + GAP_X * (len(subs) - 1)
        acc = x_left + (w - child_span) / 2
        for i, c in enumerate(subs):
            cw = subtree_width(c)
            place(c, acc, y + ROW_H + (i // MAX_LEVEL_NODES) * ROW_H)
            acc += cw + GAP_X
        pos[nid] = (x_left + w / 2, y)

    # ⚠ A root is a LEAF root only when no graph edge leaves it. A root whose graph-children
    # selected a different primary parent still has edges to draw. Thus it must stay in the
    # forest. If you read `children`, which is the primary tree, such a root moves to the
    # bottom row, and its edges become long lines back into the forest.
    graph_children = {p for p, _ in graph.edges}
    tree_roots = [r for r in roots if r in graph_children]
    leaf_roots = [r for r in roots if r not in graph_children]
    # Group the roots by the children that they feed. Thus a tree where many entry Charms
    # go to one form, for example Prismatic Arrangement, reads as a group. The shared form
    # goes below its first feeder, and the feeders are next to each other. Thus the other
    # feeder edges are short, and they do not cross the full group.
    child_of: dict[str, list[str]] = defaultdict(list)
    for p, c in graph.edges:
        child_of[p].append(c)
    tree_roots.sort(key=lambda r: (tuple(sorted(child_of[r])), r))
    x = 0.0
    for i, r in enumerate(tree_roots):
        place(r, x, 10.0 + (i // MAX_LEVEL_NODES) * ROW_H)
        x += subtree_width(r) + GAP_X
    if leaf_roots:
        leaf_y = max((pos[n][1] for n in pos), default=10.0) + ROW_H
        lx = 0.0
        for r in leaf_roots:
            pos[r] = (lx + width_of[r] / 2, leaf_y)
            lx += width_of[r] + GAP_X
    return pos


def _segment_hits_rect(bx, by, ex, ey, l, t, r, b):
    """True when the segment (bx,by)-(ex,ey) crosses the rect. This function tests points
    along the segment. It does not calculate the exact intersection."""
    for i in range(21):
        f = i / 20
        px = bx + (ex - bx) * f
        py = by + (ey - by) * f
        if l <= px <= r and t <= py <= b:
            return True
    return False


def _rect_entry(px, py, qx, qy, l, t, r, b):
    """The first point where the segment (px,py)-(qx,qy) enters the rect. The start must be
    outside the rect, and the end must be on the rect or inside it. The method is the entry
    parameter of the Liang-Barsky algorithm."""
    dx, dy = qx - px, qy - py
    tmin, tmax = 0.0, 1.0
    for p, q in ((-dx, px - l), (dx, r - px), (-dy, py - t), (dy, b - py)):
        if p == 0:
            continue
        t0 = q / p
        if p < 0:
            if t0 > tmin:
                tmin = t0
        elif t0 < tmax:
            tmax = t0
    if tmin > tmax:
        return None
    return (px + tmin * dx, py + tmin * dy)


def _shorten_to_box(pts, box, margin):
    """Pull the polyline's last point back from `box` so the arrowhead sits clear.

    ⚠ Move the tip from the ENTRY point along the OUTWARD NORMAL of the entry edge. Do not
    move it along the direction of the edge. A shallow diagonal that moves along its own
    direction keeps the arrow at the height of the box, and the node then covers half of the
    arrow. With a `margin` that is larger than the half-width of the arrow, the full
    triangle is outside the box. The tip is `margin` out along the normal, and the base is
    `margin + L·|n·u|` out."""
    x1, y1 = pts[-2]
    x2, y2 = pts[-1]
    entry = _rect_entry(x1, y1, x2, y2, *box)
    if entry is None:
        return pts
    l, t, r, b = box
    ex, ey = entry
    if abs(ey - t) < 1e-6:                      # entered the top edge
        nx, ny = 0.0, -1.0
    elif abs(ey - b) < 1e-6:                    # the bottom edge
        nx, ny = 0.0, 1.0
    elif abs(ex - l) < 1e-6:                    # the left edge
        nx, ny = -1.0, 0.0
    else:                                       # the right edge
        nx, ny = 1.0, 0.0
    return pts[:-1] + [(ex + nx * margin, ey + ny * margin)]


def _route_edge(start, end, boxes, rails, target):
    """A polyline from `start` to `end` that avoids `boxes` and `rails`. `boxes` are the
    node rects, and this function excludes the two endpoints. `rails` are the horizontal
    runs that the detours already use. ⚠ A new detour must not use an existing rail. Thus a
    parallel detour takes an offset, and the two do not overlap.

    The line is straight when it avoids everything. In any other case, the route is a U
    along the side of the band of boxes that the straight line crosses. The order of the
    attempts is: left, then right, then rail offsets up and down. This function moves the
    last point away from the child (`target`), thus the arrowhead is clear of the node. It
    returns the straight line when it finds no clear detour."""
    bx, by = start
    cx, cy = end

    def clear(pts):
        for i in range(len(pts) - 1):
            x1, y1 = pts[i]
            x2, y2 = pts[i + 1]
            for l, t, r, b in boxes:
                if _segment_hits_rect(x1, y1, x2, y2, l, t, r, b):
                    return False
        return True

    def rails_free(pts):
        for i in range(len(pts) - 1):
            x1, y1 = pts[i]
            x2, y2 = pts[i + 1]
            if y1 != y2:                 # only the horizontal runs matter
                continue
            for ry, rx1, rx2 in rails:
                if abs(y1 - ry) < 5 and min(x1, x2) < rx2 and max(x1, x2) > rx1:
                    return False
        return True

    def claim(pts):
        for i in range(len(pts) - 1):
            x1, y1 = pts[i]
            x2, y2 = pts[i + 1]
            if y1 != y2:
                continue
            rails.append((y1, min(x1, x2), max(x1, x2)))

    straight = [(bx, by), (cx, cy)]
    if clear(straight):
        return _shorten_to_box(straight, target, 8)
    hit = [box for box in boxes if _segment_hits_rect(bx, by, cx, cy, *box)]
    l = min(box[0] for box in hit)
    r = max(box[2] for box in hit)
    t = min(box[1] for box in hit)
    b = max(box[3] for box in hit)
    for sx in (l - 14, r + 14):
        for dy in (0, -16, 16, -32, 32):
            y_top, y_bot = t - 14 + dy, b + 14 + dy
            pts = [(bx, by), (bx, y_top), (sx, y_top), (sx, y_bot), (cx, y_bot), (cx, cy)]
            if clear(pts) and rails_free(pts):
                claim(pts)
                return _shorten_to_box(pts, target, 8)
    return _shorten_to_box(straight, target, 8)
