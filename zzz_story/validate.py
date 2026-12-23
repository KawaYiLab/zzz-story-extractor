"""Post-extraction validation.

The one structural invariant that is easy to break when the game renumbers
chapters: a supplement group (CS cutscene subtitles) must never land on a
main-story chapter token that belongs to a different season.  In 3.2.0 the
season-2 CS keys (``CS_21`` .. ``CS_25``) were still mapped to
``Chapter210`` .. ``Chapter250`` while those tokens had already become
season 3, so every season-3 chapter silently carried another season's
subtitles.  ``validate_records`` is the regression guard for that class of
bug, and ``validate_output`` runs it over a finished extraction directory.
"""

from __future__ import annotations

import json
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

from .chapters import chapter_info
from .domains.quest_steps import verify_quest_documents
from .fetch import sha256_file
from .manifest import read_manifest
from .narrative import reviewed_outline
from .playback.storage import ALL_FILES, SCHEMA, index_files, read_playback
from .playback.verification import verify_playback
from .story.index import QUEST_INDEX, SCENE_INDEX
from .story.verification import verify_index


@dataclass(frozen=True)
class Issue:
    level: str  # error | warning | info
    code: str
    message: str

    def __str__(self) -> str:
        return f"[{self.level}] {self.code}: {self.message}"


def _chapter_labels(rows: list[dict]) -> dict[str, set[str]]:
    labels: dict[str, set[str]] = {}
    for row in rows:
        chapter = row.get("chapter") or ""
        label = row.get("chapter_label") or ""
        labels.setdefault(chapter, set()).add(label)
    return labels


def validate_records(records: list[dict], supplements: list[dict] | None = None,
                     extras: list[dict] | None = None, discarded: list[dict] | None = None) -> list[Issue]:
    """Check a parsed extraction in memory.  Cheap enough to run on every extract."""
    issues: list[Issue] = []

    if not records:
        issues.append(Issue("error", "empty-story", "主线记录为空，抽取参数或数据源可能有问题"))
        return issues

    all_rows = records + (supplements or []) + (extras or [])
    keys = {}
    for row in all_rows:
        if key := row.get("source_key"):
            keys.setdefault(key, []).append(row)
    for key, rows in keys.items():
        if len(rows) == 1:
            continue
        if (len(rows) == 2 and {row.get("selected_variant") for row in rows} == {"M", "F"}
                and len({(row.get("text"), row.get("speaker")) for row in rows}) == 2):
            continue
        issues.append(Issue("error", "duplicate-source-key", f"正文存在重复来源键：{key}"))
    empty = [row for row in all_rows if "text" in row and (not isinstance(row["text"], str) or not row["text"].strip())]
    if empty:
        issues.append(Issue("error", "empty-text", f"{len(empty)} 条记录正文为空或不是字符串"))
    removed = [row for row in discarded or [] if row.get("record_kind") != "name"]
    removed_keys = Counter(row.get("source_key") for row in removed)
    if any(count > 1 for count in removed_keys.values()) or keys.keys() & removed_keys.keys():
        issues.append(Issue("error", "discard-overlap", "删减来源键重复或同时存在于正文"))
    bad_pairs = [row for row in removed if row.get("paired_source_key") not in keys
                 or not row.get("reason") or not isinstance(row.get("raw_text"), str)]
    if bad_pairs:
        issues.append(Issue("error", "discard-pair", f"{len(bad_pairs)} 条删减缺少原文、原因或最终保留的配对来源"))
    unclassified = [row for row in records if reviewed_outline(row) and row.get("content_status") != "reviewed_placeholder"]
    if unclassified:
        issues.append(Issue("warning", "unclassified-placeholder", f"{len(unclassified)} 条已核对的剧情占位说明仍作为正式正文显示（例如 {unclassified[0].get('source_key')}）"))
    bad_placeholders = [row for row in records if row.get("content_status") == "reviewed_placeholder"
                        and (row.get("speaker") or row.get("scene_speakers") or row.get("line_type") != "placeholder")]
    if bad_placeholders:
        issues.append(Issue("error", "placeholder-attribution", "剧情占位说明仍含对白署名或出场名单"))
    missing = sum(not isinstance(row.get("line_id"), str) or not row["line_id"].strip() for row in all_rows)
    if missing:
        issues.append(Issue("error", "missing-line-id", f"{missing} 条记录缺少有效 line_id"))
    ids = Counter(row["line_id"] for row in all_rows if isinstance(row.get("line_id"), str) and row["line_id"].strip())
    duplicates = sum(count - 1 for count in ids.values() if count > 1)
    if duplicates:
        example = next(line_id for line_id, count in ids.items() if count > 1)
        issues.append(
            Issue("error", "duplicate-line-id", f"{duplicates} 条重复 line_id（例如 {example}）")
        )

    main_labels = _chapter_labels(records)
    for chapter, labels in main_labels.items():
        if len(labels) > 1:
            issues.append(
                Issue("error", "chapter-label-conflict", f"章节 {chapter} 出现多个标题：{sorted(labels)}")
            )
        if chapter and not chapter_info(chapter).known:
            issues.append(
                Issue(
                    "warning",
                    "unknown-chapter",
                    f"章节 {chapter} 不在章节表内，已按规则推导为「{chapter_info(chapter).label}」",
                )
            )

    supplement_labels = _chapter_labels(supplements or [])
    for chapter, labels in supplement_labels.items():
        if chapter not in main_labels:
            continue
        main_label = sorted(main_labels[chapter])[0]
        if all(label == main_label for label in labels):
            continue
        issues.append(
            Issue(
                "error",
                "supplement-chapter-shadow",
                f"补充文本被挂到主线章节 {chapter}（{main_label}）上，标题却是 {sorted(labels)}；"
                "章节编号可能又变过，请检查 CS 编号映射（chapters.season_chapter_token）",
            )
        )

    return issues


def validate_narrative(out_dir: Path, metadata: dict, records: list[dict] | None = None,
                       supplements: list[dict] | None = None, extras: list[dict] | None = None) -> None:
    """Check the serialized index before publication. Legacy format-1 packages remain valid."""
    if not isinstance(metadata, dict):
        raise ValueError("语料清单应为 JSON 对象")
    if metadata.get("pipeline_version") != 2 and "narrative" not in metadata:
        return
    lore = out_dir / "lore"
    for path in (lore / QUEST_INDEX, lore / SCENE_INDEX):
        if not path.is_file():
            raise ValueError(f"缺少剧情索引 {path.name}")
    try:
        if records is None:
            records = _read_jsonl(out_dir / "story.jsonl")
        quests = _read_jsonl(lore / QUEST_INDEX)
        graph = verify_index(records, quests, _read_jsonl(lore / SCENE_INDEX), metadata["narrative"])
        verify_quest_documents(graph, quests, _iter_jsonl(lore / "documents.jsonl"), metadata["counts"]["lore"])
        playback = metadata.get("playback")
        if playback is None or playback.get("status") == "unavailable":
            if playback is not None and (playback.get("schema_version") != SCHEMA or not playback.get("reason")):
                raise ValueError("缺少播放索引状态说明")
            if any((lore / path).exists() for path in ALL_FILES.values()):
                raise ValueError("播放索引与清单状态不符")
        else:
            for name, path in index_files(playback).items():
                if not (lore / path).is_file():
                    raise ValueError(f"缺少播放索引 {path}")
                if sha256_file(lore / path) != playback["sha256"].get(name):
                    raise ValueError(f"播放索引文件与清单不符 {path}")
            index = read_playback(lambda path: _iter_jsonl(out_dir / path), playback, input_files=metadata.get("files", {}))
            verify_playback(index, graph, records,
                            supplements if supplements is not None else _read_jsonl(out_dir / "supplement.jsonl"),
                            extras if extras is not None else _read_jsonl(out_dir / "extra.jsonl"), playback)
    except (KeyError, TypeError, AttributeError, IndexError) as exc:
        raise ValueError(f"剧情索引字段无效：{exc}") from exc


def validate_output(out_dir: Path) -> list[Issue]:
    """Validate an extraction directory, including optional narrative indexes."""
    out_dir = Path(out_dir)
    story = out_dir / "story.jsonl"
    if not story.exists():
        return [Issue("error", "missing-output", f"找不到 {story}，请先运行 extract")]

    records = _read_jsonl(story)
    supplements = _read_jsonl(out_dir / "supplement.jsonl")
    extras = _read_jsonl(out_dir / "extra.jsonl")
    discarded = _read_jsonl(out_dir / "discarded.jsonl") + _read_jsonl(out_dir / "extra-discarded.jsonl")
    issues = validate_records(records, supplements, extras, discarded)
    manifest = out_dir / "manifest.json"
    if manifest.is_file():
        try:
            metadata = read_manifest(out_dir)
            validate_narrative(out_dir, metadata, records, supplements, extras)
        except (OSError, ValueError) as exc:
            issues.append(Issue("error", "invalid-narrative-index", f"清单或剧情索引校验失败：{exc}"))
    return issues


def _read_jsonl(path: Path) -> list[dict]:
    return list(_iter_jsonl(path))


def _iter_jsonl(path: Path):
    if not path.exists():
        return
    with path.open(encoding="utf-8") as handle:
        for line in handle:
            if line.strip():
                yield json.loads(line)
