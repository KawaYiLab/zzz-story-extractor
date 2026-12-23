"""Replay membership is independent of where the corresponding text was stored."""

from __future__ import annotations

from collections import defaultdict

from .evidence import Evidence

# Early chapters use both spellings even within one tape. Keep distinct
# text catalogs and line IDs. Pool only the anchors used for locating tapes.
_CHAPTERS = (
    ("Chapter00", "Chapter000"),
    ("Chapter01", "Chapter010"),
    ("Chapter03", "Chapter030"),
    ("Chapter04", "Chapter040"),
    ("Chapter05", "Chapter050"),
)


def entry_kind(index: Evidence, entry: dict) -> str:
    """An empty media reference alone does not identify a playable battle."""
    if token := entry["media"]:
        return index.media[token]["kind"]
    return "Battle" if "battle_name_key" in entry else "Unknown"


def tape_groups(index: Evidence) -> dict[int, list[int]]:
    """Keep the order of the ArchiveFileQuest records, including gaps in display numbers."""
    groups = defaultdict(list)
    metadata = {}
    for key, episode in index.episodes.items():
        if not (tape := episode.get("tape")):
            continue
        tid = tape["id"]
        if tid != episode.get("tape_id") or metadata.setdefault(tid, tape) != tape:
            raise ValueError(f"回放 {key} 的录像带信息不一致")
        groups[tid].append(key)
    return dict(groups)


def chapter_aliases(chapter: str) -> tuple[str, ...]:
    return next((pair for pair in _CHAPTERS if chapter in pair), (chapter,))


def chapter_episodes(index: Evidence, chapter: str, tokens: set[str]) -> list[int]:
    aliases = chapter_aliases(chapter)
    if len(aliases) > 1:
        tokens = tokens.union(
            token
            for token, item in index.media.items()
            if not item.get("registry_only") and any(s["chapter"] in aliases for s in item["scenes"])
        )
    selected = {
        key
        for key, episode in index.episodes.items()
        if any(entry["media"] in tokens for entry in episode["entries"])
    }
    # A comic, movie or legacy-only episode can have no Chapter* scene.
    # Membership must point to a real HollowArchive record. A number like
    # "3-2" or an adjacent numeric episode ID alone cannot supply the tape.
    for episodes in tape_groups(index).values():
        if not selected.isdisjoint(episodes):
            selected.update(episodes)
    return [k for k in index.episodes if k in selected]


def archive_stats(index: Evidence) -> dict:
    tapes = tape_groups(index)
    assigned = {e for entries in tapes.values() for e in entries}
    unassigned = [e for e in index.episodes if e not in assigned]
    tokens = {entry["media"] for e in assigned for entry in index.episodes[e]["entries"] if entry["media"]}
    legacy = {token for token in tokens if index.media[token].get("legacy_scenes")}
    return {
        "tapes": len(tapes),
        "assigned": len(assigned),
        "unassigned": unassigned,
        "legacy_media": len(legacy),
        "legacy_lines": len({line for key in legacy for line in index.media[key].get("legacy_lines", [])}),
    }


def tape_title(episode: dict) -> str:
    tape = episode["tape"]
    return " · ".join(filter(None, (tape["chapter"], tape["name"]))) or "未命名录像带"


def tape_list(index: Evidence) -> str:
    groups = tape_groups(index)
    output = ["# 录像带目录", "", "使用 `--tape 编号` 查看整盘回放。", ""]
    for key, episodes in groups.items():
        label = tape_title(index.episodes[episodes[0]])
        output.append(f"- `{key}`　{label} · {len(episodes)} 节")
    missing = [e for e in index.episodes.values() if not e.get("tape")]
    if missing:
        output.extend(["", "## 录像带归属未确认", "", "可以使用 `--episode 编号` 单独查看。", ""])
        for item in missing:
            label = item.get("name") or "未命名回放"
            output.append(f"- `{item['id']}`　{label}")
    return "\n".join(output)
