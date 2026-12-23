"""Render faction dossiers, overview and interaction audit files."""

from __future__ import annotations

from collections import defaultdict
from pathlib import Path

from ..writers import _record_line, write_jsonl
from .shop_dialogue import shop_line
from .visit_dialogue import interaction_order, visit_line


def rendered_dialogues(values):
    result = []
    for row in sorted(values, key=interaction_order):
        if not row["retained"]:
            continue
        if row.get("shop_context"):
            line = shop_line(row)
        else:
            line = visit_line(row) if row.get("visit_context") else _record_line(row)
        result.append(f"{line} (`{row['source_key']}`)")
    return result


def event_label(group):
    scope, family, event, tag = group
    # Existing labels stay stable; other layouts retain their scope so
    # nested encounters and separate content families cannot be confused.
    if scope in {"PartnerTalk", "Chat_PartnerTalk"} and family in {"GalGame", "Chat", "BubbleStory"}:
        return event
    return " / ".join(part for part in (scope, family, tag, event) if part)


def street_sections(chats, bubbles):
    lines = []
    for values, heading, subheading, unit in (
        (chats, "街区偶遇与日常对话", "街区日常", "幕"),
        (bubbles, "随行气泡与特别对话", "街区气泡", "组"),
    ):
        if values:
            lines.append(f"#### {heading}（共 {len(values)} {unit}）\n")
            for scene in values:
                lines.append(f"##### {subheading} {scene['eid']}\n")
                lines.extend(f"- {line}" for line in scene["lines"])
                lines.append("")
    return lines


def write_camps(tm, agents_dir: Path, camp_groups) -> None:
    # Write Camp Files
    camp_file_map = {
        "狡兔屋": "01_狡兔屋.md",
        "白祇重工": "02_白祇重工.md",
        "维多利亚家政": "03_维多利亚家政.md",
        "刑侦特勤组": "04_刑侦特勤组.md",
        "奥波勒斯小队": "05_奥波勒斯小队.md",
        "对空六课": "06_对空六课.md",
        "卡吕冬之子": "07_卡吕冬之子.md",
        "天琴座": "08_天琴座与反舌鸟.md",
        "反舌鸟": "08_天琴座与反舌鸟.md",
        "云岿山": "09_云岿山与怪啖屋.md",
        "怪啖屋": "09_云岿山与怪啖屋.md",
        "坎卜斯黑枝": "10_坎卜斯黑枝与妄想天使.md",
        "妄想天使": "10_坎卜斯黑枝与妄想天使.md",
        "达识结社": "11_达识结社与空巡局.md",
        "空巡局": "11_达识结社与空巡局.md",
        "外务筹策局": "11_达识结社与空巡局.md",
        "都市秩序部": "04_刑侦特勤组.md",
        "弗林特工坊": "12_漫游者与特别存在.md",
    }

    files_to_camps: dict[str, list[str]] = defaultdict(list)
    for camp_name in camp_groups:
        fname = camp_file_map.get(camp_name, "12_漫游者与特别存在.md")
        if machine := getattr(tm, "machine", None):
            for info in camp_groups[camp_name]:
                machine.documents[f"lore:agents:agent:{info['id']}"]["source_file"] = f"agents/{fname}"
        files_to_camps[fname].append(camp_name)

    for fname, camps in sorted(files_to_camps.items()):
        md_lines = [f"# 新艾利都阵营档案：{' / '.join(camps)}\n"]
        for camp in camps:
            md_lines.append(f"## 阵营：{camp}\n")
            agents = camp_groups[camp]
            for ag in sorted(agents, key=lambda x: int(x["id"]) if x["id"].isdigit() else 9999):
                md_lines.append(f"### {ag['name']}（{ag['full_name']}）\n")
                md_lines.append("| 属性 | 档案记录 |")
                md_lines.append("| :--- | :--- |")
                md_lines.append(f"| **代理人ID / 代号** | `{ag['id']}` (`{ag['code']}`) |")
                md_lines.append(f"| **所属阵营** | {ag['camp']} |")
                if ag["birthday"]:
                    md_lines.append(f"| **生日** | {ag['birthday']} |")
                if ag["stature"]:
                    md_lines.append(f"| **身高 / 体型** | {ag['stature']} |")
                md_lines.append(f"| **以太适性评级** | {ag['aptitude']} |")
                if ag["w_engines"]:
                    w_names = [w["name"] for w in ag["w_engines"]]
                    md_lines.append(f"| **专属 / 推荐音擎** | {', '.join(w_names)} |")
                md_lines.append("")

                if ag["feature_desc"]:
                    md_lines.append(f"> **特写记录**：\n> {ag['feature_desc'].replace(chr(10), chr(10) + '> ')}\n")

                if ag["outlook_desc"]:
                    md_lines.append("#### 空洞调查协会（HIA）执照与以太适性档案\n")
                    md_lines.append(f"> {ag['outlook_desc'].replace(chr(10), chr(10) + '> ')}\n")

                if ag["profiles"]:
                    md_lines.append("#### 深度身世与机密档案\n")
                    for i, prof in enumerate(ag["profiles"], 1):
                        label = f"档案记录 0{i}" if i == 1 else f"档案记录 0{i}（进阶调查）"
                        md_lines.append(f"**{label}**：\n\n{prof}\n")

                if ag["impression_wise"] or ag["impression_belle"] or ag["impression_gen"]:
                    md_lines.append("#### 录像店私密评语（绳匠视点）\n")
                    if ag["impression_wise"]:
                        md_lines.append(
                            f"- 🎬 **兄长·哲的观察随笔**：\n  > {ag['impression_wise'].replace(chr(10), chr(10) + '  > ')}\n"
                        )
                    if ag["impression_belle"]:
                        md_lines.append(
                            f"- 📼 **胞妹·铃的私密手记**：\n  > {ag['impression_belle'].replace(chr(10), chr(10) + '  > ')}\n"
                        )
                    if ag["impression_gen"] and not ag["impression_wise"] and not ag["impression_belle"]:
                        md_lines.append(f"> {ag['impression_gen'].replace(chr(10), chr(10) + '> ')}\n")

                if ag["cinema_acts"]:
                    md_lines.append(f"#### 意象影画·心象世界（共 {len(ag['cinema_acts'])} 幕）\n")
                    for act_info in ag["cinema_acts"]:
                        md_lines.append(f"##### 第 {act_info['act']} 幕：{act_info['title']}\n")
                        if act_info["story"]:
                            md_lines.append(
                                f"> **影画寄语**：\n> {act_info['story'].replace(chr(10), chr(10) + '> ')}\n"
                            )
                        if act_info["buff"]:
                            md_lines.append(f"- **核心机制**：{act_info['buff']}\n")

                if ag["w_engines"]:
                    md_lines.append("#### 专属音擎与题记物语\n")
                    for w in ag["w_engines"]:
                        md_lines.append(f"##### {w['name']}\n")
                        if w["short_desc"]:
                            md_lines.append(f"> **题记**：{w['short_desc']}\n")
                        if w["desc"]:
                            md_lines.append(f"{w['desc']}\n")

                if ag.get("awaken"):
                    aw = ag["awaken"]
                    aw_title = aw.get("name", f"{ag['name']} 潜在觉醒")
                    md_lines.append("#### 潜在觉醒物语\n")
                    md_lines.append(f"##### {aw_title}\n")
                    if aw.get("des"):
                        md_lines.append(f"> **题记**：{aw['des']}\n")
                    if aw.get("story"):
                        md_lines.append(f"{aw['story']}\n")

                if ag.get("bmw_dossier"):
                    md_lines.append("#### 人物志\n")
                    for entry_text in ag["bmw_dossier"]:
                        md_lines.append(f"> {entry_text.replace(chr(10), chr(10) + '> ')}\n")

                if ag["gals"]:
                    md_lines.append(f"#### 专属信赖邀约（GalGame事件，共 {len(ag['gals'])} 幕）\n")
                    for g in ag["gals"]:
                        md_lines.append(f"##### {g['title']}\n")
                        for line in g["lines"]:
                            md_lines.append(f"- {line}")
                        md_lines.append("")

                md_lines.extend(street_sections(ag["chats"], ag["bubbles"]))

                md_lines.append("---\n")

        (agents_dir / fname).write_text("\n".join(md_lines), encoding="utf-8")


def write_overview(agents_dir: Path, avatar_info_list, unknown_events, dialogue_audit) -> None:
    # Write Overview Table
    ov_lines = ["# 新艾利都代理人全景总览\n"]
    ov_lines.append(
        "| ID | 姓名 | 全名 | 所属阵营 | 生日 | 身高/体型 | 以太适性 | 专属音擎 | 意象影画 | 信赖/日常互动 |"
    )
    ov_lines.append("| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |")
    for ag in sorted(avatar_info_list, key=lambda x: int(x["id"]) if x["id"].isdigit() else 9999):
        w_str = ag["w_engines"][0]["name"] if ag["w_engines"] else "-"
        cinema_str = f"{len(ag['cinema_acts'])}幕全" if ag["cinema_acts"] else "-"
        interaction_parts = []
        if ag["gals"]:
            interaction_parts.append(f"邀约 {len(ag['gals'])}幕")
        if ag["chats"]:
            interaction_parts.append(f"街区 {len(ag['chats'])}幕")
        if ag["bubbles"]:
            interaction_parts.append(f"气泡 {len(ag['bubbles'])}组")
        inter_str = " / ".join(interaction_parts) if interaction_parts else "-"

        ov_lines.append(
            f"| `{ag['id']}` | **{ag['name']}** | {ag['full_name']} | {ag['camp']} | "
            f"{ag['birthday'] or '-'} | {ag['stature'] or '-'} | {ag['aptitude']} | {w_str} | {cinema_str} | {inter_str} |"
        )
    (agents_dir / "00_代理人全景总览.md").write_text("\n".join(ov_lines), encoding="utf-8")
    unassigned_lines = [
        "# 尚未关联代理人档案的互动文本\n",
        "> 保留独立来源及原文；姓名表和编号不能单独证明所属代理人或逐句说话人。分支与播放先后尚未核实。\n",
    ]
    for group, rows in sorted(unknown_events.items(), key=lambda item: str(item[0])):
        unassigned_lines.append(f"## {event_label(group)}\n")
        unassigned_lines.extend(f"- {line}" for line in rendered_dialogues(rows))
        unassigned_lines.append("")
    (agents_dir / "13_未关联代理人互动.md").write_text("\n".join(unassigned_lines), encoding="utf-8")
    write_jsonl(dialogue_audit, agents_dir / "dialogue-audit.jsonl")
    write_jsonl(
        (row for row in dialogue_audit if row["agent_id"] is None), agents_dir / "unassigned-dialogue.jsonl"
    )
