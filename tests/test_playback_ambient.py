"""Single-script timing and typed ongoing-group positions."""

from copy import deepcopy
from types import SimpleNamespace

import pytest

from zzz_story.odin import Entry, Node, OdinError
from zzz_story.playback.ambient import connect_bubbles, tip_routes, validate_bubble
from zzz_story.playback.preview import line_text
from zzz_story.playback.unplaced import fragments, unplaced_reading
from zzz_story.playback.voice import reading
from zzz_story.sources import dialogue_nodes
from zzz_story.sources.playback_tables import consecutive_tips


def _node(kind, **args):
    return Node("MoleMole.GalGame." + kind + ", Logic", None, [Entry(k, v) for k, v in args.items()])


def test_bubbles_are_sorted_by_display_time_preserving_original_node_positions(monkeypatch):
    opener = _node(
        "GalActionPlayNode",
        sectionIdx=0,
        subSectionIdx=0,
        actionList=Node(None, None, [Entry(None, [_node("GalBubbleAction")])]),
    )

    def cue(n, key, start, end):
        return _node("GalBubbleStoryNode", sectionIdx=0, subSectionIdx=n, Text=key, StartTime=start, EndTime=end)

    parts = [[opener, cue(1, "later", 3000, 6000), cue(2, "first", 0, 3000)]]
    monkeypatch.setattr(dialogue_nodes, "story_sections", lambda _: ("name", parts))
    cues = dialogue_nodes.bubble_nodes(b"")
    proof = {"cues": cues, "block": 3, "cab": "cab", "object": 7, "sha256": "f" * 64}
    token = "perform:7"
    item = {"kind": "Bubble", "lines": ["later", "first"], "assets": {"M": "a", "F": "a"}}
    rows = {}
    for n, (k, start, stop) in enumerate(cues, 1):
        occ = dict(
            asset="a",
            node=n,
            section=0,
            node_type="GalBubbleStoryNode",
            text_field="Text",
            is_option=False,
            start_time=start,
            end_time=stop,
        )
        rows[k] = dict(
            line_id=k, source_key=k, text=k, chapter="C", family="Chat", scene="7", perform={"occurrences": [occ]}
        )
    assert connect_bubbles([item], {"a": proof}, rows) == 1
    out = reading(item, rows, "F")
    assert [r["text"] for r in out] == ["first", "later"]
    assert [r["_bubble"]["node"] for r in out] == [2, 1]
    assert "0–3 秒" in "".join(line_text(out, side="F", detail=True))
    assert not any("_bubble" in r for r in rows.values())
    i = SimpleNamespace(media={token: item})
    chapters = fragments(i, list(rows.values()), set(rows))
    _, records, stats = unplaced_reading(i, "C", "章", chapters)
    assert stats["bubble"] == 2 and records[0]["timing"]["M"][0]["node"] == 2
    broken = deepcopy(item)
    broken["bubble"]["a"]["cues"][0][2] = 7000
    with pytest.raises(ValueError, match="bubble_time"):
        validate_bubble(broken, rows)
    assert not connect_bubbles([{**item, "lines": ["first"]}], {"a": proof}, rows)
    parts[0][1] = cue(1, "later", 2000, 4000)
    with pytest.raises(OdinError, match="overlapping"):
        dialogue_nodes.bubble_nodes(b"")
    parts[0].append(_node("GalActionPlayNode"))
    with pytest.raises(OdinError, match="unsupported"):
        dialogue_nodes.bubble_nodes(b"")


def test_ongoing_order_requires_complete_positions_and_exact_two_route_text():
    token = "ongoing:2"
    item = {"kind": "Ongoing", "source_keys": ["x", "y"], "lines": ["a", "b", "c"], "tip_positions": [1, 2]}
    rows = {
        k: dict(
            line_id=k, source_key=name, text=k, chapter="C", scene="2", family="Ongoing", selected_variant=side
        )
        for k, name, side in (("c", "y", "M"), ("b", "y", "F"), ("a", "x", None))
    }
    i = SimpleNamespace(media={token: item})
    assert tip_routes(item, rows) == {"F": ["a", "b"], "M": ["a", "c"]}
    chapters = fragments(i, list(rows.values()), set(rows))
    _, records, stats = unplaced_reading(i, "C", "章", chapters)
    assert stats["ongoing"] == 3 and records[0]["positions"] == [1, 2]
    assert records[0]["routes"] == {"F": ["a", "b"], "M": ["a", "c"]}
    assert consecutive_tips([3], ["y"])
    assert not consecutive_tips([1, 2], ["y", "y"])
    for invalid in ([0, 1], [True, 2], [2, 1], [1, 3], [1]):
        assert not tip_routes({**item, "tip_positions": invalid}, rows)
    assert not tip_routes(item, {"a": rows["a"], "b": rows["b"]})
    assert not tip_routes({**item, "lines": ["a", "b", "b", "c"]}, rows)
    assert not tip_routes({**item, "source_keys": ["y", "x"]}, rows)
    del item["tip_positions"]
    assert not fragments(i, list(rows.values()), set(rows))[0].media
