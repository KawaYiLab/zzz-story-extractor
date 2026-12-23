"""Everything outside the main chapters, sorted into stories a player would recognise.

A story is one or more dialogue groups of the text catalogue plus the quests that belong to it. Where it sits beside
the main chapters comes from the conditions that open its quests. The release version is only shown as a hint.
"""

from __future__ import annotations

import json
import re
from collections import defaultdict
from dataclasses import dataclass, field
from functools import cached_property
from pathlib import Path

from ..clean import catalog_text
from .evidence import Evidence
from .plan import events

ACCESS = Path(__file__).with_name("story_access.json")
GROUPS = Path(__file__).with_name("story_groups.json")
CLUES = Path(__file__).with_name("story_clues.json")
TRUST = Path(__file__).with_name("story_trust.json")
MATCHES = Path(__file__).with_name("story_matches.json")
KINDS = {"agent": "代理人秘闻", "special": "特别篇", "trust": "信赖事件", "side": "支线", "event": "活动"}
# What the main line gained in each version, from the public update notes. The client itself does not date anything.
RELEASES = {
    "1.0": "序章到第一季第三章", "1.1": "特别篇《卧底蓝调》", "1.2": "第一季 第四章", "1.3": "特别篇《虚拟杀机》",
    "1.4": "第一季 第五章", "1.5": "特别篇《闪耀的此刻》", "1.6": "第一季 尾音 上", "1.7": "第一季 尾音 下",
    "2.0": "第二季 第一章", "2.1": "第二季 第二章", "2.2": "第二季 第三章", "2.3": "第二季 第四章", "2.4": "第二季 第五章",
    "2.5": "第二季 第六章", "2.6": "第二季 间章", "2.7": "第二季 尾音 新·艾利都日落时 上", "2.8": "第二季 尾音 新·艾利都日落时 下",
    "3.0": "第三季 第一章", "3.1": "第三季 第二章", "3.2": "第三季 第三章", "3.3": "第三季 第四章", "3.4": "第三季 第五章",
}  # fmt: skip
_DOMAINS = {"companion": "side", "side": "side", "activity": "event"}
_NUMBER = re.compile(r"\d+")
_SCRIPTED = {"GalGame", "MainChat", "Chat"}
_NAMED_VERSION = re.compile(r"(?<![\d.])([1-9]\.\d)(?![\d.M])")
_PLAIN = re.compile(r"[A-Za-z0-9_\-+& ]+")


@dataclass(slots=True)
class Story:
    key: str
    kind: str
    title: str
    groups: tuple[str, ...]
    quests: list[int] = field(default_factory=list)
    tape: int | None = None
    # quests whose scripts play this dialogue, against those only named by the quest log
    played: set[int] = field(default_factory=set)
    basis: str = ""
    # quests joined to the dialogue by their numbers and contents, as no script ties them together
    matched: set[int] = field(default_factory=set)
    version: str = ""
    # the versions of the numbered neighbours, when nothing names the version itself
    between: tuple[str, str] | None = None

    @property
    def label(self) -> str:
        return f"{KINDS[self.kind]}《{self.title}》"


@dataclass(frozen=True, slots=True)
class Gate:
    """One condition that opens a quest: another quest has to reach a state first."""

    quest: int
    state: int
    any_of: bool = False


@dataclass(frozen=True, slots=True)
class Place:
    order: int
    quest: int
    chapter: str
    state: int = 3


def scene_number(scene: str) -> tuple:
    return tuple(int(n) for n in _NUMBER.findall(scene)) or (0,)


def unscripted(rows: list[dict]) -> set[str]:
    """Lines that the script of their own scene does not use, often the wording before a rewrite.

    A scene without any script is no evidence, as its script may only be missing from the index.
    """
    scenes = defaultdict(lambda: ([], []))
    for row in rows:
        if row["family"] in _SCRIPTED:
            scenes[row["chapter"], row["family"], row["scene"]][not row.get("perform")].append(row["line_id"])
    return {line for used, unused in scenes.values() if used for line in unused}


def released(chapter: str) -> str | None:
    """The version that brought a chapter of the main line. The first version brought several at once, so it tells nothing."""
    return next((v for v, name in RELEASES.items() if chapter == name or chapter.startswith(f"{name} ")), None)


def reviewed_groups() -> set[str]:
    return {g for row in json.loads(GROUPS.read_text(encoding="utf-8")) for g in row["groups"]}


def owners(rows: list[dict]) -> dict[str, str]:
    return {row["line_id"]: row["chapter"] for row in rows}


class StoryIndex:
    """Joins the text groups, the playback index, the quest log and the opening conditions."""

    def __init__(self, index: Evidence, quests: dict[int, dict], rows: list[dict], main: list[dict]):
        self.index = index
        self.quests = quests
        self.access = json.loads(ACCESS.read_text(encoding="utf-8"))
        self.reviewed = json.loads(GROUPS.read_text(encoding="utf-8"))
        # what the dialogue itself says about the main line, by line or by "quest:number"
        self.clues = {row["line_id"]: row for row in json.loads(CLUES.read_text(encoding="utf-8"))}
        # every agent with the quests of each trust level and the scenes in their list of memories
        self.trust = json.loads(TRUST.read_text(encoding="utf-8"))
        # scenes that no script ties to a quest, by group, scene and the step whose goal they show
        self.matches = json.loads(MATCHES.read_text(encoding="utf-8"))
        # groups that turned out to be no story, such as street lines, with what they are
        self.asides = {}
        self.rows = defaultdict(list)
        for row in rows:
            self.rows[row["chapter"]].append(row)
        self.owner = owners(rows)
        self.main_rows = {row["line_id"]: row["chapter_label"] for row in main}
        self.children = defaultdict(list)
        for key, step in index.steps.items():
            self.children[step["parent"]].append(key)
        self.tapes = {row["quest"]: row for row in self.access["tapes"]}
        self.rank = {quest: n for n, quest in enumerate(self.access["main_order"])}

    def name(self, quest: int) -> str:
        return " ".join(catalog_text((self.quests.get(quest) or {}).get("name") or "").split())

    @cached_property
    def _scripts(self) -> dict[str, set[str]]:
        result = defaultdict(set)
        for fid, flow in self.index.flows.items():
            for token in (b["media"] for b in flow["member_bindings"]):
                result[token].add(fid)
            for token in (t for node in flow["nodes"] for t in node.get("calls", ())):
                result[token].add(fid)
        return result

    def flows_with(self, tokens: set[str]) -> dict[str, dict]:
        """The scripts that play any of these performances, in the order of the index."""
        found = set().union(*(self._scripts.get(t, ()) for t in tokens))
        return {fid: self.index.flows[fid] for fid in sorted(found, key=self._position.__getitem__)}

    @cached_property
    def _position(self) -> dict[str, int]:
        return {fid: n for n, fid in enumerate(self.index.flows)}

    @cached_property
    def group_media(self) -> dict[str, set[str]]:
        """Performances by text group. A few old groups share a performance, it counts for each of them."""
        result = defaultdict(set)
        for token, item in self.index.media.items():
            for line in item["lines"]:
                if group := self.owner.get(line):
                    result[group].add(token)
        return dict(result)

    @cached_property
    def players(self) -> dict[str, set[int]]:
        """Which quests play each performance."""
        parents = {}
        for key, step in self.index.steps.items():
            for child in step["subquests"]:
                parents[child["id"]] = step["parent"]
        result = defaultdict(set)
        for key, step in self.index.steps.items():
            if quest := parents.get(key) or step["parent"]:
                for event in events(self.index, key):
                    for token in event.calls:
                        result[token].add(quest)
        return dict(result)

    @cached_property
    def packs(self) -> dict[int, str]:
        """Main chapter of each resource pack, by the text that its recordings contain."""
        votes = defaultdict(lambda: defaultdict(int))
        for episode in self.index.episodes.values():
            groups = episode.get("tape", {}).get("resource_groups", ())
            for entry in episode["entries"]:
                for line in self.index.media[entry["media"]]["lines"] if entry["media"] else ():
                    if label := self.main_rows.get(line):
                        for group in groups:
                            votes[group][label] += 1
        return {group: max(count, key=count.get) for group, count in votes.items()}

    @cached_property
    def _interludes(self) -> dict[int, str]:
        """Main quests without a pack of their own, such as the interlude that closes a chapter, go with the one before."""
        result, label = {}, None
        for quest in self.access["main_order"]:
            if own := self._pack_label(quest):
                label = own
            elif label and self.name(quest):
                result[quest] = label
        return result

    def chapter(self, quest: int) -> str | None:
        return self._pack_label(quest) or self._interludes.get(quest)

    def _pack_label(self, quest: int) -> str | None:
        for key in self.children.get(quest, ()):
            for group in self.index.steps[key].get("resource_groups", ()):
                if label := self.packs.get(group):
                    return label
        return None

    @cached_property
    def chapters(self) -> list[str]:
        """The labels of the main chapters in the order of the main line."""
        return list(dict.fromkeys(c for q in self.access["main_order"] if (c := self.chapter(q))))

    def said(self, story: Story) -> dict | None:
        """The latest part of the main line that the text of a story speaks of as past or present."""
        return max(self._told(story, False), key=lambda c: self.chapters.index(c["chapter"]), default=None)

    def awaits(self, story: Story) -> dict | None:
        """The first part of the main line that the text of a story speaks of as still to come."""
        return min(self._told(story, True), key=lambda c: self.chapters.index(c["chapter"]), default=None)

    def _told(self, story: Story, ahead: bool) -> list[dict]:
        keys = [r["line_id"] for g in story.groups for r in self.rows[g]]
        keys += [f"quest:{k}" for q in story.quests for k in (q, *self.children.get(q, ()))]
        return [c for k in keys if (c := self.clues.get(k)) and c["chapter"] in self.chapters and c.get("ahead", False) == ahead]

    def parent(self, quest: int) -> int:
        step = self.index.steps.get(quest)
        return step["parent"] or quest if step else quest

    def gates(self, quest: int) -> list[Gate]:
        """Other quests that the start of this quest or its tape asks for."""
        result = []
        if tape := self.tapes.get(quest):
            many = len(tape["requires"]) > 1
            for option in tape["requires"]:
                result.extend(Gate(q, 3, many) for q in option)
        for key in self.children.get(quest, ()):
            step = self.index.steps[key]
            if step["chain"] != key:
                continue
            rule = step["activation"]
            for term in rule["terms"]:
                if "quest" in term and self.parent(term["quest"]) != quest:
                    result.append(Gate(term["quest"], term["state"], rule["logic"] == "any"))
        return list(dict.fromkeys(result))

    def place(self, quest: int, seen: frozenset[int] = frozenset()) -> Place | None:
        """The latest main quest that has to be finished before this one can start."""
        found = []
        optional = []
        for gate in self.gates(quest):
            target = self.parent(gate.quest)
            if target in seen or target == quest:
                continue
            if target in self.rank and (label := self.chapter(target)):
                place = Place(self.rank[target], target, label, gate.state)
            else:
                place = self.place(target, seen | {quest})
            (optional if gate.any_of else found).append(place)
        # Alternatives only prove the earliest of them, and nothing if one of them is unknown.
        if optional and all(optional):
            found.append(min(optional, key=lambda p: p.order))
        return max((p for p in found if p), key=lambda p: p.order, default=None)

    def family(self, quest: int) -> list[int]:
        """Seven-digit quests of one event share all but the last two digits."""
        if not 10**6 <= quest < 10**7:
            return [quest]
        return [q for q in sorted(self.quests) if q // 100 == quest // 100 and self.quests[q]["kind"] == 4]

    def log(self, quest: int) -> str:
        return " ".join(catalog_text((self.quests.get(quest) or {}).get("description") or "").split())

    def stories(self) -> list[Story]:
        """The reviewed list first, then every remaining group by itself."""
        result = []
        # the trust events have a table of their own
        used = {row["group"] for row in self.trust}
        for row in self.reviewed:
            groups = tuple(g for g in row["groups"] if g in self.rows and g not in used)
            if not groups:
                continue
            used.update(groups)
            if row["kind"] not in KINDS:
                self.asides.update((g, row) for g in groups)
                continue
            result.append(Story(row["key"], row["kind"], row["title"], groups, list(row.get("quests", ())),
                                row.get("tape"), basis=row.get("basis", ""),
                                matched=set(row.get("matched", ())), version=row.get("version", "")))
        # A few events keep some of their dialogue among the side stories, under the same name.
        parts = defaultdict(list)
        for group in self.rows:
            domain, _, name = group.partition(".")
            if group not in used and domain in _DOMAINS:
                parts[name].append(group)
        for name, groups in parts.items():
            groups.sort(key=lambda g: -len(self.rows[g]))
            kind = _DOMAINS[groups[0].partition(".")[0]]
            result.append(Story(name, kind, self._title(name, self.rows[groups[0]]), tuple(groups)))
        # Pages are named after the keys, and Windows does not tell Limbo from limbo.
        if len({s.key.casefold() for s in result}) != len(result):
            raise ValueError("故事代号只差大小写或重复，页面会互相覆盖")
        for story in result:
            self._attach(story)
        self._estimate(result)
        return result

    def _estimate(self, stories: list[Story]) -> None:
        """Quest numbers rise with the release, so they bound a version that nothing states.

        Side quests since 2.0 spell it out, as in 2340101 for 3.4. Of the 56 that wait for a main quest, 55 agree with
        the version of that quest and one is a version early. Event quests only follow their neighbours: with seven
        digits 17 of the 20 dated events lie between them and three are a version off. The five digits before 2.1 are
        useless, as only 5 of 9 do.
        """
        known = {}
        for quest, row in self.quests.items():
            if match := _NAMED_VERSION.search(row.get("name") or ""):
                known[quest] = match[1]
        for story in stories:
            if story.version:
                known.update(dict.fromkeys(story.quests, story.version))
        known = sorted((q, v) for q, v in known.items() if v in RELEASES)
        for story in stories:
            if story.version:
                continue
            spelled = sorted(v for q in story.quests if 2 * 10**6 <= q < 3 * 10**6 and (v := f"{str(q)[1]}.{str(q)[2]}") in RELEASES)
            if spelled:
                story.between = spelled[0], spelled[-1]
                continue
            if story.kind != "event":
                continue
            for quest in story.quests:
                if len(str(quest)) != 7:
                    continue
                band = [(q, v) for q, v in known if len(str(q)) == 7 and str(q)[0] == str(quest)[0]]
                below = [v for q, v in band if q <= quest]
                above = [v for q, v in band if q >= quest]
                if below and above:
                    story.between = tuple(sorted((below[-1], above[0])))
                    break
        versions = list(RELEASES)
        for story in stories:
            # The text cannot know a chapter that is not out yet.
            clue = self.said(story) if story.between else None
            if clue and (version := released(clue["chapter"])):
                story.between = tuple(max(v, version, key=versions.index) for v in story.between)

    def _title(self, name: str, rows: list[dict]) -> str:
        label = rows[0]["chapter_label"].split(" · ", 1)[-1]
        label = re.sub(r"（[A-Za-z0-9_\- &]+）$", "", label)
        return label if not _PLAIN.fullmatch(label) else name

    def _attach(self, story: Story) -> None:
        tokens = set().union(*(self.group_media.get(g, set()) for g in story.groups))
        story.played = {q for t in tokens for q in self.players.get(t, ()) if q not in self.rank}
        if story.quests or story.tape:
            story.played.intersection_update(story.quests)
            return
        found = dict.fromkeys(q for p in sorted(story.played) for q in self.family(p))
        story.matched -= {*found, *story.played}
        story.quests = sorted({*found, *story.played, *story.matched})
        # A technical name gives way to what the player reads in the quest log.
        if _PLAIN.fullmatch(story.title) and (title := self._common(story)):
            story.title = title

    def _common(self, story: Story) -> str:
        names = [self.name(q) for q in sorted(story.played) if self.name(q)]
        heads = {re.split(r"[·:：]", n)[0].strip() for n in names}
        return heads.pop() if len(heads) == 1 else names[0] if len(names) == 1 else ""
