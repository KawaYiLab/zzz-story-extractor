"""Optional status consumers must never turn into calls or change their source type."""

import hashlib
import json
from types import SimpleNamespace

import pytest

from zzz_story.playback.branch_access import branch_access, parallel_progress
from zzz_story.playback.branch_progress import state_readers
from zzz_story.playback.relations import condition
from zzz_story.sources import season_access as access
from zzz_story.sources.playback_tables import Condition, GameplayTables
from zzz_story.sources.tables import InputTables


def _case(tmp_path, monkeypatch, *, mismatch=False, bad_reference=False, expression=""):
    conditions = {
        1: Condition(3014, "ID:10|State:3"),
        2: Condition(3014, "ID:20|State:3"),
        3: Condition(3007, ""),
    }
    tables = GameplayTables(conditions=conditions)
    binary = b"condition"
    db = SimpleNamespace(tables={"ConditionConfig": SimpleNamespace(data=binary)})
    client = hashlib.sha256(binary).hexdigest()
    diagnostics = dict(season_one=dict(status="checked", entries=[7]),
                       data=dict(tables={"ConditionConfig": {"sha256": client}}))
    index = SimpleNamespace(diagnostics=diagnostics, steps={10: dict(parent=7)}, journey={})
    if expression:
        index.steps[14] = dict(id=14, activation=condition(expression, tables))
    local = {}
    rows = []
    for key, spec in conditions.items():
        values = {1: spec.arguments, 4: spec.kind, 5: (40 if key == 3 else 1), 6: 2}
        local[key] = SimpleNamespace(number=values.get, text=values.get)
        rows.append(dict(OMAPIECLBNJ=key, MFDIOBDABDF=spec.kind, ALLLCLKFILM=spec.arguments,
                         FFBDNEJDACC=values[5], KHLGBBCGAAP=2))
    if mismatch:
        rows[2]["FFBDNEJDACC"] = 1
    monkeypatch.setattr(access, "_table", lambda data, name: local)
    paths = {}
    for name, records in {
        "ConditionConfig": rows,
        "LockTipConfig": [dict(HIEFBLJIGBM=11, GAGKOADEGNB="1&3|2&3", LHAKFPJNKCC="tip")],
        "WorldLevel": [{}] if bad_reference else [
            dict(IAJILPLNHFC=11, JHDENCEJGMP=[10], IBNEMCCFHOL="level", NFHAPLFFECL=7)
        ],
    }.items():
        target = tmp_path / name
        target.write_text(json.dumps(records), encoding="utf-8")
        paths[access.FILES[name]] = target
    inputs = InputTables(paths, lambda p: json.loads(p.read_bytes()))
    access.connect_season_access(index, inputs, tables, db, {"tip": "解锁", "level": "等级"})
    assert not inputs._loaded
    return index


def test_mixed_task_conditions_preserve_occurrences_without_promoting_a_requirement(tmp_path, monkeypatch):
    index = _case(tmp_path, monkeypatch, expression="1&3|1&2")
    report = index.diagnostics["season_access"]
    item, = report["mixed_tasks"]
    assert item["rule"]["logic"] == "mixed" and item["field"] == "activation"
    assert index.steps[14]["activation"] == dict(expression="1&3|1&2", logic="unknown", terms=[])
    reads = state_readers(index, {10})[10]
    assert [r["ordinal"] for r in reads] == [0, 2]
    assert all(r["mixed"] and not r["trigger_verified"] for r in reads)
    item["rule"]["terms"].pop(2)
    payload = {k: v for k, v in report.items() if k not in ("sha256", "files", "status")}
    report["sha256"] = access._digest(payload, access._sources(index, report["files"]))
    with pytest.raises(ValueError, match="混合任务"):
        access.check_season_access(index)


def test_mixed_task_with_an_unresolved_operand_has_no_reverse_reference(tmp_path, monkeypatch):
    index = _case(tmp_path, monkeypatch, expression="1&3|999")
    assert not state_readers(index, {10})
    assert "mixed_tasks" not in index.diagnostics["season_access"]


def test_mixed_progress_keeps_repeated_level_checks_and_distinct_menu_references(tmp_path, monkeypatch):
    index = _case(tmp_path, monkeypatch)
    checks = {10: {}}
    branch_access(index, {10}, checks)
    item, = checks[10]["access_checks"]
    ref, = checks[10]["menu_references"]
    assert item["reader"] == ref["reader"] == 11 and ref["source"] == "WorldLevel"
    assert item["mixed"] and not item["trigger_verified"] and "alternatives" not in item
    assert [term["id"] for term in item["rule"]["terms"]] == [1, 3, 2, 3]
    assert [p["value"] for p in item["parameters"]] == [40, 40]
    assert ref["steps"] == [10] and "rule" not in ref


def test_optional_table_fails_independently_and_old_snapshot_needs_no_inputs(tmp_path, monkeypatch):
    index = _case(tmp_path, monkeypatch, bad_reference=True)
    report = index.diagnostics["season_access"]
    assert report["skipped"] == ["WorldLevel"] and len(report["gates"]) == 1
    assert not report["references"]
    del index.diagnostics["season_access"]
    access.connect_season_access(index, InputTables({}, None), None, None, {})
    access.check_season_access(index, {})
    assert "season_access" not in index.diagnostics
    index = _case(tmp_path, monkeypatch, mismatch=True)
    checks = {10: {}}
    branch_access(index, {10}, checks)
    assert not checks[10] and index.diagnostics["season_access"]["reason"] == "condition_mismatch"


@pytest.mark.parametrize("change", ["source", "digest", "mode", "category", "logic", "parent", "operand", "step"])
def test_changed_source_or_expression_is_rejected_even_if_resealed(tmp_path, monkeypatch, change):
    index = _case(tmp_path, monkeypatch)
    report = index.diagnostics["season_access"]
    files = {k: {"sha256": v} for k, v in report["files"].items()}
    access.check_season_access(index, files)
    if change == "source":
        files[access.FILES["WorldLevel"]]["sha256"] = "a" * 64
    if change == "mode":
        report["operands"][0]["mode"] = True
    if change == "category":
        report["gates"].extend(report["references"])
        report["references"] = []
    if change == "logic":
        report["gates"][0]["rule"]["logic"] = "any"
    if change == "parent":
        report["references"][0]["parent"] = 17
    if change == "operand":
        report["gates"][0]["rule"]["terms"].pop()
    if change == "step":
        index.steps[10]["completion"] = dict(terms=[dict(id=1, kind=3014, arguments="ID:10|State:1")])
    values = {k: report[k] for k in ("gates", "references", "operands", "skipped")}
    report["sha256"] = access._digest(values, access._sources(index, report["files"]))
    if change == "digest":
        report["gates"][0]["body"]["text"] = "修改"
    with pytest.raises(ValueError):
        access.check_season_access(index, files)


def test_return_to_actor_requires_both_reciprocal_paths_and_matching_table_check():
    tables = GameplayTables(conditions={1: Condition(3012, "ID:43")})
    steps = {}
    checks = {}
    for start in (10, 20):
        for pos, obj in enumerate([33, 44, 33]):
            key = start + pos
            steps[key] = dict(
                id=key, parent=start, chain=start, offset=pos, city_targets=[obj], completion=condition("1", tables),
                city_path=dict(previous=[key - 1] if pos else [], next=[key + 1] if pos < 2 else []),
            )
    for key in (10, 11, 12):
        checks[key] = dict(parallel_tasks=[dict(peer=key+10, same_completion=True, same_targets=True)])
    checks[10]["access_checks"] = [
        dict(source="TeleportConfig", reader=8, alternatives=[20], rule=dict(expression="2|3"))
    ]
    index = SimpleNamespace(steps=steps)
    (key, match), = list(parallel_progress(index, checks))
    assert key == 10 and match["steps"] == [10, 11, 12] and not match["trigger_verified"]
    steps[21]["city_path"]["previous"].append(99)
    assert not list(parallel_progress(index, checks))
    steps[21]["city_path"]["previous"] = [20]
    steps[21]["completion"] = condition("2", tables)
    assert not list(parallel_progress(index, checks))
