from zzz_story.playback.targets import LineIndex
from zzz_story.sources.playback_tables import GameplayTables, Performance
from zzz_story.sources.tables import Perform
from zzz_story.story.routes import route_pairs, select_route
from zzz_story.story.supplements import _assign_supplement_ids
from zzz_story.story.video import video_subtitles
from zzz_story.textmap import TextMap


def test_video_sources_are_in_resource_order_and_project_only_real_pairs():
    text = TextMap(
        {
            "C330_EP060B_030": "男主读法",
            "C330_EP060G_030": "女主读法",
            "C330_EP060_010": "先出现",
            "C330_EP060B_020": "仅有一条",
            "C330_EP060_040_Lyric": "字幕",
            "C330_EP070_001": "没有对应配置",
            "C330_EP060_020_Comment": "格式不同",
            "C330_EP06_010": "相近编号",
            "C340_EP060_010": "另一章",
        },
        "CHS",
    )
    wise = "Procedure/C330_EP060B.usm"
    belle = "Procedure/C330_EP060G"
    rows = video_subtitles([Perform("55", "", "", wise, belle)], text)
    _assign_supplement_ids(rows)
    assert [r["line_no"] for r in rows] == [10, 20, 30, 30, 40]
    assert {r["chapter"] for r in rows} == {"Chapter240"}
    assert rows[-1]["video"]["lyric"]
    assert [p.evidence for p in route_pairs(rows)] == ["video_track"]
    assert [r["text"] for r in select_route(rows, "F")] == ["先出现", "仅有一条", "女主读法", "字幕"]
    assert [r["text"] for r in select_route(rows, "M")][2] == "男主读法"
    tables = GameplayTables(perform={55: Performance(5, wise, belle, "")})
    index = LineIndex.build([], rows)
    media = index.resolve("perform:55", tables, text)
    assert media["lines"] == [r["line_id"] for r in rows]
    assert media["binding"] == "video_resource"
    assert not media["scenes"]


def test_shared_movie_can_have_parallel_subtitle_tracks():
    text = TextMap({"C260_EP120B_010": "甲", "C260_EP120G_010": "乙"}, "CHS")
    same = "Procedure/C260_EP120.usm"
    rows = video_subtitles([Perform("9", "", "", same, same)], text)
    _assign_supplement_ids(rows)
    assert rows[0]["chapter"] == "Chapter160"
    assert [r["text"] for r in select_route(rows, "F")] == ["乙"]
    rows[1]["video"]["paired_key"] = None
    assert len(select_route(rows, "F")) == 2
    assert not video_subtitles([], text)
