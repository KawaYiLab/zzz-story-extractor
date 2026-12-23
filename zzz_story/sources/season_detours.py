"""Client evidence for independent city quests. Menu destinations are not playback edges."""

from __future__ import annotations

import hashlib
import re
from collections import defaultdict

from ..playback.relations import condition
from .city_rewards import _REWARD
from .legacy_tables import _table
from .playback_tables import Condition, GameplayTables, rows
from .season_conditions import _digest
from .season_unlocks import attach_unlocks, check_unlocks

# Starting quest, city parent and reviewed length. IDs between two steps need not exist.
ROUTES = {
    225020101: (2250201, 3),
    225030101: (2250301, 6),
    225040101: (2250401, 14),
    225050101: (2250501, 7),
    225060101: (2250601, 3),
    225070101: (2250701, 4),
}
ROOTS = {parent: root for root, (parent, _) in ROUTES.items()}


_TABLES = {
    "QuestConfig", "SpecialQuest", "MainCityQuest", "MainCityGraphConfig", "MainCityObject", "ConditionConfig",
    "QuestAccessConfig", "AccessConfig", "NewAccessArrayConfig", "GeneralTipDialog", "HollowFairyConfig",
    "DirectoryConfig", "PopupWindowConfig", "HollowQuest", "HollowMap", "HollowEvent",
    "OnceReward", "Item", "BattleEventConfig", "LevelData",
}


def _sources(index):
    tables = index.diagnostics.get("data", {}).get("tables", {})
    extra = {"TeleportConfig", "UnlockConfig", "BackflowTask"}
    if "UnlockConfig" in tables:
        extra.add("JourneyNode")
    return {k: tables[k]["sha256"] for k in sorted(_TABLES | extra) if k in tables}


def _menu_peers(key, owners, choices, tips, text, tables):
    """Three alternatives in one explicit list. List position alone is not a call order."""
    parts = {tuple(ids[:3]) for ids in owners.values()}
    if len(parts) != 1 or len(group := parts.pop()) != 3 or group[1] != key:
        return {}
    first, middle, last = (choices.get(n) for n in group)
    if (not all((first, middle, last)) or first.number(5) != 2 or not first.number(2)
            or not first.text(6) or not middle.text(6) or last.number(5) or last.number(2) or last.text(6)
            or last.number(8) not in tips or len({r.text(4) for r in (first, middle, last)}) != 1):
        return {}
    hint = tips[last.number(8)].text(5)
    return dict(portal=dict(reader=group[0], teleport=first.number(2), rule=condition(first.text(6), tables)),
                locked=dict(reader=group[2], tip=last.number(8), source_key=hint, text=text.get(hint, "")))


def _menus(data, tables, text, destinations):
    """Follow type 5 through a single quest destination. A missing tip never supplies a title."""
    tips = _table(data, "GeneralTipDialog")
    menus, choices = _table(data, "AccessConfig"), _table(data, "NewAccessArrayConfig")
    owners = defaultdict(dict)
    for parent, menu in menus.items():
        members = list(menu.numbers(32))
        for choice in members:
            owners[choice][parent] = members
    for source, rows_by_id in (("AccessConfig", menus), ("NewAccessArrayConfig", choices)):
        for key, row in rows_by_id.items():
            access = row.number(2)
            if access not in destinations:
                continue
            if source == "AccessConfig":
                match = re.fullmatch(r"GeneralTipsID:([1-9]\d*)", row.text(26))
                if row.number(1) != 5 or not match:
                    continue
                tip, expression = int(match[1]), ""
            else:
                if row.number(5) != 5:
                    continue
                tip, expression = row.number(8), row.text(6)
            if tip not in tips:
                continue
            word = tips[tip].text(5)
            links = {}
            if source == "NewAccessArrayConfig":
                links["menus"] = [[k, ids] for k, ids in sorted(owners[key].items())]
                links.update(_menu_peers(key, owners[key], choices, tips, text, tables))
            yield dict(parent=destinations[access], source=source, reader=key, access=access,
                       rule=condition(expression, tables), tip=tip, source_key=word, text=text.get(word, ""), **links)


def _teleports(data, tables, members, menus):
    if "TeleportConfig" not in data.tables:
        return
    targets = {m["portal"]["teleport"] for m in menus if "portal" in m}
    for key, row in _table(data, "TeleportConfig").items():
        rule = condition(row.text(3), tables)
        if key in targets or any(t.get("quest") in members for t in rule["terms"]):
            yield dict(source="TeleportConfig", reader=key, rule=rule, area=row.number(6), section=row.number(7),
                       position=row.text(8), page=row.text(10))


def _interfaces(data, tables, text, members):
    for name, slot in (("DirectoryConfig", 2), ("PopupWindowConfig", 6), ("HollowFairyConfig", 3)):
        for r in rows(data.tables[name].data):
            rule = condition(r.text(slot), tables)
            if not any(t.get("quest") in members or t["id"] == 30120042 for t in rule["terms"]):
                continue
            hit = dict(source=name, reader=r.number(0), rule=rule)
            if name == "DirectoryConfig":
                hit.update(contact=r.number(1))
            elif name == "PopupWindowConfig":
                hit.update(source_key=r.text(3), text=text.get(r.text(3), ""), other=r.text(5))
            else:
                hit.update(group=r.number(0), reader=r.number(1), position=r.number(6),
                           source_key=r.text(5), text=text.get(r.text(5), ""))
            yield hit


def _item(items, key, text):
    row = items[key]
    name, desc = row.text(1), row.text(6)
    return dict(id=key, name_key=name, name=text.get(name, ""), description_key=desc, description=text.get(desc, ""))


def _cargo(quests, data, items, text):
    """Follow the mission's explicit objective list. Ordinary events and battles can share a BattleID."""
    mission = 10010002
    if (mission not in quests or quests[mission].number(2) != 3 or quests[mission].numbers(22) != (1001000201,)
            or [k for k, v in quests.items() if 1001000201 in v.numbers(22)] != [mission]):
        return None
    first, = quests[mission].numbers(22)
    if first not in quests or quests[first].numbers(23) or quests[first].numbers(30) != (1001000202,):
        return None
    last, = quests[first].numbers(30)
    if last not in quests or quests[last].numbers(23) != (first,) or quests[last].numbers(30):
        return None
    rules = _table(data, "ConditionConfig")
    events = _table(data, "HollowEvent")
    steps = []
    for key in (first, last):
        raw = quests[key].text(12)
        if not raw.isdecimal() or int(raw) not in rules:
            return None
        rule = rules[int(raw)]
        if (quests[key].number(2) != 2 or quests[key].text(1) != f"InHollowTarget_{key}" or quests[key].text(11)
                or rule.number(4) != 3003 or rule.number(5) != 1 or rule.number(6) != 2
                or not re.fullmatch(r"EventID:[1-9]\d*(?:\|EventID:[1-9]\d*)*", rule.text(1))):
            return None
        refs = []
        for tag in rule.text(1).split("|"):
            number = int(tag.removeprefix("EventID:"))
            event = events.get(number)
            if not event or event.text(5) != "Event" or event.number(8) != number:
                return None
            refs.append(dict(event=number, parameter=event.text(9), flags=list(event.strings(18))))
        steps.append(dict(step=key, condition=int(raw), events=refs))
    if [[e["event"] for e in r["events"]] for r in steps] != [[1000223, 1000224], [1000209]]:
        return None
    full, empty = steps[0]["events"]
    end, = steps[1]["events"]
    if (empty["parameter"] or not (reward := re.fullmatch(r"OnceRewardID:(\d+)", full["parameter"]))
            or not (battle := re.fullmatch(r"BattleID:(\d+)", end["parameter"]))):
        return None
    reward, battle = int(reward[1]), int(battle[1])
    # The text suffix is a lookup key, not a timeline. No order between the two box states is implied.
    for ref, count in ((full, 6), (empty, 2)):
        prefix = f"AutoEvent{ref['event']}_"
        ref["texts"] = {key: text.get(key, "") for key in (prefix + str(n) for n in range(count))}
        if not all(ref["texts"].values()) or "PassiveTrigger" not in ref["flags"]:
            return None
    rewards = _table(data, "OnceReward")
    if reward not in rewards:
        return None
    goods = rewards[reward].structs(5, _REWARD)
    if goods != ((304046, 1, 0),) or 304046 not in items:
        return None
    hollow = _table(data, "HollowQuest").get(mission)
    if not hollow:
        return None
    maps = [r for r in rows(data.tables["HollowMap"].data) if r.number(0) == hollow.number(2)]
    if len(maps) != 1 or maps[0].number(2) != 1:
        return None
    other = maps[0].number(23)
    if (other not in events or events[other].text(5) != "Battle" or events[other].text(9) != end["parameter"]):
        return None
    config = _table(data, "BattleEventConfig").get(battle)
    levels = _table(data, "LevelData")
    if not config or config.number(1) not in levels:
        return None
    return dict(mission=mission, steps=steps, client=text.get(hollow.text(13), ""), reward=reward,
                item=_item(items, goods[0][0], text), map=hollow.number(2), battle_event=other, battle=battle,
                level=config.number(1), asset=levels[config.number(1)].text(2),
                before=list(config.numbers(59)), after=list(config.numbers(60)), trigger_verified=False)


def _standalone(q):
    return (q.number(2) == 4 and not q.text(11) and not q.text(12) and not q.numbers(23) and not q.numbers(30))


def mission_references(row):
    """Preserve the independent string slots, separate from the slot 37 mission list."""
    return [[slot, int(value)] for slot in range(19, 23)
            if (value := row.text(slot)).isdecimal() and int(value) > 0]


def _parents(index, data, text):
    quests = _table(data, "QuestConfig")
    special = _table(data, "SpecialQuest")
    city = _table(data, "MainCityQuest")
    objects = _table(data, "MainCityObject")
    hollow = _table(data, "HollowQuest")
    graph_keys = {k for r in _table(data, "MainCityGraphConfig").values() for k in r.numbers(3)}
    items = _table(data, "Item")
    for root, (parent, count) in ROUTES.items():
        if root not in index.steps or parent not in special or parent not in quests:
            continue
        q = quests[parent]
        children = {key: r for key, r in city.items() if r.number(11) == parent}
        if (not _standalone(q) or q.text(1) != f"QuestName_{parent}" or special[parent].numbers(21)
                or len(children) != count or root not in children or graph_keys.intersection([parent, *children])):
            continue
        label = special[parent].text(37)
        entries = []
        for key, r in children.items():
            targets = []
            for tag in r.numbers(38):
                obj = objects[tag]
                name = obj.text(4) or f"NPCName_{obj.number(1)}"
                targets.append(dict(tag=tag, npc=obj.number(1), position=obj.text(2), name_key=name, name=text.get(name, "")))
            listed = []
            for k in r.numbers(37):
                kind, sub = quests[k].number(2), hollow[k].number(5)
                record = dict(id=k, kind=kind, subtype=sub)
                if any(t.get("kind") == 3175 and t.get("arguments") == f"quest:{kind}|sub:{sub}"
                       for t in index.steps[key]["completion"]["terms"]):
                    record["matching"] = sorted(n for n, h in hollow.items() if h.number(5) == sub
                                                and n in quests and quests[n].number(2) == kind)
                listed.append(record)
            refs = mission_references(r)
            entries.append(dict(step=key, objects=targets, listed=listed, mentioned=dict(refs).get(19),
                                mission_refs=refs))
        row = dict(parent=parent, root=root, label_key=label, label=text.get(label, "") if label else "",
                   resources=list(special[parent].numbers(38)), children=entries)
        if parent == 2250201 and (cargo := _cargo(quests, data, items, text)):
            row["cargo"] = cargo
        if (item := {2250301: 4000001, 2250601: 4000009}.get(parent)) and item in items:
            row["item"] = _item(items, item, text)
        yield row


def connect_detours(index, data, tables, text):
    if index.diagnostics.get("season_one", {}).get("status") != "checked" or not _TABLES <= data.tables.keys():
        return
    sources = _sources(index)
    if not _TABLES <= sources.keys() or any(hashlib.sha256(data.tables[k].data).hexdigest() != v for k, v in sources.items()):
        raise ValueError("独立委托数据表与来源不符")
    records = list(_parents(index, data, text))
    if not records:
        return
    attach_unlocks(records, data, tables, index, text)
    owners = {r["parent"] for r in records}
    members = {s["step"] for r in records for s in r["children"]}
    destinations = {k: ids[0] for k, r in _table(data, "QuestAccessConfig").items()
                    if len(ids := r.numbers(2)) == 1 and ids[0] in owners and r.number(1) == r.number(3) == 2}
    values = dict(parents=records, destinations=sorted([k, v] for k, v in destinations.items()),
                  menus=list(_menus(data, tables, text, destinations)),
                  interfaces=list(_interfaces(data, tables, text, members)))
    raw = _table(data, "ConditionConfig")
    values["interfaces"].extend(_teleports(data, tables, members, values["menus"]))
    used = {t["id"] for rule in _menu_rules(values) for t in rule["terms"]}
    used.update(t["id"] for k in members for f in ("activation", "completion") for t in index.steps[k][f]["terms"])
    values["operands"] = [[k, raw[k].number(4), raw[k].text(1), raw[k].number(5), raw[k].number(6)]
                          for k in sorted(used)]
    index.diagnostics["season_detours"] = dict(**values, sha256=_digest(values, sources))
    check_detours(index)


def _menu_rules(values):
    for row in values["parents"]:
        feature = row.get("feature", {})
        if "journey" in feature:
            yield feature["journey"]["rule"]
        for shortcut in feature.get("returning", ()):
            yield shortcut["rule"]
    for item in values["interfaces"] + values["menus"]:
        yield item["rule"]
        if "portal" in item:
            yield item["portal"]["rule"]


def check_detours(index):
    report = index.diagnostics.get("season_detours")
    if report is None:
        return
    values = {k: v for k, v in report.items() if k != "sha256"}
    sources = _sources(index)
    if (set(values) != {"parents", "menus", "interfaces", "operands", "destinations"} or not _TABLES <= sources.keys()
            or _digest(values, sources) != report.get("sha256")):
        raise ValueError("独立委托的主城配置与来源摘要不符")
    seen, steps = set(), set()
    for row in values["parents"]:
        parent, root = row["parent"], row["root"]
        members = {k for k, s in index.steps.items() if s.get("parent") == parent}
        if (parent in seen or ROUTES.get(root) != (parent, len(members)) or root not in members
                or len(row["children"]) != len(members) or {c["step"] for c in row["children"]} != members):
            raise ValueError("独立委托的父任务或子任务不符")
        seen.add(parent)
        steps.update(members)
        for child in row["children"]:
            step = index.steps[child["step"]]
            if "mission_refs" in child:
                refs = child["mission_refs"]
                if (not isinstance(refs, list)
                        or any(not isinstance(pair, list) or len(pair) != 2
                               or any(type(v) is not int for v in pair)
                               or pair[0] not in range(19, 23) or pair[1] <= 0 for pair in refs)
                        or [s for s, _ in refs] != sorted(dict(refs))
                        or dict(refs).get(19) != child["mentioned"]):
                    raise ValueError("独立委托的空洞任务引用不符")
            if (step["resource_groups"] != row["resources"] or step["city_targets"] != [o["tag"] for o in child["objects"]]
                    or step["city_events"]):
                raise ValueError("独立委托的对象、资源组或运行图发生变化")
            for obj in child["objects"]:
                legacy = index.legacy.get(f"object:{obj['tag']}")
                if legacy and legacy["position"] != obj["position"]:
                    raise ValueError("独立委托的对象站位不符")
            for q in child["listed"]:
                if q["kind"] != 3 or q["subtype"] <= 0:
                    raise ValueError("独立委托登记的空洞任务类型不符")
                if matches := q.get("matching"):
                    if q["id"] not in matches or sorted(set(matches)) != matches or not any(
                        t.get("kind") == 3175 and t.get("arguments") == f"quest:{q['kind']}|sub:{q['subtype']}"
                        for t in step["completion"]["terms"]
                    ):
                        raise ValueError("独立委托的任务分类条件不符")
        if cargo := row.get("cargo"):
            _check_cargo(index, row, cargo)
        check_unlocks(index, row, values["interfaces"], sources)
    shared = {o["id"]: o for name in ("season_conditions", "season_access")
              for o in index.diagnostics.get(name, {}).get("operands", ())}
    tables = GameplayTables()
    for k, kind, args, value, mode in values["operands"]:
        if (k in tables.conditions or type(k) is not int or k < 1 or mode != 2 or type(value) is not int
                or value < 1 or (args != "" if kind == 3007 else value != 1)
                or k in shared and shared[k] != dict(id=k, kind=kind, arguments=args, value=value, mode=mode)):
            raise ValueError("独立委托相关条件的参数不符")
        tables.conditions[k] = Condition(kind, args)
    rules = [index.steps[k][f] for k in steps for f in ("activation", "completion")]
    rules.extend(_menu_rules(values))
    if ({t["id"] for rule in rules for t in rule["terms"]} != tables.conditions.keys()
            or any(condition(r["expression"], tables) != r for r in rules)):
        raise ValueError("独立委托的入口或界面条件不符")
    keys = set()
    for item in values["menus"] + values["interfaces"]:
        key = item["source"], item["reader"]
        if key in keys or type(key[1]) is not int or key[1] <= 0:
            raise ValueError("独立委托的入口或界面条件不符")
        keys.add(key)
    targets = dict(values["destinations"])
    if (len(targets) != len(values["destinations"]) or not set(targets.values()) <= seen
            or any(targets.get(m["access"]) != m["parent"] or m["source"] not in ("AccessConfig", "NewAccessArrayConfig")
                   for m in values["menus"])):
        raise ValueError("任务菜单未指向已核对的父任务")
    portals = _check_menus(index, values["menus"], values["interfaces"])
    for r in values["interfaces"]:
        if r["source"] == "TeleportConfig" and r["reader"] in portals:
            continue
        if r["source"] not in ("DirectoryConfig", "HollowFairyConfig", "PopupWindowConfig", "TeleportConfig") or not any(
            t.get("quest") in steps or (t["id"] == 30120042 and 225050105 in steps) for t in r["rule"]["terms"]
        ):
            raise ValueError("独立委托界面未读取对应进度")


def _check_menus(index, menus, interfaces):
    """Recheck list membership and compare the portal to the independent FileCfg projection."""
    related = {(r["source"], r["reader"]): r for r in index.diagnostics.get("season_access", {}).get("gates", ())}
    teleports = {r["reader"]: r for r in interfaces if r["source"] == "TeleportConfig"}
    available = "TeleportConfig" in _sources(index)
    if teleports and not available:
        raise ValueError("传送入口缺少源表")
    for key, entry in teleports.items():
        other = related.get(("TeleportConfig", key))
        if other and any(entry[f] != other[f] for f in ("area", "section", "position", "rule")):
            raise ValueError("传送入口与主城数据不一致")
    known = {m["reader"]: [] for m in menus if m["source"] == "AccessConfig"}
    used = set()
    for item in menus:
        key, links = item["reader"], item.get("menus", ())
        if (item["source"] == "NewAccessArrayConfig") != bool(links) or len(dict(links)) != len(links):
            raise ValueError("上层菜单来源或编号有误")
        for code, ids in links:
            if (type(code) is not int or code <= 0 or ids.count(key) != 1 or known.setdefault(code, ids) != ids
                    or not all(type(n) is int and n > 0 for n in ids)):
                raise ValueError("上层菜单没有唯一指向这项委托")
        if "portal" not in item and "locked" not in item:
            continue
        portal, locked = item.get("portal"), item.get("locked")
        if not portal or not locked or not links:
            raise ValueError("上层菜单缺少传送、任务或锁定提示")
        group = [portal["reader"], key, locked["reader"]]
        target = portal["teleport"]
        rule = portal["rule"]
        other = related.get(("NewAccessArrayConfig", portal["reader"]))
        if (len(set(group)) != 3 or any(ids[:3] != group for _, ids in links)
                or rule["logic"] != "any" or len(rule["terms"]) != 2
                or not all(t.get("kind") == 3014 and t.get("state") == 3 for t in rule["terms"])
                or any(t["quest"] not in index.steps for t in rule["terms"])
                or [index.steps[t["quest"]].get("parent") for t in rule["terms"]].count(item["parent"]) != 1
                or other and other["rule"] != rule or available and target not in teleports
                or target in teleports and teleports[target]["rule"]["expression"] and teleports[target]["rule"] != rule):
            raise ValueError("同组传送、任务或锁定提示不符")
        if target in teleports:
            entry = teleports[target]
            expected = {2250401: ("Zero_PlayerPos_AbyssEnter", "UIYorozuyaDifficultWidgetController"),
                        2250501: ("Zero_PlayerPos_HadalEnter", "UIBattlePortal_HadalZonePageController")}
            if ((entry["area"], entry["section"]) != (100001, 151)
                    or (entry["position"], entry["page"]) != expected.get(item["parent"])):
                raise ValueError("同组传送的哨站位置或页面不符")
        used.add(target)
    return used


def _check_cargo(index, row, cargo):
    steps = cargo["steps"]
    children = {c["step"]: c for c in row["children"]}
    if (row["parent"] != 2250201 or cargo["mission"] != children[225020101]["mentioned"]
            or [r["id"] for r in children[225020102]["listed"]] != [cargo["mission"]]
            or [s["step"] for s in steps] != [1001000201, 1001000202] or cargo["trigger_verified"] is not False
            or [[e["event"] for e in s["events"]] for s in steps] != [[1000223, 1000224], [1000209]]
            or cargo["battle_event"] in {e["event"] for step in steps for e in step["events"]}
            or steps[0]["events"][0]["parameter"] != f"OnceRewardID:{cargo['reward']}"
            or steps[0]["events"][1]["parameter"] or steps[1]["events"][0]["parameter"] != f"BattleID:{cargo['battle']}"
            or cargo["item"]["id"] != 304046):
        raise ValueError("货箱任务与委托、事件或战斗不符")
    for event, count in zip(steps[0]["events"], (6, 2), strict=True):
        keys = {f"AutoEvent{event['event']}_{n}" for n in range(count)}
        if (event["texts"].keys() != keys or not all(event["texts"].values())
                or "PassiveTrigger" not in event["flags"]):
            raise ValueError("货箱事件的文本键或触发标记不符")
    for pos, item in enumerate(steps):
        step = index.steps.get(item["step"], {})
        args = "|".join(f"EventID:{e['event']}" for e in item["events"])
        if (step.get("chain") != steps[0]["step"] or step.get("offset") != pos
                or step.get("open_start") != (pos == 0) or step.get("open_end") != (pos == 1)
                or step["completion"] != dict(logic="single", expression=str(item["condition"]),
                                              terms=[dict(id=item["condition"], kind=3003, arguments=args)])):
            raise ValueError("空洞内目标与事件条件不符")


def parent_info(index, path):
    report = index.diagnostics.get("season_detours", {})
    for row in report.get("parents", ()):
        if row["root"] != path[0]:
            continue
        children = {s["step"]: s for s in row["children"]}
        if children.keys() == set(path):
            menus = [m for m in report["menus"] if m["parent"] == row["parent"]]
            portals = {m["portal"]["teleport"] for m in menus if "portal" in m}
            interfaces = [r for r in report["interfaces"] if (r["source"] == "TeleportConfig" and r["reader"] in portals) or any(
                t.get("quest") in children or (t["id"] == 30120042 and 225050105 in children)
                for t in r["rule"]["terms"])]
            return dict(label=row["label"], children=[children[k] for k in path], menus=menus, interfaces=interfaces,
                        **{k: row[k] for k in ("cargo", "item", "feature") if k in row})
    return None
