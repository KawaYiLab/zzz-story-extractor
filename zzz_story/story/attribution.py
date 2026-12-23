"""Normalize a display name independently of resource order or scene lookup."""

import re

from ..clean import clean_text
from ..speakers import _MANUAL_ALIASES, normalize_name

NAME_IGNORE = {"选项", "玩家选项", "旁白"}
OPTION_SPEAKERS = {"选项", "玩家选项"}
PLAYER_NAMES = {"铃", "哲"}

# Fallback costume / flashback forms of the two protagonists, mirroring the
# game's GalNPC<Form>Belle / GalNPC<Form>Wise table.  The live extraction
# derives the actual set from the TextMap (see ``costume_prefixes``) and only
# falls back to this list when those keys are unavailable:
#   玩家铃/玩家哲, 学生铃/学生哲, 道士铃/道士哲, 泳装铃/泳装哲, 佩洛伊斯铃/佩洛伊斯哲
# A bare "short name ending in 铃/哲" rule would also catch props such as 门铃.
DEFAULT_COSTUME_PREFIXES = frozenset({"玩家", "学生", "道士", "泳装", "佩洛伊斯"})


def _speaker_identity(speaker: str | None, costumes: frozenset[str]) -> tuple[str | None, str | None]:
    """Separate proven display-name forms from identity; do not merge by substring."""
    if not speaker:
        return None, None
    if _protagonist_side(speaker, costumes):
        return speaker[-1], speaker[:-1] or None
    match = re.fullmatch(r"(林德薇恩)「(中挽昼|皮肤版)」", speaker)
    if match:
        return match.group(1), match.group(2)
    return speaker, None


def _normalize_speaker(speaker: str | None, gender: str) -> str | None:
    """Clean display names that come straight from Perform avatar keys."""
    if not speaker:
        return None
    if "{" in speaker:
        speaker = clean_text(speaker, gender).text
    speaker = speaker.strip()
    if speaker.isascii():
        speaker = _MANUAL_ALIASES.get(normalize_name(speaker), speaker)
    return speaker or None


def _mark_unattributed_scenes(records: list[dict]) -> None:
    """Use ``unknown`` instead of ``narration`` where speaker data is absent.

    A speaker-less line is only plausible narration when the scene has
    speaker data at all; scenes without any (Bubble/Ongoing families, some
    prologue tables) are simply not covered by the Perform scan.
    """
    attributed = {
        (record["chapter"], record["scene"], record["family"]) for record in records if record["speaker"]
    }
    # These families are character barks / UI dialogue, never narration.
    non_narration = {
        "BubbleStory",
        "Bubble",
        "OngoingLevel",
        "OngoingMainCity",
        "Ongoing",
        "OngoingAntique",
        "ChatPlus",
        "Timeline",
    }
    for record in records:
        if record["line_type"] != "narration":
            continue
        if record["family"] in non_narration:
            record["line_type"] = "unknown"
        elif (record["chapter"], record["scene"], record["family"]) not in attributed:
            record["line_type"] = "unknown"


def costume_prefixes(text_map) -> frozenset[str]:
    """Derive protagonist costume prefixes from ``GalNPC<Form>Belle`` names.

    ``GalNPCStudentBelle => 学生铃`` yields ``学生``; the base ``GalNPCBelle``
    (``铃``) and combined names (``铃&伊芙琳``) are skipped.  Deriving the set
    keeps the branch folding working when a new version adds a costume form.
    """
    prefixes: set[str] = set()
    for key, value in text_map.items():
        if not key.startswith("GalNPC") or not key.endswith("Belle"):
            continue
        if not isinstance(value, str) or len(value) < 2 or value[-1] != "铃":
            continue
        prefix = value[:-1]
        if prefix:
            prefixes.add(prefix)
    return frozenset(prefixes) or DEFAULT_COSTUME_PREFIXES


def _protagonist_side(name: str | None, costumes: frozenset[str] = DEFAULT_COSTUME_PREFIXES) -> str | None:
    """``"M"`` for 哲 (incl. 学生哲/道士哲/…), ``"F"`` for 铃, else ``None``."""
    if not name:
        return None
    if name in {"哲", "铃"}:
        return "M" if name == "哲" else "F"
    if name[-1] in "铃哲" and name[:-1] in costumes:
        return "M" if name[-1] == "哲" else "F"
    return None
