import copy
import struct

import pytest

from zzz_story.odin import Entry, Node, OdinError
from zzz_story.playback.movies import project_movie, timing
from zzz_story.playback.preview import View
from zzz_story.playback.voice import reading
from zzz_story.sources.video_tracks import movie_clips, movie_paths
from zzz_story.story.video import video_subtitles
from zzz_story.textmap import TextMap


def _label(value):
    data = value.encode()
    return struct.pack("<I", len(data)) + data + b"\0" * (-len(data) % 4)


def _header(value):
    return b"\0" * 12 + b"\1" + b"\0" * 15 + _label(value)


def _refs(*keys):
    return struct.pack("<I", len(keys)) + b"".join(struct.pack("<iq", 0, key) for key in keys)


def _group(name, parent, *children):
    return _header(name) + bytes(40) + struct.pack("<iq", 0, parent) + _refs(*children)


def _clip(track, target, start, curves):
    data = bytearray(92)
    struct.pack_into("<id", data, 0, 1, start)
    struct.pack_into("<iqd", data, 20, 0, target, 1.5)
    struct.pack_into("<iq", data, 48, 0, track)
    for count in curves:
        data.extend(struct.pack("<I", count) + bytes(12 + count * 28))
    return data + bytes(52) + _label("display name is not a key")


def _objects(channel="CH", parent=1):
    objects = {
        1: _header("Video_Timeline") + bytes(4) + _refs(2),
        2: _group(channel, parent, 3, 5, 7),
        3: _group("vo", 2) + _label("id") + struct.pack("<I", 1) + _clip(3, 4, 9, (0, 2)) + bytes(28),
        4: _header("WwiseAudioClip(Clone)")
        + _label("Play_voice")
        + bytes(4)
        + _label("CS_00_01_010")
        + _label("CS_00_01_020")
        + bytes(64),
        5: _group("subtitle", 2) + _label("id") + struct.pack("<I", 1) + _clip(5, 6, 1, (2, 2)) + bytes(8),
        6: _header("SubtitleClip") + _label("CS_00_01_030") + bytes(8),
        7: _group("lyric", 2) + _label("id") + struct.pack("<I", 1) + _clip(7, 8, 2, (0, 0)) + bytes(4),
        8: _header("EDDialogClip") + bytes(16) + _label("C270_EP060_030_Lyric") + bytes(4),
    }
    classes = {
        1: "TimelineAsset",
        2: "GroupTrack",
        3: "WwiseAudioTrack",
        4: "WwiseAudioClip",
        5: "SubtitleTrack",
        6: "SubtitleClip",
        7: "EDDialogTrack",
        8: "EDDialogClip",
    }
    return objects, classes


def test_movie_order_uses_chinese_track_timestamps_and_actual_subtitle_key():
    objects, classes = _objects()
    result = movie_clips(objects, classes, 1)
    assert [v["source_key"] for v in result] == ["CS_00_01_030", "C270_EP060_030_Lyric", "CS_00_01_020"]
    assert [v["seconds"] for v in result] == [1, 2, 9]
    assert result[-1]["voice"] == "Play_voice"
    for invalid in (_objects(channel="EN"), _objects(parent=4)):
        assert movie_clips(*invalid, 1) == []
    for key, value in (
        (3, objects[3] + b"x"),
        (4, objects[4][:-1]),
        (3, objects[3].replace(struct.pack("<iqd", 0, 4, 1.5), struct.pack("<iqd", 1, 4, 1.5))),
    ):
        assert len(movie_clips({**objects, key: value}, classes, 1)) == 2
    assert len(movie_clips(objects, {**classes, 4: "AnotherClip"}, 1)) == 2


def test_movie_dictionary_requires_real_key_and_female_override_without_filename_guess():
    base = "Assets/NapResources/CameraAnim/Audio/"
    value = Node(
        "MoleMole.TimelineData, Logic",
        10,
        [
            Entry("timelineResPath", base + "C00_EP00B_Timeline.playable"),
            Entry("timelineResPathFemale", base + "Different.playable"),
        ],
    )
    pair = Node(None, None, [Entry("$k", "movie"), Entry("$v", value)])
    pairs = [pair]
    entries = [Entry("timelineDatas", Node("dictionary", 0, [Entry(None, pairs)]))]
    assert not movie_paths(entries, {"movie_F"})
    assert movie_paths(entries, {"movie"})["movie"] == {
        "M": "CameraAnim/Audio/C00_EP00B_Timeline.playable",
        "F": "CameraAnim/Audio/Different.playable",
    }
    pairs.append(pair)
    with pytest.raises(OdinError):
        movie_paths(entries, {"movie"})


def test_one_shared_resource_two_tracks_and_route_specific_playback_order():
    cues = movie_clips(*_objects(), 1)
    sources = {
        entry["source_key"]: [
            {"family": "CS", "source_key": entry["source_key"], "text": entry["source_key"], "line_id": f"id{pos}"}
        ]
        for pos, entry in enumerate(cues)
    }
    item = {
        "id": "perform:85",
        "assets": {"M": "Procedure/v.usm", "F": "Procedure/v"},
        "lines": [],
        "kind": "Video",
    }
    proof = {
        "configs": {"v": {"paths": {"M": "a.playable", "F": "b.playable"}, "cab": "cfg", "object": 33}},
        "tracks": {
            "a.playable": {"cab": "ca", "timeline": 1, "cues": cues},
            "b.playable": {"cab": "cb", "timeline": 1, "cues": [cues[-1], {**cues[0], "seconds": 10}]},
        },
    }
    files = {"ca": {"name": "a"}, "cb": {"name": "b"}, "cfg": {}}
    rows = {v[0]["line_id"]: v[0] for v in sources.values()}
    project_movie(item, proof, sources, files)
    assert [r["line_id"] for r in reading(item, rows, "M")] == ["id0", "id1", "id2"]
    assert [r["line_id"] for r in reading(item, rows, "F")] == ["id2", "id0"]
    assert timing(item, "F")[cues[0]["source_key"]] == [("F", 10)]
    broken = copy.deepcopy(proof)
    broken["tracks"]["a.playable"]["cues"][0]["seconds"] = float("nan")
    with pytest.raises(ValueError, match="字幕片段"):
        project_movie(item, broken, sources, files)
    broken = copy.deepcopy(proof)
    broken["tracks"]["b.playable"]["cues"] = []
    project_movie(item, broken, sources, files)
    assert not reading(item, rows, "F")
    view = View(type("Index", (), {"media": {item["id"]: item}})(), {}, "F", False, False, rows)
    assert "铃视角未找到" in view.dialogue(item["id"])[0]


def test_only_linked_csr_keys_are_added_to_the_supplement():
    text = TextMap({"Csr_C26_MR1_01": "片段一", "Csr_C26_MR1_02": "未引用"}, "CHS")
    assert video_subtitles([], text) == []
    (row,) = video_subtitles([], text, clips={"Csr_C26_MR1_01": {"16"}})
    assert row["chapter"] == "Chapter160"
    assert row["text"] == "片段一" and row["video"]["perform_ids"] == ["16"]
