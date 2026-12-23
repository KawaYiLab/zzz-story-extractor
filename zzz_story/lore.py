"""Compose the lore domains and their format-1 source catalog."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from . import lore_machine as machine_output
from .domains.agents import _extract_agents
from .domains.cinema import _extract_cinema, extract_cinema_extra
from .domains.codex import extract_glossary_codex
from .domains.collectibles import extract_equipment_extra
from .domains.commissions import extract_commissions
from .domains.equipment import _extract_equipment
from .domains.glossary import _extract_glossary
from .domains.listing import write_index
from .domains.messages import extract_messages
from .domains.news import extract_interknot_extra
from .domains.npcs import extract_npc_profiles, load_bmw_character_entries
from .domains.quest_steps import extract_quest_steps
from .message_config import load_message_metadata
from .story.quests import QuestGraph
from .street_dialogue import extract_street
from .textmap import TextMap


@dataclass(slots=True)
class LoreRun:
    text: machine_output.SourceTextMap
    root: Path
    avatar: dict | list | None
    speakers: Any
    paths: dict[str, Path] | None
    protagonist: str
    used_intro_keys: set[str] | None
    quests: QuestGraph | None
    # Item stories already covered by an agent profile must not be re-indexed.
    handled_awaken_ids: set[str] = field(default_factory=set)


def _characters(run: LoreRun) -> dict[str, int]:
    text = run.text
    folder = run.root / "agents"
    entries = load_bmw_character_entries(text.source, run.paths, protagonist=run.protagonist)
    names: dict[str, str] = {}
    streams: dict[str, list[dict]] = defaultdict(list)
    merged: set[str] = set()
    playable = _extract_agents(
        text,
        run.avatar,
        folder,
        speaker_index=run.speakers,
        protagonist=run.protagonist,
        playable_name_to_aid=names,
        handled_awaken_ids=run.handled_awaken_ids,
        npc_entity_ids={"cat_inkky"} | {entry["id"] for entry in entries},
        npc_dialogue_streams=streams,
        bmw_entries=entries,
        merged_bmw_ids=merged,
    )
    npcs = extract_npc_profiles(
        text,
        folder,
        run.paths,
        names,
        protagonist=run.protagonist,
        npc_dialogue_streams=streams,
        bmw_entries=entries,
        merged_bmw_ids=merged,
    )
    return {**playable, **npcs}


def _equipment(run: LoreRun) -> dict[str, int]:
    folder = run.root / "equipment"
    return {
        **_extract_equipment(run.text, folder, run.avatar, protagonist=run.protagonist),
        **extract_equipment_extra(
            run.text, folder, handled_awaken_ids=run.handled_awaken_ids, protagonist=run.protagonist
        ),
    }


def _extract_interknot(
    tm: TextMap, knot_dir: Path, *, message_metadata: dict | None = None, protagonist: str = "M"
) -> dict[str, int]:
    knot_dir.mkdir(parents=True, exist_ok=True)
    return {
        **extract_commissions(tm, knot_dir, protagonist),
        **extract_messages(tm, knot_dir, message_metadata, protagonist),
    }


def _interknot(run: LoreRun) -> dict[str, int]:
    folder = run.root / "interknot"
    messages = load_message_metadata(run.paths, run.text, protagonist=run.protagonist)
    return {
        **_extract_interknot(run.text, folder, message_metadata=messages, protagonist=run.protagonist),
        **extract_interknot_extra(run.text, folder, data_paths=run.paths, protagonist=run.protagonist),
    }


def _cinema(run: LoreRun) -> dict[str, int]:
    folder = run.root / "cinema"
    return {
        **_extract_cinema(run.text, folder, protagonist=run.protagonist),
        **extract_cinema_extra(run.text, folder, protagonist=run.protagonist),
    }


def _glossary(run: LoreRun) -> dict[str, int]:
    folder = run.root / "glossary"
    return {
        **_extract_glossary(run.text, folder, protagonist=run.protagonist),
        **extract_glossary_codex(
            run.text,
            folder,
            data_paths=run.paths,
            protagonist=run.protagonist,
            used_intro_keys=run.used_intro_keys,
        ),
    }


def _street(run: LoreRun) -> dict[str, int]:
    return extract_street(run.text, run.root / "street", speaker_index=run.speakers, protagonist=run.protagonist)


def _steps(run: LoreRun) -> dict[str, int]:
    return extract_quest_steps(run.quests, run.text.machine, run.root) if run.quests is not None else {}


# Stable registry order also preserves the document order of existing bundles.
# Characters consume awakening stories before equipment handles the remainder.
DOMAINS: tuple[Callable[[LoreRun], dict[str, int]], ...] = (
    _characters,
    _equipment,
    _interknot,
    _cinema,
    _glossary,
    _street,
    _steps,
)


def extract_lore(
    text_map: TextMap,
    avatar_base_data: dict[str, Any] | list[Any] | None,
    out_dir: Path,
    *,
    speaker_index=None,
    data_paths: dict[str, Path] | None = None,
    protagonist: str = "M",
    used_intro_keys: set[str] | None = None,
    quest_graph: QuestGraph | None = None,
) -> dict[str, int]:
    """Extract all worldview / lore categories and output structured Markdown files."""
    lore_dir = out_dir / "lore"
    if lore_dir.exists():
        raise FileExistsError(f"设定目录已存在：{lore_dir}")
    lore_dir.mkdir(parents=True, exist_ok=True)

    machine = machine_output.Documents(text_map, protagonist)
    run = LoreRun(
        machine_output.SourceTextMap(text_map, machine),
        lore_dir,
        avatar_base_data,
        speaker_index,
        data_paths,
        protagonist,
        used_intro_keys,
        quest_graph,
    )
    stats: dict[str, int] = {}
    for domain in DOMAINS:
        counts = domain(run)
        if repeated := counts.keys() & stats.keys():
            raise ValueError(f"{domain.__name__} 重复写入统计项 {sorted(repeated)}")
        machine.end()
        stats.update(counts)
    write_index(lore_dir, stats)
    stats.update(machine.write(lore_dir))
    return stats
