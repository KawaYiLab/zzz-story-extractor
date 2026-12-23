from types import SimpleNamespace

from scripts.audit_playback import _condition_gap_evidence, _condition_gap_reason


def test_condition_gap_reason_separates_missing_flows_and_external_edges():
    no_flow = SimpleNamespace(flows={})
    assert _condition_gap_reason(no_flow, {"group": 1, "suite": 2}) == "no_group_flow"

    flow = {"group": 1, "declared_suites": [1, 2], "nodes": []}
    indexed = SimpleNamespace(flows={"a": flow})
    assert _condition_gap_reason(indexed, {"group": 1, "suite": 2}) == "external_or_opaque_trigger"

    switch = {"group": 1, "declared_suites": [1, 2], "nodes": [{"to_suite": 2}]}
    assert _condition_gap_reason(SimpleNamespace(flows={"a": switch}), {"group": 1, "suite": 2}) == "switch_edge_not_indexed"

    write = {"group": 1, "declared_suites": [1], "nodes": [{"to_variable": 3}]}
    assert _condition_gap_reason(SimpleNamespace(flows={"a": write}), {"group": 1, "variable": 3}) == "variable_write_not_indexed"


def test_condition_gap_evidence_keeps_declared_suites_and_event_nodes():
    flow = {
        "group": 7,
        "declared_suites": [1, 2, 3],
        "nodes": [
            {"kind": "OnGroupStateChange", "to_suite": 2},
            {"kind": "Perform", "to_variable": "PuzzleStage"},
        ],
    }
    evidence = _condition_gap_evidence(SimpleNamespace(flows={"a": flow}), {"group": 7, "suite": 3})
    assert evidence["declared_suites"] == [1, 2, 3]
    assert evidence["explicit_switch_targets"] == [2]
    assert evidence["event_nodes"] == ["OnGroupStateChange"]
    assert evidence["target_suite"] == 3


def test_unverified_defaults_detached_switches_and_other_variable_values_are_not_entered_states():
    node = {"id": 3, "kind": "SwitchToSuite", "unresolved": "dynamic_suite",
            "inputs": {"SuiteIndex": {"from_pin": 7, "variable": "NextSuite", "default": 2}}}
    flow = {"group": 1, "id": "a", "suite": 1, "declared_suites": [1, 2], "nodes": [node, {"to_variable": 4}],
            "paths": [{"nodes": [1, 3]}]}
    index = SimpleNamespace(flows={"a": flow})
    term = {"group": 1, "suite": 2}
    assert _condition_gap_reason(index, term) == "unverified_suite_default"
    assert _condition_gap_evidence(index, term)["incoming_candidates"][0]["node"] == 3
    assert _condition_gap_reason(index, {"group": 1, "variable": 3}) == "external_or_opaque_trigger"
    flow["unplaced"] = [{"id": 5, "to_suite": 2, "reason": "no_event_path"}]
    assert _condition_gap_reason(index, term) == "detached_switch"
