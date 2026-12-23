"""Cross-check both rescue missions, the shared exit and the independent replay gates."""

from __future__ import annotations

from scripts.branch_history import BASELINE
from zzz_story.playback.city_route import require
from zzz_story.playback.rescue_city import other_rescue_path, rescue_path_checks

RESCUE_ROUTE = (
    10020277, 10020278, 10020250, 10020253, 10020256, 10020251, 10020252, 10020254,
    10020257, 10020259, 10020255, 10020260, 10020261, 10020258,
    10020262, 10020265, 10020263, 10020264, 10020266, 10020280,
)
ARCHIVE = {108032011: 5019001, 108032012: 1019001, 108032014: 1019002, 108032016: 5019003}
ENTRIES = [108032011, 108032016]
TAPES = {1100201: 5, 12222201: 10018}
_MISSIONS = {10020261: (10019810, 5040110, 30100171), 10020264: (10019811, 106030808, 30100172)}
_CALLS = {
    10020261: (
        (3019030, 504011001, 38, False, None), (3019008, 504011001, 39, True, None),
        (3019009, 504011002, 39, True, None), (3019031, 504011003, 22, False, 18),
        (3019010, 504011003, 54, False, None),
    ),
    10020264: ((3019019, 0, 81, True, 23),),
}
_LETTERS = {10020278: (1040610012, 10904, ""), 10020255: (1040610015, 10902, "1040140040")}


def check_archive(files, perform, *, later):
    """Check all owners and all positions, including episodes outside the first season."""
    values = {*ARCHIVE.values(), 1019003, 1019004, 3019027, 3019028}
    owners = {k: row[0] for k, row in perform.items() if row[0] in values}
    require(owners == ARCHIVE, "搜救演出的录像登记变化或另有登记")
    actual = {k: [t, list(ids)] for k, (t, ids) in files.items() if ARCHIVE.keys() & set(ids)}
    expected = {k: [t, ENTRIES] for k, t in TAPES.items() if later or k == 1100201}
    require(actual == expected, "搜救演出在回放目录中另有位置或缺失")


def _gate(tape, condition=None, target=None):
    row = dict(tape=tape, entries=[[k, ARCHIVE[k]] for k in ENTRIES])
    if condition:
        row.update(expression=str(condition), checks=[[condition, target, 3]])
    return row


def replay_checks(source):
    samples = source["quest_equivalence"]
    gates = [
        dict(episode=1100201, tape=5, condition=1140140039, step=10020266, state=3, versions=[]),
        dict(episode=12222201, tape=10018, condition=1640006702, step=1203670116, state=3, versions=[]),
    ]
    seen = []
    for group in source["state_checks"]["replays"]:
        for version in group["versions"]:
            later = tuple(map(int, version.split("."))) >= (2, 5)
            data = group["data"]
            old = _gate(5) if later else _gate(5, 1140140039, 10020266)
            new = _gate(10018, 1640006702, 1203670116) if later else None
            require(data["1100201"] == old and data.get("12222201") == new
                    and (samples[version] == BASELINE) == later, "搜救回放解锁条件与路线版本不符")
            gates[int(later)]["versions"].append(version)
            seen.append(version)
    require(seen == list(samples) and all(g["versions"] for g in gates), "搜救回放版本不全")
    return gates


def level_checks(step, playback):
    """Use the level witness for order. Reference rows describe membership only."""
    mission, event, condition = _MISSIONS[step]
    require(len(playback.get("battles", ())) == 1, "搜救关卡绑定缺失或重复")
    battle, = playback["battles"]
    require((battle["mission"], battle["event"], battle["condition"], battle["state"]) ==
            (mission, event, condition, 3) and battle["current_call_verified"] is True
            and battle["historical_call_verified"] is False and battle["trigger_verified"] is False,
            "搜救关卡与任务完成检查不符")
    refs = [(r["media"], r["area"], r["node"], r["mission"]) for r in playback["references"]
            if r["category"] == "level_call" and r["current_call_verified"] is True]
    expected = _CALLS[step]
    require(len(battle["calls"]) == len(refs) == len(expected), "搜救关卡调用缺失或重复")
    calls = []
    for row, (number, area, node, macro, gate) in zip(battle["calls"], expected, strict=True):
        media = f"perform:{number}"
        triggers = [dict(node=gate, kind="LDAddInteract", port="OnInteract")] if gate else []
        require((media, area, node, mission) in refs and (row["media"], row["area"], row["node"]) ==
                (media, area, node) and row["interaction_gates"] == triggers and row["macro_interaction"] is macro
                and row["interaction"] is bool(macro or gate), "搜救关卡调用、位置或交互回调不符")
        before = row["predecessors"]
        if calls:
            prior = calls[-1]
            kind = "finish" if prior["area"] == area else "checkpoints"
            require(len(before) == 1 and all(before[0][k] == prior[k] for k in ("media", "area", "node"))
                    and before[0]["proof"]["kind"] == kind, "搜救演出前后关系与关卡证据不符")
        else:
            require(not before, "搜救开场另有前置演出")
        calls.append(row)
    return [row["media"] for row in calls]


def _route_edges(tasks, later):
    for pos, key in enumerate(RESCUE_ROUTE):
        previous = list(RESCUE_ROUTE[pos - 1:pos]) if pos else ([] if later else [10021174])
        if later and key == 10020280:
            previous.append(10021185)
        require(tasks[key][:2] == [previous, list(RESCUE_ROUTE[pos + 1:pos + 2])],
                f"搜救路线的前后关系变化 {key}")
    require(tasks[10021174][1] == ([] if later else [10020277])
            and (tasks[10021185][:2] == [[], [10020280]] if later else 10021185 not in tasks),
            "驱动盘引导与搜救入口、汇合点不符")


def attach_route(index, tasks, source, snapshots, rules):
    track, other = rescue_path_checks(index), other_rescue_path(index)
    require(track and track["steps"] == list(RESCUE_ROUTE[:-1]) and other
            and index.steps[other["steps"][-1]]["city_path"]["next"] == [1203670116]
            and index.steps[1203670116]["city_path"]["previous"] == [other["steps"][-1]]
            and index.steps[1203670116]["parent"] == other["parent"], "两条搜救路线或委托状态检查不符")
    current = {}
    for key in (*RESCUE_ROUTE, 10021174, 10021185):
        step = index.steps[key]
        require(step["parent"] == 100301001, "搜救路线跨越父任务")
        current[key] = [step["city_path"].get(k) for k in ("previous", "next")]
    _route_edges(current, True)
    direct = {str(k): level_checks(k, tasks[k]["playback"]) for k in _MISSIONS}
    checks = {}
    for key, (condition, group, gate) in _LETTERS.items():
        term = dict(id=condition, kind=3061, arguments=f"LetterGroupID:{group}|Status:2")
        require(index.steps[key]["completion"] == dict(expression=str(condition), logic="single", terms=[term])
                and all(rules[condition][k] == v for k, v in term.items()), "搜救私信完成状态不符")
        checks[str(key)] = dict(condition=condition, group=group, status=2, gate=gate)
    require(rules[1040140040]["kind"] == 3014 and rules[1040140040]["arguments"] == "ID:10020259|State:3",
            "搜救私信入口的前置状态不符")
    checks["10020255"].update(previous=10020259, state=3)
    require(set(snapshots) == set(source["quest_equivalence"].values()), "搜救任务样本不完整")
    for version, snapshot in snapshots.items():
        _route_edges(snapshot["tasks"], version == BASELINE)
        for key in RESCUE_ROUTE:
            step = index.steps[key]
            expected = [step[field]["expression"] for field in ("activation", "completion")]
            expected.append([_MISSIONS[key][0]] if key in _MISSIONS else [])
            require(snapshot["tasks"][key][2:5] == expected, f"搜救任务条件或委托变化 {version}/{key}")
        for _, group, gate in _LETTERS.values():
            require(snapshot["messages"][group][:2] == [gate, 10037], "搜救私信组或入口有变化")
    source["rescue_route"] = dict(
        steps=[*track["steps"], 10020280], join=10020280, alternate_predecessors={"10020280": [10021185]},
        links={str(k): dict(next=current[k][1], parent=index.steps[k]["parent"]) for k in track["steps"]},
        direct_level_calls=direct, missions=track["missions"], between=track["between"],
        state_conditions={str(k): {field: index.steps[k][field]["expression"] for field in ("activation", "completion")}
                          for k in _MISSIONS},
        letters=checks, replays=replay_checks(source), independent_path=other,
        static_order_verified=True, runtime_order_verified=False, trigger_verified=False,
    )
