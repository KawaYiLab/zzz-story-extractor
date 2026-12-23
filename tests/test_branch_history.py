"""Regression checks for the pinned first-season historical task projection."""

from __future__ import annotations

import json
from types import SimpleNamespace

import pytest

from scripts.branch_assets import paragraph_signature, reviewed, transition_record
from scripts.branch_city_checks import (
    _check_condition,
    _night_paths,
    _samples,
    _windows,
)
from scripts.branch_consumers import attach_readers, collect_readers, reader_variants
from scripts.branch_detours import _paths
from scripts.branch_events import _to_exit, battle_calls, transition_facts
from scripts.branch_history import BASELINE, DATA, digest, linear_paths, load_history
from scripts.branch_messages import _message_conditions
from scripts.branch_older import _required_sequence
from scripts.branch_progression import _time_controls
from scripts.branch_state_checks import _journey_tracks, object_checks
from scripts.branch_state_history import grouped_states, journey_order, state_reads
from scripts.build_branch_history import render, source


def test_missing_empty_exit_does_not_inherit_a_historical_setting():
    settings = [dict(id=1, enabled=False, position="")]
    chat = dict(kind="Chat", catalog_chapter="example", dialogue={"a": {"city_marks": [[1, 2, "exit", 2]]}})
    index = SimpleNamespace(diagnostics={"city_objectives": {"transitions": settings}}, media={"a": chat})
    entries = {1: [False, ""], 2: [False, ""]}
    snapshots = {BASELINE: {"transitions": entries}}
    assert list(transition_facts(index, snapshots)) == [1]
    for expected in ([True, ""], [False, "spot"], [False, "", 42, "tip", "hash"]):
        entries[2] = expected
        with pytest.raises(ValueError, match="缺少.*转场 2"):
            transition_facts(index, snapshots)
    entries[2] = [False, ""]
    chat["scenes"] = [{"chapter": "example"}]
    with pytest.raises(ValueError, match="缺少转场 2"):
        transition_facts(index, snapshots)


def test_history_source_and_shape_are_pinned():
    refs, projection, snapshots, rules = load_history()
    assert list(refs) == [
        "1.1", "1.2", "1.3", "1.4", "1.5", "1.6", "1.7",
        "2.0", "2.1", "2.2", "2.3", "2.4", "2.5", "2.6",
        "2.7", "2.8", "3.0", "3.1", "3.2",
    ]
    assert projection["boundary"] == [4025204, 10020304, 10021162]
    assert {version: len(state["tasks"]) for version, state in snapshots.items()} == {
        "1.1": 142, "1.3": 142, "1.4": 153, "1.7": 156,
        "2.0": 156, "2.4": 156, "2.5": 170,
    }
    assert len(rules) == 69
    assert projection["quest_equivalence"]["2.6"] == BASELINE
    assert projection["quest_equivalence"]["3.2"] == BASELINE
    first, middle, later = projection["state_checks"]["isolated_letters"]
    assert first["versions"] + middle["versions"] + later["versions"] == list(refs)
    assert first["data"]["groups"] == [99007]
    assert middle["data"]["dungeons"] == [122810101, 122810102]
    assert later["versions"][0] == "2.6"
    assert later["data"] == dict(groups=[99007, 1040003], access_fields=False)


def test_history_keeps_configuration_changes_and_boolean_conditions():
    _, projection, snapshots, rules = load_history()
    changed = projection["changes"]["2.5"]["tasks"]
    assert changed["4025204"][0] == [4025202]
    assert changed["10021162"][0] == [10020223]
    assert changed["4025212"][1] == [10020304]
    assert sum(value[3] == "30070001" for value in changed.values()) == 89
    assert snapshots["2.4"]["tasks"][10020180][3] == "1191750001|1140140040"
    assert snapshots["2.5"]["tasks"][10020180][3] == "30070001"
    assert rules[1191750001]["arguments"] == "quest:3|sub:13"
    assert rules[1181690002]["value"] == 100


def test_history_json_is_reproducible_projection():
    refs = json.loads((DATA / "versions.json").read_bytes())
    projection = json.loads((DATA / "history.json").read_bytes())
    assert projection["sources"] == digest(refs)
    assert projection["signature"] == "c4de116f14c7e4f92a700256a8987039862c33303deaeb01d76522f682f54219"
    assert projection["reviewed"] == digest(reviewed())
    assert render(reviewed()) == (DATA / "scenes.json").read_text(encoding="utf-8")
    assert render(projection) == (DATA / "history.json").read_text(encoding="utf-8")


def test_historical_source_refuses_a_local_file_with_the_wrong_digest(tmp_path):
    refs, *_ = load_history()
    folder = tmp_path / "2.5"
    folder.mkdir()
    (folder / "QuestConfigTemplateTb.json").write_text("{}", encoding="utf-8")
    with pytest.raises(ValueError, match="SHA-256"):
        source(tmp_path, "2.5", refs["2.5"], "QuestConfig", True)


def test_no_synthetic_join_across_a_fork_parent_or_merge():
    rows = {
        1: [[], [2]], 2: [[1], [3, 4]], 3: [[2], [5]], 4: [[2], [5]],
        5: [[3, 4], [6]], 6: [[5], []],
    }
    steps = {n: dict(parent=10 if n < 6 else 11) for n in rows}
    assert list(linear_paths(rows, set(rows) - {4}, steps)) == [[1, 2], [3], [5], [6]]
    with pytest.raises(ValueError, match="成环"):
        list(linear_paths({1: [[2], [2]], 2: [[1], [1]]}, {1, 2}, steps))


def test_journey_order_keeps_intermediate_nodes_and_stops_at_unresolved_links():
    _, projection, snapshots, _ = load_history()
    before, after = _journey_tracks(projection["state_checks"]["journey"], snapshots)
    assert (len(before["nodes"]), len(after["nodes"])) == (33, 31)
    assert before["versions"] == ["1.7", "2.0", "2.1", "2.2", "2.3", "2.4"]
    assert [v["node"] for v in before["nodes"][5:9]] == [1020201, 1020202, 1020101, 1020203]
    assert [v["steps"] for v in before["nodes"][5:9]] == [[10020261], [10020264], [10020203], [10020203]]
    assert [v["steps"] for v in before["nodes"][15:19]] == [[10020190], [10020186], [10020237], [10020285]]
    assert [v["steps"] for v in after["nodes"] if v["steps"]] == [[10020280], [10020203], [10020203], [10020285]]
    assert before["titles"]["1.7"]["Journey_FunctionName_1020303"] == "定期清剿"
    assert before["titles"]["2.4"]["Journey_FunctionName_1020303"] == "区域巡防"
    for first, second in (([2, 4], [1]), ([2], [1, 4]), ([1], [1]), ([9], [1]), ([], [])):
        with pytest.raises(ValueError, match="旅程后继"):
            journey_order({1: dict(next=first), 2: dict(previous=second)}, 1, 2)


def test_historical_replay_keeps_both_unlock_routes_and_the_detached_catalog():
    _, projection, snapshots, _ = load_history()
    early, mid, late = projection["state_checks"]["replays"]
    assert early["data"]["12215101"]["checks"][0][1:] == [10021109, 3]
    assert early["data"]["12215102"]["checks"][0][1:] == [10021113, 3]
    assert mid["data"]["12215103"]["checks"][0][1:] == [10021202, 3]
    assert [r[1:] for r in late["data"]["12215103"]["checks"]] == [[10021202, 3], [225040108, 3]]
    assert mid["data"]["1100201"]["checks"][0][1:] == [10020266, 3]
    assert "checks" not in late["data"]["1100201"]
    assert late["data"]["12222201"]["checks"][0][1:] == [1203670116, 3]
    assert late["data"]["1100201"]["entries"] == late["data"]["12222201"]["entries"]
    for state in snapshots.values():
        assert state["transitions"][10317][2:] == state["transitions"][10328][2:]
        assert state["transitions"][10317][1] != state["transitions"][10328][1]
        assert state["objectives"][10020256] == [1, 1, [1]]
        assert state["objectives"][10020251] == [1, 2, [2]]


def test_state_readers_preserve_all_other_alternatives_and_do_not_treat_a_jump_as_a_node():
    _, projection, _, _ = load_history()
    checks = projection["state_checks"]
    current = checks["journey"][-1]["data"]
    assert current["1020201"] == dict(jump=[10020261], node=False)
    assert current["1020203"]["activation"] is None
    old, new = checks["teleports"]["1014"]
    assert old["data"]["expression"] == "1040140215"
    assert new["data"]["expression"] == "1040141005|1040140215"
    rules = {int(k): v for k, v in new["data"]["gates"].items()}
    expr = new["data"]["expression"]
    assert state_reads(expr, rules) == [[1040141005, 225050104, 3], [1040140215, 10021139, 3]]
    assert state_reads(expr, rules, {10021139}) == new["data"]["checks"]
    for changed in ([3014, "ID:10021139", 1, 2], [3014, "ID:10021139|State:3", 1, 0]):
        with pytest.raises(ValueError, match="参数异常"):
            state_reads(expr, {**rules, 1040140215: changed})
    groups = grouped_states({"1.1": dict(teleports={1: old["data"]}), "1.2": dict(teleports={1: new["data"]}),
                             "1.3": dict(teleports={1: old["data"]})})
    assert [s["versions"] for s in groups["teleports"][1]] == [["1.1"], ["1.2"], ["1.3"]]


def test_ambiguous_path_and_boolean_transition_ids_are_rejected():
    assert _to_exit({(0, 0): [(1, 0)]}, (0, 0), (1, 0)) == [[0, 0], [1, 0]]
    for next_nodes in ([], [(1, 0), (2, 0)], [(0, 0)]):
        with pytest.raises(ValueError, match="唯一到达"):
            _to_exit({(0, 0): next_nodes}, (0, 0), (1, 0))
    with pytest.raises(ValueError, match="转场位置"):
        transition_record(1, "point")
    with pytest.raises(ValueError, match="转场加载"):
        transition_record(False, "point", True, "KEY", "已休息")


def test_pose_interaction_and_area_must_match_the_current_baseline():
    _, _, snapshots, _ = load_history()
    key, tag = 10020247, 1007
    state = snapshots[BASELINE]
    npc, point, pose, options = state["actors"][tag]
    params = [dict(key=k, kind=t, value=v) for k, t, v in state["poses"][pose]]
    actions = [dict(id=n, key=state["interactions"][n][0], name=state["interactions"][n][1]) for n in options]
    obj = dict(tag=tag, npc=npc, position=point, pose=dict(id=pose, parameters=params), interactions=actions)
    target = dict(objects=[obj], kind=1, section=0, sections=[])
    index = SimpleNamespace(steps={key: dict(city_objective=target)})
    fields, result = object_checks(index, key, target, snapshots)
    assert len(fields["versions"]) == 7 and result[0]["interactions"][0]["name"] == "休息"
    for row, name, value in ((target, "section", 9), (obj, "npc", 2), (params[0], "value", "other"),
                             (actions[0], "name", "其他")):
        prior = row[name]
        row[name] = value
        with pytest.raises(ValueError):
            object_checks(index, key, target, snapshots)
        row[name] = prior


def test_old_chat_must_converge_before_a_required_line_or_exit():
    scene = dict(sections=[
        [{"options": [["yes", [1, 0]], ["no", [2, 0]]]}],
        [{"say": ["offer"]}, {"jump": [2, 0]}],
        [{"say": ["exit"]}],
    ])
    assert _required_sequence(scene, "F", ((0, 0), (2, 0))) == [[0, 0], [2, 0]]
    with pytest.raises(ValueError, match="绕开"):
        _required_sequence(scene, "F", ((1, 0), (2, 0)))


def test_blank_line_changes_do_not_hide_other_text_or_key_changes():
    base = paragraph_signature([("k", "甲\n乙")])
    assert paragraph_signature([("k", "甲\n\n乙")]) == base
    for pair in (("k", "甲乙"), ("k", "甲\n 丙"), ("other", "甲\n乙")):
        assert paragraph_signature([pair]) != base


def test_interaction_gate_is_checked_even_without_a_dialogue_macro():
    _, _, snapshots, rules = load_history()
    trigger = dict(node=18, kind="LDAddInteract", port="OnInteract")
    level = dict(step=10020261, condition=30100171, mission=10019810, event=1, media="perform:3019031",
                 node=22, area=504011003, path=[18, 22], ports=["OnInteract"], triggers=[trigger], predecessors=[])
    battle = dict(mission=10019810, condition=30100171, event=1, ordered=True,
                  scenes=[dict(media=level["media"], facts=dict(level=level))])
    result = battle_calls(10020261, battle, snapshots, rules)
    call, = result["calls"]
    assert call["interaction"] and not call["macro_interaction"] and call["interaction_gates"] == [trigger]
    level["ports"] = ["Cancel"]
    with pytest.raises(ValueError, match="控制路径"):
        battle_calls(10020261, battle, snapshots, rules)


def test_message_readers_preserve_additional_gates_and_the_absent_late_column():
    refs, data, snapshots, _ = load_history()
    groups = data["state_checks"]["contacts"]
    tasks = {key: dict(playback={}) for key in snapshots[BASELINE]["tasks"]}
    _message_conditions(tasks, groups, tasks)
    gates = tasks[10020234]["playback"]["message_conditions"]
    assert [g["group"] for g in gates] == [2010001, 3020011]
    assert [g["gates"][int(g["expression"].split("&")[-1])][2] for g in gates] == [999, 29]
    assert all(g["versions"] == list(refs)[:13] for g in gates)
    assert groups[-1]["data"]["10501"]["gate"] is None
    assert groups[-1]["data"]["200014"]["references"] == [10050062]
    assert groups[0]["data"]["90201"]["references"] == [10020243]
    assert groups[1]["data"]["90201"]["references"] == []
    groups[0]["data"]["10501"]["reads"][0][2] = 3
    with pytest.raises(ValueError, match="私信开启"):
        _message_conditions(tasks, groups, tasks)


def test_second_trial_moves_to_a_distinct_chain_with_different_states():
    _, data, snapshots, _ = load_history()
    old, first, next_release, latest = data["state_checks"]["trial"]
    assert not old["data"] and old["versions"] == ["1.1", "1.2", "1.3"]
    assert "1181690002" in first["data"]["steps"][0]["activation"]
    assert next_release["data"]["steps"][0]["activation"] == "30070030&1281490001&1040140025"
    assert latest["data"]["steps"][0]["activation"] == "30070030&1281490001"
    assert snapshots["1.3"]["tasks"][10020307][5] == 19900102
    assert snapshots["1.4"]["tasks"][10020307][5] is None
    assert snapshots["1.4"]["catalog"][1399002115]["mentioned"] == 19900102
    assert snapshots["2.0"]["catalog"][1399002120]["targets"] == [1002]
    assert snapshots["2.4"]["catalog"][1399002120]["targets"] == []
    assert snapshots["2.4"]["catalog"][1399002120]["missions"] == [19900102]


def test_eight_daybreak_objectives_keep_independent_prefixes():
    _, _, snapshots, rules = load_history()
    tasks = {k: dict(parent=2, playback={}) for k in snapshots[BASELINE]["tasks"]}
    paths = _time_controls(tasks, snapshots, rules)
    assert len({tuple(p["prefix"]) for p in paths}) == 8
    assert all(p["period"] == 4 and p["versions"][-1] == "2.4" for p in paths)
    tasks14 = snapshots["1.4"]["tasks"]
    tasks14[10020270] = [[10021143, 10021145], *tasks14[10020270][1:]]
    with pytest.raises(ValueError, match="后续任务发生变化"):
        _time_controls(tasks, snapshots, rules)


def test_historical_consumer_repeats_do_not_mask_changed_siblings_or_missing_rows():
    rule = {81: [3014, "ID:88|State:3", 1, 2], 82: [3014, "ID:89|State:1", 1, 2]}
    expr = "81&82|81"
    values = {"1.1": expr, "1.2": "", "1.3": expr, "1.4": None, "1.5": expr, "1.6": "82"}
    samples = {}
    for version, raw in values.items():
        table = {2: [None] * 6 + [raw, ""]} if raw is not None else {}
        reads = collect_readers(table, rule, {88})
        samples[version] = ({k: q[6:8] for k, q in table.items()}, reads, rule)
    data = dict(reader_history=reader_variants(samples), unresolved_conditions={})
    terms = [dict(id=n, kind=3014, arguments=rule[n][1]) for n in (81, 82, 81)]
    current = [dict(source="step", field="activation", reader=2, id=81, kind=3014, state=3, step=88,
                    rule=dict(expression=expr, terms=terms), ordinal=i) for i in (0, 2)]

    def attach():
        tasks = {88: dict(playback={})}
        attach_readers(dict(snapshots=values), tasks, {88: dict(state_readers=current)}, data)
        return tasks[88]["playback"]["quest_consumers"]

    matches = attach()
    assert [r["ordinal"] for r in matches] == [0, 2] * 3
    assert [r["next_sample"]["status"] for r in matches[::2]] == ["field_empty", "row_absent", "replaced"]
    assert all(r["same_current_read"] and r["mixed"] and not r["trigger_verified"] for r in matches)
    terms[1]["arguments"] = "ID:87|State:1"
    assert not any(r["same_current_read"] for r in attach())
    data["reader_history"][0]["variants"][0]["data"]["references"].pop()
    with pytest.raises(ValueError, match="完整条件"):
        attach()


def test_missing_operands_are_reported_and_never_dropped_from_a_known_consumer():
    missing = []
    assert not collect_readers({9: [0] * 6 + ["90", ""]}, {}, {2}, unresolved=missing)
    assert missing == [dict(reader=9, field="activation", condition=90)]
    rules = {3: [3540, "ID:2|State:4", 1, 2]}
    with pytest.raises(ValueError, match="组合项"):
        collect_readers({9: [0] * 6 + ["90|3", ""]}, rules, {2})
    rules[3][-1] = 1
    with pytest.raises(ValueError, match="条件参数"):
        collect_readers({9: [0] * 6 + ["3", ""]}, rules, {2})


def test_night_events_use_both_fields_and_do_not_imply_a_quest_link():
    _, data, snapshots, rules = load_history()
    tasks = {k: dict(parent=9, playback={}) for k in snapshots[BASELINE]["tasks"]}
    source = dict(state_checks=data["state_checks"], time_controls=_time_controls(tasks, snapshots, rules))
    events = _samples(data["state_checks"]["time_events"])
    nights = _windows(source, tasks, events)
    last = nights[10021145]["event"]
    assert (last["first"], last["second"], last["offset"], last["second_state"]) == (10021144, 10020234, 2, 3)
    assert not snapshots["2.4"]["tasks"][10021144][1] and not last["activation_order_verified"]
    assert nights[10021149]["event"]["first_state"] == 1
    assert not events["2.6"]["fields"] and not events["3.2"]["fields"]
    events["2.5"]["entries"]["3001030"]["second"]["gates"]["30070001"][2] = 10
    with pytest.raises(ValueError, match="替换条件"):
        _windows(source, tasks, events)
    nights[10021145]["event"]["first"] = 10021145
    steps = dict(tasks)
    steps[10020147] = dict(parent=9)
    with pytest.raises(ValueError, match="多个时间事件"):
        _night_paths(SimpleNamespace(steps=steps), set(tasks) - set(data["boundary"]), source, snapshots, nights)


def test_old_object_and_page_agree_but_do_not_simplify_the_new_or_gate():
    _, data, _, _ = load_history()
    defaults = _samples(data["state_checks"]["defaults"])
    pages = _samples(data["state_checks"]["tutorials"])
    for v in ("1.1", "2.4", "2.5"):
        for obj, group in (("1011", "8"), ("102302", "71"), ("1003", "53"), ("102102", "73"), ("102101", "28")):
            assert defaults[v][obj]["first"] == pages[v][group]["condition"]
    assert defaults["2.6"] is None and pages["2.6"]["8"]["condition"] is None
    table = defaults["2.5"]["102201"]["first"]
    assert table["expression"] == "1040141005|1040140215"
    assert table["reads"] == [[1040141005, 225050104, 3], [1040140215, 10021139, 3]]
    table["reads"].pop()
    with pytest.raises(ValueError, match="操作数不完整"):
        _check_condition(table)


def test_branch_levels_keep_separate_world_table_and_active_objective_requirements():
    _, data, _, rules = load_history()
    stages = _samples(data["state_checks"]["world"])
    assert [stages[v]["ranks"][1]["observations"] for v in ("1.1", "1.4", "2.0")] == [100, 90, -1]
    assert rules[1181690002]["value"] == 100
    assert data["state_checks"]["trial"][1]["data"]["steps"][0]["gates"]["1181690002"][2] == 90
    assert stages["1.4"]["steps"]["10020302"]["level"] == 27
    assert stages["1.4"]["steps"]["10020302"]["observations"] is None
    assert stages["2.4"]["ranks"][0]["listed"] == [10020155, 10020201]
    assert stages["2.5"]["ranks"][0]["listed"] == [10021183]
    assert stages["2.5"]["steps"]["10020201"]["level"] == 1


def test_detours_follow_only_quest_edges_and_reject_branches_and_loops():
    _, data, snapshots, _ = load_history()
    groups = data["state_checks"]["detours"]
    assert [len(g["data"]) for g in groups] == [3, 3, 9, 9]
    assert [s["step"] for s in groups[-1]["data"]["225040101"]][:3] == [225040101, 225040102, 225040104]
    assert snapshots["2.5"]["catalog"][225060101]["label"] == "MainCityQuestDescText_10021175"
    assert all(225060101 not in s["catalog"] for v, s in snapshots.items() if v != "2.5")
    table = {n["step"]: [0, 5, "", "", n["previous"], n["next"]]
             for path in groups[-1]["data"].values() for n in path}
    for key in list(table):
        if parent := snapshots["2.5"]["catalog"][key]["parent"]:
            table[parent] = [0, 4]
    assert len(list(_paths(table))) == 9
    for after in ([225040103, 225040104], [225040101]):
        table[225040102][5] = after
        with pytest.raises(ValueError, match="分叉"):
            list(_paths(table))
