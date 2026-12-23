"""Project unambiguous replay membership onto the catalog without renumbering lines."""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass

from ..story.model import SceneKey
from .evidence import Evidence


@dataclass(frozen=True, slots=True)
class Membership:
    episode: int
    positions: tuple[int, ...]


def memberships(evidence: Evidence) -> dict[SceneKey, Membership]:
    """Follow actual resources. A text scene may span several Perform IDs, even across episodes."""
    hits = defaultdict(lambda: defaultdict(list))
    for key, episode in evidence.episodes.items():
        for index, entry in enumerate(episode["entries"]):
            if not entry["media"]:
                continue
            media = evidence.media[entry["media"]]
            if media["kind"] != "GalGame":
                continue
            for scene in media["scenes"]:
                if scene["family"] == "GalGame":
                    hits[SceneKey.from_record(scene)][key].append(index)
    return {
        scene: Membership(key, tuple(positions))
        for scene, candidates in hits.items()
        if len(candidates) == 1
        for key, positions in candidates.items()
    }


def ordered_groups(links: dict[SceneKey, Membership]) -> list[list[SceneKey]]:
    by_episode = defaultdict(list)
    for scene, hit in links.items():
        by_episode[scene.chapter, hit.episode].append(scene)
    groups = []
    for scenes in by_episode.values():
        # No single scene order can represent overlapping intervals. Leave
        # these scenes in the catalog and let the event view resolve the cuts.
        distinct = [
            a
            for a in scenes
            if all(
                a == b
                or links[a].positions[-1] < links[b].positions[0]
                or links[b].positions[-1] < links[a].positions[0]
                for b in scenes
            )
        ]
        if len(distinct) > 1:
            groups.append(sorted(distinct, key=lambda s: links[s].positions))
    return groups


def apply_episodes(records: list[dict], evidence: Evidence, names: dict[int, str]) -> dict:
    links = {s: v for s, v in memberships(evidence).items() if v.episode in names}
    groups = ordered_groups(links)
    predecessors = {key: group[:pos] for group in groups for pos, key in enumerate(group)}
    blocks = defaultdict(list)
    corrected = set()
    added = set()
    for row in records:
        key = SceneKey.from_record(row)
        blocks[key].append(row)
        if hit := links.get(key):
            if not row.get("quest_id"):
                added.add(key)
            elif row["quest_id"] != hit.episode:
                corrected.add(key)
                row["legacy_quest_id"] = row["quest_id"]
            row.update(quest_id=hit.episode, quest_name=names[hit.episode], quest_source="archive_file_quest")
            if key in predecessors:
                row["order_source"] = "archive_episode"

    # Move only a missing predecessor ahead of its successor. Swapping
    # distant slots would move the successor past unrelated episodes.
    ordered = {}
    for key in blocks:
        for earlier in predecessors.get(key, ()):
            ordered[earlier] = None
        ordered[key] = None

    acts = defaultdict(int)
    records.clear()
    for key in ordered:
        acts[key.chapter] += 1
        for row in blocks[key]:
            row["scene_act"] = acts[key.chapter]
            row["order"] = len(records) + 1
            records.append(row)
    return {
        "linked_scenes": len(links),
        "added_scenes": len(added),
        "corrected_scenes": len(corrected),
        "ordered_scenes": len(predecessors),
        "changed_positions": sum(a != b for a, b in zip(blocks, ordered, strict=True)),
    }
