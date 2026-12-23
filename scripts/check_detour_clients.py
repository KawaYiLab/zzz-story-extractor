"""Recheck the six independent city assignments against archived CN PC data and resource blocks."""

import argparse
import hashlib
import json
import re
from collections import defaultdict
from pathlib import Path

from scripts.branch_client_graphs import named_graphs, standalone_graph
from scripts.branch_history import DATA
from scripts.checked_inputs import checked_script_blocks
from zzz_story.catalog import Catalog
from zzz_story.mhy1 import extract_mhy_named_files
from zzz_story.perform_graph import story_sections
from zzz_story.playback.branch_detours import ROUTES, configured_path, object_evidence
from zzz_story.playback.city_route import require
from zzz_story.playback.city_timeline import call_order, city_cues
from zzz_story.playback.detour_scenes import DETOUR_MEDIA
from zzz_story.playback.flow import trace_graph
from zzz_story.playback.storage import ALL_FILES, read_playback
from zzz_story.reader import CorpusReader
from zzz_story.sources.city_graphs import read_city_graphs
from zzz_story.sources.city_progress import message_rows, thread_digest
from zzz_story.sources.dialogue_nodes import dialogue_nodes
from zzz_story.sources.gameplay import TABLE_ASSETS, Suite, _text_asset
from zzz_story.sources.partner_visits import _closed_invitation
from zzz_story.sources.playback_resources import Resources, _verified
from zzz_story.sources.playback_tables import CityFile, rows
from zzz_story.sources.season_detours import _standalone, mission_references
from zzz_story.story.index import QUEST_INDEX
from zzz_story.writers import write_json

_TABLES = {"MainCityQuest", "MainCityObject", "MainCityDefaultObject", "InteractData", "QuestGUIDInteract",
           "SpecialQuest", "PopupWindowConfig", "MessageConfig", "HollowQuest",
           "MainCityGraphConfig", "QuestConfig", "ConditionConfig", "Perform", "MessageGroupConfig", "NewbieGroup"}
_PARENTS = {parent for parent, _ in ROUTES.values()}
_MEDIA = {int(t.split(":")[1]) for t in DETOUR_MEDIA}


def _blocks(root, manifest, ids):
    """The release index pins both manifests. Resolve only the reviewed numeric block IDs."""
    selected = {}
    for row in json.loads(manifest)["files"]:
        key = row["remoteName"]
        if (m := re.fullmatch(r"Blocks/(?:Data/)?(\d+)\.blk", key)) and int(m[1]) in ids:
            require(int(m[1]) not in selected, f"重复资源块 {key}")
            selected[int(m[1])] = row
    for n in ids:
        entry = selected.get(n)
        pair = entry and _verified((root / "Blocks",), entry["remoteName"], entry)
        require(pair, f"{root.name} 缺少资源块或校验失败 {n}")
        yield pair


def _texts(blocks):
    import UnityPy

    for _, block in blocks:
        for _, content in extract_mhy_named_files(block):
            for obj in UnityPy.load(content).objects:
                if obj.class_id == 49:
                    yield _text_asset(obj.get_raw_data())


def _tables(blocks, version):
    found = {}
    for stem, raw in _texts(blocks):
        name = TABLE_ASSETS.get(stem)
        if name in _TABLES:
            require(name not in found, f"重复配置 {name}")
            records = {}
            for row in rows(raw):
                key = row.number(1 if name == "MessageConfig" else 0)
                require(key not in records, f"{name} 重复记录 {key}")
                records[key] = row
            found[name] = records
    expected = _TABLES if version >= (1, 2) else _TABLES - {"MainCityGraphConfig"}
    require(found.keys() == expected, f"缺少或新增配置 {expected ^ found.keys()}")
    return found


def _legacy(version, tables, steps):
    """Match former objectives by exact label, then compare their own bindings, gates and edges."""
    city, quests = tables["MainCityQuest"], tables["QuestConfig"]
    early, revised = version < (1, 3), version >= (2, 5)
    pairs = {}
    for key, step in steps.items():
        label = step["city_path"]["label_key"]
        match = re.fullmatch(r"(?:MainCityQuestDescText|QuestTarget)_(\d+)", label)
        require(match, f"未知任务目标名称 {label}")
        old = int(match[1])
        if old != key:
            require(old not in pairs and old not in steps, f"旧目标有多个对应项 {old}")
            pairs[old] = key
    present = pairs.keys() & city.keys()
    require(len(pairs) == 25 and present == pairs.keys() & quests.keys()
            and pairs.keys() - present == (set(range(10021200, 10021210)) if version < (1, 4) else set()),
            "旧主城目标范围变更")
    skipped = {10021124, 10021125, 10021127, 10021128, 10021129, 10021175, 10021176, 10020180}
    edges, targets = [], {}
    for old in sorted(present):
        row, task = city[old], quests[old]
        new = steps[pairs[old]]
        prior = task.numbers(9 if early else 23)
        objects = list(row.numbers(25 if early else 38))
        expected = new["completion"]["expression"]
        if revised and old in skipped:
            expected = "30070001"
        elif old == 10020180 and version < (2, 0):
            expected = "1191750001"
        require(task.number(2) == 5 and row.number(16) == old and row.text(6) == new["city_path"]["label_key"]
                and task.text(12) == expected, f"旧目标或完成条件变更 {old}")
        if objects != new["city_targets"]:
            targets[old] = [objects, new["city_targets"]]
        for prev in prior:
            if prev in present:
                require(new["city_path"]["previous"] == [pairs[prev]] and city[prev].number(11) == row.number(11)
                        and (version < (2, 7) or old in quests[prev].numbers(30)), f"旧主城相邻目标变更 {old}")
                edges.append([prev, old])
    require(targets == {10021176: [[201097, 201098], [201096]]}, "旧版与新版目标对象的差异变更")
    require(len(edges) == (10 if version < (1, 4) else 17 if revised else 19)
            and (not revised or (quests[10021128].numbers(23) == (10021180,)
                                 and quests[10020180].numbers(23) == (10021188,))), "旧主城目标链分段变更")
    same = tables["InteractData"].keys() & (pairs.keys() | steps.keys())
    require(same == {10021110, 10021111, 10021124, 10021125, 10021127, 10021128, 10021129},
            "与任务同号的交互范围变更")
    for name, slot in (("MainCityObject", 5 if early else 41), ("MainCityDefaultObject", 3 if early else 7)):
        require(not any(same.intersection(r.numbers(slot)) for r in tables[name].values()),
                f"{name} 出现与任务同号的交互引用")
    guides = {n: [r.text(1), r.number(2)] for n, r in tables["QuestGUIDInteract"].items() if n in pairs}
    require(guides == ({10021142: ["QuestGuidMainQuest_WorldLevel", 102]} if (1, 1) <= version < (2, 0) else {}),
            "旧任务的引导入口变更")
    return dict(labels=pairs, present=sorted(present), retained_edges=edges, changed_targets=targets,
                guides=guides, same_number_actions=sorted(same))


def _invitation(version, tables, steps):
    """Verify both final replies, the linked meeting and each target on its own quest chain."""
    invite = steps[225070102]["partner_invite"]
    visit = steps[225070103]["partner_visit"]
    group, parent = invite["group"], visit["parent"]
    row = tables["MessageGroupConfig"][group]
    early = version < (1, 3)
    slot = 19 if early else 22
    require(row.numbers(slot) == row.numbers(slot + 1) == (parent,) and row.number(7) == invite["contact"]
            and row.number(9) == 0 and invite["meeting"] == 225070103 and visit["invitation"] == 225070102,
            "安比的邀约与会面任务关联变更")
    records = message_rows(tables["MessageConfig"].values(), {group})[group]
    require(_closed_invitation(records, invite["contact"]) and records[-1][0] == invite["terminal"]
            and thread_digest(records) == invite["script_sha256"], "安比邀约的消息顺序、署名或回复跳转变更")
    city = tables["MainCityQuest"]
    path = visit["steps"]
    require({k for k, r in city.items() if r.number(11) == parent} == set(path), "安比的会面任务范围变更")
    for i, (key, tag) in enumerate(zip(path, visit["objects"], strict=True)):
        task = tables["QuestConfig"][key]
        require(list(task.numbers(9 if early else 23)) == path[max(0, i-1):i]
                and (version < (2, 7) or list(task.numbers(30)) == path[i+1:i+2])
                and not task.text(11) and not task.text(12) and city[key].numbers(25 if early else 38) == (tag,)
                and tables["MainCityObject"][tag].number(1) == visit["npc"], f"安比的会面顺序或对象变更 {key}")
    return dict(group=group, records=len(records), terminal=invite["terminal"], parent=parent,
                steps=path, targets=visit["objects"], trigger_verified=False)


def _operand(version, row):
    if version < (1, 4):
        return [row.number(2), row.text(4), row.number(3)]
    return [row.number(4), row.text(1), row.number(5)]


def _rally(version, tables):
    """A category match is weaker than a named mission completion check."""
    city, quests = tables["MainCityQuest"], tables["QuestConfig"]
    matches = sorted(k for k, r in tables["HollowQuest"].items()
                     if r.number(5) == 13 and k in quests and quests[k].number(2) == 3)
    require({12240101, 12240111} <= set(matches) and city[10020180].numbers(15 if version < (1, 3) else 37)
            == (12240101,), "旧版拉力委托登记或分类变更")
    for key, kind, args in ((1191750001, 3175, "quest:3|sub:13"), (1140140040, 3014, "ID:12240101|State:3")):
        require(_operand(version, tables["ConditionConfig"][key]) == [kind, args, 1], f"拉力委托条件变更 {key}")
    return dict(matching=matches, old_completion=quests[10020180].text(12))


def _tasks(version, tables, steps, client):
    city, quests = tables["MainCityQuest"], tables["QuestConfig"]
    members = {k for k, r in city.items() if r.number(11) in _PARENTS}
    active = version >= (2, 5)
    expected = set(steps) if active else set()
    require(members == expected == (steps.keys() & quests.keys())
            and quests.keys() & _PARENTS == tables["SpecialQuest"].keys() & _PARENTS == (_PARENTS if active else set()),
            "独立委托范围变更")
    popup = tables["PopupWindowConfig"][999140501]
    require(_operand(version, tables["ConditionConfig"][30120042]) == [3012, "ID:43", 1]
            and popup.text(5) == popup.text(6) == quests[10021140].text(12)
            == steps[225050105]["completion"]["expression"] == "30120042", "作战桌与弹窗的共用条件变更")
    rally = [[19, 12240101], [20, 12240111]]
    require(mission_references(city[10021176]) == ([] if active else rally), "旧版拉力委托引用变更")
    if not active:
        return {}
    for parent in _PARENTS:
        require(_standalone(quests[parent]) and not tables["SpecialQuest"][parent].numbers(21),
                f"独立父任务出现新关联 {parent}")
    children = {c["step"]: c for p in client["parents"] for c in p["children"]}
    operands = {n: rest for n, *rest in client["operands"]}
    following = defaultdict(list)
    for key, row in quests.items():
        for prev in row.numbers(23):
            if prev in members:
                following[prev].append(key)
    refs = {}
    for key, step in steps.items():
        path, task, row = step["city_path"], quests[key], city[key]
        require(task.number(2) == 5 and row.number(16) == key and row.number(11) == step["parent"]
                and row.text(6) == path["label_key"] and list(row.numbers(38)) == step["city_targets"]
                and task.text(11) == step["activation"]["expression"] and task.text(12) == step["completion"]["expression"]
                and list(row.numbers(37)) == [m["id"] for m in children[key]["listed"]]
                and list(task.numbers(23)) == path["previous"] and following[key] == path["next"]
                and list(task.numbers(30)) == (path["next"] if version >= (2, 7) else []),
                f"任务目标、前后关系或条件变更 {key}")
        for field in ("activation", "completion"):
            for term in step[field]["terms"]:
                condition = tables["ConditionConfig"][term["id"]]
                actual = [condition.number(4), condition.text(1), condition.number(5), condition.number(6)]
                require(actual == operands[term["id"]] and actual[:2] == [term["kind"], term["arguments"]],
                        f"条件参数变更 {key}/{term['id']}")
        mentions = mission_references(row)
        require(mentions == children[key]["mission_refs"], f"任务文本字段中的委托引用变更 {key}")
        if mentions:
            refs[key] = mentions
    require(refs.get(225060102) == rally and city[225060103].numbers(37) == (12240101,),
            "拉力委托的引用与登记范围变更")
    require(not members.intersection(tables["QuestGUIDInteract"]), "出现独立委托的引导交互")
    for key in (225030105, 225040110):
        group, = steps[key]["city_tutorial"]["groups"]
        require(tables["NewbieGroup"][group["group"]].text(8) == group["page"], f"引导界面变更 {key}")
    return refs


def _interactions(version, tables, targets):
    early = version < (1, 3)
    actors, defaults = tables["MainCityObject"], tables["MainCityDefaultObject"]
    objects = {}
    for tag in sorted(targets.keys() & actors.keys()):
        obj = actors[tag]
        row = defaults.get(tag)
        primary = obj.numbers(5 if early else 41)
        secondary = row.numbers(3 if early else 7) if row else ()
        rules = list(dict.fromkeys(row.text(i) for i in (1, 2) if row and row.text(i)))
        target = targets[tag]
        require(obj.number(1) == target["npc"] and obj.text(2) == target["position"]
                and list(primary) == [a["id"] for a in target.get("interactions", ())]
                and list(secondary) == [a["id"] for a in target.get("defaults", ())],
                f"主城对象、站位或交互绑定变更 {tag}")
        if version >= (2, 5):
            checks = {slot: check["rule"]["expression"] for check in target.get("checks", ()) for slot in check["slots"]}
            require(checks == {i: row.text(i) for i in (1, 2) if row and row.text(i)}, f"对象条件变更 {tag}")
        objects[tag] = dict(npc=obj.number(1), position=obj.text(2), common=obj.text(7),
                            actions=list(primary), defaults=list(secondary), checks=rules)
    absent = set() if version >= (2, 5) else {201110, 201113, 201116, 201119}
    require(targets.keys() - objects.keys() == absent, "主城目标对象范围变更")
    actions = {n: tables["InteractData"][n].text(2) for obj in objects.values()
               for n in obj["actions"] + obj["defaults"]}
    require(len(actions) == 7 and objects[102201]["actions"] == [15001103]
            and objects[102302]["defaults"] == [15001108], "主城目标的交互引用变更")
    operands = {}
    for obj in objects.values():
        for expr in obj["checks"]:
            for n in map(int, re.findall(r"\d+", expr)):
                operands[n] = _operand(version, tables["ConditionConfig"][n])
    desk = objects[102201]["checks"]
    require(desk == (["1040140215"] if version < (2, 5) else ["1040141005|1040140215"])
            and operands[1040140215][:2] == [3014, "ID:10021139|State:3"]
            and (version < (2, 5) or operands[1040141005][:2] == [3014, "ID:225050104|State:3"]),
            "作战桌前置交谈变更")
    return dict(objects=objects, actions=actions, conditions=operands)


def _finish_flags(parts):
    """Preserve flag positions without interpreting a flag as a call or a quest completion."""
    checked, enabled = 0, []
    for chapter, group in enumerate(parts):
        for pos, node in enumerate(group):
            if (node.type_name or "").split(",")[0].rsplit(".", 1)[-1] != "MainCityChatPlayStoryNode":
                continue
            flag = node.get("triggerOnFinish")
            require(type(flag) is bool, "对白结束标记缺失或类型变更")
            checked += 1
            if flag:
                enabled.append([chapter, pos])
    return dict(checked=checked, enabled=enabled)


def _scenes(resources, table, ids, index):
    paths = {}
    for key in sorted(_MEDIA & table.keys()):
        media = index.media[f"perform:{key}"]
        row = table[key]
        require(row.number(1) == 3 and [row.text(2), row.text(3)] == [media["assets"][s] for s in ("M", "F")],
                f"演出登记变更 {key}")
        paths.update(media["dialogue"])
    # Pre-1.3 catalog formats are not used. Resolve the exact hashed path
    # and local PPtr across every pinned candidate block.
    selected = resources.locate(set(paths)) if resources.catalog else {b: set(paths) for b in ids}
    require(set(selected) == set(ids), "演出资源块范围变更")
    result = {}
    for path, raw, source in checked_script_blocks(resources, set(paths), selected):
        marks, ui, transitions, timeline, actor = [], [], [], [], {}
        sections = dialogue_nodes(raw, marks=marks, interfaces=ui, transitions=transitions,
                                  timeline_calls=timeline, actor=actor)
        current = paths[path]
        commands = [{k: v for k, v in action.items() if k not in ("config", "attachment")}
                    for action in current.get("city_ui", ())]
        require(sections == current["sections"] and marks == current.get("city_marks", [])
                and ui == commands and actor == current.get("city_actor", {})
                and transitions == current.get("transition_requests", [])
                and timeline == current.get("timeline_calls", []), f"演出结构或动作变更 {path}")
        flags = _finish_flags(story_sections(raw)[1])
        require(not flags["enabled"], f"发现启用的对白结束标记 {path} {flags['enabled']}")
        result[path] = dict(**source, finish_flags=flags,
                            gender_checks=sum("gender" in node for group in sections for node in group))
    return result


def _references(value, wanted):
    """Find literal evidence for review, including IDs in lists, strings and graph defaults."""
    if type(value) is int:
        if value in wanted:
            yield value
    elif isinstance(value, str):
        yield from (n for n in map(int, re.findall(r"(?<!\d)\d{4,10}(?!\d)", value)) if n in wanted)
    elif isinstance(value, (list, tuple, dict)):
        for child in value.values() if isinstance(value, dict) else value:
            yield from _references(child, wanted)


def _tag_references(value, tags):
    """Short object tags collide with node IDs and port IDs. Restrict them to named parameters."""
    if isinstance(value, dict):
        if "tag" in str(value.get("Name", "")).lower():
            yield from _references(value.get("Param"), tags)
        for key, child in value.items():
            if "tag" in key.lower():
                yield from _references(child, tags)
            else:
                yield from _tag_references(child, tags)
    elif isinstance(value, list):
        for child in value:
            yield from _tag_references(child, tags)


def _graphs(resources, blocks, table, steps, interactions, version, graph_blocks, old):
    # A reused text key is a search lead, never an assignment to the new task.
    visit = steps[225070103]["partner_visit"]
    invite = steps[225070102]["partner_invite"]
    owners = steps.keys() | _PARENTS | old | set(visit["steps"]) | {visit["parent"]}
    conditions = {t["id"] for s in steps.values() for name in ("activation", "completion") for t in s[name]["terms"]}
    wanted = owners | _MEDIA | interactions["actions"].keys() | conditions | {
        invite["group"], invite["terminal"], 10010002, 12240101, 12240111, 122811101, 122811201,
    }
    tags = {tag for s in steps.values() for tag in s["city_targets"]} | {201097, 201098, *visit["objects"]}
    names, files, hits = set(), {}, []
    for key, row in table.items():
        bound = set(row.numbers(3)) & owners
        if bound:
            hits.append([key, "owner", sorted(bound)])
        if row.text(1):
            files[key] = CityFile(row.text(1), row.text(2), row.numbers(3))
        if re.fullmatch("[A-Za-z_][A-Za-z0-9_]*", row.text(6)):
            names.add(row.text(6))
        if matches := set(_references([row.text(i) for i in (1, 2, 6)], wanted)):
            hits.append([key, "config", sorted(matches)])
    docs, report = read_city_graphs(resources, files) if files else ({}, {"skipped": {}, "sources": {}})
    require({int(Path(s["block"]).stem) for s in report["sources"].values()} == set(graph_blocks),
            "主城图资源块范围变更")
    for path, doc in docs.items():
        if matches := set(_references(doc, wanted)) | set(_tag_references(doc, tags)):
            hits.append([path, "json", sorted(matches)])
    seen, control, mismatched, bindings = set(), [], {}, 0
    for name, graph, children in named_graphs(_texts(blocks), names, version):
        seen.add(name)
        bindings += len(children)
        if version < (2, 2):
            if graph["GraphName"] != name:
                mismatched[name] = graph["GraphName"]
            if matches := set(_references(graph, wanted)) | set(_tag_references(graph, tags)):
                hits.append([name, "document", sorted(matches)])
            if name != "Chapter070_4070206":
                continue
            graph = standalone_graph(graph, name)
        else:
            if matches := set(_references(graph.defaults, wanted)) | set(_tag_references(graph.defaults, tags)):
                hits.append([name, "defaults", sorted(matches)])
            for node in graph.nodes.values():
                for pin in node.inputs:
                    ids = wanted | tags if "tag" in pin.name.lower() else wanted
                    if matches := set(_references(pin.value, ids)):
                        hits.append([name, node.id, node.kind, pin.name, sorted(matches)])
        if name == "Chapter070_4070206":
            require(table[407024].text(6) == name and table[407024].numbers(3) == (4070206,), "对照任务绑定变更")
            flow = trace_graph(graph, Suite(0, 0, name, (), ()))
            flow["city"] = dict(id=407024, quests=[4070206])
            order = call_order(city_cues(flow))
            control = [[r["node"], r["calls"]] for r in order["calls"]]
            require(order["precedes"] == [[38, 18]] and not flow.get("truncated")
                    and sorted(p["nodes"] for p in flow["paths"]) == [[21, 26, 3, 38], [21, 26, 3, 38, 30, 13, 11, 18]]
                    and control == [[38, ["ongoing:110701044"]], [18, ["ongoing:110701018"]]], "对照图回调变更")
    require(version < (1, 7) or control, "缺少已知的主城调用对照")
    require(not any(r.text(6) in names - seen and r.numbers(3) for r in table.values()), "缺少有任务绑定的主城图")
    return dict(bindings=len(table), documents=len(docs), skipped=report["skipped"], named=len(seen & names),
                children=sorted(seen - names), child_bindings=bindings,
                unavailable_names=sorted(names - seen), mismatched_names=mismatched, control=control, references=hits)


def check_client(root, ref, index, steps, targets):
    version = tuple(map(int, root.name.split(".")))
    parts = [root.joinpath(name).read_bytes() for name in ("data_revision", "res_revision", "data_version", "res_version")]
    require(hashlib.sha256(b"\0".join(parts)).hexdigest() == ref["sha256"], f"{root.name} 清单不符")
    data, res = parts[2:]
    # First entry holds FileCfg. The remaining entries hold named graphs.
    # 3.1 uses the same block in both roles.
    blocks = _blocks(root, data, ref["data"])
    tables = _tables([next(blocks)], version)
    legacy = _legacy(version, tables, steps)
    invitation = _invitation(version, tables, steps)
    rally = _rally(version, tables)
    refs = _tasks(version, tables, steps, index.diagnostics["season_detours"])
    interactions = _interactions(version, tables, targets)
    entries = {r["remoteName"]: r for r in json.loads(res)["files"]}
    catalog = None
    if ref["catalog"]:
        # Some releases contain both a gzip and a Unity catalog.
        path, _ = next(_blocks(root, res, [ref["catalog"]]))
        catalog = Catalog.from_path(path)
    resources = Resources((root / "Blocks",), entries, catalog, ref["sha256"])
    scenes = _scenes(resources, tables["Perform"], ref["scenes"], index)
    graphs = _graphs(resources, blocks, tables.get("MainCityGraphConfig", {}), steps, interactions, version,
                     ref["graphs"], legacy["labels"].keys())
    require(not resources.missing, f"缺少资源 {resources.missing}")
    require(len(scenes) == (12 if version < (1, 4) else 15 if version < (2, 5) else 26), "脚本覆盖范围变更")
    return dict(data_revision=parts[0].decode().strip(), res_revision=parts[1].decode().strip(),
                steps=len(steps) if refs else 0, bidirectional=version >= (2, 7), mission_refs=refs,
                legacy=legacy, invitation=invitation, rally=rally, interactions=interactions, graphs=graphs, scenes=scenes)


def check(source, directory, versions):
    member = "lore/" + QUEST_INDEX
    reader = CorpusReader(source, member, *("lore/" + f for f in ALL_FILES.values()))
    summary = reader.manifest["playback"]
    for name, path in ALL_FILES.items():
        require(reader.digest("lore/" + path) == summary["sha256"][name], f"播放索引变更 {name}")
    index = read_playback(reader.rows, summary, input_files=reader.manifest.get("files", {}))
    quests = {r["id"]: r for r in reader.rows(member)}
    steps = {k: index.steps[k] for p in sorted(_PARENTS) for k in configured_path(index, quests, p)}
    require(len(steps) == sum(n for _, n in ROUTES.values()), "缺少独立委托步骤")
    children = [c for p in index.diagnostics.get("season_detours", {}).get("parents", ()) for c in p["children"]]
    require({c["step"] for c in children if "mission_refs" in c} == steps.keys(), "请用含完整委托引用的语料重新核对")
    targets = {o["tag"]: o.copy() for c in children for o in c["objects"]}
    for obj in object_evidence(index, steps, {"children": children}):
        targets[obj["tag"]].update(obj)
    clients = json.loads((DATA / "detour_clients.json").read_bytes())
    result = {}
    for version in versions or clients:
        require(version in clients, f"未登记客户端 {version}")
        row = check_client(directory / version, clients[version], index, steps, targets)
        result[version] = row
        graphs = row["graphs"]
        print(f"{version} 任务 {row['steps']} 步，脚本 {len(row['scenes'])} 份，主城图 "
              f"{graphs['named']} 份，额外子图 {len(graphs['children'])} 份，图内待核引用 {len(graphs['references'])} 处",
              flush=True)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("--clients", type=Path, required=True)
    parser.add_argument("--version", action="append", help="只核对指定版本，可重复")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    require(args.output.suffix == ".json" and not args.output.resolve().is_relative_to(args.source.resolve()),
            "报告须为语料目录以外的 JSON")
    result = check(args.source, args.clients, args.version)
    write_json(args.output, result)
    require(not any(r["graphs"]["references"] for r in result.values()), "发现待核实的图引用，请检查报告")


if __name__ == "__main__":
    main()
