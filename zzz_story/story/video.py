"""Video subtitles keyed by a Procedure resource stem, introduced after CS_*."""

from __future__ import annotations

import re
from collections import defaultdict
from collections.abc import Iterable

from ..chapters import chapter_info, tl_chapter_token
from ..clean import clean_text, dialogue_readings
from ..sources.tables import Perform
from ..textmap import TextMap

_RESOURCE = re.compile(r"Procedure/((C\d\d)0_EP\d+)([BG]?)(?:\.usm)?")
_LINE = re.compile(r"((C\d\d)0_EP\d+)([BG]?)_(\d+)(_Lyric)?")


def resource(path: str) -> str | None:
    match = _RESOURCE.fullmatch(path)
    return match[1] if match else None


def video_subtitles(
    performances: Iterable[Perform], text: TextMap, *, clips: dict[str, set[str]] | None = None
) -> list[dict]:
    registered = defaultdict(set)
    for row in performances:
        for path in (row.asset, row.alternate_asset):
            if stem := resource(path):
                registered[stem].add(row.id)
    if not registered and not clips:
        return []
    result = []
    for key in clips if clips is not None else text.keys():
        if clips is not None and (match := re.fullmatch(r"(Csr_(C\d\d)_\w+)_(\d+)", key)):
            stem, tag, number = match.groups()
            variant = lyric = None
            ids = clips[key]
        elif key.startswith("C") and (match := _LINE.fullmatch(key)):
            stem, tag, variant, number, lyric = match.groups()
            ids = registered.get(stem)
        else:
            continue
        if not ids or not (chapter := tl_chapter_token(tag)):
            continue
        raw = text.get(key)
        # Text tracks can split B and G even when the video is shared. Only
        # reciprocal B/G positions may hide a reading in the selected view.
        side = {"B": "M", "G": "F"}.get(variant)
        peer = None
        if side:
            opposite = "G" if variant == "B" else "B"
            alternate = f"{stem}{opposite}_{number}{lyric or ''}"
            if text.get(alternate):
                peer = alternate
        info = chapter_info(chapter)
        cleaned = clean_text(raw, side or "M")
        if not cleaned.text:
            continue
        for reading, value, _ in dialogue_readings(cleaned, None, side):
            result.append(
                {
                    "family": "CS",
                    "source_key": key,
                    "chapter": chapter,
                    "chapter_label": info.label,
                    "chapter_order": info.order,
                    "scene": stem,
                    "line_no": int(number),
                    "text": value,
                    "raw_text": raw,
                    "text_variants": cleaned.variants,
                    "selected_variant": reading,
                    "order_source": "video_subtitle_key",
                    "chronology_status": "unknown",
                    "context_status": "video_resource",
                    "video": {
                        "resource": stem,
                        "perform_ids": sorted(ids),
                        "paired_key": peer,
                        "lyric": bool(lyric),
                    },
                }
            )
    result.sort(key=lambda r: (r["chapter_order"], r["scene"], r["line_no"], r["source_key"]))
    return result
