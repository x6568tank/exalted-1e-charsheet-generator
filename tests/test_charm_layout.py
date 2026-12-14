"""Charm edge routing in scene coordinates, without creating a Qt application."""

from exalted_builder.qt.charm_layout import _route_edge, _segment_hits_rect


def test_straight_arrow_stops_clear_of_the_child():
    rails = []
    assert _route_edge((0, 0), (0, 200), [], rails, (-10, 190, 10, 210)) == [
        (0, 0), (0, 182)
    ]
    assert not rails


def test_two_detours_avoid_the_node_and_use_different_rails():
    obstacle = (-10, 80, 10, 120)
    rails = []
    for _ in range(2):
        path = _route_edge((0, 0), (0, 200), [obstacle], rails, (-10, 190, 10, 210))
        assert path[-1] == (0, 182)
        for start, end in zip(path, path[1:]):
            assert not _segment_hits_rect(*start, *end, *obstacle)
    assert len(rails) == 4
    assert len(set(rails)) == 4
