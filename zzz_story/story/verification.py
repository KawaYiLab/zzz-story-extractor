"""Cross-check serialized narrative references against the actual format-1 rows."""

from collections import Counter, defaultdict
from dataclasses import asdict

from .index import SCHEMA
from .model import SceneKey
from .quests import QuestGraph
from .routes import choice_groups, route_pairs


def verify_scene(index: dict, lines: list[dict]) -> None:
    scene = SceneKey.from_record(index)
    if (
        len(lines) != index["line_count"]
        or not lines
        or lines[0]["line_id"] != index["first_line"]
        or any(SceneKey.from_record(row) != scene for row in lines)
    ):
        raise ValueError(f"{scene} 场景索引与正文不符")
    first = lines[0]
    if any(first.get(k) != index.get(k) for k in ("archive_order", "order_source", "quest_id")):
        raise ValueError(f"{scene} 场景来源与正文不符")
    if index["route_pairs"] != [asdict(pair) for pair in route_pairs(lines)]:
        raise ValueError(f"{scene} 主角配对缺少原文或演出依据")
    if index["choice_groups"] != list(choice_groups(lines)):
        raise ValueError(f"{scene} 选项分组与演出节点不符")
    if match := index.get("description_match"):
        known = first.get("quest_id")
        status = "candidate" if not known else "agrees" if known == match["quest_id"] else "conflict"
        if (
            scene.family != "GalGame"
            or first.get("archive_order") is None
            or match["status"] != status
            or match["method"] != "unique_raw_description_chs_en"
        ):
            raise ValueError(f"{scene} 任务候选与回放关联状态不符")


def verify_index(story: list[dict], quests: list[dict], scenes: list[dict], summary: dict) -> QuestGraph:
    if summary["schema_version"] != SCHEMA:
        raise ValueError("不支持的剧情索引版本")
    graph = QuestGraph.from_records(quests)
    if len(graph.nodes) != summary["quests"]["nodes"]:
        raise ValueError("任务节点数与清单不符")
    if sum(len(q.following or ()) for q in graph.nodes.values()) != summary["quests"]["edges"]:
        raise ValueError("任务关联数与清单不符")

    groups = defaultdict(list)
    for row in story:
        groups[SceneKey.from_record(row)].append(row)
    matches = Counter()
    for item in scenes:
        key = SceneKey.from_record(item)
        lines = groups.pop(key, [])
        verify_scene(item, lines)
        if item.get("quest_id") and item["quest_id"] not in graph.nodes:
            raise ValueError(f"{key} 回放关联的任务不存在")
        if match := item.get("description_match"):
            q = graph.nodes.get(match["quest_id"])
            if not q or not q.description_key or q.description_key != match["quest_description_key"]:
                raise ValueError(f"{key} 任务候选的描述引用无效")
            matches[match["status"]] += 1
    if groups or len(scenes) != summary["scenes"]:
        raise ValueError("场景索引未覆盖完整正文")
    for name in ("choice_groups", "route_pairs"):
        if sum(len(item[name]) for item in scenes) != summary[name]:
            raise ValueError(f"{name} 数量与清单不符")
    if matches != Counter(summary["description_matches"]):
        raise ValueError("任务候选数量与清单不符")
    return graph
