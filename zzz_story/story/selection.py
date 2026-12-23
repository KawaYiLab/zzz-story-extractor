"""Select sources once, resolve variants before attributing dialogue."""

from functools import cache

from ..clean import clean_text, dialogue_readings
from ..content import ContentKey
from ..dedupe import display_side
from ..keys import LEGACY_GALGAME_RE, parse_key, source_gender_pairs
from ..partner_dialogue import PARTNER_DIALOGUE_PREFIXES
from ..sources.rescue_chat import LINE as RESCUE_LINE
from ..sources.rescue_excerpts import NEW_KEYS as RESCUE_EXCERPTS
from ..sources.rescue_gal import PREFIX as RESCUE_GAL
from ..speakers import SpeakerIndex
from ..street_dialogue import STREET_DIALOGUE_PREFIXES
from ..textmap import TextMap
from .model import Candidates, Dialogue, Draft, ExtractStats, SceneKey
from .order import FAMILY_ORDER
from .supplements import subtitle
from .timeline_filter import timeline_mirrors

EXCLUDED_CHAPTERS = {"Chapter020", "Chapter080", "PortChapter110"}
_SPEAKER_PREFIXES = PARTNER_DIALOGUE_PREFIXES + STREET_DIALOGUE_PREFIXES + (RESCUE_GAL,)


def select_keys(text_map: TextMap) -> Candidates:
    keys = Candidates([], {}, [])
    for key in text_map.keys():
        if not (key.startswith(("Main_", "MainChat_", "Comic_", "CS_", "TL_")) or LEGACY_GALGAME_RE.match(key)):
            continue
        parsed = parse_key(key)
        if parsed is None or parsed.kind == "other" or parsed.chapter_token in EXCLUDED_CHAPTERS:
            continue
        if parsed.family == "MainChat" and not parsed.chapter_token.startswith("Chapter"):
            continue
        if parsed.family in FAMILY_ORDER:
            keys.audit_keys.append(key)
            if parsed.kind != "source_variant":
                keys.main[key] = parsed.route_variant
        if parsed.kind != "source_variant":
            keys.parsed.append(parsed)
    return keys


def speaker_keys(text_map: TextMap, keys: Candidates, extras: list[ContentKey]) -> set[str]:
    # Both alternatives must be indexed before selecting a reading. Some F
    # keys are referenced by Wise's asset and their base keys by Belle's.
    result = {p.key for p in keys.parsed if p.kind == "line" and p.key in keys.main and text_map.get(p.key)}
    result.update(item.key for item in extras if item.kind == "line")
    result.update(
        key
        for key in text_map.keys()
        if key.startswith(_SPEAKER_PREFIXES) or key in RESCUE_EXCERPTS
        or key.startswith("TGS_Chat")
        and RESCUE_LINE.fullmatch(key)
    )
    return result


def read_dialogue(keys: Candidates, text_map: TextMap, speakers: SpeakerIndex, stats: ExtractStats) -> Draft:
    draft = Draft()
    # Reuse markup cleaning for repeated utterances only during this stage.
    clean = cache(clean_text)
    skip = timeline_mirrors(keys, text_map, speakers, clean)
    pairs = source_gender_pairs(keys.main, text_map, speakers)
    for parsed in keys.parsed:
        key = parsed.key
        if key in skip:
            continue
        raw = text_map.get(key)
        if parsed.family in {"Comic", "CS"}:
            if raw and (cleaned := clean(raw, "M")).text:
                draft.supplements.append(subtitle(parsed, raw, cleaned))
            continue
        if key not in keys.main:
            continue
        info = speakers.lookup(key)
        route = pairs[key][1] if key in pairs else display_side(info, keys.main[key])
        cleaned = clean(raw, route or "M")
        if not cleaned.text:
            if not raw and parsed.kind != "name":
                stats.missing_text += 1
            continue
        stats.selected_keys += 1
        if parsed.kind == "name":
            stats.name_keys += 1
            for _, name, _ in dialogue_readings(cleaned, None, route):
                draft.names.setdefault(SceneKey.from_key(parsed), []).append(name)
                draft.chapter_names.setdefault((parsed.chapter_token, parsed.scene), []).append(name)
            continue
        for side, text, name in dialogue_readings(cleaned, info.speaker if info else None, route):
            draft.lines.append(Dialogue(parsed, text, raw, cleaned.variants, side, name))
        stats.line_keys += 1
    return draft
