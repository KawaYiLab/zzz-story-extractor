"""One continuous page per chapter and protagonist, for seasons two and three."""

from __future__ import annotations

import re
from collections import Counter, defaultdict
from functools import cached_property

from .outcomes import continuation_notes
from .plan import events
from .presentation import event_label, passages
from .season_order import Sequence, chapter_sequence, scene_links, step_media
from .stories import scene_number, unscripted

_SIDES = {"F": "铃", "M": "哲"}
_SIDED = re.compile(r"哲视角：(.*) / 铃视角：(.*)")
# The server stores each second-level section separately, so each repeats this.
_UNPLACED = "以下对白属于本章，但没有查到触发它们的任务步骤，不能按排列顺序当作剧情先后。"
_CONTINUE = "**继续任务**"
_CLUES = {
    "number_clue": ("编号指向", "委托名只来自资源编号，不代表发生在该委托中。"),
    "text_clue": ("内容接近", "委托名是从对白内容认出来的，抽查约九成相符，不代表先后。"),
}
UNUSED = "这些行只在文本表里，所在场景的演出脚本没有引用它们，可能是改稿前的台词。不能当作游戏里出现过的对白引用。"
_FOLD = re.compile(r"<details><summary>(.*)</summary>")
_QUEST = re.compile(r"perform:8(\d{4})\d{4}")
_KINDS = (
    ("现场对话", {"Chat", "GalGame"}),
    ("行进对白", {"Ongoing"}),
    ("气泡", {"Bubble"}),
)


def quest_clue(token: str) -> int | None:
    """Several chapters write the parent quest into nine-digit performance IDs."""
    match = _QUEST.fullmatch(token)
    return int("4" + match[1]) if match else None


def reliable_clues(index, steps) -> bool:
    """Only trust the numbering in chapters whose known calls agree with it."""
    votes = Counter()
    for key in steps:
        for token in step_media(index, key):
            if clue := quest_clue(token):
                votes[clue == index.steps[key]["parent"]] += 1
    return votes[True] >= 5 and votes[True] >= 9 * votes[False]


def for_side(text: str | None, side: str) -> str | None:
    """Titles and scene outlines of the two protagonists are stored in one text."""
    match = _SIDED.fullmatch(text or "")
    return match[1 if side == "M" else 2] if match else text


class SeasonBook:
    def __init__(self, view, plan, story: list[dict], sequence: Sequence | None = None, links=None, matches=()):
        self.view = view
        self.index = view.index
        self.plan = plan
        self.story = story
        self.chapter = story[0]["chapter"]
        self.unused = unscripted(story)
        self.sequence = sequence or chapter_sequence(self.index, plan)
        # Printed once, at the first step whose scene has it.
        self.optional = defaultdict(list)
        self.links = scene_links(self.index, self.sequence.steps, self.chapter) if links is None else links
        for token, keys in self.links.items():
            self.optional[keys[0]].append(token)
        self.names = {}
        self.where = {}
        for eid in plan.episodes:
            episode = self.index.episodes[eid]
            for pos, entry in enumerate(episode["entries"]):
                if entry["media"]:
                    self.names.setdefault(entry["media"], self.title(entry.get("name")))
                    self.where.setdefault(entry["media"], (eid, pos))
        view.replay = set(self.where)
        view.chapter_scope = True
        outlines = {(r["family"], r["scene"]): r["scene_intro"] for r in story if r.get("scene_intro")}
        self.outlines = {}
        for token, item in self.index.media.items():
            keys = [(s["family"], s["scene"]) for s in item.get("scenes") or () if s["chapter"] == self.chapter]
            if found := next((outlines[k] for k in keys if k in outlines), None):
                self.outlines[token] = " ".join(for_side(found, view.side).split())
        self.printed = set()
        self.rows = []
        # Scenes that no script ties to a step, with the quest their dialogue is about.
        groups = {r["chapter"] for r in story}
        self.near = {(m["group"], m["family"], m["scene"]): m["quest"] for m in matches if m["group"] in groups}
        self.quest = None
        self.section = None

    def record(self, kind: str, tokens: list[str], **values) -> None:
        lines = [k for t in tokens for k in self.index.media[t]["lines"] if k in self.view.lines]
        self.rows.append(
            dict(chapter=self.chapter, route=self.view.side, position=len(self.rows) + 1, kind=kind, media=tokens,
                 lines=lines, **values)
        )

    def title(self, name: str | None) -> str | None:
        return for_side(name, self.view.side)

    def episode(self, eid: int) -> str:
        return self.index.episodes[eid]["name"]

    def play(self, token: str, heading: str = "###") -> list[str]:
        """Print a performance once. Empty effects such as fades are not part of the reading."""
        item = self.index.media[token]
        if token in self.printed or not item["lines"] and item["kind"] != "Video":
            return []
        name = self.names.get(token)
        if not item["lines"] and not name:
            return []
        body = self.view.dialogue(token, label=None if item["lines"] else f"《{name}》")
        if not body:
            return []
        self.printed.add(token)
        self.view.shown.add(token)
        outline = [f"> 梗概（游戏的场景提纲，不是台词）：{self.outlines[token]}", ""] if token in self.outlines else []
        if token not in self.where:
            return [*outline, *body]
        eid, pos = self.where[token]
        entry = self.index.episodes[eid]["entries"][pos]
        note = f"> 回放《{self.episode(eid)}》第 {pos + 1} 段"
        if entry.get("description"):
            note += "。" + " ".join(entry["description"].split())
        return [f"{heading} 《{name or '未命名'}》", "", note, "", *outline, *body]

    def heading(self, key: int) -> list[str]:
        step = self.index.steps[key]
        if step["parent"] == self.quest:
            return []
        self.quest = step["parent"]
        name = step["parent_name"] or "关联任务"
        if name == self.section:
            # One commission can be split into several parents with the same name.
            return []
        self.section = name
        return [f"## {name}", ""]

    def scenes(self, key: int, entries) -> tuple[list[str], list[str]]:
        result, tokens = [], []
        sections = passages(self.index, key, False, self.view.side, replay=set())
        moved = set(self.sequence.elsewhere.get(key, ()))
        routes = [p for p in sections if p.first.role == "completion" and any(n["calls"] for n in p.nodes)]
        # Completing a step replaces its scene, so what can be heard beside it belongs before that.
        ending = next((n for n, p in enumerate(sections) if p.first.role == "completion"), len(sections))
        for number, section in enumerate(sections):
            if number == ending:
                result.extend(self.nearby(key, tokens))
            conditions = continuation_notes(section, self.index.media, self.view.lines, self.view.side)
            body = []
            for node in section.nodes:
                for token in node["calls"]:
                    if token in moved:
                        moved.discard(token)
                        body.extend([f"*这一步也会播放《{self.names.get(token) or '未命名'}》，原文按回放顺序列在别处。*", ""])
                    elif token not in self.sequence.elsewhere.get(key, ()):
                        if text := self.play(token, "####"):
                            tokens.append(token)
                            body.extend(text)
                if body and (note := conditions.get(node["id"])):
                    body.extend([f"**继续条件**　{note}", ""])
            if body and len(routes) > 1 and section.first.role == "completion":
                body[:0] = [f"*{event_label(section.first)}*", ""]
            result.extend(body)
        for entry in entries:
            # The other protagonist can own the call.
            if entry.media and (text := self.play(entry.media, "####")):
                tokens.append(entry.media)
                result.extend(text)
        if ending == len(sections):
            result.extend(self.nearby(key, tokens))
        if result[-2:] == [_CONTINUE, ""]:
            del result[-2:]
        return result, tokens

    def aside(self, key: int) -> tuple[list[str], list[str]]:
        """What the people, objects and areas in the scene of this step can say."""
        groups, tokens = defaultdict(list), []
        for token in sorted(self.optional.get(key, ()), key=lambda t: len(self.links[t])):
            if token not in self.where and (text := self.play(token)):
                tokens.append(token)
                groups[self.links[token][-1]].extend(text)
        result = []
        for last, text in groups.items():
            if last != key:
                first, end = self.view.title(key), self.view.title(last)
                span = f"从「{first}」到「{end}」期间都可能出现" if first != end else "接下来几步都可能出现"
                result.extend([f"*{span}：*", ""])
            result.extend(text)
        return ["**场景对白**　*由场景中的人物、物件或区域触发，不推进任务，可能不出现，先后未确认。*", "", *result] if result else [], tokens

    def nearby(self, key: int, tokens: list[str]) -> list[str]:
        own = set(step_media(self.index, key))
        extra = []
        for event in events(self.index, key):
            if event.role == "nearby" and event.path.get("route") in (None, self.view.side):
                for token in event.calls:
                    if token not in own and token not in self.where and (text := self.play(token)):
                        tokens.append(token)
                        extra.extend(text)
        return ["**同场对白**　*不推进任务，彼此先后未确认。*", "", *extra, _CONTINUE, ""] if extra else []

    def step(self, key: int, entries=()) -> tuple[list[str], list[str]]:
        step = self.index.steps[key]
        head = self.view.progress(key, step)
        body, tokens = self.scenes(key, entries)
        for child in step["subquests"]:
            text, more = self.step(child["id"])
            if text:
                body.extend([f"**子任务**　{self.view.title(child['id'])}", "", *text])
                tokens.extend(more)
        return [*head, *body], tokens

    def closing(self, quest: int | None) -> list[str]:
        """What else belongs to a quest, printed after its last step. Chapters list theirs on the page of unplaced dialogue."""
        return []

    def _resembles(self, line: str) -> int | None:
        return self.near.get(self._scenes.get(line))

    @cached_property
    def _scenes(self) -> dict[str, tuple]:
        return {r["line_id"]: (r["chapter"], r["family"], r["scene"]) for r in self.story}

    def unmet(self) -> list[dict]:
        """Matches whose quest the page never came to, which means that the list no longer fits the data."""
        return [dict(group=k[0], family=k[1], scene=k[2], quest=q) for k, q in self.near.items() if q not in self.quests]

    @cached_property
    def quests(self) -> dict[int, str]:
        """Every quest of the chapter in order, those that nothing joins to the route at the end."""
        apart = [k for k in self.plan.keys(self.index) if k in self.view.quests] if self.near else []
        return {self.index.steps[k]["parent"]: self.index.steps[k]["parent_name"] for k in [*self.sequence.steps, *apart]}

    def _range(self, item) -> str:
        first, last = self.view.title(item.after), self.view.title(item.before)
        text = "以下按回放顺序排列" if len(item.entries) > 1 else "以下一段按回放顺序排在这里"
        if item.after == item.before:
            return f"*{text}，与「{first}」相邻。*"
        return f"*{text}，发生在「{first}」至「{last}」之间，未确认对应哪个目标。*"

    def main(self) -> list[str]:
        result, targets = [], []

        def flush():
            if targets:
                result.extend(["**任务目标**　" + " → ".join(targets), ""])
                targets.clear()

        ends = {self.index.steps[i.step]["parent"]: n for n, i in enumerate(self.sequence.items) if i.step is not None}
        for number, item in enumerate(self.sequence.items):
            if item.step is None:
                flush()
                body, tokens = [], []
                for entry in item.entries:
                    if entry.media and (text := self.play(entry.media)):
                        body.extend(text)
                        tokens.append(entry.media)
                if body:
                    result.extend([*([self._range(item), ""] if item.after else []), *body])
                    self.record("replay", tokens, basis=item.basis, after=item.after, before=item.before)
                continue
            body, tokens = self.step(item.step, item.entries)
            side, loose = self.aside(item.step)
            body.extend(side)
            if self.index.steps[item.step]["parent"] != self.quest and ends.get(self.quest, number) < number:
                if rest := self.closing(self.quest):
                    flush()
                    result.extend(rest)
            if heading := self.heading(item.step):
                flush()
                result.extend(heading)
            title = self.view.title(item.step)
            if not body:
                if "无目标文字" not in title:
                    targets.append(title)
                self.record("target", [], basis=item.basis, step=item.step, quest=self.quest)
                continue
            flush()
            result.extend([f"### {title}", "", *body])
            # Interface guides have text of their own but no dialogue.
            kind = "step" if tokens else "target" if loose else "guide"
            self.record(kind, tokens, basis=item.basis, step=item.step, quest=self.quest)
            if loose:
                self.record("optional", loose, basis="scene_link", step=item.step, quest=self.quest)
        flush()
        return [*result, *self.closing(self.quest)]

    def others(self) -> list[str]:
        """Task segments that no verified link joins to the route."""
        used = set(self.sequence.steps)
        result = []
        for key in self.plan.keys(self.index):
            if key in used or key not in self.view.quests:
                continue
            body, tokens = self.step(key)
            if tokens:
                quest = self.index.steps[key]["parent_name"]
                result.extend([f"### {quest + ' · ' if quest else ''}{self.view.title(key)}", "", *body])
                self.record("separate_step", tokens, basis="unconnected", step=key, quest=self.index.steps[key]["parent"])
        for quest in dict.fromkeys(self.index.steps[k]["parent"] for k in self.plan.keys(self.index)):
            result.extend(self.closing(quest))
        return ["## 未接入任务链的步骤", "", "这些步骤有对白，但没有查到它们与前文任务的先后。", "", *result] if result else []

    def unplaced(self) -> list[str]:
        own = {r["line_id"] for r in self.story if r["line_id"] in self.view.lines} - {k for r in self.rows for k in r["lines"]}
        groups = defaultdict(list)
        listed = {k for t in self.printed for k in self.index.media[t]["lines"]}
        trusted = reliable_clues(self.index, self.sequence.steps)
        parents = self.quests
        for token, item in sorted(self.index.media.items()):
            if token in self.printed or listed.issuperset(own.intersection(item["lines"])):
                continue
            kind = next((name for name, kinds in _KINDS if item["kind"] in kinds), "其他")
            clue, basis = quest_clue(token) if trusted else None, "number_clue"
            if not parents.get(clue):
                clue = next((q for k in item["lines"] if k in own and (q := self._resembles(k)) in parents), None)
                basis = "text_clue" if parents.get(clue) else "none"
            groups[kind, clue if basis != "none" else None, basis].append(token)
        result = []
        # Several quests in a row may share a name, and they share a heading too.
        shared = list(dict.fromkeys(parents.values()))
        order = {k: (shared.index(name), n) for n, (k, name) in enumerate(parents.items())}
        last = (len(order), 0)
        names = [name for name, _ in _KINDS] + ["其他"]
        previous, count = None, 0
        for (kind, clue, basis), tokens in sorted(
            groups.items(), key=lambda p: (names.index(p[0][0]), order.get(p[0][1], last)[0], p[0][2], order.get(p[0][1], last))
        ):
            title = f"未定位 · {kind}" + (f" · {_CLUES[basis][0]}《{parents[clue]}》" if clue else "")
            if title != previous:
                count = 0
            body, used = [], []
            for token in tokens:
                if text := self.play(token):
                    used.append(token)
                    count += 1
                    listed.update(self.index.media[token]["lines"])
                    body.extend([f"**片段 {count}**", "", *text])
            if used:
                note = _UNPLACED + (_CLUES[basis][1] if clue else "")
                result.extend(body if title == previous else [f"## {title}", "", f"> {note}", "", *body])
                previous = title
                self.record("unplaced", used, basis=basis, quest=clue)
        silent = defaultdict(lambda: defaultdict(list))
        for row in self.story:
            if row["line_id"] in own - listed - self.unused:
                clue = self._resembles(row["line_id"])
                silent[clue if parents.get(clue) else None][row["family"], row["scene"]].append(row)
        for clue, scenes in sorted(silent.items(), key=lambda p: order.get(p[0], last)):
            title, note = "未定位 · 没有演出记录的原文", _UNPLACED
            if clue:
                title, note = f"{title} · {_CLUES['text_clue'][0]}《{parents[clue]}》", note + _CLUES["text_clue"][1]
            if title != previous:
                result.extend([f"## {title}", "", f"> {note}", ""])
                previous = title
            for rows in scenes.values():
                for row in rows:
                    row = self.view.lines[row["line_id"]]
                    speaker = f"**{row['speaker']}**　" if row.get("speaker") else ""
                    result.extend([speaker + " ".join(row["text"].split()), ""])
                result.extend(["---", ""])
            self.rows.append(
                dict(chapter=self.chapter, route=self.view.side, position=len(self.rows) + 1, kind="unplaced", media=[],
                     lines=[r["line_id"] for rows in scenes.values() for r in rows],
                     basis="text_clue" if clue else "none", quest=clue)
            )
        return result

    def leftovers(self) -> list[str]:
        """Printed apart so that nobody quotes them as something a player can see."""
        listed = {k for r in self.rows for k in r["lines"]}
        rows = [r for r in self.story if r["line_id"] in self.unused - listed and r["line_id"] in self.view.lines]
        if not rows:
            return []
        result = ["## 脚本没有引用的文本", "", f"> {UNUSED}", ""]
        scenes = defaultdict(list)
        for row in rows:
            scenes[row["scene"]].append(self.view.lines[row["line_id"]])
        for scene, lines in sorted(scenes.items(), key=lambda p: scene_number(p[0])):
            result.extend([f"### 场景 {scene}", ""])
            for row in lines:
                result.extend([(f"**{row['speaker']}**　" if row.get("speaker") else "") + " ".join(row["text"].split()), ""])
            self.rows.append(
                dict(chapter=self.chapter, route=self.view.side, position=len(self.rows) + 1, kind="unscripted", media=[],
                     lines=[r["line_id"] for r in lines], basis="unscripted", scene=scene)
            )
        return result

    def pages(self) -> dict[str, str]:
        """Keep dialogue without a known place out of the continuous page."""
        side = self.view.side
        label = f"{self.story[0]['chapter_label']} · {_SIDES[side]}视角"
        main = [
            f"# {label}",
            "",
            "> 正文按任务顺序和游戏回放顺序合并。标出《》的是回放收录的剧情，其余为现场对白。",
            "",
            *self.main(),
            *self.others(),
        ]
        result = {f"{self.chapter}-{side}.md": main}
        if rest := [*self.unplaced(), *self.leftovers()]:
            result[f"{self.chapter}-other-{side}.md"] = [f"# {label} · 未定位的对白", "", *rest]
        for name, text in result.items():
            text = [_FOLD.sub(r"**\1**", v) for v in text if v != "</details>"]
            result[name] = "\n".join(text).rstrip() + "\n"
        return result


