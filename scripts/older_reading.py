"""An appendix for early scripts found under extra, with their original IDs and ownership."""

from __future__ import annotations

from collections import Counter, defaultdict

from zzz_story.playback.older_catalog import catalog_chapter, check_speakers
from zzz_story.playback.preview import line_text
from zzz_story.playback.reading_links import city_anchor
from zzz_story.playback.voice import reading, same_dialogue

_LABELS = {"Chat": "交谈", "GalGame": "剧情对话", "Bubble": "气泡"}
_GAPS = {
    "missing_text": "有脚本节点未能匹配原文",
    "invalid_binding": "未核实两份视角脚本的全部指令",
    "missing_timing": "未核实两份视角脚本的气泡时间",
}


def _link(chapter, side, token):
    return f"{chapter}-{side}.md#{city_anchor(token)}"


def _groups(index, labels):
    groups = defaultdict(list)
    for token, item in index.media.items():
        if not (chapter := item.get("catalog_chapter")) or chapter not in labels:
            continue
        if catalog_chapter(item) != chapter or not item.get("registry_only"):
            raise ValueError(f"旧版补充目录绑定不符 {token}")
        for primary, aliases in groups[chapter]:
            if same_dialogue(item, index.media[primary]):
                aliases.append(token)
                break
        else:
            groups[chapter].append((token, []))
    return {chapter: groups[chapter] for chapter in labels if chapter in groups}


def _route(item, rows, side):
    if item.get("bubble") or item.get("dialogue"):
        return reading(item, rows, side)
    return [
        rows[line] for line in item["lines"] if line in rows and rows[line].get("selected_variant") in (None, side)
    ]


def older_books(index, labels, city, routes, corpus, threads, quests=None):
    groups = _groups(index, labels)
    if not groups:
        return {}, [], []
    context = {v["media"]: v for v in city}
    pages = {}
    records = []
    toc = " · ".join(f"[{labels[c]}](#older-{c})" for c in groups)
    for side, title, alt, other in (("F", "铃", "M", "哲"), ("M", "哲", "F", "铃")):
        pages[side] = [
            f"# 第一季 · 旧版补充对话 · {title}视角",
            "",
            f"[返回目录](README.md) · [切换到{other}视角](older-{alt}.md) · [按任务查找](city-tasks.md)",
            "",
            "原文来自补充目录，按两份演出资源共同指向的章节归组。只在单段内按脚本或气泡时间阅读。"
            "段落之间没有核实播放顺序，也不能据此认定每段都出现在当前主线。",
            "",
            "缩进内容只在对应选项或条件下出现。缺少完整脚本的片段会单独标注。",
            "",
            toc,
            "",
        ]
    for chapter, group in groups.items():
        for body in pages.values():
            body.extend([f'<a id="older-{chapter}"></a>', "", f"## {labels[chapter]}", ""])
        for token, aliases in group:
            item = index.media[token]
            check_speakers(item, corpus)
            kind = item["kind"]
            mode = "bubble" if item.get("bubble") else "dialogue" if item.get("dialogue") else "source"
            anchor = f"older-{token.split(':', 1)[1]}"
            record = dict(
                chapter=chapter,
                media=token,
                kind=kind,
                anchor=anchor,
                mode=mode,
                lines=item["lines"],
                scenes=item["legacy_scenes"],
                routes={},
                registry_only=True,
            )
            if aliases:
                record["aliases"] = aliases
            if token in context:
                record["context_only"] = [s["step"] for s in context[token]["sources"]]
            if mode == "source":
                record["gap"] = item.get("dialogue_gap", "missing_timing")
            for side, body in pages.items():
                seq = _route(item, routes[side], side)
                record["routes"][side] = [r["line_id"] for r in seq]
                if mode == "bubble":
                    record.setdefault("timing", {})[side] = [r["_bubble"] for r in seq]
                cast = list(dict.fromkeys(r["speaker"] for r in seq if r.get("speaker")))
                label = "、".join(cast[:5]) or _LABELS[kind]
                body.extend([f'<a id="{anchor}"></a>', "", f"### {label}　`{token.split(':', 1)[1]}`", ""])
                if token in context:
                    body.extend(
                        [f"本段在[主城对白补读]({_link(chapter, side, token)})中展示，具体触发步骤待核查。", ""]
                    )
                    continue
                if mode == "source":
                    note = _GAPS.get(record["gap"], "脚本路径不完整")
                    body.extend([f"*{note}。下列内容仅按原文目录列举。*", ""])
                if seq:
                    body.extend(
                        line.replace("{NICKNAME}", "（绳网昵称）")
                        for line in line_text(seq, side=side, threads=threads, quests=quests)
                    )
                else:
                    body.extend(["*此视角暂无可核实的原文。*", ""])
            if {k for seq in record["routes"].values() for k in seq} != set(item["lines"]):
                raise ValueError(f"补充原文未被视角覆盖 {token}")
            records.append(record)
    counts = Counter(r["mode"] for r in records)
    unique = len({k for r in records for k in r["lines"]})
    samples = [
        "## 旧版补充对话",
        "",
        "[铃视角](older-F.md) · [哲视角](older-M.md) · [脚本与原文对照](older.jsonl)",
        "",
        f"补充目录中另有 {unique:,} 行可关联演出配置。合并完全相同的脚本后，"
        f"{counts['dialogue']} 段可按对话分支阅读，{counts['bubble']} 段可按气泡时间阅读，{counts['source']} 段保留原文目录顺序。"
        "其中部分也会在主城线索中出现，不计入九组主线的原文统计。",
        "",
    ]
    return {f"older-{side}.md": "\n".join(body) for side, body in pages.items()}, records, samples
