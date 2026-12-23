"""Publish tutorial text as UI context, never as automatic character speech."""

from __future__ import annotations

import re

from ..clean import catalog_text, clean_text


def training_requirement(step: dict, quests: dict) -> dict | None:
    rule = step.get("completion", {})
    if not step.get("parent") or rule.get("logic") != "single" or len(rule.get("terms", ())) != 1:
        return None
    term = rule["terms"][0]
    if term.get("kind") != 3107 or not (match := re.fullmatch(r"QuestID:([1-9]\d*)", term.get("arguments", ""))):
        return None
    key = int(match[1])
    row = quests.get(key, {})
    if (
        row.get("id") == key
        and row.get("kind") == 14
        and row.get("name_key")
        and isinstance(row.get("name"), str)
        and row["name"].strip()
    ):
        return {"condition": term["id"], "quest": key, "name_key": row["name_key"], "name": row["name"]}
    return None


def tutorial_counts(records):
    records = list(records)
    groups = [item for r in records for item in r["groups"]]
    scripts = {s["id"]: s for g in groups for s in g["scripts"]}
    cues = [c for s in scripts.values() for c in s["cues"]]
    return {
        "steps": len(records),
        "alternatives": sum(r["logic"] == "any" for r in records),
        "groups": len({g["group"] for g in groups}),
        "with_gate": sum(all("gate" in g for g in r["groups"]) for r in records),
        "configurations": len(scripts),
        "positions": sum(s["size"] for s in scripts.values()),
        "tips": len(cues),
        "source_keys": len({c["source_key"] for c in cues}),
    }


def _different_sequences(record):
    seen = set()
    for group in record["groups"]:
        for script in group["scripts"]:
            signature = tuple(c["source_key"] for c in script["cues"])
            if signature not in seen:
                seen.add(signature)
                yield script["cues"]


def _tip_text(raw, side, escape):
    # Input layouts are independent of the protagonist. The camera tutorial
    # may have identical instructions for three different types of controller.
    layouts = re.findall(r"\{LAYOUT_([A-Z_]+)#([^{}]+)\}", raw)

    def render(text):
        value = clean_text(text, side).text if side else catalog_text(text)
        return escape(" ".join(value.splitlines()))

    if layouts and "".join(f"{{LAYOUT_{k}#{v}}}" for k, v in layouts) == raw:
        names = {
            "FALLBACK": "默认操作",
            "MOBILE": "移动端",
            "KEYBOARD": "键鼠操作",
            "CONTROLLER": "手柄操作",
            "XBOXCONTROLLER": "Xbox 手柄",
            "CONSOLECONTROLLER": "主机手柄",
        }
        texts = {}
        for field, value in layouts:
            texts.setdefault(render(value), names.get(field, field))
        return "　".join(f"{name}　{value}" for value, name in texts.items())
    return render(raw)


def tutorial_text(record, side, escape, *, detail=False, show_lines=True):
    body = []
    if record["logic"] == "any":
        body.extend(["> 任一组引导达到要求即可。无需依次完成不同页面的引导。", ""])
    elif not record["groups"][0].get("gate"):
        body.extend(["> 本步检查引导进度。引导从何时开始尚未核实。", ""])
    if detail:
        for group in record["groups"]:
            label = f"`NewbieGroup {group['group']}`"
            if group["page"]:
                label += f" · `{group['page']}`"
            if "condition" in group:
                label += f" · 完成条件 `{group['condition']}`"
            if gate := group.get("gate"):
                label += f" · 开放条件 `{gate['id']}` 检查 `{gate['step']}` 状态 {gate['state']}"
            body.extend([label, ""])
            for script in group["scripts"]:
                kind = f"关联字段 {script['slot']}" if script["slot"] else "本组"
                body.extend([f"- {kind} `{script['id']}`，共 {script['size']} 个界面节点", ""])
                for cue in script["cues"]:
                    text = _tip_text(cue["text"], side, escape) if show_lines else ""
                    body.extend(
                        [f"  - `{cue['at']} · FairyId {cue['tip']} → {cue['source_key']}`　{text}".rstrip(), ""]
                    )
        return body
    if show_lines:
        for i, cues in enumerate(_different_sequences(record)):
            title = "另一套界面提示（单独阅读）" if i else "界面提示"
            lines = [_tip_text(v["text"], side, escape) for v in cues]
            if not i and len(lines) <= 4:
                body.extend([f"**{title}**", "", *(f"> {line}\n" for line in lines)])
            else:
                body.extend([f"<details><summary>{title} · {len(lines)} 条</summary>", ""])
                body.extend(f"> {line}\n" for line in lines)
                body.extend(["</details>", ""])
    return body


def available_guides(groups, side, escape, *, detail=False, show_lines=True):
    if not groups:
        return []
    if len(groups) == 1:
        body = []
    else:
        body = [
            "**由任务状态开放的引导**",
            "",
            "各组独立，玩家不一定看到这些提示，也不需要依次完成。",
            "",
        ]
    for number, group in enumerate(groups, 1):
        gate = group["gate"]
        phase = "完成本步后" if gate["state"] == 3 else "本步进行期间"
        if len(groups) > 1:
            phase += f" · 第 {number} 组"
        else:
            phase += "可能出现以下引导，任务不要求完成它。"
        body.extend([f"*{phase}*", ""])
        body.extend(
            tutorial_text({"logic": "gate", "groups": [group]}, side, escape, detail=detail, show_lines=show_lines)
        )
    return body
