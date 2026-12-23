"""Match versioned commission entries to current levels without backdating their scripts."""

from __future__ import annotations

from scripts.branch_consumers import matches_terms
from scripts.branch_history import BASELINE, condition_ids
from scripts.branch_level_history import CONTROLS, MISSIONS, VARIANTS
from scripts.branch_state_checks import _versions
from scripts.branch_state_history import state_reads
from zzz_story.playback.city_route import require

# Only the two rescue steps have verified script calls. The other four
# entries supply area order or a level reference, not a dialogue order.
CITY_MISSIONS = {
    10020203: 10010201, 10020261: 10019810, 10020264: 10019811,
    10020180: 12240101, 10020243: 19900101, 10020303: 19900102,
}


def _rows(source, table, versions):
    groups = source["state_checks"][table]
    _versions(groups, table, versions)
    return {v: {int(i): row for i, row in block["data"].items()} for block in groups for v in block["versions"]}


def _hooks(row):
    return [i for i, mode in row["mentions"] if mode == "Battle"]


def _board_links(mission, events):
    return [dict(event=n, hooks=hooks) for n in sorted(mission.get("board", ())) if (hooks := _hooks(events[n]))]


def _matches_battle(index, event, row, paths):
    entry = index.legacy.get(f"battle:{event}")
    if not entry or not paths:
        return False
    return (all(entry[k] == row[k] for k in ("level", "before", "after"))
            and entry["asset"] == paths["assets"]["0"])


def _matches_area(index, level, paths):
    current = index.legacy.get(f"level:{level}")
    if not current or not paths:
        return False
    scripts = current["scripts"]
    return ({str(s["area"]): s["asset"] for s in scripts} == paths["assets"]
            and current["variables"] == paths["variables"]
            and all(paths["changes"].get(str(s["area"])) == s["stage_change"]
                    for s in scripts if "stage_change" in s))


def _check_names(index, quests, missions, names):
    for version, rows in missions.items():
        if version in names:
            require(rows.keys() == names[version].keys(), "历史委托名称缺失")
        for key, row in rows.items():
            q = quests[key]
            require(q["kind"] == 3 and row["name_key"] == q["name_key"]
                    and (version not in names or names[version][key] == q["name"]),
                    f"同编号委托的名称不同 {key}")
            if key in VARIANTS:
                main = VARIANTS[key]
                require(row["same_text_as"] == main and all(
                    q[f] == quests[main][f] for f in ("name_key", "description_key", "target_key")
                ), f"同名委托的目标或说明不同 {key}")
            if version == BASELINE and (row["activation"] or row["completion"]):
                gates = {int(i): rule for i, rule in row["gates"].items()}
                require(all(matches_terms(index.steps[key][f], row[f], gates) for f in ("activation", "completion")),
                        f"委托条件与当前索引不同 {key}")


def _alternatives(index, missions, events):
    """A state-2 check, a shared battle group and a lookup mapping are distinct facts."""
    result = []
    for key, main in VARIANTS.items():
        observed = [v for v in missions if key in missions[v]]
        baseline = missions[BASELINE][key]
        mapping_versions = []
        for v in observed:
            row = missions[v][key]
            gates = {int(i): r for i, r in row["gates"].items()}
            expr = row["activation"]
            reads = state_reads(expr, gates)
            require(expr == baseline["activation"] and row["completion"] == baseline["completion"]
                    and gates == {int(i): r for i, r in baseline["gates"].items()}
                    and "|" not in expr and [(k, s) for _, k, s in reads if k == main] == [(main, 2)]
                    and set(gates) == set(condition_ids(expr) + condition_ids(row["completion"])),
                    f"同名委托入口不再检查原委托的状态 2 或其他条件改变 {key}")
            if "mapping" in row:
                require(row["mapping"] == main and not row["stages"]
                        and row["floors"] == missions[v][main]["floors"], "映射委托混入另一关卡")
                mapping_versions.append(v)
            require(row["group"] == baseline["group"] and row["stages"] == baseline["stages"],
                    "同名委托的战斗组不同")
        facts = dict(mission=key, original=main, versions=observed, activation=expr, reads=reads,
                     completion=baseline["completion"], gate_ids=condition_ids(expr), mapping_versions=mapping_versions,
                     trigger_verified=False, inherits_calls=False)
        if mapping_versions:
            alias = index.legacy[f"mapping:{key}"]
            require(mapping_versions[0] == "1.7" and alias["mission"] == main and alias["client"] == baseline["client"]
                    and f"mission:{key}" not in index.legacy, "当前委托映射或原委托不一致")
            facts["kind"] = "mapping"
        else:
            stage, = baseline["stages"]
            event = stage["event"]
            shared = baseline["group"] == main
            require(all(events[v][event] == events[BASELINE][event] for v in observed)
                    and not events[BASELINE][event]["before"] and not events[BASELINE][event]["after"],
                    "同名委托出现新演出")
            if shared:
                require(all(missions[v][main]["stages"] == missions[v][key]["stages"] for v in observed),
                        "两项委托的共用战斗组不符")
            else:
                require(index.legacy[f"mission:{key}"]["groups"] == [stage], "同名委托当前战斗组不同")
            facts.update(kind="shared_group" if shared else "separate_group", group=baseline["group"],
                         event=event, level=events[BASELINE][event]["level"])
        result.append(facts)
    return result


def _direct(index, key, mission, tasks, missions, events, assets, snapshots):
    """Compare event identity before comparing level paths. IDs of equivalent group rows may differ."""
    current = index.legacy[f"mission:{mission}"]
    group, = current["groups"]
    event = group["event"]
    level = index.legacy[f"battle:{event}"]["level"]
    checks = tasks[key]["playback"]
    require(all(s["tasks"][key][4] == [mission] for s in snapshots.values())
            and any(g["mission"] == mission and g["listed"] for g in index.steps[key]["legacy"]),
            "主城任务没有登记这项委托")
    samples, unbound, ids = [], [], {}
    for version, rows in missions.items():
        row = rows[mission]
        if not row["stages"]:
            require(not row["group"] and row["floors"], "缺少棋盘登记和战斗组")
            unbound.append(version)
            continue
        stage, = row["stages"]
        require(row["client"] == current["client"] and row["group"] == mission
                and stage["stage"] == group["stage"] == 1 and stage["event"] == event
                and _matches_battle(index, event, events[version][event], assets[version][level])
                and _matches_area(index, level, assets[version][level]), f"委托关卡、区域或变量发生变化 {mission}")
        samples.append(version)
        ids.setdefault(stage["id"], []).append(version)
    require(BASELINE in ids[group["id"]], "基线战斗组编号不符")
    matched = [v for v in samples if v in snapshots]
    areas = sorted(map(int, assets[BASELINE][level]["assets"]))
    for route in checks.get("level_routes", ()):
        require((route["mission"], route["level"]) == (mission, level)
                and all(a["area"] in areas for a in route["areas"])
                and route["variable"] in assets[BASELINE][level]["variables"], "关卡分区缺少场景或控制变量")
        route["versions"]["matching_level"] = matched
    for battle in checks.get("battles", ()):
        require((battle["mission"], battle["event"]) == (mission, event)
                and all(c["area"] in areas for c in battle["calls"]), "对白不在对应战斗区域")
        battle["matching_configuration"] = [v for v in matched if v in battle["matching_city_condition"]]
    for ref in checks["references"]:
        if ref["category"] == "level_call":
            require(ref["mission"] == mission and ref["area"] in areas, "对白引用的区域不在关卡内")
            ref["matching_level_and_text"] = [v for v in ref["matching_samples"] if v in matched]
    return dict(step=key, mission=mission, event=event, level=level, areas=areas, versions=samples,
                no_direct_group=unbound, row_ids=[dict(id=k, versions=v) for k, v in ids.items()],
                complete_samples=matched, scope="level_registration", historical_call_verified=False,
                trigger_verified=False)


def _board(index, missions, events, assets):
    boards = []
    for mission in (10010201, 10010302, 10019801, 10019810, 10019811):
        row = missions[BASELINE][mission]
        all_rows = [v for v in missions if "board" in missions[v][mission]]
        selected = _board_links(row, events[BASELINE])
        require(all_rows[0] == "1.7" and index.legacy[f"mission:{mission}"]["board"] == selected,
                "棋盘候选战斗与实际登记的入口不一致")
        typed = []
        for v in all_rows:
            require(missions[v][mission]["board"] == row["board"], "棋盘候选战斗不同")
            if tuple(map(int, v.split("."))) >= (2, 6):
                require(all(mode is None for n in row["board"] for _, mode in events[v][n]["mentions"]),
                        "棋盘事件类型在后续样本重新出现")
                continue
            require(_board_links(row, events[v]) == selected, "棋盘事件类型不同")
            typed.append(v)
        require(typed and typed[-1] == BASELINE, "棋盘游戏类型的版本范围改变")
        for entry in selected:
            event = entry["event"]
            cfg = events[BASELINE][event]
            require(_matches_battle(index, event, cfg, assets[BASELINE][cfg["level"]]),
                    "棋盘战斗的资源或演出列不符")
        boards.append(dict(mission=mission, candidates=row["board"], typed_links=selected, versions=all_rows,
                           typed_versions=typed, trigger_verified=False, order_verified=False))
    return boards


def attach_levels(index, quests, tasks, source, snapshots):
    versions = list(source["snapshots"])
    missions = _rows(source, "level_missions", versions)
    events = _rows(source, "level_events", versions)
    assets = _rows(source, "level_assets", versions)
    names = _rows(source, "mission_names", list(snapshots))
    _check_names(index, quests, missions, names)
    require(set(missions[BASELINE]) == set(MISSIONS) | VARIANTS.keys(), "委托样本不全")
    for v in versions:
        for event in CONTROLS:
            require(_matches_battle(index, event, events[v][event], assets[v][events[v][event]["level"]]),
                    f"战斗前后演出列与已核实的对照组不符 {v}/{event}")
    source["level_controls"] = list(CONTROLS)
    source["mission_variants"] = _alternatives(index, missions, events)
    source["board_checks"] = _board(index, missions, events, assets)
    registrations = source["level_registrations"] = []
    for key, mission in CITY_MISSIONS.items():
        item = _direct(index, key, mission, tasks, missions, events, assets, snapshots)
        registrations.append(item)
        tasks[key]["playback"]["level_registration"] = mission
    return missions, events, assets
