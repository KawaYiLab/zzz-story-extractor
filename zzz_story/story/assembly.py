"""Turn selected dialogue into format-1 rows, then label and order whole scenes."""

from ..chapters import chapter_info
from ..narrative import annotate_attribution, annotate_content
from ..source_audit import annotate_source_variants
from ..speakers import SpeakerIndex
from .attribution import (
    NAME_IGNORE,
    OPTION_SPEAKERS,
    PLAYER_NAMES,
    _mark_unattributed_scenes,
    _normalize_speaker,
    _speaker_identity,
)
from .catalog import Archive, SceneText
from .model import Dialogue, Draft, ExtractStats, SceneKey
from .order import _scene_metadata, order_lines


def _cast(draft: Draft, scene: SceneKey) -> list[str]:
    names = draft.names.get(scene)
    if names is None:
        names = draft.chapter_names.get((scene.chapter, scene.scene), [])
    return list(dict.fromkeys(s for name in names if (s := name.strip()) and s not in NAME_IGNORE))


def _line_role(line: Dialogue, speakers: SpeakerIndex, has_voice: bool) -> tuple[str | None, str]:
    name = _normalize_speaker(line.speaker, line.side or "M")
    if name in OPTION_SPEAKERS:
        return None, "option"
    if name in NAME_IGNORE:
        name = None
    key = line.parsed.key
    if (not name or name in PLAYER_NAMES) and (speakers.is_option(key) or "_Opt" in key):
        return None, "option"
    if name:
        return name, "dialogue"
    return None, "unknown" if has_voice else "narration"


def _record(
    line: Dialogue, cast: list[str], speakers: SpeakerIndex, archive: Archive, costumes: frozenset[str]
) -> dict:
    parsed = line.parsed
    chapter = chapter_info(parsed.chapter_token)
    info = speakers.lookup(parsed.key)
    has_voice = bool(info and info.has_voice)
    speaker, role = _line_role(line, speakers, has_voice)
    speaker_id, form = _speaker_identity(speaker, costumes)
    metadata = _scene_metadata(parsed.family, parsed.scene, archive.order)
    row = {
        "line_id": "",
        "chapter": parsed.chapter_token,
        "chapter_label": chapter.label,
        "chapter_order": chapter.order,
        "scene": parsed.scene,
        "scene_act": 0,
        "scene_title": None,
        "quest_name": archive.names.get(metadata["quest_id"]),
        "family": parsed.family,
        "line_no": parsed.line_no or 0,
        "sub_no": parsed.sub_no,
        "variant": parsed.variant,
        "speaker": speaker,
        "speaker_alias": info.alias if info else None,
        "speaker_confidence": round(info.confidence, 3) if info else 0.0,
        "speaker_source": info.source if info and speaker else ("voice" if has_voice else "none"),
        "has_voice": has_voice,
        "text": line.text,
        "raw_text": line.raw if line.raw != line.text else None,
        "text_variants": line.variants,
        "selected_variant": line.side,
        "source_key": parsed.key,
        "line_type": role,
        "scene_speakers": cast,
        "order": 0,
        **metadata,
        "speaker_id": speaker_id,
        "speaker_form": form,
    }
    if info and info.timeline:
        row["timeline"] = info.timeline
    if info and info.perform:
        row["perform"] = info.perform
    return row


def assemble(
    draft: Draft,
    speakers: SpeakerIndex,
    archive: Archive,
    texts: SceneText,
    costumes: frozenset[str],
    variants: list[dict],
    stats: ExtractStats,
) -> list[dict]:
    records = []
    for line in draft.lines:
        scene = SceneKey.from_key(line.parsed)
        row = _record(line, _cast(draft, scene), speakers, archive, costumes)
        row["scene_title"] = texts.lookup(*scene)
        stats.options_count += row["line_type"] == "option"
        records.append(row)
    annotate_source_variants(records, variants)
    _mark_unattributed_scenes(records)
    annotate_attribution(records)
    annotate_content(records)
    order_lines(records, archive.order)
    return records
