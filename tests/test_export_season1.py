"""Checks for the independent, route-preserving season-one export."""

import json
import os
import re
from copy import deepcopy
from pathlib import Path
from types import SimpleNamespace

import pytest

from scripts.city_choices import _opening
from scripts.epilogue_review import _branches, _linear, epilogue_review
from scripts.export_season1 import CHAPTERS, _guide, _statistics, export, main
from scripts.prologue_review import review_page
from scripts.reading_branches import _branch_task
from zzz_story.playback.preview import View, lookup_view
from zzz_story.playback.reading_links import (
    city_navigation,
    city_windows,
    scene_comparisons,
)
from zzz_story.playback.specials import _supplements, special_rows
from zzz_story.playback.unplaced import fragments, unplaced_reading
from zzz_story.playback.visit_chats import MEETING_LOG
from zzz_story.reader import CorpusReader


def test_replay_comparison_keeps_first_reference_across_scenes_and_counts_distinct_lines():
    story = [dict(line_id=key, chapter="Chapter050", family="GalGame", scene=scene)
             for scene in ("110", "120") for key in (scene, scene + "x")]
    parts = [dict(mode="source", lines=[key], part=i, routes={"M": [key]})
             for i, key in enumerate(("110x", "120x"))]
    entry = dict(kind="GalGame", entry=dict(media="p", name="真正的图谋"), episode=12210505,
                 position=0, routes={"M": ["110", "120"]})
    for a, b in (("120", "110"), ("110", "120")):
        index = SimpleNamespace(media={"p": dict(dialogue={}, lines=[a, b, a])})
        page, stats = scene_comparisons(index, "Chapter050", [entry], parts, story)
        assert f"/ {a}` | 《真正的图谋》 1 行" in page[-2]
        assert f"/ {b}` | 《真正的图谋》 1 行" in page[-1]
        assert stats == {"compare_scenes": 2, "compare_lines": 2}


def test_finale_separates_confirm_cancel_and_later_and_requires_both_routes():
    paths = [[dict(at=[1, 6], branch=0), dict(at=[2, 0], branch=0)]]
    waiting = [[dict(at=[1, 6], branch=0), dict(at=[2, 0], branch=1)], [dict(at=[1, 6], branch=1)]]
    yes, no = "选「我准备好了」 → 确认", "选「我准备好了」 → 取消 或 选「稍等一会」"
    events = [
        dict(kind="write", name="EnterMainQuest", at=[3, 0], value=1, when=yes, paths=paths),
        dict(kind="exit", transition=8070112, at=[3, 1], when=yes, otherwise=no, paths=paths),
        dict(kind="write", name="EnterMainQuest", at=[4, 0], value=0, when=no, paths=waiting),
    ]
    actions = [
        dict(media="perform:807013018", side=s, conditional=True, **deepcopy(e))
        for s in ("F", "M")
        for e in events
    ]
    assert _branches(actions, 807013018)
    assert not _branches(actions[:3], 807013018)
    for i, bad in [
        (1, dict(paths=waiting)),
        (2, dict(paths=waiting[:1])),
        (3, dict(value=True)),
        (4, dict(transition=8070108)),
        (5, dict(name="EnterHollowQuest")),
    ]:
        copy = deepcopy(actions)
        copy[i].update(bad)
        assert not _branches(copy, 807013018)
    assert epilogue_review("other", None, [], {}, {}, [], []) == ({}, [])


def test_finale_cannot_splice_nonreciprocal_tracks():
    base = dict(chapter="Chapter070", parent=7, chain=10)
    tasks = {
        10: dict(**base, offset=0, next=3, city_path=dict(next=[3])),
        3: dict(**base, offset=1, previous=10, city_path=dict(previous=[10])),
    }
    assert _linear(tasks, [10, 3], 7)
    tasks[3]["city_path"]["previous"].append(9)
    assert not _linear(tasks, [10, 3], 7)


def test_route_outside_task_records_keep_evidence_boundary():
    task = {
        "step": 10,
        "chapter": "Chapter01",
        "parent": 1,
        "parent_name": "任务",
        "title": "目标",
        "city_path": {"previous": [9], "next": [11]},
        "city_targets": [1002],
        "activation": {"terms": []},
        "completion": {"terms": [{"kind": 3014, "id": 1}]},
        "city_objective": {"objects": [{"tag": 1002, "name": "对象"}]},
    }
    index = SimpleNamespace(steps={10: task}, legacy={})
    row = _branch_task(index, {}, task, ())
    assert row["evidence_boundary"] == "task_configuration"
    assert "task_path_previous" in row["evidence"]
    contextual = {**task, "context_evidence": [{"kind": "scene"}]}
    row = _branch_task(index, {}, contextual, ())
    assert row["evidence_boundary"] == "task_and_scene"


def test_route_outside_task_preserves_city_script_order_and_state_boundary():
    task = {
        "step": 11,
        "chapter": "Chapter070",
        "parent": 7,
        "parent_name": "任务",
        "title": "目标",
        "city_path": {"previous": [], "next": []},
        "activation": {"terms": []},
        "completion": {"terms": [{"kind": 3311, "id": 2, "arguments": "hall_game_id:407024"}]},
        "city_scripts": [{
            "graph": 407024,
            "script": "Chapter070_4070206",
            "order": "linear",
            "precedes": [[38, 18]],
            "calls": [
                {"node": 38, "calls": ["ongoing:110701044"], "paths": [0, 1]},
                {"node": 18, "calls": ["ongoing:110701018"], "paths": [0]},
            ],
        }],
    }
    index = SimpleNamespace(steps={11: task}, legacy={})
    row = _branch_task(index, {}, task, ())
    assert row["city_script_order"][0]["precedes"] == [[38, 18]]
    assert row["city_script_order"][0]["calls"][0]["media"] == ["ongoing:110701044"]
    assert row["state_evidence"]["boundary"] == "condition_only"


def test_route_outside_task_keeps_journey_milestone_state_flow():
    task = {
        "step": 12,
        "chapter": "Chapter01",
        "parent": 1,
        "parent_name": "任务",
        "title": "委托",
        "city_path": {"previous": [], "next": []},
        "activation": {"terms": []},
        "completion": {"terms": []},
        "journey_milestones": [{
            "journey": 1020203,
            "mission": 10010201,
            "jump": {"scope": "step", "id": 12},
            "activation": {"quest": 12, "condition": 1, "state": 1},
            "completion": {"quest": 12, "condition": 2, "state": 3},
        }],
    }
    index = SimpleNamespace(steps={12: task}, legacy={})
    row = _branch_task(index, {}, task, ())
    assert "journey_milestone" in row["evidence"]
    assert row["journey_milestones"][0]["journey"] == 1020203


def test_route_outside_task_keeps_static_checkpoint_position():
    task = {
        "step": 13,
        "chapter": "Chapter01",
        "parent": 1,
        "parent_name": "任务",
        "title": "检查点",
        "city_path": {"previous": [], "next": []},
        "activation": {"terms": []},
        "completion": {"terms": []},
        "checkpoints": [{"id": 1004, "key": "Ps_Task_Name_1004", "position": 6, "total": 8}],
    }
    index = SimpleNamespace(steps={13: task}, legacy={})
    row = _branch_task(index, {}, task, ())
    assert "static_checkpoint" in row["evidence"]
    assert row["checkpoints"][0]["position"] == 6


def test_route_outside_checkpoint_neighbors_keep_static_delta():
    task_a = {
        "step": 13,
        "chapter": "Chapter01",
        "parent": 1,
        "parent_name": "任务",
        "title": "检查点一",
        "city_path": {"previous": [], "next": []},
        "activation": {"terms": []},
        "completion": {"terms": []},
        "checkpoints": [{"id": 1004, "key": "Ps_Task_Name_1004", "position": 1, "total": 8}],
    }
    task_b = {
        **task_a,
        "step": 14,
        "title": "检查点二",
        "checkpoints": [{"id": 1004, "key": "Ps_Task_Name_1004", "position": 3, "total": 8}],
    }
    index = SimpleNamespace(steps={13: task_a, 14: task_b}, legacy={})
    from scripts.reading_branches import _branch_task
    row = _branch_task(
        index,
        {},
        task_b,
        (),
        ({"direction": "previous", "step": 13, "chapter": "Chapter01", "position": 1, "delta": 2},),
    )
    assert row["checkpoint_neighbors"][0]["step"] == 13
    assert row["checkpoint_neighbors"][0]["delta"] == 2
    assert "checkpoint_order" in row["evidence"]


def test_choice_links_share_an_excerpt_only_if_the_two_openings_agree():
    item = {"media": "perform:1", "routes": {"M": ["k"], "F": ["k"]}}
    loc = ("Chapter00", "older", "older-1", item)
    index = SimpleNamespace(media={"perform:1": {}})
    routes = {s: {"k": {"text": "明天见"}} for s in ("F", "M")}
    assert _opening(index, loc, routes).count("明天见") == 1
    index.media["perform:1"]["catalog_speakers"] = {"k": {"F": {"name": "哲"}, "M": {"name": "铃"}}}
    label = _opening(index, loc, routes, ("M", "F"))
    assert label.split("<br>") == [
        "[铃](older-F.md#older-1)　**哲**　明天见",
        "[哲](older-M.md#older-1)　**铃**　明天见",
    ]
    assert _opening(index, loc, routes, ("M",)) == "仅哲视角　**铃**　明天见　[哲](older-M.md#older-1)"
    routes["M"]["k"]["text"] = "明天|再见"
    assert r"明天\|再见" in _opening(index, loc, routes)


def test_summary_deduplicates_evidence_and_does_not_bridge_battles_or_episodes():
    def entry(eid, pos, token, **fields):
        return {
            "episode": eid,
            "position": pos,
            "tape": 2,
            "kind": "Video" if token else "Battle",
            "entry": {"media": token},
            "routes": {"F": ["a"], "M": ["b"]},
            **fields,
        }

    rows = [
        entry(40, 0, "a", battle_link={"scope": "board"}, script_steps=[1]),
        entry(40, 1, None),
        entry(40, 2, "c", script_steps=[2], order_to_next={"status": "agrees"}),
        entry(40, 3, "d", between=[{"calls": [{"tokens": ["x", "y"]}]}]),
        entry(41, 0, "e"),
        entry(41, 1, None, kind="Unknown"),
    ]
    rows[-2]["routes"] = {"F": [], "M": []}
    stats = _statistics(rows)
    assert stats["media"] == 4 and stats["linked"] == 2 and stats["with_text"] == 3
    assert stats["pairs"] == stats["ordered"] == 1 and stats["interludes"] == 2
    assert stats["episodes"] == 2 and stats["tapes"] == 1
    assert stats["battles"] == stats["unknown"] == 1
    md = _guide("test", [("Chapter00", "序章", stats)])
    assert "[铃](Chapter00-F.md)" in md and "[哲](Chapter00-M.md)" in md
    assert "1 个战斗位置和 1 个未解析位置" in md


def test_export_does_not_overwrite_source_or_existing_work(tmp_path):
    source = tmp_path / "input"
    source.mkdir()
    target = tmp_path / "output"
    target.mkdir()
    marker = target / "README.md"
    marker.write_text("keep", encoding="utf8")
    for dest in (source, source / "nested", target):
        assert main([str(source), "--output", str(dest)]) == 1
    assert marker.read_text(encoding="utf8") == "keep"


def test_city_links_use_only_one_interval_shared_by_all_steps():
    first = {"episode": 1, "steps": [10, 11]}
    second = {"episode": 2, "steps": [12, 13]}
    chats = [{"media": "a", "sources": [{"step": 10}, {"step": 11}]}]
    assert city_windows(chats, [first, second]) == {"a": first}
    assert not city_windows(chats, [first, {**second, "steps": [11]}])
    for other in (12, 14):
        chats[0]["sources"][1]["step"] = other
        assert not city_windows(chats, [first, second])


def test_city_navigation_never_bridges_missing_or_nonadjacent_episodes():
    index = SimpleNamespace(episodes={e: {"name": str(e)} for e in (1, 2, 3)})
    view = View(index, {9: {"target": "回家"}}, "F", False, False, None, anchors=True)
    chats = [
        {"media": f"perform:{n}", "sources": [{"step": 9}], "progress_window": window}
        for n, window in enumerate(
            [
                None,
                {"previous": 0, "episode": 1},
                {"previous": 1, "episode": 3},
                {"previous": 2, "episode": 1},
                {"previous": 1, "episode": 2},
            ]
        )
    ]
    city_navigation(view, chats, [1, 2, 3])
    assert view.city_links == {2: ["[回家](#city-perform-4)"]}
    assert len(view.context_links[9]) == 5
    for n in range(4):
        assert view.city_backlinks[f"perform:{n}"] == "[查看任务](#step-9)"
    back = view.city_backlinks["perform:4"]
    assert back.index("#step-9") < back.index("#episode-1") < back.index("#episode-2")


def test_fragments_reject_incomplete_or_unverified_overlaps_and_preserve_holes():
    rows = [
        dict(line_id=k, source_key=k, text=k, chapter="C", family="Chat", scene="5")
        for k in ("a", "b", "c", "d", "e", "f")
    ]
    index = SimpleNamespace(
        media={
            "common": {"dialogue": {}, "lines": ["a", "c"]},
            "partial": {"dialogue": {}, "lines": ["b", "c"]},
            "shared": {"dialogue": {}, "lines": ["a", "d"]},
            "d": {"lines": ["d", "e"]},
        }
    )
    todo = set("acdef")
    parts = fragments(index, rows, todo)
    assert len(parts) == 2 and not any(part.media for part in parts)
    pages, data, stats = unplaced_reading(index, "C", "第一章", parts)
    assert stats == {"source": 5}
    assert [part["lines"] for part in data] == [["a"], list("cdef")]
    assert "原文目录" in pages["C-unplaced-F.md"]
    with pytest.raises(ValueError, match="不在本章"):
        fragments(index, rows, todo | {"z"})


def test_only_exact_two_route_resource_and_instruction_aliases_may_share_a_fragment():
    rows = [{"line_id": "line", "chapter": "A", "family": "Chat", "scene": "2"}]
    item = {
        "kind": "Chat",
        "assets": {"M": "wise", "F": "belle"},
        "dialogue": {"wise": {"sections": [[{"say": ["a"]}]]}, "belle": {"sections": [[{"say": ["b"]}]]}},
        "lines": ["line"],
    }
    index = SimpleNamespace(media={"second": deepcopy(item), "first": item})
    (part,) = fragments(index, rows, {"line"})
    assert part.media == "first" and part.aliases == ("second",)
    for field, other in (
        ("assets", {"M": "belle", "F": "wise"}),
        ("dialogue", {"wise": {}}),
        ("lines", ["line", "unknown"]),
        ("line_routes", {"line": "F"}),
    ):
        index.media["second"] = {**item, field: other}
        (part,) = fragments(index, rows, {"line"})
        assert not part.media


def test_overlapping_entry_points_keep_both_paths_and_count_shared_text_only_once():
    media, rows = {}, {}
    for path, keys in (("first", ["A", "B", "C"]), ("repeat", ["D", "C", "B"])):
        media[path] = {
            "kind": "Chat",
            "assets": {"F": path, "M": path},
            "dialogue": {
                path: {"sections": [[{"say": keys}]], "cab": "s", "block": 2, "object": 3, "sha256": "f" * 64}
            },
            "lines": keys,
        }
        for key in keys:
            row = rows.setdefault(
                key,
                dict(
                    line_id=key,
                    source_key=key,
                    chapter="A",
                    family="Chat",
                    scene="2",
                    text=key,
                    perform={"occurrences": []},
                ),
            )
            row["perform"]["occurrences"].append({"asset": path, "section": 0, "node": 0, "is_option": False})
    index = SimpleNamespace(media=media)
    parts = fragments(index, list(rows.values()), set(rows))
    pages, records, counts = unplaced_reading(index, "A", "章", parts)
    assert counts["dialogue"] == 4 and counts["shared_parts"] == 1
    assert records[0]["lines"] == ["A", "B", "C"]
    assert records[1]["lines"] == ["D"] and records[1]["shared"] == ["C", "B"]
    assert records[1]["routes"]["F"] == ["D", "C", "B"]
    assert "共用原文" in pages["A-unplaced-F.md"]
    index.steps = {}
    for item in media.values():
        item["registry_only"] = True
    lookup = SimpleNamespace(media={**media, "alias": deepcopy(media["first"])}, steps={})
    body = "\n".join(lookup_view(View(lookup, {}, "F", False, False, rows), list(lookup.media)))
    assert body.count("\nB\n") == body.count("\nC\n") == 2
    assert "脚本和原文均与" in body and "本入口的跳转另列" in body
    rows["B"]["perform"]["occurrences"].pop()
    parts = fragments(index, list(rows.values()), set(rows))
    assert [p.media for p in parts] == ["first", None] and parts[1].rows == [rows["D"]]


def test_missing_or_mismatched_extra_cannot_be_read_in_another_script():
    row = {"line_id": "first", "chapter": "A", "family": "Chat", "scene": "1"}
    script = {"lines": ["first", "extra"], "dialogue": {}, "recovered": {"extra": "digest"}}
    index = SimpleNamespace(media={"test": script})
    for additional in (None, {"extra": {"recovered_from": "other"}}):
        (part,) = fragments(index, [row], {"first"}, additional)
        assert part.media is None and not part.extra
    extra = {"extra": {"recovered_from": "test"}}
    (part,) = fragments(index, [row], {"first"}, extra)
    assert part.media == "test" and part.extra == (extra["extra"],)


def test_mixed_chapter_expansion_needs_the_actual_main_chat_and_each_node():
    path = "Data/ScriptConfig/Perform/Data/Chat/A/main.asset"
    script = {
        "kind": "Chat",
        "registry_only": True,
        "lines": ["x", "y"],
        "assets": {"M": path, "F": path},
        "scenes": [{"chapter": "A"}, {"chapter": "B"}],
        "dialogue": {
            path: {
                "sections": [[{"say": ["x"]}, {"say": ["y"]}]],
                "sha256": "c" * 64,
                "block": 5,
                "cab": "cab",
                "object": 4,
            }
        },
    }
    rows = [
        dict(
            line_id=k,
            source_key=k,
            text=k,
            chapter=chapter,
            family="Chat",
            scene="23",
            perform={"assets": [path], "occurrences": [dict(asset=path, section=0, node=n, is_option=False)]},
        )
        for n, (k, chapter) in enumerate([("x", "A"), ("y", "B")])
    ]
    index = SimpleNamespace(media={"t": script})

    def render(allowed):
        return fragments(index, rows[:1], {"x"}, {"y": rows[1]}, chapters=allowed)[0]

    assert not render({"A"}).media
    piece = render({"A", "B"})
    assert piece.media == "t" and piece.context == (rows[1],)
    _, records, stats = unplaced_reading(index, "A", "测试", [piece])
    assert records[0]["lines"] == ["x"] and records[0]["context"] == {"y": "B"}
    assert stats["dialogue"] == 1 and records[0]["routes"]["M"] == ["x", "y"]
    rows[1]["perform"]["occurrences"][0]["node"] = 0
    assert not render({"A", "B"}).media
    rows[1]["perform"]["occurrences"][0]["node"] = 1
    rows[1]["chapter"] = "A"
    assert not render({"A", "B"}).media
    rows[1]["domain"] = "legacy"
    assert render({"A", "B"}).media == "t"
    rows[1]["recovered_from"] = "different"
    assert not render({"A", "B"}).media


def test_unpaired_variants_remain_findable_but_cannot_be_read_as_two_successive_answers():
    rows = [
        dict(line_id=k, source_key=k, chapter="A", family="Chat", scene="1", text=k, selected_variant=k)
        for k in ("M", "F")
    ]
    i = SimpleNamespace(media={})
    pages, items, _ = unplaced_reading(i, "A", "章", fragments(i, rows, {"F", "M"}))
    assert items[0]["routes"] == {"M": ["M", "F"], "F": ["M", "F"]}
    assert "另存的哲视角候选" in pages["A-unplaced-F.md"]
    assert "另存的铃视角候选" in pages["A-unplaced-M.md"]
    assert not any("_alternate" in row for row in rows)


def test_prologue_notes_require_both_readings_and_reciprocal_task_links():
    a, b, c = 10020066, 10020076, 10020042
    steps = {
        a: dict(parent=1, city_targets=[10], city_path={"next": [c]}),
        b: dict(parent=1, city_targets=[10], city_path={"next": [c]}),
        c: dict(parent=1, city_path={"previous": [b, a]}),
    }
    token = "perform:3000066"
    index = SimpleNamespace(steps=steps, media={token: {"dialogue": True}})
    rows = {k: {"source_key": "MainChat_Chapter00_0066_" + k} for k in ("01", "14")}
    routes = {"F": list(rows), "M": list(rows)}
    part = dict(chapter="Chapter00", part=1, media=token, routes=routes)

    def page(version="3.4.0", parts=(part,)):
        return review_page(version, index, [], parts, rows, set(steps))

    assert "汇合到" in page() and "Chapter00-F.md#step-10020042" in page()
    assert not page("3.5.0") and not page(parts=[part, part])
    routes["F"].reverse()
    assert not page()
    routes["F"].reverse()
    steps[b]["city_targets"] = [11]
    assert not page()
    steps[b]["city_targets"] = [10]
    steps[c]["city_path"]["previous"] = [b]
    assert not page()
    steps[c]["city_path"]["previous"] = [a, b]
    steps[a]["city_path"]["next"] = [b, c]
    assert not page()


def test_special_catalog_separates_task_clues_from_unplaced_scripts_and_replays():
    lines = {
        key: {"line_id": key, "source_key": key, "text": text, "speaker": name}
        for key, text, name in (
            ("a", "影迷在这里。", "简"),
            ("b", "先回去吧。", "哲"),
            ("c", "我们回去吧！", "铃"),
        )
    }
    routes = {"F": {k: lines[k] for k in "ab"}, "M": {k: lines[k] for k in "ac"}}
    base = {"special_tape": 5, "kind": "Chat", "registry_only": True}
    media = {
        "perform:1": {**base, "lines": ["a"], "special_contact": {"step": 7}},
        "perform:2": {**base, "lines": ["b", "c"]},
        "perform:3": {**base, "lines": ["a"], "special_tape": 6},
        "perform:4": {"lines": ["a"], "kind": "Chat"},
    }
    book = SimpleNamespace(chapter="Tape5", plan=SimpleNamespace(episodes=[9], keys=lambda index: [7]))
    chats = [{"media": "perform:1", "sources": [{"step": 7, "actions": []}]}]
    index = SimpleNamespace(
        episodes={9: {"tape_id": 5}},
        media=media,
        legacy={},
        steps={7: {"city_clues": [{"media": "perform:1", "actions": []}]}},
    )
    first, second = records = list(special_rows(index, book, chats, routes))
    assert first["anchor"] == "city-perform-1" and first["sources"] == chats[0]["sources"]
    assert second["anchor"] == "special-perform-2" and not second["sources"]
    assert second["routes"] == {"F": ["b"], "M": ["c"]}
    for side, selected in routes.items():
        view = View(
            index, {7: {"target": "拜访影迷"}}, side, False, False, selected, anchors=True, chapter_scope=True
        )
        city_navigation(view, chats, book.plan.episodes)
        page = "\n".join(_supplements(view, book, chats, records))
        assert page.count("影迷在这里。") == 1 and "#step-7" in page
        assert "special-perform-1" not in page
        assert ("先回去吧。" in page) == (side == "F") and ("我们回去吧！" in page) == (side == "M")
    with pytest.raises(ValueError, match="主城线索不符"):
        list(special_rows(index, book, [], routes))
    with pytest.raises(ValueError, match="缺少原文"):
        list(special_rows(index, book, chats, {"F": routes["F"], "M": routes["F"]}))


def test_snapshot_export_routes_occurrences_and_readable_links(tmp_path):
    if not (path := os.environ.get("ZZZ_LEGACY_TEST_BUNDLE")):
        pytest.skip("设置 ZZZ_LEGACY_TEST_BUNDLE 可核查第一季完整导出")
    target = tmp_path / "output"
    export(Path(path), target)
    guide = (target / "README.md").read_text(encoding="utf8")
    links = re.findall(r"\]\(([^)]+)\)", guide)
    assert len(links) == len(set(links))
    assert {link for link in links if "#" not in link} == {f.name for f in target.iterdir()} - {"README.md"}
    samples = {link for link in links if "-F.md#" in link}
    with_special = (target / "special-city.jsonl").exists()
    assert len(samples) == (16 if with_special else 13) and "Chapter040-F.md#entry-12210405-2" in samples
    assert {"Chapter025-F.md#step-4025137", "Chapter060-F.md#step-4065203"} <= samples
    assert "Chapter03-F.md#step-4025206" in samples
    assert {link.replace("-F.md#", "-M.md#") for link in samples} == {link for link in links if "-M.md#" in link}
    diagnostics = CorpusReader(Path(path)).manifest["playback"]["diagnostics"]
    meta = diagnostics["legacy"]["locations"]
    with_travel = "travel" in meta
    with_visit = "gal_guests" in meta
    linked_lines = 8 * with_travel + 59 * with_visit
    assert ("city-choices.md#departures" in links) == with_travel
    assert (
        sum("#" in link for link in links)
        == 2 * len(samples) + 8 + ("city-choices.md#repairs" in links) + with_travel
    )
    assert all((target / name.split("#")[0]).stat().st_size > 0 for name in links)
    assert "《绳匠生意》" in guide and "安比短信" in guide
    trigger_edges = [
        json.loads(line) for line in (target / "city-trigger-edges.jsonl").read_text(encoding="utf8").splitlines()
    ]
    assert "city-trigger-edges.jsonl" in guide


    relations = {
        "task_target",
        "task_path",
        "scene_clue",
        "target_scene_match",
        "interaction_gate",
        "script_call",
        "script_order",
        "journey_activation",
        "journey_completion",
        "state_read",
        "level_checkpoint",
    }
    if diagnostics.get("city_objectives", {}).get("steps"):
        relations.update(("object_interaction", "photo_subject"))
    if diagnostics.get("epilogue_route", {}).get("steps"):
        relations.update(("review_scene", "object_visibility", "chat_write", "level_order"))
        assert len([e for e in trigger_edges if e["relation"] == "review_scene"]) == 36
        assert {e["confidence"] for e in trigger_edges if e["relation"] == "review_scene"} == {"context"}
        assert [(e["from"]["id"], e["to"]["id"]) for e in trigger_edges if e["relation"] == "level_order"] == [
            ("perform:807023008", "perform:807023009"), ("perform:807023008", "perform:10700280")
        ]
        assert all(e["from"]["id"] not in diagnostics["epilogue_route"]["steps"]
                   for e in trigger_edges if e["relation"] == "script_call")
    assert {edge["relation"] for edge in trigger_edges} == relations
    reads = [edge for edge in trigger_edges if edge["relation"] == "state_read"]
    access = diagnostics.get("season_access", {}).get("status") == "checked"
    mixed = diagnostics.get("season_access", {}).get("mixed_tasks")
    defaults = diagnostics.get("season_conditions", {}).get("defaults")
    object_reads = [e for e in reads if e["evidence"]["source"] == "MainCityDefaultObject"]
    times = diagnostics.get("season_conditions", {}).get("time_events")
    clock_reads = [e for e in reads if e["evidence"]["source"] == "TimeEvent"]
    assert len(clock_reads) == (19 if times else 0)
    assert all(e["to"]["kind"] == "time_event" and e["confidence"] == "config"
               and not e["evidence"]["trigger_verified"] for e in clock_reads)
    assert len(object_reads) == (9 if defaults else 0)
    assert len(reads) - len(object_reads) - len(clock_reads) == (
        92 + (44 if "season_conditions" in diagnostics else 0) + (63 if access else 0) + (13 if mixed else 0)
    )
    if defaults:
        assert {e["from"]["id"] for e in object_reads} == {10021111, 10021205, 10021207, 10021139, 10021141, 4030102}
        assert all(e["to"]["kind"] == "city_object" and not e["evidence"]["trigger_verified"] for e in object_reads)
        actions = [e for e in trigger_edges if e["evidence"].get("field") == "MainCityDefaultObject[7]"]
        assert len(actions) == 7
        assert any(e["from"]["id"] == 102302 and e["to"]["id"] == 15001108 for e in actions)
    if mixed:
        assert len(mixed) == 11
        task_reads = [e["evidence"] for e in reads if e["evidence"].get("mixed") and e["evidence"]["source"] == "step"]
        assert len(task_reads) == 13 and len({r["reader"] for r in task_reads}) == 9
        assert all(not r["trigger_verified"] and r["rule"]["logic"] == "mixed" for r in task_reads)
        assert [r["ordinal"] for r in task_reads if r["reader"] == 601040101] == [2, 5]
    moves = [e for e in trigger_edges if e["relation"] == "level_checkpoint"]
    assert len(moves) == 10
    assert all(e["from"]["kind"] == e["to"]["kind"] == "level_area" for e in moves)
    assert all(e["confidence"] == "script" and e["evidence"]["activation"]["write"] for e in moves)
    assert all(e["confidence"] == "config" and e["from"]["id"] == e["evidence"]["step"] for e in reads)
    assert all(e["to"]["kind"] != "media" for e in reads)
    if "rescue_city" in diagnostics:
        rescue_links = [e for e in trigger_edges if e["to"]["id"] in diagnostics["rescue_city"]["media"]]
        assert sum(e["relation"] == "target_scene_match" for e in rescue_links) == len(diagnostics["rescue_city"]["media"]) - 1
        assert {e["confidence"] for e in rescue_links} == {"context"}
        assert [e["relation"] for e in rescue_links if e["from"]["id"] == 10020258] == ["scene_clue"]
    for relation in ("journey_activation", "journey_completion"):
        edges = [edge for edge in trigger_edges if edge["relation"] == relation]
        endpoint = "to" if relation == "journey_activation" else "from"
        assert len(edges) == len({edge[endpoint]["id"] for edge in edges}) == 33
        assert all(edge["confidence"] == "config" for edge in edges)
    assert any(
        edge["from"] == {"kind": "media", "id": "ongoing:110701015"}
        and edge["to"] == {"kind": "media", "id": "ongoing:110701016"}
        and edge["relation"] == "script_order"
        for edge in trigger_edges
    )
    pages = {f.name: f.read_text(encoding="utf8") for f in target.glob("*.md")}
    review = pages["prologue-review.md"]
    assert review.count("### ") == 15 and "可选 · 再找乔普师傅" in review
    assert "可选 · 再找亚莎" in review and "汀曼大师" in review and "比利" in review
    assert "Chapter00-M.md#step-10020076" in review and "Chapter00-F.md#step-10020042" in review
    assert review.count("进度核对") == 3 and "《星徽骑士》收纳盒" in review
    assert "客户端触发关系" in review
    with (target / "prologue-review.jsonl").open(encoding="utf8") as source:
        prologue_rows = [json.loads(line) for line in source]
    assert len(prologue_rows) == 15
    assert all(r["chapter"] == "Chapter00" and r["context_only"] and not r["trigger_verified"] for r in prologue_rows)
    assert {r["media"] for r in prologue_rows} >= {"perform:3000004", "perform:3000050"}
    assert "prologue-review.md#cat-photo" in guide and "city-tasks.md#available-guides" in guide
    for side, sibling, message, thought, answer in (
        ("F", "哲", "铃，我在街角遇到猫了", "这个角度拍照不错", "拍好了？让我看看"),
        ("M", "铃", "哥哥，我发现了一只神秘生物", "还挺会找镜头", "拍好了吗？让我看看"),
    ):
        case = review.split(f'<a id="cat-{side}"></a>')[1].split("<a id=")[0]
        assert f"**{sibling}**　{message}" in case and f"**{sibling}**　{answer}" in case
        assert case.count("**可选回复 ") == 2 and "**选项**" not in case
        assert case.count("**选项 2**") == 1 and "**选项 3**" not in case
        assert f"**{sibling}**　别着急，我来想想办法" in case
        order = [
            message,
            "可选回复 2",
            "你也来摸摸它",
            "糟糕，身体离不开猫了",
            "别着急",
            "step-10020016",
            "step-10020054",
            thought,
            "step-10020038",
            answer,
        ]
        positions = [case.index(label) for label in order]
        assert positions == sorted(positions)
        assert "署名依据" not in case
        page = pages[f"Chapter00-{side}.md"]
        assert page.count("拍摄目标为小黑") == page.count("根据按键提示打开「相机」") == 1
        assert "LAYOUT_" not in page and answer not in page
    anchors = {name: re.findall(r'<a id="([^"]+)"></a>', body) for name, body in pages.items()}
    assert all(len(values) == len(set(values)) for values in anchors.values())
    for name, page in pages.items():
        prose = re.sub(r"\x60[^\x60]*\x60", "", page)
        for link in re.findall(r"(?<!\\)\]\(([^)]+)\)", prose):
            if link.startswith("https://"):
                if link == MEETING_LOG:
                    assert name.startswith(("Chapter03-", "season-branches-", "season-history-", "season-objectives"))
                    continue
                if name in {"season-history-F.md", "season-history-M.md"}:
                    assert link in {
                        f"https://www.gamersky.com/handbook/202407/1782865_{page}.shtml"
                        for page in (13, 19, 25, 26, 32, 51, 52)
                    }
                    continue
                if (
                    name == "prologue-review.md"
                    and link == "https://www.gamersky.com/handbook/202407/1782865_6.shtml"
                ):
                    continue
                if name in {"Chapter01-review-F.md", "Chapter01-review-M.md"}:
                    assert link in {
                        "https://zenless-zone-zero.fandom.com/wiki/Doubts_Arise#Dialogue",
                        "https://game8.jp/zenless/609169",
                    }
                    continue
                if name in {"Chapter070-visit-F.md", "Chapter070-visit-M.md"}:
                    assert link == "https://gamewith.jp/zenless/495095"
                    continue
                if name in {"Chapter070-route-F.md", "Chapter070-route-M.md"}:
                    from zzz_story.playback.epilogue_route import PLAY_LOG, SOURCES

                    assert link in {PLAY_LOG, *SOURCES.values()}
                    continue
                if name in {"Chapter070-review-F.md", "Chapter070-review-M.md"}:
                    assert link in {
                        "https://gamewith.jp/zenless/495095",
                        "https://www.backyrd.net/entry/20250424/1745499310",
                    }
                    continue
                sources = {
                    "city-choices.md": ("An_Uninvited_Guest_%28Chapter_1%29", "Hidden_Stories", "Problem_Child"),
                    "prologue-review.md": (
                        "Proxy_Business",
                        "Emergency",
                        "Reconnected",
                        "Prologue%3A_Intermission",
                    ),
                }
                assert link in {f"https://zenless-zone-zero.fandom.com/wiki/{s}#Dialogue" for s in sources[name]}
                continue
            filename, _, anchor = link.partition("#")
            assert (target / (filename or name)).is_file()
            if anchor:
                assert anchor in anchors[filename or name]
    with (target / "entries.jsonl").open(encoding="utf8") as source:
        entries = [json.loads(line) for line in source]
    assert len(entries) == len({(e["episode"], e["position"]) for e in entries}) == 362
    if diagnostics.get("epilogue_sequence", {}).get("windows"):
        _check_epilogue_order(target, entries, pages, diagnostics)
    if diagnostics.get("city_objectives", {}).get("steps"):
        _check_city_readings(target, entries, pages)
        _check_other_routes(target, pages, diagnostics)
        for chapter, sections, total, field_count in (
            ("Chapter00", 31, 184, 0),
            ("Chapter01", 25, 188, 5),
            ("Chapter02", 16, 160, 5),
        ):
            route = [
                json.loads(line)
                for line in (target / f"{chapter}-route.jsonl").read_text(encoding="utf8").splitlines()
            ]
            reading = [
                json.loads(line)
                for line in (target / f"{chapter}-reading.jsonl").read_text(encoding="utf8").splitlines()
            ]
            assert len(route) == sections and len(reading) == total + 2 * field_count
            _check_field_calls(route, reading, field_count)
            assert all(r["context_only"] and r["link"].startswith(f"{chapter}-route-") for r in reading)
            assert all(
                route[i]["position"] == i + 1
                for i in range(len(route))
            )
            assert all(
                sum(r["route"] == side and "level" not in r for r in reading) == total // 2
                for side in ("F", "M")
            )
        early = [
            json.loads(line)
            for line in (target / "Chapter01-reading.jsonl").read_text(encoding="utf8").splitlines()
        ]
        assert any(
            r.get("external_task", {}).get("step") == 10020138
            and r["external_task"]["chapter"] == "Chapter00"
            for r in early
        )
        assert any(r.get("joins_at") == 10020281 for r in [
            json.loads(line)
            for line in (target / "Chapter02-route.jsonl").read_text(encoding="utf8").splitlines()
        ])
    assert len({e["episode"] for e in entries}) == 92
    assert sum(e["kind"] == "GalGame" for e in entries) == 247
    assert sum(e["kind"] == "Comic" for e in entries) == 43
    assert sum(e["kind"] == "Video" for e in entries) == 64
    assert sum(e["kind"] == "Battle" for e in entries) == 7
    assert [e["entry"]["archive_id"] for e in entries if e["kind"] == "Unknown"] == [1221050705]
    assert "1221050705" in (target / "Chapter050-gaps.md").read_text(encoding="utf8")
    assert "7 个战斗位置和 1 个未解析位置" in guide
    assert sum(bool(e.get("battle_link") or e.get("script_steps")) for e in entries) == 183
    assert sum("level_cue" in e.get("battle_link", {}) for e in entries) == 56
    assert (
        sum(
            len(v["tokens"])
            for e in entries
            for g in e.get("between", [])
            for v in g["calls"]
            if v.get("triggers")
        )
        == 41
    )
    assert len({e["episode"] for e in entries if "unlock_interval" in e}) == 60
    calls = {(v["episode"], v["position"]): v for v in entries}
    for episode, child, event in [(12210404, 4040161, 5040402), (12210405, 4040162, 5040404)]:
        for pos in range(5):
            link = calls[episode, pos]["battle_link"]
            assert link["tasks"] == [child] and link["scope"] == "condition" and link["battles"] == [event]
    (search,) = calls[12210404, 1]["between"]
    assert search["ordered"] and [v["node"] for v in search["calls"]] == [52, 60, 67]
    assert all(v["triggers"][-1]["kind"] == "LDAddInteract" for v in search["calls"])
    (leaving,) = calls[12210405, 2]["between"]
    assert leaving["area"] == 504040405 and leaving["calls"][0]["tokens"] == ["perform:10400167"]
    switched = {
        (k, p): v["battle_link"]["level_cue"]
        for (k, p), v in calls.items()
        if v.get("battle_link", {}).get("level_cue", {}).get("transfer")
    }
    assert set(switched) == {(1012009, 0), (1012009, 1), (12210405, 2)}
    assert switched[1012009, 0] == switched[1012009, 1]
    assert switched[1012009, 0]["transfer"]["target"] == 504010804
    assert switched[12210405, 2]["transfer"]["target"] == 504040405
    assert switched[12210405, 2]["transfer"]["switch_type"] == 2
    assert switched[12210405, 2]["triggers"][-1]["kind"] == "LDAddInteract"
    for side in ("F", "M"):
        page = pages[f"Chapter040-{side}.md"]
        assert page.count("卡吕冬之子，果然来了") == 1 and "共用开场" in page
        assert page.count("数分钟后，弃车坟场附近") == 1
        assert "每处调查都需要单独交互" in page
        assert (
            page.index('id="entry-12210404-1"')
            < page.index("凌乱的痕迹")
            < page.index("之前来的方向")
            < page.index("撞倒了路障")
            < page.index('id="entry-12210404-2"')
        )
        assert (
            page.index('id="entry-12210405-2"')
            < page.index("数分钟后，弃车坟场附近")
            < page.index('id="entry-12210405-3"')
        )
        for step, episode in ((4040161, 12210404), (4040162, 12210405)):
            assert f"(#step-{step})" in page and f"(#episode-{episode})" in page

    def dataset(name):
        return [json.loads(line) for line in (target / name).read_text(encoding="utf8").splitlines()]

    pending = dataset("unplaced.jsonl")
    compared = [v["same_scene"] for v in pending if v.get("same_scene")]
    assert sum(len(v["unreferenced"]) for v in compared) == 463
    assert any(len(v["entries"]) == 2 for v in compared)
    assert (
        sum(len(v["unreferenced"]) for v in compared if v["entries"] == [{"episode": 12210505, "position": 1}])
        == 81
    )
    assert "《星见雅的去向》 16 行" in pages["Chapter050-gaps.md"]
    assert pages["Chapter01-gaps.md"].count("## 先后仍需核查的回放相邻条目") == 1
    lines = [k for v in pending for k in v["lines"]]
    assert len(lines) == len(set(lines)) == 8436 - linked_lines
    assert sum(len(v["lines"]) for v in pending if v["mode"] == "dialogue") == 6406 - linked_lines
    assert sum(len(v["lines"]) for v in pending if v["mode"] == "ongoing") == 66
    assert sum(len(v["lines"]) for v in pending if v["mode"] == "bubble") == 248
    assert sum(len(v["lines"]) for v in pending if v["mode"] == "source") == 1716
    tasks = dataset("city-tasks.jsonl")
    older = dataset("older.jsonl")
    assert len(older) == 242 and sum(len(r.get("aliases", ())) for r in older) == 1
    assert all(r["registry_only"] and not r.get("script_steps") for r in older)
    assert len({k for r in older for k in r["lines"]}) == 1220
    assert sum(v["mode"] == "source" for v in older) == 4
    assert sum(v["mode"] == "bubble" for v in older) == 104
    assert sum(v["mode"] == "dialogue" for v in older) == 134
    assert all(set(v["lines"]) == set(v["routes"]["F"] + v["routes"]["M"]) for v in older)
    assert len({k for v in older if v["mode"] != "source" for k in v["lines"]}) == 1210
    map_scene = next(v for v in older if v["media"] == "perform:1000007")
    assert map_scene["chapter"] == "Chapter00" and map_scene["mode"] == "dialogue"
    key = "EX_Galgame_Chapter0_11_04"
    for side, expected in (("F", key + "_F"), ("M", key)):
        assert [k for k in map_scene["routes"][side] if k.startswith(key)] == [expected]
    assert {v["media"] for v in older if v.get("context_only")} == {
        f"perform:{k}" for k in (3020011, 3020045, 3020046, 3020047, 3020054, 3020055, 3020079)
    }
    assert all("legacy." in s["chapter"] for v in older for s in v["scenes"])
    by_id = {v["step"]: v for v in tasks}
    assert len(tasks) == len(by_id) == 591
    window = by_id[10020332]
    assert window["independent"] and window["chapter"] == "Chapter03"
    assert window["window"] == dict(after=10020400, active=4030102, activation=1040140380, completion=1040140381)
    assert window["text_overlap"] == dict(
        relation="text_overlap", steps=[10020326, 10020327], episode=12210312, condition=1140140088
    )
    assert not window["unlocks"] and by_id[10020327]["unlocks"] == [{"episode": 12210312, "name": "踏入黑暗"}]
    assert not window["city_scripts"] and not window["context_only"]
    assert by_id[10020400]["next"] == 4030102 and by_id[4030102]["previous"] == 10020400
    assert "695 / 695" in pages["progress.md"] and "另有 3 步" in pages["progress.md"]
    for side in ("F", "M"):
        body = pages[f"Chapter03-{side}.md"]
        assert body.count('id="step-10020332"') == 1
        span = body.split('id="step-10020332"')[1].split("<a id=")[0]
        assert "存储单元" in span and "是否已开始" in span
        assert "#step-10020400" in span and "#step-4030102" in span
        assert "#step-10020326" in span and "#step-10020327" in span and "#episode-12210312" in span
        assert "文字重合不能证明演出重复播放" in span
    assert sum("city_targets" in v for v in tasks) == 588
    assert "city-tasks.md#shared-goals" in guide
    shared = [e for r in tasks for e in r.get("related_goals", ()) if r["step"] < e["peer"]]
    assert len(shared) == 18 and sum(e["relation"] == "boundary" for e in shared) == 9
    assert by_id[10021152]["related_goals"][0]["start"] == 10020084
    assert by_id[10020084]["related_goals"][0]["end"] == 10021152
    assert "next" not in by_id[10021152] and not by_id[10020084]["letters"]
    assert {(e["relation"], e["peer"]) for e in by_id[10021185]["related_goals"]} == {
        ("text_only", 10021174),
        ("label_only", 10021173),
    }
    assert sum("reward" in v for v in tasks) == 7
    assert "reward" not in by_id[10020001] and "reward" not in by_id[10020046]
    assert by_id[10020064]["reward"]["markers"][0]["name"] == "妮可"
    assert by_id[10020224]["reward"]["markers"][0]["name"] == "本"
    assert [m["film"]["title"] for k in (10020034, 10020067, 10020070) for m in by_id[k]["reward"]["markers"]] == [
        "星徽骑士",
        "第一杯土",
        "咖啡伴侣",
        "不可触碰",
        "侵袭：次世代",
        "虚无",
    ]
    assert all(not by_id[k]["city_scripts"] for k in (10020034, 10020067, 10020070))
    assert sum("comparisons" in v for v in tasks) == 6
    for a, b, group, recording in [
        (10020046, 10020034, [3000025, 3000061], None),
        (10020106, 10020108, [3010028, 3010072, 3010073], 1011004),
        (10020119, 10020112, [3010030, 3010062, 3010063], 1011011),
    ]:
        comparisons = by_id[a]["comparisons"]
        assert comparisons == by_id[b]["comparisons"]
        assert {v["media"] for v in comparisons} == {f"perform:{i}" for i in group}
        assert all(v.get("recording") == recording and v["steps"] == [a, b] for v in comparisons)
        assert all(not by_id[k]["context_only"] and not by_id[k]["city_scripts"] for k in (a, b))
        assert {v["media"] for v in comparisons} <= {p.get("media") for p in pending + older}
    assert by_id[10020112]["comparisons"][0]["relation"] == "previous_position"
    assert "OnceReward 103080901" in pages["Chapter00-evidence.md"]
    assert "5 处已计入上面的现场对白" in guide
    assert "另有 2 处由关卡先等待交互" in guide
    for side in ("F", "M"):
        assert f"Chapter01-{side}.md#battle-10020261-5040110" in guide
        assert f"Chapter01-{side}.md#battle-10020264-106030808" in guide
        assert f"Chapter070-{side}.md#city-perform-807013023" in guide
    assert sum(bool(v["context_only"]) for v in tasks) == 75 + with_travel + with_visit
    assert "perform:3000028" not in by_id[10020037]["context_only"]
    assert not by_id[10020065]["context_only"] or "perform:3000054" not in by_id[10020065]["context_only"]
    assert {v["media"] for v in by_id[10020112]["comparisons"] if v.get("speaker_conflict")} == {"perform:3010030"}
    assert len(by_id[10020228]["context_only"]) == 4
    assert "perform:3020003" not in by_id[10020228]["context_only"]
    assert by_id[10020232]["city_path"]["previous"] == [10020274, 10020275]
    assert "previous" not in by_id[10020232]
    assert by_id[10020232]["next"] == 10020203
    assert by_id[10020203]["commissions"][0]["mission"] == 10010201
    assert by_id[4025207]["city_path"]["next"] == [4025208, 4025209]
    assert by_id[4040130]["resume"]["segments"] == [[4041001, 4041002, 4041004]]
    assert by_id[4065146]["resume"]["target"] == 40652
    assert by_id[4065153]["resume"]["segments"] == [[4065301, 4065302, 4065303]]
    assert all("resume_segment" in by_id[k] for k in by_id[4065153]["resume"]["segments"][0])
    spe = dataset("special-entries.jsonl")
    assert len(spe) == len({(e["episode"], e["position"]) for e in spe}) == 62
    assert len({e["episode"] for e in spe}) == 22
    assert {e["tape"] for e in spe} == {20001, 20002, 20003}
    assert all(e["routes"]["F"] and e["routes"]["M"] for e in spe)
    assert len({k for e in spe for ids in e["routes"].values() for k in ids}) == 1764
    assert next(e["script_steps"] for e in spe if e["entry"]["media"] == "perform:18020150") == [4062404]
    special = {s["step"]: s for s in dataset("special-tasks.jsonl")}
    assert len(special) == 107 and special.keys().isdisjoint(by_id)
    if with_special:
        additions = dataset("special-city.jsonl")
        tokens = {r["media"]: r for r in additions}
        with_notes = "script-notes.md" in pages
        assert len(additions) == len(tokens) == 271 + with_notes
        assert [sum(r["tape"] == t for r in additions) for t in (20001, 20002, 20003)] == [
            124 + with_notes,
            57,
            90,
        ]
        assert [sum(r["kind"] == kind for r in additions) for kind in ("Chat", "Bubble")] == [195 + with_notes, 76]
        assert (
            len({k for r in additions for route in r["routes"].values() for k in route}) == 1702 + 7 * with_notes
        )
        if with_notes:
            sleep = tokens["perform:38000400"]
            assert len(sleep["shared_main_lines"]) == 3
            assert set(sleep["routes"]["F"]) - set(sleep["routes"]["M"]) == {"CH03_MainChat_0047_0007"}
            assert sleep["comparison"]["progress"] == {"after": [12220705]}
            assert {v["media"]: v["comparison"]["step"] for v in additions if "comparison" in v} == {
                "perform:38000200": 4030117,
                "perform:38000205": 4030117,
                "perform:38000220": 4030118,
                "perform:38000225": 4030119,
                "perform:38000340": 4030123,
                "perform:38000400": 4030135,
            }
            assert not any(v["sources"] for v in additions if "comparison" in v)
            assert len(tokens["perform:38000030"]["sources"][0]["progress"]["at"]) == 2
            assert sum(any("resume" in s["progress"] for s in v["sources"]) for v in additions) == 13
            notes = dataset("script-notes.jsonl")
            assert sum(n["kind"] == "unbound" for n in notes) == 33
            drafts = [n for n in notes if n["kind"] == "unregistered"]
            assert len(drafts) == 3 and sum(len(n["rows"]["F"]) for n in drafts) == 8
            assert all(n["context_only"] for n in notes)
            assert "把恩佐骗了出来" not in pages["script-notes.md"]
            assert "姓名" not in pages["script-notes.md"]
            for side in ("F", "M"):
                page = pages[f"Tape20001-{side}.md"]
                assert page.count("执照更新总算告一段落了") == 1
                assert page.index("#### 出入口喽啰") < page.index("#### 睡前查看绳网")
                assert page.count("**附近的主城任务**") == 4
                assert "同一目标" in page and "目标之前" in page and "目标之后" in page
                assert "山狮帮落网了" in page and "过夜演出" in page
                assert "同一时间，光映广场停车场" not in pages[f"Tape20002-{side}.md"]
        linked = [r for r in additions if r["sources"]]
        assert len(linked) == 17
        assert len({k for r in linked for route in r["routes"].values() for k in route}) == 209
        assert sum(bool(row["context_only"]) for row in special.values()) == 15
        assert set(tokens).isdisjoint(r["entry"]["media"] for r in spe)
        for r in additions:
            assert r["registry_only"] and r["context_only"] and r["chapter"] == f"Tape{r['tape']}"
            for source in r["sources"]:
                assert r["media"] in special[source["step"]]["context_only"]
            for side in ("F", "M"):
                body = pages[f"{r['chapter']}-{side}.md"]
                assert r["routes"][side] and body.count(f'id="{r["anchor"]}"') == 1
                if r["sources"]:
                    assert f"(#special-{r['media'].replace(':', '-')})" not in body
                    assert f"(#{r['anchor']})" in body
                if r["kind"] == "Bubble":
                    assert len(r["routes"][side]) == len(r["timing"][side])
        assert tokens["perform:38000241"]["random_menu"]
        assert tokens["perform:38000241"]["sources"][0]["step"] == 4030120
        assert len(tokens["perform:38000270"]["missing_tail"]["keys"]) == 5
        for side in ("F", "M"):
            page = pages[f"Tape20001-{side}.md"]
            assert page.count("内部装备室的钥匙在储物柜里") == 1
            assert "(#step-4030120)" in page and "(#city-perform-38000241)" in page
            assert page.count("先选「101」，再选「225」") == 1
            timed = tokens["perform:806234001"]["timing"][side]
            assert timed[0]["start_ms"] == timed[1]["start_ms"] == 0 and timed[0]["parallel"]
    assert special[4030402]["independent"]
    assert special[4062403]["city_scripts"][0]["calls"][0]["wait"]["inputs"][2]["empty_list"] == "Ongoing_1"
    walk = special[4062404]["city_scripts"][0]
    assert walk["order"] == "linear" and walk["precedes"] == [[2242, 228]]
    assert [c["calls"] for c in walk["calls"]] == [["ongoing:110623011"], ["perform:18020150"]]
    assert walk["calls"][1]["wait"]["shared_outputs"] == [[224, "output2"]]
    progress = dataset("progress.jsonl")
    assert len(progress) == 42 and sum("resume" in item for item in progress) == 10
    assert [v["window"] for v in progress if "window" in v] == [window["window"]]
    assert {x["id"] for g in progress if g["step"] == 4050129 and g["logic"] == "all" for x in g["requires"]} == {
        40450,
        4050001,
    }
    for side in ("F", "M"):
        assert "空列表的结束信号" in pages[f"Tape20003-{side}.md"]
        assert f"上一章](Tape20001-{side}.md)" in pages[f"Chapter040-{side}.md"]
        assert f"下一章](Tape20003-{side}.md)" in pages[f"Chapter050-{side}.md"]
    assert sum(bool(v["city_scripts"]) for v in tasks) == 11
    assert sum(f["completion_matches"] for v in tasks for f in v["city_scripts"]) == 7
    assert "city-tasks.md#direct-calls" in guide
    direct = pages["city-tasks.md"].split('<a id="direct-calls"></a>')[1].split("</details>")[0]
    linked = [(v["step"], f) for v in [*tasks, *special.values()] for f in v["city_scripts"] if f["calls"]]
    assert len(linked) == 14 and direct.count("脚本图 `") == 14
    assert "`ongoing:110623011` → `perform:18020150`" in direct
    assert "未确认先后　`ongoing:110701041` / `perform:10700420`" in direct
    assert sum(bool(f["completion_matches"]) for _, f in linked) == direct.count("| 同一玩法 |") == 9
    for key, flow in linked:
        assert flow["hall"] == flow["graph"] and flow["completion_matches"] == ("condition" in flow)
        assert direct.count(f"#step-{key})") == 2
    calls = by_id[4070205]["city_scripts"][0]["calls"]
    assert by_id[4070205]["city_scripts"][0]["precedes"] == [[11, 19], [19, 35], [35, 59], [59, 73], [73, 70]]
    assert by_id[4070306]["city_scripts"][0]["order"] == "unordered"
    assert by_id[4070306]["city_scripts"][0]["precedes"] == []
    assert [v.get("npc") for v in calls[0]["staging"]] == [600702004, 600702005, None]
    assert calls[0]["staging"][-1]["kind"] == "ChangeToFocusAroundCamera"
    assert calls[1]["staging"] == [
        {"kind": "ResumeCamera", "node": 10, "port": "FlowOut"},
        {"kind": "WaitNode", "node": 48, "port": "OnFinish", "seconds": 2.0},
    ]
    assert all("staging" not in v for v in calls[2:])
    for side in ("F", "M"):
        chapter = pages[f"Chapter070-{side}.md"]
        search = chapter.split('id="step-4070205"')[1].split("<a id=")[0]
        order = [
            "等 2 个场景角色就绪",
            "切换到聚焦镜头",
            "还是幻觉吗",
            "先等前一段对白结束",
            "恢复镜头，再等待 2 秒",
            "哥哥。",
        ]
        assert [search.index(p) for p in order] == sorted(search.index(p) for p in order)
        assert search.count("等待 2 秒") == 1 and "OnEntityReady" not in search
        assert "切换到聚焦镜头" in chapter.split('id="step-4070201"')[1].split("<a id=")[0]
    for key, row in by_id.items():
        if "next" in row:
            assert by_id[row["next"]]["previous"] == key
        if "subtask_of" in row or row.get("independent"):
            assert "previous" not in row and "next" not in row
    for n, mid, check in ((4040161, 10010401, 1040140383), (4040162, 10010402, 1040140384)):
        assert by_id[n]["subtask_of"] == 4040116
        (child,) = by_id[n]["commissions"]
        assert child["by_completion"] and child["condition"] == check and child["listed_by"] == 4040116
        assert not child["listed"] and child["mission"] == mid
        (parent,) = [x for x in by_id[4040116]["commissions"] if x["mission"] == mid]
        assert parent["listed"] and not parent["by_completion"] and parent["completed_by"] == [n]
    assert by_id[4070206]["independent"]
    assert sum("guide" in v for v in tasks) == 11
    assert [v["step"] for v in tasks if "photo" in v] == [10020054]
    assert by_id[10020054]["photo"] == {
        "group": 4,
        "record": 5,
        "condition": 1040880001,
        "target": 200005,
        "point": "Photo_Head01",
        "position": "Street_NPCPos_Quest10020054_cat",
        "name_key": "Partner_Name_Cat",
        "name": "小黑",
    }
    assert by_id[10020054]["guide_gates"][0]["group"] == 13
    assert "tutorial" not in by_id[10020054]
    for key in (10020037, 10020015, 10020016, 10020054, 10020038):
        assert not by_id[key]["city_scripts"] and not by_id[key]["context_only"] and not by_id[key]["letters"]
    assert sum("guide_gates" in v for v in tasks) == 12
    groups = [g for v in tasks for g in v.get("guide_gates", ())]
    assert len(groups) == 16 and all("condition" not in g for g in groups)
    scripts = [s for g in groups for s in g["scripts"]]
    assert len(scripts) == 24 and sum(s["size"] for s in scripts) == 120
    cues = [c for s in scripts for c in s["cues"]]
    assert len(cues) == 98 and len({c["source_key"] for c in cues}) == 63
    assert {g["group"] for g in by_id[10021170]["guide_gates"]} == {160, 161, 162}
    assert sum("tutorial" in v for v in tasks) == 13
    tutorials = [g for v in tasks if "tutorial" in v for g in v["tutorial"]["groups"]]
    configs = [s for g in tutorials for s in g["scripts"]]
    assert len(tutorials) == 14 and len(configs) == 27
    assert sum(s["size"] for s in configs) == 176
    assert sum(len(s["cues"]) for s in configs) == 140
    assert len({c["source_key"] for s in configs for c in s["cues"]}) == 85
    assert by_id[10020085]["tutorial"]["logic"] == "any"
    assert {g["group"] for g in by_id[10020085]["tutorial"]["groups"]} == {401, 402}
    assert "gate" not in by_id[10021204]["tutorial"]["groups"][0]
    assert by_id[10020169]["training"] == {
        "condition": 1041070001,
        "quest": 100400001,
        "name": "实战模拟室",
        "name_key": "UIText_658",
    }
    assert "tutorial" not in by_id[10020169] and not by_id[10020169]["city_scripts"]
    handbook = by_id[10021102]["tutorial"]["groups"][0]
    assert handbook["gate"]["step"] == 10020163
    assert [v["id"] for v in handbook["scripts"]] == [65, 1065, 2065]
    assert [v["tip"] for v in handbook["scripts"][0]["cues"]] == [
        20006504,
        20006505,
        20006506,
        20006507,
        20006501,
        20006502,
        20006503,
    ]
    assert [len(v["cues"]) for v in handbook["scripts"]] == [7, 6, 7]
    assert by_id[10021171]["tutorial"]["groups"][0]["scripts"][0]["cues"][0]["source_key"] == "Tips_200015001"
    if "script-notes.md" in pages or "Chapter070-review-F.md" in pages:
        finale = dataset("Chapter070-review.jsonl")
        assert all(row["method"] == "manual_review" for row in finale)
        assert [row["step"] for row in finale] == [
            4070111,
            4070112,
            4070113,
            4070114,
            4070123,
            4070115,
            4070116,
            4070117,
            4070118,
            4070119,
            4070120,
            4070121,
        ]
        assert [v["object"] for v in finale[2]["optional"]] == [600701024, 600701062, 600701063]
        assert [4070206] in finale[6]["resume"]["segments"]
        assert [v["mission"] for v in finale[6]["commissions"]] == [10010703, 10010704]
        assert [v["gate"] for v in finale[9]["replays"]] == [4070119, 4070119]
        assert finale[9]["commissions"][0]["condition"] == 1040140679
        for side, speaker in (("F", "哲"), ("M", "铃")):
            page = pages[f"Chapter070-review-{side}.md"]
            assert page.count("<details>") == page.count("</details>") == 3
            assert f"**{speaker}**" in page.split('id="review-4070118"')[1].split("<a id=")[0]
            assert page.index("我准备好了") < page.index("现在就进入吧") < page.index("上楼休息")
            assert "选「我准备好了」 → 取消 或 选「稍等一会」" in page
            assert "仍可以暂缓" in page and "立即接话还无法确认" in page
            assert [a["kind"] for a in finale[8]["actions"][side]] == ["write", "exit", "write"]
            assert [a["name"] for a in finale[9]["actions"][side]] == ["EnterHollowQuest"] * 2
    review = dataset("Chapter01-review.jsonl")
    assert len(review) == 17 and all(v["method"] == "manual_review" for v in review)
    assert all(
        v["review_status"] == "context_only"
        and v["context_only"]
        and not v["trigger_verified"]
        for v in review
    )
    assert all(by_id[a["step"]]["next"] == b["step"] for a, b in zip(review, review[1:]))
    books = {v["step"]: v for v in review}
    assert [m["mode"] for m in books[10020166]["scenes"]] == ["unordered"] * 3
    assert [m["mode"] for m in books[10020182]["scenes"]] == ["comparison", "retry"]
    chapter02 = dataset("Chapter02-review.jsonl")
    assert len(chapter02) == 4
    assert all(
        v["method"] == "manual_review"
        and v["review_status"] == "context_only"
        and v["context_only"]
        and not v["trigger_verified"]
        for v in chapter02
    )
    assert [v["media"] for v in chapter02] == [
        "perform:3020006", "perform:3020057", "perform:3020003", "perform:3020015"
    ]
    assert all(not task["direct_calls"] for row in chapter02 for task in row["tasks"])
    assert len(next(row for row in chapter02 if row["media"] == "perform:3020003")["tasks"][0]["city_media"]) == 4
    assert [books[k]["scenes"][0]["media"] for k in (10021170, 10020183)] == [
        "perform:30100178",
        "perform:30100095",
    ]
    viewed = [m for v in review for m in v["scenes"]]
    assert len(viewed) == 16 and {m["media"] for m in viewed}.isdisjoint({"perform:30100027", "perform:30100029"})
    review_ids = {k for m in viewed for seq in m["routes"].values() for k in seq}
    assert len(review_ids) == 171 and review_ids <= set(lines)
    assert not any(by_id[k]["city_scripts"] for k in books)
    for s in ("M", "F"):
        assert sum(len(m["routes"][s]) for m in viewed) == 146
        assert len(books[10020143]["message"]["routes"][s]["detached"]) == 1
        message = books[10020196]["message"]["routes"][s]
        assert [r["config"] for r in message["route"] if r.get("open_to")] == [9010210, 9010211]
        body = pages[f"Chapter01-review-{s}.md"]
        assert "city-tasks.md#guides-10021170" in body
        assert body.count("那我就在咖啡厅门口等候") == 1
        assert body.index("领取训练记录") < body.index("晋升") < body.index("领取家用 VR 测试机")
        assert body.index("盒子里的测试机") < body.index("查看「快捷手册」") < body.index("猫又有没有来消息")
        assert (
            body.index("再等等吧")
            < body.index("#### 选择「查看猫又有没有发消息」后")
            < body.index("两种回复都有回信")
        )
        assert body.count("<details>") == body.count("</details>") == 5
        city = pages[f"Chapter01-{s}.md"]
        assert "手柄操作" in city and "LAYOUT_" not in city
        assert "主城引导" not in body and "两段容易混在一起" in body
    assert by_id[10020077]["guide"]["gate"]["step"] == 10020044
    assert by_id[10020004]["guide"]["gate"]["step"] == 10020004
    letters = {row["step"]: link for row in tasks for link in row["letters"]}
    assert set(letters) == {10021152, 10020050, 10020278, 10020255, 10020224, 10020227, 10020270, 4025206}
    invite = letters[4025206]
    visit = by_id[4025207]["partner_visit"]
    assert not by_id[4025212]["letters"] and not by_id[4025208].get("partner_visit")
    assert (invite["group"], invite["terminal"], invite["meeting"]) == (200014, 20001414, 4025207)
    assert visit["invitation"] == 4025206 and visit["parent"] == 10050062
    assert visit["targets"] == ["和安比打个招呼", "和安比聊聊「正事」", "打断安比的沉思"]
    assert visit["memory"]["media"] == "perform:10040001"
    assert visit["alternative_checks"][0]["step"] == 225080101
    assert len(set(visit["routes"]["F"] + visit["routes"]["M"])) == 25
    for side, suffix, own, other in (
        ("F", "05F", "我记得妮可好像", "在我的印象里，妮可"),
        ("M", "05", "在我的印象里，妮可", "我记得妮可好像"),
    ):
        branch = invite["routes"][side]
        assert [e["config"] - 20001400 for e in branch] == [1, 3, 4, 4, 1, 6, 7, 8, 9, 9, 11, 12, 12]
        assert [e["depth"] for e in branch] == [0, 1, 1, 1] + [0] * 9
        assert [e["sender"] for e in branch if "sender" in e] == ["安比"] * 5
        assert sum("choice" in e for e in branch) == 8 and not any(e.get("unbound") for e in branch)
        assert len(visit["routes"][side]) == 21
        assert visit["routes"][side][2] == f"EX_GalGame_ReliabilityAnbi_01_{suffix}"
        page = pages[f"Chapter03-{side}.md"]
        appointment = page.split('id="step-4025206"')[1].split('id="step-4025208"')[0]
        assert appointment.count("安比，在忙吗") == appointment.count("我正在统计狡兔屋") == 1
        assert own in appointment and other not in appointment and "这段对白在这个目标播放" in appointment
        assert "主线另有同名目标" in appointment and "20001414" not in appointment
        appendix = pages[f"Chapter025-unplaced-{side}.md"]
        parts = {v.get("media"): v["part"] for v in pending if v["chapter"] == "Chapter025"}
        anby = [parts[f"perform:3020509{n}"] for n in (2, 3, 4, 5)]
        for part in anby:
            section = appendix.split(f'id="part-{part}"')[1].split("<a id=")[0]
            assert "city-choices.md#anby-visit" in section and "对白触发待核实" in section
        assert f"Chapter03-{side}.md#step-4025206" in appendix
        before = page.split('id="step-4025205"')[1].split("<a id=")[0]
        assert all(f"Chapter025-unplaced-{side}.md#part-{i}" in before for i in anby[:3])
        assert (
            f"Chapter025-unplaced-{side}.md#part-{anby[3]}"
            in page.split('id="step-4025209"')[1].split("<a id=")[0]
        )
        assert "安比，在忙吗" not in page.split('id="step-4025212"')[1].split("<a id=")[0]
    assert "city-choices.md#anby-visit" in guide and 'id="anby-visit"' in pages["city-choices.md"]
    chapter025 = dataset("Chapter025-review.jsonl")
    chapter025_partner = [
        row for row in chapter025
        if row.get("route") == "anby_visit"
    ]
    chapter025_main = [
        row for row in chapter025
        if row.get("record_type") in {"task", "scene"} and row.get("route") != "anby_visit"
    ]
    assert len(chapter025_main) == 60
    assert len(chapter025_partner) == 12
    assert all(
        row["method"] == "manual_review"
        and row["review_status"] == "context_only"
        and row["context_only"]
        and not row["trigger_verified"]
        for row in chapter025_partner
    )
    assert {row["media"] for row in chapter025_partner if row.get("media")} == {
        "perform:30205092",
        "perform:30205093",
        "perform:30205094",
        "perform:30205095",
    }
    assert {row["step"] for row in chapter025_partner if row.get("step")} == {
        4025205, 4025206, 4025207, 4025208,
        4025209, 4025210, 4025212, 10020304,
    }
    assert len([row for row in chapter025_main if row["record_type"] == "task"]) == 51
    assert len([row for row in chapter025_main if row["record_type"] == "scene"]) == 9
    chapter040 = dataset("Chapter040-review.jsonl")
    chapter040_tasks = [row for row in chapter040 if row["record_type"] == "task"]
    chapter040_scenes = [row for row in chapter040 if row["record_type"] == "scene"]
    assert len(chapter040_tasks) == 54 and len(chapter040_scenes) == 10
    by040 = {row["step"]: row for row in chapter040_tasks}
    assert by040[4040101]["relations"]["next"] == [4040102]
    assert by040[4040106]["commissions"][0]["mission"] == 10010400
    assert by040[4040116]["commissions"][0]["completed_by"] == [4040161]
    assert by040[4040116]["commissions"][1]["completed_by"] == [4040162]
    assert by040[4040130]["completion"]["terms"][0]["quest"] == 4041004
    assert by040[4042001]["parent_name"] == "悠然插曲·意外的新顾客"
    assert {row["media"] for row in chapter040_scenes} == {
        "perform:30410001", "perform:30410002", "perform:30410005",
        "perform:30410006", "perform:30410031", "perform:30410032",
        "perform:30410042", "perform:30410043", "perform:30410056",
        "perform:30410068",
    }
    assert all(
        row["review_status"] == "task_graph_checked"
        and not row["context_only"]
        and not row["trigger_verified"]
        and row["links"]["F"].startswith("Chapter025-F.md#step-")
        for row in chapter025_main
        if row["record_type"] == "task"
    )
    by_main_step = {
        row["step"]: row for row in chapter025_main if row["record_type"] == "task"
    }
    assert by_main_step[4025115]["relations"]["previous"] == [4025114]
    assert by_main_step[4025115]["relations"]["next"] == [4025141]
    assert by_main_step[4025115]["city_targets"] == [202512, 202515, 202518, 2019]
    assert by_main_step[4025115]["scene_media"] == [
        "perform:30205007", "perform:30205009", "perform:30205045"
    ]
    assert by_main_step[4025137]["completion"]["expression"] == "1040060012"
    assert {
        scene["media"] for scene in chapter025_main if scene["record_type"] == "scene"
    } == {
        "perform:30205055", "perform:30205056",
        "perform:30205007", "perform:30205009", "perform:30205045",
        "perform:30205027", "perform:30205028", "perform:30205029",
        "perform:30205073",
    }
    assert "《安比的拜访》也关联同一组邀约和回忆" in pages["city-choices.md"]
    assert letters[10020255]["after_step"]["step"] == 10020259
    assert {r.get("sender") for r in letters[10020255]["routes"]["F"]} == {"塔维斯", "Fairy", None}
    assert {r.get("sender") for r in letters[10020278]["routes"]["F"]} == {"塔维斯", "未署名", None}
    assert all(v.get("unbound") for v in letters[10020270]["routes"]["M"][-2:])
    assert letters[10021152]["required"] == {"id": 1040610027, "status": 2}
    assert "gate" not in letters[10021152]
    for side, name in (("F", "哲"), ("M", "铃")):
        script = letters[10021152]["routes"][side]
        assert len(script) == 10 and script[0]["sender"] == name
        assert "**" + name + "**　" + script[0]["text"] in pages[f"Chapter00-{side}.md"]
        ben = letters[10020224]["routes"][side]
        assert [r["config"] for r in ben if "reply" in r] == [1030119, 1030119]
        anton = letters[10020227]["routes"][side]
        assert len(anton) == 25
        assert [r["section"] for r in anton if r["depth"]] == [2, 3, 6, 7, 13, 14]
        ids = [r["config"] for r in anton]
        assert ids.index(1040132) < ids.index(1040117) < ids.index(1040128)
        assert "required" not in letters[10020227] and letters[10020227]["gate"]["step"] == 10020227
    assert [by_id[n]["next"] for n in (4025203, 4025202)] == [4025202, 4025204]
    chapter03 = dataset("Chapter03-review.jsonl")
    chapter03_tasks = [row for row in chapter03 if row["record_type"] == "task"]
    chapter03_scenes = [row for row in chapter03 if row["record_type"] == "scene"]
    assert len(chapter03_tasks) == 27 and len(chapter03_scenes) == 21
    assert chapter03_tasks[0]["step"] == 10020305
    assert chapter03_tasks[0]["relations"]["next"] == [10020306]
    assert chapter03_tasks[10]["step"] == 10020314
    assert chapter03_tasks[10]["track"] == 2
    assert chapter03_tasks[10]["completion"]["expression"] == "30070001"
    assert chapter03_tasks[0]["commissions"][0]["mission"] == 10010302
    assert chapter03_tasks[0]["unlocks"][0]["episode"] == 12210302
    assert {
        row["media"] for row in chapter03_scenes
    } == {
        "perform:30300011", "perform:30300012", "perform:30300013",
        "perform:30300014", "perform:30300015", "perform:30300017",
        "perform:30300019", "perform:30300021", "perform:30300022",
        "perform:30300023", "perform:30300024", "perform:30300026",
        "perform:30300027", "perform:30300029", "perform:30300033",
        "perform:30300035", "perform:30300041", "perform:30300042",
        "perform:30300043", "perform:30300047", "perform:30300055",
    }
    assert by_id[4070105]["city_targets"] == [600701056]
    calls = [c for v in tasks for f in v["city_scripts"] for c in f["calls"]]
    assert len(calls) == 23 and sum("after" in c for c in calls) == 10
    assert sum("script_exit" in c for c in calls) == 6
    scripts = {
        line for v in tasks for item in v["script_lines"].values() for route in item.values() for line in route
    }
    assert len(scripts) == 191 and scripts.isdisjoint(lines)
    follow = [by_id[k]["city_scripts"][0]["calls"][0]["interaction"] for k in (4070105, 4070106, 4070107)]
    assert [c["npc"] for c in follow] == [600701013, 600701014, 600701015]
    assert [len(c["patrol"]["points"]) for c in follow] == [3, 5, 7]
    assert [c["opening"]["calls"][0] for c in follow] == [
        "ongoing:110701006",
        "ongoing:110701007",
        "ongoing:110701043",
    ]
    walk = by_id[4065148]["city_scripts"][0]["calls"]
    assert {v["node"] for v in walk[1]["wait"]["inputs"]} == {221, 2241, 2243}
    assert walk[-1]["requests_end"]["node"] == 2268
    assert by_id[4070306]["city_scripts"][0]["calls"][1]["parallel"]["separate"] == [8]
    assert len(by_id[4070205]["city_scripts"][0]["calls"][2]["approaches"]) == 2
    mixed = [v for v in pending if v.get("context")]
    assert len(mixed) == 8
    a, b = (v for v in mixed if v["media"] == "perform:30100098")
    assert [len(a["lines"]), len(b["lines"])] == [14, 5]
    assert a["routes"] == b["routes"]
    assert set(a["context"]) == set(b["lines"]) and set(b["context"]) == set(a["lines"])
    assert not {"perform:30040233", "perform:36110020", "perform:323000007"}.intersection(
        v["media"] for v in mixed
    )
    reverse = next(v for v in pending if v.get("media") == "perform:40200049")
    assert [(t["node"], t["start_ms"]) for t in reverse["timing"]["F"]] == [(2, 0), (1, 3000)]
    assert next(v for v in pending if v.get("media") == "perform:40100031")["routes"]["M"] == [
        "CH01_Chat_40100031_0003",
        "CH01_Chat_40100031_0001",
        "CH01_Chat_40100031_0002",
    ]
    field = dataset("level-dialogue.jsonl")
    assert len(field) == len({(v["event"], v["area"], v["node"]) for v in field}) == 126
    assert len({v["event"] for v in field}) == len({v["step"] for v in field}) == 9
    assert len({v["media"] for v in field}) == 125
    assert sum(bool(v["after"]) for v in field) == 87
    assert sum(bool(v["triggers"]) for v in field) == 58
    assert sum(bool(v["triggers"] or v["after"]) for v in field) == 110
    assert [v["media"] for v in field if v.get("threshold_group")] == [
        "ongoing:110651040",
        "ongoing:110651039",
        "ongoing:110651084",
        "ongoing:110651085",
        "ongoing:110651086",
    ]
    assert [v["triggers"][-1]["value"] for v in field if v.get("threshold_group")] == [0.75, 0.5, 0.75, 0.5, 0.3]
    assert not any(v.get("threshold_group") for v in field if v["event"] == 10106002)
    assert {v["node"] for v in field if v["media"] == "ongoing:110651056"} == {63, 66}
    played = {k for v in field for ids in v["routes"].values() for k in ids}
    assert len(played) == 264 and played.isdisjoint(lines)
    interactions = dataset("level-interactions.jsonl")
    macros = {(v["event"], v["area"], v["node"]): v for v in interactions if v.get("macro")}
    assert len(macros) == 58 and len(interactions) == 69
    assert sum(v.get("followup", False) for v in interactions) == 10
    assert sum(v["macro"]["requires_interaction"] for v in macros.values()) == 46
    assert {
        v["media"]
        for v in macros.values()
        if not v["macro"]["requires_interaction"] and any(t["kind"] == "LDAddInteract" for t in v["triggers"])
    } == {"perform:30380009", "perform:30380022"}
    assert sum(bool(v["after"]) for v in macros.values()) == 39
    for step, mission, check, event in (
        (10020261, 10019810, 30100171, 5040110),
        (10020264, 10019811, 30100172, 106030808),
    ):
        assert by_id[step]["commissions"] == [
            dict(
                mission=mission,
                listed=True,
                condition=check,
                condition_kind=3010,
                state=3,
                by_completion=True,
                battles=[event],
            )
        ]
        for side in ("F", "M"):
            page = pages[f"Chapter01-{side}.md"]
            task = page.split(f'id="step-{step}"', 1)[1].split("<a id=", 1)[0]
            assert f"(#battle-{step}-{event})" in task and "未找到已绑定" not in task
            section = page.split(f'id="battle-{step}-{event}"', 1)[1]
            assert f"(#step-{step})" in section
            if step == 10020261:
                assert page.count("找到你们了！") == 1
                assert (
                    section.index("盗洞客吗")
                    < section.index("穿着时尚的女性")
                    < section.index("外表温和的男性")
                    < section.index("找到你们了！")
                    < section.index("胆小的女高中生")
                )
                assert "(#battle-10020261-5040110-504011003-22)" in section
            else:
                assert "两个视角共用这段搜救脚本" in section and "瑟瑟发抖的学生" in section
    rescue = [v for v in interactions if v["mission"] in (10019810, 10019811)]
    assert [v["media"] for v in rescue] == [
        f"perform:{k}" for k in (3019030, 3019008, 3019009, 3019031, 3019010, 3019019)
    ]
    assert rescue[1]["after"][0]["macro_output"] == "Finish" and rescue[1]["macro"]["requires_interaction"]
    assert rescue[3]["prerequisite"] and rescue[3]["triggers"][-1]["kind"] == "LDAddInteract"
    assert rescue[4]["after"] == [dict(node=22, callback="Finish", tokens=["perform:3019031"])]
    assert {k for r in rescue for route in r["routes"].values() for k in route if k.startswith("EX_TGS")} == {
        f"EX_TGS_Chat{scene}_{pos:02}"
        for scene, positions in [("08", (1, 2, 3, 4)), ("10", (1, 3, 4)), ("19", (1, 4, 5))]
        for pos in positions
    }
    inline = [
        (v["episode"], v["position"], c["node"])
        for entry in entries
        for v in entry.get("between", ())
        for c in v["calls"]
        if "macro" in c
    ]
    assert inline == [(1011001, 0, 16), (12210607, 4, 23), (12210607, 4, 26), (12210607, 4, 29), (12210610, 2, 43)]
    for side in ("M", "F"):
        assert f"Chapter01-{side}.md#entry-1011001-0" in pages[f"Chapter00-{side}.md"]
        assert f"Chapter01-{side}.md#interlude-1011001-0-5040100-504010001-16" in pages[f"Chapter00-{side}.md"]
        first = pages[f"Chapter01-{side}.md"]
        assert (
            first.index('id="entry-1011001-0"')
            < first.index('id="interlude-1011001-0-5040100-504010001-16"')
            < first.index('id="entry-1011001-1"')
        )
    used = {k for v in macros.values() for route in v["routes"].values() for k in route}
    assert len(used) == 350 and len([k for k in used if k.startswith("CH")]) == 245
    assert used.isdisjoint(lines)
    for v in [*field, *interactions]:
        if v in field:
            assert len(v["positions"]) == len(v["routes"]["M"]) == len(v["routes"]["F"])
        for trigger in v["triggers"]:
            assert trigger["port"] == v["ports"][v["path"].index(trigger["node"])]
        for ref in v["after"]:
            assert ref["callback"] == v["ports"][v["path"].index(ref["node"])]
            if "macro_output" in ref:
                src = macros[v["event"], v["area"], ref["node"]]
                assert ref["macro_output"] == src["macro"]["completed"][ref["callback"]]
            else:
                assert ref["callback"] in ("Finish", "onChatUIClosed")
    investigation = [v for v in interactions if v["area"] == 504020204]
    assert all(v["step"] == 4025130 and v["mission"] == 10010219 for v in investigation)
    assert [v["node"] for v in investigation[:2]] == [65, 75]
    assert investigation[1]["triggers"][-1]["success"] is True
    assert investigation[1]["triggers"][-1]["value"] == 1000416
    joined = next(v for v in investigation if v.get("waits"))
    assert {v["after"]["node"] for v in joined["waits"][0]["inputs"]} == {75, 79, 82, 145}
    assert [v["node"] for v in investigation[-5:]] == [91, 94, 95, 100, 104]
    assert [v["node"] for v in investigation[-1]["after"][-4:]] == [91, 94, 95, 100]
    tips = dataset("transitions.jsonl")
    restored = "transitions" in diagnostics.get("city_objectives", {})
    assert len(tips) == 118 + 4 * restored and len({v["media"] for v in tips}) == 59 + 2 * restored
    assert len({v["source_key"] for v in tips}) == 36 + restored
    assert len({v["line"] for v in tips if v["line"]}) == 25 + restored
    if restored:
        assert {(v["media"], v["side"], v["transition"], v["line"]) for v in tips
                if v["media"] in ("perform:3010070", "perform:30100161")} == {
            (token, side, key, line)
            for side in ("F", "M") for token, key, line in (
                ("perform:3010070", 10162, "CH01_MainChat_3010070_0003"), ("perform:30100161", 1032, None),
            )
        }
    assert {v["line"] for v in tips if v["media"] == "perform:30200113"} == {"CH02_Bubble_40200059_0001"}
    assert {v["tip"] for v in tips if v["transition"] == 10403} == {110403}
    already_counted = set()
    for part in pending:
        reused = set(part.get("shared", []))
        assert reused <= already_counted
        already_counted.update(part["lines"])
        assert reused.union(
            part["lines"], part.get("placed_context", []), part.get("extra", []), part.get("context", {})
        ) == set(part["routes"]["M"] + part["routes"]["F"])
    city = dataset("city.jsonl")
    assert len(city) == len({v["media"] for v in city}) == 102 + with_travel + 2 * with_visit
    assert sum(len(v.get("aliases", [])) for v in city) == 19
    assert sum("progress_window" in v for v in city) == 47 + with_travel
    for step, token in [
        (4070104, 807013006),
        (4070109, 807013011),
        (4070115, 807013016),
        (4070117, 807013034),
        (4070122, 807013023),
        (4070301, 807033001),
    ]:
        assert by_id[step]["context_only"] == [f"perform:{token}"] and not by_id[step]["city_scripts"]
    focused = {v["media"]: v["sources"][0]["actions"][0] for v in city if v["chapter"] == "Chapter070"}
    assert ("perform:807013019" in focused) == with_travel
    if with_visit:
        visit = focused["perform:10700400"]
        assert visit["action"] == "gal_visit" and visit["following"] == 4070308
        assert visit["nodes"] == {"M": [[1, 0], [6, 0]], "F": [[20, 0], [17, 0]]}
        crowd = focused["perform:10700410"]
        assert crowd["action"] == "gal_crowd" and crowd["related"] == "perform:807033003"
        assert [g["actor"] for g in crowd["guests"]] == [17764, 17765]
        evidence = dataset("Chapter070-visit.jsonl")
        assert [r["step"] for r in evidence] == [4070301, 4070302, 4070308, 4070303, 4070304, 4070306, 4070307]
        assert evidence[4]["repair"]["success_only"] == "perform:807033005"
        assert evidence[5]["parallel"]["order"] == "unordered"
        assert [v["media"] for r in evidence for v in r["scenes"] if v["mode"] == "script"] == [
            "ongoing:110701041",
            "perform:10700420",
        ]
        for side, hero in (("F", "铃"), ("M", "哲")):
            page = pages[f"Chapter070-visit-{side}.md"]
            assert f"**{hero}**　很好…修复成功了" in page
            assert "没有要求先听完行进对白" in page
            assert f"(Chapter070-visit-{side}.md)" in pages[f"Chapter070-review-{side}.md"]
            snippets = [
                "登场背景 · 六分街",
                "这是嗷呜",
                "登场背景 · 录像店",
                "我名为仪玄",
                "请你帮忙看看",
                "师父！师父请留步",
                "帮邦布检查零件",
                "仅在修复成功后补读",
                "修复成功了",
                "那家店就在前面",
                "没错，就是这家店",
                "你回来啦！",
            ]
            positions = [page.index(v) for v in snippets]
            assert positions == sorted(positions)
    if with_travel:
        assert [t["step"] for t in tasks if "departure" in t] == [4070111, 4070118]
        for key, source, dest, transition in (
            (4070111, 807013012, 807013013, 8070108),
            (4070118, 807013018, 807013019, 8070112),
        ):
            start = by_id[key]
            pair = start["departure"]
            assert not start["city_scripts"] and not start["context_only"] and pair["context_only"]
            assert pair["media"] == f"perform:{source}" and pair["encounter"] == f"perform:{dest}"
            assert pair["following"] == start["next"] and pair["transition"]["id"] == transition
            assert pair["transition"]["enabled"] is False
            assert pair["encounter"] in by_id[pair["following"]]["context_only"]
            assert f"city-choices.md#departure-{key}" in pages["city-tasks.md"]
        meeting = focused["perform:807013019"]
        assert meeting["action"] == "accompanied_npc" and meeting["departure"]["mission"] == 10010705
        assert meeting["role"]["name"] == "雨果" and meeting["previous"] == 4070118
        assert meeting["companions"]["F"] == {"origin": 600701046, "shown": 600701051, "npc": 100172081}
        assert meeting["companions"]["M"] == {"origin": 600701047, "shown": 600701052, "npc": 100172091}
        assert "仍可暂缓" in pages["city-choices.md"] and "站位开关未启用" in pages["city-choices.md"]
    for scene, mission in [(807013011, 10010702), (807013023, 10010701)]:
        action = focused[f"perform:{scene}"]
        assert action["action"] == "focused_npc" and action["departure"]["mission"] == mission
        assert [opt["value"] for opt in action["departure"]["options"]] == [1, 0]
    family = focused["perform:807033001"]
    assert family["action"] == "focused_family"
    assert {k: v["name"] for k, v in family["roles"].items()} == {"M": "铃", "F": "哲"}
    for key, token in ((10020009, 3000042), (10020177, 3010069), (10020326, 30300033)):
        assert by_id[key]["context_only"] == [f"perform:{token}"]
        assert not by_id[key]["city_scripts"]
    meeting = next(row for row in city if row["media"] == "perform:30300033")
    assert meeting["aliases"] == ["perform:30310033"]
    assert meeting["progress_window"]["episode"] == 12210312
    marker = meeting["sources"][0]["actions"][0]
    assert marker["action"] == "paired_cast" and marker["bound_side"] == "M"
    assert [r["name"] for r in marker["roles"]] == ["珂蕾妲", "格莉丝"]
    assert all("perform:3000043" not in row["context_only"] for row in tasks)
    for side in ("F", "M"):
        third = pages[f"Chapter03-{side}.md"]
        assert third.count('id="city-perform-30300033"') == 1
        assert "只有哲视角写明了场景对象" in third
        assert "**珂蕾妲**\n\n**珂蕾妲**" not in third
        for row in city:
            page = pages[f"{row['chapter']}-{side}.md"]
            body = page.split(f'id="city-{row["media"].replace(":", "-")}"', 1)[1].split("<a id=", 1)[0]
            assert all(f"(#step-{s['step']})" in body for s in row["sources"])
            bounds = re.findall(r"\(#episode-(\d+)\)", body)
            window = row.get("progress_window")
            assert bounds == ([str(window["previous"]), str(window["episode"])] if window else [])
    paired = [v for v in city if any(a["action"] == "sibling" for src in v["sources"] for a in src["actions"])]
    assert len(paired) == 9 and len({k for v in paired for seq in v["routes"].values() for k in seq}) == 67
    assert {v["sources"][0]["step"] for v in paired} == {
        10020306,
        10020310,
        10020312,
        10020315,
        10020317,
        10020322,
    }
    assert all(len(v["aliases"]) == 1 for v in paired)
    assert by_id[10020310]["context_only"] == ["perform:30300021", "perform:30300022"]
    initial, repeat = (next(v for v in city if v["media"] == f"perform:{t}") for t in (30300015, 30300041))
    assert initial["aliases"] == ["perform:30310015"]
    assert initial["sources"][0]["step"] == repeat["sources"][0]["step"] == 10020328
    assert initial["sources"][0]["objective"]["targets"] == [203008, 203009, 203011]
    assert len(set(initial["routes"]["F"]) & set(repeat["routes"]["F"])) == 15
    assert {v["media"] for v in city if v["sources"][0]["step"] == 4065138} == {
        f"perform:8065130{n}" for n in (28, 29, 30)
    }
    contacts = {v["media"]: v for v in city}
    encountered = set()
    for key, scripts in (
        (4025137, {30205055: "治安局邦布", 30205056: "悠闲的治安官"}),
        (4065202, {806513053: "凯西"}),
        (4065203, {806513055: "随意的青年", 806513056: "悠闲的男人", 806513057: "正经的男人"}),
        (4065205, {806513059: "傲慢的男人"}),
    ):
        assert not by_id[key]["city_scripts"]
        assert set(by_id[key]["context_only"]) == {f"perform:{n}" for n in scripts}
        for number, name in scripts.items():
            item = contacts[f"perform:{number}"]
            (source,) = item["sources"]
            (action,) = source["actions"]
            assert source["step"] == key and action["display_name"] == name
            assert action["value"] in by_id[key]["city_targets"] and action["speaker"] == 0
            if key == 4025137:
                assert action["action"] == "objective_alias" and source["objective"]["count"] == 2
                assert action["name_key"] != action["object_key"]
            else:
                assert action["action"] == "placed_actor" and action["name_key"] == action["object_key"]
                assert f"_Chapter060_{key}_" in action["position"]
            for side in ("F", "M"):
                encountered.update(item["routes"][side])
                chapter = pages[f"{item['chapter']}-{side}.md"]
                block = chapter.split(f'id="step-{key}"')[1].split("<a id=")[0]
                assert f"[{name}](#city-perform-{number})" in block
    assert len(encountered) == 74 and "perform:30205087" not in contacts and "perform:806513054" not in contacts
    for side in ("F", "M"):
        assert "本步有 2 个交谈对象" in pages[f"Chapter025-{side}.md"]
        assert "没有找到要求逐一交谈的条件" in pages[f"Chapter060-{side}.md"]
    assert {v["progress_window"]["episode"] for v in city if v["media"] == "perform:30205028"} == {12215204}
    assert all(v["context_only"] for v in city)
    marked = {k for v in city for route in v["routes"].values() for k in route}
    assert len(marked) == 1443 + linked_lines and marked.isdisjoint(lines) and marked.isdisjoint(used)
    assert len({k for k in marked if k.startswith("CH")}) == 1330 + linked_lines
    dinner = next(v for v in pending if v["media"] == "perform:30205071")
    assert len(dinner["lines"]) == 18 and len(dinner["placed_context"]) == 5
    assert set(dinner["placed_context"]) <= marked
    effects = dataset("city-actions.jsonl")
    notes = "script-notes.md" in pages
    assert len(effects) == 879 + 10 * notes and len({v["media"] for v in effects}) == 174 + 4 * notes
    if notes:
        pairs = [v for v in effects if "repair" in v]
        assert len(pairs) == 28 and len({v["repair"]["media"] for v in pairs}) == 14
        assert all(v["repair"]["context_only"] and v["repair"]["game"] == v["game"] for v in pairs)
        assert not any(v["media"] in ("perform:30200104", "perform:30200115") for v in pairs)
        assert "city-choices.md#repairs" in links and "控诉邦布" in pages["city-choices.md"]
        double = next(v["repair"] for v in pairs if v["media"] == "perform:30200107")
        assert double["media"] == "perform:30200109" and double["shown"] == [30001002, 30001010]
        items = [v for v in effects if v["kind"] == "item"]
        assert len(items) == 6 and {v["item"] for v in items} == {4000001, 4000009}
        for side in ("M", "F"):
            samples = {v["media"]: v for v in items if v["side"] == side}
            assert "匿名报案" in samples["perform:30100173"]["attachment"]["body"]
            card = samples["perform:30100312"]["attachment"]
            assert card == samples["perform:30200301"]["attachment"] and "冒昧自荐" in card["body"]
            game, success = [v for v in effects if v["media"] == "perform:30430094" and v["side"] == side]
            assert game["chapters"] == ["Chapter04"] and game["shared_text_chapters"] == ["Chapter02"]
            assert game["context_only"] and game["game"] == 1001036
            assert success["at"] == game["writes"][0]["at"] == [1, 1]
            assert success["name"] == "GameCompleted" and success["value"] == 1
            assert success["when"] == "小游戏完成"
    timelines = [v for v in effects if v["kind"] == "timeline"]
    assert len(timelines) == 40 and len({v["media"] for v in timelines}) == 14
    assert len({v["timeline_key"] for v in timelines}) == 6
    assert all(v["binding"]["timeline"]["object"] == v["binding"]["prefab"]["playable"] for v in timelines)
    assert all(v["wait"] is False for v in timelines)
    assert sum(v["conditional"] and v["op"] == "play" for v in timelines) == 16
    assert sum("play_at" in v for v in timelines) == sum(v["op"] == "stop" for v in timelines) == 10
    shared_key = "Cutscene_Overnight_MainCharacter_03"
    assert {v["timeline_key"] for v in timelines if v["media"] == "perform:30310036"} == {shared_key}
    assert {v["timeline_key"] for v in timelines if v["media"] == "perform:30300036"} == {
        shared_key,
        shared_key + "F",
    }
    for side in ("M", "F"):
        calls = [v for v in timelines if v["side"] == side and v["media"] == "perform:3020079"]
        assert [(v["op"], v["ordinal"]) for v in calls] == [("play", 1), ("play", 2), ("stop", 2)]
        assert calls[-1]["play_at"] == calls[1]["at"]
        text = pages[f"Chapter02-{side}.md"].split('id="city-perform-3020079"', 1)[1].split("<a id=", 1)[0]
        order = [
            "请求播放第 1 段过夜演出",
            "查看绳网帖子",
            "请求播放第 2 段过夜演出",
            "请求停止第 2 段过夜演出",
            "打开「旅程」页面",
        ]
        assert [text.index(part) for part in order] == sorted(text.index(part) for part in order)
        prologue = pages[f"Chapter00-{side}.md"].split('id="city-perform-3000075"', 1)[1].split("<a id=", 1)[0]
        assert prologue.index("请求播放过夜演出") < prologue.index("查看绳网帖子") < prologue.index("界面操作后")
        text = pages[f"Chapter025-{side}.md"].split('id="city-perform-30205073"', 1)[1].split("<a id=", 1)[0]
        assert (
            text.index("刷下绳网就睡") < text.index("请求播放") < text.index("请求停止") < text.index("等一会再睡")
        )
    assert sum(v["kind"] == "write" for v in effects) == 516 + 2 * notes
    exits = [v for v in effects if v["kind"] == "exit"]
    conditional = [v for v in exits if v["conditional"]]
    assert len(exits) == 211 and len(conditional) == 155
    assert all(v["when"] and v["otherwise"] for v in conditional)
    assert len({v["media"] for v in conditional}) == 78
    assert [(v["side"], v["transition"]) for v in exits if v["media"] == "perform:30410011"] == [("M", 10405)]
    choices = pages["city-choices.md"]
    assert "city-choices.md#quest-tracking" in guide and 'id="quest-tracking"' in choices
    assert "city-choices.md#chat-timelines" in guide and 'id="chat-timelines"' in choices
    assert choices.count("过夜演出") == 14
    assert "垃圾在说话 | 找到「艾里斯」吧" in choices
    assert "万能的安全帽 | 去黑雁工地旧址和铁头聊聊 | 本段结束" in choices
    menus = [v for v in effects if v["kind"] == "track"]
    assert len(menus) == 10 and len({v["media"] for v in menus}) == 5
    for side in ("F", "M"):
        targets = [t for menu in menus if menu["side"] == side for t in menu["targets"]]
        assert len(targets) == len({t["quest"] for t in targets}) == 15
        assert {t["quest"] for t in targets if "name" not in t} == {10030202, 10030223}
        assert sum("first_step" in t for t in targets) == 12
        assert sum(t["after"] == "end" for t in targets) == 4
        assert sum(t["after"] == "boundary" for t in targets) == 2
        exits_with_tips = [v for v in targets if v["after"] == "exit"]
        assert len(exits_with_tips) == 9
        assert all(v["transition"] == 10215 and v["tip"] == "LoadingQuest_30040" for v in exits_with_tips)
        assert pages[f"Chapter01-unplaced-{side}.md"].count("追踪选项 ") == 3
        assert pages[f"older-{side}.md"].count("追踪选项 ") == 12
        assert "追踪选项 1 · 《万能的安全帽》" in pages[f"older-{side}.md"]
        assert pages[f"older-{side}.md"].count("任务名称待核查") == 2
    assert "仅哲视角" in choices and "好累，睡觉吧" in choices and "选「好，一起看吧」 → 确认" in choices
    assert "选「好，一起看吧」 → 取消" in choices and "回放《废弃据点》" in choices
    assert choices.count("参照任务") == 8 and "暂缓后再找猫又" in choices
    assert len({v["post"] for v in effects if "article" in v}) == 8
    assert len({v["game"] for v in effects if "config" in v}) == 31 + notes
    for side in ("M", "F"):
        sibling = "哲" if side == "F" else "铃"
        assert f"> **{sibling}**　嗯，等你准备好之后" in pages[f"older-{side}.md"]
        assert "本步有 3 个交谈对象" in pages[f"Chapter02-{side}.md"]
        cat = [v for v in effects if v["media"] == "perform:3010072" and v["side"] == side]
        assert [v["kind"] for v in cat] == ["write", "exit", "write"]
        assert cat[1]["transition"] == 1016 and cat[1]["when"] == cat[0]["when"]
        assert cat[1]["otherwise"] == cat[2]["when"] == "选「稍等一下」"
        night = [v for v in effects if v["media"] == "perform:30205073" and v["side"] == side]
        ui = [v for v in night if v["kind"] in ("post", "journey", "exit")]
        assert [v["kind"] for v in ui] == ["post", "journey", "exit"]
        assert ui[0]["article"]["condition"] == {"id": 1040140255, "quest": 40251}
        assert ui[1]["end"] == 1020402 and {v["when"] for v in ui} == {"选「好，刷下绳网就睡」"}
        assert ui[2]["transition"] == 10299 and ui[2]["otherwise"] == "选「等一会再睡」"
        assert {v["when"]: v["value"] for v in night if v.get("name") == "TalkChoosen"} == {
            "选「好，刷下绳网就睡」": 1,
            "选「等一会再睡」": 0,
        }
        result = {
            v["when"]: v["value"] for v in effects if v["media"] == "perform:807013011" and v["side"] == side
        }
        assert result == {"选「出发吧」": 1, "选「稍等一下」": 0}
        text = pages[f"Chapter025-{side}.md"]
        assert (
            text.index("**选项 1**　好，刷下绳网就睡")
            < text.index("治安局证物险被劫持")
            < text.index("打开「旅程」页面")
            < text.index("**选项 2**　等一会再睡")
        )
    assert [s["step"] for v in city if v["media"] == "perform:806513003" for s in v["sources"]] == [
        4065102,
        4065103,
    ]
    for side, name in (("F", "铃"), ("M", "哲")):
        upper, lower = (pages[f"Chapter{n}-{side}.md"] for n in ("060", "070"))
        assert "玩家和同行角色都移动完毕" in upper and "脚本请求结束主城玩法" in upper
        assert lower.count("出发时的条件对白") == 3
        assert "跟随带路角色经过 7 个路径点" in lower and "](#entry-12210703-0)" in lower
        assert "另一触发点，原文同" in upper and "同场战斗的行进对白" in lower
        assert upper.count("结束后才可能触发") == 61 and lower.count("结束后才可能触发") == 45
        assert "要等[现场对话](#level-5040601-perform-806513130-0)" in upper
        assert "要等[《暗幕之下》](#entry-12210702-1)" in lower
        assert "要等[本区域的片段 " in lower
        assert upper.count("段监听同一目标") == 2 and "段监听同一目标" not in lower
        hp = upper.split("以下 2 段监听同一目标", 1)[1]
        assert hp.index("生命值降至 75%") < hp.index("生命值降至 50%")
        assert "敌人波次结束" not in upper
        prologue = (target / f"Chapter00-{side}.md").read_text(encoding="utf8")
        assert f"**{name}**　好了 剩下的就是等待了" in prologue
        assert prologue.count("原来是这样…原来是这样！") == 1
        assert prologue.count("缩进的内容只在对应选项或条件下出现") == 1
        assert "乔普师傅" in prologue and "物流事故" in prologue
        assert "此步与下一步都关联《兔与绳》" in prologue
        assert "主城对白补读" in prologue
        fourth = (target / f"Chapter040-{side}.md").read_text(encoding="utf8")
        assert "→ 确认 → 对话结束时转场" in fourth
        assert "选项 2 或选项 1 取消确认后" in fourth
        assert "*对话结束时的转场提示*　很快，到了出发的日子…" in fourth
        for token in ("perform:30200113", "perform:30200117"):
            part = pages[f"Chapter02-unplaced-{side}.md"].split(f"`{token}`", 1)[1].split("\n### ", 1)[0]
            assert (
                part.index("帮帮他")
                < part.index("小游戏完成")
                < part.index("*转场提示*")
                < part.index("小游戏未完成")
                < part.index("一会再说")
            )
            assert part.count("这只邦布站起来了！") == 1
        third = pages[f"Chapter03-{side}.md"]
        assert "返回第 1 组开头" in third and third.count("还是先不聊了~") >= 1
        assert "本步有 3 个交谈对象" in third and "本步有 3 个交谈对象" in upper
        assert third.count("丽娜 · 入口") == 2
        investigation = pages[f"Chapter025-{side}.md"].split("前方发现一只邦布", 1)[1]
        assert (
            investigation.index("小游戏成功后")
            < investigation.index("虚弱的邦布")
            < investigation.index("前方停着一辆")
            < investigation.index("调查进度汇合")
            < investigation.index("线索已经收集")
        )
        interlude = (target / f"Chapter025-unplaced-{side}.md").read_text(encoding="utf8")
        assert interlude.count("绳匠，你数学学得怎么样？") == 1
        sms = interlude.split("`perform:30205092`", 1)[1].split("\n### ", 1)[0]
        family = "哥哥" if side == "F" else "铃"
        assert (
            sms.index("重新躺回了床上")
            < sms.index(f"起来和{family}商量下安比的事吧")
            < sms.index("没事吃药干什么，不睡")
        )
        assert interlude.index("健康作息，睡了") < interlude.index("绳匠，你数学学得怎么样？")
        assert (
            interlude.index("我算过很多遍了")
            < interlude.index("重新躺回了床上")
            < interlude.index("没事吃药干什么")
        )
        first = (target / f"Chapter01-{side}.md").read_text(encoding="utf8")
        assert first.count("与此同时，死路空洞内，妮可一侧") == 1
        night = pages[f"Chapter01-unplaced-{side}.md"].split("perform:3010070`", 1)[1].split('<a id="part-', 1)[0]
        assert night.index("休息到早上") < night.index("有点睡不着") < night.index("离开")
        if restored:
            assert night.index("有点睡不着") < night.index("不如起来找盘录像带看吧") < night.index("离开")
        ducks = pages[f"Chapter025-{side}.md"]
        peer = "哲" if side == "F" else "铃"
        assert ducks.count(f"一番寻找后，与{peer}统计了目前的收获") == 1
        assert f"一番寻找后，与{name}统计了目前的收获" not in ducks
        assert "(#city-perform-30205028)" in ducks
        for chapter, *_ in CHAPTERS:
            body = (target / f"{chapter}-{side}.md").read_text(encoding="utf8")
            assert "未关联到原文" not in body
        assert all(row["routes"][side] for row in entries if row["kind"] == "GalGame")
        assert sum(bool(e.get("routes", {}).get(side)) for e in entries) == 346


def _check_history(rows, pages, tasks, report, diagnostics):
    source = rows[0]
    assert all(r["trigger_verified"] is False for r in rows)
    invite, customer = source["isolated_letters"]
    assert (invite["group"], invite["contact"], invite["sender"]) == (99007, 10026, 10033)
    assert (len(invite["scripts"]), len(invite["text"]), len(invite["access_fields"])) == (19, 7, 13)
    assert [(r["config"], r.get("next"), r["depth"]) for r in invite["route"][-4:]] == [
        (9900705, 3, 0), (9900706, None, 1), (9900705, 4, 0), (9900707, None, 0),
    ]
    assert (len(customer["scripts"]), len(customer["text"]), len(customer["access_fields"])) == (18, 6, 12)
    assert customer["gate"]["parent_read"] == 40420 and customer["gate"]["step"] == 1301010020
    assert customer["checked_by"] == 4040142 and customer["target_conflict"] and customer["name"] == "月城柳"
    assert all(not r["trigger_verified"] and not r["order_verified"] for r in (invite, customer))
    assert all(k not in tasks for k in (10020174, 10020175, 4040142, 4040143))
    records = {r["step"]: r for r in rows if r["record_type"] == "task"}
    materials = {r["media"]: r for r in rows if r["record_type"] == "resource"}
    arcs = {r["name"]: r for r in rows if r["record_type"] == "interval"}
    assert set(records) - set(source["boundary"]) == tasks.keys()
    assert all(records[k]["boundary"] for k in source["boundary"])
    assert [len(p["steps"]) for p in arcs["outpost"]["paths"]] == [19, 30]
    assert [len(p["steps"]) for p in arcs["rescue"]["paths"]] == [23]
    assert arcs["license"]["paths"][0]["steps"] == [10020399, 10020400, 4030102]
    assert source["journey_paths"][0]["steps"] == [10020261, 10020264]
    assert source["license"]["shared_unlock"] == [12220701, 12220702]
    assert len(source["parent_reads"]) == 10
    evidence = {key: records[key]["playback"] for key in tasks}
    _check_history_guides(source, evidence, pages, diagnostics)
    _check_store_evidence(source, evidence, pages)
    _check_street_meeting(source, evidence, materials, pages)
    _check_rescue(source, evidence, pages, diagnostics)
    refs = [(k, r) for k, row in evidence.items() for r in row["references"]]
    sofa = {r["media"] for r in source["sofa_comparisons"]}
    assert not sofa.intersection(r["media"] for _, r in refs)
    chapter = source["chapter3"]
    tower = chapter["investigation"]
    opening, audio = source["assessment"]["chapter3_replays"]
    added = {e["media"] for r in (opening, audio) for e in r["entries"]}
    added.update(c["media"] for c in tower["calls"] if c["has_text"])
    added.update([chapter["welcome"]["media"], *chapter["welcome"]["aliases"]])
    assert len(added) == 16 and not added.intersection({r["media"] for _, r in refs} | sofa)
    assert {r["media"] for _, r in refs} | sofa | added == set(materials)
    _check_chapter3_history(source, materials, tasks)
    assert all(not r["historical_call_verified"] and not r["trigger_verified"] for _, r in refs)
    called = {k for k, r in refs if r["current_call_verified"]}
    assert called == {4070206, 10020261, 10020264}
    assert report["branch_steps_with_calls"] == len(called)
    assert all(not r["historical_call_verified"] and "2.5" in r["matching_registration_and_text"]
               for r in materials.values())
    assert all(len(set(r["media"] for r in row["references"])) == len(row["references"]) for row in evidence.values())
    coverage = source["coverage"]
    assert coverage["resources"] == len(materials)
    assert coverage["steps"] == report["branch_historical_steps"] == len({k for k, _ in refs})
    assert (coverage["objects"], coverage["interaction_steps"], coverage["levels"]) == (112, 42, 5)
    assert (coverage["journey_steps"], coverage["teleport_steps"], coverage["replay_steps"]) == (13, 13, 4)
    assert coverage["references"]["dialogue_comparison"] == report["branch_dialogue_comparisons"] == 73
    assert report["branch_comparison_steps"] == 61
    assert coverage["references"]["older_comparison"] == 5
    assert coverage["references"]["agent_replay"] == 7
    assert coverage["references"]["detour_dialogue"] == 11
    assert coverage["references"]["historical_replay"] == 8
    assert coverage["references"]["battle_playlist"] == 2
    assert coverage["references"]["shared_goal"] == 1
    _check_historical_levels(source, evidence, refs)
    assert coverage["shared_sofa_scenes"] == len(sofa) == 4
    assert [r["transition"] for r in source["sofa_comparisons"]] == [1020, 10222, 1020, 1020]
    assert [e["events"] for e in source["night_paths"]] == [[3001022, 3001023], [3001024, 3001025],
                                                             [3001028, 3001029, 3001030]]
    assert all(not g["order_verified"] and not g["trigger_verified"] for g in source["night_paths"])
    if diagnostics.get("season_conditions", {}).get("time_events"):
        clock = source["current_time_events"]
        assert clock["baseline"] == "2.5" and not clock["trigger_verified"]
        assert len(clock["matches"]) == 27 and not clock["matches"]["3001023"]
        assert clock["matches"]["3001027"] == [dict(pool=27201, group=1050, slot=16)]
        assert sum(clock["matches"][str(v["event"]["id"])] == clock["matches"]["3001027"]
                   for v in source["time_controls"]) == 7
    else:
        assert "current_time_events" not in source
    assert [len(v["fragments"][0]) for v in source["night_paths"][0]["variants"]] == [19, 30]
    assert len(source["changed_entries"]) == 5
    assert source["changed_entries"][3]["following"] == [10020242, 10021133]
    assert source["platform_lists"][0]["conflicts"][0]["path"] == [10020142, 10020073]
    assert [n["first"][1] for n in source["news_pairs"][1]["variants"]] == [4025210, 10020304]
    assert len(source["rank_stages"]) == 4
    routes = {r["root"]: r for r in source["detours"]}
    city = source["detour_city"]
    assert city == dict(versions=["2.5", "2.6", "2.7", "2.8", "3.0", "3.1", "3.2"],
                        steps=37, targeted=33, objects=19, poses=11, registrations=23,
                        graph_steps=[], trigger_verified=False)
    assert [len(route["steps"]) for route in routes.values()] == [3, 6, 14, 7, 3, 4]
    assert routes[225050101]["entry"]["kind"] == routes[225070101]["entry"]["kind"] == 3540
    assert routes[225050101]["comparisons"][1]["step"] == 225050102
    assert routes[225030101]["steps"][4]["tutorial"]["group"] == 96
    assert routes[225040101]["steps"][8]["tutorial"]["group"] == 202
    assert all(c["scope"] == "target_wording_conflict" for c in routes[225060101]["comparisons"])
    assert all(not c["current_call_verified"] for route in routes.values() for c in route["comparisons"])
    assert all(r["sequence_scope"] == "quest_edges" and not r["trigger_verified"] for r in routes.values())
    assert [len(r["progress"]["entrance"]) for r in routes.values()] == [2, 2, 3, 3, 1, 3]
    assert routes[225030101]["shared"]["kind"] == "repair"
    assert routes[225040101]["shared"]["kind"] == "shepherd"
    assert [c["peer"] for c in routes[225040101]["comparisons"] if "peer" in c] == [10021207, 10021208, 10021209]
    assert routes[225070101]["progress"]["checks"]["225070103"]["quest"] == 10050062
    assert routes[225060101]["progress"]["levels"][0]["optional_completion"]["logic"] == "any"
    if "season_detours" in diagnostics:
        assert sum(len(r["progress"]["client"]["menus"]) for r in routes.values()) == 9
        assert routes[225020101]["progress"]["client"]["cargo"]["item"]["name"] == "丢失的音擎"
        sample = routes[225020101]["cargo_samples"]
        assert len(sample["versions"]) == 19 and sample["typed"] == sample["versions"][:13]
        assert not sample["trigger_verified"]
    assert [step.get("letter", {}).get("group") for step in source["side_checks"]["1003990310"]] == [9903, None, 9904]
    assert source["side_checks"]["1003015010"][0]["completion"] == "30070001"
    assert len(evidence[10020243]["independent_entries"]) == 3
    assert sum(r.get("next_sample", {}).get("status") == "field_empty"
               for r in evidence[10021183]["quest_consumers"]) == 16
    readers = source["reader_coverage"]
    assert (readers["fields"], readers["steps"]) == (137, 44)
    assert readers["samples"]["3.2"] == dict(steps=34, occurrences=98)
    if diagnostics.get("season_access", {}).get("mixed_tasks"):
        assert readers["matching_current"] == 98
        assert [r["reader"] for r in readers["current_without_match"]] == [601160101] * 2
    else:
        assert readers["matching_current"] == 87
    assert len(evidence[10020266]["replay_gates"]) == 1
    assert len(evidence[10020266]["replay_gates"][0]["versions"]) == 12
    for key, fields in ((10020256, (True, False)), (10020252, (False, False)), (10020073, (True, True))):
        pair = evidence[key]["same_description_next"]
        assert len(pair["versions"]) == 7 and (pair["same"]["position"], pair["same"]["section"]) == fields
    assert evidence[10020283]["openings"]["exam"] == ["1.1", "1.3"]
    assert evidence[10020303]["level_routes"][0]["versions"]["required"] == ["1.1", "1.3"]
    assert evidence[10020180]["level_routes"][0]["versions"]["alternative"] == ["2.0", "2.4"]
    assert not evidence[10020254]["other_registration"]["complete_pair"]
    assert "perform:3019026" not in materials
    assert evidence[10020332]["window"]["active"] == 4030102
    assert evidence[10020399]["sleep"]["named_only"] == 10317
    program = evidence[4070206]["program"]
    assert program["path"]["nodes"] == [21, 26, 3, 38, 30, 13, 11, 18]
    assert program["gate"]["tests"][0]["radius"] == 4 and program["on_finish_exit"] == [18, 22]
    assert program["matching_configuration"] == ["1.7", "2.0", "2.4", "2.5"]
    assert program["matching_graph_and_mode"] == list(source["snapshots"])[6:]
    assert program["matching_mode_area"] == list(source["snapshots"])[6:13]
    comparison = program["comparison"]
    assert not comparison["trigger_verified"] and not comparison["historical_call_verified"]
    assert comparison["target"] == 600702005 and comparison["first_line"]["text"] == "塞蕾娜也不在这里哦！"
    main, other = comparison["main"], comparison["separate"]
    assert main["nodes"] == [11, 19, 35, 59, 73, 70] and main["next_step"] == 4070207
    assert main["previous"] == "ongoing:110701047" and main["following"] == "ongoing:110701048"
    assert other["nodes"] == [38, 18] and other["preceding_line"]["text"] == "过去看看吧。"
    assert other["previous"] == "ongoing:110701044" and other["following"] is other["next_step"] is None
    assert other["camera"]["actor"] == 600702015 and other["threshold"]["radius"] == 4
    assert materials["ongoing:110701018"]["unavailable_registration"] == list(source["snapshots"])[:6]
    assert len(materials["perform:3010045"]["changed_registration"]) == 3
    assert len(materials["perform:30100141"]["matching_registration"]) == 7
    optional = {"perform:3019002", "perform:3019003", "perform:3019007"}
    omitted = optional.difference(diagnostics["rescue_city"]["media"])
    assert set(source["city_history"].get("unavailable_context", ())) == omitted
    assert optional.intersection(materials) == optional - omitted
    assert sum(len(r["matching_registration"]) for r in materials.values()) == 3262 - 19 * len(omitted)
    assert sum(len(r["city_configuration"]["versions"]) for r in evidence.values()) == 2954
    assert all(not r["city_configuration"]["trigger_verified"] for r in evidence.values())
    assert evidence[4025208]["city_configuration"]["targets"] == []
    assert records[4025207]["playback"].get("visit")
    assert source["anby_history"][-2]["data"]["progress"]["partner"] == "1201320001&225080101"
    assert source["anby_history"][-2]["data"]["progress"]["alternative"]["checks"] == [
        [1040141010, 225070103, 3], [1090140096, 4025209, 1]
    ]
    for side in ("F", "M"):
        text = pages[f"season-history-{side}.md"]
        assert f"Chapter070-{side}.md#step-4070205" in text and "两条路线都能听到" in text
        assert f"season-branches-{side}.md#objective-4070206" in text
        assert "独立任务没有登记前置或后续" in text and "2,954 条主城任务记录" in text
    calls = [x for k in (10020261, 10020264) for x in evidence[k]["battles"][0]["calls"]]
    assert [x["interaction"] for x in calls] == [False, True, True, True, False, True]
    assert [x["macro_interaction"] for x in calls] == [
        False, True, True, False, False, True,
    ]
    assert calls[3]["interaction_gates"] == [dict(node=18, kind="LDAddInteract", port="OnInteract")]
    assert calls[4]["predecessors"][0]["media"] == "perform:3019031"
    assert calls[5]["interaction_gates"][0]["node"] == 23
    agent = evidence[10020146]["agent_story"]
    assert agent["main"] == [10025257, 10025210, 10025217, 10025251, 10025216, 10025211]
    assert agent["tasks"][1]["next"] == [10025217, 10025219] and agent["other"] not in agent["main"]
    assert not agent["tasks"][-1]["current_targets_checked"]
    assert agent["tasks"][2]["objects"][0]["interactions"][0]["name"] == "前往工作室"
    assert [m.get("expression") for m in agent["menu"]] == ["1040150051", "1040150057", None]
    assert [r["position"] for r in evidence[10020146]["references"] if r["category"] == "agent_replay"] == list(range(7))
    assert [s["sources"][1]["levels"] for s in evidence[10020307]["joins"]] == [[30], [27], [1]]
    assert all(not j["source_order_verified"] for r in records.values() for j in r.get("playback", {}).get("joins", ()))
    older = {r["media"]: r["comparison"] for _, r in refs if r["category"] == "older_comparison"}
    assert older["perform:3020063"]["mission"] == 10010201
    assert older["perform:3020066"]["wording"]["message"] == ["1.1", "1.3"]
    assert older["perform:3020064"]["other_step"] == 10020255
    assert materials["perform:3020063"]["only_line_breaks"] == ["1.1", "1.3", "1.4", "1.7"]
    assert not materials["perform:3020082"]["only_line_breaks"]
    assert materials["perform:3019050"]["matching_registration_and_text"] == ["2.5"]
    assert set(materials["perform:30205064"]["different_text"]) == {"1.1", "1.3"}
    if "transitions" in diagnostics["city_objectives"]:
        assert (coverage["steps"], coverage["resources"], len(refs)) == tuple(n - len(omitted) for n in (106, 184, 207))
        settings = source["transition_configurations"]
        assert not settings["10162"]["current"]["enabled"] and settings["10162"]["current"]["loading"]
        assert [r["configuration"]["enabled"] for r in settings["10142"]["variants"]] == [True, False]
        assert settings["10228"]["current_positions"][1]["distance"] < 1
        assert settings["10317"]["current"]["loading"] == settings["10328"]["current"]["loading"]
        exit_row = next((r for r in diagnostics["city_objectives"]["transitions"] if r["id"] == 10210), None)
        assert settings.get("10210", {}).get("current") == exit_row
    else:
        assert not source["transition_configurations"]
    assert coverage["time_controls"] == 8 and all(p["name"] == "凌晨" for p in source["time_controls"])
    assert coverage["message_groups"] == 18 and coverage["message_readers"] == 7
    assert coverage["mixed_message_readers"] == 5
    assert evidence[10020270]["message_conditions"][0]["state"] == 1
    assert evidence[10020259]["message_conditions"][0]["state"] == 3
    assert len(evidence[10020234]["message_conditions"]) == 2
    assert [x["position"] for x in evidence[10020202]["references"] if "episode" in x] == [0, 1]
    assert evidence[10020307]["other_trial"]["devices"] == ["1.4", "1.7", "2.0"]
    assert evidence[10020307]["other_trial"]["checks"] == [dict(group=90203, status=2), dict(state=0), dict(state=2)]
    assert evidence[4025207]["visit"]["separate"] == [4025208, 4025209]
    assert evidence[4025207]["visit"]["parallel"][0] == "2.5"
    assert [r["step"] for r in evidence[4025207]["visit"]["steps"]] == [10050014, 10050063, 10050020]
    if diagnostics["data"]["revision"] == "21075041":
        _check_visit_chats(evidence, pages)
    scripts = source["message_scripts"]
    assert sum(x["keys"] for x in scripts.values()) == 256
    assert sum(x["rows"] for x in scripts.values()) == 214
    assert scripts["90201"]["same_script"] == ["2.5"]
    assert len(scripts["90201"]["same_prefix"]) == 6
    assert scripts["10902"]["in_branch"] == 10020255 and scripts["10904"]["in_branch"] == 10020278
    assert scripts["1025002"]["in_chat"] == "perform:30205092" and scripts["200014"]["in_branch"] == 4025206
    for side in "FM":
        effects = {int(k.split(":")[1]): r["effects"][side] for k, r in materials.items() if r.get("effects")}
        assert effects[30200050]["confirmation"] == [[2, 0]] and not effects[3019050]["confirmation"]
        assert effects[30205002]["kind"] == "choice" and "transition" not in effects[30205002]
        assert effects[30205039]["write_to_exit"] == [[2, 1], [2, 2], [2, 3]]
        assert effects[30205092]["message"] == dict(group=1025002, at=[1, 10], sync=[2, 9])
        assert effects[30300047]["transition"] == 10328 and effects[30300047]["journey"] == [1030101, 1030401]
        assert effects[3010070]["transition"] == 10162 and effects[30100161]["transition"] == 1032
        page = pages[f"season-history-{side}.md"]
        assert page.count('id="chapter3-replays"') == 1
        review = page.split('id="chapter3-replays"')[1].split("</details>", 1)[0]
        assert page.split('id="chapter3-replays"')[0].count("<details>") == page.split(
            'id="chapter3-replays"')[0].count("</details>")
        assert f"Chapter03-route-{side}.md#route-10020305" in review
        assert f"Chapter03-{side}.md#city-perform-30300033" in review
        assert "没有找到再次播放录音的调用" in review and "同名来信入口" in review
        assert "26 个按时间递增" in review and "29 个按时间递增" in review
        assert review.count("（无索引台词）") == 5
        assert "战前列表依次是影片《短兵相接》和交谈《全员集结》" in page
        assert "同一委托的不同战斗入口" in page and "战后列表却是空的" in page
        assert f"season-branches-{side}.md#objective-10021202" in page
        assert source["assessment"]["lines"]["perform:10090005"][side] == [[1, 15]]
        assert evidence[10020146]["post_battle"]["routes"][side] == [[0, 1], [3, 2]]
        for key, after in ((10020244, 10020245), (10020246, 10020247), (10020248, 10020249),
                           (10020270, 10020271), (10020272, 10020234)):
            pair = evidence[key]["evening"]
            assert pair["rest"] == after and evidence[after]["rest_after"]["media"] == pair["media"]
            assert pair["routes"][side]["name"] == ("哲" if side == "F" else "铃")
            assert len(pair["routes"][side]["required"]) == 3 and not pair["trigger_verified"]
        assert effects[30100119]["transition"] == 1025 and not effects[30100119]["conditional"]
        assert len(evidence[10020045]["store_comparison"]["routes"][side]["shared"]) == 16
        assert evidence[10020185]["patrol_comparison"]["routes"][side]["speaker_conflict"] == "柏莎"
        for shared_step in (10020190, 10020191, 10021189):
            shared_page = pages[f"season-history-{side}.md"]
            marker = f"<a id=\"history-{shared_step}\">"
            start = shared_page.index(marker)
            end = shared_page.find('<a id="history-', start + len(marker))
            section = shared_page[start:end if end >= 0 else None]
            assert "罗兰对白对照" in section
            assert "(#history-10020185)" in section and "(#history-10020237)" in section
            assert "两段的触发时机待核实" in section
        assert all(effects[int(s.split(":")[1])]["conditional"] for s in sofa)
        assert all(f"{s['page']}-{side}.md#{s['anchor']}" in page for s in source["sofa_comparisons"])
        assert "四段待定位的沙发选项" in page and "片段之间缺少直接任务连接" in page
        for n in (225030101, 225040101):
            for candidate in routes[n]["comparisons"]:
                assert f"Chapter01-unplaced-{side}.md#{candidate['anchor']}" in page
                if candidate["step"] == n:
                    assert candidate["routes"][side]["position"] == f"Workshop_PlayerPos_{n}_1"
        assert "六项独立委托" in page and "安德鲁的乞求" in page and "状态 4 的含义尚未核实" in page
        assert effects[3020001]["confirmation"] == [[1, 0]] and effects[3020001]["transition"] == 1004
        assert effects[3020001]["write_to_exit"] == [[2, 0], [2, 1]]
        assert not effects[3020001]["quest_write_verified"]
        speaker = evidence[10020202]["references"][0]["comparison"]["routes"][side]
        assert speaker["object"] == (2249 if side == "F" else 2248)
        assert f"Chapter02-unplaced-{side}.md#part-2" in page
        assert f"Chapter02-route-{side}.md#route-10020204" in page
        assert page.count("<details><summary>阅读私信 · ") == 6 and "最后两项回复均未配置下一段" in page
        assert "阅读私信 · 薛帕德" in page and "阅读私信 · 月城柳" in page
        assert "不能把这封信当作凯撒的来信" in page
        assert all(r["next"] is None for r in scripts["90203"]["routes"][side][-2:])
        assert scripts["3020075"]["routes"][side][0]["sender"] == "活动宣传员"
        assert scripts["10201"]["routes"][side][-2]["text"] == "暗号是「火焰——雷霆」"
        assert len(scripts["90201"]["routes"][side]) == 19 and len(scripts["90203"]["routes"][side]) == 17
        assert "其中 3 处要等玩家交互" in page
        assert effects[3020063]["at"] == [5, 4] and not effects[3020063]["conditional"]
        assert older["perform:3020063"]["routes"][side]["mandatory_nodes"][-1] == [5, 4]
        assert older["perform:3020064"]["routes"][side]["position_conflict"]
        assert "{NICKNAME}" not in pages[f"older-{side}.md"]
        for token in older:
            anchor = "older-" + token.split(":")[1]
            assert f"older-{side}.md#{anchor}" in page
            assert f'<a id="{anchor}">' in pages[f"older-{side}.md"]
        assert page.count('<a id="history-') == 170 and "{NICKNAME}" not in page
        assert f"Chapter025-route-{side}.md#route-4025102" in page
        assert f"Tape20001-{side}.md#entry-12220701-0" in page
        assert f"Tape20001-{side}.md#entry-12220704-0" in page
        assert f"season-history-{side}.md#history-10020285" in pages[f"season-branches-{side}.md"]
        assert "不如明天就去吧！" in page and "不如就今天怎么样？" in page


def _check_street_meeting(source, evidence, materials, pages):
    shop = evidence[10020257]["noodle_shop"]
    assert shop["initial_pose"] == 200301 and shop["actor"] == 2019 and shop["store"] == 1011
    assert shop["completion"] == 30120010 and shop["achievement_condition"] == 1203012002
    assert not shop["quest_write_verified"] and not shop["meal_required_verified"]
    assert [r["meal_pose"] for r in shop["actions"]] == [0, 200301, 200301]
    meeting = source["street_meeting"]
    assert meeting["steps"] == [10020253, 10020256, 10020251, 10020252, 10020254, 10020257, 10020259]
    assert not meeting["order_verified_between_scripts"] and not meeting["trigger_verified"]
    assert len(meeting["versions"]) == 7 and meeting["shared_targets"] == [10020256, 10020251]
    refs = [evidence[k]["references"] for k in meeting["shared_targets"]]
    assert refs[0] == refs[1] and len(refs[0]) == 6
    assert all(r["shared_steps"] == meeting["shared_targets"] for r in refs[0])
    assert [r["media"] for r in refs[0] if r["category"] == "meeting_actor"] == ["perform:3019024", "perform:3019025"]
    bubbles = {b["media"]: b for b in meeting["bubbles"]}
    assert len(bubbles) == 5 and bubbles["perform:4019023"]["role"] == "lunch"
    assert [k for k, b in bubbles.items() if not b["timing_verified"]] == ["perform:4019034"]
    assert all(not b["speaker_verified"] and not b["trigger_verified"] for b in bubbles.values())
    for side, name, tag in (("F", "哲", 2313), ("M", "铃", 2312)):
        role = meeting["routes"][side]
        assert (role["name"], role["target"]) == (name, tag)
        first, second = role["chats"]["perform:3019024"], role["chats"]["perform:3019025"]
        assert first["parallel"]["media"] == "perform:30200051" and len(first["parallel"]["pairs"]) == 2
        assert second["responses"][1]["lines"] == [[2, 0], [2, 1]]
        assert second["required"] == [[0, 1], [0, 2], [1, 1], [1, 2]]
        assert len(first["witnesses"]) == len(second["witnesses"]) == 3
        for key, chat in role["chats"].items():
            lines = materials[key]["scene"]["lines"][side]
            assert [r.get("speaker") for r in lines if r["line_type"] == "dialogue"] == [name] * 5
            assert lines[-1]["unbound"] and lines[-1]["address"] == chat["unbound"]
        for k, b in bubbles.items():
            row, = materials[k]["scene"]["lines"][side]
            assert "speaker" not in row and ("bubble" in row) == b["timing_verified"]
        page = pages[f"season-history-{side}.md"]
        assert "临街出口的约定落空" not in page
        body = page.split('id="street-meeting"')[1].split("\n## ", 2)[1]
        assert body.count("如果你同意的话，我们现在就出发？") == 1
        assert body.index("为什么你动作比我快？") < body.index("接下来怎么安排？")
        assert f"> **{name}**　回来后还能吃个午饭" in body and "时长未知" in body
        assert f"**{name}**　如果你同意的话" in body and "第一批进货的选购结束" not in body
        assert f"season-history-{side}.md#street-meeting" in pages[f"season-branches-{side}.md"]


def _check_rescue(source, evidence, pages, diagnostics):
    route = source["rescue_route"]
    assert route["join"] == 10020280 and route["steps"][-2:] == [10020266, 10020280]
    assert route["alternate_predecessors"] == {"10020280": [10021185]}
    assert len(route["steps"]) == 20 and route["static_order_verified"] and not route["runtime_order_verified"]
    assert route["between"] == [10020258, 10020262, 10020265, 10020263]
    assert [r["step"] for r in route["replays"]] == [10020266, 1203670116]
    assert [r["state"] for r in route["independent_path"]["missions"]] == [2, 2]
    assert [r["state"] for r in route["missions"]] == [3, 3]
    assert route["letters"]["10020255"]["previous"] == 10020259
    assert route["letters"]["10020278"]["group"] == 10904
    for key, expected in ((10020261, [3019030, 3019008, 3019009, 3019031, 3019010]), (10020264, [3019019])):
        assert route["direct_level_calls"][str(key)] == [f"perform:{n}" for n in expected]
        assert sum(c["interaction"] for c in evidence[key]["battles"][0]["calls"]) == (3 if key == 10020261 else 1)
    if "rescue_city" not in diagnostics:
        return
    path, samples = route["independent_path"], route["samples"]
    assert path["steps"] == [k for k in range(1203670101, 1203670117) if k != 1203670108]
    assert [k["step"] for k in path["targets"]] == path["steps"]
    assert path["static_order_verified"] and not path["runtime_order_verified"] and not path["trigger_verified"]
    assert not set(path["steps"]).intersection(evidence)
    assert path["isolated"]["target"] == "查看私信" and not path["isolated"]["completion"]
    assert path["isolated"]["step"] == path["detached"] == 1203670108
    assert path["targets"][5]["targets"] == [616701009] and not path["targets"][-1]["targets"]
    assert route["original"]["defaults"]["2019"] == [10000013]
    assert route["alternate"]["defaults"]["616701009"] == []
    assert 0 < route["actor_locations"]["ramen_distance"] < 0.07
    assert route["isolated_steps"] == [10020267, 10020268, 10020279]
    assert route["registrations"]["counts"] == {"1": 4, "3": 33, "4": 34, "5": 3}
    assert len(samples["original"]) == 19 and len(samples["alternate"]) == 7
    assert len(samples["graph_checked"]) == 13 and samples["graph_checked"][0] == "1.7"
    assert samples["defaults_checked"] == samples["letter_gates_checked"] == list(source["snapshots"])[:13]
    assert samples["menu"]["gate"]["checks"] == [[1040140931, 10021185, 3], [1040140060, 10020223, 3]]
    assert samples["menu"]["separate_check"]["checks"] == [[1140140039, 10020266, 3]]
    assert len(samples["old_description"]) == 6
    assert route["family"]["current_checked"] == (diagnostics.get("season_access", {}).get("status") == "checked")
    old, new = route["family"]["variants"]
    assert old["checks"] == [[1200140067, 10020280, 3]] and new["logic"] == "any"
    assert new["checks"] == [[1140140039, 10020266, 3], [1640006702, 1203670116, 3]]
    assert new["versions"] == samples["alternate"]
    contact = route["parallel_letters"]
    assert contact["terminal"] == 1090123 and not contact["placement_verified"]
    assert [(x["group"], x["copies"], x["visible"]) for x in contact["comparisons"]] == [
        (10904, [10901, 20905, 20908], 25), (10902, [20906], 14), (10903, [20907], 12),
    ]
    letter = route["return_letter"]
    assert (letter["step"], letter["condition"], letter["trigger_verified"]) == (10020268, 1040140041, False)
    assert [t["next"] for t in letter["routes"]["F"] if t.get("choice")] == [2, 2]
    assert letter["routes"]["M"] == letter["routes"]["F"]
    catalog = source["rescue_catalog"]
    assert catalog["tape"]["id"] == 5 and catalog["tape"]["episode"] == 1100201
    assert len(catalog["samples"]) == 7
    contexts, scenes = catalog["contexts"], catalog["scenes"]
    excerpts = catalog["excerpts"]
    assert set(excerpts) == set(diagnostics.get("rescue_excerpts", {}).get("media", ()))
    assert not set(excerpts).intersection(r["media"] for t in evidence.values() for r in t["references"])
    assert set(scenes) == set(diagnostics.get("rescue_dialogues", {}).get("media", ()))
    assert not set(scenes).intersection(r["media"] for t in evidence.values() for r in t["references"])
    for side, count in (("M", 5), ("F", 6)):
        lunch = contexts["3019027"]["readings"][side]
        search = contexts["3019028"]["readings"][side]
        assert [r.get("speaker") for r in lunch] == ["Fairy", "Fairy", None]
        assert lunch[-1]["line_type"] == "option" and len(search) == count
        assert not any(r.get("speaker") for r in search)
        assert search[-2]["line_type"] == "option" and search[-1]["address"] == [1, 0]
        page = pages[f"season-history-{side}.md"]
        body = page.split('id="rescue-order"')[1].split("\n## ", 2)[1]
        assert "EX_" not in body and "False" not in body and "录像带解锁目标" not in body
        assert "展开秘闻的 15 个连续目标" in body
        peer = "铃" if side == "M" else "哥哥"
        assert body.count(f"和{peer}聊一聊进货的事") == 2 and f"15. 和{peer}聊一聊" in body
        assert "7. 去临街出口看看\n8. 回家想办法搜索铃的行踪" in body
        assert body.count("听说妹妹已经平安回来了是吗？") == 1
        assert body.count("强运保佑的店主") == 1 and "旧主线和代理人秘闻" in body
        assert f"搜索铃的计划 · {count} 行" in body and "按计划，两位会在拉面店就餐" in body
        assert ("作为主人最信赖的亲人" in body) == (side == "F")
        if excerpts:
            assert all(s["lines"]["F"] == s["lines"]["M"] for s in excerpts.values())
            assert [len(s["lines"][side]) for s in excerpts.values()] == [9, 5, 2, 10, 5, 1, 6, 5]
            rows = excerpts["perform:3019032"]["lines"][side]
            assert [(r.get("choice"), r["address"]) for r in rows[4:7]] == [
                (1, [0, 7]), (2, [0, 7]), (None, [1, 0]),
            ]
            assert body.count("把消息匿名发送") == 2 and body.count("受灾亲历者的目击情报") == 1
            assert "录像带纸盒里插着一张字条：「笨蛋哥哥，太慢了！」" in body
            assert "立刻出发" in body and "好，那就辛苦你了！" in body
        if scenes:
            assert [len(s["lines"][side]) for s in scenes.values()] == [9, 15, 1]
            assert all(s["lines"]["F"] == s["lines"]["M"] for s in scenes.values())
            rows = scenes["perform:1019002"]["lines"][side]
            assert [(r["depth"], r.get("choice"), r.get("speaker")) for r in rows[5:10]] == [
                (0, 1, None), (1, None, "哲"), (0, 2, None), (1, None, "哲"), (0, None, "妮可"),
            ]
            assert rows[6]["text"] == rows[7]["text"] and rows[6]["line_id"] != rows[7]["line_id"]
            assert rows[9]["address"] == [2, 1] and body.count("好，那先离开空洞。") == 1
            assert "> **哲**　我当然信得过你们…除了借钱。" in body
            assert "回到了六分街" in body and "Chat_ChapterTGS_25_11" not in body


def _check_history_guides(source, evidence, pages, diagnostics):
    guide = source["guide_scripts"]
    groups = guide["groups"]
    current = diagnostics["city_tutorials"].get("season_guides")
    assert not guide["trigger_verified"] and not guide["historical_order_verified"]
    assert source["coverage_guides"] == dict(groups=21, configurations=35, nodes=257, tips=118,
                                              words=150 if current else 0, retained_only=[28, 30, 141],
                                              required_steps=11, opening_steps=14, dialogue_lines=21)
    assert {g for g, row in groups.items() if not row["current"]} == {"28", "30", "141"}
    assert {step: [g["group"] for g in row["guide_checks"]] for step, row in evidence.items()
            if "guide_checks" in row} == {
        10020073: [8], 10020187: [53], 10020191: [71], 10021122: [97], 10021123: [30],
        10021133: [73], 10021164: [72], 10021166: [141], 10021174: [54], 10021184: [80], 10021204: [202],
    }
    assert [g["group"] for g in evidence[10020102]["guide_openings"]] == [18, 147]
    assert "guide_checks" not in evidence[10020102]
    assert {r["expression"] for r in evidence[4025205]["guide_openings"]} == {"1040140338", "1040140338|1040141008"}
    assert groups["72"]["pages"] == groups["73"]["pages"]
    assert groups["72"]["paths"][0]["steps"] == [10021162, 10021163, 10021164]
    assert groups["73"]["paths"][0]["steps"] == [10020237, 10020242, 10021133]
    assert groups["73"]["scripts"][0]["nodes"][0]["end_flag"] and len(groups["73"]["scripts"][0]["nodes"]) == 5
    assert groups["28"]["scripts"][0]["force_end"] and not groups["28"]["required"]
    assert groups["30"]["required"][0]["versions"] == ["1.1", "1.2", "1.3"]
    assert [row["tip"] for row in groups["71"]["scripts"][0]["nodes"]] == [
        20007101, 20007102, 20007104, 20007103, 20007106,
    ]
    assert groups["71"]["matching_text"] == ["2.4", "2.5"]
    assert groups["54"]["scripts"][1]["nodes"][3]["next_key"] == "20005405"
    assert "20005405" not in guide["text"]
    assert all(set(d["routes"]) == {"F", "M"} and not d["trigger_verified"]
               for group in groups.values() for d in group["dialogue"])
    assert all(("highlights" in n) == bool(current) for g in groups.values()
               for s in g["scripts"] for n in s["nodes"])
    section = pages["season-guides.md"]
    assert section.count('id="interface-') == 21 and "LAYOUT_" not in section and "{M#" not in section
    assert "1130100015" not in section and "DoubleElitePage" not in section
    for title, chain in (("罗兰的区域巡防", [10020190, 10020191, 10020185]),
                         ("奥菲莉亚的恶名狩猎", [10020237, 10020242, 10021133, 10021134])):
        item = section.split(f"## {title}\n", 1)[1].split("\n## ", 1)[0]
        for side in "FM":
            assert [int(k) for k in re.findall(rf"season-history-{side}.md#history-(\d+)", item)] == chain
    assert ("未保存这些界面提示" in section) != bool(current)
    for side in "FM":
        body = pages[f"season-history-{side}.md"]
        assert "season-guides.md#interface-71" in body and "军方提供的补给清单在这里" not in body
        assert f"season-history-{side}.md#history-10020190" in section
    if current:
        assert section.index("别忘了关注「特殊技巧」") < section.index("军方提供的补给清单在这里")
        assert "键鼠操作" in section and "点击「发消息」并完成引导" in section


def _check_store_evidence(source, evidence, pages):
    records = source["store_checks"]
    assert not records["trigger_verified"] and not records["historical_call_verified"]
    desk = records["desk"]
    assert desk["steps"] == [10021139, 10021140, 10021141] and len(desk["versions"]) == 19
    assert desk["alternative"] == [225050104, 225050105, 225050106] and len(desk["alternative_versions"]) == 7
    assert [r["default_available"] for r in desk["openings"]] == [True, True, False]
    assert desk["window"] != desk["same_title"] and not desk["video_playback_verified"]
    assert not evidence[10021140]["references"] and not evidence[10021140]["interface"]["trigger_verified"]
    assert not records["stores"]["quest_sound_verified"] and not records["stores"]["repeat_entry_verified"]
    garage = records["stores"]["garage_route"]
    assert [row["steps"][0] for row in garage["paths"]] == [10021160, 10021210, 10021182]
    assert [r["detail"] for r in garage["guide_variants"]] == [[3], [2, 3, 4]]
    assert garage["opening"][-1]["maintenance"] is None and garage["opening"][-1]["portal"] == "1040140212"
    assert [r["enabled"] for r in garage["destinations"]] == [False, True]
    assert not garage["quest_write_verified"] and not garage["repeat_entry_verified"]
    assert [r["nodes"] for r in garage["journey"]] == [[1010311, 1010312], [1010312, 1010311]]
    for side in "FM":
        assert 'id="garage-order"' in pages[f"season-history-{side}.md"]
    assert "1.1 和 1.2" in pages["season-guides.md"] and "结束标记从末项" in pages["season-guides.md"]
    dialogue = desk["dialogue"]
    assert dialogue["reporting"]["current_checked"] == bool(source["transition_configurations"])
    assert not dialogue["reporting"]["caller_verified"] and dialogue["alternate_arrival"]["step"] == 225050102
    assert dialogue["front"]["disabled"] == [10233] and dialogue["front"]["destinations"] == [10170]
    guide = pages["season-guides.md"].split("## 式舆防卫战的作战桌\n", 1)[1].split("\n## ", 1)[0]
    assert "稳定节点和剧变节点" in guide and "30120042" not in guide
    for side in "FM":
        assert [r["at"] for r in dialogue["introduction"]["one_of"][side]] == [[8, 1], [10, 1]]
        assert [int(k) for k in re.findall(rf"season-history-{side}.md#history-(\d+)", guide)] == desk["steps"]
        assert f"season-history-{side}.md#detour-225050101" in guide
        section = pages[f"season-history-{side}.md"].split('id="history-10021139"', 1)[1].split(
            'id="history-10021140"', 1)[0]
        assert section.index("可靠的外援") < section.index("报到") < section.index("食堂能不能提前开门")
        assert ("本包缺少当前转场配置" in section) != dialogue["reporting"]["current_checked"]
        assert "season-guides.md#defense-desk" in section


def _check_visit_chats(evidence, pages):
    chats = evidence[4025207]["visit"]["chats"]
    assert "visit" not in evidence[4025208] and not evidence[4025208]["references"]
    assert not chats["trigger_verified"] and not chats["historical_call_verified"] and not chats["state_write_verified"]
    assert len(chats["matching_registration"]) == 7
    first, other, money, last = chats["scenes"]
    assert [s["object"] for s in chats["scenes"]] == [900118, 900118, 900153, 900124]
    assert [s["step"] for s in chats["scenes"]] == [10050014, 10050014, 10050063, 10050020]
    assert [s["media"] for s in chats["scenes"]] == [[30040039], [30040040], [30040519], [30040050, 30040520]]
    assert first["scripts"][0]["matching_registration_and_text"] == ["2.5"]
    assert all(len(s["matching_registration_and_text"]) == 7 for g in (other, money, last) for s in g["scripts"])
    assert len(last["lines"]) == len(other["lines"]) == 1
    assert [int(r["source_key"][-2:]) for r in first["lines"]] == [1, 2, 3, 5, 6, 4, 7, 8, 9, 10, 11]
    assert [int(r["source_key"][-2:]) for r in money["lines"]] == [2, 3, 4, 5, 6, 7, 9, 8, 10]
    lines = [r for s in chats["scenes"] for r in s["lines"]]
    assert len({r["source_key"] for r in lines}) == len(lines) == 22
    assert sum(r["speaker"] == "安比" for r in lines) == 15
    assert all((r["speaker"] is None) == bool(r["choice"]) for r in lines)
    assert money["lines"][-1]["boundary"] and first["scripts"][0]["trust"] == [[2, 0, 101011]]
    assert [r["script_request"] for r in chats["tips"]] == [True, False]
    assert [r["transition"] for r in chats["tips"]] == [50020, 10322]
    assert all("step" not in t for t in chats["tips"] if not t["script_request"])
    for side in "FM":
        body = pages[f"season-history-{side}.md"]
        assert f"season-history-{side}.md#history-4025207" in pages["city-choices.md"]
        text = body.split("<summary>阅读安比在玩具店旁的对话</summary>")[1].split("</details>")[0]
        assert all(text.count(r["text"]) == 1 for r in lines)
        assert text.count(chats["tips"][0]["text"]) == 1 and chats["tips"][1]["text"] not in text
        assert [text.index(r["text"]) for r in lines] == sorted(text.index(r["text"]) for r in lines)
        assert "Hamburger:true" in body and "仅列一次" in text
        assert money["lines"][0]["text"] not in pages[f"Chapter03-{side}.md"]


def _check_chapter3_history(source, materials, tasks):
    chapter = source["chapter3"]
    tower = chapter["investigation"]
    opening, audio = source["assessment"]["chapter3_replays"]
    for r in (opening, tower["replay"], audio):
        assert r["versions"] == list(source["snapshots"])
        assert r["scope"] == "replay_catalog" and r["order_verified"] and not r["playback_call_verified"]
        assert not r["trigger_verified"] and not r["route_transition"]["runtime_status_write_verified"]
        assert not any(e["runtime_status_write_verified"] for e in r["route_edges"])
        assert all(e["matching_samples"] == list(source["counts"]) for e in r["entries"])
    assert opening["route_transition"]["previous"] == [4025210, 4025212]
    assert audio["route_steps"] == [10020324, 10020325, 10020326, 10020327]
    assert audio["route_transition"]["next"] == [10020331]
    assert [e["title"] for e in audio["entries"]][-2:] == ["数据读取", "牲鬼"]
    assert opening["entries"][1]["comic"]["marker_count"] == 26
    assert audio["entries"][-1]["comic"]["marker_count"] == 29
    assert [s["level"] for g in chapter["opening"]["variants"] for s in g["sources"]] == [34, 30, 1, 1]
    assert not chapter["opening"]["direct_path"] and chapter["opening"]["parent"] == 40252
    prompt = chapter["independent_audio"]
    assert prompt["window"] == tasks[10020332]["window"]
    assert prompt["unlock_condition"] == audio["condition"] == 1140140088
    assert not prompt["repeated_playback_verified"] and not prompt["state_write_verified"]
    welcome = chapter["welcome"]
    assert welcome["aliases"] == ["perform:30310033"] and welcome["bound_side"] == "M"
    assert not welcome["order_verified"] and not welcome["trigger_verified"]
    assert chapter["lines"][welcome["media"]]["F"][0] == [0, 2]
    assert chapter["lines"][welcome["media"]]["M"][0] == [0, 3]
    assert chapter["objectives"]["10020325"]["objects"][0]["interactions"][0]["name"] == "交谈"
    assert tower["board"]["before"] == [10300030] and tower["board"]["hooks"] == [1030220]
    assert tower["board"]["typed_versions"][-1] == "2.5"
    assert [v["configuration"]["matches_current"] for v in tower["variants"]] == [False, True]
    assert tower["order_verified"] and not tower["historical_call_verified"] and not tower["trigger_verified"]
    assert [w["required_interactions"] for w in tower["writes"]] == [[50], [91, 157]]
    assert [w["write"] for w in tower["writes"]] == [54, 163]
    assert tower["separate"] == [504030104, 504030105, 504030106]
    calls = tower["calls"]
    assert [int(c["media"].split(":")[1]) for c in calls] == [
        80000005, 5030001, 30380007, 61000032, 30380008, 61000031,
        61000033, 30380009, 61000034, 10300030, 5030002, 10300040,
    ]
    assert [c["node"] for c in calls if c.get("macro_interaction")] == [11]
    assert [c["node"] for c in calls if c.get("current_call_verified")] == [11, 18, 33, 61, 84, 110, 117, 40]
    assert [c["predecessors"][0]["proof"]["kind"] for c in calls[3:10]] == ["finish"] * 6 + ["checkpoints"]
    assert materials["perform:30380007"]["matching_registration_and_text"] == ["1.4", "1.7", "2.0", "2.4", "2.5"]


def _check_historical_levels(source, evidence, refs):
    registrations = {r["mission"]: r for r in source["level_registrations"]}
    assert len(registrations) == 6 and len(source["mission_variants"]) == 11
    assert source["level_controls"] == [5030101, 5030121, 5030131]
    same = ["1.4", "1.7", "2.0", "2.4", "2.5"]
    for mission in (10010201, 10019810, 10019811):
        item = registrations[mission]
        assert item["no_direct_group"] == ["1.1", "1.2", "1.3"]
        assert item["complete_samples"] == same and item["versions"][-1] == "3.2"
        assert not item["historical_call_verified"]
    for key in (10020261, 10020264):
        battle, = evidence[key]["battles"]
        assert battle["matching_city_condition"] == ["1.1", "1.3", *same]
        assert battle["matching_configuration"] == same
    assert [x["id"] for x in registrations[10019810]["row_ids"]] == [267, 275]
    assert not registrations[19900101]["no_direct_group"]
    boards = {r["mission"]: r for r in source["board_checks"]}
    assert boards[10019810]["typed_links"] == [] and len(boards[10019810]["candidates"]) == 3
    assert boards[10019811]["typed_links"] == [{"event": 106030804, "hooks": [1981116]}]
    agent = evidence[10020146]["post_battle"]
    assert agent["hooks"] == [1020906, 1980120] and agent["media"] == "perform:1511025"
    assert agent["typed_versions"] == ["1.7", "2.0", "2.1", "2.2", "2.3", "2.4", "2.5"]
    assert agent["other_event"] != agent["event"] and not agent["trigger_verified"]
    for _, ref in refs:
        if ref["category"] == "level_call":
            assert ref["matching_level_and_text"] == [v for v in ref["matching_samples"] if v in same]
        if ref["category"] in ("historical_replay", "battle_playlist"):
            assert ref["configuration_versions"] == ["1.1", "1.2", "1.3"]
            assert ref["matching_samples"] == ["1.1", "1.3"] and not ref["current_call_verified"]
    assessment = source["assessment"]
    assert len(assessment["pairs"]) == 10 and assessment["after_detour"] is None
    assert assessment["pairs"][-1]["alternative"] == 225040115
    assert assessment["entries"][0]["variants"][-1]["steps"] == [10021200, 225040106]
    assert assessment["entries"][1]["variants"][-1]["steps"] == [10021203, 225040109]
    assert all(item["level_asset"] is None for item in assessment["entries"])
    assert assessment["battle"]["before"] == ["perform:5019006", "perform:10090005"]
    assert assessment["battle"]["after"] == [] and len(assessment["replays"]) == 8
    assert not assessment["battle"]["order_verified"]
    assert [i["targets"] for i in assessment["shared_goals"]] == [[201051], [201093, 201094]]
    assert len(evidence[10021113]["references"]) == 6
    assert evidence[10021210]["references"][0]["peer"] == 10021160


def _check_other_routes(target, pages, diagnostics):
    def read(name):
        return [json.loads(line) for line in (target / f"{name}.jsonl").read_text(encoding="utf8").splitlines()]

    paths = read("season-branches")
    tasks = {t["step"]: t for group in paths for t in group["tasks"]}
    main = {k for ch, *_ in CHAPTERS for row in read(ch + "-route") for k in row["steps"]}
    assert len(paths) == 56 and len(tasks) == sum(len(g["steps"]) for g in paths) == 167
    assert len(main) == 424 and main.isdisjoint(tasks)
    city = {t["step"]: t for t in read("city-tasks")}
    assert main | tasks.keys() == set(city)
    assert {k for k, t in city.items() if "outside_route" in t} == tasks.keys()
    assert sum("branch" in t for t in city.values()) == 52
    assert all(type(t["branch"]) is int for t in city.values() if "branch" in t)
    for group in paths:
        assert group["steps"] == [r["step"] for r in group["tasks"]]
        for before, after in zip(group["tasks"], group["tasks"][1:]):
            assert before["city_path"]["next"] == [after["step"]]
            assert after["city_path"]["previous"] == [before["step"]]
    report = read("season-reading-report")[0]["totals"]
    assert report["archive_exact_chapters"] == report["available_chapters"] == len(CHAPTERS)
    _check_reading_decisions(read, report, pages)
    _check_history(read("season-history"), pages, tasks, report, diagnostics)
    mixed = diagnostics.get("season_access", {}).get("mixed_tasks")
    assert (report["branch_steps_read"], report["branch_state_reads"], report["branch_pairs"]) == (
        (36, 105, 5) if mixed else (35, 92, 5)
    )
    assert report["branch_mixed_reads"] == (13 if mixed else 0)
    assert (report["branch_city_calls"], report["branch_level_calls"]) == (2, 6)
    access = diagnostics.get("season_access", {}).get("status") == "checked"
    defaults = diagnostics.get("season_conditions", {}).get("defaults")
    times = diagnostics.get("season_conditions", {}).get("time_events")
    assert (report["branch_time_steps"], report["branch_time_reads"]) == ((12, 19) if times else (0, 0))
    if defaults:
        assert report["branch_default_steps"] == 34 and report["branch_default_reads"] == 9
        assert report["branch_default_pairs"] == 3
        assert report["branch_steps_with_state_reads"] == (48 if access else 45) + (6 if times else 0)
        assert {t["step"] for t in tasks.values() for o in t.get("default_objects", ()) if o.get("next_target")} == {
            10021111, 10021139, 10021205,
        }
        assert all(o["trigger_verified"] is False for t in tasks.values() for o in t.get("default_objects", ()))
    else:
        assert report["branch_steps_with_state_reads"] == (6 if times else 0) + (
            46 if mixed else 45 if access else 41 if "season_conditions" in diagnostics else 35
        )
    assert (report["branch_level_routes"], report["branch_level_changes"]) == (5, 10)
    assert report["branch_parallel_differences"] == 2
    assert report["branch_parallel_progress"] == (2 if access else 0)
    if access:
        assert (report["branch_access_steps"], report["branch_access_checks"], report["branch_access_mixed"]) == (14, 63, 3)
        (achievement,) = tasks[10020266]["access_checks"]
        assert achievement["reader"] == 1005003 and achievement["alternatives"] == [1203670116]
        assert achievement["title"]["text"] == "家人" and not achievement["trigger_verified"]
        assert [r["reader"] for r in tasks[10020203]["access_checks"]] == [1000810, 1000820]
        assert tasks[10021207]["parallel_progress"]["peers"] == [225040113, 225040114]
        assert tasks[10021207]["parallel_progress"]["steps"] == [10021207, 10021208]
        desk = tasks[10021139]["parallel_progress"]
        assert desk["steps"] == [10021139, 10021140, 10021141]
        assert desk["peers"] == [225050104, 225050105, 225050106]
        assert desk["completion"]["id"] == 30120042 and desk["completion"]["arguments"] == "ID:43"
        lock = next(x for x in tasks[10021139]["access_checks"] if x["source"] == "LockTipConfig")
        assert lock["mixed"] and "alternatives" not in lock and [p["value"] for p in lock["parameters"]] == [40, 40]
        assert tasks[10020151]["menu_references"][0]["mission"] == 10019801
        assert tasks[10021183]["menu_references"][0]["title"]["text"] == "见习绳匠"
    assert tasks[10021140]["objects"][0]["shared_labels"] == [15001103]
    assert "式舆防卫战（报刊亭）" not in pages["Chapter02-review.md"]
    assert "式舆防卫战（共用交互标签 15001103）" in pages["Chapter02-review.md"]
    assert tasks[10021111]["parallel_difference"]["between"] == [10021112, 10021123, 10021113, 10021114, 10021160]
    assert tasks[10021176]["parallel_difference"]["relation"] == "separate_chains"
    assert tasks[10021176]["parallel_difference"]["destination_previous"] == [10021188]
    for side in "FM":
        page = pages[f"season-branches-{side}.md"]
        start = page.index('id="objective-10021111"')
        end = page.find('id="objective-', start + 10)
        section = page[start:end if end >= 0 else None]
        assert "本线到达下一个共用目标前的步骤" in section
        assert re.findall(r"\(#objective-(\d+)\)", section)[:5] == ["10021112", "10021123", "10021113", "10021114", "10021160"]
        start = page.index('id="objective-10021176"')
        end = page.find('id="objective-', start + 10)
        section = page[start:end if end >= 0 else None]
        assert "本线的另一段任务" in section
        assert re.findall(r"\(#objective-(\d+)\)", section) == ["10021188", "10020180"]
    assert tasks[10020180]["parallel_missions"][0]["rule"]["expression"] == "1191750001|1140140040"
    levels = {k: t["level_routes"][0] for k, t in tasks.items() if t.get("level_routes")}
    assert {k: v["level"] for k, v in levels.items()} == {
        10020180: 5010101, 10020203: 5040104, 10020243: 5000001, 10020261: 5040110, 10020303: 5000002,
    }
    assert {k for k, v in levels.items() if v["completion"]} == {10020203, 10020243, 10020261}
    assert [(p["value"], p["area"], p["activation"].get("write")) for p in levels[10020180]["path"]] == [
        (1, 501010101, None), (2, 501010102, 80), (3, 501010103, 68),
    ]
    assert levels[10020180]["separate"] == [501010104, 501010105] and not tasks[10020180]["battles"]
    assert levels[10020261]["separate"] == [504011004, 504011005]
    assert all(not v["city_trigger_verified"] for v in levels.values())
    assert report["branch_repeated_goals"] == 4
    assert report["branch_review_comparisons"] == 4
    staged = "season_staging" in diagnostics
    assert (report["branch_candidate_steps"], report["branch_perform_candidates"]) == (
        (16, 32) if staged else (17, 33)
    )
    if not staged:
        assert [c["media"] for c in tasks[10021203]["perform_candidates"]] == ["perform:801013001"]
    assert not tasks[10021107]["context_only"]
    (conflict,) = tasks[10021107]["perform_candidates"]
    assert conflict["media"] == "perform:3010075" and conflict["reason"] == "position_conflict"
    assert [conflict["routes"][s]["tag"] for s in "FM"] == [201023, 201022]
    assert all(o["named_steps"] == [10020174] for o in conflict["objects"])
    for k, row in tasks.items():
        candidates = row.get("perform_candidates", ())
        assert candidates == city[k]["outside_route"].get("perform_candidates", ())
        assert len({x["media"] for x in candidates}) == len(candidates)
        assert not {x["media"] for x in candidates}.intersection(row["context_only"])
        assert all(not x["trigger_verified"] and not x["order_verified"] for x in candidates)
    assert (report["branch_replay_tapes"], report["branch_replay_episodes"], report["branch_replay_entries"]) == (1, 3, 8)
    assert (report["level_interval_per_route"], report["level_one_sided_per_route"]) == (60, 53)
    assert report["review_tasks"] == 531 and report["review_scenes"] == 89
    assert sum(bool(t.get("objective_text")) for t in tasks.values()) == 166
    assert all(t["state_evidence"]["boundary"] != "explicit_incoming" for t in tasks.values())
    assert "state_gate" not in tasks[10020073]["evidence"]
    assert tasks[10020261]["jump_only"] == [1020201]
    assert tasks[10020264]["jump_only"] == [1020202]
    assert tasks[10020203]["journey_milestones"][0]["journey"] == 1020203
    assert tasks[10020255]["letters"][0]["group"] == tasks[10020255]["paired_check"]["group"] == 10902
    assert tasks[10020270]["available_letters"][0]["group"] == 10501 and not tasks[10020270]["letters"]
    assert tasks[4025206]["invitations"][0]["terminal"] == 20001414
    assert tasks[4025207]["paired_check"]["steps"] == [10050014, 10050063, 10050020]
    assert tasks[4025207]["city_path"]["next"] == [4025208, 4025209]
    assert "review_comparisons" not in tasks[4025208] and "review_comparisons" not in tasks[4025212]
    assert [s["media"] for s in tasks[4025205]["review_comparisons"]] == [
        "perform:30205092", "perform:30205093", "perform:30205094",
    ]
    assert [s["media"] for s in tasks[4025209]["review_comparisons"]] == ["perform:30205095"]
    assert not tasks[4025205]["context_only"] and not tasks[4025209]["city_script_order"]
    assert [tasks[k]["paired_check"]["group"] for k in [10021184, 10021174]] == [80, 54]
    promotion, = [g["promotion_order"] for g in paths if "promotion_order" in g]
    assert promotion["steps"] == [10021193, 10021192, 10021184, 10020243, 10021173, 10021174]
    assert promotion["mission"]["step"] == 19900101 and promotion["battle"] == 5000001
    assert not promotion["trigger_verified"] and not promotion["runtime_order_verified"]
    for side, role in promotion["roles"].items():
        assert [s["lines"] for s in role["scenes"]] == [2, 5, 4, 8]
        assert [s["join"] for s in role["scenes"] if "join" in s] == [[2, 1], [1, 0]]
        page = pages[f"season-branches-{side}.md"].split('id="branch-10021193"', 1)[1].split('id="branch-', 1)[0]
        assert page.index("准备回家商量") < page.index("进入「个人信息」") < page.index("参加晋升考核")
        assert page.index("参加晋升考核") < page.index("晋升后的奖励") < page.index("驱动盘插槽")
        assert page.count("应该没什么问题") == 1 and "收集「空洞观测数据」" not in page
    assert [a["next"] for a in tasks[10021201]["paired_check"]["alternatives"]] == [10021201, 225040107]
    assert "related_tapes" not in tasks[10021113] and "related_tapes" not in tasks[10021201]
    (tape,) = tasks[10021202]["related_tapes"]
    assert tape["scope"] == "replay_only" and not tape["trigger_verified"]
    assert tape["alternatives"] == [10021202, 225040108]
    assert [e["episode"] for e in tape["episodes"]] == [12215101, 12215102, 12215103]
    assert tape["return_points"]["quest"] == 122811101
    assert [(p["start"], p["check"], p["after"]) for p in tape["return_points"]["paths"]] == [
        (10021200, 10021201, 10021202), (225040106, 225040107, 225040108),
    ]
    positions = [pos for e in tape["episodes"] for pos in e["entries"]]
    assert [pos["entry"]["media"] for pos in positions] == [
        f"perform:{n}" for n in (10090001, 10090002, 10090003, 5019005, 10090004, 5019006, 10090005, 10090006)
    ]
    assert [p["position"] for p in positions] == [0, 1, 0, 1, 2, 0, 1, 2]
    assert all(not pos["trigger_verified"] for pos in positions)
    assert [pos["kind"] for pos in positions].count("Video") == 2
    assert not tasks[10021202]["context_scenes"] and not tasks[10021202]["city_script_order"]
    assert tasks[10020332]["window"]["after"] == 10020400 and tasks[10020400]["city_path"]["next"] == [4030102]
    assert "paired_check" not in tasks[10021204] and "paired_check" not in tasks[10020278]
    assert tasks[4070206]["evidence_boundary"] == "task_and_scene"
    (flow,) = tasks[4070206]["city_script_order"]
    first, last = flow["calls"]
    assert [first["node"], last["node"]] == [38, 18] and last["after"]["node"] == 38
    assert last["approaches"][0][0]["tests"][0]["radius"] == 4
    assert last["script_exit"]["node"] == 22 and tasks[4070206]["search"]["camera"]["spawn"] == 41
    assert tasks[4070206]["shared_scene"]["main_step"] == 4070205
    repair = tasks[4070305]["context_scenes"][0]["facts"]["city_context"]["game_state"]
    assert [v["value"] for v in repair["results"]] == [1, 0]
    assert [v["object"] for v in repair["results"][0]["visibility"]] == [600703010, 600703018]
    assert not repair["results"][1]["visibility"]
    assert tasks[10020176]["context_only"] == ["perform:3010068"]
    assert tasks[10020177]["context_only"] == ["perform:3010069"]
    assert tasks[10020176]["family_order"]["media"] == ["perform:3010068", "perform:3010069"]
    assert not tasks[10020176]["family_order"]["trigger_verified"]
    assert "family_order" not in tasks[10020155] and not tasks[10020155]["context_only"]
    assert not tasks[10021107]["context_only"]
    (shepherd,) = tasks[10020173]["context_evidence"]
    assert shepherd["media"] == "perform:30100033" and shepherd["target_values"] == [2328]
    (actor,) = shepherd["actions"]
    assert (actor["action"], actor["peer"], actor["next"], actor["peer_next"]) == (
        "shared_actor", 225040102, 10021107, 225040104,
    )
    reviewed = {r["step"]: r for r in read("Chapter01-task-review") if r["record_type"] == "task"}
    assert reviewed[10020173]["scene_media"] == ["perform:30100033"]
    assert reviewed[10020173]["evidence"]["dialogue"] == "scene_context_only"
    assert not reviewed[10020173]["trigger_verified"]
    assert report["branch_alternate_entries"] == (2 if staged else 0)
    if staged:
        assert tasks[10021203]["context_only"] == ["perform:801013001"]
        assert not tasks[10021203]["city_script_order"]
        assert reviewed[10021203]["scene_media"] == ["perform:801013001"]
        assert not reviewed[10021203]["trigger_verified"]
        (exam,) = tasks[10021203]["context_scenes"]
        change, = exam["facts"]["city_context"]["actions"]
        assert change["action"] == "actor_exit" and change["at"] == [0, 10]
        assert (change["hidden"]["tag"], change["value"]) == (600101001, 102202)
        assert change["previous"] == 10021202 and change["following"] == 10021204
        assert change["distance"] == 0.718
        for side in "FM":
            for shared_step in (10021110, 10021111, 10021114, 10021205, 10021206, 10021208, 10021209):
                page = pages[f"season-branches-{side}.md"]
                start = page.index(f'id="objective-{shared_step}"')
                end = page.find('id="objective-', start + 10)
                section = page[start:end if end >= 0 else None]
                assert "更直接的场景线索见" in section
                assert "(#objective-10021203)" in section
        arrivals = tasks[10020173]["alternate_entries"]
        assert {e["media"] for e in arrivals} == {"perform:30100307", "perform:30100308"}
        assert tasks[10020173]["context_only"] == ["perform:30100033"]
        for entry in arrivals:
            proof = entry["facts"]["other_entry"]
            assert proof["step"] == 225040101 and proof["action"]["following"] == 225040102
            assert proof["context_only"] and not proof["trigger_verified"]
            assert proof["action"]["position"] == "Workshop_PlayerPos_225040101_1"
            assert {o["tag"] for o in proof["action"]["shown"]} == {201113, 201114, 201115}
            assert [proof["action"]["roles"][s]["reply"]["name"] for s in "FM"] == ["哲", "铃"]
    (group,) = [row for row in paths if "rescue" in row]
    assert group["rescue"]["between"] == [10020258, 10020262, 10020265, 10020263]
    assert [v["state"] for v in group["rescue_comparison"]["missions"]] == [2, 2]
    assert group["rescue_comparison"]["detached"] not in group["rescue_comparison"]["steps"]
    first_battle, second = (tasks[k]["battles"][0] for k in (10020261, 10020264))
    assert [b["event"] for b in (first_battle, second)] == [5040110, 106030808]
    assert first_battle["ordered"] and [s["facts"]["level"]["node"] for s in first_battle["scenes"]] == [
        38, 39, 39, 22, 54,
    ]
    assert [s["media"] for s in second["scenes"]] == ["perform:3019019"]
    scenes = [s for t in tasks.values() for s in t["context_scenes"]]
    for scene in scenes:
        assert scene["facts"]["city_context"]["context_only"] and not scene["facts"]["city_context"]["trigger_verified"]
    if "rescue_city" in diagnostics:
        rescue = diagnostics["rescue_city"]["media"]
        elfy = "perform:3019003" in rescue
        shepherd = "perform:3019002" in rescue
        fairy = "perform:3019007" in rescue
        assert len(scenes) == report["branch_context_scenes"] == 12 + elfy + shepherd + fairy + staged
        if elfy:
            assert tasks[10020255]["context_only"] == ["perform:3019003"]
            assert not reviewed[10020255]["direct_calls"] and not reviewed[10020255]["trigger_verified"]
        assert tasks[10020258]["context_evidence"][0]["target_values"] == []
        assert tasks[10020258]["context_evidence"][0]["actions"][0]["relation"] == "position_and_name"
        assert tasks[10020265]["context_evidence"][0]["target_values"] == [2177]
        assert [s["media"] for t in group["tasks"] for s in t["context_scenes"]] == [
            f"perform:{n}" for n in (3019001, 3019002, 3019005, 3019006, 3019003, 3019007, 3019020, 3019011, 3019012, 3019013)
            if f"perform:{n}" in rescue
        ]
    if "season_conditions" in diagnostics:
        assert (report["branch_interface_steps"], report["branch_interface_checks"]) == (16, 44)
        assert report["branch_shared_activations"] == 4 and report["branch_commission_paths"] == 3
        assert tasks[10021192]["commission_path"]["steps"] == [10021192, 10021184, 10020243]
        assert tasks[10021193]["completion_operand"]["value"] == 20
        assert sum(t.get("completion_operand", {}).get("value") == 1 for t in tasks.values()) == 95
    assert (report["branch_parallel_steps"], report["branch_parallel_edges"]) == (20, 14)
    for side in "FM":
        page = pages[f"season-branches-{side}.md"]
        assert "未找到本步骤对应的显式状态写入路径" not in page
        assert page.count("<details>") == page.count("</details>")
        assert page.count("关联回放《「零」异事件》") == 1
        assert "禁区调查 → 神秘遭遇 → 领航追击" in page
        assert [len(p["scene"]["lines"][side]) for p in positions] == [20, 28, 12, 8, 32, 2, 13, 16]
        early, morning, invite = tasks[4025205]["review_comparisons"]
        assert [len(s["routes"][side]) for s in (early, morning, invite)] == [19, 3, 7]
        assert [r["source_key"] for r in early["lines"][side] if r["line_type"] == "loading"] == [
            "LoadingQuest_10323",
        ]
        assert [note for r in early["lines"][side] for _, note in r.get("after", ())
                if isinstance(note, dict) and "message" in note] == [{"message": 1025002}]
        assert tasks[10020176]["context_scenes"][0]["lines"][side][1]["speaker"] == ("哲" if side == "F" else "铃")
        if staged:
            assert "协会考官离场，蕾接话" in page
            assert len(exam["lines"][side]) == 17
            assert [r.get("speaker") for r in exam["lines"][side][6:9]] == ["协会考官", None, "蕾"]
            assert [len(e["lines"][side]) for e in arrivals] == [14, 15]
            for e in arrivals:
                assert [r["line_id"] for r in e["lines"][side]] == e["routes"][side]
                assert e["lines"][side][0]["speaker"] == "伊埃斯"
                assert {r["speaker"] for r in e["lines"][side] if r.get("speaker")} == {
                    "伊埃斯", "哲" if side == "F" else "铃",
                }
        assert [len(call["scenes"][0]["lines"][side]) for call in flow["calls"]] == [2, 5]
        for scene in [*scenes, *first_battle["scenes"], *second["scenes"]]:
            assert [r["line_id"] for r in scene["lines"][side]] == scene["routes"][side]
        if "rescue_city" in diagnostics:
            assert sum(len(s["lines"][side]) for t in group["tasks"] for s in t["context_scenes"]) == (
                55 + 7 * elfy + 7 * shepherd + 5 * fairy
            )
            if shepherd:
                rows = tasks[10020254]["context_scenes"][0]["lines"][side]
                assert [r["source_key"] for r in rows] == [f"TGS_Chat01_0{i}" for i in range(7)]
                assert [r.get("speaker") for r in rows if r.get("speaker")] == ["「牧羊人」"] * 5
            if fairy:
                rows = tasks[10020260]["context_scenes"][0]["lines"][side]
                assert [r.get("speaker") for r in rows if r.get("speaker")] == ["Fairy"] * 3
                assert tasks[10020260]["context_evidence"][0]["actions"][0]["relation"] == "device_speaker"
            scene = tasks[10020265]["context_scenes"][0]
            assert [r["source_key"] for r in scene["lines"][side]] == [
                *(f"TGS_Chat12_0{i}" for i in (1, 2, 3, 4, 6)),
                *(f"Chat_ChapterTGS_12_0{i}" for i in (1, 2, 3, 4)),
            ]


def _check_field_calls(plan, reading, count):
    scenes = [s for row in plan for b in row["blocks"] if b["kind"] == "level" for s in b["scenes"]]
    assert len(scenes) == count
    for side in ("F", "M"):
        actual = [r for r in reading if r["route"] == side and "level" in r]
        for record, scene in zip(actual, scenes, strict=True):
            proof = scene["facts"]["level"]
            assert record["context_only"] and record["conditional"]
            assert record["media"] == scene["media"] == proof["media"]
            assert record["level"] == {k: v for k, v in proof.items() if k not in {"path", "ports", "macro", "choice"}}
            if test := proof.get("choice") or proof.get("macro", {}).get("choice"):
                assert record["decision"]["level_check"] == dict(area=proof["area"], source=proof["node"], **test)
            assert record["placement"] == ("level_interval" if len(proof["bounds"]) == 2 else "level_one_sided")
            assert [r["line_id"] for r in record["lines"] if r.get("line_type") != "loading"] == scene["routes"][side]


def _check_reading_decisions(read, report, pages):
    assert report["decision_rows"] == 180 and report["conditional_exit_rows"] == 106
    rows = [r for ch, *_ in CHAPTERS for r in read(ch + "-reading")]
    for side in ("F", "M"):
        chosen = [r for r in rows if r["route"] == side and "decision" in r]
        assert len(chosen) == 90 and len({r["media"] for r in chosen}) == 86
        assert sum("confirm" in r["decision"] for r in chosen) == 30
        decisions = {r["media"]: r["decision"] for r in chosen}
        for row in chosen:
            value = row["decision"]
            assert not value["next_call_verified"]
            if option := value.get("option"):
                assert [line["line_id"] for line in row["lines"] if line.get("choice") == option["choice"]
                        and line["address"] == option["at"]] == [option["line_id"]]
            if bridge := value.get("continuation"):
                assert bridge["narration"] in [line["line_id"] for line in row["lines"]]
                assert [r["lines"][0]["line_id"] for r in rows if r["route"] == side
                        and r["media"] == bridge["media"]] == [bridge["first"]]
        assert len([v for v in decisions.values() if "continuation" in v]) == 8
        assert {t for t, v in decisions.items() if v.get("alternative_unbound")} == {
            "perform:806513015", "perform:806513017",
        }
        order = [e["kind"] for e in decisions["perform:30205073"]["selected"]]
        assert order == (["exit", "write"] if side == "F" else ["write", "exit"])
        assert "continuation" not in decisions["perform:30100112"]
        page = pages[f"Chapter01-route-{side}.md"]
        assert page.index("晚点再说　*暂不转场*") < page.index("**次日 · 查看声望晋升信息后**")
        assert "暂时不了　*后续对白未明确*" in pages[f"Chapter060-route-{side}.md"]
        _check_level_decisions([r for r in rows if r["route"] == side], report, pages, side)


def _check_level_decisions(rows, report, pages, side):
    checks = [r["decision"]["level_check"] for r in rows if "level_check" in r.get("decision", {})]
    collections = {r["media"]: r["collection"] for r in rows if "collection" in r}
    assert len(checks) * 2 == report["level_choice_rows"]
    assert len(collections) * 2 == report["collection_rows"]
    page = pages[f"Chapter03-route-{side}.md"]
    if not checks:  # Packages predating typed result and collection wires.
        assert not collections and "失败后可重试" not in page
        return
    assert len(checks) == 13 and len({(c["area"], c["source"]) for c in checks}) == 13
    assert all(c["key"] == "IsAccept" and c["retry"] for c in checks)
    assert {c["next_area"] for c in checks if "next_area" in c} == {
        504011102, 504010205, 504010603, 504020104, 504030203, 504030305,
    }
    games = {c["game"]: c for c in checks if "game" in c}
    assert {k for k, v in games.items() if v.get("failure_retry")} == {1000415, 1000420, 1000421, 1000426, 1000429}
    assert games[1000420]["on_success"]["media"] == "perform:30280014"
    assert games[1000421]["on_success"]["media"] == "perform:1020018"
    by_token = {r["media"]: r for r in rows}
    result = by_token["perform:1020018"]["game_result"]
    assert result["node"] == games[1000421]["on_success"]["node"]
    assert result["tests"][0]["success"] and result["tests"][0]["value"] == 1000421
    assert by_token["perform:30280009"]["between"]["peers"] == []
    assert set(by_token["perform:30280003"]["between"]["peers"]) == {40, 47}
    toys = [r["between"] for r in rows if r["media"] in {f"perform:303800{i}" for i in range(27, 32)}]
    assert [t["area_order"] for t in toys] == [1, 1, 1, 2, 2]
    assert [len(t["peers"]) for t in toys] == [2, 2, 2, 1, 1]
    for k, follow in ((1000430, "perform:30510079"), (1000431, "perform:30510080")):
        check = games[k]
        assert "failure_retry" not in check and "on_success" not in check
        ref, = next(r["level"]["after"] for r in rows if r["media"] == follow)
        assert (ref["game"], ref["node"], ref["callback"]) == (k, check["source"], check["finish"])
    assert collections.keys() == {"perform:2010007", "perform:30380024"}
    fuel = collections["perform:30380024"]["inputs"]
    assert [v["interact"] for v in fuel] == [96, 108, 120]
    assert [v["after"]["ids"] for v in fuel] == [[], [], [30380023]]
    assert page.index("这个就是以太燃料吧") < page.index("集齐以太燃料后") < page.index("我已经把燃料放好了")
    assert pages[f"Chapter050-route-{side}.md"].count("（离开）　*可再次交互*") == 2


def _check_city_readings(target, entries, pages):
    def load(chapter, suffix):
        return [json.loads(line) for line in (target / f"{chapter}-{suffix}.jsonl").read_text(encoding="utf8").splitlines()]

    groups = {
        "Chapter025": (51, 9, 32, 21, 81, 13),
        "Chapter03": (27, 21, 13, 16, 76, 9),
        "Chapter040": (54, 10, 48, 29, 116, 0),
        "Chapter050": (40, 7, 34, 21, 77, 11),
        "Chapter060": (67, 22, 38, 31, 132, 70),
    }
    tasks, scenes, positions = {}, {}, {}
    for ch, (steps, contexts, comparisons, sections, total, field_count) in groups.items():
        records = [r for r in load(ch, "review") if not r.get("route")]
        main = [r for r in records if r["record_type"] == "task"]
        local = [r for r in records if r["record_type"] == "scene"]
        assert (len(main), len(local)) == (steps, contexts)
        tasks.update({r["step"]: r for r in main})
        scenes.update({r["media"]: r for r in local})
        assert all(set(r["links"]) == {"F", "M"} for r in records)
        suggestions = [c for t in main for c in t.get("comparisons", [])]
        assert all(c["context_only"] and not c["trigger_verified"] for c in suggestions)
        assert len({s["media"] for c in suggestions for s in c["scenes"]}) == comparisons
        plan = load(ch, "route")
        assert len(plan) == sections
        ordered = [k for w in plan for k in w["steps"]]
        assert len(ordered) == len(set(ordered)) == steps + (ch == "Chapter03")
        windows = [s for w in plan for b in w["blocks"] if b["kind"] != "level" for s in b["scenes"]]
        assert len(windows) == total
        positions.update({s["media"]: s for s in windows})
        expected = [e for e in entries if e["chapter"] == ch]
        parts = load(ch, "reading")
        _check_field_calls(plan, parts, field_count)
        for side in ("F", "M"):
            page = pages[f"{ch}-route-{side}.md"]
            assert page.count("<details>") == page.count("</details>")
            route = [r for r in parts if r["route"] == side and r.get("placement") != "level_interval"
                     and r.get("placement") != "level_one_sided"]
            assert len(route) == total and all(r["context_only"] for r in route)
            assert [(r["archive"]["episode"], r["archive"]["position"], r["media"]) for r in route if "archive" in r] == [
                (r["episode"], r["position"], r["entry"]["media"]) for r in expected
            ]
            for r, src in zip(route, windows, strict=True):
                assert r["media"] == src["media"]
                assert [q["line_id"] for q in r["lines"] if q.get("line_type") != "loading"] == src["routes"][side]
                assert r["link"].startswith(f"{ch}-route-{side}.md#route-")
                assert page.count(f'id="{r["link"].split("#")[1]}"') == 1
                if not r["lines"]:
                    assert r["kind"] in ("Video", "Unknown") and r["missing"]
                if r["placement"] == "manual_review":
                    assert "direct_calls" not in r
    assert [r["step"] for r in tasks.values() if r["trigger_verified"]] == [4065148]
    assert all(v["context_only"] and not v["trigger_verified"] for v in scenes.values())
    assert tasks[4040161]["subtask_of"] == tasks[4040162]["subtask_of"] == 4040116
    assert tasks[4040161]["evidence"]["task_path"] == "subtask"
    assert tasks[4040130]["resume"]["scope"] == "step"
    assert tasks[4061001]["parent_name"] == "悠然插曲·金翅雀逃跑计划"
    assert tasks[4061001]["handoff"]["requires"] == 40601
    assert tasks[4061006]["relations"]["next"] == [4061016]
    visibility = tasks[4061006]["comparisons"][0]["shared_visibility"]
    assert visibility["shown"] == [100611136, 41120401]
    assert visibility["at"] == {"F": [2, 0], "M": [2, 0]}
    assert tasks[4060117]["commissions"][0]["listed"] is False
    assert tasks[4060117]["journey_milestones"][0]["activation"]["scope"] == "mission"
    assert tasks[4060112]["journey_milestones"][0]["completion"]["scope"] == "step"
    assert tasks[4060112]["journey_milestones"][0]["completion"]["condition"] != 1040140439
    assert tasks[4060124]["unresolved_entries"][0]["archive_id"] == 1221050705
    assert positions[None]["facts"]["gap"]["position"] == 4
    assert positions["perform:10500090"]["facts"]["battle_link"]["tasks"] == [4060112]
    assert positions["perform:10500090"]["facts"]["replay"]["replay_gate"] == 4060111
    assert positions["perform:30510077"]["facts"]["between"]["node"] == 48
    for n, transition in [(16, 10502), (17, 10502), (21, 10504), (22, 10504)]:
        token = f"perform:305100{n}"
        scene = scenes[token]
        assert scene["city_targets"] == []
        for side in ("F", "M"):
            yes, exit_event, no = scene["effects"][token][side]
            assert yes["paths"] == exit_event["paths"] and len(no["paths"]) == 2
            assert yes["value"] == 1 and no["value"] == 0 and exit_event["transition"] == transition
            assert "取消" in no["when"]
        if n in (21,22):
            assert scene["continuation"]["following"] == "perform:30510066"
            assert positions[token]["facts"]["city"]["destination_path"] == [4060129,4060130,4060117]
    assert scenes["perform:30510061"]["city_targets"] == [1017]
    assert scenes["perform:30300011"]["city_targets"] == [203005,203006]
    assert scenes["perform:806513003"]["relations"]["task_steps"] == [4065102,4065103]
    assert scenes["perform:806513003"]["city_targets"] == [600651002]
    assert len([v for v in scenes.values() if v.get("continuation")]) == 8
    assert tasks[4065138]["count_objective"]["count"] == 3
    assert "count_objective" not in tasks[4065203]
    assert tasks[4065146]["resume"]["segments"] == [[4065201,4065202,4065203,4065204,4065205]]
    assert tasks[4065153]["resume"]["scope"] == "parent"
    assert tasks[4065153]["resume"]["target"] == 40653
    assert [r["node"] for r in tasks[4065148]["direct_calls"]] == [221,2260,2264,2267]
    assert tasks[4065148]["direct_calls"][-1]["requests_end"]["node"] == 2268
    assert [r["journey_commission"]["journey"] for r in tasks.values() if "journey_commission" in r] == [
        1060201,1060202,1060203,1060204
    ]
    assert {c["name"] for c in tasks[4065144]["clue_gates"]} == {"布林格的笔记本","精致的收藏品"}
    assert scenes["perform:30205029"]["contained_dialogues"][0]["media"] == "perform:30205048"
    for side in ("F","M"):
        page = pages[f"Chapter060-route-{side}.md"]
        assert page.index('id="route-4065201"') < page.index('id="route-4065147"') < page.index('id="route-4065148"')
        assert page.index('id="route-4065301"') < page.index('id="route-4065303"') < page.index('id="route-4065154"')
        page = pages[f"Chapter050-route-{side}.md"]
        assert page.index("熟悉的身影急匆匆") < page.index("你们现在能联系上六课") < page.index("我正在调查押运车")


def _check_epilogue_order(target, entries, pages, diagnostics):
    with (target / "Chapter070-route.jsonl").open(encoding="utf8") as source:
        rows = [json.loads(line) for line in source]
    assert len(rows) == 36 and all(r["context_only"] for r in rows)
    if "support" in diagnostics["epilogue_sequence"]:
        assert [r["clue"]["id"] for r in rows if "clue" in r] == [1031,1032]
        assert sum("commission" in t for r in rows for t in r["tasks"]) == 5
        assert "牲鬼核心" not in next(r for r in rows if r["step"]==4070110)["clue"]["description"]
        assert next(r for r in rows if r["step"]==4070211)["clue"]["scene"]["media"]=="perform:10700320"
    assert [k for r in rows for k in r["steps"]] == diagnostics["epilogue_route"]["order"]
    assert [r["step"] for r in rows if r.get("review")] == diagnostics["epilogue_route"]["steps"]
    assert {r["separate"]["step"] for r in rows if "separate" in r} == {4070206, 4070305}
    calls = [s for r in rows for b in r["blocks"] for s in b["scenes"]]
    assert len(calls) == len({s["media"] for s in calls}) == 190
    with (target / "Chapter070-reading.jsonl").open(encoding="utf8") as source:
        reading = [json.loads(line) for line in source]
    assert len(reading) == 380
    for side in ("F", "M"):
        side_rows = [r for r in reading if r["route"] == side]
        side_lines = [line["line_id"] for r in side_rows for line in r["lines"]]
        assert len(side_rows) == 190
        assert len(side_lines) == len(set(side_lines)) == 2125
        assert sum(line.get("line_type") == "loading" for r in side_rows for line in r["lines"]) == 11
        assert all(r["context_only"] and r["link"].startswith(f"Chapter070-route-{side}.md#") for r in side_rows)
        for item in side_rows:
            source = rows[item["section"] - 1]["blocks"][item["block"] - 1]["scenes"][item["position"] - 1]
            assert item["media"] == source["media"]
            assert [line["line_id"] for line in item["lines"] if line.get("line_type") != "loading"] == source["routes"][side]
            assert [line["line_id"] for line in item["lines"] if line.get("line_type") == "loading"] == [
                line["line_id"] for line in source.get("loading", {}).get(side, [])
            ]
    assert sum(r.get("conditional", False) for r in reading) == 50
    assert sum("same_text" in r for r in reading) == 6
    with (target / "unplaced.jsonl").open(encoding="utf8") as source:
        pending = [json.loads(line) for line in source if json.loads(line)["chapter"] == "Chapter070"]
    pending = [r for r in pending if "sequence" not in r]
    assert len(pending) == 16 and sum(len(r["lines"]) for r in pending) == 26
    assert {r["sequence_reason"] for r in pending} == {
        "media_without_verified_caller",
        "source_line_without_media_owner",
    }
    unplaced_page = pages["Chapter070-unplaced-F.md"]
    assert "演出资源存在，但尚未找到可靠的发起调用。" in unplaced_page
    assert "原文没有可确认的演出资源归属。" in unplaced_page
    assert sum("field" in s["facts"] for s in calls) == 60
    assert sum("walkthrough_only" in s["facts"] for s in calls) == 11
    for step, bubble, talk in (
        (4070302, 807034001, 10700400),
        (4070303, 807034002, 10700410),
        (4070304, 807034003, 807033004),
    ):
        window = next(r for r in rows if r["step"] == step)
        wait, main = window["blocks"][:2]
        assert wait["folded"] and not main.get("folded")
        assert wait["scenes"][0]["media"] == f"perform:{bubble}"
        assert wait["scenes"][0]["facts"] == {"walkthrough_only": True}
        assert main["scenes"][0]["media"] == f"perform:{talk}"
        assert any("Wandering_Visitor" in link for link in window["sources"])
    assert sum("city_call" in s["facts"] for s in calls) == 17
    assert sum("alternate_routes" in s for s in calls) == 3
    assert [s["media"] for s in calls if "replay" in s["facts"]] == [
        e["entry"]["media"] for e in entries if e["chapter"] == "Chapter070"
    ]
    port = next(r for r in rows if r["step"] == 4070210)
    assert port["review"]["level"]["precedes"] == [[21, 38], [21, 53]]
    by_id = {s["media"]: s for s in calls}
    assert by_id["perform:807023009"]["facts"]["battle"]["after"] == ["perform:807023008"]
    assert by_id["perform:10700280"]["facts"]["battle"]["after"] == ["perform:807023008"]
    assert by_id["perform:807013033"]["facts"]["between"] == ["perform:10700045", "perform:10700050"]
    assert by_id["perform:807013020"]["facts"]["between"] == ["perform:10700340", "perform:10700350"]
    for side, name, peer in (("F", "铃", "哲"), ("M", "哲", "铃")):
        page = pages[f"Chapter070-route-{side}.md"]
        assert page.count("<details>") == page.count("</details>")
        assert page.count('<a id="route-') == 44
        assert page.count(f"**{name}**　仪玄师父，那家店就在前面。") == 1
        assert f"**{peer}**　仪玄师父，那家店就在前面。" not in page
        assert "未关联到原文" not in page and "主城DummyNPC" not in page
        assert "两者先后未定" in page and "拍下企鹅布" in page
        if "support" in diagnostics["epilogue_sequence"]:
            assert page.index("里面似乎是空心的") < page.index("第二次醒来")
            assert page.index("**《藏品挂坠》**") < page.index("而里面正藏着那颗神秘的牲鬼核心")
            assert "移动结束还要通过镜头检查" in page
        titles = ["现在就休息", "**《你隐没在梦中》**", "**《暗涌下的纽带》**",
                  "**《反舌鸟未落幕》**", "**是否和市长合作**", "**《打工双人组》**",
                  "**抵达光映广场**", "**拍下乌鸦**", "**《谁为布局者》**",
                  "**临时补习晚宴礼仪**", "**伯顿来接人**", "**《反舌鸟的复活》**",
                  "一段时间之前…", "## 仓库 · 第一次醒来", "## 第二次醒来", "## 第三次醒来",
                  "**《何为意义》**", "**莱卡恩追问雨果的计划**", "太好了，有人来救我们了！",
                  "**《迟来的信任》**", "**《宿敌，挚友》**", "**《藏品挂坠》**",
                  "**在港口再次确认进入空洞**", "**《老师的礼物》**", "## 尾声 · 回到卧室",
                  "## 悠然插曲", "## 游方闲客 · 回家谈起仪玄"]
        positions = [page.index(t) for t in titles]
        assert positions == sorted(positions)
        lines = [k for s in calls for k in s["routes"][side]]
        assert len(lines) == len(set(lines)) == 2114
        loading = [v["line_id"] for s in calls for v in s.get("loading", {}).get(side, [])]
        assert len(loading) == len(set(loading)) == 11 and set(loading).isdisjoint(lines)
        assert sum(len(s["routes"][side]) for s in calls if "review" in s["facts"]) == 418

def test_search_reading_output_has_no_local_markup_or_internal_links(tmp_path):
    source = os.environ.get("ZZZ_LEGACY_TEST_BUNDLE")
    if not source:
        pytest.skip("设置 ZZZ_LEGACY_TEST_BUNDLE 可核查检索顺读导出")
    target = tmp_path / "search"
    export(Path(source), target, mcp=True)
    pages = list(target.glob("Chapter*-route-?.md")) + [target / "season-objectives.md"]
    assert len(pages) == 19
    text = "\n".join(p.read_text(encoding="utf8") for p in pages)
    assert not re.search(r"<details|</details>|<summary|<a id=|\]\([^)]*\.md(?:#|\))", text)
    assert "独立片段" in text and "顺读" not in text
    data = CorpusReader(Path(source)).manifest["playback"]["diagnostics"]
    events = data.get("season_conditions", {}).get("time_events", ())
    assert ("查看日程来安排今天剩下的时光" in text) == any(10020221 in e.get("unassigned", ()) for e in events)
    assert "询问哲，和本联系" in text or "询问铃，和本联系" in text
    other = (target / "season-objectives.md").read_text(encoding="utf8")
    assert other.count(" · 独立委托 · ") == 12
    for side, speaker in (("哲", "铃"), ("铃", "哲")):
        chapters = []
        for name, count in (("遗失的玩具", 3), ("白色怪客", 6), ("「零」异事件", 14),
                            ("式舆防卫战", 7), ("芬芳之托", 3), ("安比的拜访", 4)):
            entry = other.split(f"## {name} · 独立委托 · {side}视角\n", 1)[1].split("\n## ", 1)[0]
            assert re.findall(r"^### (\d+) · ", entry, re.M) == [f"{n:02}" for n in range(1, count+1)]
            assert "具体触发时机待核实" in entry
            chapters.append(entry)
        cargo, repair, zero, desk, flower, anby = chapters
        assert cargo.index("与苏茜谈谈") < cargo.index("《终极无敌隐藏款》") < cargo.index("抱着货箱")
        assert "同一场修理小游戏" in repair
        assert zero.count("开场对照 · ") == 2 and "先后未确定" in zero
        assert zero.index("《资质考核》") < zero.index("《禁区调查》") < zero.index("《战线肃清·难度一》")
        assert zero.index("已开放「哨站后勤」") < zero.index("独立调查员能拥有的所有权限") < zero.index("还没有回信么")
        assert zero.count("幕间对白对照") == 3
        assert not re.search(rf"^### \d+ · 和{speaker}打招呼", zero, re.M)
        assert f"本委托到告别结束。第一章幕间的另一条路线在告别后还有“和{speaker}打招呼”" in zero
        assert desk.index("蕾的电话录音") < desk.index("苍角") < desk.index("和罗兰聊聊") < desk.index("在「作战桌」")
        assert "「唱片箱」" in flower and "「信箱」" in flower and f"和{speaker}聊一聊" in flower
        assert "途径之一" in flower
        assert flower.index("绳网的委托页面") < flower.index("「拉力委托」的中间商") < flower.index("合作委托")
        assert anby.index("安比来访") < anby.index("给安比发送邀约消息") < anby.index("打断安比的沉思")
        assert anby.count("安比起初还拿着汉堡") == 1 and "里只有一次会面" in anby
        assert anby.index("平时财务状况如何") < anby.index("我正在统计狡兔屋") < anby.index("希望下个月的赤字")
        if "season_detours" in data:
            assert "装有音擎的货箱" in cargo and "空空如也的货箱" in cargo
            assert "Fairy 的拉力委托提示" in flower
            assert "通讯录条件" in anby and "「代理人邀约」" in anby
    notice = other.split("## 牧羊人的首次晋升通知\n", 1)[1].split("\n## ", 1)[0]
    assert notice.count("可选回复") == 6 and notice.count("给你庆祝") == 1
    assert "{NICKNAME}" not in notice and "薛帕德" not in notice
    assert other.count("测试委托的资料我马上传给你们") == 1
    assert "> **薛帕德**　好极了" in other
    yanagi = other.split("## 悠然插曲·意外的新顾客 · 月城柳来信谈录像带\n", 1)[1].split("\n## ", 1)[0]
    assert "凯撒" not in yanagi and yanagi.count("**月城柳**") == 9
    assert yanagi.count("我按照会员卡上的联络方式发来了信息") == 1
    for side, speaker in (("哲", "铃"), ("铃", "哲")):
        trial = other.split(f"第一次声望晋升 · 绳之道Ⅰ · {side}视角\n", 1)[1].split("\n## ", 1)[0]
        assert trial.index("准备回家商量") < trial.index("「绳匠档案」") < trial.index("参加晋升考核")
        assert trial.index("参加晋升考核") < trial.index("完成《绳之道Ⅰ》") < trial.index("试装一下") < trial.index("装配效果")
        assert trial.count(f"**{speaker}**") == 11 and f"**{side}**" not in trial and "观测数据" not in trial
        section = other.split(f"灰帽衫少女 · {side}视角\n", 1)[1].split("\n## ", 1)[0]
        assert section.index("《波特山》") < section.index("《黑客使命》") < section.index(f"**向{speaker}打听")
        assert section.index("刚刚的人是谁？") < section.index("那个女孩有点眼熟。") < section.index("电影的设定")
        assert section.count(f"> **{speaker}**") == 2 and section.count("电影的设定") == 1
        assert section.index("感觉是某种精英人士") < section.index("观影口味")
        assert "具体触发时机待核实" in section and f"**{side}**" not in section
    assert not re.search(r"\b(?:perform|ongoing):\d+", text)
    report = json.loads((target / "season-reading-report.jsonl").read_text(encoding="utf8"))
    assert report["search"]["files"]["Chapter02-route-F.md"]
