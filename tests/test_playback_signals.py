import struct

import pytest

from zzz_story.playback.audit import Position, compare_positions
from zzz_story.playback.evidence import Evidence
from zzz_story.playback.signals import signal_links
from zzz_story.sources.timeline_events import timeline_signals


def _name(value):
    raw = value.encode()
    return struct.pack("<I", len(raw)) + raw + b"\0" * (-len(raw) % 4)


def _assets(time=7.033, parent=101, file=0):
    header = b"\0" * 12 + b"\1" + b"\0" * 15
    timeline = header + _name("TL_C33_13G_Timeline") + struct.pack("<iqi", 0, 102, 0)
    track = (
        (header + _name("Markers")).ljust(80, b"\0")
        + struct.pack("<iqi", 0, parent, 0)
        + _name("scene")
        + struct.pack("<IIiq", 0, 1, file, 103)
    )
    marker = (
        header + _name("Send Event To Graph Marker") + struct.pack("<d", time) + _name("TL_C33_13_2") + b"\0" * 12
    )
    return {101: timeline, 102: track, 103: marker}


def test_events_need_timeline_and_track_to_point_to_each_other():
    markers = timeline_signals(_assets(), {"TL_C33_13G"})
    assert markers == [
        {
            "resource": "TL_C33_13G",
            "event": "TL_C33_13_2",
            "seconds": 7.033,
            "timeline": 101,
            "track": 102,
            "marker": 103,
        }
    ]
    for payload in (_assets(file=5), _assets(parent=104), _assets(time=-1), _assets(time=float("nan"))):
        assert not timeline_signals(payload, {"TL_C33_13G"})
    assert not timeline_signals(_assets(), {"TL_C33_13"})
    corrupt = _assets()
    corrupt[103] = corrupt[103][:-1]
    assert not timeline_signals(corrupt, {"TL_C33_13G"})


def test_cross_event_order_needs_a_matching_marker_before_receiving_path():
    (marker,) = timeline_signals(_assets(), {"TL_C33_13G"})
    token = "timeline:TL_C33_13G"
    media = {token: {"kind": "Timeline", "signals": [marker], "resource": "TL_C33_13G"}}
    flow = {
        "id": "f",
        "nodes": [
            {"id": 1, "kind": "OnSuiteReady"},
            {"id": 2, "kind": "StartGal", "calls": ["perform:100"]},
            {"id": 3, "kind": "PlayParallelTimeLine", "calls": [token]},
            {"id": 4, "kind": "OnTimeline_Event", "inputs": {"ListenEvent": "TL_C33_13_2"}},
            {"id": 5, "kind": "StartGal", "calls": ["perform:80"]},
        ],
        "paths": [{"nodes": [1, 2, 3], "route": "F"}, {"nodes": [4, 5], "route": "F"}],
    }
    index = Evidence({}, {"f": flow}, {**media, "perform:100": {}, "perform:80": {}}, {}, {}, {})
    first, second = [Position(0, 5, "f", i, 0) for i in (0, 1)]
    assert compare_positions(index, [first], [second]) == "separate_events"
    flow["signal_links"] = signal_links(flow, index.media)
    assert compare_positions(index, [first], [second]) == "agrees"
    assert compare_positions(index, [second], [first]) == "conflict"
    assert compare_positions(index, [first], [Position(1, 5, "f", 1, 0)]) == "separate_events"
    assert compare_positions(index, [], [second]) == "missing"
    assert compare_positions(index, [first, Position(0, 9, "f", 0, 0)], [second]) == "ambiguous"
    flow["paths"][0]["route"] = "M"
    assert compare_positions(index, [first], [second]) == "separate_events"
    flow["nodes"][3]["inputs"]["ListenEvent"] = "another"
    assert not signal_links(flow, index.media)
    media[token]["resource"] = "wrong"
    with pytest.raises(ValueError, match="时间轴"):
        signal_links(flow, index.media)
