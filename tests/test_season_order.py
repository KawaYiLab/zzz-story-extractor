"""Seasons two and three merge task tracks with the replay catalogue."""

import json
import os
import re
from collections import Counter
from pathlib import Path
from types import SimpleNamespace

import pytest

from zzz_story.playback import season_order
from zzz_story.playback.season_book import for_side, quest_clue, reliable_clues
from zzz_story.playback.season_order import chapter_sequence, scene_links
from zzz_story.playback.season_outline import _list, chapter_outline


def _case(monkeypatch, tracks, episodes, calls, gates=None, parents=None):
    parents = parents or {}
    steps = {k: dict(parent=parents.get(k, 1), subquests=[]) for t in tracks for k in t}
    for eid, target in (gates or {}).items():
        term = dict(kind=3014, quest=target, state=3)
        steps[eid] = dict(completion=dict(logic="single", terms=[term]))
    index = SimpleNamespace(
        steps=steps,
        episodes={e: dict(name=str(e), entries=[dict(media=t) for t in tokens]) for e, tokens in episodes.items()},
    )

    def events(_, key):
        return [SimpleNamespace(role=role, calls=list(tokens)) for role, tokens in calls.get(key, ())]

    monkeypatch.setattr(season_order, "events", events)
    return index, SimpleNamespace(tracks=tracks, episodes=list(episodes))


def _flat(sequence):
    return [i.step if i.step is not None else "".join(e.media for e in i.entries) for i in sequence.items]


def test_uncalled_replays_stay_between_the_calls_around_them(monkeypatch):
    calls = {3: [("completion", "c")], 5: [("completion", "e")]}
    index, plan = _case(monkeypatch, [[1, 2, 3, 4, 5]], {90: "abcde"}, calls)
    sequence = chapter_sequence(index, plan)
    assert _flat(sequence) == [1, 2, "ab", 3, 4, "d", 5]
    opening = sequence.items[2]
    assert (opening.after, opening.before, opening.basis) == (1, 3, "replay_order")
    assert [e.media for e in sequence.items[3].entries] == ["c"]


def test_an_episode_ends_before_the_step_that_unlocks_it(monkeypatch):
    index, plan = _case(monkeypatch, [[1, 2, 3, 4]], {90: "ab", 91: "c"}, {}, {90: 11}, {1: 11, 2: 11, 3: 12, 4: 12})
    sequence = chapter_sequence(index, plan)
    assert _flat(sequence) == [1, 2, "ab", 3, 4, "c"]
    assert sequence.items[2].before == 2


def test_nearby_dialogue_does_not_fix_a_replay(monkeypatch):
    index, plan = _case(monkeypatch, [[1, 2]], {90: "a"}, {1: [("nearby", "a")]})
    assert chapter_sequence(index, plan).items[-1].basis == "replay_order"


def test_a_reused_performance_follows_the_catalogue(monkeypatch):
    calls = {1: [("completion", "c")], 2: [("completion", "a")], 3: [("completion", "b")], 4: [("completion", "c")]}
    index, plan = _case(monkeypatch, [[1, 2, 3, 4]], {90: "abc"}, calls)
    sequence = chapter_sequence(index, plan)
    assert sequence.elsewhere == {1: ["c"]}
    assert [[e.media for e in i.entries] for i in sequence.items] == [[], ["a"], ["b"], ["c"]]


def test_tracks_follow_their_replays_and_unknown_tracks_stay_apart(monkeypatch):
    calls = {1: [("completion", "b")], 5: [("completion", "a")]}
    index, plan = _case(monkeypatch, [[1, 2], [5, 6], [8]], {90: "ab"}, calls)
    sequence = chapter_sequence(index, plan)
    assert sequence.steps == [5, 6, 1, 2] and sequence.loose == [[8]]


def test_number_clues_need_known_calls_that_agree(monkeypatch):
    assert quest_clue("perform:814013002") == 41401
    assert quest_clue("perform:11400010") is None and quest_clue("ongoing:814013002") is None
    good = {n: [("completion", [f"perform:81401300{n}"])] for n in range(1, 7)}
    index, _ = _case(monkeypatch, [list(good)], {90: ""}, good, parents=dict.fromkeys(good, 41401))
    assert reliable_clues(index, list(good))
    index.steps[1]["parent"] = index.steps[2]["parent"] = 41402
    assert not reliable_clues(index, list(good))


def _book(side, rows, outlines, lines=()):
    media = {f"perform:{t}": dict(lines=[t] if t in lines else [], title=f"「{t}」") for t in "abcd"}
    steps = {1: dict(parent_name="委托甲"), 2: dict(parent_name="委托乙")}
    view = SimpleNamespace(side=side, lines={t: dict(speaker="安比") for t in lines}, title=lambda k: f"目标{k}",
                           note=lambda k: None)
    return SimpleNamespace(
        chapter="Chapter999", view=view, rows=rows, outlines={f"perform:{k}": v for k, v in outlines.items()},
        index=SimpleNamespace(media=media, steps=steps, episodes={1: dict(entries=[{}])}), where={f"perform:{t}": (1, 0) for t in "abc"},
        names={f"perform:{t}": t.upper() for t in "abc"}, story=[dict(chapter_label="测试章")],
    )


def _row(kind, step, *tokens, basis="script_call"):
    return dict(kind=kind, step=step, media=[f"perform:{t}" for t in tokens], basis=basis)


def test_outline_joins_both_routes_in_reading_order():
    own = _row("replay", None, "c", basis="replay_order") | dict(after=1, before=2)
    loose = _row("unplaced", None, "d", basis="none")
    female = _book("F", [_row("step", 1, "a"), own, _row("step", 2), loose], dict(a="铃出门。", d="去处不明。"), "c")
    male = _book("M", [_row("step", 1, "a"), own, _row("step", 2, "b"), loose], dict(a="哲出门。", b="独自回家。"), "c")
    text = "\n".join(chapter_outline(dict(F=female, M=male)))
    parts = ["### 委托甲", "目标1", "《A》：铃出门。", "对应的任务目标未确认", "《C》：（没有提纲）出场：安比",
             "### 委托乙", "目标2", "《B》（仅哲视角）：独自回家。", "### 先后未确认的场景", "《d》：去处不明。"]
    places = [text.index(p) for p in parts]
    assert places == sorted(places) and "哲出门" not in text and text.count("\n## ") == 0


def test_scene_dialogue_stays_beside_the_steps_it_belongs_to(monkeypatch):
    def event(*calls):
        return SimpleNamespace(calls=calls, conditional_calls=(), flow=dict(bubble_bindings=[]))

    def optional(_, keys, chapter, **limits):
        found = {1: [("source", "bus")], 2: [("source", "bus"), ("source", "late"), ("floor", "far")], 3: [("destination", "end")]}
        return [SimpleNamespace(source=s, token=t) for k in keys for s, t in found.get(k, ())]

    index = SimpleNamespace(steps={k: dict(subquests=[]) for k in (1, 2, 3)})
    monkeypatch.setattr(season_order, "optional_calls", optional)
    monkeypatch.setattr(season_order, "events", lambda _, key: [event("late")] if key == 3 else [event()])
    # A direct call keeps its own step, and sharing a floor is not enough.
    assert scene_links(index, [1, 2, 3], "Chapter999") == {"bus": [1, 2], "end": [3]}


def test_two_replay_runs_with_one_range_keep_their_order():
    span = dict(after=1, before=2)
    rows = [_row("replay", None, "b", basis="replay_order") | span, _row("replay", None, "a", basis="replay_order") | span]
    books = {s: _book(s, [dict(r) for r in rows], dict(a="后一段。", b="前一段。")) for s in "FM"}
    text = "\n".join(chapter_outline(books))
    assert text.index("前一段") < text.index("后一段")


def test_parts_of_one_scene_share_an_outline():
    book = _book("F", [], dict(a="同一段。", b="同一段。"))
    book.where.pop("perform:c")
    shown = dict(F={"perform:a", "perform:b", "perform:c"})
    assert _list(["perform:a", "perform:b", "perform:c"], dict(F=book), shown) == ["- 《A》（仅铃视角）《B》（仅铃视角）：同一段。"]


def test_cutscene_without_an_outline_quotes_its_subtitles():
    book = _book("F", [], {}, "a")
    book.view.lines["perform:a"] = book.view.lines["a"] = dict(text="她就是\n天使。")
    book.index.media["perform:a"].update(kind="Video", lines=["a"])
    assert _list(["perform:a"], dict(F=book), dict(F={"perform:a"})) == [
        "- 《A》（仅铃视角）：（没有提纲，以下为过场字幕原文，数据未标说话人）她就是 天使。"
    ]


def test_sided_text_is_split():
    text = "哲视角：哲来了。 / 铃视角：铃来了。"
    assert (for_side(text, "M"), for_side(text, "F"), for_side("都来了。", "M")) == ("哲来了。", "铃来了。", "都来了。")


@pytest.mark.parametrize("season", [2, 3])
def test_snapshot_reads_every_line_in_replay_order(tmp_path, season):
    bundle = os.environ.get("ZZZ_PLAYBACK_TEST_BUNDLE")
    if not bundle:
        pytest.skip("需要本地播放索引")
    from scripts.export_readings import SEASONS, export

    with pytest.raises(ValueError, match="空的读本目录"):
        (tmp_path / "used").mkdir()
        (tmp_path / "used/x").write_text("")
        export(Path(bundle), tmp_path / "used", season)
    target = tmp_path / "reading"
    stats = export(Path(bundle), target, season)
    chapters = SEASONS[season]
    assert [s[0] for s in stats] == list(chapters) and all(s[2]["missing"] == s[2]["unmet"] == 0 for s in stats)
    rows = [json.loads(line) for line in (target / "order.jsonl").read_text(encoding="utf8").splitlines()]
    outline = (target / f"season{season}-outline.md").read_text(encoding="utf8").split("\n## ")[1:]
    assert len(outline) == len(chapters) and all(len(v) < 20000 for v in outline)
    for number, chapter in enumerate(chapters):
        for side in "FM":
            part = [r for r in rows if (r["chapter"], r["route"]) == (chapter, side)]
            assert [r["position"] for r in part] == list(range(1, len(part) + 1))
            assert max(Counter(t for r in part for t in r["media"]).values()) == 1
            assert all(r["lines"] or r["media"] or r["kind"] in ("target", "guide") for r in part)
            page = (target / f"{chapter}-{side}.md").read_text(encoding="utf8")
            headings = [v for v in page.splitlines() if v.startswith("## ")]
            assert all(a != b for a, b in zip(headings, headings[1:]))
            rest = (target / f"{chapter}-other-{side}.md").read_text(encoding="utf8")
            headings = [v for v in rest.splitlines() if v.startswith("## ")]
            assert len(headings) == len(set(headings))
            # The server splits pages at these headings, so each carries the warning.
            sections = rest.split("\n## ")[1:]
            drafts = [v for v in sections if v.startswith("脚本没有引用的文本")]
            assert len(drafts) == 1 and "不能当作游戏里出现过的对白" in drafts[0].splitlines()[2]
            assert all(v.startswith("未定位 · ") and "不能按排列顺序" in v.splitlines()[2] for v in sections if v not in drafts)
            assert not re.search(r"\*\*继续任务\*\*\n+#{2,3} ", page)
            assert "<details>" not in page and "未定位的对白" not in page and "视角：" not in page
            if side == "F":
                # The outline lists the same scenes in the same order as the page.
                scenes = [v.split("》")[0].split("《")[1] for v in page.splitlines() if re.match(r"####? 《", v)]
                text = outline[number].split("### 先后未确认的场景")[0]
                listed = [n for v in text.splitlines() if v.startswith("- 《") for n in re.findall(r"《(.*?)》", v.split("：")[0])]
                assert [n for n in listed if n in scenes] == [n for n in scenes if n in listed]
                assert len(set(scenes) - set(listed)) == 0
    if season == 3:
        assert "《天使》" in outline[0] and "只告诉 了天使大人吗" in outline[0]
        text = outline[3]
        order = ["《身份与意图》", "《空岛危局》", "《光速暴露》", "《反攻开始》", "《陌路，往日，友人》", "《重逢的姐妹》"]
        assert [text.index(v) for v in order] == sorted(text.index(v) for v in order)
        return
    page = (target / "Chapter140-F.md").read_text(encoding="utf8")
    order = ["《入门》", "《怪啖屋的网友》", "## 隐约的异样", "《奇怪的身份》", "## 拨开迷雾", "《小镇的谜团》", "《意外的客人》"]
    places = [page.index(v) for v in order]
    assert places == sorted(places)
    assert "《与铃的故事》" in page and "《与哲的故事》" in (target / "Chapter140-M.md").read_text(encoding="utf8")
