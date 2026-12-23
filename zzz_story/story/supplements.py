"""Chapter hints, raw subtitles and stable mixed-route identifiers."""

from ..chapters import (
    CHAPTER_ORDER_SCALE,
    chapter_info,
    parse_season_chapter,
    season_chapter_token,
)
from ..clean import CleanedText, clean_text, dialogue_readings
from ..keys import ParsedKey, natural_scene_key

# Comic/CS resources carry no chapter token of their own, so a CS key's prefix
# is its only chapter hint: CS_21_01_010 means season 2, chapter 1.  Season 1
# tokens are irregular (01.5 / 028 / 05.2 ...) and stay explicit; season 2+ is
# derived through chapters.season_chapter_token so that renumbering the main
# story can never silently move old content under a new season again.
CS_SPECIAL_CHAPTERS: dict[str, tuple[str, str, int]] = {
    "00": ("Chapter00", "序章", 10),
    "01": ("Chapter01", "第一季 第一章", 20),
    "01.5": ("Chapter015", "第一季 第一章间章", 25),
    "02": ("Chapter02", "第一季 第二章", 30),
    "02.5": ("Chapter025", "第一季 第二章间章", 40),
    "028": ("Chapter028", "第一季 第二章", 45),
    "03": ("Chapter03", "第一季 第三章", 50),
    "03.5": ("Chapter035", "第一季 第三章间章", 55),
    "04": ("Chapter04", "第一季 第四章", 60),
    "04.5": ("Chapter045", "第一季 第四章间章", 65),
    "05": ("Chapter05", "第一季 第五章", 90),
    "05.2": ("Chapter052", "第一季 第五章", 92),
    "05.5": ("Chapter055", "第一季 第五章间章", 95),
    "05.8": ("Chapter058", "第一季 第五章", 98),
    "Burnice": ("Story_Burnice", "角色过场 · 柏妮思", 1000),
    "Lighter": ("Story_Lighter", "角色过场 · 莱特", 1010),
    "Lycaon": ("Story_Lycaon", "角色过场 · 莱卡恩", 1020),
    "Nekomiya": ("Story_Nekomiya", "角色过场 · 猫又", 1030),
    "QingYi": ("Story_QingYi", "角色过场 · 青衣", 1040),
    "Rina": ("Story_Rina", "角色过场 · 丽娜", 1050),
}


def cs_chapter(token: str) -> tuple[str, str, int]:
    """Resolve a CS prefix into ``(chapter_token, chapter_label, chapter_order)``."""
    special = CS_SPECIAL_CHAPTERS.get(token)
    if special:
        return special
    parsed = parse_season_chapter(token)
    if parsed and parsed[0] >= 2:
        chapter_token = f"Chapter{season_chapter_token(*parsed)}"
        info = chapter_info(chapter_token)
        return chapter_token, info.label, info.order
    return f"CS_{token}", f"过场动画（{token}）", 900 * CHAPTER_ORDER_SCALE


def subtitle(parsed: ParsedKey, raw: str, cleaned: CleanedText) -> dict:
    if parsed.family == "CS":
        token, label, index = cs_chapter(parsed.chapter_token)
    else:
        token, label, index = "Comic", "动态漫画", 999 * CHAPTER_ORDER_SCALE
    return {
        "family": parsed.family,
        "source_key": parsed.key,
        "chapter": token,
        "chapter_label": label,
        "chapter_order": index,
        "scene": parsed.scene,
        "line_no": parsed.line_no or 0,
        "text": cleaned.text,
        "raw_text": raw,
        "text_variants": cleaned.variants,
        "order_source": "source_key",
        "chronology_status": "unknown",
        "context_status": "unlinked" if parsed.family == "Comic" else "chapter_only",
    }


def expand_subtitles(supplement: list[dict]) -> list[dict]:
    supplement.sort(
        key=lambda item: (
            0 if item["family"] == "CS" else 1,
            item.get("chapter_order", 999 * CHAPTER_ORDER_SCALE),
            item["chapter"],
            natural_scene_key(item["scene"]),
            item["line_no"],
            item["source_key"],
        )
    )
    subtitle_rows = []
    for row in supplement:
        cleaned = clean_text(row["raw_text"], "M")
        for side, text, name in dialogue_readings(cleaned, row.get("speaker"), None):
            subtitle = {**row, "text": text, "selected_variant": side}
            if name:
                subtitle["speaker"] = name
            subtitle_rows.append(subtitle)
    _assign_supplement_ids(subtitle_rows)
    return subtitle_rows


def _assign_supplement_ids(records: list[dict]) -> None:
    seen = set()
    for index, record in enumerate(records, 1):
        key = record["source_key"]
        record["line_id"] = "SUP_" + key + (":F" if key in seen else "")
        seen.add(key)
        record["order"] = index
