"""Read unlock hints and returnee shortcuts separately from quest and dialogue edges."""

from __future__ import annotations

from ..playback.relations import condition
from .legacy_tables import _table

# Feature, Journey node and text suffix. Zero's node and its label have different IDs.
_FEATURES = {
    2250301: (20003, None, None),
    2250401: (10089, 1010309, 1010311),
    2250501: (1040, 1020302, 1020302),
    2250701: (30005, 1020307, 1020307),
}
# The returnee UI also contains older hints naming only a chapter. Preserve their own keys.
_RETURNS = {
    20000029: (20003, 6, 100100063, 100), 20000307: (10089, 11, 100100055, 1060),
    20000019: (1040, 5, 100100056, 1014), 20000406: (1040, 13, 100100021, 1014),
    20000709: (1040, 13, 100100021, 1014), 20000409: (30005, 16, 100100412, 10),
}
_TIPS = {
    "AbyssText_S2_UnlockTips": (2250401, "资质考核"),
    "AbyssText_101002_Function_Unlock_001": (2250401, "向蕾了解考核结果"),
    "AbyssText_Collect_UnlockTips": (2250401, "战线肃清"),
    "AbyssText_Shop_UnlockTips": (2250401, "卡斯珀的物资申领介绍"),
    "LockTip_ZeroHollow": (2250401, "零号空洞"),
    "UnlockTips_FG_Abyss": (2250501, "式舆防卫战"),
}


def attach_unlocks(records, data, tables, index, text):
    unlocks = _table(data, "UnlockConfig")
    if not unlocks:
        return
    returns, access = _table(data, "BackflowTask"), _table(data, "AccessConfig")
    for record in records:
        parent = record["parent"]
        if parent not in _FEATURES:
            continue
        feature, node, _ = _FEATURES[parent]
        if feature not in unlocks:
            continue
        row = unlocks[feature]
        info = dict(id=feature, objects=list(row.numbers(2)), tips=[], returning=[])
        if node and (journey := index.journey.get(node)):
            info["journey"] = dict(id=node, name=text.get(journey["name_key"], ""), rule=journey["completion"])
        for key, tip in unlocks.items():
            source = tip.text(6)
            if source in _TIPS and _TIPS[source][0] == parent and text.get(source):
                info["tips"].append(dict(id=key, objects=list(tip.numbers(2)), source_key=source, text=text.get(source)))
        for key, (target, *_) in _RETURNS.items():
            if target != feature or key not in returns:
                continue
            task = returns[key]
            code, source = task.number(3), task.text(10)
            if code in access and text.get(source):
                jump = access[code]
                info["returning"].append(dict(id=key, rule=condition(task.text(9), tables), source_key=source,
                                              text=text.get(source), access=code, kind=jump.number(1), target=jump.number(2)))
        record["feature"] = info


def check_unlocks(index, record, interfaces, sources):
    if not (info := record.get("feature")):
        return
    parent = record["parent"]
    feature, node, suffix = _FEATURES[parent]
    tags = {o["tag"] for c in record["children"] for o in c["objects"]}
    if ("UnlockConfig" not in sources or info["id"] != feature or not set(info["objects"]) <= tags
            or info["returning"] and "BackflowTask" not in sources):
        raise ValueError("功能入口与主城目标不符")
    if link := info.get("journey"):
        journey = index.journey.get(node, {})
        rule = link["rule"]
        if ("JourneyNode" not in sources or not node or node != link["id"] or not link["name"]
                or journey.get("kind") != 3 or journey.get("quests")
                or journey.get("name_key") != f"Journey_FunctionName_{suffix}"
                or journey.get("description_key") != f"Journey_FunctionDec_{suffix}" or journey.get("completion") != rule
                or rule["logic"] != "all" or len(rule["terms"]) != 2 or rule["terms"][0].get("kind") != 3007
                or rule["terms"][0] not in index.steps[record["root"]]["activation"]["terms"]
                or not _reads(rule["terms"][1], feature)):
            raise ValueError("旅程节点与独立委托的等级或功能条件不符")
    hints, ids = {}, set()
    for tip in info["tips"]:
        key = tip["source_key"]
        if (key not in _TIPS or _TIPS[key][0] != parent or _TIPS[key][1] not in tip["text"]
                or tip["id"] in ids or hints.setdefault(key, tip["text"]) != tip["text"]
                or tip["objects"] and not tags.intersection(tip["objects"])):
            raise ValueError("委托的功能提示与目标不符")
        ids.add(tip["id"])
    teleports = {r["reader"]: r for r in interfaces if r["source"] == "TeleportConfig"}
    for item in info["returning"]:
        rule = item["rule"]
        expected = _RETURNS.get(item["id"])
        if (not expected or (feature, item["source_key"], item["access"], item["target"]) !=
                (expected[0], f"BackFlowTaskJumpDes_{expected[1]}", expected[2], expected[3])
                or item["id"] in ids or rule["logic"] != "single" or not _reads(rule["terms"][0], feature)
                or item["kind"] != (1 if feature == 30005 else 2) or not item["text"]):
            raise ValueError("回归任务的功能条件与跳转不符")
        ids.add(item["id"])
        if item["kind"] == 2 and "TeleportConfig" in sources:
            portal = teleports.get(item["target"])
            if not portal or not any(t.get("quest") in {c["step"] for c in record["children"]}
                                     for t in portal["rule"]["terms"]):
                raise ValueError("回归任务的传送点与主城进度不符")


def _reads(term, feature):
    return term.get("kind") == 3011 and term.get("arguments") == f"ID:{feature}"
