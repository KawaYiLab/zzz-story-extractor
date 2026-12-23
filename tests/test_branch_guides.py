"""Independent state reads, quest ordering and retained UI scripts."""

from copy import deepcopy
from types import SimpleNamespace

import pytest

from scripts.branch_guide_history import (
    _links,
    _required,
    guide_nodes,
    guide_words,
    historical_tips,
    reviewed_guides,
)
from scripts.branch_guide_nodes import attach_nodes
from scripts.branch_guides import _samples, _verify_roles
from scripts.branch_history import load_history
from scripts.check_branch_guides import copy_corpus
from scripts.history_guides import _readings, guide_links
from zzz_story.sources.season_guides import digest, projection, verify_catalog


def _index():
    proof = reviewed_guides()
    value = dict(groups=proof["groups"], tips=proof["tips"], text={k: f"原文 {k}" for k in proof["words"]})
    for group in value["groups"].values():
        for script in group["scripts"]:
            for row in script["nodes"]:
                row.append([])
    value["sha256"] = digest(value)
    tables = {k: {"sha256": sha} for k, sha in proof["tables"].items()}
    diagnostics = dict(city_tutorials=dict(source=proof["source"], season_guides=value), data=dict(tables=tables))
    return SimpleNamespace(diagnostics=diagnostics, steps={}), value


def test_retained_ui_is_compatible_with_old_packages_but_cannot_be_presented_as_active():
    index, value = _index()
    verify_catalog(index)
    projected = projection(value, index.diagnostics)
    assert projected["groups"] == reviewed_guides()["groups"]
    assert projected["groups"]["28"]["scripts"][0]["force_end"] is True
    assert [s["id"] for s in value["groups"]["141"]["scripts"]] == [141, 1141, 2141]
    index.steps[42] = {"city_guide_gates": [{"group": 141}]}
    with pytest.raises(ValueError, match="当前生效"):
        verify_catalog(index)
    del index.diagnostics["city_tutorials"]["season_guides"]
    verify_catalog(index)


@pytest.mark.parametrize("field", ["raw", "end", "alternative", "extra", "key", "action", "highlight", "gate"])
def test_ui_validation_keeps_zero_nodes_exact_action_keys_and_distinct_paths(field):
    index, value = _index()
    group = value["groups"]["54"]
    node = group["scripts"][1]["nodes"][0]
    assert node[0] == 0
    if field == "raw":
        value["text"]["Tips_20007101"] += "!"
    elif field == "end":
        node[1] = 1
    elif field == "alternative":
        group["scripts"].reverse()
    elif field == "extra":
        value["text"]["20005405"] = "错误的操作文字"
    elif field == "key":
        del value["text"]["Tips_20007101"]
    elif field == "action":
        node[2] = "20005405"
    elif field == "highlight":
        node[3].append(["界面", False])
    else:
        group["registration"]["expression"] += "|"
    if field != "raw":
        del value["sha256"]
        value["sha256"] = digest(value)
    with pytest.raises(ValueError):
        verify_catalog(index)


def _quest(previous, following, done=""):
    return ["name", 5, "desc", "goal", previous, following, "", done]


def test_opening_and_completion_keep_intermediate_steps_and_refuse_external_forks():
    quests = {1: _quest([], [2]), 2: _quest([1], [3]), 3: _quest([2], [4], "503"), 4: _quest([3], [])}
    required = _required(quests, {503: [3080, "GroupID:73", 1, 2]})
    assert required == {73: [[3, 503]]}
    entry = dict(expression="501", conditions=[[501, 3014, "ID:1|State:3", 1, 2]], required=required[73])
    assert _links(entry, quests) == dict(openings=[[501, 1, 5]], paths=[dict(step=3, steps=[1, 2, 3], following=[4])])
    # A shared training requirement does not read step 1.
    other = _links(dict(entry, conditions=[[501, 3107, "QuestID:1", 1, 2]]), quests)
    assert not other["openings"] and other["paths"][0]["steps"] == [2, 3]
    for key, field in ((1, 5), (2, 4), (3, 5), (4, 4)):
        altered = deepcopy(quests)
        altered[key][field].append(6)
        with pytest.raises(ValueError, match="分支|连续步骤"):
            _links(entry, altered)


@pytest.mark.parametrize("expression", ["503|504", "504&503"])
def test_optional_and_compound_guide_requirements_are_not_ascribed_to_a_single_group(expression):
    with pytest.raises(ValueError, match="唯一"):
        _required({3: _quest([], [], expression)}, {503: [3080, "GroupID:73", 1, 2]})


def test_guide_comparison_uses_explicit_zero_padding_and_reports_both_kinds_of_change():
    catalog = dict(groups={"8": dict(scripts=[dict(nodes=[[12, False, "action"], [13, True, ""]])])},
                   tips={"12": ["Tips_0012", 2], "13": ["Tips_13", 2]},
                   words={"Tips_0012": digest("前"), "Tips_13": digest("后"), "action": digest("操作")})
    words = guide_words(lambda rows, slots: rows, lambda name: {12: ["Tips_0012", 2]},
                        {"Tips_0012": "不同", "Tips_12": "前", "action": "操作"}, {8: {}}, catalog)
    assert words == {"Tips_0012": digest("不同"), "Tips_13": None}


def test_versioned_prerequisites_do_not_survive_an_absent_column_or_shared_screen():
    refs, data, _, _ = load_history()
    checks = data["state_checks"]
    proof = reviewed_guides()
    assert digest(proof) == data["guides"]
    history = checks["guide_history"]
    _verify_roles(history, [], list(refs))
    for group, expected in ((72, [10021162, 10021163, 10021164]), (73, [10020237, 10020242, 10021133])):
        sample = _samples(history, checks["guide_word_changes"], proof, group)
        assert sample["paths"][0]["steps"] == expected
        assert sample["openings"][-1]["versions"] == ["2.5"]
        assert sample["pages"][-1]["versions"][-1] == "3.2"
    history[0]["data"]["69"]["conditions"][0][2] = "ID:4025206|State:3"
    with pytest.raises(ValueError, match="开放任务"):
        _verify_roles(history, [], list(refs))


def test_ui_display_collapses_only_adjacent_matches_and_does_not_repeat_opening_links():
    def cue(action, key="one"):
        return dict(source_key=key, next_key=action)

    scripts = [dict(id=n, nodes=[cue(""), cue(""), cue("NewBie_SubTips_3"), cue("", "two"), cue("")])
               for n in (8, 1008)]
    path, = _readings(dict(scripts=scripts))
    assert path == (("one", None), ("one", "NewBie_SubTips_3"), ("two", None), ("one", None))
    assert guide_links(4025205, {"guide_openings": [{"group": 69}] * 2})[0].count("#interface-69") == 1


def test_verified_guide_copy_is_separate_and_refuses_existing_or_nested_destinations(tmp_path):
    source = tmp_path / "source"
    source.mkdir()
    (source / "manifest.json").write_bytes(b"{}")
    reader = SimpleNamespace(source=source, manifest=dict(updated=True))
    with pytest.raises(ValueError):
        copy_corpus(reader, source / "inside")
    dest = tmp_path / "copy"
    copy_corpus(reader, dest)
    with pytest.raises(FileExistsError):
        copy_corpus(reader, dest)
    assert b"updated" in (dest / "manifest.json").read_bytes()
    assert (source / "manifest.json").read_bytes() == b"{}"


def test_historical_operands_keep_the_order_even_after_an_end_flag():
    script = dict(GroupId=1, ManualStart=False, Group_ForceEnd=False, Newbie=[
        dict(FairyId=n, IsEnd=end, TagFairyNextKey=action)
        for n, end, action in [(12, True, ""), (0, False, ""), (11, False, "NewBie_SubTips_01")]
    ])
    proof = dict(groups={"1": dict(scripts=[dict(id=1, force_end=False, nodes=[[12, True, ""]])])},
                 words={}, tips={"12": ["Tips_12", 0]})
    payload = dict(NewbieGroup=[script])
    report = guide_nodes(payload, {1: dict(page="shop")}, proof)
    assert report["changed"][1] == [[12, True, ""], [0, False, ""], [11, False, "NewBie_SubTips_01"]]
    assert guide_nodes(payload, {}, proof)["retained"] == [1]
    text = {"Tips_011": "旧文字", "NewBie_SubTips_01": "查看"}
    params = (lambda x, _: x, lambda _: {11: ["Tips_011", 5]})
    extra = historical_tips(*params, text, report, proof)
    assert extra == dict(tips={11: ["Tips_011", 5]}, words={k: digest(t) for k, t in text.items()})
    with pytest.raises(ValueError, match="缺少提示"):
        historical_tips(*params, {"Tips_11": "错位"}, report, proof)
    with pytest.raises(ValueError, match="编号重复"):
        guide_nodes(dict(NewbieGroup=[script, script]), {}, proof)
    with pytest.raises(ValueError, match="缺少历史脚本"):
        guide_nodes(dict(NewbieGroup=[]), {1: dict(page="shop")}, proof)
    script["Newbie"][0]["ConditionMatch"] = 1
    with pytest.raises(ValueError, match="条件变化"):
        guide_nodes(payload, {1: dict(page="shop")}, proof)


def test_historical_nodes_distinguish_registration_requirements_and_retirement():
    refs, data, snapshots, _ = load_history()
    source = dict(snapshots=refs, state_checks=data["state_checks"])
    proof = reviewed_guides()
    groups = {int(n): {} for n in proof["groups"]}
    result = dict(groups=groups)
    attach_nodes(source, result, proof, snapshots)
    assert result["historical_nodes"] == dict(scope="configured_nodes", samples=608, registered=575,
                                              registered_nodes=3968, changed=109, retained=33, trigger_verified=False)
    old, new = groups[97]["node_history"][97]
    assert old["end_positions"] == [5] and new["end_positions"] == [0]
    assert old["required"] == [[10021122, 1130100023]] and not new["required"]
    versions = groups[30]["node_history"][30]
    assert [r["node_count"] for r in versions if r["required"]] == [13, 9, 8]
    assert [v for row in versions if not row["registered"] for v in row["versions"]] == list(refs)[13:]
    assert not versions[-1]["required"]
    assert groups[53]["node_history"][53][0]["nodes"][1][0] == 20005303
    assert all(row["matches_current_nodes"] for row in groups[53]["node_history"][1053])
    first, second = groups[80]["node_history"][80]
    assert [n[0] for n in first["nodes"]] == [20008001, 20008002, 20008003, 20008004, 20008005]
    assert second["matches_current_nodes"] and first["required"][0][0] != second["required"][0][0]
    source["state_checks"]["guide_nodes"][0]["data"]["retained"].append(8)
    with pytest.raises(ValueError, match="登记不一致"):
        attach_nodes(source, result, proof, snapshots)
