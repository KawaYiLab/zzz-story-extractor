"""Stories outside the main chapters: where they open, and how their pages are ordered."""

import json
import os
import re
from collections import Counter
from pathlib import Path
from types import SimpleNamespace

import pytest

from zzz_story.playback import season_order
from zzz_story.playback import stories as stories_module
from zzz_story.playback.plan import Chapter
from zzz_story.playback.search_pages import search_pages
from zzz_story.playback.season_outline import _list
from zzz_story.playback.stories import (
    ACCESS,
    GROUPS,
    KINDS,
    RELEASES,
    Gate,
    Story,
    StoryIndex,
    released,
    unscripted,
)
from zzz_story.playback.story_book import (
    _sorted_quests,
    gate_text,
    outer_gates,
    position,
    scene_number,
    story_sequence,
)
from zzz_story.playback.story_table import (
    event_clips,
    loose_videos,
    other_table,
    timeline,
)


def _step(parent, *terms, logic="single", packs=()):
    rule = dict(logic=logic, terms=[dict(kind=3014, quest=q, state=3) for q in terms])
    return dict(parent=parent, subquests=[], activation=rule, resource_groups=list(packs), offset=0)


def _stories(steps, main=(100, 200, 300), tapes=(), names=None, media=None, rows=()):
    """Main quest N has one step N1 in resource pack N, and the pack carries the text of chapter N."""
    steps = {q * 10 + 1: _step(q, packs=[q]) for q in main} | steps
    for key, step in steps.items():
        step["chain"] = step.get("chain", key)
    media = {f"m{q}": dict(lines=[f"line{q}"]) for q in main} | (media or {})
    episodes = {q: dict(name=str(q), tape=dict(resource_groups=[q]), entries=[dict(media=f"m{q}")]) for q in main}
    index = SimpleNamespace(steps=steps, episodes=episodes, media=media, flows={})
    quests = {q: dict(name=n, kind=4) for q, n in (names or {}).items()}
    text = [dict(line_id=f"line{q}", chapter_label=f"第{q}章") for q in main]
    stories = StoryIndex(index, quests, list(rows), text)
    stories.access = dict(tapes=list(tapes), main_order=list(main))
    stories.tapes = {t["quest"]: t for t in tapes}
    stories.rank = {q: n for n, q in enumerate(main)}
    return stories


def test_a_story_opens_after_the_latest_main_quest_it_needs():
    names = {100: "开端", 200: "转折", 7001: "甲", 7002: "乙"}
    stories = _stories({70011: _step(7001, 1001, 2001, logic="all"), 70021: _step(7002, 70011)}, names=names)
    assert [stories.place(q).quest for q in (7001, 7002)] == [200, 200]
    story = Story("x", "side", "甲", ("side.x",), [7001, 7002])
    order, text = position(stories, story)
    assert order[:2] == (1, 1) and text == "完成主线《转折》（第200章）后开放。依据是任务的开启条件，只说明最早何时能玩到。"


def test_a_quest_between_the_main_line_and_the_story_is_named():
    names = {100: "开端", 8001: "垫场", 7001: "甲", 7002: "乙"}
    steps = {80011: _step(8001, 1001), 70011: _step(7001, 80011), 70021: _step(7002, 70011)}
    stories = _stories(steps, names=names)
    # the later part waits for the first one only, which says nothing about the start of the story
    story = Story("x", "side", "甲", ("side.x",), [7001, 7002], matched={7001})
    assert position(stories, story)[1].startswith("完成主线《开端》（第100章）后开放。另外还要先完成《垫场》。依据是")
    assert "支线《甲》（还要先完成《垫场》）" in "\n".join(timeline(stories, [(story,)]))
    assert "还要先完成" not in position(stories, Story("y", "side", "乙", (), [8001]))[1]
    # every chapter has an interlude of this name, so the bare name would say little
    stories = _stories(steps, names=names | {8001: "幕间余韵"})
    assert "另外还要先完成这一章的《幕间余韵》。" in position(stories, story)[1]


def test_an_interlude_belongs_to_the_chapter_it_closes():
    stories = _stories({2501: _step(250), 70011: _step(7001, 2501)}, main=(100, 200), names={250: "幕间"})
    stories.access["main_order"] = [100, 200, 250]
    stories.rank = {q: n for n, q in enumerate(stories.access["main_order"])}
    assert stories.place(7001).quest == 250 and stories.chapter(250) == "第200章"


def test_a_quest_joined_by_number_and_a_version_are_named_as_such():
    stories = _stories({70011: _step(7001, 1001), 70021: _step(7002, 1001)}, names={100: "开端"})
    story = Story("x", "event", "甲", ("activity.x",), [7001], matched={7001}, version="3.1")
    order, text = position(stories, story)
    assert order[0] == 0 and "比对出来" in text and "上线版本线索：3.1" in text and "不能当作剧情先后" in text
    # one quest that the scripts tie to the dialogue settles it
    story.quests, story.version = [7001, 7002], ""
    assert "比对出来" not in position(stories, story)[1] and "上线版本" not in position(stories, story)[1]


def test_stories_without_a_gate_follow_their_version():
    stories = _stories({})
    ranks = [position(stories, Story(k, "event", k, (), version=v))[0] for k, v in (("a", "2.3"), ("b", "3.1"), ("c", ""))]
    assert ranks == sorted(ranks) and all("未确认" in position(stories, Story("a", "event", "a", (), version=v))[1] for v in ("2.3", ""))


def test_a_numbered_event_lies_between_its_dated_neighbours():
    names = {6000100: "2.3火锅活动", 6000300: "收益 2.9M", 6000400: "3.0签到", 70050: "1.2签到", 70070: "1.4签到"}
    stories = _stories({}, names=names)
    items = [Story("a", "event", "a", (), [6000200]), Story("b", "event", "b", (), [6000500]), Story("c", "side", "c", (), [6000200]),
             Story("d", "side", "d", (), [2310101, 2340201]), Story("e", "event", "e", (), [70060])]
    stories._estimate(items)
    # numbers of five digits were filled in later, so their neighbours date nothing
    assert [s.between for s in items] == [("2.3", "3.0"), None, None, ("3.1", "3.4"), None]
    assert "约 2.3 到 3.0" in position(stories, items[0])[1] and "推测" in position(stories, items[0])[1]


def test_a_number_cannot_date_a_story_before_the_chapter_it_speaks_of():
    names = {6000100: "2.3火锅活动", 6000300: "3.0签到"}
    stories = _stories({}, names=names, rows=[dict(line_id="a1", chapter="activity.a", text="拓金日过去了")])
    stories.clues = {"a1": dict(chapter="第二季 间章 旧梦的安可曲", event="拓金日", quote="拓金日过去了")}
    stories.chapters = ["第二季 间章 旧梦的安可曲"]
    story = Story("a", "event", "a", ("activity.a",), [6000200])
    stories._estimate([story])
    assert story.between == ("2.6", "3.0")
    assert [released(c) for c in ("第一季 第四章", "第二季 尾音 新·艾利都日落时 下", "序章")] == ["1.2", "2.8", None]


def test_a_video_is_only_loose_when_no_reading_shows_any_of_it():
    rows = [dict(chapter="Chapter01", chapter_label="第一章", family="CS", scene=s, line_id=f"{s}-{n}", text=f"{s}{n % 3}") for s in ("甲", "乙") for n in range(4)]
    text = loose_videos([*rows, dict(chapter="Chapter01", chapter_label="第一章", family="CS", scene="丙", line_id="短", text="短")], {"乙-1"})
    assert text[0].startswith("## 第一章 · 视频字幕 甲") and text[4] == "甲0 / 甲1 / 甲2" and len(text) == 6


def test_recaps_and_event_clips_are_told_apart():
    def video(chapter, scene, label):
        return [dict(chapter=chapter, chapter_label=label, family="CS", scene=scene, line_id=f"{scene}-{n}", text=f"{scene}·{n}") for n in range(4)]

    rows = [*video("Chapter210", "C300_EP000", "第三季 第一章"), *video("Chapter220", "C310_EP100", "第三季 第二章")]
    text = "\n".join(loose_videos(rows, set()))
    assert "## 前情回顾：第二季 尾音 上、下（视频字幕 C300_EP000）" in text and "C310_EP100" not in text
    assert "- C310_EP100·0 / " in "\n".join(event_clips(rows, set(), ("activity.SummerTideTreasure",)))
    assert not event_clips(rows, set(), ("activity.HotPot",))


def test_what_the_text_says_is_a_lower_bound_of_its_own_kind():
    names = {100: "开端", 200: "转折", 300: "终局"}
    rows = [dict(line_id="x1", chapter="activity.X", text="转折结束后不久"), dict(line_id="y1", chapter="activity.Y", text="…")]
    stories = _stories({70021: _step(7002, 1001)}, names=names, rows=rows)
    stories.clues = {"x1": dict(chapter="第200章", event="转折", quote="转折结束后不久"),
                     "quest:70021": dict(chapter="第300章", event="终局", quote="终局")}
    told, silent, gated = (Story(k, "event", k, (f"activity.{k}",), q) for k, q in (("X", []), ("Y", []), ("Z", [7002])))
    places = {s.key: position(stories, s) for s in (told, silent, gated)}
    assert "不早于" in places["X"][1] and "「转折结束后不久」" in places["X"][1] and "未确认" not in places["X"][1]
    assert "未确认" in places["Y"][1] and places["Z"][0] < places["X"][0] < places["Y"][0]
    assert places["Z"][1].startswith("完成主线《开端》") and "终局" in places["Z"][1]
    stories.clues["y1"] = dict(chapter="第200章", event="转折", quote="…", ahead=True)
    order, text = position(stories, silent)
    assert "还没有发生，所以早于这件事" in text and "不早于" not in text and places["Z"][0] < order < places["X"][0]
    text = "\n".join(timeline(stories, [(told,), (silent,), (gated,)]))
    assert text.index("《转折》") < text.index("活动《X》") < text.index("《终局》") and "《Y》" not in text


def test_the_timeline_puts_stories_behind_the_commission_that_opens_them():
    names = {100: "开端", 200: "转折", 300: "转折"}
    stories = _stories({70011: _step(7001, 1001), 70021: _step(7002, 3001)}, names=names)
    stats = [(Story(k, "side", k, (), [q]),) for k, q in (("甲", 7001), ("乙", 7002), ("丙", 9))]
    text = "\n".join(timeline(stories, stats))
    first, second = text.index("《开端》\n  - 此后开放：支线《甲》"), text.index("支线《乙》")
    assert first < text.index("第300章") < second and "丙" not in text


def test_street_lines_are_listed_as_other_text():
    rows = [dict(chapter="side.street", chapter_label="代号", line_id="1", speaker="甲")]
    stories = _stories({}, rows=rows)
    stories.reviewed = [dict(key="side.street", kind="aside", title="街头闲聊", groups=["side.street"])]
    assert stories.stories() == []
    assert "| 街头闲聊 | side.street | 1 | 甲 |" in other_table(rows, asides=stories.asides)


def test_two_keys_that_windows_cannot_tell_apart_are_refused():
    rows = [dict(chapter=c, chapter_label=c, line_id=c) for c in ("side.Abc", "side.abc")]
    with pytest.raises(ValueError, match="大小写"):
        _stories({}, rows=rows).stories()


def test_alternatives_prove_only_the_earliest_of_them():
    stories = _stories({70011: _step(7001, 3001, 1001, logic="any"), 70021: _step(7002, 3001, 99991, logic="any")})
    assert stories.place(7001).quest == 100
    # One alternative leads nowhere, so nothing is proven.
    assert stories.place(7002) is None


def test_a_story_without_conditions_is_not_placed():
    stories = _stories({70011: _step(7001)})
    order, text = position(stories, Story("x", "event", "甲", ("activity.x",), [7001]))
    assert order[0] == 10**6 and text.startswith("与主线的先后未确认")


def test_quests_that_wait_for_each_other_do_not_loop():
    stories = _stories({70011: _step(7001, 70021), 70021: _step(7002, 70011)})
    assert stories.place(7001) is None and _sorted_quests(stories, [7001, 7002]) == [7001, 7002]


def test_quests_follow_their_conditions_and_not_their_numbers():
    stories = _stories({70011: _step(7001, 70031), 70021: _step(7002), 70031: _step(7003, 70021)})
    assert _sorted_quests(stories, [7001, 7002, 7003]) == [7002, 7003, 7001]


def test_gate_text_names_the_quest_a_player_sees():
    stories = _stories({70011: _step(7001)}, names={100: "开端", 7001: "甲"})
    assert gate_text(stories, [Gate(1001, 3), Gate(70011, 1)]) == "完成主线《开端》（第100章）、接取《甲》"
    assert gate_text(stories, [Gate(1001, 3, True), Gate(70011, 3, True)]) == "完成主线《开端》（第100章） 或 完成《甲》"
    assert gate_text(stories, [Gate(5, 3)]) == ""


def test_a_commission_does_not_wait_for_itself():
    names = {7001: "甲", 7002: "甲", 7003: "乙"}
    stories = _stories({70011: _step(7001), 70021: _step(7002, 70011), 70031: _step(7003, 70021)}, names=names)
    assert outer_gates(stories, 7002) == [] and outer_gates(stories, 7003) == [Gate(70021, 3)]


def test_recordings_stay_with_the_quest_that_unlocks_them(monkeypatch):
    """Nothing calls these recordings. Without the unlock table all of them would follow the first quest."""
    tapes = [dict(tape=9, quest=q, requires=[], episodes=[e]) for q, e in ((7001, 91), (7002, 92))]
    stories = _stories({70011: _step(7001), 70021: _step(7002, 70011)}, tapes=tapes)
    for eid, token in ((91, "a"), (92, "b")):
        stories.index.episodes[eid] = dict(name=str(eid), entries=[dict(media=token)])
    monkeypatch.setattr(season_order, "events", lambda *_: [])
    story = Story("x", "agent", "甲", ("companion.x",), [7001, 7002], tape=9)
    sequence = story_sequence(stories, story, Chapter([[70011], [70021]], [], [91, 92]))
    flat = [i.step or "".join(e.media for e in i.entries) for i in sequence.items]
    assert flat.index("a") < flat.index(70021) and sorted(map(str, flat)) == ["70011", "70021", "a", "b"]


def test_an_event_split_between_two_catalogues_is_one_story():
    rows = [dict(line_id=f"{g}{n}", chapter=g, chapter_label="支线 · 甲（X）") for g, k in (("activity.X", 1), ("side.X", 3))
            for n in range(k)]
    stories = _stories({}, rows=rows)
    listed = [s for s in stories.stories()]
    assert [(s.key, s.kind, s.title, s.groups) for s in listed] == [("X", "side", "甲", ("side.X", "activity.X"))]


def test_scene_numbers_compare_as_numbers():
    assert sorted(["10", "9", "2_11", "2_3"], key=scene_number) == ["2_3", "2_11", "9", "10"]


def test_only_a_scripted_scene_proves_that_a_line_is_unused():
    rows = [dict(chapter="x", family="GalGame", scene=s, line_id=k, perform=p)
            for s, k, p in (("1", "a", {"n": 1}), ("1", "b", None), ("2", "c", None))]
    assert unscripted([*rows, dict(chapter="x", family="CS", scene="1", line_id="d")]) == {"b"}


def test_one_replay_caption_is_shown_once():
    media = {t: dict(lines=[t], kind="GalGame") for t in "abc"}
    entries = [dict(media=t, description=d) for t, d in zip("abc", ("要分几步？", "要分几步？", "收工。"))]
    index = SimpleNamespace(media=media, episodes={1: dict(entries=entries)})
    view = SimpleNamespace(lines={t: dict(speaker=s, text="。") for t, s in zip("abc", ("安比", "妮可", "比利"))})
    book = SimpleNamespace(index=index, view=view, outlines={}, names=dict(a="甲", b="乙", c="丙"),
                           where={t: (1, n) for n, t in enumerate("abc")})
    assert _list("abc", dict(F=book, M=book), dict(F=set("abc"), M=set("abc"))) == [
        "- 《甲》：（没有提纲，回放说明）要分几步？　出场：安比",
        "- 《乙》：（同一段说明）出场：妮可",
        "- 《丙》：（没有提纲，回放说明）收工。　出场：比利",
    ]


def test_other_texts_are_listed_with_what_the_readings_leave_out():
    rows = [dict(chapter="hollow.A", chapter_label="空洞事件 · 甲", speaker="安比", line_id="1"),
            dict(chapter="side.B", chapter_label="支线 · 乙", line_id="2")]
    main = [dict(chapter="Chapter01", chapter_label="第一章", family="GalGame", scene="1", line_id=k, perform=p)
            for k, p in (("3", {"a": 1}), ("4", None), ("5", {"a": 1}))]
    text = other_table(rows, main, {"3"})
    assert "| 空洞事件 · 甲 | hollow.A | 1 | 安比 |" in text and "side.B" not in text
    assert "| 第一章 | Chapter01 | 1 | 1 | 0 |" in text
    # Without the readings nothing can be said about the main chapters.
    assert "Chapter01" not in other_table(rows, main)


def test_reviewed_files_are_consistent():
    access = json.loads(ACCESS.read_text(encoding="utf-8"))
    groups = json.loads(GROUPS.read_text(encoding="utf-8"))
    assert len(access["main_order"]) == len(set(access["main_order"]))
    assert len({g["key"].casefold() for g in groups}) == len(groups)
    assert max(Counter(n for g in groups for n in g["groups"]).values()) == 1
    tapes = {(t["tape"], t["quest"]) for t in access["tapes"]}
    for group in groups:
        assert group["kind"] in {*KINDS, "aside"} and group["title"]
        assert group.get("version", "1.0") in RELEASES
        # quests that only numbers and contents suggest are kept apart from the reviewed ones
        assert not (group.get("quests") and group.get("matched"))
        # The special episodes are opened by their quests, not by the table of agent tapes.
        if group["kind"] != "special" and (tape := group.get("tape")):
            assert {q for t, q in tapes if t == tape} == set(group["quests"])


# The conditions of the client, checked by hand against the unlock table.
PLACES = {
    "agent-no11": "第一章 幕间",
    "agent-koleda": "第三章 危楼夜寻踪",
    "agent-harumasa": "悠然插曲·金翅雀逃跑计划",
    "agent-jufufu": "余波暗涌",
    "tape-ordinary-day": "第二章 在空洞的中心呼唤…？",
}


def test_snapshot_places_and_orders_the_reviewed_stories(tmp_path):
    bundle = os.environ.get("ZZZ_PLAYBACK_TEST_BUNDLE")
    if not bundle:
        pytest.skip("需要本地播放索引")
    from scripts.export_stories import export

    with pytest.raises(ValueError, match="没有这些故事"):
        export(Path(bundle), tmp_path / "none", ("nobody",))
    target = tmp_path / "stories"
    # the last one only has talks without a place, which the corpus keeps out of the readings
    stats = [s for s in export(Path(bundle), target, (*PLACES, "141Market")) if s[0].key in PLACES]
    assert {s.key: place[1].split("《")[1].split("》")[0] for s, place, *_ in stats} == PLACES
    keys = [s.key for s, *_ in stats]
    table = (target / "stories.md").read_text(encoding="utf8")
    assert [table.index(f"（{k}）") for k in keys] == sorted(table.index(f"（{k}）") for k in keys)
    rows = [json.loads(line) for line in (target / "order.jsonl").read_text(encoding="utf8").splitlines()]
    for key in keys:
        for side in "FM":
            part = [r for r in rows if (r["chapter"], r["route"]) == (key, side)]
            assert [r["position"] for r in part] == list(range(1, len(part) + 1))
            page = (target / f"{key}-{side}.md").read_text(encoding="utf8")
            assert "<details>" not in page and "视角：" not in page.split("\n## ", 1)[1]
            # Sections are what the server returns, so each guess by number carries its warning.
            for section in page.split("\n## ")[1:]:
                assert not section.startswith("现场对话")
                if section.startswith("剧情场景"):
                    assert "没有查到触发它们的任务" in section.splitlines()[2]
        # the second page holds what has no order, and lines that the scripts never use
        other = target / f"{key}-other-F.md"
        apart = {r["basis"] for r in rows if (r["chapter"], r["route"]) == (key, "F")} & {"chat_number", "unscripted"}
        assert other.exists() == bool(apart)
        sections = other.read_text(encoding="utf8").split("\n## ")[1:] if apart else []
        unused = [v for v in sections if v.startswith("脚本没有引用的文本")]
        assert len(unused) == ("unscripted" in apart) and (len(sections) > len(unused)) == ("chat_number" in apart)
        assert all("不能当作" in v.splitlines()[2] for v in sections)
    pages = {p.name: p.read_text(encoding="utf8") for p in target.glob("*.md")}
    pointed = {k for n, t in pages.items() if n.startswith("outline-") for k in re.findall(r"分组 lore:playback/([^）]+)）", t)}
    assert pointed == set(keys) and {f"{k}.md" for k in pointed} <= set(search_pages(pages))
    koleda = (target / "agent-koleda-F.md").read_text(encoding="utf8")
    quests = ["## 上学威龙", "## 无罪恶徒", "## 月亮正面"]
    places = [koleda.index(q) for q in quests] + [len(koleda)]
    assert places == sorted(places)
    for quest, start, end in zip(quests, places, places[1:]):
        assert f"回放《{quest[3:]}》第 1 段" in koleda[start:end]


def test_snapshot_clues_and_matches_fit_the_texts():
    bundle = os.environ.get("ZZZ_PLAYBACK_TEST_BUNDLE")
    if not bundle:
        pytest.skip("需要本地播放索引")
    from zzz_story.playback.storage import ALL_FILES, read_playback
    from zzz_story.playback.story_book import for_side
    from zzz_story.reader import CorpusReader
    from zzz_story.story.index import QUEST_INDEX

    reader = CorpusReader(Path(bundle), "lore/" + QUEST_INDEX, "story.jsonl", "extra.jsonl", *("lore/" + p for p in ALL_FILES.values()))
    index = read_playback(reader.rows, reader.manifest["playback"], input_files=reader.manifest.get("files", {}))
    quests = {r["id"]: r for r in reader.rows("lore/" + QUEST_INDEX)}
    main, extra = list(reader.rows("story.jsonl")), list(reader.rows("extra.jsonl"))
    stories = StoryIndex(index, quests, extra, main)
    lines = {r["line_id"]: [r["text"], r.get("scene_intro")] for r in extra}
    lines.update((f"quest:{k}", [v.get("name"), v.get("target"), v.get("description")]) for k, v in quests.items())
    unused = unscripted(extra)

    def plain(text):
        return re.sub(r"\{M#[^}]*\}", "", re.sub(r"\{F#([^}]*)\}", r"\1", " ".join(for_side(text or "", "F").split())))

    assert stories.clues
    for key, clue in stories.clues.items():
        assert clue["chapter"] in stories.chapters and key not in unused
        assert any(clue["quote"] in plain(t) for t in lines[key]), key
    versions = list(RELEASES)
    for story in stories.stories():
        clue = stories.said(story)
        if clue and story.version and (version := released(clue["chapter"])):
            assert versions.index(version) <= versions.index(story.version), story.key
    scenes = {(r["chapter"], r["family"], r["scene"]) for r in [*main, *extra] if r["line_id"] not in unused}
    matched = [(m["group"], m["family"], m["scene"]) for m in stories.matches]
    assert len(set(matched)) == len(matched) and scenes.issuperset(matched)
    # a quest is all the checks allow, and it has to be one of the story the scene belongs to
    parents = {row["parent"] for row in index.steps.values()}
    owned = {g: set(s.quests) for s in stories.stories() for g in s.groups}
    assert all(set(m) == {"group", "family", "scene", "quest"} and m["quest"] in parents for m in stories.matches)
    assert all(m["quest"] in owned[m["group"]] for m in stories.matches if m["group"] in owned)


def test_snapshot_shows_matched_scenes_once_at_the_end_of_their_quest(tmp_path, monkeypatch):
    bundle = os.environ.get("ZZZ_PLAYBACK_TEST_BUNDLE")
    if not bundle:
        pytest.skip("需要本地播放索引")
    from scripts.export_stories import export

    key, group = "HSRTactics", "activity.HSRTactics"

    def run(folder, matches):
        path = tmp_path / f"{folder}.json"
        path.write_text(json.dumps(matches), encoding="utf-8")
        monkeypatch.setattr(stories_module, "MATCHES", path)
        stats = export(Path(bundle), tmp_path / folder, (key,))
        rows = [json.loads(v) for v in (tmp_path / folder / "order.jsonl").read_text(encoding="utf8").splitlines()]
        # the books keep the whole index in memory, so only the figures leave
        return stats[0][2], [m["scene"] for m in stats[0][3].unmet()], [r for r in rows if r["route"] == "F"]

    before, _, rows = run("before", [])
    # the first and the last quest of the route, and one that does not exist
    route = [r["quest"] for r in rows if r.get("step") and r["kind"] != "separate_step"]
    loose = [r for r in rows if r["basis"] == "chat_number" and len(r["lines"]) > 2][:3]
    matches = [dict(group=group, family="Chat", scene=r["scene"], quest=q) for r, q in zip(loose, [route[0], route[-1], 999])]
    scenes = [r["scene"] for r in rows if r["basis"] == "scene_number"]
    matches.append(dict(group=group, family="GalGame", scene=scenes[0], quest=route[0]))
    after, unmet, rows = run("after", matches)
    found = {r["scene"]: r for r in rows if r["basis"] == "quest_text"}
    assert {s: r["quest"] for s, r in found.items()} == {m["scene"]: m["quest"] for m in matches[:2]}
    assert unmet == [matches[2]["scene"]]
    count = Counter(k for r in rows for k in r["lines"])
    assert all(count[k] == 1 for r in loose for k in r["lines"])
    # nothing checked the story scenes, so a match leaves them in number order and only names the quest
    assert not any(r["basis"] == "quest_text" and r["scene"] in scenes for r in rows)
    assert [r["scene"] for r in rows if r["basis"] == "scene_number"] == scenes
    assert {r["scene"]: r["clue"] for r in rows if r.get("clue")} == {scenes[0]: route[0]}
    moved = sum(len(r["lines"]) for r in loose[:2])
    assert after["quest_text"] == moved and before["chat_number"] - after["chat_number"] == moved
    assert (before["total"], before["left"]) == (after["total"], after["left"])
    page = (tmp_path / "after" / f"{key}-F.md").read_text(encoding="utf8")
    assert page.count("的其他对白\n") == 2
    assert page.count("> 内容接近《") == 1
    for scene, row in found.items():
        # no linked step of the quest follows, or the scene would look as if it came before that
        assert not any(r["kind"] not in ("matched", "separate_step") and r.get("quest") == row["quest"] for r in rows[rows.index(row):]), scene
