"""Compose extraction stages. The public extract() call still writes a format-1 directory."""

from __future__ import annotations

import hashlib
from dataclasses import asdict, dataclass
from pathlib import Path

from .export import CorpusRows, write_manifest
from .extras import candidate_keys as extra_candidate_keys
from .extras import extract_extras
from .fetch import (
    DEFAULT_VERSION,
    PROJECT_ROOT,
    detect_game_dir,
    ensure_data,
    fetch_source_version,
    game_build,
    read_game_version,
    read_json,
)
from .lore import extract_lore
from .playback.catalog import apply_episodes
from .playback.storage import build_playback, write_playback
from .source_audit import collect_source_variants
from .sources.tables import (
    ARCHIVE,
    AVATAR,
    ONGOING,
    PERFORM,
    QUESTS,
    InputTables,
    performances,
    quests,
    replays,
)
from .speakers import build_speaker_index
from .story.assembly import assemble
from .story.attribution import DEFAULT_COSTUME_PREFIXES as DEFAULT_COSTUME_PREFIXES
from .story.attribution import NAME_IGNORE as NAME_IGNORE
from .story.attribution import _mark_unattributed_scenes as _mark_unattributed_scenes
from .story.attribution import _normalize_speaker as _normalize_speaker
from .story.attribution import _protagonist_side as _protagonist_side
from .story.attribution import _speaker_identity as _speaker_identity
from .story.attribution import costume_prefixes
from .story.catalog import Archive, scene_text
from .story.index import StoryIndex
from .story.model import ExtractStats
from .story.order import _assign_line_ids as _assign_line_ids
from .story.order import _galgame_scene_positions as _galgame_scene_positions
from .story.order import _line_sort_key as _line_sort_key
from .story.order import _scene_metadata as _scene_metadata
from .story.quests import QuestGraph, description_matches
from .story.selection import read_dialogue, select_keys, speaker_keys
from .story.supplements import CS_SPECIAL_CHAPTERS as CS_SPECIAL_CHAPTERS
from .story.supplements import _assign_supplement_ids as _assign_supplement_ids
from .story.supplements import cs_chapter as cs_chapter
from .story.supplements import expand_subtitles
from .story.video import video_subtitles
from .supplement_context import annotate_supplement_context, scan_comic_context
from .textmap import TextMap, load_language_map, load_text_map


def _cache_root(data_dir: Path | None, lang: str) -> Path:
    """Return a speaker/source cache namespace tied to the input dataset.

    The default CHS dataset keeps the historical path for compatibility.  An
    explicitly supplied data directory (or a non-CHS language) gets a stable
    digest namespace so its speaker map is separate from the default dataset.
    """
    root = PROJECT_ROOT / "data" / "cache" / DEFAULT_VERSION
    if data_dir is None and lang.upper() == "CHS":
        return root
    identity = f"{lang.upper()}\0{Path(data_dir).resolve() if data_dir else 'default'}"
    digest = hashlib.sha256(identity.encode("utf-8")).hexdigest()[:16]
    return root / f"source-{digest}"


@dataclass(slots=True)
class Inputs:
    tables: InputTables
    text: TextMap
    game_dir: Path | None
    game_version: str
    cache: Path
    root: Path


def _load_inputs(data_dir: Path | None, game_dir: Path | None) -> Inputs:
    game_dir = detect_game_dir(game_dir)
    version = read_game_version(game_dir) if game_dir else ""
    if not game_dir:
        print("未找到本地游戏，部分对白将缺少资源署名。")
    build = game_build(game_dir, version) if game_dir and data_dir is None else ""
    paths = ensure_data(data_dir=data_dir, game_version=version, build=build)
    text = load_text_map(paths, language="CHS")
    print(f"已读取 {len(text):,} 条 TextMap 记录。")
    return Inputs(
        InputTables(paths, read_json),
        text,
        game_dir,
        version,
        _cache_root(data_dir, "CHS"),
        data_dir or PROJECT_ROOT / "data" / "cache" / DEFAULT_VERSION,
    )


def _supplements(inputs: Inputs, rows: list[dict]) -> tuple[list[dict], dict]:
    context = {"links": {}, "errors": {}, "stats": {}}
    if inputs.game_dir and any(r["family"] == "Comic" for r in rows):
        perform = inputs.tables.get(PERFORM)
        if perform is not None:
            context = scan_comic_context(inputs.game_dir, perform, inputs.cache / "comic_context_cache.json")
    stats = annotate_supplement_context(rows, context, protagonist=None)
    result = expand_subtitles(rows)
    videos = video_subtitles(performances(inputs.tables.get(PERFORM)), inputs.text)
    if videos:
        # Keep all previously published line IDs and positions intact.
        result.extend(videos)
        _assign_supplement_ids(result)
        stats["video_subtitles"] = len(videos)
    return result, {**context["stats"], **stats}


def extract(
    *,
    out_dir: Path,
    data_dir: Path | None = None,
    game_dir: Path | None = None,
) -> ExtractStats:
    """Write the MCP corpus, retaining both protagonist routes."""
    out_dir.mkdir(parents=True, exist_ok=True)
    if any(out_dir.iterdir()):
        raise FileExistsError(f"提取工作目录须为空：{out_dir}")
    inputs = _load_inputs(data_dir, game_dir)
    tables, text = inputs.tables, inputs.text
    texts = scene_text(performances(tables.get(PERFORM)), text)
    graph = QuestGraph(quests(tables.get(QUESTS)))
    replay_rows = replays(tables.get(ARCHIVE))
    archive = Archive.build(replay_rows, graph.nodes, text)

    candidates = select_keys(text)
    extras = extra_candidate_keys(text)
    english = load_language_map(tables.paths, "EN")
    index = StoryIndex(graph, archive, description_matches(graph, replay_rows, text, english), texts)
    speakers, speaker_stats = build_speaker_index(
        text_map=text,
        text_keys=speaker_keys(text, candidates, extras),
        data_paths=tables.paths,
        game_dir=inputs.game_dir,
        cache_path=inputs.cache / "speakers_cache.json",
        protagonist=None,
        en_map=english,
        json_loader=tables.read,
    )
    del english

    stats = ExtractStats(speaker_stats=asdict(speaker_stats))
    draft = read_dialogue(candidates, text, speakers, stats)
    variants = collect_source_variants(text, candidates.audit_keys)
    records = assemble(draft, speakers, archive, texts, costume_prefixes(text), variants, stats)
    supplement, context = _supplements(inputs, draft.supplements)
    del draft, candidates

    avatar = tables.get(AVATAR)
    print("正在提取活动、支线和代理人剧情……")
    extra_rows, extra_stats = extract_extras(
        text,
        speaker_index=speakers,
        scene_order=archive.order,
        quest_names=archive.names,
        candidates=extras,
        avatar_base_data=avatar,
    )
    used_intros = texts.attach_intros(records) | texts.attach_intros(extra_rows)
    version = fetch_source_version(inputs.root, required_files=list(tables.paths))
    published_extra = len(extra_rows)
    playback, playback_summary = build_playback(
        inputs.game_dir,
        inputs.game_version,
        version,
        tables,
        graph,
        text,
        records,
        supplement,
        extra_rows,
        speakers=speakers,
    )
    for row in extra_rows[published_extra:]:
        extra_stats.lines += 1
        extra_stats.speaker_lines += bool(row.get("speaker"))
        for field, target in (("domain", extra_stats.by_domain), ("chapter", extra_stats.groups)):
            target[row[field]] = target.get(row[field], 0) + 1
    extra_stats.candidate_keys += len({r["source_key"] for r in extra_rows[published_extra:]})
    tables.release(ARCHIVE, QUESTS, ONGOING, PERFORM)
    if playback is not None:
        playback_summary["catalog"] = apply_episodes(records, playback, archive.names)
    stats.summarize(records, supplement)
    if any(r.get("video") for r in supplement):
        context["video_subtitles"] = sum(bool(r.get("video")) for r in supplement)
    rows = CorpusRows(records, supplement, extra_rows)
    issues = rows.write(out_dir)

    print("正在提取设定、互动和短信……")
    lore_stats = extract_lore(
        text,
        avatar,
        out_dir,
        speaker_index=speakers,
        data_paths=tables.paths,
        used_intro_keys=used_intros,
        quest_graph=graph,
    )
    narrative = index.write(out_dir / "lore", records, text)
    if playback is not None:
        playback_summary["sha256"] = write_playback(out_dir / "lore", playback)
    if version == "unknown":
        print("数据文件没有可核验的版本来源，manifest 保留输入哈希。")
    write_manifest(
        out_dir,
        rows,
        source_version=version,
        paths=tables.paths,
        game_version=inputs.game_version,
        game_dir=inputs.game_dir,
        stats=stats,
        extra_stats=extra_stats,
        lore_stats=lore_stats,
        issues=issues,
        variant_count=len(variants),
        supplement_context=context,
        narrative=narrative,
        playback=playback_summary,
    )
    print(
        f"主线 {stats.total_lines:,} 条，活动及支线 {extra_stats.lines:,} 条，漫画及过场 {len(supplement):,} 条。"
    )
    return stats
