"""A task condition, tutorial array, and tip text are three independent references."""

from copy import deepcopy
from types import SimpleNamespace

import pytest
from flatbuffers import flexbuffers

from zzz_story.playback.tutorials import (
    available_guides,
    training_requirement,
    tutorial_counts,
    tutorial_text,
)
from zzz_story.sources.city_tutorials import (
    _digest,
    _groups,
    _script,
    _terms,
    _tutorial,
    check_tutorials,
    connect_tutorials,
)
from zzz_story.sources.playback_tables import Condition


class TableRow:
    def __init__(self, fields):
        self.fields = fields

    def number(self, n):
        return self.fields.get(n, 0)

    def text(self, n):
        return self.fields.get(n, "")


def _config(*numbers):
    return flexbuffers.Dumps(
        {
            "NewbieGroup": [
                {
                    "GroupId": n,
                    "Newbie": [
                        {"FairyId": v, "ConditionMatch": 0, "IsEnd": v == 9}
                        for v in ([9, 0, 3] if n == 7 else [3])
                    ],
                }
                for n in numbers
            ]
        }
    )


def _case():
    step = {
        "parent": 12,
        "offset": 1,
        "chain": 1,
        "completion": {"logic": "single", "terms": [{"id": 41, "kind": 3080, "arguments": "GroupID:7"}]},
    }
    index = SimpleNamespace(steps={1: {"parent": 12, "chain": 1, "offset": 0}, 2: step}, diagnostics={})
    terms = {41: TableRow({1: "GroupID:7", 4: 3080, 5: 1})}
    groups = {7: TableRow({2: "50", 8: "Page", 11: 701})}
    conditions = {50: Condition(3014, "ID:1|State:3")}
    tables = {3: TableRow({1: "Tips_0003"}), 9: TableRow({1: "Tips_9"})}
    config = _groups(_config(7, 701), {7: None, 701: None})
    text = {"Tips_3": "无关", "Tips_9": "前", "Tips_0003": "后"}
    record = _tutorial(index, 2, _terms(step), groups, conditions, terms, config, tables, text)
    step["city_tutorial"] = record
    index.diagnostics = {
        "data": {
            "tables": {name: {} for name in ("ConfigNewbieItem", "NewbieGroup", "TipsConfig", "ConditionConfig")}
        },
        "city_tutorials": dict(
            status="checked",
            steps=1,
            catalog_size=2,
            sha256=_digest({2: record}),
            source=dict(block=2, object=8, cab="cab", path="Data/UI/ConfigNewbie.bytes", sha256="f" * 64),
        ),
    }
    return index, record


def test_guide_uses_array_positions_and_exact_tip_keys_and_separates_variants():
    index, record = _case()
    check_tutorials(index)
    group = record["groups"][0]
    assert group["gate"]["step"] == 1
    assert [v["id"] for v in group["scripts"]] == [7, 701]
    first = group["scripts"][0]
    assert [s["at"] for s in first["cues"]] == [0, 2] and first["size"] == 3
    assert first["cues"][0]["end_flag"] is True
    assert [s["text"] for s in first["cues"]] == ["前", "后"]
    assert tutorial_counts([record])["source_keys"] == 2
    rendered = "\n".join(tutorial_text(record, "M", str))
    assert rendered.index("> 前") < rendered.index("> 后") < rendered.index("另一套界面提示")
    assert "无关" not in rendered and "Tips_" not in rendered
    assert "Tips_0003" in "\n".join(tutorial_text(record, "F", str, detail=True))


def test_groups_require_the_exact_index_and_no_duplicate():
    with pytest.raises(ValueError, match="catalog_mismatch"):
        _groups(_config(7), {7: None, 8: None})
    with pytest.raises(ValueError, match="invalid_tutorial_group"):
        _groups(_config(7, 7), {7: None})


def _gated():
    index, record = _case()
    group = deepcopy(record["groups"][0])
    group.pop("condition")
    group["group"] = group["scripts"][0]["id"] = 99
    group["scripts"].pop()
    index.steps[1]["city_guide_gates"] = [group]
    index.diagnostics["city_tutorials"]["openings"] = dict(steps=1, sha256=_digest({1: [group]}))
    return index, group


def test_task_gate_does_not_require_guide_and_device_instructions_are_not_protagonist_variants():
    index, group = _gated()
    check_tutorials(index)
    cue = group["scripts"][0]["cues"][0]
    cue["text"] = (
        "{LAYOUT_FALLBACK#拍照}{LAYOUT_CONTROLLER#打开相机}"
        "{LAYOUT_XBOXCONTROLLER#打开相机}{LAYOUT_CONSOLECONTROLLER#打开相机}"
    )
    for side in ("F", "M"):
        output = "\n".join(available_guides([group], side, str))
        assert "完成本步后" in output and "不要求完成" in output
        assert "默认操作　拍照" in output and output.count("打开相机") == 1 and "LAYOUT_" not in output
        group["gate"].update(kind=3010, state=1)
        assert "本步进行期间" in "\n".join(available_guides([group], side, str))
        group["gate"].update(kind=3014, state=3)


@pytest.mark.parametrize("bad", ["reverse", "overlap", "condition", "wrong_state", "duplicate", "digest"])
def test_separate_available_guide_cannot_be_promoted_to_a_required_step(bad):
    index, group = _gated()
    if bad == "reverse":
        group["gate"]["step"] = 2
    elif bad == "overlap":
        group["group"] = group["scripts"][0]["id"] = 7
    elif bad == "condition":
        group["condition"] = 41
    elif bad == "wrong_state":
        group["gate"]["kind"] = 3010
    elif bad == "duplicate":
        index.steps[1]["city_guide_gates"].append(group)
    else:
        group["page"] = "modified"
    if bad != "digest":
        index.diagnostics["city_tutorials"]["openings"]["sha256"] = _digest(
            {1: index.steps[1]["city_guide_gates"]}
        )
    with pytest.raises(ValueError, match="主城引导"):
        check_tutorials(index)


@pytest.mark.parametrize(
    "bad", ["digest", "order", "bound", "source", "conflict", "chain", "slot", "table", "text"]
)
def test_changed_task_or_guide_is_detected_even_when_manifest_is_recalculated(bad):
    index, record = _case()
    group = record["groups"][0]
    script, other = group["scripts"]
    if bad == "digest":
        script["size"] += 1
    elif bad == "order":
        script["cues"].reverse()
    elif bad == "bound":
        script["cues"][0]["at"] = 3
    elif bad == "source":
        index.diagnostics["city_tutorials"]["source"]["path"] = "other"
    elif bad == "conflict":
        other["cues"][0]["text"] = "改写"
    elif bad == "chain":
        index.steps[1]["chain"] = 12
    elif bad == "slot":
        other["slot"] = 0
    elif bad == "table":
        index.diagnostics["data"]["tables"].pop("TipsConfig")
    else:
        script["cues"][1]["source_key"] = ""
    if bad != "digest":
        index.diagnostics["city_tutorials"]["sha256"] = _digest({2: record})
    with pytest.raises(ValueError, match="主城引导"):
        check_tutorials(index)


def test_only_pure_disjunctions_are_interpreted_as_alternatives():
    index, _ = _case()
    step = index.steps[2]
    rule = step["completion"]
    rule["terms"].append(dict(id=42, kind=3080, arguments="GroupID:8"))
    assert not _terms(step)
    rule["logic"] = "any"
    assert _terms(step) == [(41, 7), (42, 8)]
    rule["terms"][-1]["kind"] = 3006
    assert not _terms(step)
    rule["terms"][-1].update(kind=3080, arguments="GroupID:7")
    assert not _terms(step)


def test_incomplete_script_does_not_fill_from_a_similarly_numbered_key():
    config = _groups(_config(7), {7: None})
    with pytest.raises(ValueError, match="missing_tutorial_text"):
        _script(7, 0, config, {9: TableRow({1: "Tips_0009"})}, {"Tips_9": "x"})
    flags = flexbuffers.Dumps(
        {"NewbieGroup": [{"GroupId": 7, "Newbie": [{"FairyId": 3, "ConditionMatch": 1, "IsEnd": True}]}]}
    )
    with pytest.raises(ValueError, match="unsupported_tutorial_condition"):
        _script(7, 0, _groups(flags, {7: None}), {3: TableRow({1: "y"})}, {"y": "x"})


def test_unavailable_ui_resources_and_unrelated_conditions_stay_optional():
    index, _ = _case()
    for step in index.steps.values():
        step.pop("city_tutorial", None)
    data = SimpleNamespace(tables=index.diagnostics["data"]["tables"])
    index.diagnostics.pop("city_tutorials")
    prior = deepcopy(index.steps)
    connect_tutorials(index, data, None, None, SimpleNamespace(locate=lambda _: {}))
    assert index.steps == prior and index.diagnostics["city_tutorials"]["status"] == "unavailable"
    check_tutorials(index)
    rule = index.steps[2]["completion"]
    row = dict(id=44, kind=14, name_key="label", name="实战模拟室")
    assert not training_requirement(index.steps[2], {44: row})
    rule["terms"][0].update(kind=3107, arguments="QuestID:44")
    assert training_requirement(index.steps[2], {44: row})["quest"] == 44
    assert not training_requirement(index.steps[2], {44: {**row, "kind": 4}})
    rule["terms"][0].update(arguments="QuestID:44|State:3")
    assert not training_requirement(index.steps[2], {44: row})
