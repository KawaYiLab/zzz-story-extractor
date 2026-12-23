"""Independent city assignments that check a first-season branch objective."""

from __future__ import annotations

from scripts.branch_assets import token_for
from scripts.branch_consumers import matches_terms
from scripts.branch_contact_history import _path
from scripts.branch_history import BASELINE, digest
from scripts.branch_state_checks import _versions
from zzz_story.playback.branch_detours import (
    ENTRIES,
    ROUTES,
    detour_path,
    detour_progress,
)
from zzz_story.playback.city_route import require
from zzz_story.playback.detour_scenes import (
    DETOUR_MEDIA,
    scene_comparison,
    shared_scenes,
    supply_comparisons,
)

OTHER = {1003990310: (10039903, 3), 1003015010: (None, 1), 1303000810: (130300080, 1)}


def _paths(quests):
    require(not ROUTES.keys() & quests.keys() or ROUTES.keys() <= quests.keys(), "独立委托只出现部分入口")
    for root, (parent, count) in (OTHER | ROUTES).items():
        if root not in quests and root in ROUTES:
            continue
        keys = [root]
        while following := quests[keys[-1]][5]:
            require(len(following) == 1 and following[0] not in keys and len(keys) < count,
                    f"独立委托出现分叉、循环或额外步骤 {root}")
            keys.extend(following)
        require(len(keys) == count and (not parent or quests[parent][1] == 4), f"独立委托长度或父任务类型变化 {root}")
        yield root, parent, keys


def detour_state(quests, rules):
    return {root: _path(quests, keys, rules) for root, _, keys in _paths(quests)}


def _city_signature(tasks, actors, poses, registrations):
    """Only fields present on both sides of the 2.6 table changes."""
    tags = {tag for row in tasks.values() for tag in row[-1]}
    objects = {tag: actors[tag][:3] for tag in tags}
    states = {pose: poses[pose] for _, _, pose in objects.values() if pose}
    return digest([tasks, objects, states, registrations])


def detour_city(city, quests):
    owners = {parent for parent, _ in ROUTES.values()}
    tasks = {k: [r[1], *r[3:]] for k, r in city.tasks.items() if r[3] in owners}
    expected = {k for root, _, keys in _paths(quests) if root in ROUTES for k in keys}
    require(expected == tasks.keys() and quests.keys() & owners == {r[1] for r in tasks.values()},
            "独立委托的任务表与主城表范围不同")
    if not expected:
        return None
    require(city.graphs is not None and not any((owners | expected).intersection(r[2]) for r in city.graphs.values()),
            "独立委托发现新的主城运行图关联")
    poses = {p: [v[i:i+3] for i in (0, 3, 6) if v[i]] for p, v in city.poses.items()}
    registrations = {t: city.perform[int(t.split(":")[1])] for t in DETOUR_MEDIA}
    return _city_signature(tasks, city.objects, poses, registrations)


def _checked_city(index, source, snapshots, keys):
    groups = source["state_checks"]["detour_city"]
    baseline = _versions(groups, "独立委托主城", list(source["snapshots"]))
    sample = snapshots[BASELINE]
    tasks = {k: [s["label"], s["parent"], s["missions"], s["targets"]]
             for k, s in sample["catalog"].items() if k in keys}
    registrations = {}
    for token in DETOUR_MEDIA:
        item = index.media[token]
        registrations[token] = [item["type_id"], item["assets"]["M"], item["assets"]["F"]]
    versions = [v for group in groups if group["data"] for v in group["versions"]]
    require(len(groups) == 2 and groups[0]["data"] is None and groups[1]["versions"][0] == BASELINE
            and len(tasks) == sum(n for _, n in ROUTES.values())
            and _city_signature(tasks, sample["actors"], sample["poses"], registrations) == baseline,
            "独立委托的主城对象、姿态、任务或演出登记不符")
    tags = {tag for row in tasks.values() for tag in row[-1]}
    return dict(versions=versions, steps=len(tasks), targeted=sum(bool(t[-1]) for t in tasks.values()),
                objects=len(tags), poses=len({sample["actors"][k][2] for k in tags} - {0}),
                registrations=len(registrations), graph_steps=[], trigger_verified=False)


def _cargo_samples(source, cargo):
    groups = source["state_checks"]["cargo"]
    versions = list(source["snapshots"])
    _versions(groups, "苏茜的空洞委托", versions)
    goals = [s["step"] for s in cargo["steps"]]
    for group in groups:
        typed = group["data"]["typed"]
        require(group["data"] == dict(mission=cargo["mission"], goals=goals, map=cargo["map"], typed=typed,
                                      battle_event=cargo["battle_event"] if typed else None)
                and all((versions.index(v) <= versions.index(BASELINE)) == typed for v in group["versions"])
                and cargo["battle"] == cargo["level"] == 10101007 and not cargo["before"] and not cargo["after"]
                and cargo["reward"] == 103170001, "历史货箱、空洞目标或战斗入口与当前不符")
    return dict(versions=versions, typed=[v for g in groups if g["data"]["typed"] for v in g["versions"]],
                trigger_verified=False)


def detour_catalog(city, quests, text):
    result = {}
    for root, parent, keys in _paths(quests):
        if root in ROUTES:
            require({k for k, row in city.items() if row[1] == parent} == set(keys), "独立委托有未连接的目标")
        for key in keys:
            label, owner, _, _, targets, missions, hint, _ = city[key]
            require((owner or None) == parent and key not in result, f"独立委托的所属任务变化 {key}")
            q = quests[key]
            result[key] = dict(parent=parent, label=label, targets=targets, missions=missions,
                               mentioned=int(hint) if hint else None,
                               target=digest(text.get(q[3], "").strip()), description=digest(text.get(q[2], "").strip()))
    return result


def _current_steps(index, quests, root, history, snapshots):
    parent, count = (ROUTES | OTHER)[root]
    keys = [r["step"] for r in history]
    require(len(keys) == len(set(keys)) == count and keys[0] == root, f"独立任务范围不符 {root}")
    result = []
    for pos, row in enumerate(history):
        key = row["step"]
        current, quest = index.steps[key], quests[key]
        cfg = snapshots[BASELINE]["catalog"][key]
        path = current["city_path"]
        require(current["parent"] == cfg["parent"] == parent and current["chain"] == root
                and current["offset"] == pos and quest["kind"] == 5
                and path["previous"] == row["previous"] == quest["previous"] == keys[max(pos - 1, 0):pos]
                and path["next"] == row["next"] == quest["next"] == keys[pos + 1:pos + 2],
                f"独立任务前后关系不一致 {key}")
        require(cfg["label"] == path["label_key"] and cfg["targets"] == current.get("city_targets", [])
                and all(cfg[f] == digest(quest[f].strip()) for f in ("target", "description")),
                f"独立任务对象或文字不一致 {key}")
        gates = {int(n): r for n, r in row["gates"].items()}
        require(all(matches_terms(current[f], row[f], gates) for f in ("activation", "completion")),
                f"独立任务的现行条件不符 {key}")
        versions = [v for v, state in snapshots.items() if state["catalog"].get(key) == cfg]
        require(versions == ([BASELINE] if root in ROUTES else list(snapshots)), "独立委托的主城样本不一致")
        objects = []
        for tag in cfg["targets"]:
            npc, point, pose, actions = snapshots[BASELINE]["actors"][tag]
            legacy = index.legacy.get(f"object:{tag}")
            require(not legacy or legacy["position"] == point, "当前对象与历史站位不一致")
            objects.append(dict(tag=tag, npc=npc, position=point, pose=pose, interactions=actions,
                                current_position_checked=bool(legacy)))
        result.append(dict(**row, target=quest["target"], objects=objects, label_key=cfg["label"],
                           missions=cfg["missions"], mentioned=cfg["mentioned"], catalog_versions=versions))
    return result


def _comparison(index, quests, number, steps, routes, locations, resources):
    token = token_for(number)
    chapter, page, anchor, original = locations[token]
    result = scene_comparison(index, quests, number, routes)
    ref = result["step"]
    require(chapter == "Chapter01" and page == "Chapter01-unplaced" and original["media"] == token
            and original["sequence_status"] == "unplaced" and ref in steps
            and resources[token]["matching_registration_and_text"] == [BASELINE],
            f"独立委托对白所在页或登记有变化 {number}")
    if result["scope"] == "position_and_actor":
        obj, = steps[ref]["objects"]
        require(obj["current_position_checked"] and obj["tag"] == result["routes"]["F"]["show"],
                "独立委托的开场对象与历史样本不符")
    return dict(result, page=page, anchor=anchor)


def _entrance(root, paths, tasks):
    condition, subject, value, scenes = ENTRIES[root]
    first = paths[root][0]
    kind = 3540 if value == 4 else 3014
    checks = tasks[subject]["playback"]
    read, = [r for r in checks["quest_consumers"] if r["reader"] == root and r["field"] == "activation"]
    require(first["gates"][str(condition)] == [kind, f"ID:{subject}|State:{value}", 1, 2]
            and read["condition"] == condition and read["same_current_read"]
            and read["expression"] == first["activation"] and read["versions"][0] == BASELINE
            and [r["media"] for r in checks["references"] if r.get("root") == root] == list(map(token_for, scenes)),
            "独立委托的入口条件、读取位置或对白不同")
    return dict(subject=subject, kind=kind, condition=condition, state=value, versions=read["versions"])


def _check_goals(index, steps):
    for before, after, mission in ((225020101, 225020102, 10010002), (225040106, 225040107, 122811101),
                                   (225060102, 225060103, 12240101), (1003990310, 1003990320, 10010008)):
        gate = steps[after]
        require(steps[before]["mentioned"] == mission and steps[before]["next"] == [after]
                and gate["missions"] == [mission] and any(
                    rule == [3010 if mission == 10010008 else 3014, f"ID:{mission}|State:3", 1, 2]
                    for rule in gate["gates"].values()), "独立委托的任务提示、登记或状态检查不符")
    require(steps[225060103]["completion"] == "1191750001|1140140040"
            and steps[225060103]["gates"]["1191750001"] == [3175, "quest:3|sub:13", 1, 2]
            and steps[225050105]["gates"] == {"30120042": [3012, "ID:43", 1, 2]}
            and steps[225070102]["completion"] == "1050140001" and steps[225070103]["completion"] == "1090140028"
            and not steps[225070104]["completion"], "拉力、作战桌或邀约条件变化")
    for key, group, page in ((225030105, 96, "MainCityNyakichiPage"), (225040110, 202, "AbyssS3EntrancePage")):
        actual, = index.steps[key]["city_tutorial"]["groups"]
        condition = steps[key]["completion"]
        require(steps[key]["gates"][condition] == [3080, f"GroupID:{group}", 1, 2]
                and (actual["condition"], actual["group"], actual["page"]) == (int(condition), group, page),
                "引导页面与任务完成条件不一致")
        steps[key]["tutorial"] = dict(group=group, page=page)


def _other_paths(index, source, steps, groups):
    """The invitation, the return letter and the unrelated graffiti job have
    different readers. The SMS tables retain jumps that do not form a path.
    """
    openings, letters = [], []
    for group in groups:
        data = group["data"]
        first, second, last = data["1003990310"]
        alternate, = data["1003015010"]
        daybreak, = data["1303000810"]
        require(first["completion"] == "1060619902" and second["completion"] == "1060109903"
                and last["completion"] == "1060619903" and not second["activation"] and not last["activation"]
                and first["gates"]["1060619902"] == [3061, "LetterGroupID:9903|Status:2", 1, 2]
                and last["gates"]["1060619903"] == [3061, "LetterGroupID:9904|Status:2", 1, 2]
                and second["gates"]["1060109903"] == [3010, "ID:10010008|State:3", 1, 2]
                and daybreak["gates"] == {"1040140297": [3014, "ID:4025201|State:3", 1, 2],
                                          "1043212001": [3212, "Week:0|TimePeriod:4", 1, 2]},
                "安德鲁的委托、私信或独立凌晨检查发生变化")
        openings.append(first["activation"])
        letters.append(alternate["completion"])
        require(alternate["gates"][alternate["completion"]] in (
            [3061, "LetterGroupID:2005001|Status:2", 1, 2], [3007, "", 1, 2],
        ), "涂鸦委托完成条件发生变化")
    require(openings == ["1040140217&30070025", "1040140218", "1040150057&1060140102", "1040150057&1060140102"]
            and letters == ["1060610150"] * 3 + ["30070001"], "牧羊人私信的历史变化与复核不一致")
    for group in source["state_checks"]["contacts"]:
        initial, end, other = (group["data"][str(k)] for k in (9903, 9904, 2005001))
        require(initial["references"] == [1003990320] and initial["companion"] == [10010008]
                and other["references"] == [10135101] and other["companion"] == [10030150]
                and all(g["contact"] == 10033 for g in (initial, end, other)), "牧羊人私信的任务引用变化")
        if initial["gate"] is not None:
            require(initial["gate"] == "" and end["gate"] == steps[1003990320]["completion"]
                    and end["gates"] == steps[1003990320]["gates"] and other["gate"] == "30070099"
                    and other["gates"]["30070099"] == [3007, "", 999, 2], "委托回报条件或另一私信入口有变化")
        else:
            require(end["gate"] is None and other["gate"] is None, "新版私信条件字段不一致")
    for key, group in ((1003990310, 9903), (1003990330, 9904)):
        letter, = index.steps[key]["city_letters"]
        messages = source["message_scripts"]
        require(letter["group"] == group and letter["contact"] == 10033
                and letter["required"] == dict(id=int(steps[key]["completion"]), status=2)
                and (not messages or messages[group]["script_sha256"] == letter["script_sha256"]),
                "安德鲁委托私信与当前索引不一致")
        steps[key]["letter"] = dict(group=group, status=2, contact=10033, playback_verified=False)


def attach_detours(index, quests, tasks, source, snapshots, routes, locations, resources):
    groups = source["state_checks"]["detours"]
    baseline = _versions(groups, "独立委托", list(source["snapshots"]))
    current = groups[-1]["data"]
    paths = {}
    for root in ROUTES | OTHER:
        versions = [g["data"].get(str(root)) for g in groups]
        if root in ROUTES:
            require(versions == [None, None, baseline[str(root)], baseline[str(root)]],
                    "独立委托的历史任务表发生变化")
        else:
            require(all([[p["step"], p["previous"], p["next"]] for p in v] ==
                        [[p["step"], p["previous"], p["next"]] for p in current[str(root)]] for v in versions),
                    "旧委托的历史顺序发生变化")
        paths[root] = _current_steps(index, quests, root, current[str(root)], snapshots)
    steps = {row["step"]: row for rows in paths.values() for row in rows}
    keys = {s["step"] for root in ROUTES for s in paths[root]}
    source["detour_city"] = _checked_city(index, source, snapshots, keys)
    _check_goals(index, steps)
    _other_paths(index, source, steps, groups)
    source["side_checks"] = {k: paths[k] for k in OTHER}
    source["detours"] = []
    for root in ROUTES:
        entrance = _entrance(root, paths, tasks)
        path = paths[root]
        name = index.steps[root]["parent_name"]
        order = detour_path(index, quests, ROUTES[root][0])
        require(order == [r["step"] for r in path], "入口查询与历史任务顺序不同")
        progress = detour_progress(index, quests, order)
        require(len(progress["entrance"]) == len(path[0]["gates"]), "入口条件不完整")
        scenes = [_comparison(index, quests, n, {r["step"]: r for r in path}, routes, locations, resources)
                  for n in ENTRIES[root][3]]
        if root == 225040101:
            supply = supply_comparisons(index, quests, order, routes)
            require(len(supply) == 3, "哨站后勤的共同目标或对白变更")
            for row in supply:
                token = row["media"]
                chapter, page, anchor, original = locations[token]
                require(chapter == "Chapter01" and page == "Chapter01-unplaced" and original["media"] == token
                        and original["sequence_status"] == "unplaced"
                        and BASELINE in resources[token]["matching_registration_and_text"]
                        and any(r["media"] == token and r["category"] == "dialogue_comparison"
                                for r in tasks[row["peer"]]["playback"]["references"]), "哨站后勤的对照来源有变化")
                scenes.append(dict(row, page=page, anchor=anchor))
        record = dict(root=root, parent=ROUTES[root][0], name=name, entry=entrance, steps=path,
                      comparisons=scenes, progress=progress, sequence_scope="quest_edges", trigger_verified=False)
        if shared := shared_scenes(index, quests, order, routes):
            record["shared"] = shared
        if client := progress.get("client"):
            if cargo := client.get("cargo"):
                record["cargo_samples"] = _cargo_samples(source, cargo)
            for step, current_step in zip(path, client["children"], strict=True):
                require(step["step"] == current_step["step"] and step["mentioned"] == current_step["mentioned"]
                        and step["missions"] == [r["id"] for r in current_step["listed"]]
                        and [(o["tag"], o["npc"], o["position"]) for o in step["objects"]]
                        == [(o["tag"], o["npc"], o["position"]) for o in current_step["objects"]],
                        f"独立委托的对象或委托登记与历史主城表不符 {step['step']}")
        source["detours"].append(record)
        for key in tasks:
            if any(r["reader"] == root and r["field"] == "activation"
                   for r in tasks[key].get("playback", {}).get("quest_consumers", ())):
                tasks[key]["playback"].setdefault("independent_entries", []).append(dict(root=root, name=name))
