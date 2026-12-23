"""Keep first-season UI scripts independent of the active quest bindings.

Three scripts remain in ConfigNewbie after their NewbieGroup rows disappeared.
Do not attach them to active quests or assume the client still executes them.
"""

from __future__ import annotations

import re

from .reviewed import digest

# The alternate scripts of 141 are present in multiple historical NewbieGroup
# tables. There is no current row from which to follow the two references.
RETIRED = {28: (), 30: (), 141: (1141, 2141)}
GROUPS = (8, 18, 28, 30, 53, 54, 69, 71, 72, 73, 80, 97, 141, 146, 147, 152, 195, 196, 202, 285, 287)
TABLES = ("ConfigNewbieItem", "NewbieGroup", "TipsConfig", "ConditionConfig")
_EXPRESSION = re.compile(r"[1-9]\d*(?:[&|][1-9]\d*)*")


def read_script(key, slot, config, tips, text):
    node = config[key]
    steps = node["Newbie"].AsVector
    cues = []
    for position, ref in enumerate(steps):
        step = ref.AsMap
        number = step["FairyId"].Value
        if (
            type(number) is not int
            or number < 0
            or type(step["ConditionMatch"].Value) is not int
            or step["ConditionMatch"].Value != 0
            or type(step["IsEnd"].Value) is not bool
        ):
            raise ValueError("unsupported_tutorial_condition")
        if not number:
            continue
        row = tips.get(number)
        if not row or not (source := row.text(1)) or not (line := text.get(source)) or not line.strip():
            raise ValueError("missing_tutorial_text")
        # FairyId is an instruction operand, not a character ID. The name in
        # the UI can vary by protagonist and is not bound by this instruction.
        cues.append(dict(at=position, tip=number, source_key=source, text=line, end_flag=step["IsEnd"].Value))
    if not cues:
        raise ValueError("empty_tutorial_script")
    return dict(id=key, slot=slot, size=len(steps), cues=cues)


def _registration(row, conditions):
    expr = row.text(2)
    if expr and not _EXPRESSION.fullmatch(expr):
        raise ValueError("invalid_guide_expression")
    gates = []
    for key in map(int, re.findall(r"\d+", expr)):
        term = conditions[key]
        gates.append([key, term.number(4), term.text(1), term.number(5), term.number(6)])
    return dict(page=row.text(8), expression=expr, conditions=gates,
                alternatives=[row.number(i) for i in (11, 12) if row.number(i)])


def _button(number, at, key):
    if key.startswith("NewBie_SubTips_"):
        return True
    # Preserve the raw number in this one slot. It is not a TextMap key,
    # even though a tip with that number exists.
    if key.strip() not in ("", "0") and (number, at, key) != (1054, 3, "20005405"):
        raise ValueError("unknown_guide_button")
    return False


def _configuration(number, scripts, tips, text, words, operands):
    config = scripts[number].Value
    if config["ManualStart"] is not False or config["Group_ForceEnd"] is not (number == 28):
        raise ValueError("unexpected_guide_start_or_end")
    cues = read_script(number, 0, scripts, tips, text)["cues"]
    for cue in cues:
        tip, key = cue["tip"], cue["source_key"]
        binding = [key, tips[tip].number(2)]
        if operands.setdefault(str(tip), binding) != binding or words.setdefault(key, cue["text"]) != cue["text"]:
            raise ValueError("conflicting_guide_text")
    nodes = []
    for at, node in enumerate(config["Newbie"]):
        key = node.get("TagFairyNextKey", "")
        if _button(number, at, key):
            if not text.get(key) or words.setdefault(key, text.get(key)) != text.get(key):
                raise ValueError("missing_guide_button")
        highlights = [[h.get("ExtraPrefab"), h.get("HighLightPath")] for h in node.get("HighLights", ())]
        nodes.append([node["FairyId"], node["IsEnd"], key, highlights])
    return dict(id=number, force_end=config["Group_ForceEnd"], nodes=nodes)


def catalog(groups, scripts, tips, conditions, text):
    records, words, operands = {}, {}, {}
    for number in GROUPS:
        if number in RETIRED:
            if number in groups:
                raise ValueError("restored_guide_registration")
            registration = None
            alternatives = RETIRED[number]
        else:
            registration = _registration(groups[number], conditions)
            alternatives = registration["alternatives"]
        paths = [_configuration(n, scripts, tips, text, words, operands) for n in (number, *alternatives)]
        records[str(number)] = dict(registration=registration, scripts=paths)
    result = dict(groups=records, tips=operands, text=words)
    return dict(**result, sha256=digest(result))


def projection(catalog, diagnostics):
    """The committed comparison uses only hashes, keys and script operands."""
    source = diagnostics["city_tutorials"]["source"]
    tables = diagnostics["data"]["tables"]
    groups = {}
    for number, group in catalog["groups"].items():
        scripts = [dict(id=s["id"], force_end=s["force_end"], nodes=[row[:3] for row in s["nodes"]])
                   for s in group["scripts"]]
        groups[number] = dict(registration=group["registration"], scripts=scripts)
    return dict(
        source={k: source[k] for k in ("path", "cab", "object", "sha256")},
        tables={n: tables[n]["sha256"] for n in TABLES},
        sha256=catalog["sha256"], groups=groups, tips=catalog["tips"],
        words={k: digest(v) for k, v in sorted(catalog["text"].items())},
    )


def verify_catalog(index):
    report = index.diagnostics.get("city_tutorials", {})
    if "season_guides" not in report:
        return
    source = report.get("source", {})
    tables = index.diagnostics.get("data", {}).get("tables", {})
    value = report["season_guides"]
    if (
        source.get("path") != "Data/UI/ConfigNewbie.bytes"
        or not all(re.fullmatch("[a-f0-9]{64}", r.get("sha256", "")) for r in (source, *(tables.get(k, {}) for k in TABLES)))
        or value["sha256"] != digest({k: value[k] for k in ("groups", "tips", "text")})
        or set(value["groups"]) != set(map(str, GROUPS))
    ):
        raise ValueError("第一季界面引导的脚本或来源不完整")
    scripts, used, names = {}, set(), set()
    for n in GROUPS:
        group = value["groups"][str(n)]
        cfg = group["registration"]
        if (cfg is None) != (n in RETIRED):
            raise ValueError("第一季界面引导的有效登记与留存脚本混用")
        if cfg is not None:
            expr = cfg["expression"]
            if (not cfg["page"] or (expr and not _EXPRESSION.fullmatch(expr))
                    or [int(k) for k in re.findall(r"\d+", expr)] != [row[0] for row in cfg["conditions"]]
                    or any(len(row) != 5 or not isinstance(row[2], str) or
                           any(type(row[i]) is not int for i in (0, 1, 3, 4)) for row in cfg["conditions"])):
                raise ValueError("第一季界面引导的条件与操作数不符")
        expected = [n, *(cfg["alternatives"] if cfg else RETIRED[n])]
        if [s["id"] for s in group["scripts"]] != expected:
            raise ValueError("第一季界面引导的配置顺序不符")
        for script in group["scripts"]:
            key = script["id"]
            nodes = script["nodes"]
            if key in scripts or script["force_end"] is not (key == 28) or not nodes:
                raise ValueError("第一季界面引导配置重复或为空")
            scripts[key] = nodes
            for at, (tip, end, action, highlights) in enumerate(nodes):
                if (type(tip) is not int or tip < 0 or type(end) is not bool or not isinstance(action, str)
                        or not isinstance(highlights, list) or any(
                            not isinstance(h, list) or len(h) != 2 or
                            any(t is not None and not isinstance(t, str) for t in h) for h in highlights
                        )):
                    raise ValueError("第一季界面引导节点格式变化")
                if tip:
                    used.add(str(tip))
                    name, icon = value["tips"][str(tip)]
                    if not name or not isinstance(name, str) or type(icon) is not int:
                        raise ValueError("第一季界面提示键或显示组不符")
                    names.add(name)
                if _button(key, at, action):
                    names.add(action)
    if (used != value["tips"].keys() or names != value["text"].keys()
            or not all(isinstance(t, str) and t.strip() for t in value["text"].values())):
        raise ValueError("第一季界面引导的原文键不完整")
    # The same script already reachable through a current guide or a gate
    # must project exactly the same positions, words and end flags.
    for step in index.steps.values():
        for group in (*step.get("city_tutorial", {}).get("groups", ()), *step.get("city_guide_gates", ())):
            number = group["group"]
            if number not in GROUPS:
                continue
            item = value["groups"][str(number)]
            if not item["registration"] or item["registration"]["page"] != group["page"] or (
                [v["id"] for v in group["scripts"]] != [s["id"] for s in item["scripts"]]
            ):
                raise ValueError("当前生效的引导组与留存配置不同")
            for path in group["scripts"]:
                nodes = scripts[path["id"]]
                cues = []
                for at, (tip, end, *_) in enumerate(nodes):
                    if tip:
                        key = value["tips"][str(tip)][0]
                        cues.append(dict(at=at, tip=tip, source_key=key, text=value["text"][key], end_flag=end))
                if path["size"] != len(nodes) or path["cues"] != cues:
                    raise ValueError("当前界面提示与留存脚本的顺序或原文不符")
