"""The trust events of every agent, in the order of the trust levels that open them."""

from __future__ import annotations

import re
from collections import defaultdict

from ..clean import catalog_text
from ..filecfg import MessageFields as M
from .season_book import UNUSED, for_side
from .stories import Story, StoryIndex, unscripted

ARCHIVE = "lore/agents/dialogue-audit.jsonl"
_LETTER = re.compile(r"LetterGroupID:(\d+)")
_LEAD = "取得这名代理人之后按信赖等级逐级开放。依据是游戏的信赖等级表，表里每一级写着一个升级任务，有的还有观影邀约。什么时候能做取决于玩家何时取得代理人，与主线的先后未确认。"
_BOTH = "升级任务和观影邀约同属这一级，两件事谁先谁后未确认。"
_CHATS = "以下现场对话由任务脚本调用，或按编号里带的任务号对应到这个任务。能同时核对两者的 6 段全部相符。几段之间按编号排，没有脚本证明这就是先后。"
_MATCHED = "以下现场对话是按任务目标和对白内容对应到这个任务的，没有脚本或编号直接证明。括号里是最接近的目标，可能差一步。"
_SHORT = "取得代理人之后按信赖等级逐级开放（页内有每一级的次序）。与主线的先后未确认。"
_REST_AT = "街头闲谈、邀约散步等其他对白没有固定先后，收在代理人档案 lore/agents 里。"
_PARTS = "任务内的私信、剧情场景和现场对话分开列出，彼此的先后以上面目标的次序为准。"
_LISTED = "以下内容登记在这名代理人的回忆列表里，按列表的次序排，没有查到对应的信赖等级。"
_SILENT = "没有查到属于这个任务的对白。"
_REST = "以下对话没有查到对应的任务，按编号列出。编号不等于剧情先后，不能当作顺序依据。"


def letter_threads(rows) -> dict[int, list[dict]]:
    result = defaultdict(list)
    for row in rows:
        result[int(row["thread_id"])].append(row)
    return dict(result)


def archive_rows(rows) -> dict[str, list[dict]]:
    """The lines that the agent archive keeps, by scene. Bubbles and greetings on the street are left there."""
    scenes = defaultdict(list)
    for row in rows:
        if row["scope"] == "PartnerTalk" and row["family"] in {"GalGame", "Chat"} and row["retained"]:
            scenes[row["scene"]].append({**row, "line_id": row["source_key"], "chapter": row["event_tag"]})
    return dict(scenes)


class TrustBook:
    """One agent from one point of view."""

    def __init__(self, stories: StoryIndex, partner: dict, archive: dict[str, list[dict]],
                 threads: dict[int, list[dict]], lines: dict[str, dict], side: str):
        self.stories = stories
        self.partner = partner
        self.archive = archive
        self.threads = threads
        self.lines = lines
        self.side = side
        self.key = f"trust-{partner['avatar']}"
        self.item = Story(self.key, "trust", f"与{partner['agent']}的信赖事件", (partner["group"],) if partner["group"] else ())
        self.place = (10**7, partner["partner"]), _SHORT
        self.rows: list[dict] = []
        self.own = defaultdict(list)
        for row in stories.rows.get(partner["group"], ()) if partner["group"] else ():
            self.own[row["scene"]].append(row)
        self.story = [r for rows in self.own.values() for r in rows]
        self.used: set[str] = set()
        self.unused = unscripted(self.story)
        self.loose: list[dict] = []
        self.played = defaultdict(set)
        for token, quests in stories.players.items():
            for quest in quests:
                self.played[quest].add(token.partition(":")[2])

    def _scene(self, key: str) -> list[dict]:
        if key in self.own:
            rows = [self.lines[r["line_id"]] for r in self.own[key] if r["line_id"] in self.lines]
        else:
            rows = self.archive.get(key, ())
        return [r for r in rows if self.side in ((r.get("perform") or {}).get("sides") or "FM")]

    def _print(self, scene: str, basis: str) -> list[str]:
        rows = self._scene(scene)
        drafts = self.unused if scene in self.own else unscripted(rows)
        self.loose.extend(r for r in rows if r["line_id"] in drafts and r not in self.loose)
        rows = [r for r in rows if r["line_id"] not in self.used | drafts]
        if not rows:
            return []
        if scene not in self.own:
            self.story.extend(rows)
        self.used.update(r["line_id"] for r in rows)
        self.rows.append(dict(chapter=self.key, route=self.side, position=len(self.rows) + 1, kind="trust", media=[],
                              lines=[r["line_id"] for r in rows], basis=basis, scene=scene))
        return _dialogue(rows, self.side)

    def _goals(self, quest: int) -> list[str]:
        result = []
        for key in self.stories.children.get(quest, ()):
            row = self.stories.quests.get(key) or {}
            target, text = (" ".join(catalog_text(for_side(row.get(k) or "", self.side)).split()) for k in ("target", "description"))
            if target or text:
                result.append((f"目标「{target}」" if target else "") + ("：" if target and text else "") + text)
        return list(dict.fromkeys(result))

    def _letters(self, quest: int) -> list[str]:
        """The private messages that the steps of a quest ask to read, in the order of the steps."""
        result = []
        for key in self.stories.children.get(quest, ()):
            terms = self.stories.index.steps[key]["completion"]["terms"]
            for number in dict.fromkeys(int(m[1]) for t in terms if (m := _LETTER.search(t.get("arguments") or ""))):
                if rows := self.threads.get(number):
                    target = " ".join(catalog_text(for_side((self.stories.quests.get(key) or {}).get("target") or "", self.side)).split())
                    result.extend([f"### 私信 · {target or number}", "", *_letter(rows, self.side)])
        return result

    def _title(self, quest: int, role: str) -> str:
        return f"{role}《{name}》" if (name := self.stories.name(quest)) else f"{role}（没有查到名称）"

    def _jobs(self):
        """Every quest with its heading, its scenes and its chats: the ladder first, then what only the memories list."""
        ladder = [(level, role, level[key]) for level in self.partner["levels"]
                  for role, key in (("升级任务", "upgrade"), ("观影邀约", "movie")) if level[key]]
        known = {q for *_, q in ladder}
        other = dict.fromkeys(s["quest"] for s in self.partner["scenes"] if s["quest"] and s["quest"] not in known)
        for level, role, quest in [*ladder, *((None, "任务", q) for q in other)]:
            scenes = [s for s in self.partner["scenes"] if s["quest"] == quest]
            chats = sorted(k for k in self.archive if k in self.played[quest] or _numbered(k, quest))
            title = self._title(quest, role)
            yield level, f"信赖 {level['level']} 级 · {title}" if level else title, quest, scenes, chats

    def page(self) -> str:
        side = {"F": "铃", "M": "哲"}[self.side]
        result = [f"# {self.item.label} · {side}视角", "", f"> {_LEAD}", ""]
        for level, title, quest, scenes, chats in self._jobs():
            result.extend([f"## {self.item.label} · {title}", ""])
            if not level:
                result.extend([f"> {_LISTED}", ""])
            elif level["upgrade"] and level["movie"]:
                result.extend([f"> {_BOTH}", ""])
            result.extend([*(f"- {t}" for t in self._goals(quest)), ""])
            parts = [self._letters(quest)]
            parts.append([v for s in scenes if (t := self._print(s["scene"], "trust_level"))
                          for v in (f"### 剧情场景{_named(s)}", "", *t)])
            talks = [v for c in chats for v in self._print(c, "trust_number")]
            parts.append(["### 现场对话", "", f"> {_CHATS}", "", *talks] if talks else [])
            matched = [(m, t) for m in self.partner.get("chats", ()) if m["quest"] == quest and (t := self._print(m["scene"], "trust_text"))]
            parts.append(["### 现场对话（按内容对应）", "", f"> {_MATCHED}", "", *(v for m, t in matched for v in (f"（{m['target']}）", "", *t))] if matched else [])
            if not any(parts):
                result.extend([f"> {_SILENT}", ""])
            elif sum(map(bool, parts)) > 1:
                result.extend([f"> {_PARTS}", ""])
            result.extend(v for part in parts for v in part)
        listed = [(s, t) for s in self.partner["scenes"] if not s["quest"] and (t := self._print(s["scene"], "trust_list"))]
        if listed:
            result.extend([f"## {self.item.label} · 回忆里的其他场景", "", f"> {_LISTED}", ""])
            for scene, text in listed:
                result.extend([f"### 剧情场景{_named(scene)}", "", *text])
        rest = [(s, t) for s in sorted(self.own) if (t := self._print(s, "chat_number"))]
        if rest:
            result.extend([f"## {self.item.label} · 没有对应任务的对话", "", f"> {_REST}", ""])
            for scene, text in rest:
                result.extend([f"### 场景 {scene}", "", *text])
        if self.loose:
            rows = {r["line_id"]: r for r in self.loose}
            result.extend([f"## {self.item.label} · 脚本没有引用的文本", "", f"> {UNUSED}", "", *_dialogue(rows.values(), self.side)])
            self.rows.append(dict(chapter=self.key, route=self.side, position=len(self.rows) + 1, kind="unscripted", media=[],
                                  lines=list(rows), basis="unscripted", scene=""))
        return "\n".join(result).rstrip() + "\n"

    def outline(self) -> list[str]:
        result = [f"## {self.item.label} · 剧情脉络", "", f"> {_LEAD}", ""]
        for level, title, quest, scenes, _ in self._jobs():
            note = _LISTED if not level else _BOTH if level["upgrade"] and level["movie"] else ""
            result.extend([f"### {title}", "", *([note, ""] if note else []), *(f"- {t}" for t in self._goals(quest))])
            result.extend(f"- 剧情场景{_named(s)}" + self._intro(s) for s in scenes)
            result.append("")
        if listed := [s for s in self.partner["scenes"] if not s["quest"]]:
            result.extend(["### 回忆里的其他场景", "", _LISTED, "", *(f"- 剧情场景{_named(s)}{self._intro(s)}" for s in listed), ""])
        result.extend([_REST_AT, ""])
        return result

    def _intro(self, scene: dict) -> str:
        text = next((r["scene_intro"] for r in self.own.get(scene["scene"], ()) if r.get("scene_intro")), "")
        return f"：{' '.join(for_side(text, self.side).split())}" if text else ""


def _dialogue(rows, side: str) -> list[str]:
    result = []
    for row in rows:
        speaker = f"**{row['speaker']}**　" if row.get("speaker") else "（选项）" if row["line_type"] == "option" else ""
        result.extend([speaker + " ".join(for_side(row["text"], side).split()), ""])
    return result


def _letter(rows: list[dict], side: str) -> list[str]:
    """One thread by its sections. A reply names the section it leads to, as some answers are never seen together."""
    sections = {r["section"] for r in rows}
    result, section = [], None
    for row in sorted(rows, key=lambda r: r["config_id"]):
        if row["section"] != section and len(sections) > 1:
            section = row["section"]
            result.extend([f"〔第 {section} 段〕", ""])
        text = {r["role"]: " ".join(for_side((r.get("text_variants") or {}).get(side, r["text"]), side).split())
                for r in row["references"] if r["status"] == "text"}
        if "message" in text:
            jump = row["config_row"].get(M.NEXT_34)
            result.extend([f"**{row['sender'] or '未署名'}**　{text['message']}" + (f"（接第 {jump} 段）" if jump in sections else ""), ""])
        for n, field in ((1, M.NEXT_1_34), (2, M.NEXT_2_34)):
            if option := text.get(f"option_{n}"):
                jump = row["config_row"].get(field)
                reply = text.get(f"reply_{n}")
                result.extend([f"（回复）{option}" + (f" → {reply}" if reply and reply != option else "")
                               + (f"（接第 {jump} 段）" if jump in sections else ""), ""])
    return result


def _numbered(scene: str, quest: int) -> bool:
    """330401302 is the second talk of quest 12054013. Agents after them only count their talks."""
    return len(scene) == 9 and scene.startswith("330") and f"1205{scene[3:7]}" == str(quest)


def _named(scene: dict) -> str:
    return f"「{scene['title']}」" if scene["title"] else f" {scene['scene']}"
