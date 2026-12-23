"""Check both directions of a task → gameplay mode → script graph link."""

from types import SimpleNamespace

import pytest

from zzz_story.playback.city_timeline import mode_evidence, task_city
from zzz_story.sources import city_modes


class Row(dict):
    def number(self, slot):
        return self.get(slot, 0)

    def numbers(self, slot):
        return self.get(slot, ())

    def text(self, slot):
        return self.get(slot, "")


def _case(monkeypatch):
    data = SimpleNamespace(
        tables={
            "MainCityGameplayMode": {21: Row({1: 2, 7: (4,), 9: (40,)})},
            "MainCityGraphConfig": {40: Row({3: (123,), 4: (4,), 6: "test"})},
            "ConditionConfig": {7: Row({4: 3311, 5: 1, 1: "hall_game_id:21"})},
        }
    )
    monkeypatch.setattr(city_modes, "_table", lambda d, name: d.tables[name])
    term = {"arguments": "hall_game_id:21", "hall": 21, "kind": 3311, "id": 7}
    step = {"parent": 12, "completion": {"logic": "single", "terms": [term]}, "city_events": [{"flow": "f"}]}
    flow = {"city": {"id": 40, "quests": [123]}, "script": "test", "nodes": [], "paths": []}
    index = SimpleNamespace(
        steps={123: step}, flows={"f": flow}, diagnostics={"data": {"tables": dict.fromkeys(data.tables)}}
    )
    return data, index, step, flow


def test_graph_id_and_mode_id_are_distinct_and_traceable(monkeypatch):
    data, index, step, flow = _case(monkeypatch)
    city_modes.connect_modes(index, data)
    city_modes.check_modes(index)
    assert step["city_mode"] == dict(mode=21, graph=40, condition=7, script="test")
    assert "MainCityGameplayMode" in mode_evidence(step, 40) and "ConditionConfig 7" in mode_evidence(step, 40)
    assert "ConditionConfig" not in mode_evidence(step, 21)
    result = task_city(index, 123)[0]
    assert result["graph"] == 40 and result["hall"] == 21 and result["completion_matches"]
    assert city_modes.mode_counts(index)["different_ids_matching_path"] == 1
    step.pop("city_mode")
    del index.diagnostics["city_modes"]
    flow["city"]["id"] = 21
    city_modes.check_modes(index)  # pre-mode bundle
    assert not task_city(index, 123)[0]["completion_matches"]


def test_no_script_path_never_adds_calls(monkeypatch):
    data, index, step, _ = _case(monkeypatch)
    step["city_events"] = []
    city_modes.connect_modes(index, data)
    city_modes.check_modes(index)
    assert step["city_mode"]["condition"] == 7
    assert not task_city(index, 123)
    assert city_modes.mode_counts(index)["matching_path"] == 0


def test_json_graph_binding_without_matching_requirement(monkeypatch):
    data, index, step, flow = _case(monkeypatch)
    path = "Assets/NapResources/Data/MainCityNodeGraph/test.json"
    data.tables["MainCityGraphConfig"][40].update({1: path, 6: ""})
    flow["city_graph"] = {"path": path}
    step["completion"] = {"logic": "unknown", "terms": []}
    city_modes.connect_modes(index, data)
    city_modes.check_modes(index)
    assert step["city_mode"] == dict(mode=21, graph=40, script="test", path=path)
    assert not task_city(index, 123)[0]["completion_matches"]


@pytest.mark.parametrize(
    "change",
    [
        "types",
        "owners",
        "more_graphs",
        "more_quests",
        "different",
        "resource",
        "name",
        "quest",
        "script",
        "condition",
        "disabled",
        "table",
    ],
)
def test_unchecked_or_multiply_bound_graph_is_not_joined(monkeypatch, change):
    data, index, step, flow = _case(monkeypatch)
    tables = data.tables
    row = tables["MainCityGameplayMode"][21]
    config = tables["MainCityGraphConfig"][40]
    if change == "types":
        row[1] = 1
    if change == "owners":
        tables["MainCityGameplayMode"][22] = row
    if change == "more_graphs":
        row[9] = (40, 42)
    if change == "more_quests":
        config[3] = (123, 124)
    if change == "different":
        config[3] = (124,)
    if change == "resource":
        config[4] = (5,)
    if change == "name":
        config[1] = "test.json"
    if change == "quest":
        flow["city"]["quests"] = [122]
    if change == "script":
        flow["script"] = "other"
    if change == "condition":
        tables["ConditionConfig"][7][1] = "hall_game_id:40"
    if change == "disabled":
        tables["ConditionConfig"][7][5] = 0
    if change == "table":
        del tables["MainCityGameplayMode"]
    city_modes.connect_modes(index, data)
    city_modes.check_modes(index)
    assert "city_mode" not in step
    assert not task_city(index, 123)[0]["completion_matches"]


@pytest.mark.parametrize("change", ["condition", "mode", "graph", "script", "digest", "proof", "count"])
def test_invalidated_binding_is_rejected_even_with_recomputed_digest(monkeypatch, change):
    data, index, step, flow = _case(monkeypatch)
    city_modes.connect_modes(index, data)
    link = step["city_mode"]
    if change == "condition":
        link["condition"] = 8
    if change == "mode":
        link["mode"] = 40
    if change == "graph":
        link["graph"] = 43
    if change == "script":
        link["script"] = "unknown"
    if change == "proof":
        del index.diagnostics["data"]["tables"]["MainCityGameplayMode"]
    if change == "count":
        index.diagnostics["city_modes"]["matching_path"] = 4
    index.diagnostics["city_modes"]["sha256"] = city_modes._digest({123: link}) if change != "digest" else ""
    with pytest.raises(ValueError, match="主城玩法"):
        city_modes.check_modes(index)
