"""Preserve explicit task links independently of chapter, replay and playback order."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable, Iterator, Mapping
from dataclasses import dataclass
from graphlib import CycleError, TopologicalSorter
from types import MappingProxyType

from ..sources.tables import Quest, Replay, link_ids
from ..textmap import TextMap


@dataclass(frozen=True, slots=True)
class QuestGraph:
    nodes: Mapping[int, Quest]

    def __post_init__(self) -> None:
        """Fail closed on broken edges. Legacy tables without links are still usable."""
        object.__setattr__(self, "nodes", MappingProxyType(dict(self.nodes)))
        dependencies: dict[int, tuple[int, ...]] = {}
        for key, q in self.nodes.items():
            if type(key) is not int or key <= 0 or q.id != key:
                raise ValueError(f"任务 ID 无效 {key}")
            if (q.previous is None) != (q.following is None):
                raise ValueError(f"任务 {q.id} 只包含一个方向的关联字段")
            dependencies[q.id] = q.previous or ()
            for source in q.previous or ():
                self._check_edge(source, q.id)
            for target in q.following or ():
                self._check_edge(q.id, target)
        try:
            TopologicalSorter(dependencies).prepare()
        except CycleError as exc:
            raise ValueError(f"任务配置存在循环关联：{exc.args[1]}") from exc

    @classmethod
    def from_records(cls, rows: Iterable[dict]) -> QuestGraph:
        nodes = {}
        for row in rows:
            key = row["id"]
            if key in nodes:
                raise ValueError(f"重复任务 ID {key}")
            nodes[key] = Quest(
                key,
                row["name_key"],
                row["description_key"],
                row["target_key"],
                row["kind"],
                None if row["previous"] is None else link_ids(row["previous"], "previous", key),
                None if row["next"] is None else link_ids(row["next"], "next", key),
            )
        return cls(nodes)

    def _check_edge(self, source: int, target: int) -> None:
        a, b = self.nodes.get(source), self.nodes.get(target)
        if a is None or b is None:
            raise ValueError(f"任务 {source} → {target} 指向缺失的配置")
        if target not in (a.following or ()) or source not in (b.previous or ()):
            raise ValueError(f"任务 {source} → {target} 关联没有双向印证")

    def chains(self) -> Iterator[list[Quest]]:
        """Partition nodes into paths. Stop at forks and joins, even with one visible arm."""
        for key in sorted(self.nodes):
            q = self.nodes[key]
            if q.previous and len(q.previous) == 1:
                parent = self.nodes[q.previous[0]]
                if len(parent.following) == 1:
                    continue
            chain = [q]
            while q.following and len(q.following) == 1:
                q = self.nodes[q.following[0]]
                if len(q.previous) != 1:
                    break
                chain.append(q)
            yield chain

    def summary(self, text: TextMap) -> dict:
        unknown = 0
        isolated = 0
        unnamed = 0
        linked_unnamed = 0
        decreasing = 0
        edges = 0
        forks = 0
        joins = 0
        for q in self.nodes.values():
            unknown += q.previous is None
            isolated += q.previous == q.following == ()
            if text.get(q.target_key) and not text.get(q.name_key):
                unnamed += 1
                linked_unnamed += bool(q.previous or q.following)
            edges += len(q.following or ())
            forks += len(q.following or ()) > 1
            joins += len(q.previous or ()) > 1
            decreasing += sum(key < q.id for key in q.following or ())
        return {
            "nodes": len(self.nodes),
            "edges": edges,
            "decreasing_ids": decreasing,
            "unknown_links": unknown,
            "isolated": isolated,
            "forks": forks,
            "joins": joins,
            "unnamed_with_target": unnamed,
            "linked_unnamed_with_target": linked_unnamed,
            "direction": "inferred_from_config" if edges else "unknown",
        }

    def records(self, text: TextMap) -> Iterator[dict]:
        for key in sorted(self.nodes):
            q = self.nodes[key]
            yield {
                "id": key,
                "kind": q.kind,
                "previous": list(q.previous) if q.previous is not None else None,
                "next": list(q.following) if q.following is not None else None,
                "name_key": q.name_key,
                "description_key": q.description_key,
                "target_key": q.target_key,
                "name": text.get(q.name_key),
                "description": text.get(q.description_key),
                "target": text.get(q.target_key),
            }


def _unique_descriptions(graph: QuestGraph, text: TextMap | dict[str, str]) -> dict[str, int]:
    ids: dict[str, set[int]] = defaultdict(set)
    for q in graph.nodes.values():
        description = text.get(q.description_key)
        if description and description.strip() and text.get(q.name_key):
            ids[description].add(q.id)
    return {value: next(iter(keys)) for value, keys in ids.items() if len(keys) == 1}


def description_matches(
    graph: QuestGraph, replays: list[Replay], chs: TextMap, en: dict[str, str]
) -> dict[str, int]:
    """A candidate requires independent exact unique hits in both languages.

    Identity comes from the config, never from a guessed TextMap key. No
    translation fallback, normalization or intersection of ambiguous sets.
    """
    if not en:
        return {}
    zh_index = _unique_descriptions(graph, chs)
    en_index = _unique_descriptions(graph, en)
    matches = {}
    for replay in replays:
        key = replay.description_key
        quest_id = zh_index.get(chs.get(key))
        if quest_id and quest_id == en_index.get(en.get(key, "")):
            matches[replay.scene] = quest_id
    return matches
