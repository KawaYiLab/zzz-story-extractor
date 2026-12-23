"""One page per story outside the main chapters, and the table that lists all of them.

The page uses the same evidence as the chapters. Two things differ. Most of these stories have no replay, so their
quests follow the conditions that open them. Scenes whose scripts have left the client keep the order of their own
numbers, which is stated every time.
"""

from __future__ import annotations

import re
from collections import defaultdict
from functools import cached_property

from .plan import Chapter, chapter_plan
from .season_book import SeasonBook, for_side
from .season_order import Item, Sequence, chapter_sequence, scene_links
from .season_outline import _PLACED, _list, goal
from .stories import RELEASES, Gate, Story, StoryIndex, scene_number

# Of the story scenes whose order is known, the numbers agree for every pair in agent, special and side stories
# and for 59 of 64 pairs in events. Chats agree far less often, so their numbers are never used.
_BY_NUMBER = "以下场景没有查到触发它们的任务，按场景编号排列。能核对先后的同类场景里，编号与实际先后基本一致，但这不是游戏给出的顺序。"
_CHATS = "以下对话没有查到触发它们的任务，按编号列出，方便对照任务目标。编号不等于剧情先后，不能当作顺序依据。"
# Blind checks with chats: the step was right too rarely, the quest in 50 of 50 scenes. Story scenes had no check of
# their own, and those of the main line were right in 12 of 14, so there the quest stays a clue.
_BY_TEXT = "没有脚本说明这些对白在哪一步，属于这个任务是从内容认出来的，任务内的先后未确认。以下按编号列出，不代表先后。"
_NEAR = "内容接近《{name}》"
_NEAR_NOTE = "标「内容接近」的，任务是从内容认出来的线索，准确率没有检验过，不能当作归属。"
_APART = {"chat_number", "unscripted"}
_ELSEWHERE = "另有 {count} 段现场对话没有查到触发它们的任务，先后未确认，在原始场景里能搜到（分组 {groups}）。"
_STATES = {1: "接取", 2: "达成", 3: "完成"}


def gate_text(stories: StoryIndex, gates: list[Gate]) -> str:
    """The quests a commission waits for, by the names a player sees."""
    parts = defaultdict(list)
    for gate in gates:
        target = stories.parent(gate.quest)
        name = stories.name(target) or stories.name(gate.quest)
        if not name:
            continue
        label = stories.chapter(target) if target in stories.rank else None
        text = f"{_STATES.get(gate.state, '推进')}{'主线' if label else ''}《{name}》" + (f"（{label}）" if label else "")
        if text not in parts[gate.any_of]:
            parts[gate.any_of].append(text)
    return "，".join(filter(None, ("、".join(parts[False]), " 或 ".join(parts[True]))))


def outer_gates(stories: StoryIndex, quest: int) -> list[Gate]:
    """One commission can be split into quests that share a name. Waiting for the previous part says nothing."""
    name = stories.name(quest)
    return [g for g in stories.gates(quest) if not name or stories.name(stories.parent(g.quest)) != name]


def position(stories: StoryIndex, story: Story) -> tuple[tuple, str]:
    """Where the story opens beside the main line, as a sort key and a sentence."""
    places = {q: p for q in story.quests if (p := stories.place(q))}
    versions = list(RELEASES)
    if not places:
        version = story.version or (story.between or ("",))[0]
        rank = versions.index(version) if version else len(versions)
        order = 10**6, rank, story.quests[0] if story.quests else 10**9, story.key
        clue, ahead = stories.said(story), stories.awaits(story)
        if clue or ahead:
            # after everything with a condition, in the order of the chapters the texts speak of
            order = 10**5 + stories.chapters.index((clue or ahead)["chapter"]) - (0 if clue else 0.5), *order[1:]
            return order, "没有查到它的开启条件。" + _said(clue) + _ahead(ahead) + _release(story)
        return order, "与主线的先后未确认：没有查到它的开启条件。" + _release(story)
    opened = opening(stories, story, places)
    first = places[opened[0]]
    last = max(places.values(), key=lambda p: p.order)
    text = f"{_STATES.get(first.state, '推进')}主线《{stories.name(first.quest)}》（{first.chapter}）后开放。"
    if names := between(stories, story, opened[0]):
        text += f"另外还要先完成{names}。"
    if last.quest != first.quest:
        text += f"后面的任务要到{_STATES.get(last.state, '推进')}主线《{stories.name(last.quest)}》（{last.chapter}）才开放。"
    text += "依据是任务的开启条件，只说明最早何时能玩到。"
    if opened[0] in story.matched:
        text += "任务和这些对白的对应是按编号和内容比对出来的，没有脚本直接证明。"
    clue = stories.said(story)
    if clue and stories.chapters.index(clue["chapter"]) > stories.chapters.index(first.chapter):
        text += _said(clue)
    return (first.order, last.order, story.key), text + _ahead(stories.awaits(story)) + _release(story)


_INTERLUDE = "幕间余韵"


def opening(stories: StoryIndex, story: Story, places: dict) -> list[int]:
    """The quests from the first that opens. A later part of the story inherits its place, so it is no witness for the start."""
    def later(quest: int) -> bool:
        return any(stories.parent(g.quest) in story.quests and stories.parent(g.quest) != quest for g in stories.gates(quest))

    # of two that open together, the scripts and the fewest demands decide
    return sorted(places, key=lambda q: (places[q].order, later(q), q in story.matched, bool(between(stories, story, q))))


def between(stories: StoryIndex, story: Story, quest: int) -> str:
    """Quests that stand between the main line and the story. Without them it would seem to open too early."""
    names = []
    for gate in outer_gates(stories, quest):
        target = stories.parent(gate.quest)
        if gate.any_of or target in stories.rank or target in story.quests or not (name := stories.name(target)):
            continue
        # Nearly every chapter closes with an interlude of this name, and some of them are not on the list of the main line.
        name = f"这一章的《{name}》" if name == _INTERLUDE and stories.place(target) == stories.place(quest) else f"《{name}》"
        if name not in names:
            names.append(name)
    return "".join(names[:3]) + (f"等 {len(names)} 个任务" if len(names) > 3 else "")


def _said(clue: dict | None) -> str:
    """Only a lower bound: the text knows of an event, so the story comes after it."""
    return clue and (f"文本里说到了{clue['chapter']}的事（{clue['event']}：「{clue['quote']}」），所以不早于这件事。"
            "这是按文本内容推断的，不是游戏给出的开启条件。") or ""


def _ahead(clue: dict | None) -> str:
    """An upper bound of the same kind: the text still waits for the event."""
    return clue and (f"文本里{clue['chapter']}的事（{clue['event']}：「{clue['quote']}」）还没有发生，所以早于这件事，这也是按文本内容推断的。") or ""


def _release(story: Story) -> str:
    if story.between and not story.version:
        low, high = story.between
        text = f"约 {low}" if low == high else f"约 {low} 到 {high}"
        return f"上线版本线索：{text}，是按任务编号推测的，可能差一个版本，不能当作剧情先后。"
    if not story.version:
        return ""
    return f"上线版本线索：{story.version}，同期更新的主线是{RELEASES[story.version]}。这是上线时间，不能当作剧情先后。"


def _sorted_quests(stories: StoryIndex, quests: list[int]) -> list[int]:
    """Quests after the ones they wait for. Ties keep the order of the quest log."""
    result, waiting = [], list(quests)
    needs = {q: {stories.parent(g.quest) for g in stories.gates(q)} & set(quests) - {q} for q in quests}
    while waiting:
        chosen = next((q for q in waiting if needs[q] <= set(result)), waiting[0])
        waiting.remove(chosen)
        result.append(chosen)
    return result


def story_plan(stories: StoryIndex, story: Story) -> tuple[Chapter, set[str]]:
    index = stories.index
    tokens = set().union(*(stories.group_media.get(g, set()) for g in story.groups))
    episodes = []
    if story.tape:
        for eid, episode in index.episodes.items():
            if episode.get("tape", {}).get("id") != story.tape:
                continue
            groups = [stories.owner.get(line) for e in episode["entries"] if e["media"]
                      for line in index.media[e["media"]]["lines"][:1]]
            # One recording also lists three episodes of another agent.
            if any(g in story.groups for g in groups) or not any(groups):
                episodes.append(eid)
        tokens.update(e["media"] for eid in episodes for e in index.episodes[eid]["entries"] if e["media"])
    plan = chapter_plan(index, story.key, tokens, episodes)
    quests = set(story.quests)
    # A performance can be reused by a quest of another story.
    plan.tracks = [t for t in plan.tracks if index.steps[t[0]]["parent"] in quests]
    plan.independent = [k for k in plan.independent if index.steps[k]["parent"] in quests]
    return plan, tokens


def _recorded(stories: StoryIndex, story: Story) -> dict[int, list[int]]:
    """Which quest each recording belongs to, from the table that unlocks them together."""
    return {t["quest"]: t["episodes"] for t in stories.access["tapes"] if t["tape"] == story.tape}


def _sequence(index, plan: Chapter, order: dict[int, int]) -> Sequence:
    """The replay order first. Commissions without a replay follow the conditions that open them."""
    result = chapter_sequence(index, plan)
    parent = {k: index.steps[k]["parent"] for t in result.loose for k in t}
    loose = sorted(result.loose, key=lambda t: (order[parent[t[0]]], t[0]))
    known = [order[index.steps[k]["parent"]] for k in result.steps]
    # A commission that comes before the first replayed one goes in front of it.
    before = [t for t in loose if known and order[parent[t[0]]] < min(known)]
    after = [t for t in loose if t not in before]
    result.items = [Item(k) for t in before for k in t] + result.items + [Item(k) for t in after for k in t]
    result.steps = [k for t in before for k in t] + result.steps + [k for t in after for k in t]
    result.loose = []
    return result


def story_sequence(stories: StoryIndex, story: Story, plan: Chapter) -> Sequence:
    index = stories.index
    listed = {k for t in plan.tracks for k in t}
    quests = _sorted_quests(stories, story.quests)
    order = {q: n for n, q in enumerate(quests)}
    # The other quests of the same event have no dialogue left, but their log entries tell the story.
    present = {index.steps[k]["parent"] for k in listed}
    for quest in story.quests:
        chains = defaultdict(list)
        for key in stories.children.get(quest, ()):
            if quest not in present and key not in plan.independent:
                chains[index.steps[key]["chain"]].append(key)
        plan.tracks.extend(sorted(c, key=lambda k: index.steps[k]["offset"]) for _, c in sorted(chains.items()))
    recorded = _recorded(stories, story)
    if len(recorded) < 2:
        return _sequence(index, plan, order)
    # Every quest has recordings of its own, so none of them can slip into the quest before or after.
    result = Sequence([], [], {}, [])
    left = list(plan.episodes)
    for quest in quests:
        episodes = [e for e in plan.episodes if e in recorded.get(quest, ())]
        left = [e for e in left if e not in episodes]
        tracks = [t for t in plan.tracks if index.steps[t[0]]["parent"] == quest]
        part = _sequence(index, Chapter(tracks, [], episodes), order)
        result.items.extend(part.items)
        result.steps.extend(part.steps)
        result.elsewhere.update(part.elsewhere)
    if left:
        result.items.extend(chapter_sequence(index, Chapter([], [], left)).items)
    return result


def story_links(stories: StoryIndex, story: Story, tokens: set[str], sequence: Sequence) -> dict[str, list[int]]:
    return scene_links(stories.index, sequence.steps, story.key, tokens, stories.flows_with(tokens))


class StoryBook(SeasonBook):
    """The chapter page with story names, opening conditions and scenes that only have a number."""

    def __init__(self, view, stories: StoryIndex, story: Story, plan: Chapter, tokens: set[str], sequence: Sequence, links):
        rows = [r for g in story.groups for r in stories.rows[g]]
        super().__init__(view, plan, rows, sequence, links, stories.matches)
        self.stories = stories
        self.item = story
        self.belonging = defaultdict(list)
        self.clues = {}
        for scene, quest in self.near.items():
            if scene[1] == "GalGame":
                self.clues[scene] = quest
            else:
                self.belonging[quest].append(scene)
        self.chapter = story.key
        intro = {r["line_id"]: r["scene_intro"] for r in rows if r.get("scene_intro")}
        self.outlines = {}
        for token in tokens:
            if found := next((intro[k] for k in self.index.media[token]["lines"] if k in intro), None):
                self.outlines[token] = " ".join(for_side(found, view.side).split())
        # One tape carries the titles of another agent. The quests have the right ones.
        recorded = _recorded(stories, story)
        self.episodes = {e: stories.name(q) for q, found in recorded.items() for e in found if len(recorded) > 1}
        for token, (eid, _) in self.where.items():
            if self.names.get(token) == self.index.episodes[eid]["name"] and eid in self.episodes:
                self.names[token] = self.episodes[eid]
        self.numbered = {}
        self.chat_scenes = 0
        self.page = ""
        self.gated = set()

    def episode(self, eid: int) -> str:
        return self.episodes.get(eid) or super().episode(eid)

    def heading(self, key: int) -> list[str]:
        quest = self.index.steps[key]["parent"]
        result = super().heading(key)
        if quest not in self.gated:
            self.gated.add(quest)
            if text := gate_text(self.stories, outer_gates(self.stories, quest)):
                result.extend([f"> 开启条件：{text}。", ""])
            elif result and len(self.item.quests) > 1 and not self.item.tape and not self.stories.gates(quest):
                result.extend(["> 没有查到开启条件，与前后任务的先后未确认。", ""])
        return result

    def closing(self, quest: int | None) -> list[str]:
        """Scenes whose dialogue is about this quest, though no script ties them to one of its steps."""
        known = {k for r in self.rows for k in r["lines"]} | {k for t in self.printed for k in self.index.media[t]["lines"]}
        result = []
        for wanted in sorted(self.belonging.pop(quest, ()), key=lambda s: (s[1], scene_number(s[2]))):
            rows = [r for r in self.story if (r["chapter"], r["family"], r["scene"]) == wanted
                    and r["line_id"] in self.view.lines and r["line_id"] not in known | self.unused]
            if not rows:
                continue
            body, tokens, left = [], [], {r["line_id"] for r in rows}
            for token in dict.fromkeys(t for r in rows for t in self.spoken.get(r["line_id"], ())):
                # The dialogue of the performance also shows its branches.
                if token not in self.where and left.issuperset(k for k in self.index.media[token]["lines"] if k in self.view.lines):
                    if text := self.play(token):
                        body.extend(text)
                        tokens.append(token)
                        left.difference_update(self.index.media[token]["lines"])
            body.extend(self._dialogue([r for r in rows if r["line_id"] in left], outline=not tokens))
            result.extend([f"*场景 {wanted[2]}*", "", *body])
            self.record("matched", tokens, basis="quest_text", quest=quest, scene=wanted[2])
            self.rows[-1]["lines"] = [r["line_id"] for r in rows]
        if not result:
            return []
        name = self._quest_name(quest)
        return [f"### 内容属于{f'《{name}》' if name else '这个任务'}的其他对白", "", f"> {_BY_TEXT}", "", *result]

    def _quest_name(self, quest: int) -> str:
        # Some quests carry the marks in their name.
        return self.stories.name(quest).strip("《》")

    def near_text(self, group: str, scene: str) -> str:
        """The quest a story scene seems to be about. Only a clue."""
        name = self._quest_name(quest) if (quest := self.clues.get((group, "GalGame", scene))) else ""
        return _NEAR.format(name=name) if name else ""

    def unmet(self) -> list[dict]:
        shown = {r["scene"] for r in self.rows if r["basis"] == "scene_number"}
        left = [(s, q) for q, scenes in self.belonging.items() for s in scenes]
        left.extend((s, q) for s, q in self.clues.items() if s[2] not in shown or q not in self.quests)
        return [dict(group=s[0], family=s[1], scene=s[2], quest=q) for s, q in left]

    @cached_property
    def spoken(self) -> dict[str, list[str]]:
        result = defaultdict(list)
        for token, item in self.index.media.items():
            for line in item["lines"]:
                result[line].append(token)
        return result

    def _dialogue(self, rows: list[dict], outline: bool = True) -> list[str]:
        result = []
        if outline and rows and (intro := rows[0].get("scene_intro")):
            text = " ".join(for_side(intro, self.view.side).split())
            result.extend([f"> 梗概（游戏的场景提纲，不是台词）：{text}", ""])
        for row in rows:
            row = self.view.lines[row["line_id"]]
            speaker = f"**{row['speaker']}**　" if row.get("speaker") else "（选项）" if row["line_type"] == "option" else ""
            result.extend([speaker + " ".join(row["text"].split()), ""])
        return result

    def _rows(self, kinds: set[str]) -> dict[str, list[dict]]:
        listed = {k for r in self.rows for k in r["lines"]}
        scenes = defaultdict(list)
        for row in self.story:
            if row["line_id"] in self.unused or row["line_id"] in listed:
                continue
            if row["family"] in kinds and row["line_id"] in self.view.lines:
                scenes[row["scene"]].append(row)
        return dict(sorted(scenes.items(), key=lambda p: scene_number(p[0])))

    def _numbered(self, scenes: dict[str, list[dict]], title: str, note: str, basis: str) -> list[str]:
        result, section = [], None
        for scene, rows in scenes.items():
            # Ten scenes or so share all but the last two digits.
            if (head := scene[:-2] if scene.isdigit() else "") != section:
                section = head
                result.extend([f"## {title}" + (f" · 编号 {head}xx" if head else ""), "", f"> {note}", ""])
            result.extend([f"### 场景 {scene}", ""])
            row = dict(chapter=self.chapter, route=self.view.side, position=len(self.rows) + 1, kind="numbered", media=[],
                       lines=[r["line_id"] for r in rows], basis=basis, scene=scene)
            if basis == "scene_number" and (text := self.near_text(rows[0]["chapter"], scene)):
                result.extend([f"> {text}。", ""])
                row["clue"] = self.clues[rows[0]["chapter"], "GalGame", scene]
            result.extend(self._dialogue(rows))
            self.rows.append(row)
        return result

    def by_number(self) -> list[str]:
        scenes = self._rows({"GalGame"})
        self.numbered = {scene: self.near_text(rows[0]["chapter"], scene) for scene, rows in scenes.items()}
        return self._numbered(scenes, "剧情场景", _BY_NUMBER + (_NEAR_NOTE if any(self.numbered.values()) else ""), "scene_number")

    def chats(self) -> list[str]:
        """Talks on the street that no quest calls. They get a page of their own, as nothing says when they happen."""
        chats = self._rows({"Chat", "ChatPlus", "ChatAudio"})
        self.chat_scenes = len(chats)
        return self._numbered(chats, "现场对话", _CHATS, "chat_number")

    def left(self) -> int:
        """Lines that have neither a step nor a story scene, such as street chats."""
        used = {k for r in self.rows for k in r["lines"]}
        return sum(r["line_id"] in self.view.lines and r["line_id"] not in used for r in self.story)

    def pages(self) -> dict[str, str]:
        side = {"F": "铃", "M": "哲"}[self.view.side]
        title = f"# {self.item.label} · {side}视角"
        lead = f"> {position(self.stories, self.item)[1]}"
        body, chats = [*self.main(), *self.others(), *self.by_number()], self.chats()
        result = {}
        other = [*chats, *self.leftovers()]
        if any(r["lines"] for r in self.rows if r["basis"] not in _APART):
            if self.chat_scenes:
                body.extend([f"> {_ELSEWHERE.format(count=self.chat_scenes, groups='、'.join(self.item.groups))}", ""])
            lead += "正文按任务顺序和游戏回放顺序合并，标出《》的是回放收录的剧情。"
            result[f"{self.item.key}-{self.view.side}.md"] = [title, "", lead, "", *body]
        if other:
            result[f"{self.item.key}-other-{self.view.side}.md"] = [f"{title} · 未定位的文本", "", *other]
        # Text without a known place gets no page of its own in the corpus, so nothing may point there.
        self.page = self.item.key if f"{self.item.key}-{self.view.side}.md" in result else ""
        clean = {n: [re.sub(r"<details><summary>(.*)</summary>", r"**\1**", v) for v in t if v != "</details>"]
                 for n, t in result.items()}
        return {n: "\n".join(t).rstrip() + "\n" for n, t in clean.items()}


def _speakers(books: dict[str, StoryBook]) -> list[str]:
    count = defaultdict(int)
    for row in books["F"].story:
        if name := row.get("speaker"):
            count[name] += 1
    return [n for n, _ in sorted(count.items(), key=lambda p: -p[1]) if n not in {"铃", "哲", "？？？", "???"}]


def story_outline(books: dict[str, StoryBook]) -> list[str]:
    """What happens in one story, from the quest log and the scene outlines. The pages have to be written first."""
    first = books["F"]
    stories, story = first.stories, first.item
    shown = {s: {t for r in b.rows for t in r["media"]} for s, b in books.items()}
    result = [f"## {story.label} · 剧情脉络", "", f"> {position(stories, story)[1]}", ""]
    if first.page:
        result.extend([f"完整原文见读本 {first.page}（分组 lore:playback/{first.page}）。没有提纲的场景这里只列回放说明，讲了什么要读原文。", ""])
    if cast := _speakers(books)[:12]:
        result.extend([f"出场：{'、'.join(cast)}。", ""])
    done, quest, targets = set(), None, []

    def flush():
        if targets:
            result.extend([*dict.fromkeys(targets), ""])
            targets.clear()

    intro = {(r["family"], r["scene"]): r.get("scene_intro") for r in first.story}
    for row in (r for r in first.rows if r["basis"] in _PLACED or r["kind"] == "matched"):
        step = row.get("step")
        if step is not None or row["kind"] == "matched":
            parent = row["quest"]
            if parent != quest:
                flush()
                quest = parent
                result.extend([f"### {stories.name(parent) or '关联任务'}", ""])
                notes = []
                if text := gate_text(stories, outer_gates(stories, parent)):
                    notes.append(f"开启条件：{text}。")
                if log := stories.log(parent):
                    notes.append(f"任务说明：{log}")
                if notes:
                    result.extend([" ".join(notes), ""])
            # The matched talks only bring their quest in. They have no outline.
            if step is not None and (text := goal(first.view, step)):
                targets.append(text)
        tokens = [t for t in dict.fromkeys(row["media"]) if t not in done]
        done.update(tokens)
        if scenes := _list(tokens, books, shown):
            flush()
            result.extend([*scenes, ""])
    flush()
    if first.numbered:
        result.extend(["### 只有编号的剧情场景", "", _BY_NUMBER + (_NEAR_NOTE if any(first.numbered.values()) else ""), ""])
        previous = None
        for scene, near in first.numbered.items():
            text = " ".join(for_side(intro.get(("GalGame", scene)) or "", "F").split()) or "（没有提纲，见原文）"
            if text != previous:
                result.append(f"- 场景 {scene}" + (f"（{near}）" if near else "") + f"：{text}")
            previous = text
        result.append("")
    if first.chat_scenes:
        result.extend([_ELSEWHERE.format(count=first.chat_scenes, groups="、".join(story.groups)), ""])
    if count := first.left():
        result.extend([f"另有 {count} 行闲聊、气泡等对白没有查到先后，在原始场景里能搜到（分组 {'、'.join(story.groups)}）。", ""])
    return result
