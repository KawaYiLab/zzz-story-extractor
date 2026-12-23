import struct

from zzz_story.playback.voice import reading, voice_routes
from zzz_story.sources.voice_tracks import timeline_voices


def _string(value):
    data = value.encode()
    return struct.pack("<I", len(data)) + data + b"\0" * (-len(data) % 4)


def test_linked_wwise_clips_require_local_backlinks_and_valid_clip_layout():
    header = b"\0" * 12 + b"\x01" + b"\0" * 15
    timeline = header + _string("TL_C33_11_Timeline") + struct.pack("<IIiq", 0, 1, 0, 8)
    track = (
        header + _string("Wwise Audio Track") + b"\0" * 40 + struct.pack("<iqI", 0, 7, 0) + _string("identifier")
    )
    version = struct.pack("<IIddiq", 1, 1, 0.75, 0.0, 0, 9).ljust(328, b"\0")
    voice = (
        header
        + _string("WwiseAudioClip(Clone)")
        + _string("Timeline_TL_C33_11_StudentBelle_001")
        + b"\0" * 8
        + _string("TL_C33_11_010")
        + b"\0" * 44
        + struct.pack("<II", 1, 0)
    )
    records = {7: timeline, 8: track + version, 9: voice}
    (result,) = timeline_voices(records, {"TL_C33_11"})
    assert (result["source_key"], result["track"], result["clip"]) == ("TL_C33_11_010", 8, 9)
    assert result["seconds"] == 0.75 and result["flags"] == [1, 0]
    assert not timeline_voices(records, {"TL_C33_110"})
    assert not timeline_voices({**records, 10: timeline, 7: b""}, {"TL_C33_11"})
    assert not timeline_voices({**records, 8: track + version[:-1]}, {"TL_C33_11"})


def test_identical_but_separately_timed_lines_require_complementary_flags():
    rows = {key: {"line_id": key, "source_key": key, "text": "相同的台词"} for key in ("a", "b", "extra")}
    clips = [
        {"resource": "common", "source_key": "a", "voice": "TL_StudentWise_001", "flags": [0, 1], "seconds": 0.5},
        {"resource": "common", "source_key": "b", "voice": "TL_StudentBelle_001", "flags": [1, 0], "seconds": 1.1},
    ]
    item = {"kind": "Timeline", "lines": list(rows), "voice_clips": clips}
    item["line_routes"] = voice_routes(item, rows)
    assert item["line_routes"] == {"a": "M", "b": "F"}
    assert [r["line_id"] for r in reading(item, rows, "F")] == ["b", "extra"]
    assert len(reading(item, rows, None)) == 3
    clips[0]["flags"] = [0, 0]
    assert not voice_routes(item, rows)


def test_chatplus_sides_use_both_real_resources_and_preserve_the_unbound():
    rows = {
        key: {"line_id": key, "source_key": key, "timeline": {"timelines": names}}
        for key, names in (("a", ["W"]), ("b", ["B"]), ("c", ["W", "B"]), ("d", []))
    }
    item = {"kind": "ChatPlus", "lines": list(rows), "assets": {"M": "W", "F": "B"}}
    assert voice_routes(item, rows) == {"a": "M", "b": "F"}
    item["assets"]["M"] = "B"
    assert not voice_routes(item, rows)
