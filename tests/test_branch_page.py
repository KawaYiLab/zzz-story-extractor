"""Check links in the season-one reading without loading a client snapshot."""

from scripts.branch_page import _object_checks, _parallel_links


def _link(key):
    return f"[目标 {key}](#objective-{key})"


def test_parallel_paths_use_this_routes_intermediate_steps_and_destination():
    diff = dict(steps=[1, 4], peer_steps=[101, 104], relation="intervening_steps",
                between=[3, 2], destination_previous=[2])
    note, = _parallel_links(diff, _link)
    assert note.endswith(f"{_link(3)} → {_link(2)}")
    diff.update(relation="separate_chains", between=[], destination_previous=[5])
    note, = _parallel_links(diff, _link)
    assert note.endswith(f"{_link(5)} → {_link(4)}") and "对方" not in note
    diff["destination_previous"] = []
    note, = _parallel_links(diff, _link)
    assert _link(4) in note and "→" not in note


def test_shared_objects_link_other_branch_owners_once_for_each_protagonist():
    objects = [dict(tag=tag, position="A", owners=[1, 2, 3, 4], outside_owners=[1, peer])
               for tag, peer in [(100, 3), (200, 2)]]
    candidate = dict(objects=objects, routes={"F": {"tag": 100}, "M": {"tag": 200}},
                     reason="shared_object", in_reading=[], other_context=[])
    task = dict(step=1, perform_candidates=[
        dict(candidate, media="perform:10"), dict(candidate, media="perform:11"),
        dict(candidate, media="perform:12", reason="other_scene_context", other_context=[7]),
    ])
    for side, peer in (("F", 3), ("M", 2)):
        first, second, other = _object_checks(side, task, _link)
        assert _link(peer) in first and _link(peer) not in second
        assert _link(1) not in first and _link(4) not in first
        assert _link(7) in other and _link(peer) not in other
        assert all("不据此安排播放" in line for line in (first, second, other))
