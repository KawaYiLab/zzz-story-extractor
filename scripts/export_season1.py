"""Export the two season-one readings and their independent evidence from a single verified package."""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter, defaultdict
from dataclasses import replace
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts.branch_history import CURRENT, history_records  # noqa: E402
from scripts.branch_meeting import comparison_index, projection  # noqa: E402
from scripts.branch_messages import branch_messages  # noqa: E402
from scripts.branch_rescue_catalog import CONTEXT_IDS  # noqa: E402
from scripts.branch_rescue_catalog import projection as rescue_projection
from scripts.branch_rescue_messages import GROUPS as RESCUE_MESSAGES  # noqa: E402
from scripts.cat_review import cat_review  # noqa: E402
from scripts.chapter1_review import chapter_review  # noqa: E402
from scripts.chapter_reviews import chapter_reviews  # noqa: E402
from scripts.city_choices import attach_comparisons, choice_page, dialogue_locations  # noqa: E402
from scripts.epilogue_review import epilogue_review  # noqa: E402
from scripts.history_page import guide_reading, history_jsonl, history_page  # noqa: E402
from scripts.older_reading import older_books  # noqa: E402
from scripts.partner_review import partner_review  # noqa: E402
from scripts.prologue_review import (  # noqa: E402
    early_review,
    early_review_records,
    review_page,
    review_records,
)
from scripts.reading_branches import (  # noqa: E402
    attach_branch_index,
    branch_reading,
    render_branches,
)
from scripts.reading_plan import CHAPTER_GROUPS as CHAPTERS  # noqa: E402
from scripts.reading_report import build_report  # noqa: E402
from scripts.repair_display_names import matches_version, without_ui_name  # noqa: E402
from scripts.script_review import script_review  # noqa: E402
from scripts.search_reading import search_documents  # noqa: E402
from scripts.visitor_review import visit_review  # noqa: E402
from zzz_story.playback import season_progress  # noqa: E402
from zzz_story.playback.ambient import tip_routes  # noqa: E402
from zzz_story.playback.archive import entry_kind  # noqa: E402
from zzz_story.playback.city_effects import effect_counts, effect_rows  # noqa: E402
from zzz_story.playback.city_goals import attach_goals  # noqa: E402
from zzz_story.playback.city_journey import attach_journey  # noqa: E402
from zzz_story.playback.city_letters import read_letters  # noqa: E402
from zzz_story.playback.city_tasks import (  # noqa: E402
    target_scene_page,
    task_page,
    task_rows,
    trigger_edges,
    unresolved_target_page,
)
from zzz_story.playback.city_view import city_groups  # noqa: E402
from zzz_story.playback.epilogue_book import sequence_page, sequence_rows  # noqa: E402
from zzz_story.playback.epilogue_reading import line_locations, reading_rows, remainder  # noqa: E402
from zzz_story.playback.epilogue_route import verify_epilogue  # noqa: E402
from zzz_story.playback.epilogue_sequence import verify_sequence  # noqa: E402
from zzz_story.playback.legacy_order import old_report  # noqa: E402
from zzz_story.playback.level_dialogue import interaction_chat, task_dialogue  # noqa: E402
from zzz_story.playback.loading import loading_counts, loading_rows  # noqa: E402
from zzz_story.playback.message_threads import MESSAGES, read_threads  # noqa: E402
from zzz_story.playback.plan import chapter_plan, events, gate  # noqa: E402
from zzz_story.playback.preview import View  # noqa: E402
from zzz_story.playback.reading_links import (  # noqa: E402
    chapter_book,
    city_windows,
    cross_chapter,
    highlights,
    scene_comparisons,
)
from zzz_story.playback.rescue_excerpts import check_excerpts  # noqa: E402
from zzz_story.playback.rescue_gal import check_rescue_dialogues  # noqa: E402
from zzz_story.playback.review import dialogue_review, gaps_report, unplaced  # noqa: E402
from zzz_story.playback.script_notes import note_ids  # noqa: E402
from zzz_story.playback.specials import special_book, special_rows, specials  # noqa: E402
from zzz_story.playback.storage import ALL_FILES, read_playback  # noqa: E402
from zzz_story.playback.unplaced import fragments, unplaced_reading  # noqa: E402
from zzz_story.playback.visit_chats import visit_chats  # noqa: E402
from zzz_story.playback.voice import reading  # noqa: E402
from zzz_story.reader import CorpusReader  # noqa: E402
from zzz_story.sources.city_objectives import check_objectives  # noqa: E402
from zzz_story.sources.rescue_excerpts import ALL_KEYS as EXCERPT_KEYS  # noqa: E402
from zzz_story.sources.rescue_gal import MISSING, PREFIX  # noqa: E402
from zzz_story.sources.reviewed import BASE_REVISION, PATCH_REVISION  # noqa: E402
from zzz_story.sources.visit_chats import AUDIT as AGENT_AUDIT  # noqa: E402
from zzz_story.story.index import QUEST_INDEX  # noqa: E402
from zzz_story.story.routes import select_route  # noqa: E402


def _index_rows(index, plan, report, routes):
    """A row describes an occurrence in the replay, never a claim about live execution."""
    witnesses = {(w["episode"], w["position"]): w for w in report.get("witnesses", ())}
    pairs = {(p["episode"], p["position"]): p for p in report.get("pairs", ())}
    intervals = {p["episode"]: p for p in report.get("unlock_intervals", ())}
    additions = defaultdict(list)
    for point in report.get("between_entries", ()):
        additions[point["episode"], point["position"]].append(point)
    task_ids = defaultdict(set)
    for track in plan.tracks:
        for key in track:
            for event in events(index, key):
                if event.role != "nearby":
                    for token in event.calls:
                        task_ids[token].add(key)
    for eid in plan.episodes:
        episode = index.episodes[eid]
        for pos, entry in enumerate(episode["entries"]):
            token = entry["media"]
            item = index.media.get(token)
            row = {
                "tape": episode["tape_id"],
                "episode": eid,
                "episode_name": episode["name"],
                "position": pos,
                "entry": entry,
                "kind": entry_kind(index, entry),
            }
            if eid in index.steps and (step := gate(index.steps[eid])):
                row["replay_gate"] = step
            if eid in intervals:
                row["unlock_interval"] = intervals[eid]
            if item:
                row["routes"] = {
                    side: [r["line_id"] for r in reading(item, selected, side)]
                    for side, selected in routes.items()
                }
                if task_ids[token]:
                    row["script_steps"] = sorted(task_ids[token])
            if (eid, pos) in witnesses:
                row["battle_link"] = witnesses[eid, pos]
            if (eid, pos) in pairs:
                row["order_to_next"] = pairs[eid, pos]
            if (eid, pos) in additions:
                row["between"] = additions[eid, pos]
            yield row


def _city_rows(index, plan, routes):
    links, aliases = city_groups(index, plan.keys(index))
    for token, matches in links.items():
        sources = []
        for key, actions in matches:
            source = {"step": key, "actions": actions}
            if objective := index.legacy.get(f"objective:{key}"):
                source["objective"] = objective
            sources.append(source)
        item = index.media[token]
        yield {
            "media": token,
            "context_only": True,
            **({"aliases": aliases[token]} if aliases.get(token) else {}),
            "sources": sources,
            "routes": {
                side: [r["line_id"] for r in reading(item, selected, side)] for side, selected in routes.items()
            },
        }


def _battle_rows(index, plan, corpus, routes):
    for cue in task_dialogue(index, plan.keys(index)):
        item = index.media[cue["media"]]
        ids = {s: [r["line_id"] for r in reading(item, rows, s)] for s, rows in routes.items()}
        if set(ids["F"] + ids["M"]) != set(item["lines"]):
            raise ValueError(f"行进对白缺少原文 {cue['media']}")
        record = {**cue, "routes": ids}
        if ids == tip_routes(item, corpus):
            record["positions"] = item["tip_positions"]
        yield record


def _statistics(rows: list[dict]) -> Counter:
    clips = [r for r in rows if r["entry"]["media"]]
    positions = {(r["episode"], r["position"]) for r in clips}
    return Counter(
        tapes=len({r["tape"] for r in rows}),
        episodes=len({r["episode"] for r in rows}),
        media=len(clips),
        battles=sum(r["kind"] == "Battle" for r in rows),
        unknown=sum(r["kind"] == "Unknown" for r in rows),
        linked=sum(bool(r.get("battle_link") or r.get("script_steps")) for r in clips),
        with_text=sum(any(r["routes"].values()) for r in clips),
        pairs=sum((e, n + 1) in positions for e, n in positions),
        ordered=sum(r.get("order_to_next", {}).get("status") == "agrees" for r in clips),
        interludes=sum(len(c["tokens"]) for r in clips for v in r.get("between", ()) for c in v["calls"]),
        interactive_interludes=sum("macro" in c for r in clips for v in r.get("between", ()) for c in v["calls"]),
        replay_triggers=sum(bool(r.get("battle_link", {}).get("level_cue")) for r in clips),
        interlude_triggers=sum(
            len(c["tokens"]) for r in clips for v in r.get("between", ()) for c in v["calls"] if c.get("triggers")
        ),
    )


def _guide(
    version: str,
    chapters: list[tuple],
    dialogue: dict | None = None,
    loading: dict | None = None,
    samples: list[str] | None = None,
    actions: dict | None = None,
) -> str:
    total = sum((s for _, _, s in chapters), Counter())
    result = [
        "# 第一季剧情顺读",
        "",
        f"游戏数据 `{version}`，共 {total['tapes']} 盘录像带、{total['episodes']} 节回放。选铃或哲阅读，缩进表示选项对应的后续。",
        "",
        "正文按录像带分节。能在两段回放之间定位的战斗对白会单独标明，其余任务信息放在章末。缺少字幕时保留动画位置与游戏内简介。",
        "",
        "[按任务查演出](city-tasks.md)　从任务目标跳到主城脚本、场景线索或相关委托。"
        "另有[逐步索引](city-tasks.jsonl)、[任务与演出触发边](city-trigger-edges.jsonl)"
        "、[目标与场景对白对照](target-scene-matches.md)、[主城目标待核查](unresolved-targets.md)"
        "和[顺读覆盖报告](season-reading-report.jsonl)。",
        "",
        *(samples or []),
        "## 按章节阅读",
        "",
        "| 章节 | 顺读原文 | 有原文的演出 | 有来源关联的演出 | 战斗内同序 / 相邻对 | 核查 |",
        "| --- | --- | ---: | ---: | ---: | --- |",
    ]
    for chapter, label, stats in chapters:
        result.append(
            f"| {label} | [铃]({chapter}-F.md) · [哲]({chapter}-M.md) | "
            f"{stats['with_text']} / {stats['media']} | {stats['linked']} / {stats['media']} | "
            f"{stats['ordered']} / {stats['pairs']} | [任务与脚本]({chapter}-evidence.md) · [缺口]({chapter}-gaps.md) |"
        )
    result.extend(
        [
            f"| **合计** | | {total['with_text']} / {total['media']} | {total['linked']} / {total['media']} | "
            f"{total['ordered']} / {total['pairs']} | |",
            "",
            "## 如何理解这些数字",
            "",
            f"- 演出按回放位置计，另有 {total['battles']} 个战斗位置和 {total['unknown']} 个未解析位置，均按原表保留。录像带也会收录其他章节或幕间委托的内容。",
            "- 来源关联包括主城事件、任务完成条件、开场、委托配置、按回放推定的分段和走格子分支。具体依据见核查页。",
            "- 相邻对限同节内连续的两段演出。仅在同一战斗内能独立核对顺序时计入同序数，条件播放仍有可能跳过。",
            f"- 顺读稿另含 {total['interludes']} 次可定位的战斗现场对白。剧情简介和条件说明不计作台词。",
            f"- {total['replay_triggers']} 个回放条目、{total['interlude_triggers']} 次现场对白能核实关卡条件。"
            "提示只说明战斗中播放前要发生什么，不影响录像带重播。",
            "",
            "## 主线原文还有多少没定位",
            "",
            "下表按原始行 ID 去重，合计哲和铃两条路线。按从左到右的顺序归类，一行只计一次。回放还会收录主线文件之外的内容。",
            "",
            "| 章节 | 任务相关 | 另有回放位置 | 另有主城线索 | 另有战斗行进对白 | 另有关卡交互 | 其余待定位 | 待定位读本 |",
            "| --- | ---: | ---: | ---: | ---: | ---: | ---: | --- |",
        ]
    )
    for chapter, label, s in chapters:
        result.append(
            f"| {label} | {s['located']} | {s['replay']} | {s['city']} | {s['battle_lines']} | {s['interactions']} | {s['remaining']} | "
            f"[铃]({chapter}-unplaced-F.md) · [哲]({chapter}-unplaced-M.md) |"
        )
    result.extend(
        [
            f"| **合计** | {total['located']:,} | {total['replay']:,} | {total['city']:,} | {total['battle_lines']:,} | {total['interactions']:,} | {total['remaining']:,} | |",
            "",
            f"- 主线共 {total['total']:,} 行。任务相关包括推进、场景、环境和战斗对白，并不保证玩家一定听到。",
            f"- 主城线索覆盖 {total['chats']} 段对白，列在相关章节的「主城对白补读」中。{total['windows']} 段有唯一的解锁区间，"
            "可从对白跳回任务或查看前后两节回放。解锁区间只用于定位任务进度，具体触发时机仍待核实。",
            f"- {total['field_battles']} 场战斗有 {total['field_calls']} 处行进对白调用，其中 {total['field_after']} 处有必须经过的结束回调。"
            f"另有 {total['field_trigger_only']} 处能确认区域、波次等条件。正文链接到同场战斗的补读段，"
            "实际播放还取决于战斗进度和玩家行动。",
            f"- [关卡交互](level-interactions.jsonl) 共 {total['macro_calls']} 处对白调用，"
            f"其中 {total['macro_manual']} 处在交互脚本内等待玩家操作，另有 {total['outer_manual']} 处由关卡先等待交互。"
            f"{total['macro_after']} 处有前置结束回调，{total['interactive_interludes']} 处已计入上面的现场对白。"
            f"另有 {total['prerequisites']} 段前置对白"
            f"和 {total['followups']} 段后续对白随相应交互展示。"
            "单个交互可能被跳过，同区域内也可以有多条独立路径。",
            f"- 其余待定位原文中，{total['dialogue']:,} 行能按单段脚本展开，{total['ongoing']} 行有组内序号，"
            f"{total['bubble']} 行有气泡时间，{total['source']:,} 行沿用原始目录。段与段之间的顺序尚未核实。",
            "",
        ]
    )
    if dialogue:
        result.extend(
            [
                "## 对话和选项能读到哪里",
                "",
                f"第一季主线目录关联 {dialogue['total']:,} 个对话配置，其中 {dialogue['projected']:,} 个可按铃、哲两条路线展开现有原文，"
                f"{dialogue['unresolved']} 个还不能完整还原。每个配置只计一次，多个配置可能共用一份脚本。",
                "",
                f"在可展开的配置中，{dialogue['repeats']} 个有可重复提问的菜单，{dialogue['open']} 个有选项或跳转的后续待确认。"
                "读到这类位置时会标记返回点或停在已知内容处。可以在各章的缺口页核对。",
                "",
                f"待定位读本中有 {total['shared_parts']} 个入口复用前面列过的原文，{total['placed_parts']} 个入口与本章补读共用原文，{total['context_parts']} 个片段引用其他章节或补充目录。"
                "同一行只在原归属章节计一次。遇到没有配对依据的另一主角原文，会额外标明视角。",
                "",
                f"各章缺口页提供 {total['compare_scenes']} 个场景的原文对照，共有 {total['compare_lines']} 行目录文字与回放正文处于同一场景，"
                "但未找到演出引用。这些文字保留在待定位读本中。",
                "",
            ]
        )
    if loading and loading["media"]:
        result.extend(
            [
                f"另有 {loading['media']} 个对话配置可读到转场提示，共引用 {loading['source_keys']} 个文本键。"
                f"其中能精确关联 {loading['linked_lines']} 行主线原文。按视角和脚本位置分别记录，"
                "仅在经过对应节点时显示，不计入新增对白或已定位任务。",
                "",
            ]
        )
    if actions and actions["media"]:
        result.extend(
            [
                f"[对白内的操作](city-actions.jsonl) 来自 {actions['media']} 段对话，按两位主角分别列出可达的界面、任务追踪与选择结果。"
                f"可核对 {actions['posts']} 篇绳网帖子、{actions.get('items', 0)} 份附件和 {actions['games']} 个小游戏。"
                "对白中写入的选择结果，不能单独证明下一步任务已经开始。",
                "",
            ]
        )
    result.extend(
        [
            "## 核查索引",
            "",
            "[回放位置](entries.jsonl) · [主城线索](city.jsonl) · [战斗行进对白](level-dialogue.jsonl) · [待定位片段](unplaced.jsonl) · [转场提示](transitions.jsonl)",
            "",
            "索引记录两条视角的原文行 ID。回放位置从 0 开始。解锁区间只表示任务进度，选项与跳转以包内演出脚本为准。",
        ]
    )
    return "\n".join(result)


def _review_chapter(index, group, label, story, plan, threads, extra, entries, quests, *, locations=None):
    chapter = group[0]
    reports, pending, original, stats = [], set(), [], Counter()
    placed = set()
    for spelling in group:
        if not (rows := story[spelling]):
            continue
        actual = plan if spelling == chapter else chapter_plan(index, spelling)
        positions = unplaced(index, actual, rows)
        stats.update(
            total=len(rows),
            located=len(rows) - len(positions.missing),
            replay=len(positions.replay),
            city=len(positions.city),
            battle_lines=len(positions.ongoing),
            interactions=len(positions.interactions),
            remaining=len(positions.remaining),
        )
        pending.update(positions.remaining)
        placed.update(positions.city)
        placed.update(positions.interactions)
        original.extend(rows)
        body = gaps_report(
            index,
            actual,
            rows,
            None,
            False,
            locations=positions,
            include_events=spelling == chapter
            or (actual.episodes, actual.tracks, actual.independent)
            != (plan.episodes, plan.tracks, plan.independent),
        )
        reports.append(f"原文目录 `{spelling}`\n\n" + body)
    pages, records, modes = unplaced_reading(
        index,
        chapter,
        label,
        fragments(index, original, pending, extra, chapters={c for g in CHAPTERS for c in g}, placed=placed),
        threads,
        quests=quests,
        locations=locations,
    )
    comparisons, amounts = scene_comparisons(index, chapter, entries, records, original)
    if comparisons:
        reports.insert(0, "\n".join(comparisons))
    pages[f"{chapter}-gaps.md"] = "[返回目录](README.md)\n\n" + "\n\n---\n\n".join(reports)
    stats.update(amounts)
    stats.update(modes)
    if stats["remaining"] != sum(stats[k] for k in ("dialogue", "ongoing", "bubble", "source")) or stats[
        "total"
    ] != sum(stats[k] for k in ("located", "replay", "city", "battle_lines", "interactions", "remaining")):
        raise ValueError(f"主线原文分类有重复或遗漏 {chapter}")
    return pages, records, stats


def _history_inputs(manifest):
    """Only the optional historical comparisons depend on the reviewed input revision."""
    if manifest.get("source_version") != CURRENT:
        return False, {}, {}
    revision = manifest["playback"]["diagnostics"]["data"]["revision"]
    if revision not in (BASE_REVISION, PATCH_REVISION):
        if not isinstance(revision, str) or not revision.isdecimal():
            raise ValueError("缺少有效的客户端数据修订号")
        return False, {}, {}
    return True, projection(manifest), rescue_projection(manifest)


def export(source: Path, output: Path, *, mcp: bool = False) -> None:
    if (
        output.resolve() == source.resolve()
        or source.is_dir()
        and output.resolve().is_relative_to(source.resolve())
    ):
        raise ValueError("请将顺读稿输出到输入目录之外")
    if output.exists() and any(output.iterdir()):
        raise ValueError("请指定新的或空的顺读稿目录，避免覆盖原稿")
    files = ("story.jsonl", "supplement.jsonl", "extra.jsonl")
    quests = "lore/" + QUEST_INDEX
    reader = CorpusReader(source, quests, MESSAGES, AGENT_AUDIT, *files, *("lore/" + p for p in ALL_FILES.values()))
    summary = reader.manifest.get("playback", {})
    index = read_playback(reader.rows, summary, input_files=reader.manifest.get("files", {}))
    if not index.legacy:
        raise ValueError("需要含旧版委托配置的播放索引")
    for key, path in ALL_FILES.items():
        if reader.digest("lore/" + path) != summary["sha256"][key]:
            raise ValueError(f"播放文件哈希不符 {key}")
    quest_rows = {r["id"]: r for r in reader.rows(quests)}
    letters = read_letters(reader, index.steps, quest_rows)
    threads = read_threads(reader, index.media.values())
    selected = {c for group in CHAPTERS for c in group}
    need = {k for item in index.media.values() for k in item["lines"]}
    need.update(k for item in index.media.values() for k in note_ids(item))
    reviewed, comparison, rescue = _history_inputs(reader.manifest)
    contexts = {}
    gal = []
    excerpts = []
    old_names = matches_version(reader.manifest)
    meeting_ids = {k for item in comparison.values() for k in item["lines"]}
    meeting = {}
    unbound = []
    story = defaultdict(list)
    corpus = {}
    for file in files:
        for row in reader.rows(file):
            if old_names and row.get("speaker") == "名称":
                row = without_ui_name(row)
            if rescue and row["line_id"] in CONTEXT_IDS:
                if file != "extra.jsonl" or row["line_id"] in contexts:
                    raise ValueError("搜救主城对照原文来源变化或重复")
                contexts[row["line_id"]] = row
            if row["source_key"] in EXCERPT_KEYS:
                if file != "extra.jsonl":
                    raise ValueError("搜救片段已由其他语料收录")
                excerpts.append(row)
            if row["source_key"].startswith(PREFIX) or row["source_key"] == MISSING:
                if file != "extra.jsonl":
                    raise ValueError("搜救对白已由其他语料收录")
                gal.append(row)
            if row["line_id"] in meeting_ids:
                if file != "extra.jsonl" or row["line_id"] in meeting:
                    raise ValueError("临街出口对照原文来源变化或重复")
                meeting[row["line_id"]] = row
            if file == "story.jsonl" and row["chapter"] in selected:
                story[row["chapter"]].append(row)
            if row["line_id"] in need:
                corpus[row["line_id"]] = row
            elif file == "extra.jsonl" and row.get("chapter", "").startswith("companion.Special"):
                unbound.append(row)
    if need != corpus.keys():
        raise ValueError("演出原文不完整")
    check_rescue_dialogues(index, gal)
    check_excerpts(index, excerpts)
    check_objectives(index)
    verify_epilogue(index, corpus)
    sequence_evidence = verify_sequence(index, corpus)
    routes = {side: {r["line_id"]: r for r in select_route(list(corpus.values()), side)} for side in ("F", "M")}
    route_rows = list(sequence_rows(index, routes, sequence_evidence))
    places = line_locations(route_rows)
    entries, city, pending, stats, documents = [], [], [], [], {}
    field_rows = []
    tasks = []
    overview = View(index, quest_rows, None, False, False, None, letters=letters)
    interactions = []
    visited = set()
    prologue = set()
    plans = {group[0]: chapter_plan(index, group[0]) for group in CHAPTERS}
    books = specials(index, {k: plan.keys(index) for k, plan in plans.items()})
    reports = {k: old_report(index, plan, plan.keys(index))["legacy"] for k, plan in plans.items()}
    cross = cross_chapter(index, plans, reports)
    order = []
    for chapter in plans:
        order.append(chapter)
        order.extend(book.chapter for book in books if book.before == chapter)
    for group in CHAPTERS:
        chapter = group[0]
        if not story[chapter]:
            raise ValueError(f"未找到章节 {chapter}")
        plan = plans[chapter]
        if chapter == "Chapter00":
            prologue = set(plan.keys(index))
        if not plan.episodes or visited.intersection(plan.episodes):
            raise ValueError(f"回放缺失或跨章重复 {chapter}")
        visited.update(plan.episodes)
        report = reports[chapter]
        if report != summary["chapters"][chapter]["legacy"]:
            raise ValueError(f"播放报告与实际路径不一致 {chapter}")
        label = story[chapter][0]["chapter_label"]
        part = list(_index_rows(index, plan, report, routes))
        entries.extend({"chapter": chapter, **row} for row in part)
        pages, records, totals = _review_chapter(
            index, group, label, story, plan, threads, corpus, part, quest_rows,
            locations=places if chapter == "Chapter070" else None,
        )
        documents.update(pages)
        pending.extend(records)
        chats = list(_city_rows(index, plan, routes))
        windows = city_windows(chats, report["unlock_intervals"])
        for chat in chats:
            if window := windows.get(chat["media"]):
                chat["progress_window"] = window
        city.extend({"chapter": chapter, **row} for row in chats)
        tasks.extend(task_rows(overview, chapter, plan, chats, routes))
        totals.update(_statistics(part))
        totals["chats"] = len(chats)
        totals["windows"] = len(windows)
        cues = list(_battle_rows(index, plan, corpus, routes))
        ambient = [r for r in cues if "macro" not in r and not interaction_chat(r)]
        events = [r for r in cues if "macro" in r]
        interactions.extend({"chapter": chapter, **r} for r in cues if "macro" in r or interaction_chat(r))
        totals["prerequisites"] = sum(bool(r.get("prerequisite")) for r in cues)
        totals["followups"] = sum(bool(r.get("followup")) for r in cues)
        totals["macro_calls"] = len(events)
        totals["macro_manual"] = sum(r["macro"]["requires_interaction"] for r in events)
        totals["outer_manual"] = sum(
            not r["macro"]["requires_interaction"] and any(t["kind"] == "LDAddInteract" for t in r["triggers"])
            for r in events
        )
        totals["macro_after"] = sum(bool(r["after"]) for r in events)
        field_rows.extend({"chapter": chapter, **v} for v in ambient)
        totals["field_battles"] = len({v["event"] for v in ambient})
        totals["field_calls"] = len(ambient)
        totals["field_after"] = sum(bool(v["after"]) for v in ambient)
        totals["field_trigger_only"] = sum(not v["after"] and bool(v.get("triggers")) for v in ambient)
        stats.append((chapter, label, totals))
        for side, rows in routes.items():
            draft = View(index, quest_rows, side, False, False, rows, threads=threads, letters=letters)
            draft.cross_chapter = {
                key: f"{ch}-{side}.md#{anchor}" for key, (ch, anchor) in cross.get(chapter, {}).items()
            }
            documents[f"{chapter}-{side}.md"] = chapter_book(draft, plan, story[chapter], chapter, order, chats)
        detail = View(index, quest_rows, "F", True, True, None)
        documents[f"{chapter}-evidence.md"] = "\n".join(detail.chapter(plan, story[chapter]))
    tips = list(loading_rows(index, selected))
    labels = {c: label for c, label, _ in stats}
    special_entries, special_tasks, special_city = [], [], []
    for book in books:
        if visited.intersection(book.plan.episodes):
            raise ValueError("独家视界与主线回放重复")
        visited.update(book.plan.episodes)
        chapter = book.chapter
        labels[chapter] = f"独家视界 · {book.name}"
        report = old_report(index, book.plan, book.plan.keys(index)).get("legacy", {})
        chats = list(_city_rows(index, book.plan, routes))
        windows = city_windows(chats, report.get("unlock_intervals", []))
        for chat in chats:
            if window := windows.get(chat["media"]):
                chat["progress_window"] = window
        catalog = list(special_rows(index, book, chats, routes))
        special_city.extend(catalog)
        special_tasks.extend(task_rows(overview, chapter, book.plan, chats, routes))
        special_entries.extend({"chapter": chapter, **r} for r in _index_rows(index, book.plan, report, routes))
        for side, rows in routes.items():
            draft = View(index, quest_rows, side, False, False, rows, threads=threads, letters=letters)
            links = season_progress.nav(order, chapter, side)
            documents[f"{chapter}-{side}.md"] = special_book(draft, book, links, chats=chats, catalog=catalog)
    all_steps = sorted([*tasks, *special_tasks], key=lambda row: order.index(row["chapter"]))
    attach_journey(index, all_steps, quest_rows)
    older_pages, older, more = older_books(index, labels, city, routes, corpus, threads, quest_rows)
    documents.update(older_pages)
    locations = dialogue_locations(city, pending, older)
    scope = {name: set(plans[group[0]].keys(index)) for group in CHAPTERS for name in group}
    attach_comparisons(index, tasks, scope, locations)
    attach_goals(index, quest_rows, all_steps)
    gates = season_progress.progress(all_steps)
    documents["progress.md"] = season_progress.page(
        order, labels, all_steps, gates, books, roster=season_progress.inventory(index, all_steps)
    )
    actions = list(effect_rows(index, selected, routes, quest_rows))
    samples = highlights(entries, pending, city, tips, field_rows, threads, interactions, tasks)
    first_pages, first_review = chapter_review(reader, index, tasks, locations, routes, actions, quest_rows)
    if first_review:
        documents.update(first_pages)
        samples[:0] = [
            "**第一章 · 疑云暗涌**　[铃](Chapter01-review-F.md) · [哲](Chapter01-review-M.md) · "
            "[逐步对照](Chapter01-review.jsonl)　沿送咖啡、体验 VR、拿到测试机和猫又来信的流程试读。"
            "对白与任务的对应由人工核对。",
            "",
        ]
    readings = []
    search = {} if mcp else None
    if route_rows:
        missing = remainder(story["Chapter070"], pending, places) if sequence_evidence else ()
        for side in ("F", "M"):
            reader_view = View(index, quest_rows, side, False, True, routes[side], threads=threads, story_reading=True)
            documents[f"Chapter070-route-{side}.md"] = sequence_page(
                reader_view, route_rows, book=True, remainder=missing
            )
            if sequence_evidence:
                readings.extend(reading_rows(reader_view, route_rows))
        machine = " · [双视角分段原文](Chapter070-reading.jsonl)" if readings else ""
        intro = ("从沙发小憩一路读到港口行动和仪玄来访，穿插任务、回忆与战斗。"
                 if sequence_evidence else "按任务对照主城交互和相邻回放。")
        samples[:0] = [
            "**第一季尾音下顺读**　[铃](Chapter070-route-F.md) · [哲](Chapter070-route-M.md) · "
            f"[逐段依据](Chapter070-route.jsonl){machine}　{intro}", "",
        ]
    ending, ending_rows = epilogue_review(
        reader.manifest["source_version"], index, tasks, locations, routes, actions, entries
    )
    if ending_rows:
        documents.update(ending)
        samples.extend(
            [
                "**第一季尾声 · 将眼泪与过往一同埋葬 下**　[铃](Chapter070-review-F.md) · [哲](Chapter070-review-M.md) · "
                "[逐步对照](Chapter070-review.jsonl)　从寻找黑色小鸟读到回家休息。拍错照片与暂缓出发分别标出，任务和对白由人工核对。",
                "",
            ]
        )
    visitor_rows = []
    if ending_rows:
        visitors, visitor_rows = visit_review(
            reader.manifest["source_version"], index, tasks, locations, routes, actions
        )
        if visitor_rows:
            documents.update(visitors)
            for side in ("F", "M"):
                key = f"Chapter070-review-{side}.md"
                documents[key] += f"\n接下来　[悠然插曲 · 游方闲客](Chapter070-visit-{side}.md)\n"
            samples.extend(
                [
                    "**悠然插曲 · 游方闲客**　[铃](Chapter070-visit-F.md) · [哲](Chapter070-visit-M.md) · "
                    "[逐步对照](Chapter070-visit.jsonl)　从仪玄来访读到帮奇奇修好网络、前往文玩店与回家。",
                    "",
                ]
            )
    samples.extend(more)
    checked = early_review(reader.manifest["source_version"], index, locations, corpus, scope)
    chapter02_review_rows = early_review_records(
        reader.manifest["source_version"], index, locations, corpus, scope, "Chapter02", city
    )
    if chapter02_review_rows:
        samples[:0] = [
            "[第二章主城人工对照](Chapter02-review.jsonl)　四段对白按任务目标和公开流程核对，触发关系仍单独标注。",
            "",
        ]
    visit = partner_review(reader.manifest["source_version"], tasks, locations, documents)
    prologue_review_rows = review_records(
        reader.manifest["source_version"], index, city, pending, corpus, prologue
    )
    recording_review = early_review_records(
        reader.manifest["source_version"], index, locations, corpus, scope, "Chapter01", city
    )
    cat_notes = []
    cat = cat_review(reader, index, locations, routes, quest_rows, observations=cat_notes)
    review_data, review_links = chapter_reviews(
        reader.manifest["source_version"], index, tasks, city, locations, corpus, routes,
        actions, gates, entries, documents,
        names=quest_rows, threads=threads, tips=tips,
        search=search,
        prior={
            "Chapter00": [*prologue_review_rows, *cat_notes],
            "Chapter01": [*recording_review, *first_review],
            "Chapter02": chapter02_review_rows,
        },
        levels=(("level-dialogue.jsonl", field_rows), ("level-interactions.jsonl", interactions)),
        narrative={r["line_id"]: r for group in story.values() for r in group},
    )
    samples[:0] = review_links
    chapters = {ch: review_data.get(ch + "-route", []) for ch in plans}
    chapters["Chapter070"] = route_rows
    branch_views = {
        side: View(index, quest_rows, side, False, True, routes[side], threads=threads, story_reading=True)
        for side in ("F", "M")
    }
    messages = branch_messages(reader, additional=RESCUE_MESSAGES if rescue else ()) if reviewed else {}
    branches = branch_reading(
        index,
        tasks,
        routes,
        branch_views,
        chapters,
        [*field_rows, *interactions],
        archived={r["episode"] for r in entries},
        messages=messages,
        reviews=review_data.get("Chapter025-review", ()),
    )
    chats = visit_chats(reader, index) if reviewed else None
    for view in branch_views.values():
        view.letters = letters
        view.visit_chats = chats
    # Keep comparisons out of discovery, chapter statistics and the call graph.
    if meeting_ids != meeting.keys():
        raise ValueError("临街出口对照原文不完整")
    history_index = comparison_index(index, comparison, meeting)
    history_routes = {
        side: {**selected_rows, **{r["line_id"]: r for r in select_route(list(meeting.values()), side)}}
        for side, selected_rows in routes.items()
    }
    history = history_records(
        reader.manifest["source_version"], history_index, quest_rows, branches,
        {row["step"]: row for row in tasks}, routes=history_routes, chapters=chapters,
        locations=locations, messages=messages,
        chats=chats, rescue=(rescue, contexts),
    ) if reviewed else []
    render_branches(branches, tasks, branch_views, labels, documents)
    attach_branch_index(tasks, branches, review_data)
    if branches and not reviewed:
        samples.extend(["本次数据修订尚未核对旧版任务与演出，已省略历史对照和相关引导。", ""])
    if history:
        if visit and chats:
            visit.extend([
                "**玩具店旁的对话**　[铃](season-history-F.md#history-4025207) · "
                "[哲](season-history-M.md#history-4025207)　对照安比聊汉堡、询问店铺收支和说起赤字的分支。", "",
            ])
        phone = next((b["outpost_alternative"] for b in branches if "outpost_alternative" in b), None)
        for side, view in branch_views.items():
            history_view = replace(view, index=history_index, lines=history_routes[side])
            documents[f"season-history-{side}.md"] = history_page(history, labels, history_view, phone=phone)
        documents["season-history.jsonl"] = history_jsonl(history)
        documents["season-guides.md"] = guide_reading(history)
        samples.extend([
            "**旧版任务和演出顺序**　[铃](season-history-F.md) · [哲](season-history-M.md) · "
            "[对话之间的界面操作](season-guides.md) · [逐版本依据](season-history.jsonl)　核对任务前置、转场选择与对白顺序。", "",
        ])
    trigger_rows = trigger_edges(all_steps)
    documents["target-scene-matches.md"] = target_scene_page(all_steps, trigger_rows, labels)
    documents["unresolved-targets.md"] = unresolved_target_page(
        all_steps, trigger_rows, labels, order=index.diagnostics.get("epilogue_route", {}).get("steps", ())
    )
    documents["city-tasks.md"] = task_page(all_steps, labels)
    if branches:
        samples.extend([
            "**正文外的任务路线**　[铃](season-branches-F.md) · [哲](season-branches-M.md) · "
            f"[分支依据](season-branches.jsonl)　共 {len(branches)} 组、{sum(len(r['steps']) for r in branches)} 步。"
            "按组内任务关系补读，分叉与汇合另列。",
            "",
        ])
    if page := choice_page(index, tasks, locations, actions, labels, routes, [*checked, *visit]):
        documents["city-choices.md"] = page
        sections = [
            f"[{label}](city-choices.md#{anchor})"
            for label, anchor in (
                ("对话里的演出", "chat-timelines"),
                ("按委托查追踪对话", "quest-tracking"),
                ("修复邦布的相关对话", "repairs"),
                ("出发前与会合后", "departures"),
                ("安比的困扰", "anby-visit"),
            )
            if f'id="{anchor}"' in page
        ]
        samples[:0] = [
            " · ".join(["[对话选项与转场](city-choices.md)", *sections]),
            "",
        ]
    samples[:0] = ["[章节衔接与开启条件](progress.md) · [条件记录](progress.jsonl)", ""]
    if any("tutorial" in row for row in all_steps):
        samples[:0] = ["[任务里的界面引导](city-tasks.md#tutorials)　按完成条件区分同名任务。", ""]
    if any(row.get("guide_gates") for row in all_steps):
        samples[:0] = ["[只检查任务状态的界面引导](city-tasks.md#available-guides)　这些提示不一定出现。", ""]
    if any(row.get("related_goals") for row in all_steps):
        samples[:0] = [
            "[共用文字的任务](city-tasks.md#shared-goals)　核对相似目标前后的任务，区分重复与断点。",
            "",
        ]
    if any(flow["calls"] for row in all_steps for flow in row["city_scripts"]):
        samples[:0] = ["[有脚本调用的主城任务](city-tasks.md#direct-calls)　按任务查到达、交谈和等待条件。", ""]
    if books:
        samples.extend(
            [
                "## 穿插在主线之间的独家视界",
                "",
                f"共 {sum(len(b.plan.episodes) for b in books)} 节回放。下方九组主线的统计没有计入这些独家视界。",
                "",
            ]
        )
        for b in books:
            link = f"- {labels[b.before]}之后 · 《{b.name}》　[铃]({b.chapter}-F.md) · [哲]({b.chapter}-M.md)"
            if count := sum(v["chapter"] == b.chapter for v in special_city):
                link += (
                    f"　补读 {count} 段　[铃]({b.chapter}-F.md#special-city) · [哲]({b.chapter}-M.md#special-city)"
                )
            samples.extend([link, ""])
        samples.extend(
            ["[独家视界回放记录](special-entries.jsonl) · [独家视界与过渡任务](special-tasks.jsonl)", ""]
        )
        if special_city:
            linked = sum(bool(v["sources"]) for v in special_city)
            compared = sum("comparison" in v for v in special_city)
            unique = {key for row in special_city for route in row["routes"].values() for key in route}
            samples.extend(
                [
                    f"[独家视界补读索引](special-city.jsonl) 共收录 {len(special_city)} 段对白和气泡，"
                    f"两条路线合计 {len(unique):,} 行原文，已去重。{linked} 段有任务场景线索，具体触发时机仍待核实。",
                    "",
                ]
            )
            if compared:
                samples.extend(
                    [f"另有 {compared} 段可按交谈目标、出发选项或过夜演出对照任务，未计作实际调用。", ""]
                )
    if page := review_page(reader.manifest["source_version"], index, city, pending, corpus, prologue, cat=cat):
        documents["prologue-review.md"] = page
        samples.extend(
            [
                "## 人工核对",
                "",
                "[序章主城交互对照](prologue-review.md) · [结构化索引](prologue-review.jsonl)　"
                "按公开流程核对首次交谈、可选交谈与委托后的反馈。"
                + ("　[街角的小黑](prologue-review.md#cat-photo)" if cat else ""),
                "",
            ]
        )
    page, script_notes = script_review(index, corpus, unbound)
    if page:
        documents["script-notes.md"] = page
        samples.extend(["[脚本缺口、异稿与未定位原文](script-notes.md) · [核对索引](script-notes.jsonl)", ""])
    reading_report = build_report(
        reader.manifest["source_version"], review_data, entries,
        epilogue_routes=route_rows, epilogue_reading=readings, branches=branches,
    )
    totals = reading_report["totals"]
    if totals["available_chapters"]:
        samples[:0] = [
            "## 按剧情顺读", "",
            f"双视角顺读包含 {totals['route_sections']} 节、每个视角 {totals['scenes']} 个片段。"
            f"每个视角有 {totals['level_interval_per_route']} 段关卡对白有前后两端依据，"
            f"另有 {totals['level_one_sided_per_route']} 段只确认了一个方向，均折叠显示。"
            "顺读综合了脚本、回放和人工核对，玩家可能跳过部分交谈。", "",
            f"正文外共 {totals['branch_steps']} 步，其中 {totals['branch_steps_with_calls']} 步能连到当前脚本的演出调用"
            f"（主城 {totals['branch_city_calls']} 处，关卡 {totals['branch_level_calls']} 处）。"
            f"有 {totals['branch_historical_steps']} 步可查历史对照，{totals['branch_steps_with_state_reads']} 步的状态被其他配置读取。"
            "同一步可有多种依据，历史对照和状态读取不能证明演出已播放。", "",
        ]
    documents["README.md"] = _guide(
        reader.manifest["source_version"],
        stats,
        dialogue_review(index, selected)["counts"],
        loading_counts(tips),
        samples,
        effect_counts(actions),
    )
    for name, data in (
        ("entries", entries),
        ("city", city),
        ("city-tasks", tasks),
        ("city-trigger-edges", trigger_rows),
        ("progress", gates),
        ("special-entries", special_entries),
        ("special-tasks", special_tasks),
        *((("special-city", special_city),) if special_city else ()),
        *((("script-notes", script_notes),) if script_notes else ()),
        ("city-actions", actions),
        ("unplaced", pending),
        ("transitions", tips),
        ("level-dialogue", field_rows),
        ("level-interactions", interactions),
        *((("older", older),) if older else ()),
        *((("Chapter01-review", first_review),) if first_review else ()),
        *((("prologue-review", prologue_review_rows),) if prologue_review_rows else ()),
        *((("Chapter02-review", chapter02_review_rows),) if chapter02_review_rows else ()),
        *review_data.items(),
        *((("Chapter070-route", route_rows),) if route_rows else ()),
        *((("Chapter070-reading", readings),) if readings else ()),
        *((("Chapter070-review", ending_rows),) if ending_rows else ()),
        *((("Chapter070-visit", visitor_rows),) if visitor_rows else ()),
        *((("season-branches", branches),) if branches else ()),
        ("season-reading-report", [reading_report]),
    ):
        documents[f"{name}.jsonl"] = "\n".join(
            json.dumps(v, ensure_ascii=False, separators=(",", ":")) for v in data
        )
    if mcp:
        references = history[0] if history else {}
        documents = search_documents(
            reader, search, chapters, branch_views, branches, review_data, readings, reading_report,
            detours=references.get("detours", ()), letters=references.get("isolated_letters", ()),
            notice=references.get("message_scripts", {}).get(90201, {}).get("routes", {}).get("F", ()),
        )
    output.mkdir(parents=True, exist_ok=True)
    for name, body in documents.items():
        with (output / name).open("x", encoding="utf-8", newline="\n") as handle:
            handle.write(body.rstrip() + "\n" if body else "")


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(
        description="从含旧版索引的语料包生成第一季双视角顺读稿、核查页及回放位置索引。"
    )
    parser.add_argument("source", type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--mcp", action="store_true", help="仅生成用于绳网检索的顺读、任务与对应索引")
    args = parser.parse_args(argv)
    try:
        export(args.source, args.output, mcp=args.mcp)
    except (OSError, ValueError, TypeError, KeyError, IndexError, AttributeError, EOFError) as exc:
        print(f"导出失败，{exc}", file=sys.stderr)
        return 1
    print(f"已生成 {args.output if args.mcp else args.output / 'README.md'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
