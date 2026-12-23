"""Attach independently checked city registrations without extending the localized text sample."""

from __future__ import annotations

from scripts.branch_assets import ONGOING, token_for
from scripts.branch_city_tables import catalog
from scripts.branch_history import BASELINE, digest
from scripts.branch_search import search_comparison
from scripts.branch_state_checks import _versions
from zzz_story.playback.city_route import require
from zzz_story.playback.rescue_city import missing_rescue_scenes
from zzz_story.sources.reviewed import for_revision


def _registration_samples(source, resources, scripts, omitted):
    # Historical registrations cover the whole reviewed set. Only attach
    # them to scenes actually present in the current corpus.
    require(resources.keys() == {token_for(n) for n in scripts} - omitted, "对照演出清单与当前语料不符")
    groups = source["state_checks"]["scene_registrations"]
    baseline = _versions(groups, "演出登记", list(source["snapshots"]))
    require(baseline == dict(absent=[], changed={}, unavailable=[], same=len(scripts)), "对照演出清单与基线不同")
    numbered = {int(token.split(":")[1]): item for token, item in resources.items()}
    for group in groups:
        item = group["data"]
        missing, changed = set(item["absent"]), {int(k): row for k, row in item["changed"].items()}
        unknown = set(item["unavailable"])
        others = missing | changed.keys() | unknown
        require(others <= scripts.keys() and len(others) == len(item["absent"]) + len(changed) + len(item["unavailable"])
                and item["same"] == len(scripts) - len(others)
                and all(unknown == (set() if "OngoingTipsConfig" in source["snapshots"][v]["sha256"] else set(ONGOING))
                        for v in group["versions"]),
                "未登记和改换脚本的演出范围不符")
        for n, row in numbered.items():
            require(row["media"] == token_for(n), "演出登记类别不符")
            for v in group["versions"]:
                if n in unknown:
                    row.setdefault("unavailable_registration", []).append(v)
                elif n in changed:
                    row.setdefault("changed_registration", {})[v] = changed[n]
                else:
                    key = "absent_registration" if n in missing else "matching_registration"
                    row.setdefault(key, []).append(v)
    for row in resources.values():
        exact = row["matching_registration"]
        require(all(v in exact for v in [*row["matching_registration_and_text"], *row["different_text"]])
                and {v: r for v, r in row.get("changed_registration", {}).items() if v in source["counts"]} ==
                row["different_registration"], "带原文的演出与历史登记不符")


def _samples(source, snapshots, proof):
    groups = source["state_checks"]["city_samples"]
    versions = list(source["snapshots"])
    baseline = _versions(groups, "主城目标", versions)
    graphs = [v for v, r in source["snapshots"].items() if "MainCityGraphConfig" in r["sha256"]]
    defaults = versions[:versions.index(BASELINE) + 1]
    steps = {int(k) for k in proof["tasks"]}
    present = {k: [] for k in steps}
    total, targeted = 0, 0
    for group in groups:
        state = group["data"]
        for v in group["versions"]:
            tasks = snapshots[source["quest_equivalence"][v]]["tasks"]
            keys = steps.intersection(tasks)
            rows = [proof["tasks"][str(k)] for k in keys]
            tags = {str(t) for r in rows for t in r[-1]}
            poses = {proof["objects"][t][2] for t in tags if proof["objects"][t][2]}
            n = sum(bool(r[-1]) for r in rows)
            mentions = {str(k): tasks[k][5] for k in keys if tasks[k][5]} if v in defaults else None
            require(state == dict(steps=len(keys), targeted=n, objects=len(tags), poses=len(poses),
                                  action_keys=len(proof["actions"]), defaults=v in defaults, mentions=mentions,
                                  graphs=v in graphs), f"主城目标、交互或运行图覆盖不符 {v}")
            for k in keys:
                present[k].append(v)
            total += len(keys)
            targeted += n
    require(all(BASELINE in values for values in present.values())
            and set(baseline["mentions"]) == {k for k, row in proof["sections"].items() if row[2]}
            and all(str(value) == proof["sections"][k][2] for k, value in baseline["mentions"].items()),
            "主城任务或提及的委托与基线不符")
    summary = dict(versions=versions, graphs=graphs, defaults=defaults, text=list(source["counts"]),
                   task_rows=total, targeted_rows=targeted, steps=baseline["steps"], targeted=baseline["targeted"],
                   objects=baseline["objects"], poses=baseline["poses"], action_keys=baseline["action_keys"],
                   graph_steps=[4070206], trigger_verified=False)
    return summary, present


def attach_city_samples(index, quests, source, tasks, snapshots, resources, routes, scripts, expected):
    proof = catalog()
    data = index.diagnostics["data"]
    current = for_revision(proof, data["revision"])
    bindings = current["sources"]
    require(digest(proof) == expected and bindings["revision"] == data["revision"]
            and all(data["tables"][k]["sha256"] == h for k, h in bindings["tables"].items()),
            "主城客户端表或历史对照不符")
    summary, present = _samples(source, snapshots, proof)
    require(set(present) == {k for k, task in tasks.items() if not task["boundary"]}
            and [k for k in sorted(present) if tasks[k]["playback"].get("program")] == summary["graph_steps"],
            "路线外任务集合或主城调用变化")
    for key, samples in present.items():
        checks = tasks[key]["playback"]
        kind, label, section, parent, missions, tags = proof["tasks"][str(key)]
        step = index.steps[key]
        require((parent or None) == step["parent"] and label == step["city_path"]["label_key"]
                and missions == snapshots[BASELINE]["tasks"][key][4]
                and tags == [r["tag"] for r in checks.get("object_checks", ())], "当前任务、委托或目标不符")
        context = dict(versions=samples, kind=kind, section=section, targets=tags, missions=missions,
                       defaults=[v for v in samples if v in summary["defaults"]],
                       graphs=[v for v in samples if v in summary["graphs"]], trigger_verified=False)
        if raw := proof["sections"][str(key)][1]:
            context.update(unresolved_field_39=raw)
        checks["city_configuration"] = context
    omitted = missing_rescue_scenes(index)
    _registration_samples(source, resources, scripts, omitted)
    if omitted:
        summary["unavailable_context"] = sorted(omitted)
    program = tasks[4070206]["playback"]["program"]
    require(program["matching_configuration"] == source["graph_coverage"] ==
            [v for v in summary["graphs"] if v in summary["text"]], "主城运行图原文样本不符")
    program["matching_graph_and_mode"] = summary["graphs"]
    program["matching_mode_area"] = [v for v in summary["graphs"] if v in summary["defaults"]]
    program["comparison"] = search_comparison(index, quests, routes, proof, program)
    source["city_history"] = dict(**summary, sources=bindings, sha256=digest(current))
