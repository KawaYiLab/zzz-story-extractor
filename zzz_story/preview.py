"""Read-only narrative previews for maintainers. Never edit source lines or upload a bundle."""

from collections import defaultdict
from pathlib import Path

from .clean import catalog_text, clean_text
from .playback.branch_detours import detour_path
from .playback.storage import ALL_FILES, read_playback
from .reader import CorpusReader
from .sources.season_detours import ROOTS
from .story.index import QUEST_INDEX, SCENE_INDEX, SCHEMA
from .story.model import SceneKey
from .story.quests import QuestGraph
from .story.routes import choice_groups, select_route
from .story.verification import verify_scene

_QUESTS = f"lore/{QUEST_INDEX}"
_SCENES = f"lore/{SCENE_INDEX}"
_SIDES = {"M": "哲", "F": "铃", None: "双主角"}


def _display(value: str, side: str | None) -> str:
    return clean_text(value, side).text if side else catalog_text(value)


def _references(keys: tuple[int, ...]) -> str:
    return "、".join(str(i) for i in keys)


def _chapter(reader: CorpusReader, chapter: str, family: str | None, side: str | None) -> list[str]:
    def wanted(row: dict) -> bool:
        return row["chapter"] == chapter and (family is None or row["family"] == family)

    indexes = {SceneKey.from_record(r): r for r in reader.rows(_SCENES) if wanted(r)}
    grouped = defaultdict(list)
    for row in reader.rows("story.jsonl"):
        if wanted(row):
            grouped[SceneKey.from_record(row)].append(row)
    if not grouped:
        raise ValueError(f"查无匹配的主线场景 {chapter} {family or ''}")
    if indexes.keys() != grouped.keys():
        raise ValueError(f"{chapter} 场景索引与正文不符")
    heading = next(iter(grouped.values()))[0]["chapter_label"]
    contents = []
    current = None
    total = visible = 0
    for key, rows in grouped.items():
        entry = indexes[key]
        verify_scene(entry, rows)
        total += len(rows)
        count = len(select_route(rows, side))
        visible += count
        if current != key.family:
            current = key.family
            contents.extend(["", f"【{current}】"])
        first = rows[0]
        title = (entry.get("title_variants") or {}).get(side) or first.get("scene_title")
        if not title:
            title = first.get("quest_name") or "未命名场景"
        contents.append(f"  {key.scene}  {title}  ·  {count} 行")
    return [
        f"{heading} · {_SIDES[side]}视角 · {len(grouped)} 场 · 显示 {visible} / {total} 行",
        "按资源类型列出，跨场景播放顺序未核实。",
        *contents,
    ]


def _quest(reader: CorpusReader, quest_id: int, side: str | None) -> list[str]:
    rows = list(reader.rows(_QUESTS))
    graph = QuestGraph.from_records(rows)
    records = {row["id"]: row for row in rows}
    if quest_id not in graph.nodes:
        raise ValueError(f"查无任务 {quest_id}")
    summary = reader.manifest.get("playback", {})
    independent = (quest_id in ROOTS and summary.get("status") == "partial"
                   and summary.get("diagnostics", {}).get("season_one", {}).get("status") == "checked")
    if independent:
        index = read_playback(reader.rows, summary, input_files=reader.manifest.get("files"))
        if not (path := detour_path(index, records, quest_id)):
            raise ValueError(f"独立委托 {quest_id} 的任务顺序未核实")
        segment = [graph.nodes[k] for k in path]
        result = [f"任务 {quest_id} · {records[quest_id]['name']} · {_SIDES[side]} · 独立委托，共 {len(path)} 步"]
    else:
        segment = next(chain for chain in graph.chains() if graph.nodes[quest_id] in chain)
        result = [f"任务 {quest_id} · {_SIDES[side]} · 配置关联，不代表实际播放顺序"]
    if segment[0].previous is None:
        result.append("缺少关联字段，顺序未知。")
    elif segment[0].previous:
        result.append(f"上游关联（分支或汇合处） {_references(segment[0].previous)}")
    elif len(segment) == 1 and not segment[0].following:
        result.append("配置中没有相邻步骤。")
    for q in segment:
        row = records[q.id]
        fields = ("target",) if independent else ("name", "target")
        label = " · ".join(_display(row[k], side) for k in fields if row.get(k))
        if not label and not row.get("description"):
            label = "未提供原文"
        result.append(f"{'›' if q.id == quest_id else ' '} {q.id}  {label}")
        if row.get("description"):
            result.append(f"    {_display(row['description'], side)}")
    if segment[-1].following:
        result.append(f"下游关联（分支或汇合处） {_references(segment[-1].following)}")
    return result


def _scene(reader: CorpusReader, key: SceneKey, side: str | None) -> list[str]:
    index = next((row for row in reader.rows(_SCENES) if SceneKey.from_record(row) == key), None)
    if index is None:
        raise ValueError(f"查无场景 {key.chapter} / {key.family} / {key.scene}")
    lines = [r for r in reader.rows("story.jsonl") if SceneKey.from_record(r) == key]
    verify_scene(index, lines)
    visible = select_route(lines, side)
    first = lines[0]
    heading = f"{first['chapter_label']} · {key.family} / {key.scene}"
    title = (index.get("title_variants") or {}).get(side) or first.get("scene_title")
    if title:
        heading += " · " + title
    result = [heading, f"{_SIDES[side]}视角 · 显示 {len(visible)} / {len(lines)} 行"]
    if first.get("quest_name"):
        label = "所属回放" if first.get("quest_source") == "archive_file_quest" else "关联任务"
        result.append(f"{label}《{first['quest_name']}》")
    if match := index.get("description_match"):
        if match["status"] != "agrees":
            status = "与原关联冲突" if match["status"] == "conflict" else "尚未确认"
            name = f"《{match['quest_name']}》" if match.get("quest_name") else ""
            result.append(f"双语描述候选 {name} {match['quest_id']}（{status}）")
    intro = (index.get("intro_variants") or {}).get(side) or first.get("scene_intro")
    if intro:
        result.append(intro)
    result.append("")
    options = {line_id: i for group in choice_groups(visible) for i, line_id in enumerate(group, 1)}
    labels = {"narration": "旁白", "placeholder": "提纲", "option": "选项"}
    for row in visible:
        number = options.get(row["line_id"])
        label = row.get("speaker") or labels.get(row["line_type"], "未署名")
        if number:
            label = f"  选项 {number}"
        result.append(f"{label}　{row['text']}")
    return result


def preview(
    source: Path,
    *,
    quest: int | None = None,
    scene: str | None = None,
    chapter: str | None = None,
    family: str | None = None,
    route: str | None = None,
) -> str:
    if route not in _SIDES:
        raise ValueError("请选择哲（M）或铃（F）")
    if quest is not None:
        if scene or chapter or family:
            raise ValueError("查看任务时无需指定章节或场景")
        members = [f"lore/{p}" for p in ALL_FILES.values()] if quest in ROOTS else []
        reader = CorpusReader(source, _QUESTS, *members)
    elif chapter:
        reader = CorpusReader(source, "story.jsonl", _SCENES)
    else:
        raise ValueError("请用 --chapter 指定章节，或用 --quest 指定任务")
    if reader.manifest.get("narrative", {}).get("schema_version") != SCHEMA:
        raise ValueError("该包未包含受支持的 V2 剧情索引")
    if quest is not None:
        return "\n".join(_quest(reader, quest, route))
    if scene is None:
        return "\n".join(_chapter(reader, chapter, family, route))
    return "\n".join(_scene(reader, SceneKey(chapter, family or "GalGame", scene), route))
