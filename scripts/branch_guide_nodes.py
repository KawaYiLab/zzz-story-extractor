"""Reconstruct each registered guide layout before relating it to quest checks."""

from __future__ import annotations

from collections import Counter

from scripts.branch_city_checks import _samples
from scripts.branch_state_checks import _versions
from zzz_story.playback.city_route import require


def _variants(layouts, history, group, base, totals):
    key = base["id"]
    rows = []
    for version, layout in layouts.items():
        registered = history[version].get(group)
        same = key in layout["same"]
        changed = layout["changed"].get(str(key))
        retained = key in layout["retained"]
        require(not (same and changed is not None) and
                (same or changed is not None) == bool(registered or retained) and
                not (registered and retained), f"引导脚本与登记不一致 {version}/{key}")
        if not registered and not retained:
            continue
        nodes = base["nodes"] if same else changed
        require(nodes and all(type(tip) is int and tip >= 0 and type(end) is bool and isinstance(action, str)
                              for tip, end, action in nodes), f"引导节点格式不符 {version}/{key}")
        totals["samples"] += 1
        if retained:
            totals["retained"] += 1
        else:
            totals["registered"] += 1
            totals["registered_nodes"] += len(nodes)
            if not same:
                totals["changed"] += 1
        required = registered["required"] if registered else []
        # The same node sequence can outlive both a task condition and a page registration.
        item = dict(registered=bool(registered), required=required, matches_current_nodes=same,
                    node_count=len(nodes), end_positions=[i for i, (_, end, _) in enumerate(nodes) if end])
        if not same:
            item["nodes"] = nodes
        if not rows or any(rows[-1].get(k) != value for k, value in item.items()):
            rows.append(dict(**item, versions=[]))
        rows[-1]["versions"].append(version)
    return rows


def attach_nodes(source, guide, proofs, snapshots):
    """Store changed operands once per variant. Positions are zero-based throughout."""
    checks = source["state_checks"]
    versions = list(source["snapshots"])
    _versions(checks["guide_nodes"], "界面脚本", versions)
    _versions(checks["guide_extra"], "旧版提示键", list(snapshots))
    layouts = _samples(checks["guide_nodes"])
    history = _samples(checks["guide_history"])
    keys = {s["id"] for g in proofs["groups"].values() for s in g["scripts"]}
    for v, layout in layouts.items():
        same, retained = layout["same"], layout["retained"]
        require(len(set(same)) == len(same) and len(set(retained)) == len(retained)
                and (set(same + retained) | set(map(int, layout["changed"]))) <= keys,
                f"引导脚本重复或未核对 {v}")
    totals = Counter()
    for group, base in proofs["groups"].items():
        entry = guide["groups"][int(group)]
        entry["node_history"] = {
            s["id"]: _variants(layouts, history, group, s, totals) for s in base["scripts"]
        }
    guide["historical_nodes"] = dict(scope="configured_nodes", **totals, trigger_verified=False)
