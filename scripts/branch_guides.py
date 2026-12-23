"""Compare versioned UI prerequisites and original in-script instructions."""

from __future__ import annotations

from collections import defaultdict

from scripts.branch_assets import SIDES, token_for
from scripts.branch_guide_history import reviewed_guides
from scripts.branch_guide_nodes import attach_nodes
from scripts.branch_history import digest
from scripts.branch_older import _required_sequence
from scripts.branch_state_checks import _append_check, _versions
from zzz_story.playback.city_route import require
from zzz_story.playback.voice import reading
from zzz_story.sources.city_tutorials import check_tutorials
from zzz_story.sources.reviewed import for_revision
from zzz_story.sources.season_guides import GROUPS, RETIRED, projection

# These are dialogue comparisons under the task which already owns the
# reference. No selected line is evidence of a call from a guide or vice versa.
_DIALOGUE = {
    8: [(10020045, 30100119, 19, "恩佐", "回店里等你"), (10020045, 30200012, 22, "恩佐", "回店里等你")],
    28: [(10021112, 30100152, 0, "蕾", "资质考核")],
    53: [(10020186, 30100098, 18, "埃珐", "店内恭候"), (10020187, 3020064, 2, "埃珐", "调律"),
         (10020188, 30100099, 9, "埃珐", "试装")],
    54: [(10021173, 30100187, 7, "sibling", "试装")],
    69: [(4025205, 30205094, 6, "sibling", "安比约出来"), (4025205, 30100314, 3, "伊埃斯", "安比来了店里")],
    71: [(10020190, 30100189, 8, "罗兰", "区域巡防"), (10020190, 30100189, 9, "罗兰", "母盘和镀剂"),
         (10020190, 30100189, 17, "罗兰", "说明一下任务的详情"), (10020185, 30100190, 0, "罗兰", "初期补给")],
    72: [(10021164, 3020096, 0, "莱娅", "专业挑战室"), (10021165, 3020097, 1, "lead", "高维数据")],
    73: [(10020242, 30100192, 11, "奥菲莉亚", "恶名以骸"), (10021134, 3020081, 0, "lead", "恶名狩猎")],
    80: [(10021192, 30100141, 4, "sibling", "绳网的账号信息页面")],
    97: [(10021121, 30100167, 0, "Fairy", "影像内容")],
    141: [(10021165, 3020097, 1, "lead", "高维数据"), (10021167, 3020102, 0, "lead", "回家")],
}


def _dialogue(index, routes, tasks, number):
    result = []
    for task, media, pos, name, term in _DIALOGUE.get(number, ()):
        token = token_for(media)
        require(any(r["media"] == token for r in tasks[task]["playback"]["references"]),
                f"引导对白缺少原对照 {task}/{media}")
        item = index.media[token]
        current = dict(step=task, media=token, trigger_verified=False, routes={})
        for side in SIDES:
            line = reading(item, routes[side], side)[pos]
            proof = item["dialogue"][item["assets"][side]]
            speaker = {"lead": "铃" if side == "F" else "哲", "sibling": "哲" if side == "F" else "铃"}.get(name, name)
            require(not line.get("_choice") and line.get("speaker") == speaker and term in line["text"],
                    f"引导对照的角色或关键台词不符 {media}/{side}")
            at, = _required_sequence(proof, side, (line["_address"],))
            current["routes"][side] = dict(at=at, line=line["line_id"], speaker=speaker)
        result.append(current)
    return result


def _current(index, proof, latest, baseline):
    proof = for_revision(proof, index.diagnostics["data"].get("revision"))
    report = index.diagnostics["city_tutorials"]
    tables = index.diagnostics["data"]["tables"]
    require(all(report["source"].get(k) == v for k, v in proof["source"].items())
            and all(tables[k]["sha256"] == v for k, v in proof["tables"].items()),
            "当前引导资源或配置表与核对版本不符")
    check_tutorials(index)
    catalog = report.get("season_guides")
    if catalog:
        require(projection(catalog, index.diagnostics) == proof, "界面提示与客户端脚本投影不一致")
    actual = defaultdict(list)
    for step, row in index.steps.items():
        for term in row["completion"]["terms"]:
            if term.get("kind") != 3080:
                continue
            group = int(term["arguments"].removeprefix("GroupID:"))
            if group in GROUPS:
                require(row["completion"]["expression"] == str(term["id"]), "当前任务不再单独要求本组引导")
                actual[str(group)].append([step, term["id"]])
    for group, config in proof["groups"].items():
        row = config["registration"]
        require(sorted(actual[group]) == latest.get(group, {}).get("required", []), "当前引导任务归属变化")
        if row is None:
            require(int(group) in RETIRED and group not in latest and not actual[group], "已撤销引导仍有当前入口")
            continue
        require(row["page"] == latest[group]["page"] and row["alternatives"] == latest[group]["alternatives"]
                and all(row[k] == baseline[group][k] for k in ("expression", "conditions")),
                f"当前引导的页面、配置或条件不符 {group}")
    return catalog


def _samples(groups, changes, base, number):
    versions = []
    registered = []
    checks = defaultdict(list)
    openings, paths = [], []
    group = str(number)
    for block in groups:
        if not (record := block["data"].get(group)):
            continue
        registered.extend(block["versions"])
        for step, condition in record["required"]:
            checks[step, condition].extend(block["versions"])
        if "expression" in record:
            _append_check(openings, dict(expression=record["expression"], conditions=record["conditions"],
                                         states=record["openings"]), block["versions"])
        for path in record["paths"]:
            _append_check(paths, path, block["versions"])
        if versions and versions[-1]["page"] == record["page"]:
            versions[-1]["versions"].extend(block["versions"])
        else:
            versions.append(dict(page=record["page"], versions=list(block["versions"])))
    keys = set()
    for script in base["groups"][group]["scripts"]:
        for tip, _, action in script["nodes"]:
            if tip:
                keys.add(base["tips"][str(tip)][0])
            if action in base["words"]:
                keys.add(action)
    matching, differences = [], []
    for block in changes:
        samples = [v for v in block["versions"] if v in registered]
        if not samples:
            continue
        diff = sorted(keys.intersection(block["data"]))
        if diff:
            differences.append(dict(versions=samples, changed=[k for k in diff if block["data"][k]],
                                    missing=[k for k in diff if block["data"][k] is None]))
        else:
            matching.extend(samples)
    required = [dict(step=k, condition=c, versions=vs) for (k, c), vs in checks.items()]
    return dict(pages=versions, required=required, openings=openings, paths=paths,
                matching_text=matching, differences=differences)


def _comparison(number, samples, tasks, snapshots):
    for gate in samples["openings"]:
        for condition, key, kind in gate["states"]:
            if kind == 5 and key in tasks and not tasks[key]["boundary"]:
                tasks[key]["playback"].setdefault("guide_openings", []).append(
                    dict(group=number, condition=condition, expression=gate["expression"],
                         versions=gate["versions"], trigger_verified=False)
                )
    for check in samples["required"]:
        key, condition = check["step"], check["condition"]
        if key not in tasks or tasks[key]["boundary"]:
            continue
        projected = []
        for variant in tasks[key]["variants"]:
            facts = variant["configuration"]
            for item in facts.get("checks", ()):
                if item["source"] != "NewbieGroup" or item["group"] != number:
                    continue
                require(item["condition"] == condition and facts["completion"] == str(condition),
                        "引导与任务完成条件不符")
                projected.extend(variant["versions"])
        require(projected == [v for v in check["versions"] if v in snapshots], "任务和引导的核对版本不同")
        paths = [p for p in samples["paths"] if p["step"] == key]
        require([v for p in paths for v in p["versions"]] == check["versions"], "引导检查缺少连续任务")
        for path in paths:
            chain = path["steps"] + path["following"]
            for v in path["versions"]:
                if v not in snapshots:
                    continue
                indexed = snapshots[v]["tasks"]
                for start, end in zip(chain, chain[1:]):
                    require(indexed[start][1] == [end] and indexed[end][0] == [start],
                            f"引导阶段与主城任务先后关系不符 {start}/{end}")
        tasks[key]["playback"].setdefault("guide_checks", []).append(
            dict(group=number, **check, paths=paths, trigger_verified=False)
        )


def _verify_roles(history, entries, versions):
    """Independent gates can be shared by unrelated scripts. Never infer an order from them."""
    samples = {v: block["data"] for block in history for v in block["versions"]}
    for v in versions:
        rows = samples[v]
        old = tuple(map(int, v.split("."))) < (2, 5)
        early = v in ("1.1", "1.2", "1.3")
        expected = {
            54: [10021174], 80: [10020147 if old else 10021184], 152: [10021159],
            **({30: [10021123]} if early else {202: [10021204] if old else [10021204, 225040110]}),
        }
        if old:
            expected.update({8: [10020073], 53: [10020187], 71: [10020191], 72: [10021164], 73: [10021133],
                             97: [10021122], 141: [10021166]})
        actual = {int(n): [step for step, _ in g["required"]] for n, g in rows.items() if g["required"]}
        require(actual == expected, f"完成条件引用的引导组及所属步骤变化 {v}")
        if old:
            require(rows["72"]["paths"][0]["steps"] == [10021162, 10021163, 10021164]
                    and rows["73"]["paths"][0]["steps"] == [10020237, 10020242, 10021133],
                    "两个挑战页面的中间目标不符")
        require(rows["72"]["page"] == rows["73"]["page"] == ("VRLittleBossPage" if old else "VRBossInfoPage")
                and (("141" in rows) == old) and (("28" in rows) == ("30" in rows) == (old or v == "2.5")),
                "界面入口的替换版本不符")
        if not old and v != "2.5":
            require(all("expression" not in g and "conditions" not in g for g in rows.values()),
                    "较新引导登记意外补入了旧条件")
            continue
        for item in entries:
            n = str(item["guide"])
            if old:
                require(rows[n]["conditions"] == [[int(rows[n]["expression"]), 3014,
                                                    f"ID:{item['original']}|State:3", 1, 2]],
                        "旧版引导入口条件不符")
            else:
                gate = item["new_gate"]
                require(rows[n]["expression"] == gate["expression"] and
                        rows[n]["conditions"] == [[int(k), *values] for k, values in gate["gates"].items()],
                        "替代入口条件不符")
        owners = {
            18: [10020102] if old else [19900101], 28: [10021111] if old else [10021111, 225040105],
            54: [10021173], 69: [4025205] if old else [4025205, 225070101],
            80: [10020145 if old else 10021192], 97: [10021121 if old else 10020280],
            146: [10021114] if early else [10021208] if old else [10021208, 225040114],
            147: [10020102] if old else [19900101], 152: [10021158],
        }
        if old:
            owners[141] = [10021165]
        for number, expected_steps in owners.items():
            row = rows[str(number)]
            require(row["expression"] == "|".join(str(term[0]) for term in row["conditions"])
                    and [q[1:] for q in row["conditions"]] ==
                    [[3014, f"ID:{step}|State:3", 1, 2] for step in expected_steps],
                    f"界面登记与开放任务不符 {v}/{number}")
        require(rows["18"]["expression"] == rows["147"]["expression"] == ("1040140192" if old else "1040140212")
                and rows["69"]["expression"] == ("1040140338" if old else "1040140338|1040141008")
                and rows["97"]["expression"] == ("1040140271" if old else "1040150057")
                and rows["30"]["conditions"] == [[1071040040, 3107, "QuestID:122810101", 1, 2]],
                "邦布、安比邀约、录像带或考核引导条件变化")
        if not early:
            require(rows["195"]["expression"] == rows["196"]["expression"] == rows["71"]["expression"],
                    "角色评估与巡防的共用入口发生变化")
        if not old:
            require(rows["53"]["expression"] == rows["285"]["expression"] == rows["71"]["expression"]
                    and rows["53"]["page"] == rows["285"]["page"] and rows["97"]["expression"] == rows["287"]["expression"]
                    and rows["97"]["page"] != rows["287"]["page"], "调律或旅程复用条件变化")


def attach_guides(index, source, tasks, data, snapshots, routes):
    proofs = reviewed_guides()
    require(digest(proofs) == data["guides"], "引导脚本清单变化，请重新核对")
    checks = source["state_checks"]
    history = checks["guide_history"]
    changes = checks["guide_word_changes"]
    baseline = _versions(history, "第一季界面引导", list(source["snapshots"]))
    _versions(changes, "第一季引导文字", list(snapshots))
    _verify_roles(history, source["changed_entries"], list(source["snapshots"]))
    catalog = _current(index, proofs, history[-1]["data"], baseline)
    result = dict(
        scope="interface_comparison", trigger_verified=False, historical_order_verified=False,
        source=index.diagnostics["city_tutorials"]["source"], sha256=proofs["sha256"],
        groups={}, tips=proofs["tips"], text=catalog["text"] if catalog else {},
    )
    for number in GROUPS:
        group = str(number)
        item = (catalog or proofs)["groups"][group]
        samples = _samples(history, changes, proofs, number)
        _comparison(number, samples, tasks, snapshots)
        scripts = []
        for script in item["scripts"]:
            nodes = []
            for at, row in enumerate(script["nodes"]):
                tip, end, button, *highlight = row
                node = dict(at=at, tip=tip, end_flag=end, next_key=button)
                if highlight:
                    node["highlights"] = highlight[0]
                if tip:
                    node["source_key"] = proofs["tips"][str(tip)][0]
                nodes.append(node)
            scripts.append(dict(id=script["id"], force_end=script["force_end"], nodes=nodes))
        result["groups"][number] = dict(**samples, current=item["registration"], scripts=scripts,
                                         dialogue=_dialogue(index, routes, tasks, number), trigger_verified=False)
    attach_nodes(source, result, proofs, snapshots)
    source["coverage_guides"] = dict(
        groups=len(GROUPS), configurations=sum(len(g["scripts"]) for g in result["groups"].values()),
        nodes=sum(len(s["nodes"]) for g in result["groups"].values() for s in g["scripts"]),
        tips=len(result["tips"]), words=len(result["text"]), retained_only=sorted(RETIRED),
        required_steps=sum(bool(r.get("playback", {}).get("guide_checks")) for r in tasks.values()),
        opening_steps=sum(bool(r.get("playback", {}).get("guide_openings")) for r in tasks.values()),
        dialogue_lines=sum(len(g["dialogue"]) for g in result["groups"].values()),
    )
    source["guide_scripts"] = result
