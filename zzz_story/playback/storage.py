"""The optional static playback index in a format-1 bundle."""

from __future__ import annotations

import re
import struct
from collections import Counter
from collections.abc import Callable, Iterable
from pathlib import Path

from ..fetch import sha256_file
from ..message_config import MESSAGE_TABLES
from ..sources.city_modes import connect_modes
from ..sources.city_objectives import connect_objectives
from ..sources.city_photos import connect_photos
from ..sources.city_rewards import connect_rewards
from ..sources.city_tutorials import connect_tutorials
from ..sources.gameplay import SourceMismatch, data_manifest, load_assets
from ..sources.playback_resources import Resources
from ..sources.playback_tables import load_tables, verify_snapshot
from ..sources.season_access import check_season_access, connect_season_access
from ..sources.season_conditions import (
    check_season_conditions,
    connect_season_conditions,
)
from ..sources.season_detours import check_detours, connect_detours
from ..sources.season_guides import verify_catalog
from ..sources.season_tasks import connect_season
from ..sources.tables import AVATAR, InputTables
from ..speakers import SpeakerIndex
from ..story.quests import QuestGraph
from ..textmap import TextMap
from ..writers import write_jsonl
from .archive import archive_stats
from .audit import chapter_reports
from .branch_staging import check_staging, connect_staging
from .city_resume import connect_resume
from .dialogue import connect_dialogues, dialogue_counts
from .epilogue_route import connect_epilogue
from .epilogue_sequence import connect_sequence
from .evidence import Evidence
from .legacy import legacy_counts
from .legacy_city import connect_locations, location_counts
from .movies import connect_movies
from .outcomes import outcome_counts
from .relations import path_calls
from .rescue_city import connect_rescue_city
from .rescue_excerpts import connect_excerpts
from .rescue_gal import connect_rescue_dialogues
from .script_notes import connect_script_notes
from .signals import connect_signals
from .special_catalog import connect_special_catalog
from .voice import route_projections

SCHEMA = 1
FILES = {k: f"narrative/playback/{k}.jsonl" for k in ("steps", "flows", "media", "episodes", "journey")}
ALL_FILES = {**FILES, "legacy": "narrative/playback/legacy.jsonl"}


def index_files(summary: dict) -> dict:
    # Keep old five-member packages readable. Never follow a path supplied
    # by a bundle until it matches one of the known layouts exactly.
    if summary.get("files") == ALL_FILES:
        return ALL_FILES
    if summary.get("files") == FILES:
        return FILES
    raise ValueError("当前包缺少受支持的播放索引")


def build_playback(
    game: Path | None,
    game_version: str,
    version: str,
    inputs: InputTables,
    graph: QuestGraph,
    text: TextMap,
    story: list[dict],
    supplement: list[dict],
    extra: list[dict],
    *,
    speakers: SpeakerIndex | None = None,
) -> tuple[Evidence | None, dict]:
    """Opt out explicitly on missing or mixed snapshots. Never combine differing revisions."""
    unavailable = {"schema_version": SCHEMA, "status": "unavailable"}
    if game is None:
        return None, {**unavailable, "reason": "no_game"}
    if version != "3.4.0" or not re.search(r"(?<!\d)3\.4\.0$", game_version):
        return None, {**unavailable, "reason": "unsupported_version"}
    manifest = data_manifest(game)
    if not manifest:
        return None, {**unavailable, "reason": "no_data_manifest"}
    print("正在核对本机任务条件、场景脚本和演出资源……", flush=True)
    try:
        assets = load_assets(game, manifest)
        tables = load_tables(assets, graph)
        verify_snapshot(tables, inputs)
    except (OSError, ValueError, KeyError, IndexError, TypeError, struct.error) as exc:
        print(f"本机数据无法与快照核对，跳过播放索引（{exc}）。")
        reason = "source_mismatch" if isinstance(exc, SourceMismatch) else "invalid_data"
        return None, {**unavailable, "reason": reason}
    try:
        resources = Resources.open(game)
    except (OSError, ValueError, KeyError, struct.error) as exc:
        resources = None
        resource_status = {"status": "unavailable", "reason": type(exc).__name__}
    index = Evidence.build(assets, tables, graph, text, story, supplement, extra, resources)
    connect_resume(index, assets, text)
    connect_rewards(index, assets, inputs, text)
    connect_photos(index, assets, text)
    connect_modes(index, assets)
    connect_season(index, assets)
    connect_season_conditions(index, tables, assets, text)
    connect_season_access(index, inputs, tables, assets, text)
    connect_detours(index, assets, tables, text)
    if resources:
        connect_tutorials(index, assets, tables, text, resources)
        connect_movies(index, resources, text, story, supplement, avatars=inputs.get(AVATAR))
        pending = connect_dialogues(
            index,
            resources,
            story,
            extra,
            speakers=speakers,
            text=text,
            data=assets,
            message_items=inputs.get(MESSAGE_TABLES[-1]),
        )
        connect_locations(index, assets, text, story=story, extra=extra)
        connect_special_catalog(index, resources, tables, text, extra, assets, story=story, pending=pending)
        connect_script_notes(index, resources, tables, story, extra, text)
        connect_signals(index, resources)
    connect_objectives(index, assets, text)
    if resources:
        connect_rescue_city(index, resources, tables, assets, text, speakers, extra)
        connect_rescue_dialogues(index, resources, tables, text, speakers, extra, other=(story, supplement))
        connect_excerpts(index, resources, tables, text, speakers, extra, other=(story, supplement))
        resource_status = {
            "manifest_sha256": resources.digest,
            "missing_blocks": sorted(resources.missing),
        }
    index.diagnostics["resources"] = resource_status
    connect_staging(index, story)
    for token, routes in route_projections(index, story, extra):
        if routes:
            index.media[token]["line_routes"] = routes
    if "points" in index.diagnostics.get("city_objectives", {}):
        corpus = {r["line_id"]: r for source in (story, supplement, extra) for r in source}
        connect_epilogue(index, corpus)
        connect_sequence(index, corpus)
    summary = {
        "schema_version": SCHEMA,
        "status": "partial",
        "method": "static_control_flow",
        "files": ALL_FILES if index.legacy else FILES,
        "counts": counts(index),
        "diagnostics": index.diagnostics,
        "chapters": chapter_reports(index, story),
    }
    print(f"已建立 {len(index.flows):,} 份脚本索引，{summary['counts']['matched_steps']:,} 个步骤有状态变更路径。")
    return index, summary


def counts(index: Evidence) -> dict:
    stats = Counter()
    for key, step in index.steps.items():
        terms = step["completion"]["terms"]
        for kind in ("suite", "variable"):
            relevant = [t for t in terms if kind in t]
            if relevant:
                stats[f"{kind}_steps"] += 1
                stats[f"{kind}_matched"] += any(t["incoming"] for t in relevant)
        if step["phase_events"]:
            stats["phase_steps"] += 1
        if step["city_events"]:
            stats["city_steps"] += 1
        if step.get("from_previous"):
            stats["multi_source_steps_with_direct_link"] += 1
        incoming = list(index.incoming(key))
        if not incoming:
            continue
        stats["matched_steps"] += 1
        stats["single_path_steps"] += len(incoming) == 1
        calls = {token for f, p in incoming for token in path_calls(f, p)}
        stats["steps_with_calls"] += bool(calls)
        stats["steps_with_lines"] += any(index.media[token]["lines"] for token in calls)
    return {
        **{name: len(getattr(index, name)) for name in (ALL_FILES if index.legacy else FILES)},
        **stats,
        **dialogue_counts(index),
        **outcome_counts(index),
        **legacy_counts(index),
        **location_counts(index),
        "archive": archive_stats(index),
        "paths": sum(len(flow["paths"]) for flow in index.flows.values()),
        "member_activation_flows": sum("member_activation" in flow for flow in index.flows.values()),
        "linked_media": sum(bool(item["lines"]) for item in index.media.values()),
        "registry_only_media": sum(item.get("registry_only") is True for item in index.media.values()),
        "movies_timed": sum("movie" in item for item in index.media.values()),
        "movie_lines_timed": len({k for item in index.media.values() if "movie" in item for k in item["lines"]}),
    }


def write_playback(lore: Path, index: Evidence) -> dict[str, str]:
    files = ALL_FILES if index.legacy else FILES
    for name, path in files.items():
        # Bundle members use LF on every platform. Digest the exact bytes a
        # reader gets after unwrapping the JSON string, including on Windows.
        write_jsonl(getattr(index, name).values(), lore / path, newline="\n")
    return {name: sha256_file(lore / path) for name, path in files.items()}


def read_playback(rows: Callable[[str], Iterable[dict]], summary: dict, *, input_files=None) -> Evidence:
    if summary.get("status") == "unavailable":
        raise ValueError(f"当前包未建立播放索引（{summary.get('reason')}）")
    if (
        summary.get("schema_version") != SCHEMA
        or summary.get("method") != "static_control_flow"
        or summary.get("status") != "partial"
    ):
        raise ValueError("当前包缺少受支持的播放索引")
    data = {}
    for name, path in index_files(summary).items():
        members = {}
        for row in rows(f"lore/{path}"):
            key = row["id"]
            if key in members:
                raise ValueError(f"播放索引 {name} 重复 ID {key}")
            members[key] = row
        if len(members) != summary["counts"][name]:
            raise ValueError(f"播放索引 {name} 数量与清单不符")
        data[name] = members
    index = Evidence(**data, diagnostics=summary["diagnostics"])
    check_season_conditions(index)
    check_detours(index)
    check_season_access(index, input_files)
    verify_catalog(index)
    check_staging(index)
    return index
