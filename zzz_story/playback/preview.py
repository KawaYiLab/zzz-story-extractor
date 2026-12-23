"""Markdown playback views. Never replace the lossless mixed-route source corpus."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from ..clean import catalog_text, clean_text
from ..reader import CorpusReader
from ..sources.city_objectives import check_objectives
from ..sources.partner_visits import memory_tokens
from ..sources.rescue_chat import rescue_path
from ..sources.season_detours import ROOTS
from ..sources.visit_chats import AUDIT as AGENT_AUDIT
from ..story.index import QUEST_INDEX
from ..story.model import SceneKey
from ..story.routes import choice_groups, select_route
from .archive import entry_kind, tape_groups, tape_list, tape_title
from .audit import ReplayCall
from .branch_access import reused_label, shared_text_keys
from .branch_archive import alternate_gates
from .branch_detours import (
    cargo_location,
    detour_path,
    detour_progress,
    linked_objective,
    menu_location,
)
from .branch_scenes import conversation_sources, query_conversation
from .branch_staging import stage_notes
from .branch_view import conversation_text, preview_progress, unassigned_page
from .chat_timelines import timeline_title
from .city_cue_view import cue_text, opening_text
from .city_effects import reading_decision
from .city_encounters import comparison_note, comparisons
from .city_goals import goal_context, objective_context, overlap_note, window_comparison
from .city_letters import _literal, letter_text, read_letters, step_letters
from .city_resume import step_keys
from .city_route import sibling_targets
from .city_tasks import reward_names
from .city_timeline import city_cues, mode_evidence, mode_link
from .city_tracking import quest_name, tracking_sources, tracking_target
from .city_view import (
    action_evidence,
    city_chats,
    mentioned,
    travel_dialogue,
    travel_note,
)
from .detour_scenes import (
    DETOUR_MEDIA,
    comparison_location,
    comparison_sources,
    detour_dialogue,
    detour_sources,
)
from .detour_view import detour_context, detour_notes, detour_text, entry_notes
from .epilogue_book import sequence_page, sequence_rows
from .epilogue_route import related_scenes, verify_epilogue
from .epilogue_sequence import sequence_location, sequence_sources, verify_sequence
from .epilogue_view import reverse_note, route_dialogue, sequence_note
from .evidence import Evidence
from .gal_staging import stage_text
from .legacy import battle as legacy_battle
from .legacy import groups, opening_episodes, procedure, step_calls
from .legacy_letters import ISOLATED, customer_path, letter_context, promotion_notice
from .legacy_order import (
    archive_matches,
    between_entries,
    replay_trigger,
    unlock_intervals,
)
from .legacy_view import (
    boundaries,
    episode_notes,
    mission_view,
    opening_view,
    task_view,
)
from .level_dialogue import (
    in_level_reading,
    interaction_chat,
    macro_label,
    mark_performance,
    related_battles,
    requested_dialogue,
    task_dialogue,
)
from .level_triggers import cue_condition
from .line_context import CityPrerequisite, city_predecessors, resolve_line
from .message_threads import MESSAGES, read_threads, sms_rows
from .movies import timing
from .outcomes import continuation_notes
from .partner_visit_view import (
    invite_heading,
    meeting_text,
    related_visit,
    visit_context,
    visit_page,
)
from .plan import Chapter, chapter_plan, coverage, events, gate, optional_calls
from .presentation import event_label, media_label, passages, path_text, shared_endings
from .reading_links import interlude_anchor, task_anchor
from .rescue_city import rescue_note
from .reverse import references, scene_media
from .review import gaps_report
from .script_notes import explanation, note_ids
from .special_comparisons import comparison_label
from .special_comparisons import comparison_note as special_comparison_note
from .special_progress import (
    ParentGate,
    call_note,
    parent_gates,
    parent_note,
    parent_page,
)
from .special_progress import progress as special_progress
from .special_progress import reference as special_reference
from .storage import ALL_FILES, read_playback
from .tutorials import available_guides, training_requirement, tutorial_text
from .visit_chats import visit_chats
from .voice import reading, same_dialogue

_QUESTS = f"lore/{QUEST_INDEX}"
_SIDES = {None: "双主角", "F": "铃", "M": "哲"}


def _text(value: str, side: str | None) -> str:
    return clean_text(value, side).text if side else catalog_text(value)


def _condition(step: dict) -> str:
    data = step["completion"]
    expressions = []
    for term in data["terms"]:
        if "suite" in term:
            label = f"组 {term['group']} 切到状态 {term['suite']}"
        elif "variable" in term:
            label = f"组 {term['group']} 写入任务变量 {term['variable']}"
        elif "floor" in term:
            label = f"区域条件 {term['floor']}"
        elif "quest" in term:
            label = f"任务 {term['quest']} 达到状态 {term['state']}"
        elif "hall" in term:
            label = f"主城玩法 {term['hall']} 结束"
        else:
            label = term.get("arguments") or "未解读条件"
        expressions.append(f"`{term['id']}` {label}")
    return (" 或 " if data["logic"] == "any" else " 且 ").join(expressions) or data["expression"]


def _city_target_note(index, step: dict, detail: bool = False, side: str | None = None) -> str:
    """Show named main-city targets without presenting them as playback proof."""
    labels = []
    facts = step.get("city_objective", {}).get("objects", ())
    objects = {o["tag"]: o for o in facts}
    shared = shared_text_keys(index) if detail and any(o.get("interactions") for o in facts) else ()
    focus = sibling_targets(index, facts).get(side) if facts and side else None
    for target in step.get("city_targets", ()):
        if focus and focus["tag"] != target:
            continue
        fact = objects.get(target, {})
        obj = index.legacy.get(f"object:{target}")
        name = fact.get("name") or (obj or {}).get("npc", {}).get("name")
        name = {"NPC_Bird_Size03_01": "乌鸦", "NPC_Bird_Size02_01": "小肥啾（麻雀）"}.get(fact.get("name_key"), name)
        if not isinstance(name, str) or not name.strip() or name == "主城DummyNPC":
            if not detail:
                continue
            name = "主城目标"
        label = _literal(name)
        if detail:
            label += f" `{target}`"
            for option in fact.get("interactions", ()):
                role = "复用标签" if reused_label(fact, option, shared) else "默认交互"
                label += f"（{role}「{_literal(option['name'])}」`{option['id']}`）"
            for photo in fact.get("subjects", ()):
                label += f"（拍照配置 `{photo['record']}`，组 `{photo['group']}`）"
        labels.append(label)
    if not labels:
        return ""
    return "任务目标　" + "、".join(dict.fromkeys(labels))


def _interface(action: dict, side: str | None, detail: bool, prefix: str) -> list[str]:
    kind = action["kind"]
    if kind == "journey":
        result = ["*打开「旅程」页面*"]
        source = f"JourneyNode {action['start']} → {action['end']}"
    elif kind == "game":
        result = ["*进入小游戏*"]
        source = f"GameId {action['game']} · NpcId {action['npc']} · StoreConfigId {action['store']}"
        if config := action.get("config"):
            source += f" · 玩法类型 {config['type']} · 关卡 {config['level']}"
    elif kind == "item":
        result = ["*查看物品*"]
        source = f"ItemConfigId {action['item']}"
        if attachment := action.get("attachment"):
            title, body = (_literal(_text(attachment[k], side)) for k in ("title", "body"))
            result.extend([f"**{title}**", body])
            source += " · " + attachment["keys"]["body"]
    else:
        result = ["*查看绳网帖子*"]
        source = f"InterknotConfig {action['post']}"
        if article := action.get("article"):
            author, title, content = (_literal(_text(article[k], side)) for k in ("author", "title", "body"))
            result.extend([f"**{title}**　{author}", content])
            if test := article.get("condition"):
                source += f" · 帖子条件 {test['id']} 要求任务 {test['quest']} 达到状态 3"
    if detail:
        s, n = action["at"]
        result.append(f"`{s}/{n} · {source}`")
    return [prefix + line.replace("\n", "\n" + prefix) + "\n" for line in result]


def _timeline_note(event, depth, detail):
    key = event["timeline_key"]
    title = timeline_title(event)
    prefix = "> " * depth
    if event["op"] == "play":
        text = f"请求播放{title}" + ("，等待播放结束" if event["wait"] else "，不等待播放结束")
    else:
        text = f"请求停止{title}"
    if not event.get("binding"):
        text += "，演出资源待核实"
    notes = [f"{prefix}*{text}*\n"]
    if detail:
        s, n = event["at"]
        notes.append(f"{prefix}`{s}/{n} · {key} · WaitFinish={event['wait']}`\n")
        if binding := event.get("binding"):
            notes.append(f"{prefix}`{binding['path']}` → `{binding['timeline']['name']}`\n")
    return notes


def line_text(
    rows: list[dict],
    times: dict | None = None,
    side: str | None = None,
    threads: dict | None = None,
    *,
    detail: bool = False,
    staging: bool = False,
    quests: dict | None = None,
    story_reading: bool = False,
    decision: dict | None = None,
) -> list[str]:
    def gate_label(label):
        if not isinstance(label, dict):
            return label
        key = label["track"]
        name = quest_name(quests or {}, key)
        title = f"《{_literal(_text(name, side))}》" if name else "任务名称待核查"
        source = f" `TrackQuest = {key}`" if detail else ""
        return f"追踪选项 {label['number']} · {title}{source}"

    choices = {key: pos for group in choice_groups(rows) for pos, key in enumerate(group, 1)}
    option = decision.get("option") if decision else None
    transition = decision and any(e["kind"] == "exit" for e in decision["selected"])
    result = []
    for row in rows:
        for depth, label in row.get("_before", ()):
            if "timeline" in label:
                result.extend(_timeline_note(label["timeline"], depth, detail))
            else:
                result.extend(_interface(label["city_ui"], side, detail, "> " * depth))
        for depth, label in row.get("_gates", ()):
            result.append("> " * depth + f"*{gate_label(label)}*\n")
        if (detail or staging) and (mark := row.get("_stage")) and (label := stage_text(mark, detail)):
            result.extend(["> " * row.get("_depth", 0) + f"*{label}*", ""])
        speaker = row.get("speaker")
        if row.get("_choice"):
            speaker = f"选项 {row['_choice']}"
        elif "_choice" not in row and row["line_id"] in choices:
            speaker = f"选项 {choices[row['line_id']]}"
        elif "_choice" not in row and row.get("line_type") == "option":
            speaker = "选项"
        elif row.get("line_type") == "placeholder":
            speaker = "提纲"
        text = _literal(row["text"])
        if row.get("_unbound"):
            text += "　*后续对白未明确*" if story_reading else "　*后续未绑定*"
        elif option and row.get("_choice") and list(row["_address"]) == option["at"]:
            if row["_choice"] == option["choice"]:
                if level := decision.get("level_check"):
                    if "game" in level:
                        text += "　*进入小游戏*" if "failure_retry" not in level else "　*进入小游戏，失败后可重试*"
                    elif "next_area" in level:
                        text += "　*前往下一区域*"
                elif transition:
                    text += "　*确认后转场*" if "confirm" in decision else "　*选择后转场*"
                elif "confirm" in decision:
                    text += "　*还需确认*"
            elif "level_check" in decision:
                text += "　*可再次交互*"
            elif transition:
                text += "　*暂不转场*"
        marks = (times or {}).get(row["source_key"], ())
        if marks:
            labels = [f"{'' if side else _SIDES[route] + ' '}{seconds:.3f} 秒" for route, seconds in marks]
            text = "`" + " / ".join(labels) + "`　" + text
        if (cue := row.get("_bubble")) and (detail or cue.get("parallel")):
            text = f"`{cue['start_ms'] / 1000:g}–{cue['end_ms'] / 1000:g} 秒`　" + text
        prefix = "> " * row.get("_depth", 0)
        body = (f"**{_literal(speaker)}**　" if speaker else "") + text
        if row.get("_candidate"):
            body = "- " + body
        if row.get("_alternate"):
            body = f"*另存的{_SIDES[row['selected_variant']]}视角候选*　" + body
        if row.get("_focus"):
            body = "**→**　" + body
        result.append(prefix + body.replace("\n", "\n" + prefix) + "\n")
        if detail and (witness := row.get("_speaker_witness")):
            result.append(
                prefix + f"*署名依据*　同一脚本同视角的发言节点 `{witness}` 使用相同显示名和演员编号。\n"
            )
        for depth, label in row.get("_after", ()):
            prefix = "> " * depth
            if isinstance(label, dict) and "loading" in label:
                tip = label["loading"]
                when = "对话结束时的转场提示" if tip["original"] is None else "转场提示"
                body = _literal(_text(tip["text"], side)).replace("\n", "\n" + prefix)
                pointer = "**→**　" if label.get("_focus") else ""
                result.append(prefix + f"{pointer}*{when}*　{body}\n")
                if detail:
                    source = f"TransitionConfig {tip['transition']} → LoadingPageTips {tip['tip']}"
                    result.append(prefix + f"`{source}` → `{tip['source_key']}`\n")
            elif isinstance(label, dict) and "timeline" in label:
                result.extend(_timeline_note(label["timeline"], depth, detail))
            elif isinstance(label, dict) and "city_ui" in label:
                result.extend(_interface(label["city_ui"], side, detail, prefix))
            elif isinstance(label, dict) and "message" in label:
                if events := (threads or {}).get(label["message"]):
                    result.append(prefix + "**查看短信**\n")
                    for name, message in sms_rows(events, side):
                        text = _literal(message).replace("\n", "\n" + prefix)
                        result.append(prefix + f"**{_literal(name)}**　{text}\n")
                else:
                    result.append(prefix + "*打开短信，内容待核实。*\n")
            else:
                result.append(prefix + f"*{gate_label(label)}*\n")
    if transition and not option:
        result.extend(["*确认后转场，取消则暂不转场。*", ""])
    return result


@dataclass(slots=True)
class View:
    index: Evidence
    quests: dict[int, dict]
    side: str | None
    detail: bool
    context: bool
    lines: dict[str, dict] | None
    replay: set[str] = field(default_factory=set)
    shown: set[str] = field(default_factory=set)
    matches: dict = field(default_factory=dict)
    archive_titles: dict[str, str] | None = None
    inserts: dict = field(default_factory=dict)
    inserted: set[tuple[int, str]] = field(default_factory=set)
    tape_first: bool = False
    explained_choices: bool = False
    unlocks: dict = field(default_factory=dict)
    threads: dict = field(default_factory=dict)
    letters: dict = field(default_factory=dict)
    anchors: bool = False
    city_links: dict = field(default_factory=dict)
    city_backlinks: dict[str, str] = field(default_factory=dict)
    context_links: dict = field(default_factory=dict)
    replay_links: dict = field(default_factory=dict)
    battle_links: dict = field(default_factory=dict)
    battle_targets: dict = field(default_factory=dict)
    chapter_scope: bool = False
    interaction_links: dict[tuple[int, int], str] = field(default_factory=dict)
    local_cues: dict[tuple[int | None, int], list[dict]] = field(default_factory=dict)
    grouped_chats: set[tuple[int, str]] = field(default_factory=set)
    cross_chapter: dict = field(default_factory=dict)
    inline_nodes: dict = field(default_factory=dict)
    story_reading: bool = False
    rescue_scenes: dict[int, list[str]] = field(default_factory=dict)
    visit_chats: dict | None = None
    parent_links: dict[int, ParentGate] | None = None
    callers: dict[str, ReplayCall] | None = None

    def parent_link(self, parent):
        if not parent or parent in self.index.steps or not (self.context or self.detail):
            return None
        if self.parent_links is None:
            self.parent_links = parent_gates(self.index, self.quests)
        return self.parent_links.get(parent)

    def replay_note(self, eid, token=None):
        call = call_note(self, token, neighbors=True) if token else ""
        result = [f"> {call}", ""] if call else []
        if eid in self.index.steps and (link := self.parent_link(gate(self.index.steps[eid]))):
            if eid in link.episodes:
                result.extend(parent_note(self, link, brief=bool(call)))
        return result

    def label(self, token: str) -> str:
        if self.archive_titles is None:
            titles = {}
            for episode in self.index.episodes.values():
                for entry in episode["entries"]:
                    if entry.get("media") and entry.get("name"):
                        titles.setdefault(entry["media"], set()).add(entry["name"])
            self.archive_titles = {t: next(iter(names)) for t, names in titles.items() if len(names) == 1}
        item = self.index.media[token]
        if not self.detail and self.lines is not None and len(item["lines"]) == 1:
            row = self.lines.get(item["lines"][0], {})
            if row.get("line_type") == "narration" and (
                row.get("recovered_from") == token
                or item["kind"] == "GalGame"
                and token not in self.archive_titles
            ):
                return "转场"
        return media_label({**item, "title": self.archive_titles.get(token) or item.get("title")}, self.detail)

    def title(self, key: int) -> str:
        row = self.quests[key]
        label = _text(row["target"] or row["name"] or row["description"], self.side)
        return " ".join(label.splitlines()).strip() or f"步骤 {key}（无目标文字）"

    def note(self, key: int) -> str:
        """The entry of the quest log for this target."""
        return " ".join(_text(self.quests[key]["description"], self.side).split())

    def resume_label(self, key: int) -> str:
        title = self.title(key)
        if self.anchors:
            return f"[{title}](#{task_anchor(key)})"
        return title + (f" `{key}`" if self.detail else "")

    def resume_info(self, step: dict) -> list[str]:
        info = step.get("city_resume")
        if not info:
            return []
        target = info["target"]
        segments = info["segments"]
        if info["scope"] == "step":
            text = f"完成指定步骤「{self.resume_label(target)}」"
        else:
            text = "完成下列步骤所属的整项任务"
        result = [f"**{info['label']}**　{text}后，才满足这一步的完成条件。", ""]
        if self.detail:
            result.extend(
                [
                    f"`QuestGUIDInteract {info['guide']}`　`{info['text_key']}`　条件 `{info['condition']}` 要求 `{target}` 达到状态 3。",
                    "",
                ]
            )
        if len(segments) > 1:
            result.extend(["*以下各段同属这项任务。段与段之间的先后和是否必经未确定。*", ""])
        for segment in sorted(segments, key=lambda seq: -len(seq)):
            if len(segment) <= 5:
                route = " → ".join(self.resume_label(k) for k in segment)
            else:
                route = f"{self.resume_label(segment[0])} … {self.resume_label(segment[-1])}（{len(segment)} 步）"
            result.extend([f"- {route}", ""])
        result.extend([f"完成后继续　{self.resume_label(info['next'])}", ""])
        return result

    def recordings_for(self, key: int) -> list[str]:
        """Show exact gates separately from battle calls when inspecting one quest."""
        result = []
        for eid, episode in self.index.episodes.items():
            if eid not in self.index.steps:
                continue
            step = self.index.steps[eid]
            peers = alternate_gates(step)
            if gate(step) != key and key not in peers:
                continue
            suffix = f" `{eid}`" if self.detail else ""
            if peers:
                suffix += "（满足任一路线即可）"
            result.extend([f"- 《{episode['name']}》{suffix}", ""])
            if self.context:
                names = [entry.get("name") or "未命名条目" for entry in episode["entries"]]
                result.extend(["  " + " → ".join(names), ""])
        if result:
            result = ["## 与这项任务完成条件关联的回放", "", "回放解锁与实际触发可能发生在不同时间。", "", *result]
        if link := self.parent_link(self.index.steps.get(key, {}).get("parent")):
            result.extend(parent_note(self, link, focus=key))
        return result

    def dialogue(self, token: str, *, omit: set[str] | None = None, label: str | None = "", cue=None) -> list[str]:
        if self.lines is None:
            return []
        item = self.index.media[token]
        # Both viewpoints share the same rescue script. The merged preview
        # still needs its jumps, including branches in a later section.
        shared_rescue = any(item.get(k) for k in ("rescue_context", "rescue_dialogue", "rescue_excerpt"))
        side = self.side or ("M" if shared_rescue else None)
        rows = reading(item, self.lines, side)
        if omit:
            rows = [r for r in rows if r["line_id"] not in omit]
        title = label or media_label(item, self.detail)
        if not item["lines"]:
            if item["kind"] == "Video":
                return [f"*{title} · 过场动画，暂无可核验的中文字幕。*", ""]
            return [f"*{title} · 未关联到原文*", ""]
        if self.side and item.get("movie_lines", {}).get(self.side) == []:
            return [f"*{title} · {_SIDES[self.side]}视角未找到可核验的中文字幕*", ""]
        partial = item.get("script_note") if "dialogue_gap" in item else None
        if self.side and partial and self.side not in partial["rows"]:
            return [f"*{explanation(partial, self.side)}*", ""]
        if not rows:
            return []
        times = timing(item, self.side) if self.detail else None
        note = []
        if partial and self.side:
            note = [f"*{explanation(partial, self.side)}*", ""]
        elif any(r.get("_depth") or any(d for d, _ in r.get("_after", ())) for r in rows):
            if not self.explained_choices:
                note = ["*缩进的内容只在对应选项或条件下出现。*", ""]
                self.explained_choices = True
        elif self.side and "dialogue" not in item and any(r.get("line_type") == "option" for r in rows):
            note = ["*选项后的走向尚未核实，以下按原文列出。*", ""]
        if rescue_path(item) and any(r.get("speaker") == "铃" and "哥哥" in r.get("text", "") for r in rows):
            note.extend(["*两个视角共用这段搜救脚本。原文中说话人是铃，称呼对方为「哥哥」。*", ""])
        if item.get("random_menu"):
            note.extend(["*每轮随机出现一组数字。下方合并列出两组的共同选项和各自独有的选项。*", ""])
        if rows[0].get("_bubble", {}).get("parallel"):
            note.extend(["*部分气泡同时出现，时间从本段开头算起。*", ""])
        decision = reading_decision(item, self.side, cue) if (self.story_reading or cue) and not omit else None
        text = line_text(
            rows,
            times,
            self.side,
            self.threads,
            detail=self.detail,
            staging=bool(item.get("registry_only") and item["kind"] == "GalGame"),
            quests=self.quests,
            story_reading=self.story_reading,
            decision=decision,
        )
        if self.side and partial and partial["kind"] == "name_slot":
            text.extend(["*确认 / 取消　两种选择均无后续对白。*", ""])
        if gap := item.get("special_missing_tail"):
            text.extend([f"*脚本后续另有 {len(gap['keys'])} 句缺少原文，本段在此中断。*", ""])
        heading = [f"**{title}**", ""] if label is not None else []
        return [*heading, *note, *text]

    def progress(self, key: int, step: dict) -> list[str]:
        result = self.resume_info(step)
        if window := step.get("city_window"):
            start, end = self.resume_label(window["after"]), self.resume_label(window["active"])
            result.extend(
                [
                    f"> 独立任务。完成“{start}”后满足开启条件，完成条件检查“{end}”是否已开始。",
                    "",
                    "两步之间仍有直接连接，尚未找到本任务调用演出的脚本。",
                    "",
                ]
            )
            result.extend(overlap_note(self, key))
            if self.detail:
                result.extend(
                    [
                        f"`{window['activation']}` 检查 `{window['after']}` 状态 3，"
                        f"`{window['completion']}` 检查 `{window['active']}` 状态 1。",
                        "",
                    ]
                )
        if (link := step.get("city_mode")) and not any(
            self.index.flows[r["flow"]]["city"]["id"] == link["graph"] for r in step["city_events"]
        ):
            result.extend(["> 可以核对任务和主城玩法，尚未找到可用的演出调用路径。", ""])
            if self.detail:
                result.extend([f"{mode_evidence(step, link['graph'])}　`{link['script']}`", ""])
        if reward := step.get("city_reward"):
            result.extend([f"> 本步的一次性奖励包括{_literal(reward_names(reward))}。", ""])
            if self.detail:
                result.extend([f"`QuestConfig {key}` → `OnceReward {reward['id']}`", ""])
                for marker in reward["markers"]:
                    proof = f"`Item {marker['item']}` · `{marker['name_key']}`"
                    if film := marker.get("film"):
                        proof += f" → `VHSCollectionConfig {marker['item']}` · `{film['name_key']}`"
                    if "avatar_key" in marker:
                        proof += f" → `AvatarBase {marker['item']}`"
                    result.extend([f"- {_literal(marker['name'])}　{proof}", ""])
                result.extend(["*奖励只能定位到任务步骤，不能确定对白的调用时间。*", ""])
        if photo := step.get("city_photo"):
            name = _literal(_text(photo["name"], self.side)) if "name" in photo else "任务指定的对象"
            result.extend([f"> 本步检查拍照结果，拍摄目标为{name}。", ""])
            if self.detail:
                result.extend(
                    [
                        f"`PhotoQuest {photo['group']}` → `PhotoData {photo['record']}` → `MainCityObject {photo['target']}`"
                        f"　拍摄点 `{photo['point']}`　站位 `{photo['position']}`",
                        "",
                    ]
                )
        if training := training_requirement(step, self.quests):
            result.extend([f"> 本步的对战条件指向「{_literal(training['name'])}」。", ""])
            if self.detail:
                result.extend(
                    [
                        f"`3107 · {training['condition']}` → `QuestConfig {training['quest']}` · `{training['name_key']}`",
                        "",
                    ]
                )
        if guide := step.get("city_guide"):
            gate = guide["gate"]
            if gate["step"] == key:
                when = "引导与这一步关联"
            elif gate["state"] == 3:
                when = "完成上一步后，满足这项引导的任务条件"
            else:
                when = "引导的开放条件指向上一步的任务状态"
            result.extend([f"> {when}。本步完成条件会检查引导进度。", ""])
            if self.detail and "city_tutorial" not in step:
                result.extend(
                    [
                        f"`NewbieGroup {guide['group']}` · `{guide['page']}`　条件 `{gate['id']}` 要求 `{gate['step']}` 达到状态 {gate['state']}，本步完成条件 `{guide['condition']}` 引用该组。",
                        "",
                    ]
                )
        if tutorial := step.get("city_tutorial"):
            result.extend(
                tutorial_text(tutorial, self.side, _literal, detail=self.detail, show_lines=self.lines is not None)
            )
        if (self.detail or self.context or step.get("city_photo")) and (groups := step.get("city_guide_gates")):
            result.extend(
                available_guides(
                    groups, self.side, _literal, detail=self.detail, show_lines=self.lines is not None
                )
            )
        if visit := step.get("partner_visit"):
            result.extend(meeting_text(self, key, visit))
        for link in step_letters(step):
            result.extend(self.task_letter(key, link))
        return result

    def task_letter(self, key: int, link: dict, *, shared: bool = False) -> list[str]:
        result = []
        group = link["group"]
        if link.get("meeting"):
            result.extend(invite_heading(self, link, shared=shared))
        else:
            if required := link.get("required"):
                result.extend(["**任务要求查看的私信**　完成条件会检查这组私信的状态。", ""])
                if self.detail:
                    result.extend(
                        [f"条件 `{required['id']}` 要求短信组 `{group}` 达到状态 {required['status']}。", ""]
                    )
            if gate := link.get("gate"):
                result.extend(["**与这一步关联的私信**　私信的开放条件指向当前任务。实际阅读时机由玩家决定。", ""])
                if self.detail:
                    result.extend(
                        [
                            f"`MessageGroupConfig {group}` 的条件 `{gate['id']}` 要求任务 `{key}` 达到状态 {gate['state']}。",
                            "",
                        ]
                    )
        if self.lines is None:
            return result
        if not (routes := self.letters.get((key, group))):
            return [*result, "*尚未核实这组私信的完整分支。*", ""]
        if prior := link.get("after_step"):
            result.extend([f"*群聊的开放条件还要求先完成「{self.title(prior['step'])}」。*", ""])
        if link["contact"] == 999:
            result.extend(["*发件人按相应主角的任务目标标注。*", ""])
        for side in (self.side,) if self.side else ("F", "M"):
            if not self.side:
                result.extend([f"**{_SIDES[side]}视角**", ""])
            result.extend(letter_text(routes[side], detail=self.detail))
        return result

    def step(self, key: int, prefix: str, *, sub: bool = False, departure: bool = False,
             paired: bool = False) -> list[str]:
        step = self.index.steps[key]
        title = self.title(key)
        if self.detail:
            title += f" `{key}`"
        heading = "####" if sub else "###"
        anchor = [f'<a id="{task_anchor(key)}"></a>', ""] if self.anchors else []
        output = [*anchor, f"{heading} {prefix}{title}", ""]
        if self.detail and (expression := _condition(step)):
            output.extend([f"完成条件　{expression}", ""])
        sections = passages(self.index, key, self.context, self.side, replay=self.replay)
        progress = self.progress(key, step)
        target = _city_target_note(self.index, step, self.detail, self.side)
        case = step.get("city_reading")
        show_case = bool(case and (self.context or self.detail) and not self.chapter_scope and not sub)
        hint = mentioned(self, key)
        if case and self.anchors and self.side:
            hint = "　".join(h for h in (hint, f"[主城顺读对照](Chapter070-route-{self.side}.md#route-{key})") if h)
        if links := self.context_links.get(key):
            hint = "　".join(v for v in [hint, "场景线索（触发待核查）" + " · ".join(links)] if v)
        if (
            self.tape_first
            and not self.detail
            and not step["subquests"]
            and not step.get("legacy")
            and not progress
            and not any(p.nodes for p in sections)
        ):
            return [*anchor, f"- {prefix}{title}" + (f"　{hint}" if hint else ""), ""]
        if hint:
            output.extend([hint + "。", ""])
        if target and (self.detail or target.removeprefix("任务目标　") not in title):
            output.extend([target, ""])
        if show_case:
            output.extend(route_dialogue(self, key))
        output.extend(progress)
        branch_count = sum(p.first.role == "completion" for p in sections)
        if prior := step.get("from_previous"):
            if self.detail:
                output.extend(
                    [f"上一步 `{prior['step']}` 的完成条件为组 {prior['group']} 切到状态 {prior['suite']}。", ""]
                )
            output.extend(["> 承接上一步状态的路径优先列出。其他入口可单独阅读。", ""])
        elif branch_count > 1:
            output.extend([f"> 有 {branch_count} 条推进路径，按触发条件分别列出。", ""])
        seen = set()
        endings = shared_endings(sections) if self.lines is not None else {}
        for pos, section in enumerate(sections):
            event = section.first
            if not section.nodes and not self.detail:
                continue
            labels = []
            bodies = []
            city = city_cues(event.flow)
            conditions = continuation_notes(section, self.index.media, self.lines, self.side)
            ending = endings.get(pos)
            delay = False
            for node in section.nodes:
                if not node["calls"]:
                    labels.append("演出参数待定")
                identity = event.flow["id"], node["id"]
                if ending and node["id"] == ending.first_node:
                    delay = pos < ending.last_passage
                    if not delay and identity not in seen:
                        bodies.extend([f"*以上 {ending.paths} 条路径在此汇合。*", ""])
                cue = city.get(node["id"], {})
                first = not delay and identity not in seen
                if first and (opener := cue.get("interaction", {}).get("opening")):
                    bodies.extend([f"**{opening_text(opener, self.detail)}**", ""])
                    for token in opener["calls"]:
                        if self.lines is None or self.tape_first and token in self.replay:
                            bodies.extend([self.label(token), ""])
                        else:
                            bodies.extend(self.dialogue(token))
                            self.shown.add(token)
                if first:
                    for note in cue_text(cue, self.detail):
                        bodies.extend([f"> {note}", ""])
                for token in node["calls"]:
                    labels.append(media_label(self.index.media[token], self.detail))
                    if first and cue and self.tape_first and token in self.replay:
                        name = self.label(token)
                        if where := self.replay_links.get(token):
                            name = f"[{name}](#{where})"
                        bodies.extend([f"交谈原文见回放 {name}。", ""])
                    if first and not (self.tape_first and token in self.replay):
                        bodies.extend(self.dialogue(token))
                        self.shown.add(token)
                        if cue and self.lines is None:
                            bodies.extend([f"**{self.label(token)}**", ""])
                if first and self.detail and (tail := cue.get("script_exit")):
                    source = f"{tail['child']} · {tail['call']}.{tail['callback']} → " if "child" in tail else ""
                    bodies.extend(
                        [
                            f"  剧情脚本的退出路径　`{source}{node['id']}.{tail['port']} → {tail['node']}.ExitNode`。任务是否结算还取决于玩法状态。",
                            "",
                        ]
                    )
                if first and (end := cue.get("requests_end")):
                    detail = (
                        f"（`{node['id']}.{end['port']} → {end['node']}.RequestHallGameEnd`）"
                        if self.detail
                        else ""
                    )
                    bodies.extend([f"> 这段对白结束后，脚本请求结束主城玩法{detail}。", ""])
                if delay:
                    continue
                if note := conditions.get(node["id"]):
                    bodies.extend([f"**继续条件**　{note}", ""])
                seen.add(identity)
            summary = " → ".join(labels) or "无直接演出调用"
            if not (city and self.lines is not None and not self.detail and bodies):
                output.extend([f"- **{event_label(event)}**　{summary}", ""])
            if self.detail:
                flow = event.flow
                if "city_graph" in flow:
                    spec = flow["city_graph"]
                    name = Path(spec["path"]).stem
                    if spec["template"]:
                        name += " → " + Path(spec["template"]).stem
                    graph = flow["city"]["id"]
                    output.extend([f"  {mode_evidence(step, graph)}　`{name}`", ""])
                    if "condition" in mode_link(step, graph):
                        ends = {n["id"] for n in flow["nodes"] if n["kind"] == "RequestHallGameEnd"}
                        if any(variant.path["nodes"][-1] in ends for variant in section.events):
                            output.extend(["  脚本请求结束的主城玩法与本步完成条件一致。", ""])
                elif "city" in flow:
                    graph = flow["city"]["id"]
                    match = "condition" in mode_link(step, graph)
                    text = "本步完成条件指向同一玩法。" if match else "已核对任务与脚本，玩法结束条件未确认。"
                    output.extend([f"  {mode_evidence(step, graph)}　{text}", ""])
                for link in flow.get("signal_links", ()):
                    if link["receiver"] == event.entry["id"] and any(
                        (not self.side or p.path.get("route") in (None, self.side))
                        and link["node"] in p.path["nodes"]
                        for p in events(self.index, key)
                        if p.flow["id"] == flow["id"]
                    ):
                        output.extend(
                            [f"  {link['resource']} 播至 {link['seconds']:.3f} 秒发送 {link['event']}。", ""]
                        )
                for variant in section.events:
                    output.extend([f"  `{flow['script']}`　`{path_text(variant)}`", ""])
            output.extend(bodies)
        if departure:
            output.extend(city_chats(self, [key], departure=True))
        output.extend(task_view(self, key))
        if key in self.rescue_scenes:
            for token in self.rescue_scenes[key]:
                output.extend(rescue_note(self.index, token, self.title, self.detail))
                output.extend(self.dialogue(token, label=token if self.detail else None))
        elif (step.get("city_clues") or paired) and not departure and (self.context or self.detail):
            if self.chapter_scope or self.detail or self.lines is None:
                output.extend(["*相关的主城对白见补读，尚未确认触发方式。*", ""])
        elif step.get("city_departure") and (self.context or self.detail):
            if self.chapter_scope:
                output.extend(["*出发选项与下一步的会合对白可在出发对照中核查。*", ""])
        elif (
            not show_case
            and not progress
            and not any(p.nodes for p in sections)
            and not step["subquests"]
            and not step.get("legacy")
        ):
            if any("floor" in t for t in step["completion"]["terms"]):
                output.extend(["*区域切换，未确定衔接演出。*", ""])
            elif not self.detail or not sections:
                output.extend(["*这一步没有可定位的演出。*", ""])
        if step["subquests"] and not sub:
            output.extend(["子任务并列展示，完成次序未确定。", ""])
            for child in step["subquests"]:
                output.extend(self.step(child["id"], "子任务 · ", sub=True))
        return output

    def optional(self, keys: list[int], chapter: str | None) -> list[str]:
        if not self.context:
            return []
        output = []
        labels = {
            "source": "同场成员",
            "destination": "切换后可触发",
            "floor": "同区域成员",
            "unlinked_target": "目标状态内的事件，入口未确认",
        }
        triggers = {
            "Interact_OnInteracting": "主动交互",
            "OnVOTriggerEnter": "进入范围",
            "OnEventCallBack": "收到事件",
            "OnSuiteReady": "状态就绪",
        }
        seen = set()
        for opt in optional_calls(self.index, keys, chapter, side=self.side):
            info = labels[opt.source] + " · " + triggers.get(opt.event, opt.event)
            if self.detail:
                info += f" · {opt.flow['group']} / {opt.flow['suite']}"
                if opt.member:
                    info += f" · 成员 {opt.member} · {opt.script}"
            if not self.detail and opt.token in seen:
                continue
            output.extend([f"- **{info}**　{media_label(self.index.media[opt.token], self.detail)}", ""])
            if opt.token not in seen:
                output.extend(self.dialogue(opt.token))
            seen.add(opt.token)
        if output:
            return ["## 其他交互与环境对白", "", "以下按触发来源归类，不计入必经顺序。", "", *output]
        return []

    def interlude(self, eid: int, pos: int) -> list[str]:
        additions = self.inserts.get((eid, pos), ())
        if not additions:
            return []
        tokens = [t for group in additions for call in group["calls"] for t in call["tokens"]]
        transition = len(tokens) == 1 and self.label(tokens[0]) == "转场"
        result = [] if transition else ["**战斗现场**", ""]
        for group in additions:
            if (
                group["ordered"]
                and len(group["calls"]) > 1
                and all(
                    any(t["kind"] == "LDAddInteract" for t in call.get("triggers", ())) for call in group["calls"]
                )
            ):
                result.extend(["*每处调查都需要单独交互。上一段结束后，下一处才可能触发。*", ""])
            if self.detail:
                result.extend([f"任务 `{group['task']}` · 战斗 `{group['event']}` · 区域 `{group['area']}`", ""])
            for number, call in enumerate(group["calls"], 1):
                if self.anchors:
                    fragment = interlude_anchor(eid, pos, group["event"], group["area"], call["node"])
                    result.extend([f'<a id="{fragment}"></a>', ""])
                    for token in call["tokens"]:
                        self.inline_nodes[group["event"], group["area"], call["node"], token] = "#" + fragment
                if not group["ordered"]:
                    result.extend([f"*触发 {number} · 先后未确定*", ""])
                if macro := call.get("macro"):
                    result.extend([f"*{macro_label(macro, self.detail)}*", ""])
                if trigger := cue_condition(call, self.detail):
                    result.extend([f"*关卡条件 · {trigger}*", ""])
                for token in call["tokens"]:
                    result.extend(mark_performance(self, group["event"], token))
                    context = dict(area=group["area"], **call) if call.get("choice") else None
                    result.extend(self.dialogue(token, label=self.label(token), cue=context))
                    self.inserted.add((group["event"], token))
        return result

    def episode(self, eid: int, *, only_missing: bool = False, parent_view: bool = False) -> list[str]:
        episode = self.index.episodes[eid]
        name = episode["name"] or "未命名回放"
        if number := episode.get("number"):
            name = f"{number} · {name}"
        if self.detail:
            name += f" `{eid}`"
        result = [f"### {name}", ""]
        if self.anchors:
            result[:0] = [f'<a id="episode-{eid}"></a>', ""]
            if eid in self.index.steps and (owner := gate(self.index.steps[eid])):
                children = {c["id"] for c in self.index.steps.get(owner, {}).get("subquests", ())}
                if children:
                    assigned = {
                        hit.task
                        for (episode, _), hits in self.matches.items()
                        if episode == eid
                        for hit in hits
                        if hit.scope == "condition"
                        and hit.task in children
                        and any(
                            ref.get("listed_by") == owner and ref["mission"] == hit.mission
                            for ref in self.index.steps[hit.task].get("legacy", ())
                        )
                    }
                    if len(assigned) == 1:
                        result.extend(
                            [f"> 关联子任务　{self.resume_label(assigned.pop())}。并列委托的先后未确定。", ""]
                        )
        show_conditions = not parent_view and (self.detail or self.context or not self.tape_first)
        if show_conditions and (note := self.replay_note(eid)):
            result.extend(note)
        elif show_conditions and eid in self.index.steps and (q := gate(self.index.steps[eid])) in self.quests:
            source = f" `{q}`" if self.detail else ""
            result.extend([f"回放条件关联 **{self.title(q)}**{source}。", ""])
        elif show_conditions and eid in self.index.steps:
            activation = self.index.steps[eid]["activation"]
            if (owners := alternate_gates(self.index.steps[eid])) and all(
                k in self.quests and k in self.index.steps for k in owners
            ):
                labels = [
                    f"《{self.index.steps[k]['parent_name']}》的“{self.title(k)}”" + (f" `{k}`" if self.detail else "")
                    for k in owners
                ]
                result.extend(["完成 " + " 或 ".join(labels) + " 即满足回放解锁条件。", ""])
            elif activation["logic"] == "single":
                term = activation["terms"][0]
                if term.get("quest") in self.quests and term.get("state") in (1, 3):
                    q = term["quest"]
                    state = f"（状态 {term['state']}）" if self.detail else ""
                    result.extend([f"回放开启条件关联 **{self.title(q)}**{state}。", ""])
        if show_conditions:
            result.extend(episode_notes(self, eid, self.matches))
        if self.detail and (interval := self.unlocks.get(eid)):
            if interval["steps"]:
                labels = [self.title(k) + f" `{k}`" for k in interval["steps"]]
                result.extend(["相邻回放解锁点之间的任务进度（仅供定位）　" + " → ".join(labels), ""])
            else:
                result.extend(["*本节与上一节共用任务解锁点，实际触发时机待核实。*", ""])
        labels = []
        bodies = []
        video_number = 0
        previous_description = None
        previous_condition = None
        for pos, entry in enumerate(episode["entries"]):
            if self.anchors and (not only_missing or entry["media"] not in self.shown):
                bodies.extend([f'<a id="entry-{eid}-{pos}"></a>', ""])
            description = entry.get("description")
            synopsis = []
            if description and (
                self.context or not entry["media"] or not self.index.media[entry["media"]]["lines"]
            ):
                if description != previous_description:
                    source = f" `{entry['description_key']}`" if self.detail else ""
                    synopsis = [f"> 回放简介{source}　{description.replace(chr(10), chr(10) + '> ')}", ""]
                previous_description = description
            else:
                previous_description = None
            if token := entry["media"]:
                item = self.index.media[token]
                title = entry.get("name") or item.get("title")
                label = media_label({**item, "title": title}, self.detail)
                if not self.detail and item["kind"] == "Video" and not title:
                    video_number += 1
                    label += f" {video_number}"
                labels.append(label)
                if not only_missing or token not in self.shown:
                    if call := call_note(self, token):
                        prefix = f"{label} · " if self.lines is None else ""
                        bodies.extend([f"> {prefix}{call}", ""])
                    condition = replay_trigger(self.index, self.matches.get((eid, pos), ()), token)
                    if (self.lines is not None or self.detail) and condition and condition != previous_condition:
                        trigger = cue_condition(condition, self.detail)
                        bodies.extend([f"*战斗中的触发条件 · {trigger}*", ""])
                    previous_condition = condition
                    bodies.extend(self.dialogue(token, label=label))
                    if self.lines is not None or self.context:
                        bodies.extend(synopsis)
                    bodies.extend(self.interlude(eid, pos))
                else:
                    previous_condition = None
            else:
                previous_condition = None
                title = "战斗" if entry_kind(self.index, entry) == "Battle" else "未解析条目"
                if entry.get("name"):
                    title += f"《{entry['name']}》"
                labels.append(title + (f" `{entry['archive_id']}`" if self.detail else ""))
                if self.lines is not None:
                    bodies.extend([f"*{labels[-1]}*", ""])
                if self.lines is not None or self.context:
                    bodies.extend(synopsis)
        if only_missing and bodies:
            bodies[:0] = ["*以下为尚未定位到步骤的回放原文，按本节回放顺序补读。*", ""]
        if self.tape_first and (links := self.city_links.get(eid)):
            bodies.extend(
                [
                    "> **主城补读**　" + " · ".join(links),
                    "> ",
                    "> 按前一节到本节之间的解锁进度关联，触发时机待核实。",
                    "",
                ]
            )
        if self.tape_first and (links := self.battle_links.get(eid)):
            bodies.extend(["> **同场战斗的行进对白与交互**　" + " · ".join(links), ""])
        return [*result, " → ".join(labels), "", *bodies]

    def chapter(self, plan: Chapter, story: list[dict]) -> list[str]:
        keys = plan.keys(self.index)
        self.chapter_scope = True
        self.matches = archive_matches(self.index, plan.episodes, keys)
        field_cues = list(task_dialogue(self.index, keys))
        self.grouped_chats = {(r["event"], r["media"]) for r in field_cues if interaction_chat(r)}
        if self.anchors and field_cues:
            self.battle_links = related_battles(self, field_cues)
        if (self.detail and self.matches) or (
            self.anchors and any(self.index.steps[k].get("city_window") for k in keys)
        ):
            self.unlocks = {v["episode"]: v for v in unlock_intervals(self.index, plan)}
        stats = coverage(self.index, keys, story)
        self.replay = {
            e["media"] for eid in plan.episodes for e in self.index.episodes[eid]["entries"] if e["media"]
        }
        result = [
            f"# {story[0]['chapter_label']} · {_SIDES[self.side]}视角",
            "",
            "> 按任务依赖和事件连接还原。进入场景与推进任务分开列出，触发条件和玩家选择会改变实际经历。",
            "",
        ]
        if self.detail:
            result.extend(
                [
                    f"全章 {stats['total']} 行主线原文（双主角合计）。按不重复的行统计，推进路径关联 {stats['completion']} 行，"
                    f"上游状态另有 {stats['upstream']} 行，场景就绪另有 {stats['entry']} 行，任务阶段及主城脚本另有 {stats['phase'] + stats['city']} 行，其他同场事件及环境对白另有 "
                    f"{stats['nearby'] + stats['source'] + stats['bubble']} 行，切换后的事件及同区域成员另有 "
                    f"{stats['destination'] + stats['floor']} 行，旧版战斗另有 {stats.get('battle', 0)} 行，未定位 {stats['unplaced']} 行。",
                    "",
                ]
            )
        # For chapters without state-change anchors, the archive is the
        # only sourced continuous sequence. Never present an entire episode
        # at the task whose completion merely unlocked the recording.
        self.tape_first = bool(
            self.index.legacy
            and plan.episodes
            and self.lines is not None
            and not any(list(self.index.incoming(k)) for k in keys)
            and (self.matches or any(self.index.steps[k].get("legacy") for k in keys))
        )
        if self.tape_first:
            result[2] = "> 正文按游戏回放顺序排列，另标出能定位的战斗现场对白。任务与触发关系见章末。"
            start = opening_episodes(self.index.legacy, self.index.episodes)
            if start and plan.episodes[: len(start)] == start:
                result.extend(opening_view(self, start, intro_only=True))
            for group in between_entries(self.index, plan.episodes, self.matches):
                self.inserts.setdefault((group["episode"], group["position"]), []).append(group)
            result.extend(self.replay_sections(plan, only_missing=False))
            result.extend(
                ["## 关联任务与其他演出", "", "以下按任务配置单列，已在录像带展示的战斗原文不再重复。", ""]
            )
        if plan.milestones:
            route = []
            for point in plan.milestones:
                mission = point["mission"]
                name = self.quests[mission].get("name") or self.title(mission)
                if self.detail:
                    name += f"（旅程 `{point['node']}`，步骤 `{point['step']}`）"
                route.append(name)
            result.extend(["**旅程中的委托顺序**　" + " → ".join(route), ""])
        if self.detail and plan.reward:
            reward = plan.reward
            required = reward["quest"]
            target = self.title(required) if required in keys else "整条任务"
            result.extend(
                [
                    f"旅程奖励 `{reward['end']}` 的条件 `{reward['condition']}` 要求完成{target} `{required}`。此条件只说明奖励进度。",
                    "",
                ]
            )
        episode_gates = {}
        joins = {edge["next"]: edge for edge in plan.handoffs}
        for eid in plan.episodes:
            if eid in self.index.steps and (q := gate(self.index.steps[eid])):
                episode_gates.setdefault(q, []).append(self.index.episodes[eid]["name"])
        played = set()
        for pos, track in enumerate(plan.tracks, 1):
            if len(plan.tracks) > 1:
                window = self.index.diagnostics.get("epilogue_route", {}).get("window")
                if window and (track == window["segment"] or window["step"] in track):
                    label = "插叙 · 雨果的任务线" if track == window["segment"] else "主线与后续插曲"
                    hint = "主线检查雨果的任务是否完成，切换视角的精确时点仍待核实。"
                    if self.anchors and self.side and self.index.diagnostics.get("epilogue_sequence", {}).get("windows"):
                        hint += f"[从晚宴后的插叙开始顺读](Chapter070-route-{self.side}.md#route-4070116)"
                    result.extend([f"## {label}", "", hint, ""])
                else:
                    result.extend([f"## 独立任务链 {pos}（与其他链的先后未核定）", ""])
            last = None
            last_title = None
            for offset, key in enumerate(track, 1):
                step = self.index.steps[key]
                if step["parent"] != last or offset == 1:
                    last = step["parent"]
                    name = step["parent_name"] or "关联步骤"
                    if name != last_title or self.detail:
                        result.extend([f"## {name}", ""])
                    last_title = name
                    if self.detail and step["activation"]["terms"]:
                        result.extend([f"起始条件　`{step['activation']['expression']}`", ""])
                    if self.detail and (edge := joins.get(key)):
                        witness = (
                            "旅程节点 " + " → ".join(map(str, edge["journey"]))
                            if edge["journey"]
                            else "同一资源组 " + "、".join(map(str, edge["resource_groups"]))
                        )
                        result.extend(
                            [
                                f"承接 `{edge['previous']}`，条件 `{edge['condition']}` 要求 "
                                f"`{edge['requires']}` 达到状态 3。{witness}。",
                                "",
                            ]
                        )
                result.extend(self.step(key, f"{offset:02d} · "))
                played.update((f["id"], tuple(p["nodes"])) for f, p in self.index.incoming(key))
                for title in episode_gates.get(key, []):
                    result.extend([f"*回放《{title}》的解锁条件指向这一步。*", ""])
        if plan.junctions:
            result.extend(
                [
                    "## 任务分叉与汇合",
                    "",
                    "下列连接由前后两个步骤互相印证。同一侧的多个目标之间没有规定先后，也无法据此判断需要完成几个。",
                    "",
                ]
            )

            def label_step(k):
                name = self.title(k)
                if self.anchors:
                    return f"[{name}](#{task_anchor(k)})"
                return name + (f" `{k}`" if self.detail else "")

            for connection in plan.junctions:
                peers = "、".join(label_step(k) for k in connection["peers"])
                if n := connection["outside"]:
                    peers += f"（另有 {n} 个目标未列入本章）"
                target = label_step(connection["step"])
                result.extend(
                    [f"- {peers} → {target}" if connection["field"] == "previous" else f"- {target} → {peers}", ""]
                )
        if plan.branches:
            result.extend(
                [
                    "## 分支任务补读",
                    "",
                    "这里保留与前文有直接连接的任务段。分支编号只供查找，实际走过哪一条仍待核实。",
                    "",
                ]
            )
            for number, branch in enumerate(plan.branches, 1):
                result.extend([f"### 分支 {number} · {self.title(branch[0])}", ""])
                for pos, k in enumerate(branch, 1):
                    result.extend(self.step(k, f"{pos:02d} · "))
        if plan.resumed:
            result.extend(
                [
                    "## 继续剧情所关联的任务段",
                    "",
                    "按任务内部的前后连接排列。入口由继续剧情提示和完成条件共同确定。",
                    "",
                ]
            )
            for group in plan.resumed:
                for pos, key in enumerate(group, 1):
                    result.extend(self.step(key, f"{pos:02d} · "))
        if plan.supplements:
            result.extend(
                [
                    "## 同录像带资源组的其他任务段",
                    "",
                    "这些步骤来自与本章共用资源的任务配置，部分属于幕间或其他路线。每段内部沿用任务连接，段落之间没有核实先后。",
                    "",
                ]
            )
            for number, branch in enumerate(plan.supplements, 1):
                label = self.index.steps[branch[0]]["parent_name"] or self.title(branch[0])
                result.extend([f"### 补读 {number} · {label}", ""])
                for pos, k in enumerate(branch, 1):
                    result.extend(self.step(k, f"{pos:02d} · "))
        if plan.independent:
            result.extend(["## 单列任务 · 未纳入连续任务链" if plan.junctions else "## 独立触发 · 位置未定", ""])
        for key in plan.independent:
            incoming = {(f["id"], tuple(p["nodes"])) for f, p in self.index.incoming(key)}
            if incoming and incoming <= played:
                if self.anchors:
                    result.extend([f'<a id="{task_anchor(key)}"></a>', ""])
                label = f"`{key}` " if self.detail else ""
                result.extend([f"- {label}{self.title(key)}与前面的步骤共用推进路径，只展示一次。", ""])
            else:
                result.extend(self.step(key, ""))
        result.extend(self.optional(keys, story[0]["chapter"]))
        if self.detail or self.context or self.tape_first:
            result.extend(city_chats(self, keys))
        if self.lines is not None or self.detail or self.context:
            result.extend(in_level_reading(self, field_cues, chapter=True))
        if plan.related and (self.detail or self.context):
            result.extend(["## 复用本章文本的其他任务", "", "章节归属尚未印证，以下任务未计入顺读。", ""])
            for key in plan.related:
                step = self.index.steps[key]
                title = step["parent_name"] or self.title(key)
                result.append(f"- {title} `{key}`")
            result.append("")
        if plan.episodes and not self.tape_first:
            result.extend(["## 回放目录", "", "每节内沿用回放条目顺序。解锁条件只标记关联任务。", ""])
            result.extend(self.replay_sections(plan, only_missing=True))
        if not keys and not plan.episodes:
            raise ValueError("本章没有可定位的触发或回放，仍可用 preview 查看原文目录")
        return result

    def replay_sections(self, plan: Chapter, *, only_missing: bool) -> list[str]:
        result = []
        last_tape = None
        for eid in plan.episodes:
            episode = self.index.episodes[eid]
            if (tape := episode.get("tape")) and tape["id"] != last_tape:
                last_tape = tape["id"]
                suffix = f" `{last_tape}`" if self.detail else ""
                header = f"录像带 · {tape_title(episode)}"
                result.extend([(f"## {header}" if self.tape_first else f"**{header}**") + suffix, ""])
            result.extend(self.episode(eid, only_missing=only_missing))
        return result


def lookup_view(view: View, lookup: list[str], *, predecessors: tuple[CityPrerequisite, ...] = (),
                conversation=None, assignment=None) -> list[str]:
    """Keep the whole branch at every distinct script entry, including reused questions."""
    result, scripts, printed, shown = [], {}, set(), set()
    matches = {}
    if view.detail or view.context:
        for group in comparisons(view.index, tokens=lookup).values():
            matches.update((v["media"], v) for v in group)
    for token in lookup:
        context = {}
        if view.lines is not None and len(lookup) == 1:
            for prior in predecessors:
                if view.side not in prior.routes or not view.index.media[prior.previous]["lines"]:
                    continue
                lines = view.dialogue(prior.previous, label="这条路径的前置对白")
                if lines:
                    context[prior.step, prior.graph, prior.node] = lines
        location = sequence_location(view.index, token) if view.context or view.detail else None
        comparison = None
        if len(lookup) == 1 and assignment:
            comparison = detour_context(view, assignment)
        result.extend(
            references(view.index, token, view.title, view.side, view.detail, shown, prior_dialogue=context,
                       reading_window=location, replay_note=view.replay_note, assignment=comparison)
        )
        if match := matches.get(token):
            note = comparison_note(match, view.title, view.index.episodes, detail=view.detail)
            result.extend([f"> 任务范围对照　{note} 只能用于核查，尚无发起此对话的脚本调用。", ""])
        if view.context or view.detail:
            for key, step in view.index.steps.items():
                if (pair := step.get("city_departure")) and token in (pair["media"], pair["encounter"]):
                    result.extend([travel_note(key, pair, view.title, detail=view.detail), ""])
                if case := step.get("city_reading"):
                    for cue in related_scenes(case):
                        if token == cue["media"]:
                            result.extend([reverse_note(key, cue, view.detail), ""])
            if location:
                result.extend(sequence_note(view, location, token))
        if view.detail or view.context and view.lines:
            result.extend(action_evidence(view, view.index.media[token], detail=view.detail))
        if view.lines is None:
            continue
        if conversation and len(lookup) == 1 and token in conversation["media"]:
            result.extend(conversation_text(view, conversation))
            continue
        item = view.index.media[token]
        registered = item.get("registry_only")
        if item.get("dialogue"):
            if registered:
                alias = next((t for t, other in scripts.items() if same_dialogue(item, other)), None)
                if alias:
                    result.extend([f"*两条视角的脚本和原文均与 `{alias}` 一致。*", ""])
                    continue
                if not printed.isdisjoint(item["lines"]):
                    result.extend(["*此入口与前文共用部分原文，按本入口的跳转另列。*", ""])
            scripts[token] = item
        omit = printed if registered and not item.get("dialogue") else None
        result.extend(view.dialogue(token, omit=omit))
        printed.update(row["line_id"] for row in reading(item, view.lines, view.side))
    return result


def _tracked_view(view: View, target: dict, sources: list[str]) -> list[str]:
    name = _literal(_text(target["name"], view.side))
    parts = [f"## 能追踪《{name}》的主城对话", ""]
    if "objective" in target:
        objective = _literal(_text(target["objective"], view.side))
        source = f" `{target['first_step']}`" if view.detail else ""
        parts.extend([f"**起始目标**　{objective}{source}", ""])
    parts.extend(
        [
            "选中对应分支后，对话脚本会写入追踪目标。接取时间、当前进度和对话开始条件仍需另行核实。",
            "",
            *lookup_view(view, sources),
        ]
    )
    return parts


def _compare_encounters(view, matches):
    if not matches:
        return []
    result = [
        "## 相邻任务与待定位对话",
        "",
        "以下只对照交谈对象和任务进度，尚未确认哪一步发起对话。多个入口可能互斥，列举顺序不代表播放顺序。",
        "",
    ]
    notes = set()
    for ordinal, match in enumerate(matches, 1):
        note = comparison_note(match, view.title, view.index.episodes, detail=view.detail)
        if note not in notes:
            result.extend([note, ""])
            notes.add(note)
        token = match["media"]
        label = f"对话入口 {ordinal}"
        if view.detail or view.lines is None:
            label += f"　`{token}`"
        if view.lines is None:
            result.extend([f"**{label}**", ""])
        else:
            result.extend(view.dialogue(token, label=label))
        if view.detail or view.lines:
            result.extend(action_evidence(view, view.index.media[token], detail=view.detail))
    return result


def _compare_special(view, tokens):
    if not tokens:
        return []
    result = ["## 独家视界 · 任务对照", "", "以下按本步目标查找。尚未确认任务会直接启动对应对白。", ""]
    if len(tokens) > 1:
        result.extend(["这些脚本可能共用选项。这里分别列出，顺序未定。", ""])
    seen = set()
    for i, token in enumerate(tokens, 1):
        item = view.index.media[token]
        match = item["special_comparison"]
        detail = special_comparison_note(match, detail=view.detail)
        point = special_progress(view.index, item["special_tape"]).get(match["step"], {})
        when = special_reference(view.index, point, detail=view.detail)
        if (detail, when) not in seen:
            result.extend([detail + (when + "。" if when else ""), ""])
            seen.add((detail, when))
        label = comparison_label(match) + (f" {i}" if len(tokens) > 1 else "")
        if view.detail or view.lines is None:
            label += f"　`{token}`"
        if view.lines is None:
            result.extend([f"**{label}**", ""])
        else:
            result.extend(view.dialogue(token, label=label))
    return result


def notice_text(rows, *, detail=False):
    return [
        "## 牧羊人的首次晋升通知", "",
        "*私信另列，收到它的具体时机待核实。*", "",
        *(s.replace("{NICKNAME}", "（绳网昵称）") for s in letter_text(rows, detail=detail)),
        "*牧羊人最后发来一张表情。*", "",
    ]


def _notice(reader, order, detail):
    if not order or "mission" not in order or not reader.has_member(MESSAGES):
        return []
    rows = [r for r in reader.rows(MESSAGES) if r["thread_id"] == "90201"]
    if not (notice := promotion_notice(rows)):
        return []
    lines = notice_text(notice, detail=detail)
    if detail:
        lines.extend(["私信组 `90201` 的 1.1 至 2.4 记录列出 `10020243` 和 `19900101`。"
                      "2.5 起两项引用均移除，不能据此确定发信条件。", ""])
    return lines


def _routes(rows):
    return {s: {r["line_id"]: r for r in select_route(rows, s)} for s in ("F", "M")}


def _comparison(index, quests, tokens, rows):
    if len(tokens) == 1 and tokens[0] in DETOUR_MEDIA:
        return comparison_location(index, quests, tokens[0], _routes(rows))
    return None


def _line_view(reader, index, quests, line, route, evidence, context, dialogue) -> str:
    match = resolve_line(reader, index, line, context=context, evidence=evidence)
    conversation = query_conversation(reader, index, quests, match.rows, match.conversation) if dialogue else None
    parts = [f"# 原文定位 · `{match.source['line_id']}`", ""]
    if not match.tokens:
        if route and match.source.get("selected_variant") not in (None, route):
            raise ValueError(f"原文行 {line} 未出现在{_SIDES[route]}视角，请核对主角路线")
        if (context or evidence) and (cargo := cargo_location(index, quests, source=match.source)):
            _, step = cargo
            view = View(index, quests, route, evidence, context, None)
            parts.extend([*detour_context(view, step), f"《{quests[10010002]['name']}》中的货箱事件与"
                          f"“{view.title(1001000201)}”的目标条件相符。"
                          "这行文字的播放时机待核实。", ""])
            if dialogue:
                parts.extend(line_text([match.source], side=route))
            return "\n".join(parts).rstrip()
        notes = [
            m
            for m in index.media.values()
            if m.get("script_note", {}).get("kind") == "unregistered" and line in note_ids(m)
        ]
        if notes:
            for item in notes:
                parts.extend([f"*未登记的同名脚本中有此原文。演出 `{item['id']}` 未配置这份脚本。*", ""])
                if evidence:
                    (path,) = item["script_note"]["scripts"]
                    parts.extend([f"`{path}`", ""])
        else:
            parts.extend(["*未找到引用这行文字的演出。无法从同场景内的其他行推断播放位置。*", ""])
        if dialogue:
            parts.extend(line_text([match.source], side=match.source.get("selected_variant")))
        return "\n".join(parts).rstrip()
    position = match.occurrence
    nearby = [t for t in (position.previous, position.following) if t] if position else []
    if match.required:
        nearby.append(match.required.previous)
    nearby.extend(p.previous for p in match.city_alternatives)
    threads = read_threads(reader, (index.media[t] for t in [*match.tokens, *nearby])) if dialogue else {}
    assignment = _comparison(index, quests, match.tokens, match.rows) if context or evidence else None
    found = False
    for side in (route,) if route else ("F", "M"):
        tokens, selected = match.project(index, side)
        if not tokens:
            continue
        found = True
        view = View(index, quests, side, evidence, context, selected if dialogue else None, threads=threads)
        parts.extend([f"## {_SIDES[side]}视角", ""])
        if isinstance(match.required, CityPrerequisite):
            prior = match.required
            if side in prior.routes:
                suffix = f"（{mode_evidence(index.steps[prior.step], prior.graph)}）" if evidence else ""
                parts.extend([f"> {view.title(prior.step)}{suffix}。要先等前一段对白结束，还可能有其他条件。", ""])
                if dialogue and index.media[prior.previous]["lines"]:
                    parts.extend(["### 主城任务中的前置对白", "", *view.dialogue(prior.previous)])
        elif prior := match.required:
            mission = quests[prior.mission].get("name") or view.title(prior.mission)
            name = view.label(prior.previous)
            previous = "前一组行进对白" if name == "行进对白" else name
            subject = "这组行进对白" if tokens[0].startswith("ongoing:") else "这段对话"
            parts.extend(
                [
                    f"> 委托《{mission}》 · {view.title(prior.step)}。战斗 `{prior.battle}` 中，{subject}要等{previous}结束后才可能触发。中间可能还有其他操作。",
                    "",
                ]
            )
            if dialogue and index.media[prior.previous]["lines"]:
                parts.extend(["### 战斗中的前置演出", "", *view.dialogue(prior.previous, label=name)])
        if dialogue and position and nearby:
            name = index.episodes[position.episode]["name"]
            if position.battle:
                parts.extend(
                    [
                        f"> 所查原文出现在战斗 `{position.battle}` 中，位于回放《{name}》下列两项之间。箭头标出原文。",
                        "",
                    ]
                )
            else:
                parts.extend([f"> 前后内容限回放《{name}》的相邻条目。箭头标出所查原文。", ""])
            if position.previous:
                parts.extend(
                    ["### 回放上一项", "", *view.dialogue(position.previous, label=view.label(position.previous))]
                )
        parts.extend(lookup_view(view, tokens, predecessors=match.city_alternatives, conversation=conversation,
                                 assignment=assignment))
        if dialogue and position and position.following:
            parts.extend(
                ["### 回放下一项", "", *view.dialogue(position.following, label=view.label(position.following))]
            )
    if not found:
        raise ValueError(f"原文行 {line} 未出现在{_SIDES[route]}视角，请核对主角路线")
    return "\n".join(parts).rstrip()


def _assignment_rows(reader, index, tokens):
    need = {line for t in tokens for line in index.media[t]["lines"]}
    rows = [r for file in ("story.jsonl", "supplement.jsonl", "extra.jsonl") if need
            for r in reader.rows(file) if r["line_id"] in need]
    if len(rows) != len(need) or {r["line_id"] for r in rows} != need:
        raise ValueError("独立委托引用的原文不完整或有重复")
    return rows


def _assignment(reader, index, quests, path, route, dialogue, context, evidence, *,
                focus=None, single=False, related=None, access=None):
    parent = index.steps[path[0]]["parent"]
    progress = detour_progress(index, quests, path)
    routes, linked, letters = {}, {}, {}
    chats = None
    if dialogue:
        steps = {k: index.steps[k] for k in path if not single or k == focus}
        tokens = set(detour_sources(index, path)) | memory_tokens(steps.values())
        routes = _routes(_assignment_rows(reader, index, tokens))
        linked = detour_dialogue(index, quests, path, routes)
        if any("partner_invite" in step or "partner_visit" in step for step in steps.values()):
            letters = read_letters(reader, steps, quests)
            chats = visit_chats(reader, index)
    parts = [f"# {quests[parent]['name']} · 独立委托", ""]
    if access is not None:
        parts.extend([f"**所查菜单**　`AccessConfig {access}` → 《{quests[parent]['name']}》", ""])
    for side in ("F", "M") if dialogue and not route else (route,):
        if side:
            parts.extend([f"## {_SIDES[side]}视角", ""])
        view = View(index, quests, side, evidence, context, routes.get(side), story_reading=True,
                    letters=letters, visit_chats=chats)
        if related:
            if quests[related]["kind"] in (3, 4):
                parts.extend([f"**所查委托**　《{quests[related]['name']}》 · {view.resume_label(related)}", ""])
            else:
                kind = "空洞目标" if quests[related]["kind"] == 2 else "会面目标"
                parts.extend([f"**所查{kind}**　{view.resume_label(related)}", ""])
        if single:
            parts.extend(detour_context(view, focus))
        elif focus in path:
            parts.extend([f"**所查目标**　第 {path.index(focus) + 1} 步 · {view.title(focus)}", ""])
        parts.extend(detour_text(view, path, progress, linked, only=focus if single else None,
                                 hollow=related, access=access))
        if single:
            parts.extend(goal_context(view, focus))
            parts.extend(preview_progress(view, focus))
    return "\n".join(parts).rstrip()


def playback(
    source: Path,
    *,
    chapter: str | None = None,
    quest: int | None = None,
    access: int | None = None,
    episode: int | None = None,
    tape: int | None = None,
    tapes: bool = False,
    battle: int | None = None,
    opening: bool = False,
    media: str | None = None,
    line: str | None = None,
    scene: str | None = None,
    family: str | None = None,
    route: str | None = None,
    evidence: bool = False,
    gaps: bool = False,
    dialogue: bool = False,
    context: bool = False,
    sequence: bool = False,
) -> str:
    if (
        sum(x is not None for x in (chapter, quest, access, episode, media, line, tape, battle))
        + int(tapes)
        + int(opening)
        != 1
    ):
        raise ValueError("请指定一个章节、任务、菜单、录像带、回放、战斗、开场、演出或原文行")
    if (scene and not chapter) or (family and not scene):
        raise ValueError("请使用 --chapter 和 --scene 共同指定文本场景")
    if sequence:
        if (chapter != "Chapter070" and quest is None and access is None) or not route or scene or gaps:
            raise ValueError("--sequence 请指定尾音下章节、任务或独立委托，以及 --route F 或 M")
        dialogue = True
    if gaps and (not chapter or scene or context or evidence):
        raise ValueError("--gaps 请与 --chapter 合用，可附加 --dialogue 和 --route")
    if route not in _SIDES:
        raise ValueError("请选择哲（M）或铃（F）")
    members = [_QUESTS, *(f"lore/{p}" for p in ALL_FILES.values())]
    compare = (context or evidence) and (media in DETOUR_MEDIA or scene is not None)
    if chapter or dialogue or line is not None or compare:
        members.append("story.jsonl")
    if dialogue or line is not None or compare:
        members.extend(["supplement.jsonl", "extra.jsonl", MESSAGES])
    if dialogue and (quest is not None or access is not None):
        members.append(AGENT_AUDIT)
    reader = CorpusReader(source, *members)
    index = read_playback(reader.rows, reader.manifest.get("playback", {}), input_files=reader.manifest.get("files", {}))
    if tapes:
        return tape_list(index)
    episode_ids = [episode] if episode is not None else []
    if opening:
        episode_ids = opening_episodes(index.legacy, index.episodes)
        if not episode_ids:
            raise ValueError("当前包缺少可核对的开场流程")
    if battle is not None and f"battle:{battle}" not in index.legacy:
        raise ValueError(f"查无旧版战斗配置 {battle}")
    if tape is not None:
        episode_ids = tape_groups(index).get(tape, [])
        if not episode_ids:
            raise ValueError(f"查无录像带 {tape}，请使用 --tapes 查看目录")
    quests = {r["id"]: r for r in reader.rows(_QUESTS)}
    if access is not None:
        if not (menu := menu_location(index, access)):
            raise ValueError(f"未找到唯一指向独立委托的菜单 AccessConfig {access}")
        quest = menu["parent"]
    nested = linked_objective(index, quests, quest) if quest is not None else None
    if nested and (sequence or (nested[1] in (225020102, 225040107, 225040110)
                                and f"mission:{quest}" not in index.legacy)):
        path, step = nested
        return _assignment(reader, index, quests, path, route, dialogue, context or sequence, evidence, focus=step,
                           single=not sequence, related=quest)
    entry = index.steps.get(quest, {})
    focused = (context or evidence) and entry.get("parent") in ROOTS and entry.get("parent") != 2250501 and not (
        entry.get("legacy") or entry.get("partner_invite") or entry.get("partner_visit")
    )
    parent = entry.get("parent") if (sequence or focused) and entry else quest
    if parent in ROOTS:
        if not (path := detour_path(index, quests, parent)):
            raise ValueError(f"独立委托 {parent} 的任务顺序未核实")
        return _assignment(reader, index, quests, path, route, dialogue, context or sequence, evidence, focus=quest,
                           single=focused and not sequence, access=access)
    independent = []
    if quest is not None and (context or evidence) and not sequence:
        notes, thread = letter_context(index, quests, reader, quest, dialogue=dialogue, detail=evidence)
        if notes:
            if quest == 40420:
                path = customer_path(index, quests)
                goals = " → ".join(_text(quests[k]["target"], route) for k in path)
                independent.extend([f"**任务目标**　{goals}", ""])
            for note in notes:
                independent.extend([note, ""])
            if thread:
                independent.extend(letter_text(thread["route"], detail=evidence))
            if quest in ISOLATED or quest == 1301010020:
                label = quests[quest]["target"] or "月城柳的私信条件"
                return "\n".join([f"# {label}", "", *independent]).rstrip()
    if sequence:
        tokens = sequence_sources(index)
        check_objectives(index)
        need = {line for t in tokens for line in index.media[t]["lines"]}
        corpus = {r["line_id"]: r for m in ("story.jsonl", "supplement.jsonl", "extra.jsonl")
                  for r in reader.rows(m) if r["line_id"] in need}
        verify_epilogue(index, corpus)
        support = verify_sequence(index, corpus)
        selected = {r["line_id"]: r for r in select_route(list(corpus.values()), route)}
        view = View(
            index, quests, route, False, True, selected, story_reading=True,
            threads=read_threads(reader, (index.media[t] for t in tokens)),
        )
        rows = list(sequence_rows(index, {route: selected}, support))
        return sequence_page(view, rows, evidence=evidence, focus=quest).rstrip()
    if line is not None:
        return _line_view(reader, index, quests, line, route, evidence, context, dialogue)
    mapping = index.legacy.get(f"mapping:{quest}")
    mission_id = mapping["mission"] if mapping else quest
    mission = quest is not None and f"mission:{mission_id}" in index.legacy
    visit = related_visit(index, quest, context) if not mission else None
    tracking = []
    tracked = {}
    parent_links = None
    parent_recording = None
    if quest is not None and not mission:
        # A parent listed in a tracking menu does not own the dialogue.
        # Reverse lookup also works from a verified first step in context mode.
        entry = index.steps.get(quest)
        parent = entry.get("parent") if entry else quest
        if (
            parent
            and (not entry or (context or evidence) and entry.get("offset") == 0)
            and quest_name(quests, parent)
        ):
            tracked = tracking_target(index, quests, parent)
            if not entry or tracked.get("first_step") == quest:
                tracking = tracking_sources(index, parent, route)
        if not entry and not visit and not tracking:
            parent_links = parent_gates(index, quests)
            if parent_recording := parent_links.get(quest):
                episode_ids = list(parent_recording.episodes)
        if not entry and not tracking and not visit and not parent_recording:
            if independent:
                return "\n".join([f"# {quests[quest]['name']}", "", *independent]).rstrip()
            if (context or evidence) and (page := unassigned_page(View(index, quests, route, evidence, context, None), quest)):
                return page
            raise ValueError(f"查无步骤触发配置 {quest}")
    if episode is not None and episode not in index.episodes:
        raise ValueError(f"查无回放 {episode}")
    lookup = []
    if media is not None:
        if media not in index.media:
            raise ValueError(f"查无演出引用 {media}")
        lookup = [media]
    if scene:
        lookup = scene_media(index, SceneKey(chapter, family or "GalGame", scene))
        if not lookup:
            raise ValueError(f"场景 {chapter} / {scene} 未关联到演出")
    plan = chapter_plan(index, chapter) if chapter and not lookup else None
    if gaps:
        chapter_rows = [r for r in reader.rows("story.jsonl") if r["chapter"] == chapter]
        if not chapter_rows:
            raise ValueError(f"查无主线章节 {chapter}")
        return gaps_report(index, plan, chapter_rows, route, dialogue)
    story = []
    selected = None
    local_cues = {}
    predecessors = city_predecessors(index, media) if media and context and dialogue else ()
    matches = []
    related = []
    travel = None
    previous_travel = None
    previous_replays = []
    rescue = {}
    staged = []
    conversation = None
    assignment = None
    if quest in index.steps and not mission and (context or evidence):
        staged = [r["media"] for r in index.diagnostics.get("season_staging", {}).get("records", ()) if r["step"] == quest]
        for token, item in index.media.items():
            if item.get("rescue_context", {}).get("step") == quest:
                rescue.setdefault(quest, []).append(token)
        travel = index.steps[quest].get("city_departure")
        if context:
            prior = index.steps[quest].get("city_path", {}).get("previous", ())
            if len(prior) == 1:
                previous_travel = index.steps.get(prior[0], {}).get("city_departure")
                if previous_travel and previous_travel["following"] != quest:
                    previous_travel = None
                if previous_travel:
                    case = index.steps[prior[0]].get("city_reading", {})
                    previous_replays = [
                        cue["media"] for cue in case.get("scenes", ()) if cue["role"] == "replay"
                    ]
        matches = comparisons(index, focus=quest).get(quest, [])
        related = [t for t, m in index.media.items() if m.get("special_comparison", {}).get("step") == quest]
    if dialogue:
        keys = plan.keys(index) if plan else []
        if visit:
            keys = list(visit)
        elif quest in index.steps and not mission:
            keys = [quest, *(x["id"] for x in index.steps[quest]["subquests"])]
            if context:
                keys.extend(step_keys(index.steps[quest]))
                keys.extend(visit_context(index.steps[quest]))
        tokens = {
            t for key in keys for event in events(index, key) for t in (*event.calls, *event.conditional_calls)
        }
        tokens.update(t for key in keys for t in step_calls(index, key, context=context))
        if quest in index.steps and not mission and (context or evidence):
            tokens.update(c["media"] for key in keys for c in related_scenes(index.steps[key].get("city_reading", {})))
        tokens.update(memory_tokens(index.steps[k] for k in keys))
        if plan:
            tokens.update(v["media"] for v in task_dialogue(index, keys))
            if index.legacy:
                hits = archive_matches(index, plan.episodes, keys)
                tokens.update(
                    t
                    for group in between_entries(index, plan.episodes, hits)
                    for c in group["calls"]
                    for t in c["tokens"]
                )
        elif not context:
            local_cues = requested_dialogue(index, keys, event=battle, mission=mission_id if mission else None)
            tokens.update(r["media"] for batch in local_cues.values() for r in batch)
        missions = {
            ref["mission"] for key in keys for ref in index.steps[key].get("legacy", ()) if "mission" in ref
        }
        if mission:
            missions.add(mission_id)
        for target in missions:
            for board in [False, True] if context else [False]:
                tokens.update(
                    t for item in groups(index.legacy, target, board=board) for t in item.visible(context)
                )
        if battle is not None:
            tokens.update(legacy_battle(index.legacy, battle).visible(context))
        start = opening_episodes(index.legacy, index.episodes) if plan else []
        if opening or (start and plan.episodes[: len(start)] == start):
            tokens.update(
                "perform:" + row["value"]
                for row in procedure(index.legacy)
                if row["kind"] == 2 and "perform:" + row["value"] in index.media
            )
        tokens.update(lookup)
        if compare and len(lookup) == 1:
            tokens.update(comparison_sources(index, lookup[0]))
        sources = ()
        if route and context and (quest is not None or len(lookup) == 1):
            sources = conversation_sources(index, quest=quest, token=lookup[0] if lookup else None)
            tokens.update(sources)
        tokens.update(p.previous for p in predecessors if route in p.routes)
        tokens.update(tracking)
        tokens.update(m["media"] for m in matches)
        tokens.update(related)
        tokens.update(rescue.get(quest, ()))
        tokens.update(staged)
        if travel:
            tokens.add(travel["media"])
        if previous_travel:
            tokens.add(previous_travel["media"])
            tokens.update(previous_replays)
        if context:
            tokens.update(opt.token for opt in optional_calls(index, keys, chapter, side=route))
        if plan or context or evidence:
            tokens.update(ref["media"] for k in keys for ref in index.steps[k].get("city_clues", ()))
        for eid in plan.episodes if plan else episode_ids:
            tokens.update(x["media"] for x in index.episodes[eid]["entries"] if x["media"])
        line_ids = {line for t in tokens for line in index.media[t]["lines"]}
        for t in tokens:
            if "dialogue_gap" in index.media[t]:
                line_ids.update(note_ids(index.media[t]))
        rows = []
        for member in ("story.jsonl", "supplement.jsonl", "extra.jsonl"):
            if not line_ids and member != "story.jsonl":
                break
            for row in reader.rows(member):
                if member == "story.jsonl" and row["chapter"] == chapter:
                    story.append(row)
                if row["line_id"] in line_ids:
                    rows.append(row)
                    line_ids.remove(row["line_id"])
        if line_ids:
            raise ValueError(f"演出引用了 {len(line_ids)} 条缺失的原文")
        conversation = query_conversation(reader, index, quests, rows, sources)
        if compare:
            assignment = _comparison(index, quests, lookup, rows)
        selected = {r["line_id"]: r for r in select_route(rows, route)}
    elif compare and len(lookup) == 1 and (sources := comparison_sources(index, lookup[0])):
        assignment = _comparison(index, quests, lookup, _assignment_rows(reader, index, sources))
    elif plan:
        story = [r for r in reader.rows("story.jsonl") if r["chapter"] == chapter]
    view = View(index, quests, route, evidence, context, selected, local_cues=local_cues, rescue_scenes=rescue,
                parent_links=parent_links)
    if dialogue:
        view.threads = read_threads(reader, (index.media[t] for t in tokens))
        view.letters = read_letters(reader, {k: index.steps[k] for k in keys}, quests)
        if quest is not None and any("partner_visit" in index.steps[k] for k in keys):
            view.visit_chats = visit_chats(reader, index)
    if episode_ids:
        # A single-episode view still needs the previous episode of the
        # same tape to verify a battle suffix that crosses the boundary.
        scope = episode_ids
        if episode is not None and (tid := index.episodes[episode].get("tape_id")):
            scope = tape_groups(index).get(tid, scope)
        view.matches = archive_matches(index, scope, list(index.steps))
    if opening:
        parts = opening_view(view, episode_ids)
    elif battle is not None:
        parts = [
            f"# 战斗 {battle} · {_SIDES[route]}视角",
            "",
            *boundaries(view, legacy_battle(index.legacy, battle)),
        ]
    elif mission:
        name = quests[quest].get("name") or view.title(quest)
        parts = [f"# {name} · {_SIDES[route]}视角", ""]
        if mapping:
            parts.extend(
                [f"> 委托 `{quest}` 映射到 `{mission_id}`。下列演出属于映射目标，原版本的实际路线待核实。", ""]
            )
        parts.extend(mission_view(view, mission_id))
        parts.extend(view.recordings_for(mission_id))
        if nested and (context or evidence):
            parts.extend(detour_notes(view, nested[1]))
        if conversation and conversation.get("mission", {}).get("step") == mission_id:
            parts.extend(["## 第一章幕间 · 晋升前后的主城对白", "", *conversation_text(view, conversation)])
    elif lookup:
        parts = [f"# 演出来源 · {_SIDES[route]}视角", ""]
        if scene:
            parts.extend([f"{chapter} / {family or 'GalGame'} / {scene} · 以下按引用列出，顺序见各条路径。", ""])
        parts.extend(lookup_view(view, lookup, predecessors=predecessors, conversation=conversation, assignment=assignment))
    elif visit:
        parent = index.steps[visit[1]]["partner_visit"]["parent"]
        parts = [f"# {quests[parent]['name']} · {_SIDES[route]}视角", "", *visit_page(view, visit, quest)]
    elif tracking and quest not in index.steps:
        parts = [f"# 任务追踪 · {_SIDES[route]}视角", "", *_tracked_view(view, tracked, tracking)]
    elif parent_recording:
        parts = [f"# {quest_name(quests, quest)} · {_SIDES[route]}视角", "", *parent_page(view, parent_recording)]
    elif quest is not None:
        step = index.steps[quest]
        keys = [quest, *(s["id"] for s in step["subquests"])]
        linked = []
        if context and (info := step.get("city_resume")):
            keys.extend(step_keys(step))
            for n, group in enumerate(info["segments"], 1):
                linked.extend([f"## 关联任务段 {n}", ""])
                for pos, key in enumerate(group, 1):
                    linked.extend(view.step(key, f"{pos:02d} · "))
        elif context or evidence:
            for owner, item in index.steps.items():
                if (window := item.get("city_window")) and quest in (window["after"], window["active"]):
                    linked.extend(["## 同一进度内的独立任务", "", *view.step(owner, "")])
                elif (
                    item.get("city_window")
                    and (overlap := window_comparison(index, quests, owner))
                    and quest in overlap["steps"]
                ):
                    linked.extend(["## 复用相关文字的独立任务", "", *view.step(owner, "")])
                if quest not in step_keys(item):
                    continue
                scope = (
                    "本步"
                    if item["city_resume"]["scope"] == "step" and item["city_resume"]["target"] == quest
                    else "本步所属任务段"
                )
                linked.extend(
                    [f"{scope}与「{view.title(owner)}」`{owner}` 的完成条件相关。", "", *view.resume_info(item)]
                )
        if context or evidence:
            linked.extend(detour_notes(view, quest))
            linked.extend(goal_context(view, quest))
            linked.extend(preview_progress(view, quest))
            if len(staged) > 1:
                linked.extend(["*同一站位有多段对白，未确认选用条件或播放先后。*", ""])
            for token in staged:
                linked.extend(stage_notes(index, token, view.title, evidence))
                linked.extend(view.dialogue(token, label=token if evidence else None))
        clues = step.get("city_clues", ())
        departure = (
            (context or evidence)
            and keys == [quest]
            and len(clues) == 1
            and any(action.get("departure") for action in clues[0]["actions"])
        )
        parts = [
            f"# {step['parent_name'] or '任务演出'} · {_SIDES[route]}视角",
            "",
            *(travel_dialogue(view, prior[0], previous_travel) if previous_travel else []),
            *(
                line for token in previous_replays
                for line in view.dialogue(token, label=f"出发后、会合前的回放 · {view.label(token)}")
            ),
            *(
                view.step(step["partner_visit"]["invitation"], "邀约 · ")
                if context and "partner_visit" in step
                else []
            ),
            *view.step(quest, "", departure=departure, paired=bool(conversation)),
            *(objective_context(view, quest) if context or evidence else []),
            *(
                view.step(step["partner_invite"]["meeting"], "会面 · ")
                if context and "partner_invite" in step
                else []
            ),
            *view.recordings_for(quest),
            *(["## 主城对白补读", "", *conversation_text(view, conversation)] if conversation else
              city_chats(view, keys) if (context or evidence) and not departure else []),
            *view.optional(keys, None),
            *linked,
            *(travel_dialogue(view, quest, travel) if travel and not step.get("city_reading") else []),
            *_compare_encounters(view, matches),
            *_compare_special(view, related),
            *(_tracked_view(view, tracked, tracking) if tracking else []),
        ]
    elif episode_ids:
        first = index.episodes[episode_ids[0]]
        heading = tape_title(first) if first.get("tape") else "回放目录"
        parts = [f"# {heading} · {_SIDES[route]}视角", ""]
        if tape is not None:
            parts.extend(["> 按录像带目录分节，每节内保留回放配置的先后。解锁任务与实际触发点分开标注。", ""])
        for eid in episode_ids:
            parts.extend(view.episode(eid))
    else:
        if not story:
            raise ValueError(f"查无主线章节 {chapter}")
        parts = view.chapter(plan, story)
    if quest is not None:
        parts.extend(_notice(reader, conversation, evidence))
        if context or evidence:
            parts.extend(entry_notes(view, quest))
    if independent:
        parts.extend(["## 另有私信 · 月城柳", "", *independent])
    if dialogue and not route:
        parts[2:2] = ["> 双主角原文合并展示。指定 --route F 或 --route M 可按铃或哲的视角跟随对话分支。", ""]
    return "\n".join(parts).rstrip()
