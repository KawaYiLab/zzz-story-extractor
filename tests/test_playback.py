import copy
import hashlib

import pytest

from zzz_story.cli import main
from zzz_story.playback.audit import local_orders, replay_alignment
from zzz_story.playback.catalog import apply_episodes, memberships
from zzz_story.playback.evidence import Evidence
from zzz_story.playback.flow import trace_graph
from zzz_story.playback.plan import (
    Chapter,
    chapter_plan,
    coverage,
    events,
    gate,
    optional_calls,
)
from zzz_story.playback.preview import playback
from zzz_story.playback.relations import (
    Transitions,
    condition,
    episodes,
    flow_id,
    quest_steps,
)
from zzz_story.playback.review import gaps_report, unresolved_states
from zzz_story.playback.script import Action, Graph, Pin
from zzz_story.playback.stages import direct_continuations, upstream_states
from zzz_story.playback.storage import (
    FILES,
    SCHEMA,
    counts,
    read_playback,
    write_playback,
)
from zzz_story.playback.targets import LineIndex
from zzz_story.playback.tracks import ordered_tracks
from zzz_story.playback.verification import verify_playback
from zzz_story.reader import CorpusReader
from zzz_story.sources.gameplay import Suite
from zzz_story.sources.playback_tables import (
    Condition,
    Episode,
    GameplayTables,
    Performance,
    Tape,
)
from zzz_story.sources.tables import Quest
from zzz_story.story.index import QUEST_INDEX
from zzz_story.story.model import SceneKey
from zzz_story.story.quests import QuestGraph
from zzz_story.textmap import TextMap
from zzz_story.writers import write_json, write_jsonl


def _flow(suite, *nodes):
    binding = Suite(11, suite, "shared", (), ())
    flow = trace_graph(Graph(binding.script, {n.id: n for n in nodes}), binding)
    flow.update(id=flow_id(flow), floors=[50], declared_suites=[3, 5, 8], member_bindings=[])
    return flow


def line(key, scene, order, asset, **extra):
    return {
        "family": "GalGame",
        "scene": scene,
        "chapter": "Chapter240",
        "chapter_label": "测试章节",
        "order": order,
        "line_id": key,
        "source_key": key,
        "text": key + "原文",
        "line_type": "dialogue",
        "perform": {"assets": [asset]},
        **extra,
    }


@pytest.fixture
def sample():
    # The next task can have a smaller ID. One scene is split over two different assets.
    graph = QuestGraph(
        {
            q.id: q
            for q in (
                Quest(88, target_key="a", previous=(), following=(62,)),
                Quest(62, target_key="b", previous=(88,), following=()),
                Quest(23, target_key="x", previous=(), following=(22,)),
                Quest(22, target_key="y", previous=(23,), following=()),
                Quest(91, target_key="optional"),
                Quest(61, name_key="first"),
                Quest(59, name_key="second"),
                Quest(5, name_key="ep"),
                Quest(6, name_key="old"),
            )
        }
    )
    text = TextMap(
        {
            "first": "第一段",
            "second": "第二段",
            "ep": "回放名",
            "old": "旧规则",
            "a": "出门",
            "b": "回去",
            "x": "过桥",
            "y": "进城",
            "optional": "闲聊",
            "a1": "先播放",
            "a2": "后播放",
            "a3": "再交互",
            "a4": "其他触发",
        },
        "CHS",
    )
    tables = GameplayTables(
        conditions={
            70: Condition(3537, "GroupID:11|SuiteDisk:5"),
            71: Condition(3537, "GroupID:11|SuiteDisk:8"),
            72: Condition(3014, "ID:61|State:3"),
            73: Condition(3014, "ID:88|State:3"),
        },
        expressions={88: ("", "70"), 23: ("72", "71"), 5: ("73", "73")},
        parents={88: 61, 62: 61, 23: 59, 22: 59},
        subquests={91: (62, 1)},
        floors={88: 50},
        journey_next={1: (2,), 2: ()},
        journey_quests={1: (61,), 2: (59,)},
        archive={13: 207, 15: 109, 9: 212},
        battles={64: "battle"},
        episodes={5: Episode("ep", (13, 15, 9, 64))},
        perform={
            207: Performance(1, "a", "a", "a1"),
            109: Performance(1, "b", "b", "a2"),
            212: Performance(1, "c", "c", "a3"),
            42: Performance(3, "d", "d", "a4"),
        },
        ongoing={90: ["b"]},
    )
    before = _flow(
        3,
        Action(16, "SwitchToSuite", (Pin(161, "In"), Pin(162, "SuiteIndex", value=5))),
        Action(13, "OnSuiteReady", (), (Pin(3, "Out", 101),)),
        Action(10, "StartOngoing", (Pin(101, "In"), Pin(102, "OngoingGroupID", value=90))),
        Action(14, "OnEventCallBack", (Pin(141, "EventName", value="InteractEnd"),), (Pin(4, "Out", 151),)),
        Action(
            15,
            "StartGal",
            (Pin(151, "In"), Pin(152, "PerformList", value=[207, 109, 212])),
            (Pin(51, "OnStartFadeOut", 161),),
        ),
        Action(18, "Group_OnTriggerEnter", (), (Pin(8, "Out", 191),)),
        Action(19, "StartChatNew", (Pin(191, "In"), Pin(192, "ChatId", value=42))),
    )
    after = _flow(
        5,
        Action(1, "OnEventCallBack", (), (Pin(11, "Out", 21),)),
        Action(2, "StartChatNew", (Pin(21, "FlowIn"), Pin(22, "ChatId", value=42)), (Pin(23, "OnUIClose", 31),)),
        Action(3, "SwitchToSuite", (Pin(31, "In"), Pin(32, "SuiteIndex", value=8))),
    )
    rows = [
        line("b", "001", 1, "b"),
        line("c", "001", 2, "c"),
        line("d", "003", 3, "d"),
        line("a", "009", 4, "a", quest_id=6),
    ]
    transitions = Transitions.build([before, after], {(11, 3), (11, 5), (11, 8)})
    steps = quest_steps(graph, tables, text, transitions)
    lines = LineIndex.build(rows, [])
    tokens = ("perform:207", "perform:109", "perform:212", "perform:42", "ongoing:90")
    index = Evidence(
        {q["id"]: q for q in steps},
        {f["id"]: f for f in (before, after)},
        {t: lines.resolve(t, tables, text) for t in tokens},
        {item["id"]: item for item in episodes(tables, text)},
        {
            k: {"id": k, "quests": list(tables.journey_quests[k]), "next": list(v)}
            for k, v in tables.journey_next.items()
        },
        {},
    )
    restored = apply_episodes(rows, index, {5: "回放名", 6: "旧规则"})
    summary = {
        "schema_version": SCHEMA,
        "files": FILES,
        "counts": counts(index),
        "method": "static_control_flow",
        "status": "partial",
        "diagnostics": {},
        "catalog": restored,
    }
    return index, graph, text, rows, summary


def test_uses_incoming_switch_not_same_numbered_suite(sample):
    index, _, _, rows, summary = sample
    (incoming,) = index.incoming(88)
    assert incoming[0]["suite"] == 3
    assert [m["id"] for m in index.path_media(*incoming)] == ["perform:207", "perform:109", "perform:212"]
    assert [(e.role, e.calls) for e in events(index, 88)] == [
        ("entry", ["ongoing:90"]),
        ("completion", ["perform:207", "perform:109", "perform:212"]),
        ("nearby", ["perform:42"]),
    ]
    assert [(e.source, e.token) for e in optional_calls(index, [88], None)] == [("destination", "perform:42")]
    assert gate(index.steps[5]) == 88
    assert summary["catalog"]["corrected_scenes"] == 1
    assert [r["line_id"] for r in rows] == ["a", "b", "c", "d"]
    assert rows[0]["legacy_quest_id"] == 6
    assert rows[0]["quest_id"] == 5 and rows[0]["quest_name"] == "回放名"
    assert index.episodes[5]["entries"][-1] == {"archive_id": 64, "media": None, "battle_name_key": "battle"}
    assert memberships(index)[SceneKey("Chapter240", "GalGame", "001")].positions == (1, 2)
    assert coverage(index, [88], rows)["completion"] == 3


def test_chapter_joins_require_gate_and_journey_and_subtasks_are_not_flattened(sample):
    index, _, _, _, _ = sample
    plan = chapter_plan(index, "Chapter240")
    assert plan.tracks == [[88, 62, 23, 22]]
    assert plan.keys(index) == [88, 62, 91, 23, 22]
    index.journey[1]["next"] = []
    assert {tuple(t) for t in chapter_plan(index, "Chapter240").tracks} == {(88, 62), (23, 22)}
    index.journey[1]["next"] = [2]
    index.steps[23]["activation"]["logic"] = "any"
    assert len(chapter_plan(index, "Chapter240").tracks) == 2
    index.episodes[9] = {"id": 9, "name": "另一节", "entries": [{"archive_id": 9, "media": "perform:212"}]}
    assert SceneKey("Chapter240", "GalGame", "001") not in memberships(index)


def test_tape_includes_silent_and_legacy_episodes_without_borrowing_unknown_neighbours(tmp_path, sample):
    index, _, text, rows, _ = sample
    text = TextMap({**dict(text.items()), "t": "旧录像", "chap": "序章", "arc": "片段名"}, "CHS")
    tables = GameplayTables(
        tapes={9: Tape("t", "chap", (70,))},
        episodes={
            5: Episode("ep", (13,), 9),
            4: Episode("first", (99, 64), 9),
            6: Episode("old", (64,), 10),
        },
        archive={13: 207, 99: 28},
        archive_titles={99: "arc"},
        battles={64: "battle"},
        perform={28: Performance(1, "old", "old", "")},
    )
    index.episodes = {e["id"]: e for e in episodes(tables, text)}
    other = line("old", "old", 1, "old", chapter="legacy.X", domain="legacy")
    index.media["perform:28"] = LineIndex.build(rows, [], [other]).resolve("perform:28", tables, text)
    index.steps[88]["resource_groups"] = [70]
    assert chapter_plan(index, "Chapter240").episodes == [5, 4]
    assert not index.media["perform:28"]["scenes"]
    sample[-1]["counts"] = counts(index)
    source = _persist(tmp_path, sample)
    write_jsonl([other], source / "extra.jsonl")
    result = playback(source, tape=9, dialogue=True)
    assert result.index("回放名") < result.index("第一段") < result.index("片段名")
    assert "战斗" in result and "old原文" in result and "旧规则" not in result
    assert "旧规则" in playback(source, tapes=True) and "序章 · 旧录像" in result
    assert "old原文" in playback(source, chapter="legacy.X", scene="old", dialogue=True)
    with pytest.raises(ValueError, match="查无录像带"):
        playback(source, tape=10)
    with pytest.raises(ValueError, match="请指定"):
        playback(source, tape=9, episode=4)
    index.episodes[4]["tape"]["name"] = "不同名称"
    with pytest.raises(ValueError, match="录像带信息"):
        counts(index)


def test_single_objective_can_bridge_tracks_with_a_unique_journey_path(sample):
    index, _, _, _, _ = sample
    index.journey[1]["next"] = [9]
    index.journey[9] = {"id": 9, "quests": [], "next": [2]}
    index.journey[2]["quests"] = [60, 59]
    middle = copy.deepcopy(index.steps[23])
    middle.update(id=21, chain=21, offset=0, parent=60, open_start=True, open_end=True)
    index.steps[21] = middle
    index.steps[23]["activation"]["terms"][0]["quest"] = 21
    chains = {88: [62, 88], 23: [22, 23], 21: [21]}
    joined = ordered_tracks(index, chains, {88, 21, 23}, set(), [])
    assert joined.tracks == [[88, 62, 21, 23, 22]]
    assert joined.handoffs[0]["journey"] == [1, 9, 2]
    assert joined.handoffs[1]["requires"] == 21
    for bad_next in ([1], [2, 4], []):
        index.journey[9]["next"] = bad_next
        assert len(ordered_tracks(index, chains, {88, 21, 23}, set(), []).tracks) == 2
    index.journey[9].update(next=[2], quests=[123])
    assert len(ordered_tracks(index, chains, {88, 21, 23}, set(), []).tracks) == 2


def test_pack_confirms_membership_only_and_stops_at_a_fork(sample):
    index, _, _, _, _ = sample
    index.episodes[5]["tape"] = {"id": 11, "resource_groups": [4]}
    chains = {88: [88, 62], 23: [23, 22]}
    for step in index.steps.values():
        step.update(resource_groups=[4], journey_nodes=[])

    def read():
        return ordered_tracks(index, chains, {88, 23}, set(), [5])

    assert read().tracks == [[88, 62, 23, 22]]
    index.steps[23]["activation"]["logic"] = "any"
    assert read().tracks == [[88, 62], [23, 22]]
    index.steps[23]["activation"]["logic"] = "single"
    for k in (23, 22):
        index.steps[k]["resource_groups"] = [8]
    assert read().related == [23]
    for k in (23, 22):
        index.steps[k]["resource_groups"] = [4]
    other = copy.deepcopy(index.steps[23])
    other.update(id=11, chain=11, parent=300)
    index.steps[11] = other
    chains[11] = [11]
    assert read().tracks == [[88, 62], [23, 22]]
    assert read().independent == [11]


def test_expressions_preserve_raw_logic_and_never_guess_unknown_kinds():
    tables = GameplayTables(
        conditions={
            8: Condition(3537, "GroupID:11|SuiteDisk:9"),
            7: Condition(9, "GroupID:11|SuiteDisk:9"),
            6: Condition(3416, "GroupID:11|Var:9"),
        }
    )
    assert condition("7|8", tables)["logic"] == "any"
    assert "suite" not in condition("7", tables)["terms"][0]
    assert condition("8&6", tables)["terms"][1]["variable"] == 9
    assert condition("9", tables)["terms"] == [{"id": 9}]
    for bad in ("8&6|7", "(8)", "abc"):
        assert condition(bad, tables) == {"expression": bad, "logic": "unknown", "terms": []}


def test_intermediate_states_follow_switches_instead_of_numbers(sample):
    index, _, _, _, _ = sample

    # First objective ends at state 5. The next advances by 5 -> 11 -> 4 -> 8.
    def switch(a, b):
        return _flow(
            a,
            Action(1, "OnSuiteReady", (), (Pin(11, "Out", 21),)),
            Action(2, "SwitchToSuite", (Pin(21, "In"), Pin(22, "SuiteIndex", value=b))),
        )

    declared = {(11, key) for key in (5, 11, 4, 8, 6)}
    index.steps[23]["chain"] = index.steps[88]["chain"]
    index.steps[23]["offset"] = 1

    def trace(*flows):
        refs = Transitions.build(list(flows), declared)
        index.steps[23]["completion"]["terms"][0]["incoming"] = refs.incoming[11, 8]
        return upstream_states(index.steps, {**index.flows, **{f["id"]: f for f in flows}}, refs)

    chain = [switch(5, 11), switch(11, 4), switch(4, 8)]
    assert [s["suite"] for s in trace(*chain)[23]] == [5, 11]
    assert 23 not in trace(*chain, switch(6, 4))
    assert 23 not in trace(switch(4, 8), switch(11, 4), switch(8, 11))
    index.steps[23]["offset"] = 2
    assert 23 not in trace(*chain)


def test_missing_entry_diagnostics_do_not_adopt_outgoing_or_alternate_paths(sample):
    index, _, _, rows, _ = sample
    step = index.steps[88]
    term = step["completion"]["terms"][0]
    term.update(suite=3, arguments="GroupID:11|SuiteDisk:3", incoming=[])
    alternate = _flow(
        7,
        Action(1, "OnSuiteReady", (), (Pin(15, "Out", 21),)),
        Action(2, "SwitchToSuite", (Pin(21, "In"), Pin(22, "SuiteIndex", value=8))),
    )
    alternate["declared_suites"].append(7)
    index.flows[alternate["id"]] = alternate
    assert unresolved_states(index)[70] == {
        "group": 11,
        "target_declared": True,
        "outgoing_chain": [3, 5, 8],
        "other_sources_at_end": [7],
    }
    index.media["perform:207"]["dialogue_gap"] = "loop"
    text = gaps_report(index, Chapter([[88]], [], [5]), rows, None, False)
    assert "3 → 5 → 8" in text and "另有 7 → 8" in text
    assert "对话存在循环" in text and "perform:207" in text
    assert not events(index, 88)
    hooks = optional_calls(index, [88], None)
    assert {v.source for v in hooks} == {"unlinked_target"}
    assert "perform:207" in {v.token for v in hooks}
    assert not optional_calls(index, [88], "Chapter240")
    index.flows["11:3:shared"]["paths"][1]["route"] = "M"
    assert "perform:207" not in {v.token for v in optional_calls(index, [88], None, side="F")}
    term["suite"] = 100
    assert not unresolved_states(index)[70]["target_declared"]


def test_a_local_sequence_does_not_imply_an_objective_or_a_global_order(sample):
    index, _, _, rows, _ = sample
    index.steps[88]["completion"]["terms"][0]["incoming"] = []
    plan = Chapter([[88]], [], [5])
    report = replay_alignment(index, plan)
    assert report["on_track"] == 0
    assert report["adjacent_pairs"] == {"missing": 2}
    first = report["review"][0]
    assert first["local_forward"] == {"flow": "11:3:shared", "path": 1, "positions": [0, 1]}
    assert "local_reverse" not in first
    text = gaps_report(index, plan, rows, None, False)
    assert "同一事件内先后吻合，任务位置待核查 · 2" in text
    assert "第 2 条路径，第 1、2 次调用" in text
    # Both directions exist in one event. A shared flow and a separate
    # event containing 42 must not create an order between 212 and 42.
    index.episodes[5]["entries"].insert(3, {"media": "perform:42"})
    hook = index.flows["11:3:shared"]
    next(n for n in hook["nodes"] if n["id"] == 15)["calls"].append("perform:207")
    local = local_orders(index)
    assert local["perform:109", "perform:207"]["positions"] == [1, 3]
    assert ("perform:212", "perform:42") not in local
    assert ("perform:42", "perform:212") not in local
    text = gaps_report(index, plan, rows, None, False)
    assert "同一事件内先后吻合，任务位置待核查 · 1" in text
    assert "逆序证据" in text


def test_consecutive_states_distinguish_a_direct_path_without_discarding_other_entrances(tmp_path, sample):
    index, _, _, rows, _ = sample
    alternate = _flow(
        7,
        Action(11, "OnEventCallBack", (), (Pin(111, "Out", 121),)),
        Action(
            12,
            "StartGal",
            (Pin(121, "In"), Pin(122, "PerformList", value=[42, 212])),
            (Pin(123, "OnFinish", 131),),
        ),
        Action(13, "SwitchToSuite", (Pin(131, "In"), Pin(132, "SuiteIndex", value=8))),
    )
    index.flows[alternate["id"]] = alternate
    step = index.steps[62]
    step["completion"] = copy.deepcopy(index.steps[23]["completion"])
    target = step["completion"]["terms"][0]
    target["incoming"].insert(0, {"flow": alternate["id"], "path": 0})
    links = direct_continuations(index.steps, index.flows)
    assert links == {62: {"step": 88, "group": 11, "suite": 5}}
    step["from_previous"] = links[62]
    assert [e.from_previous for e in events(index, 62)] == [False, True]
    sample[-1]["counts"] = counts(index)
    text = playback(_persist(tmp_path, sample), quest=62, evidence=True)
    assert text.index("承接上一步**") < text.index("其他入口**")
    assert "上一步 `88`" in text and "切到状态 5" in text
    plan = Chapter([[88, 62]], [], [5])
    index.episodes[5]["entries"] = [{"media": "perform:212"}, {"media": "perform:42"}]
    (issue,) = replay_alignment(index, plan)["review"]
    assert issue["status"] == "ambiguous" and issue["when_continuous"] == "agrees"
    assert "若直接承接前一步状态，与回放同序" in gaps_report(index, plan, rows, None, False)
    # A fork, a gap or a different group cannot provide this proof.
    for obj, name, change in (
        (step["completion"], "logic", "any"),
        (step, "offset", 2),
        (target, "group", 12),
        (step, "chain", 100),
    ):
        saved = obj[name]
        obj[name] = change
        assert direct_continuations(index.steps, index.flows) == {}
        obj[name] = saved


def _persist(tmp_path, sample):
    index, graph, text, rows, summary = sample
    summary["sha256"] = write_playback(tmp_path / "lore", index)
    write_json(tmp_path / "manifest.json", {"playback": summary})
    write_jsonl(graph.records(text), tmp_path / "lore" / QUEST_INDEX)
    write_jsonl(rows, tmp_path / "story.jsonl")
    for name in ("supplement", "extra"):
        write_jsonl([], tmp_path / f"{name}.jsonl")
    return tmp_path


def test_reverse_query_shows_all_calls_in_one_scene_but_its_common_trigger_only_once(tmp_path, sample):
    root = _persist(tmp_path, sample)
    text = playback(root, chapter="Chapter240", scene="001", dialogue=True)
    assert text.index("perform:109") < text.index("perform:212")
    assert text.count("交互结束") == 1
    assert "出门" in text and "回放名" in text and "b原文" in text and "a原文" not in text
    assert "同场独立触发" in playback(root, media="perform:42")
    assert "进入场景" in playback(root, media="ongoing:90")
    with pytest.raises(ValueError, match="查无演出"):
        playback(root, media="perform:0")
    with pytest.raises(ValueError, match="未关联"):
        playback(root, chapter="Chapter240", scene="1")
    with pytest.raises(ValueError, match="共同指定"):
        playback(root, media="perform:42", scene="001")


def test_line_lookup_shows_only_the_requested_call_and_direct_replay_neighbours(tmp_path, sample):
    index, _, _, rows, _ = sample
    root = _persist(tmp_path, sample)
    matched = playback(root, line="c", dialogue=True, route="F", context=True)
    assert "a原文" not in matched and "d原文" not in matched
    assert matched.index("回放上一项") < matched.index("b原文") < matched.index("**→**　c原文")
    assert "回放下一项" not in matched
    assert "b原文" not in playback(root, line="c", dialogue=True, route="F")
    assert "c原文" not in playback(root, line="c", route="F")
    shared = playback(root, line="b", dialogue=True, route="F", context=True)
    assert "perform:109" in shared and "ongoing:90" in shared
    assert "回放上一项" not in shared and "回放下一项" not in shared
    index.episodes[5]["entries"].append(index.episodes[5]["entries"][2])
    rows.append(line("draft", "001", 11, "unreferenced"))
    root = _persist(tmp_path, sample)
    repeated = playback(root, line="c", route="F", dialogue=True, context=True)
    assert "b原文" not in repeated
    draft = playback(root, line="draft", dialogue=True, context=True)
    assert "未找到引用" in draft and "draft原文" in draft and "c原文" not in draft
    with pytest.raises(ValueError, match="查无原文"):
        playback(root, line="no such line")
    with pytest.raises(ValueError, match="请指定一个"):
        playback(root, line="c", episode=5)
    rows.append(line("draft", "002", 14, "duplicate"))
    with pytest.raises(ValueError, match="原文 ID 重复"):
        playback(_persist(tmp_path, sample), line="draft")


def test_no_event_isolated_objectives_of_chapter_parents_are_counted_but_not_inserted(sample):
    from zzz_story.playback.audit import chapter_reports

    index, _, _, rows, _ = sample
    unknown = copy.deepcopy(index.steps[88])
    unknown.update(id=198, chain=198)
    unknown["completion"]["terms"][0]["incoming"] = []
    index.steps[198] = unknown
    report = chapter_reports(index, rows)["Chapter240"]
    assert report["tracks"] == [[88, 62, 23, 22]]
    assert report["independent"] == [198]
    assert report["main_lines"]["unmatched_targets"] == [198]


def test_digests_equal_serialized_bundle_text_with_lf(tmp_path, sample):
    import io
    import json

    from zzz_story.bundle import _write_member

    root = _persist(tmp_path, sample)
    for name, path in FILES.items():
        output = io.StringIO()
        _write_member(output, root / "lore" / path)
        raw = json.loads(output.getvalue()).encode()
        assert b"\r\n" not in raw
        assert hashlib.sha256(raw).hexdigest() == sample[-1]["sha256"][name]


def test_audit_reopens_published_indexes_and_rejects_changed_member(tmp_path, sample):
    from scripts.audit_playback import main as audit_main
    from zzz_story.playback.audit import chapter_reports

    sample[-1]["chapters"] = chapter_reports(sample[0], sample[3])
    source = _persist(tmp_path / "input", sample)
    out = tmp_path / "report.json"
    options = [str(source), "--output", str(out)]
    assert audit_main(options) == 0
    report = out.read_text(encoding="utf-8")
    assert "verified_files" in report and "a原文" not in report
    assert audit_main([str(source), "--output", str(source / "manifest.json")]) == 1
    with (source / "lore" / FILES["steps"]).open("a", encoding="utf-8") as handle:
        handle.write("\n")
    assert audit_main(options) == 1
    assert out.read_text(encoding="utf-8") == report


def test_gap_report_distinguishes_unassigned_lines_and_unmatched_objectives(tmp_path, sample):
    index, _, _, rows, _ = sample
    rows.append(line("orphan", "004", 11, "unreferenced"))
    # Keep the chapter anchor; the child has no switch for its requested state.
    index.steps[91]["completion"] = copy.deepcopy(index.steps[23]["completion"])
    index.steps[91]["completion"]["terms"][0]["incoming"] = []
    source = _persist(tmp_path, sample)
    text = playback(source, chapter="Chapter240", gaps=True, dialogue=True)
    assert "未定位 1 / 5" in text and "orphan原文" in text
    assert "未匹配的条件项 · 1" in text and "GroupID:11|SuiteDisk:8" in text
    assert "a原文" not in text
    assert "orphan原文" not in playback(source, chapter="Chapter240", gaps=True)
    with pytest.raises(ValueError, match="--gaps"):
        playback(source, quest=88, gaps=True)


def test_registered_assets_can_be_read_without_turning_them_into_task_events(tmp_path, sample):
    index, graph, _, rows, summary = sample
    rows.extend(
        [
            line("draft", "004", 5, "actor.asset", scene_act=4),
            line("walk", "005", 6, "walk", scene_act=5),
            line("unbound", "006", 7, "unbound", scene_act=6),
        ]
    )
    tables = GameplayTables(
        perform={
            700: Performance(1, "actor.asset", "actor.asset", ""),
            701: Performance(1, "actor.asset", "actor.asset", ""),
            6: Performance(1, "missing.asset", "missing.asset", ""),
            702: Performance(1, "extra.asset", "extra.asset", ""),
        },
        ongoing={502: ["walk"]},
    )
    extra = [line("x", "111", 1, "extra.asset", domain="event")]
    lines = LineIndex.build(rows, [], extra)
    bindings = lines.resolve_media(set(), tables, TextMap({}, "CHS"), rows)
    assert set(bindings) == {"perform:700", "perform:701", "ongoing:502"}
    assert all(item["registry_only"] for item in bindings.values())
    assert "perform:701" not in lines.resolve_media({"perform:700"}, tables, TextMap({}, "CHS"), rows)
    plan = chapter_plan(index, "Chapter240")
    index.media.update(bindings)
    assert plan == chapter_plan(index, "Chapter240")
    counts_by_role = coverage(index, plan.keys(index), rows)
    assert counts_by_role["unplaced"] == 3
    assert counts_by_role["unplaced_breakdown"] == {"referenced": 0, "registry_only": 2, "no_match": 1}
    summary["counts"] = counts(index)
    source = _persist(tmp_path, sample)
    verify_playback(index, graph, rows, [], extra, summary)
    chapter = playback(source, chapter="Chapter240", dialogue=True, context=True)
    assert "draft原文" not in chapter and "walk原文" not in chapter
    text = playback(source, chapter="Chapter240", scene="004", dialogue=True, evidence=True)
    assert "perform:700" in text and "perform:701" in text and "actor.asset" in text
    assert "仅匹配演出配置" in text and text.count("draft原文") == 1
    assert "walk原文" in playback(source, media="ongoing:502", dialogue=True)
    report = playback(source, chapter="Chapter240", gaps=True)
    assert "仅匹配演出配置 2 行" in report and "没有匹配到演出 1 行" in report
    index.media["perform:207"]["registry_only"] = True
    with pytest.raises(ValueError, match="剧本或回放"):
        verify_playback(index, graph, rows, [], extra, summary)


def test_playback_directory_cli_and_replay_are_separate_from_execution(tmp_path, sample, capsys):
    source = _persist(tmp_path, sample)
    output = tmp_path / "view.md"
    assert (
        main(
            [
                "playback",
                "--quest",
                "88",
                "--source",
                str(source),
                "--dialogue",
                "--evidence",
                "--markdown",
                str(output),
            ]
        )
        == 0
    )
    text = output.read_text(encoding="utf-8")
    assert "组 11 切到状态 5" in text and "OnStartFadeOut" in text
    assert text.index("《先播放》") < text.index("《后播放》") < text.index("《再交互》")
    assert "其他触发" not in text
    assert "同场独立触发" in playback(source, quest=88, context=True)
    assert "子任务 · 闲聊" in playback(source, chapter="Chapter240")
    assert "战斗" in playback(source, episode=5)
    assert main(["playback", "--source", str(source), "--quest", "999"]) == 1
    assert "查无" in capsys.readouterr().err
    assert (
        main(["playback", "--source", str(source), "--quest", "88", "--markdown", str(source / "manifest.json")])
        == 1
    )
    with pytest.raises(ValueError, match="未建立"):
        read_playback(lambda _: [], {"status": "unavailable", "reason": "no_game"})


@pytest.mark.parametrize(
    "damage", ["pin", "transition", "handoff", "order", "activation", "asset", "id", "duplicate"]
)
def test_publication_rejects_unproven_links(tmp_path, sample, damage):
    _, graph, _, rows, summary = sample
    source = CorpusReader(_persist(tmp_path, sample))
    index = read_playback(source.rows, source.manifest["playback"])
    verify_playback(index, graph, rows, [], [], summary)
    flow = index.flows["11:3:shared"]
    if damage == "pin":
        flow["paths"][0]["edges"][0][-1] = "Reset"
    elif damage == "transition":
        index.steps[88]["completion"]["terms"][0]["incoming"][0]["flow"] = "11:5:shared"
    elif damage == "handoff":
        index.steps[88]["from_previous"] = {"step": 62, "group": 11, "suite": 5}
    elif damage == "order":
        rows[0]["order"] = 3
    elif damage == "activation":
        index.steps[23]["activation"]["terms"][0]["quest"] = 80
    elif damage == "asset":
        index.media["perform:207"]["assets"] = {"M": "b", "F": "b"}
    elif damage == "id":
        index.media["perform:109"]["lines"] = ["unknown"]
    elif damage == "duplicate":
        flow["nodes"].append(copy.deepcopy(flow["nodes"][0]))
    with pytest.raises(ValueError):
        verify_playback(index, graph, rows, [], [], summary)
