"""Optional evidence indexes in format-1 lore, separate from searchable source documents."""

from collections import Counter, defaultdict
from collections.abc import Iterator
from dataclasses import asdict, dataclass
from pathlib import Path

from ..textmap import TextMap
from ..writers import write_jsonl
from .catalog import Archive, SceneText
from .model import SceneKey
from .quests import QuestGraph
from .routes import choice_groups, route_pairs

SCHEMA = 1
QUEST_INDEX = "narrative/quests.jsonl"
SCENE_INDEX = "narrative/scenes.jsonl"


@dataclass(slots=True)
class StoryIndex:
    graph: QuestGraph
    archive: Archive
    matches: dict[str, int]
    captions: SceneText

    def _match(self, row: dict) -> dict | None:
        if row["family"] != "GalGame" or row.get("archive_order") is None:
            return None
        scene = row["scene"]
        if not (candidate := self.matches.get(scene)):
            return None
        replay = self.archive.entries[scene]
        known = row.get("quest_id")
        status = "candidate"
        if known:
            status = "agrees" if known == candidate else "conflict"
        return {
            "status": status,
            "quest_id": candidate,
            "quest_name": self.archive.names.get(candidate),
            "method": "unique_raw_description_chs_en",
            "archive_id": replay.id,
            "archive_description_key": replay.description_key,
            "quest_description_key": self.graph.nodes[candidate].description_key,
        }

    def scenes(self, story: list[dict]) -> Iterator[dict]:
        grouped: dict[SceneKey, list[dict]] = defaultdict(list)
        for row in story:
            grouped[SceneKey.from_record(row)].append(row)
        for scene, lines in grouped.items():
            first = lines[0]
            title = self.captions.title(scene)
            intro = self.captions.intro(first)
            yield {
                **scene._asdict(),
                "first_line": first["line_id"],
                "line_count": len(lines),
                "order_source": first["order_source"],
                "archive_order": first.get("archive_order"),
                "quest_id": first.get("quest_id"),
                "description_match": self._match(first),
                "title_key": title.key if title else None,
                "intro_key": intro.key if intro else None,
                "title_variants": title.variants if title else None,
                "intro_variants": intro.variants if intro else None,
                "route_pairs": [asdict(pair) for pair in route_pairs(lines)],
                "choice_groups": list(choice_groups(lines)),
            }

    def write(self, lore_dir: Path, story: list[dict], text: TextMap) -> dict:
        scenes = list(self.scenes(story))
        counts = Counter(m["status"] for s in scenes if (m := s["description_match"]))
        write_jsonl(self.graph.records(text), lore_dir / QUEST_INDEX)
        write_jsonl(scenes, lore_dir / SCENE_INDEX)
        return {
            "schema_version": SCHEMA,
            "files": {"quests": QUEST_INDEX, "scenes": SCENE_INDEX},
            "quests": self.graph.summary(text),
            "scenes": len(scenes),
            "route_pairs": sum(len(s["route_pairs"]) for s in scenes),
            "choice_groups": sum(len(s["choice_groups"]) for s in scenes),
            "description_matches": {k: counts[k] for k in ("agrees", "candidate", "conflict")},
        }
