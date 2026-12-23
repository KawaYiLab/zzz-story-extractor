"""Distinguish verified incoming paths, unresolved bindings and independent objectives."""

from __future__ import annotations

from .condition_sources import binding_observations
from .relations import path_calls


def condition_gap_reason(index, term: dict, *, step=None, evidence=None) -> str:
    """Classify the strongest available observation, not the presumed runtime cause."""
    group = term.get("group")
    if type(group) is not int:
        return "unsupported_condition_kind"
    if evidence is None:
        evidence = condition_gap_evidence(index, term, step=step)
    source = evidence.get("group_observation")
    if source is not None and "source" not in source:
        if source["unbound"]:
            return "unbound_group_script"
        return "group_asset_missing"
    flows = [flow for flow in index.flows.values() if flow.get("group") == group]
    if not flows and not source:
        return "no_group_flow"
    if "suite" in term:
        suite = term["suite"]
        if suite not in evidence["declared_suites"]:
            return "suite_not_declared"
        if suite in evidence["explicit_switch_targets"]:
            return "switch_edge_not_indexed"
        if evidence["detached_switches"]:
            return "detached_switch"
        if evidence["incoming_candidates"]:
            return "unverified_suite_default"
        if evidence.get("floor_mismatch"):
            return "floor_mismatch"
        if evidence.get("isolated_step") and evidence.get("linked_siblings"):
            return "isolated_step_without_entry"
        return "external_or_opaque_trigger"
    if "variable" in term:
        if term["variable"] in evidence["written_values"]:
            return "variable_write_not_indexed"
        if evidence["other_state_keys"]:
            return "different_state_key"
        if source and source["bindings"] and all(b.get("node_count") == 0 for b in source["bindings"]):
            return "empty_group_script"
        if source and source["bindings"] and all(b["status"] == "inspected" for b in source["bindings"]):
            return "no_matching_variable_write"
        return "external_or_opaque_trigger"
    return "unsupported_condition_kind"


def _step_context(index, step, group, source):
    siblings = []
    for key, other in index.steps.items():
        if not step.get("parent") or step["parent"] != other.get("parent") or key == step["id"]:
            continue
        path = other.get("city_path", {})
        neighbours = {
            direction: [
                n
                for n in path.get(direction, ())
                if key in index.steps.get(n, {}).get("city_path", {}).get(back, ())
                and index.steps[n]["parent"] == step["parent"]
            ]
            for direction, back in (("previous", "next"), ("next", "previous"))
        }
        if not any(neighbours.values()):
            continue
        for test in other["completion"]["terms"]:
            if test.get("group") == group and test.get("incoming"):
                siblings.append(
                    {
                        "step": key,
                        **neighbours,
                        "condition": test["id"],
                        "from_suites": sorted({index.flows[r["flow"]]["suite"] for r in test["incoming"]}),
                        **{k: test[k] for k in ("suite", "variable") if k in test},
                    }
                )
    context = {
        "parent": step.get("parent"),
        "floor": step.get("floor"),
        "isolated_step": bool(step.get("open_start") and step.get("open_end")),
        "linked_siblings": siblings,
    }
    if scene := step.get("big_scene"):
        context["big_scene"] = scene
        if source and "members" in source:
            context["object_checks"] = [
                {
                    "member": member,
                    "in_group": member in source["members"],
                    "in_suites": sorted(int(s) for s, items in source["states"].items() if member in items),
                }
                for g, member in scene["markers"]
                if g == group and member
            ]
    if source and source["floors"] and step.get("floor"):
        context["floor_mismatch"] = step["floor"] not in source["floors"]
    return context


def condition_gap_evidence(index, term: dict, *, step=None) -> dict:
    """Return compact static evidence for a condition without an incoming edge."""
    group = term.get("group")
    flows = [flow for flow in index.flows.values() if flow.get("group") == group]
    obs = getattr(index, "diagnostics", {}).get("condition_sources", {}).get(str(group))
    declared = {suite for flow in flows for suite in flow.get("declared_suites", ())}
    if obs:
        declared.update(map(int, obs.get("states", {})))
    switches = sorted(
        {
            target
            for flow in flows
            for node in flow.get("nodes", ())
            if type(target := node.get("to_suite") or node.get("nested", {}).get("parallel_target")) is int
        }
    )
    # Older exports kept the data input but not its editor type, all setters
    # or initialization parameters. Its value can only be a lead.
    candidates = [
        {"flow": flow["id"], "path": pos, "node": node["id"], "input": pin}
        for flow in flows
        for node in flow.get("nodes", ())
        if node.get("unresolved") == "dynamic_suite"
        and isinstance(pin := node.get("inputs", {}).get("SuiteIndex"), dict)
        and pin.get("variable")
        and "parameter" not in pin
        and type(pin.get("default")) is int
        and pin["default"] in declared
        and pin["default"] != flow.get("suite")
        for pos, path in enumerate(flow.get("paths", ()))
        if path["nodes"][-1] == node["id"]
    ]
    event_kinds = sorted(
        {
            node.get("kind")
            for flow in flows
            for node in flow.get("nodes", ())
            if isinstance(node.get("kind"), str)
            and (
                node["kind"].startswith("On")
                or node["kind"].startswith("Group_")
                or node["kind"].startswith("StartTrigger")
            )
        }
    )
    evidence = {
        "group": group,
        "declared_suites": sorted(declared),
        "explicit_switch_targets": switches,
        "default_switch_targets": sorted({c["input"]["default"] for c in candidates}),
        "event_nodes": event_kinds,
    }
    if obs:
        evidence["group_observation"] = {
            **obs,
            **{k: [binding_observations(group, b) for b in obs[k]] for k in ("bindings", "unbound") if k in obs},
        }
    if step:
        evidence.update(_step_context(index, step, group, obs))
    if "suite" in term:
        evidence["target_suite"] = term["suite"]
        evidence["incoming_candidates"] = [c for c in candidates if c["input"]["default"] == term["suite"]]
        evidence["detached_switches"] = [
            {"flow": f["id"], "node": n["id"], "reason": n["reason"]}
            for f in flows
            for n in f.get("unplaced", ())
            if n.get("to_suite") == term["suite"] and n.get("reason") == "no_event_path"
        ]
    if "variable" in term:
        evidence["target_variable"] = term["variable"]
        evidence["writer_nodes"] = sorted(
            {
                node.get("kind")
                for flow in flows
                for node in flow.get("nodes", ())
                if "to_variable" in node and isinstance(node.get("kind"), str)
            }
        )
        evidence["written_values"] = sorted(
            {n["to_variable"] for f in flows for n in f.get("nodes", ()) if type(n.get("to_variable")) is int}
        )
        keys = {
            n.get("inputs", {}).get("Key")
            for f in flows
            for n in f.get("nodes", ())
            if n.get("kind") == "WriteGroupStateNode" and isinstance(n.get("inputs", {}).get("Key"), str)
        }
        keys.update(
            w["key"]
            for b in evidence.get("group_observation", {}).get("bindings", ())
            for w in b.get("writes", ())
            if isinstance(w["key"], str)
        )
        evidence["other_state_keys"] = sorted(keys - {"Quest_DefaultVar"})
    return evidence


def path_proofs(index):
    result = {}
    for key, step in index.steps.items():
        for term in step["completion"]["terms"]:
            for ref in term.get("incoming", ()):
                flow = index.flows[ref["flow"]]
                path = flow["paths"][ref["path"]]
                nodes = {n["id"]: n for n in flow["nodes"]}
                root, end = (nodes[path["nodes"][i]] for i in (0, -1))
                proof = {**ref, "condition": term["id"], "calls": path_calls(flow, path)}
                if "local_suite" in end:
                    member = root.get("local_member", {}).get("value")
                    proof.update(
                        kind="editor_suite",
                        member=member,
                        event=root["inputs"].get("EventName"),
                        marked=[flow["group"], member] in step.get("big_scene", {}).get("markers", []),
                    )
                elif "parallel" in flow:
                    proof.update(
                        kind="parallel_callback", trigger=flow["trigger_keys"][0], listener=flow["listener"]
                    )
                elif any(nodes[n]["kind"] == "SetSuiteIndex" for n in path["nodes"][:-1]):
                    proof.update(kind="after_set_suite", ports=[edge[1] for edge in path["edges"]])
                else:
                    continue
                result.setdefault(str(key), []).append(proof)
    return result
