"""Incomplete and unregistered scripts cannot add playback lines."""

from copy import deepcopy

import pytest

from zzz_story.playback.script_notes import (
    _alternate,
    _candidate,
    _document,
    _shape,
    _unregistered_rows,
    excerpt,
)


def _item():
    path = "Data/ScriptConfig/Perform/Data/Chat/Chapter01/MainChat_Chapter01_0007.asset"
    return dict(
        id="perform:7",
        registry_only=True,
        kind="Chat",
        assets=dict(M=path, F=path),
        scenes=[dict(chapter="Chapter01", family="MainChat", scene="0007")],
        lines=["published"],
        dialogue={path: {}},
    )


def _script(sections):
    return dict(block=1, cab="cab", object=-7, sha256="e" * 64, sections=sections)


def test_unregistered_asset_is_scoped_to_one_original_and_one_direction():
    item = _item()
    (path,) = _candidate(item)
    key = "MainChat_Chapter01_0007_02F"
    assert path.endswith("_0007F.asset")
    source = {"line_id": "draft", "source_key": key, "speaker": "店员", **item["scenes"][0]}
    script = _script([[{"say": [key]}]])
    event = dict(
        section=0,
        node=0,
        node_type="MainCityChatPlayStoryNode",
        text_field="dialogueKey",
        is_option=False,
        is_narration=False,
    )
    script["occurrences"] = {key: [event]}
    original = deepcopy(item)
    note = _alternate(item, path, script, {key: [source]}, set())
    assert note["rows"] == {"F": [dict(line="draft", at=[0, 0], role="speech")]}
    assert original == item
    assert _unregistered_rows(item, script, {key: [source]}, set()) == note["rows"]["F"]
    assert not _alternate(item, path, script, {key: [source]}, {"draft"})
    assert not _alternate(item, path, script, {key: [source, source]}, set())
    for extra in (
        {"chapter": "Chapter02"},
        {"scene": "0017"},
        {"perform": {"assets": [path]}},
        {"selected_variant": "M"},
    ):
        assert not _alternate(item, path, script, {key: [{**source, **extra}]}, set())
    with pytest.raises(ValueError, match="conflicting_note_role"):
        _alternate(item, path, script, {key: [{**source, "speaker": None}]}, set())
    item["assets"]["F"] = path
    assert _candidate(item) is None


def test_unpublished_text_never_survives_a_note_and_unavailable_side_stays_empty():
    script = _script([[{"say": []}, {"say": ["制作说明（甲）"]}, {"say": ["k"]}, {"say": ["制作说明（乙）"]}]])
    doc = _document(script)
    assert "制作说明" not in str(doc) and doc["masked"] == [[0, 1], [0, 3]]
    path = _item()["assets"]["M"].replace("MainChat", "SideChat")
    assert _shape({"assets": {"M": path, "F": path}}, {path: doc}) == "literal"
    doc["masked"].pop()
    assert not _shape({"assets": {"M": path, "F": path}}, {path: doc})
    item = _item()
    item["assets"]["F"] = path.replace("SideChat", "MainChat")[:-6] + "F.asset"
    path = item["assets"]["M"]
    item.update(
        dialogue_gap="missing_text", script_note={"rows": {"M": [dict(role="narration", line="line", at=[0, 0])]}}
    )
    assert _shape(item, {path: _script([[{"say": ["k"]}]])}) == "missing_asset"
    assert not _shape(item, {path: _script([[{"jump": [0, 1]}, {"say": ["k"]}]])})
    assert not excerpt(item, {"line": {"text": "甲"}}, "F")
