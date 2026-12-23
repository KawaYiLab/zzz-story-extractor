"""Reading-room appendix. Nothing here is a new task or a verified playback event."""

from __future__ import annotations

from collections import defaultdict
from pathlib import PurePosixPath

from zzz_story.playback.preview import _literal, line_text
from zzz_story.playback.script_notes import excerpt, explanation
from zzz_story.playback.special_scope import tape_folders


def _line(row):
    return _literal(" ".join(row["text"].split()))


def _record(item, note):
    return {
        "media": item["id"],
        "kind": note["kind"],
        "configured": item["assets"],
        "sources": {
            path: {k: proof[k] for k in ("block", "cab", "object", "sha256")}
            for path, proof in note["scripts"].items()
        },
        "rows": note["rows"],
        "context_only": True,
    }


def _supplement(index, extra):
    folders = tape_folders(index)
    groups = defaultdict(list)
    for row in extra:
        folder = row["chapter"].removeprefix("companion.")
        if folder in folders and row["source_key"].startswith(("Companion_Chat_", "Companion_Bubble_")):
            groups[folders[folder]["name"]].append(row)
    return groups


def script_review(index, corpus, extra):
    items = [m for m in index.media.values() if "script_note" in m]
    if not items:
        return "", []
    page = [
        "# 脚本与原文核对",
        "",
        "[返回读本](README.md) · [核对索引](script-notes.jsonl)",
        "",
        "这里记录残缺的演出、未登记的异稿及暂时找不到演出引用的原文。均不据此增加任务调用或推断整章顺序。",
        "",
    ]
    records = []
    for group, title in [(False, "能核实部分原文的演出"), (True, "未被演出表引用的同名异稿")]:
        batch = [m for m in items if (m["script_note"]["kind"] == "unregistered") == group]
        if not batch:
            continue
        page.extend([f"## {title} · {len(batch)} 段", ""])
        if group:
            page.extend(
                ["这里只列异稿中未在现有演出找到引用的行。中间可能省去共用台词，选项之间也没有先后关系。", ""]
            )
        for item in sorted(batch, key=lambda m: m["id"]):
            note = item["script_note"]
            records.append(_record(item, note))
            name = PurePosixPath(item["assets"]["M"]).stem
            page.extend([f"### {name}　`{item['id']}`", ""])
            if group:
                page.extend([explanation(note), ""])
                for entry in note["rows"]["F"]:
                    row = corpus[entry["line"]]
                    label = {"option": "选项", "narration": "旁白", "speech": row.get("speaker") or "对白"}[
                        entry["role"]
                    ]
                    page.append(f"- **{label}**　{_line(row)}　`{row['line_id']}`")
                page.append("")
                continue
            for side in ("M",) if note["kind"] == "literal" else ("M", "F"):
                who = "共用脚本" if note["kind"] == "literal" else ("哲视角" if side == "M" else "铃视角")
                page.extend([f"**{who}**　{explanation(note, side)}", ""])
                page.extend(line_text(excerpt(item, corpus, side), side=side))
                page.append("")
            if note["kind"] == "name_slot":
                page.extend(["*问答后出现确认和取消，两边均未记录后续对白。*", ""])
    groups = _supplement(index, extra)
    if groups:
        page.extend(
            [
                "## 独家视界 · 未找到演出引用的原文",
                "",
                "按作品分组，仅列出可检索的原文。未确认是否使用、说话人和出现顺序。",
                "",
            ]
        )
        for name, rows in groups.items():
            page.extend([f"### {name} · {len(rows)} 行", ""])
            for row in rows:
                records.append(
                    dict(
                        kind="unbound",
                        line=row["line_id"],
                        source_key=row["source_key"],
                        chapter=row["chapter"],
                        context_only=True,
                    )
                )
                page.append(f"- {_line(row)}　`{row['line_id']}`")
            page.append("")
    return "\n".join([*page, "[返回读本](README.md)", ""]), records
