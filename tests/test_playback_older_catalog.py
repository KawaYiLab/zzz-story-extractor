"""Protect early Chat and Bubble records from guesses based on numbers or text alone."""

from copy import deepcopy
from types import SimpleNamespace

import pytest

from zzz_story.playback.dialogue import (
    connect_dialogues,
    script_reading,
    validate_dialogue,
)
from zzz_story.playback.dialogue_graph import control_graph
from zzz_story.playback.evidence import Evidence
from zzz_story.playback.movies import connect_movies
from zzz_story.playback.older_catalog import (
    attach_speakers,
    catalog_chapter,
    check_speakers,
)
from zzz_story.playback.recovery import check_recovered
from zzz_story.playback.targets import LineIndex
from zzz_story.sources.playback_tables import GameplayTables, Performance
from zzz_story.speakers import SpeakerIndex, SpeakerInfo, SpeakerStats
from zzz_story.textmap import TextMap

BASE = "Data/ScriptConfig/Perform/Data/Chat/Chapter01/Chat_Chapter01_40"
WISE, BELLE = BASE + ".asset", BASE + "F.asset"


def _item():
    return dict(
        id="perform:9",
        kind="Chat",
        binding="perform_asset",
        registry_only=True,
        lines=["x"],
        legacy_lines=["x"],
        scenes=[],
        legacy_scenes=[dict(chapter="legacy.ChatChapter1", family="Chat", scene="40")],
        assets={"M": WISE, "F": BELLE},
    )


def test_old_binding_requires_compatible_source_and_both_exact_paths():
    item = _item()
    assert catalog_chapter(item) == "Chapter01"
    for bad in (
        {"lines": ["x", "y"]},
        {"scenes": [{"chapter": "Chapter01"}]},
        {"assets": {"M": WISE}},
        {"binding": "comic_marker"},
        {"legacy_scenes": [dict(chapter="side.Chapter1", family="Chat")]},
        {"legacy_scenes": [dict(chapter="legacy.ChatChapter1", family="Bubble")]},
        {"legacy_scenes": [dict(chapter="legacy.ChatChapter2", family="Chat")]},
        {"legacy_scenes": []},
    ):
        assert not catalog_chapter({**item, **bad})
    for path in (
        BELLE.replace("/Chapter01/", "/Chapter02/"),
        BELLE.replace("Chat_Chapter", "SideChat_Chapter"),
        BELLE.replace("Chapter01_40", "Chapter02_40"),
        BELLE.replace("Chapter01_40", "Chapter01_Test"),
        "",
    ):
        assert not catalog_chapter({**item, "assets": {"F": path, "M": WISE}})
    path = "Data/ScriptConfig/Perform/Data/Bubble/Chapter00/Bubble_Chapter000_Inlevel_0002.asset"
    assert (
        catalog_chapter(
            {
                **item,
                "kind": "Bubble",
                "assets": {"F": path, "M": path},
                "legacy_scenes": [dict(chapter="legacy.BubbleChapter000", family="Bubble")],
            }
        )
        == "Chapter00"
    )


def test_new_registry_needs_an_unclaimed_line_and_does_not_move_the_original():
    row = dict(
        line_id="x",
        chapter="legacy.ChatChapter1",
        family="Chat",
        scene="40",
        source_key="hello",
        domain="legacy",
        order=1,
        perform={"assets": [WISE, BELLE]},
    )
    tables = GameplayTables(perform={9: Performance(3, WISE, BELLE, ""), 10: Performance(3, WISE, BELLE, "")})
    lines = LineIndex.build([], [], [row])
    assert not lines.resolve_media(set(), tables, TextMap({}, "CHS"), [])
    records = lines.resolve_media(set(), tables, TextMap({}, "CHS"), [], legacy_catalog=True)
    assert set(records) == {"perform:9", "perform:10"}
    assert all(
        m["catalog_chapter"] == "Chapter01" and m["registry_only"] and not m["scenes"] for m in records.values()
    )
    anchored = lines.resolve_media({"perform:9"}, tables, TextMap({}, "CHS"), [], legacy_catalog=True)
    assert list(anchored) == ["perform:9"] and "catalog_chapter" not in anchored["perform:9"]
    assert row["domain"] == "legacy" and row["chapter"] == "legacy.ChatChapter1"


def test_movie_subtitle_cleanup_does_not_delete_supplementary_encounters(monkeypatch):
    monkeypatch.setattr("zzz_story.playback.movies.scan_movies", lambda *args: ({}, {}, {}))
    classic = {**_item(), "catalog_chapter": "Chapter01"}
    index = SimpleNamespace(
        media={
            "extra": classic,
            "shared": dict(kind="Timeline", registry_only=True, lines=["s"]),
            "called": dict(kind="Timeline", lines=["s"]),
            "other": dict(kind="Timeline", registry_only=True, lines=["unplaced"]),
        },
        diagnostics={},
    )
    story = [dict(line_id=k, source_key=k, family="Chat") for k in ("s", "unplaced")]
    connect_movies(index, None, TextMap({}, "CHS"), story, [])
    assert set(index.media) == {"extra", "called", "other"}
    assert index.media["extra"] == classic


def _shared_line():
    item = _item()
    item["catalog_chapter"] = "Chapter01"
    item["dialogue"] = {p: {"sections": [[{"say": ["key"]}]]} for p in (WISE, BELLE)}
    entries = [
        dict(
            asset=path,
            section=0,
            node=0,
            node_type="MainCityChatPlayStoryNode",
            is_option=False,
            is_narration=False,
            hide_name=False,
            avatar=name,
        )
        for path, name in ((WISE, "one"), (BELLE, "two"))
    ]
    row = dict(
        line_id="x",
        source_key="key",
        speaker_gap_reason="conflicting_display_names",
        perform={"occurrences": entries},
    )
    return item, {"x": row}, {"one": "铃", "two": "哲"}


def test_resolve_the_shared_original_for_each_displayed_route_only():
    item, rows, names = _shared_line()
    prior = deepcopy(rows)
    attach_speakers(item, rows, names)
    check_speakers(item, rows)
    assert script_reading(item, rows, "F")[0]["speaker"] == "哲"
    assert script_reading(item, rows, "M")[0]["speaker"] == "铃"
    assert rows == prior
    item["catalog_speakers"]["x"]["F"]["at"] = [1, 0]
    with pytest.raises(ValueError, match="显示名"):
        check_speakers(item, rows)


@pytest.mark.parametrize(
    "change", ("source", "hidden", "option", "narration", "ambiguous", "no_name", "unrelated")
)
def test_uncertain_display_name_stays_unresolved(change):
    item, rows, names = _shared_line()
    occurrences = rows["x"]["perform"]["occurrences"]
    if change == "source":
        rows["x"]["speaker"] = "甲"
    elif change == "ambiguous":
        occurrences.append(deepcopy(occurrences[0]))
    elif change == "no_name":
        del names["two"]
    elif change == "unrelated":
        del item["catalog_chapter"]
    else:
        occurrences[1][{"hidden": "hide_name", "option": "is_option", "narration": "is_narration"}[change]] = True
    attach_speakers(item, rows, names)
    assert "catalog_speakers" not in item


def test_option_at_the_end_has_no_successor_and_cannot_wrap_to_another_section():
    groups = [[{"options": [["a", [1, 0]], ["b", [1, 1]]]}], [{"say": ["c"]}], [{"say": ["d"]}]]
    nodes, links = control_graph(groups, "M")
    boundary = links[0, 0][1]
    assert "段末" in nodes[boundary]["boundary"] and links[boundary] == []
    groups[0][0]["options"][1][1] = [1, 2]
    with pytest.raises(ValueError, match="unknown_target"):
        control_graph(groups, "M")


@pytest.mark.parametrize("change", ["ok", "other_key", "moved", "shared", "name", "no_text", "wrong_side"])
def test_legacy_variant_requires_matching_spoken_nodes_and_its_own_text(monkeypatch, change):
    stem = "Data/ScriptConfig/Perform/Data/GalGame/Chapter00/GalGame_Chapter00_14"
    assets = {"M": stem + ".asset", "F": stem + "F.asset"}
    key = "Galgame_Chapter0_11_04"
    new_key = (key if change != "other_key" else key + "x") + "_F"
    proof, links = {}, {}
    for side, path in assets.items():
        nodes = [{}] if side == "F" and change == "moved" else []
        hit = dict(
            asset=path,
            section=0,
            node=len(nodes),
            node_type="GalPlayStoryNode",
            text_field="avatar" if change == "name" and side == "F" else "dialogueKey",
            is_option=False,
            is_narration=False,
        )
        nodes.append({"say": [key if side == "M" else new_key]})
        proof[path] = dict(block=1, object=8, cab="test", sha256="a" * 64, sections=[nodes])
        links[side] = dict(assets=[path], occurrences=[hit], sides=[side], is_option=False, is_narration=False)
    row = dict(
        line_id="EX_" + key,
        source_key=key,
        text="原对话",
        selected_variant="M" if change != "wrong_side" else None,
        chapter="legacy.GalgameChapter0",
        family="GalGame",
        scene="11",
        perform=links["M"],
    )
    item = dict(
        id="perform:9",
        kind="GalGame",
        binding="perform_asset",
        registry_only=True,
        lines=[row["line_id"]],
        legacy_lines=[row["line_id"]],
        scenes=[],
        assets=assets,
        legacy_scenes=[dict(chapter=row["chapter"], family="GalGame", scene="11")],
        catalog_chapter="Chapter00",
    )
    info = SpeakerInfo(None, None, 0.0, "perform", perform=links["F"])
    speakers = SpeakerIndex({new_key: info}, SpeakerStats())
    text = TextMap({new_key: "另一视角"} if change != "no_text" else {}, "CHS")
    index = Evidence({}, {}, {item["id"]: item}, {}, {}, {})
    if change == "shared":
        index.media["perform:10"] = {**item, "id": "perform:10"}
    monkeypatch.setattr("zzz_story.playback.dialogue.scan_dialogues", lambda *args: (proof, {}))
    extra = [deepcopy(row)]
    connect_dialogues(index, None, [], extra, speakers=speakers, text=text)
    assert extra[0] == row
    if change != "ok":
        assert extra == [row] and "dialogue" not in item and "recovered" not in item
        return
    assert len(extra) == 2 and extra[1]["order"] == 2
    assert catalog_chapter(item) == "Chapter00"
    scene = item["legacy_scenes"][-1]
    assert scene["chapter"] == "legacy.Perform"
    assert not catalog_chapter({**item, "legacy_scenes": [scene]})
    assert not catalog_chapter({**item, "id": "perform:999"})
    check_recovered(index.media, index.diagnostics, extra)
    rows = {r["line_id"]: r for r in extra}
    assert [r["text"] for r in script_reading(item, rows, "F")] == ["另一视角"]
    assert [r["text"] for r in script_reading(item, rows, "M")] == ["原对话"]
    extra[0]["perform"]["occurrences"][0]["text_field"] = "avatar"
    with pytest.raises(ValueError, match="invalid_catalog_variant"):
        validate_dialogue(item, rows)
