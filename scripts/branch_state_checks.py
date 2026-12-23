"""Check historical consumers of task states and their independently indexed equivalents."""

from __future__ import annotations

from collections import defaultdict

from scripts.branch_history import BASELINE, condition_ids
from scripts.branch_state_history import (
    EPISODES,
    JOURNEY_BOUNDS,
    journey_order,
    state_reads,
)
from zzz_story.playback.city_route import require

_GATE = ("activation", "completion")


def _versions(groups, name, expected):
    seen = [v for group in groups for v in group["versions"]]
    require(seen == expected and len(set(seen)) == len(seen), f"历史{name}样本不符")
    return next(group["data"] for group in groups if BASELINE in group["versions"])


def _rule(current, expression, terms):
    if expression is None:
        return
    require(current["expression"] == expression, "条件表达式与当前脚本不符")
    actual = [(t["id"], t.get("quest"), t.get("state")) for t in current["terms"] if t.get("kind") == 3014]
    require(actual == [tuple(t) for t in terms], "当前状态检查与历史投影不符")


def _check_catalog(index, sample):
    require({int(k) for k in sample} == set(EPISODES), "历史回放目录不全")
    for eid in EPISODES:
        cfg = sample[str(eid)]
        episode = index.episodes[eid]
        require(episode["tape_id"] == cfg["tape"] and episode["entries"] and
                [[e["archive_id"], e["media"]] for e in episode["entries"]] == [
                    [archive_id, f"perform:{number}"] for archive_id, number in cfg["entries"]
                ], f"回放登记位置不一致 {eid}")
        if "checks" not in cfg:
            require(eid not in index.steps, "未绑定的旧回放仍有任务条件")
            continue
        for field in _GATE:
            _rule(index.steps[eid][field], cfg["expression"], cfg["checks"])


def _replays(index, groups, tasks):
    # A retained catalog row without a QuestConfig row is not a second
    # live copy. Opening and completion are compared separately at build time.
    last = {}
    for pos, group in enumerate(groups):
        rows = group["data"]
        for raw, cfg in rows.items():
            eid = int(raw)
            episode = index.episodes[eid]
            require(cfg["entries"] == [
                [e["archive_id"], int(e["media"].removeprefix("perform:"))] for e in episode["entries"]
            ], f"旧档中回放位置不同 {eid}")
            for _, owner, _ in cfg.get("checks", ()):
                # Neighbouring main-route steps have their own replay review.
                if owner not in tasks or tasks[owner].get("boundary"):
                    continue
                item = dict(episode=eid, name=episode["name"], versions=list(group["versions"]),
                            expression=cfg["expression"], alternatives=[k for _, k, _ in cfg["checks"]],
                            scope="replay_unlock", trigger_verified=False)
                previous = last.get((owner, eid))
                if previous and previous[0] == pos - 1 and previous[1] == cfg:
                    item = previous[2]
                    item["versions"].extend(group["versions"])
                else:
                    tasks[owner]["playback"].setdefault("replay_gates", []).append(item)
                last[owner, eid] = pos, cfg, item


def _check_journey(index, sample):
    previous = defaultdict(list)
    for key, current in index.journey.items():
        for other in current["next"]:
            previous[other].append(key)
    for raw, expected in sample.items():
        row = index.journey[int(raw)]
        require(expected["jump"] == row["quests"] and expected["node"] == ("kind" in row),
                "旅程跳转和节点不符")
        if not expected["node"]:
            require(not row["next"], "只有跳转的条目不应有后继")
            continue
        require(sorted(previous[int(raw)]) == expected["previous"]
                and all(row[key] == expected[key] for key in ("kind", "chapter", "next"))
                and row["name_key"] == expected["title"] and row["description_key"] == expected["description"],
                "旅程章节、后继或名称键不符")
        for field in _GATE:
            rules = {int(k): v for k, v in expected["gates"].items()}
            _rule(row[field], expected[field], state_reads(expected[field], rules))


def _append_check(checks, item, versions):
    """An unrelated change elsewhere in the table must not split the same check."""
    for previous in checks:
        if all(previous.get(k) == value for k, value in item.items()):
            previous["versions"].extend(versions)
            return
    checks.append(dict(**item, versions=list(versions)))


def _journey_tracks(groups, snapshots):
    """Keep every intermediate node, including nodes without a branch state check."""
    tracks = []
    for group in groups:
        rows = {int(k): r for k, r in group["data"].items() if r["node"]}
        order = journey_order(rows, *JOURNEY_BOUNDS)
        readings = []
        for number in order:
            node = rows[number]
            steps = sorted({row[2] for row in node["checks"]})
            readings.append(dict(node=number, title_key=node["title"], steps=steps))
        if not tracks or tracks[-1]["nodes"] != readings:
            tracks.append(dict(nodes=readings, versions=[], titles={}, scope="journey_order", trigger_verified=False))
        track = tracks[-1]
        track["versions"].extend(group["versions"])
        for version in group["versions"]:
            if version in snapshots:
                titles = snapshots[version]["journey_titles"]
                require(all(titles.get(r["title_key"]) for r in readings), "旅程名称不全")
                track["titles"][version] = titles
    require(all(t["titles"] for t in tracks), "旅程序列缺少同版名称样本")
    return tracks


def _journey(groups, tasks, outside):
    paths = {}
    for group in groups:
        rows = group["data"]
        for raw, cfg in rows.items():
            if not cfg["node"]:
                for key in cfg["jump"]:
                    if key in tasks:
                        jumps = tasks[key]["playback"].setdefault("jump_without_node", [])
                        _append_check(jumps, dict(node=int(raw), trigger_verified=False), group["versions"])
                continue
            checks = []
            rules = {int(k): v for k, v in cfg["gates"].items()}
            for field in _GATE:
                expression = cfg[field]
                require(all(n in rules for n in condition_ids(expression)), "旅程条件不全")
                for number, key, state in state_reads(expression, rules, outside):
                    checks.append([field, number, key, state])
                    item = dict(node=int(raw), field=field, expression=expression,
                                condition=number, state=state, next=cfg["next"], jump=key in cfg["jump"],
                                trigger_verified=False)
                    _append_check(tasks[key]["playback"].setdefault("journey_checks", []), item, group["versions"])
            require(checks == cfg["checks"], "旅程状态读取不能复现")
        if not rows["1020201"]["node"]:
            require(not rows["1020202"]["node"], "搜救旅程只有一个历史节点")
            continue
        ids, anchors = [], []
        for number, key, mission in ((1020201, 10020261, 10019810), (1020202, 10020264, 10019811)):
            node = rows[str(number)]
            require(node["node"] and node["jump"] == [key] and node["title"] == f"QuestName_{mission}"
                    and node["description"] == f"QuestDesc_{mission}"
                    and [(field, step, value) for field, _, step, value in node["checks"]]
                    == [("activation", key, 1), ("completion", key, 3)]
                    and [node[f] for f in _GATE] == [str(c[1]) for c in node["checks"]]
                    and tasks[key]["playback"]["battles"][0]["mission"] == mission, "搜救旅程条件或委托不符")
            ids.append(number)
            anchors.append(key)
        require(rows[str(ids[0])]["next"] == ids[1:] and rows[str(ids[-1])]["next"] == [1020101],
                "两次搜救的旅程后继不符")
        paths.setdefault((tuple(ids), tuple(anchors)), []).extend(group["versions"])
    return [dict(nodes=nodes, steps=steps, versions=versions, trigger_verified=False)
            for (nodes, steps), versions in paths.items()]


def _parents(index, groups, tasks):
    combined = defaultdict(list)
    for group in groups:
        for number, cfg in group["data"].items():
            reader = int(number)
            condition, parent, state = cfg["condition"], cfg["parent"], cfg["state"]
            _rule(index.steps[reader][cfg["phase"]], str(condition), [[condition, parent, state]])
            require(parent != index.steps[reader]["parent"] and state == 3, "父任务进度读取不符")
            combined[reader, parent, cfg["phase"], condition].extend(group["versions"])
    links = []
    for (reader, parent, phase, condition), versions in combined.items():
        require(reader in tasks or any(task["parent"] == parent for task in tasks.values()), "父任务不在核查范围")
        links.append(dict(reader=reader, parent=parent, phase=phase, condition=condition, state=3,
                          versions=versions, trigger_verified=False))
    return links


def _teleports(groups, latest, tasks, outside):
    for raw, variants in groups.items():
        reader = int(raw)
        for group in variants:
            row = group["data"]
            rules = {int(i): c for i, c in row["gates"].items()}
            require(state_reads(row["expression"], rules, outside) == row["checks"], "传送入口条件不能复现")
            for condition, key, state in row["checks"]:
                if latest in group["versions"] and "access_checks" in outside[key]:
                    current = [r for r in outside[key]["access_checks"] if r["source"] == "TeleportConfig"
                               and r["reader"] == reader and r["id"] == condition]
                    require(len(current) == 1 and current[0]["rule"]["expression"] == row["expression"]
                            and all(current[0][f] == row[f] for f in ("area", "section", "position")),
                            "当前与历史传送入口不符")
                tasks[key]["playback"].setdefault("teleports", []).append(dict(
                    reader=reader, versions=group["versions"], condition=condition, state=state,
                    expression=row["expression"], position=row["position"], trigger_verified=False,
                ))


def attach_state_history(index, source, tasks, data, outside, snapshots):
    groups = data["state_checks"]
    complete = list(source["snapshots"])
    journey = [v for v, info in source["snapshots"].items() if "JourneyNode" in info["sha256"]]
    _check_catalog(index, _versions(groups["replays"], "回放", complete))
    _check_journey(index, _versions(groups["journey"], "旅程", journey))
    _versions(groups["parents"], "跨章检查", complete)
    _replays(index, groups["replays"], tasks)
    _teleports(groups["teleports"], complete[-1], tasks, outside)
    source["journey_paths"] = _journey(groups["journey"], tasks, outside)
    source["journey_tracks"] = _journey_tracks(groups["journey"], snapshots)
    source["parent_reads"] = _parents(index, groups["parents"], tasks)
    source["state_checks"] = groups
    source["journey_samples"] = journey


def object_checks(index, key, row, snapshots, *, catalog=False):
    objective = index.steps[key].get("city_objective", {})
    targets = objective.get("objects", ())
    if not targets:
        return None
    fields = [objective[name] for name in ("kind", "section", "sections")]
    versions = [
        v for v, state in snapshots.items()
        if (state["catalog"][key]["objective"] if catalog else state["objectives"].get(key)) == fields
    ]
    require(BASELINE in versions, f"主城任务的类型或区域与基线不一致 {key}")
    context = dict(kind=fields[0], section=fields[1], sections=fields[2], versions=versions, trigger_verified=False)
    result = []
    for obj in targets:
        tag = obj["tag"]
        pose = obj.get("pose", {})
        state = [[r["key"], r["kind"], r["value"]] for r in pose.get("parameters", ())]
        actions = [[i["id"], i["key"], i["name"]] for i in obj.get("interactions", ())]
        versions = []
        for version, sample in snapshots.items():
            if key not in sample["catalog" if catalog else "tasks"] or tag not in sample["actors"]:
                continue
            npc, point, initial, options = sample["actors"][tag]
            if (npc, point, initial) != (obj["npc"], obj["position"], pose.get("id", 0)):
                continue
            if sample["poses"].get(initial, []) != state:
                continue
            if [[action, *sample["interactions"][action]] for action in options] == actions:
                versions.append(version)
        require(BASELINE in versions, f"目标对象初始姿态或交互配置不一致 {key}/{tag}")
        result.append(dict(tag=tag, npc=obj["npc"], position=obj["position"],
                           initial_pose=pose, interactions=obj.get("interactions", []),
                           versions=versions, trigger_verified=False))
    require([obj["tag"] for obj in result] == [obj["tag"] for obj in row["objects"]], "主城对照目标不完整")
    return context, result


def adjacent_objectives(tasks, snapshots):
    """Compare adjacent objectives with identical descriptions without collapsing them."""
    for first, row in tasks.items():
        a = row.get("playback", {})
        if not a.get("object_checks"):
            continue
        for second in snapshots[BASELINE]["tasks"][first][1]:
            b = tasks.get(second, {}).get("playback", {})
            if not b.get("object_checks") or not row["parent"] or row["parent"] != tasks[second]["parent"]:
                continue
            samples = []
            for version, state in snapshots.items():
                if not all(version in part["objective_fields"]["versions"]
                           and version in part["matching_objects"] and version in part["matching_goals"]
                           for part in (a, b)):
                    continue
                if (state["tasks"][first][1] == [second] and state["tasks"][second][0] == [first]
                        and state["descriptions"][first] == state["descriptions"][second]):
                    samples.append(version)
            if BASELINE not in samples:
                continue
            pair = [a["objective_fields"], b["objective_fields"]]
            same = {field: pair[0][field] == pair[1][field] for field in ("kind", "section", "sections")}
            for name in ("tag", "npc", "position"):
                same[name] = ([o[name] for o in a["object_checks"]] == [o[name] for o in b["object_checks"]])
            a["same_description_next"] = dict(step=second, versions=samples, same=same, trigger_verified=False)
