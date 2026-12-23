"""Format-1 output boundary, including validation and provenance."""

from __future__ import annotations

import time
from dataclasses import asdict, dataclass
from pathlib import Path

from .chapters import CHAPTER_ORDER_SCALE, chapter_info
from .extras import ExtraStats
from .fetch import sha256_file
from .manifest import save_manifest
from .narrative import attribution_summary
from .story.model import ExtractStats, SceneKey
from .validate import Issue, validate_records
from .writers import write_jsonl


@dataclass(slots=True)
class CorpusRows:
    story: list[dict]
    supplement: list[dict]
    extra: list[dict]

    def write(self, out_dir: Path) -> list[Issue]:
        issues = validate_records(self.story, self.supplement, self.extra)
        errors = [issue for issue in issues if issue.level == "error"]
        if errors:
            raise ValueError("语料校验失败：" + "；".join(str(issue) for issue in errors[:8]))
        for name, rows in (("story", self.story), ("supplement", self.supplement)):
            write_jsonl(
                ({k: v for k, v in row.items() if v is not None} for row in rows), out_dir / f"{name}.jsonl"
            )
        write_jsonl(self.extra, out_dir / "extra.jsonl")
        return issues


def _quality_metrics(records: list[dict], supplements: list[dict]) -> dict:
    """Report gaps explicitly so a consumer can choose appropriate evidence."""
    scenes: dict[SceneKey, dict] = {}
    for row in records:
        scenes.setdefault(SceneKey.from_record(row), row)
    galgame = [row for row in scenes.values() if row["family"] == "GalGame"]
    by_chapter: dict[str, dict[str, int]] = {}
    for row in galgame:
        counts = by_chapter.setdefault(row["chapter"], {"galgame_scenes": 0, "quest_linked_scenes": 0})
        counts["galgame_scenes"] += 1
        counts["quest_linked_scenes"] += bool(row.get("quest_id"))
    return {
        "galgame_scenes": len(galgame),
        "archive_listed_scenes": sum(row.get("archive_order") is not None for row in galgame),
        "quest_linked_scenes": sum(bool(row.get("quest_id")) for row in galgame),
        "chronology_verified_scenes": 0,
        "unlinked_comic_lines": sum(row.get("context_status") == "unlinked" for row in supplements),
        "by_chapter": by_chapter,
    }


def _chapter_counts(rows: CorpusRows) -> list[dict]:
    chapters = {}
    for key, records in (("lines", rows.story), ("supplement_lines", rows.supplement)):
        for item in records:
            token = item["chapter"]
            if token not in chapters:
                chapters[token] = {
                    "token": token,
                    "label": item["chapter_label"],
                    "order": item["chapter_order"],
                    "known": chapter_info(token).known,
                    "lines": 0,
                    "supplement_lines": 0,
                }
            chapters[token][key] += 1
    return sorted(chapters.values(), key=lambda row: (row["order"], row["token"]))


def _input_hashes(data_paths: dict[str, Path]) -> dict:
    file_hashes = {}
    for rel, path in data_paths.items():
        try:
            file_hashes[rel] = {"sha256": sha256_file(path), "bytes": path.stat().st_size}
        except OSError:
            file_hashes[rel] = {"sha256": "", "bytes": 0}
    return file_hashes


def write_manifest(
    out_dir: Path,
    rows: CorpusRows,
    *,
    source_version: str,
    paths: dict[str, Path],
    game_version: str,
    game_dir: Path | None,
    stats: ExtractStats,
    extra_stats: ExtraStats,
    lore_stats: dict,
    issues: list[Issue],
    variant_count: int,
    supplement_context: dict,
    narrative: dict,
    playback: dict | None = None,
) -> None:
    validation_manifest = {
        "errors": sum(i.level == "error" for i in issues),
        "warnings": sum(i.level == "warning" for i in issues),
        "issues": [asdict(issue) for issue in issues],
    }

    manifest = {
        "generated_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "pipeline_version": 2,
        "language": "CHS",
        "source_version": source_version,
        "chapter_order_scale": CHAPTER_ORDER_SCALE,
        "local_game_version": game_version,
        # Basename only: the manifest travels inside the upload bundle, so the
        # user's absolute game path must not leak into it.
        "game_dir": game_dir.name if game_dir else "",
        "protagonist": "mixed",
        "accuracy_first": True,  # The MCP reads this format-1 field to describe branch coverage.
        "lore_schema_version": 1,
        "counts": {
            "line_keys": stats.line_keys,
            "name_keys": stats.name_keys,
            "selected_keys": stats.selected_keys,
            "total_lines": stats.total_lines,
            "speaker_lines": stats.speaker_lines,
            "supplement_lines": stats.supplement_lines,
            "lore": lore_stats,
            "extra_lines": extra_stats.lines,
            "extra_by_domain": extra_stats.by_domain,
        },
        "chapter_numbering": "第N季第M章 => Chapter{(N-1)*100 + M*10}",
        "ordering": {"mode": "catalog", "chronology_status": "unknown"},
        "narrative": narrative,
        "quality": _quality_metrics(rows.story, rows.supplement),
        "chapters": _chapter_counts(rows),
        "validation": validation_manifest,
        "files": _input_hashes(paths),
        "attribution": attribution_summary(rows.story),
        "reviewed_placeholder_lines": sum(
            record.get("content_status") == "reviewed_placeholder" for record in rows.story
        ),
        "source_variant_entries": variant_count,
        "supplement_context": supplement_context,
    }

    if playback is not None:
        manifest["playback"] = playback
    save_manifest(out_dir, manifest)
