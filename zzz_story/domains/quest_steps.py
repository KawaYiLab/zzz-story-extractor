"""Index otherwise invisible quest targets and descriptions from the configured fields."""

import re
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from pathlib import Path

from ..clean import catalog_text
from ..lore_machine import Documents
from ..sources.tables import Quest
from ..story.quests import QuestGraph
from ..textmap import TextMap

_SOURCE = "interknot/任务步骤.md"
_PLACEHOLDER = re.compile(r"(?i)^(?:x{3,}|tbd|todo|占位|【占位】)$")
# Some hidden test tasks have a legitimate-looking target. Suppress both
# fields from search in that case, retaining the original graph record.
_INTERNAL = re.compile(r"(?i)^主城内对话镜头测试任务$|^测试[-：]|^（临时）|^test.*（不外显）$")


@dataclass(frozen=True, slots=True)
class Step:
    quest: Quest
    target: str
    description: str

    @property
    def label(self) -> str:
        text = (self.target or self.description).splitlines()[0]
        return text if len(text) <= 48 else text[:47] + "…"

    def fields(self) -> Iterator[tuple[str, str]]:
        if self.target:
            yield "target", self.quest.target_key
        # A config can reference one TextMap key in both slots. Retain the
        # source once per step, even if another step reuses that same key.
        if self.description and (not self.target or self.quest.description_key != self.quest.target_key):
            yield "description", self.quest.description_key


def _field(text: TextMap, key: str) -> str:
    value = catalog_text(text.get(key)).strip() if key else ""
    return "" if value == key or _PLACEHOLDER.search(value) else value


def _segments(graph: QuestGraph, text: TextMap) -> Iterator[list[Step]]:
    for chain in graph.chains():
        segment = []
        for q in chain:
            # Named quests already have documents. Missing / omitted nodes
            # must not join their neighbours into a fictitious sequence.
            if not text.get(q.name_key) and not any(
                _INTERNAL.search(text.get(k).strip()) for k in (q.target_key, q.description_key)
            ):
                step = Step(q, _field(text, q.target_key), _field(text, q.description_key))
                if step.target or step.description:
                    segment.append(step)
                    continue
            if segment:
                yield segment
                segment = []
        if segment:
            yield segment


def extract_quest_steps(graph: QuestGraph, machine: Documents, lore_dir: Path) -> dict[str, int]:
    """Project a validated path into one searchable format-1 document, including singletons."""
    markdown = ["# 任务步骤", "", "同组目标按任务配置的关联排列。组与组之间没有推定顺序。", ""]
    documents = steps = 0
    for segment in _segments(graph, machine.text_map):
        first = segment[0]
        machine.begin("interknot", str(first.quest.id), first.label, _SOURCE, doc_type="quest_steps")
        markdown.append(f"## {first.label}\n")
        for i, step in enumerate(segment, 1):
            q = step.quest
            markdown.append(f"{i}. {step.target or step.description}")
            if step.target and step.description and step.description != step.target:
                markdown.append(f"   {step.description}")
            for field, key in step.fields():
                machine.source(key, field=field, scene_id=str(q.id), scene_title=step.label)
            steps += 1
        machine.end()
        documents += 1
        markdown.append("")
    if documents:
        path = lore_dir / _SOURCE
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("\n".join(markdown), encoding="utf-8")
    return {"lore_quest_steps": steps, "lore_quest_step_documents": documents}


def verify_quest_documents(
    graph: QuestGraph,
    records: list[dict],
    documents: Iterable[dict],
    counts: dict,
) -> None:
    """The searchable projection must preserve each path, source identity and raw value."""
    raw = {}
    for row in records:
        for field in ("name", "target", "description"):
            key = row[field + "_key"]
            if key and raw.setdefault(key, row[field]) != row[field]:
                raise ValueError(f"任务索引的来源键对应多种原文 {key}")
    text = TextMap(raw, "CHS")
    expected = {str(segment[0].quest.id): segment for segment in _segments(graph, text)}
    if len(expected) != counts.get("lore_quest_step_documents", 0) or sum(
        map(len, expected.values())
    ) != counts.get("lore_quest_steps", 0):
        raise ValueError("可检索的任务步骤数与清单不符")
    if not expected:
        return
    for doc in documents:
        if doc.get("source_file") != _SOURCE:
            continue
        first = doc["entity_id"]
        segment = expected.pop(first, None)
        if not segment or doc["doc_id"] != f"lore:interknot:quest_steps:{first}":
            raise ValueError(f"任务步骤文档的起点无效或重复 {first}")
        actual = [
            (item["scene_id"], item["field"], item["source_key"], item.get("raw_text") or item["text"])
            for item in doc["items"]
        ]
        wanted = [(str(step.quest.id), field, key, raw[key]) for step in segment for field, key in step.fields()]
        if actual != wanted:
            raise ValueError(f"任务步骤文档的顺序或来源与配置不符 {first}")
    if expected:
        raise ValueError(f"缺少任务步骤文档 {next(iter(expected))}")
