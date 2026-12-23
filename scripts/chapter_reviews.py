"""Build chapter reviews in the same output transaction as the reading copy."""

from __future__ import annotations

from zzz_story.playback.branch_access import shared_text_keys

from . import (
    chapter00_review,
    chapter01_review,
    chapter02_review,
    chapter025_review,
    chapter03_review,
    chapter040_review,
    chapter050_review,
    chapter060_review,
)
from .city_review import action_index, chapter_records
from .partner_review import partner_review_records
from .review_notes import attach_notes, prior_notes
from .review_reuse import attach_reuse
from .review_view import link_comparisons, review_page
from .season_reading import chapter_reading

CHAPTERS = {
    "Chapter00": ("序章", None, chapter00_review),
    "Chapter01": ("第一章", None, chapter01_review),
    "Chapter02": ("第二章", None, chapter02_review),
    "Chapter025": ("第二章间章", None, chapter025_review),
    "Chapter03": ("第三章", 100303000, chapter03_review),
    "Chapter040": ("第四章", None, chapter040_review),
    "Chapter050": ("第五章", None, chapter050_review),
    "Chapter060": ("第一季尾音上", None, chapter060_review),
}


def chapter_reviews(
    version,
    index,
    tasks,
    city,
    locations,
    corpus,
    routes,
    actions,
    gates,
    entries,
    documents,
    *,
    names,
    threads,
    levels,
    tips,
    narrative,
    prior=None,
    search=None,
):
    data, links = {}, []
    if version != "3.4.0":
        return data, links
    effects = action_index(actions)
    shared = shared_text_keys(index)
    for chapter, (title, parent, notes) in CHAPTERS.items():
        rows = chapter_records(chapter, tasks, city, locations, effects, parent=parent)
        if not rows:
            continue
        main = {r["step"]: r for r in rows if r["record_type"] == "task"}
        scenes = len(rows) - len(main)
        for gate in gates:
            if gate["step"] in main:
                main[gate["step"]].setdefault("progress", []).append(gate)
        for entry in entries:
            if (
                entry["chapter"] == chapter
                and entry["kind"] == "Unknown"
                and entry.get("replay_gate") in main
            ):
                main[entry["replay_gate"]].setdefault("unresolved_entries", []).append(
                    dict(
                        episode=entry["episode"],
                        episode_name=entry["episode_name"],
                        position=entry["position"],
                        archive_id=entry["entry"].get("archive_id"),
                    )
                )
        if chapter == "Chapter025":
            rows.extend(partner_review_records(version, tasks, locations))
        checked = (prior or {}).get(chapter, ())
        existing = {r["media"]: r for r in rows if r["record_type"] == "scene"}
        for check in checked:
            if check.get("media") in existing:
                existing[check["media"]]["observation"] = check
            if "message" in check and check["step"] in main:
                main[check["step"]]["message_review"] = check["message"]
        combined = (*notes.NOTES, *prior_notes(checked, existing))
        attach_notes(
            combined, notes.DIGEST, rows, locations, index, corpus, routes, effects
        )
        attach_reuse(rows, index, locations, routes)
        link_comparisons(documents, chapter, rows)
        links.extend(
            chapter_reading(
                chapter,
                title,
                notes,
                rows,
                tasks,
                documents,
                data,
                index=index,
                routes=routes,
                names=names,
                threads=threads,
                entries=entries,
                levels=levels,
                tips=tips,
                narrative=narrative,
                effects=effects,
                search=search,
            )
        )
        key = chapter + "-review"
        # The three early walkthroughs already have their own public files.
        index_key = chapter + "-task-review" if chapter in (prior or {}) else key
        data[index_key] = rows
        documents[key + ".md"] = review_page(title, rows, shared=shared)
        counts = [f"{len(main)} 步任务", f"{scenes} 段现场对白"]
        if extra := sum(
            len(c["scenes"]) for r in main.values() for c in r.get("comparisons", ())
        ):
            counts.append(f"{extra} 段待定位原文对读")
        if calls := sum(len(r["direct_calls"]) for r in main.values()):
            counts.append(f"{calls} 次脚本调用")
        if any(r.get("route") == "anby_visit" for r in rows):
            counts.append("安比跨章路线另列")
        links.extend(
            [
                f"[{title} · 主城任务与对白核对]({key}.md) · [结构化索引]({index_key}.jsonl)　"
                + "、".join(counts)
                + "。",
                "",
            ]
        )
    return data, links
