"""Content registry: which TextMap key families carry narrative and where they go.

TextMap dialogue keys mostly follow one grammar::

    {Category}_{Kind}_{Tag}_{Scene}_{Line...}
    Activity_GalGame_SayItWithFlowers_10161201_001
    Side_Chat_ZenkovS1_226023006_01
    Companion_GalGame_ChapterSeed_16510010_001

plus a handful of older layouts (``GalGame_Chapter050_010_001``,
``SideChat_Chapter03_0002F_01``, ``AutoEvent100000_26`` ...).  The registry
below is the single place that maps those layouts to a content *domain*:

- ``main``: handled by the mainline pipeline (``extract.py`` / ``keys.py``)
- ``lore``: handled by ``lore.py`` (agent profiles, street NPCs, Inter-Knot)
- ``activity`` / ``side`` / ``companion`` / ``hollow`` / ``other`` / ``legacy``:
  extracted by ``extras.py`` into ``extra.jsonl``

Anything that looks like dialogue but matches no rule is reported by
:func:`coverage_report` so new versions cannot silently add unextracted text.
"""

from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass

from .keys import parse_tl_main_key, split_scene_variant
from .partner_dialogue import PARTNER_DIALOGUE_PREFIXES
from .street_dialogue import STREET_DIALOGUE_PREFIXES

# Order is also the catalog order of the extra domains.
DOMAIN_LABELS: dict[str, str] = {
    "activity": "活动剧情",
    "side": "支线委托",
    "companion": "代理人故事",
    "hollow": "空洞事件",
    "other": "其他剧情",
    "legacy": "旧版文本",
}
EXTRA_DOMAINS = tuple(DOMAIN_LABELS)

# Dialogue kinds as they appear in the second key segment.  Values reuse the
# mainline family names so readers and the server label them consistently.
KINDS = {
    "GalGame": "GalGame",
    "Chat": "Chat",
    "ChatPlus": "ChatPlus",
    "ChatAudio": "ChatAudio",
    "Bubble": "Bubble",
    "BubbleStory": "BubbleStory",
}
_ONGOING_RE = re.compile(r"^Ongoing[A-Za-z]*$")

# Categories of the generic grammar and the domain each one feeds.
CATEGORY_DOMAINS: dict[str, str] = {
    "Activity": "activity",
    "Side": "side",
    "Companion": "companion",
    "InLevel": "hollow",
    "Other": "other",
    "Store": "other",
    "Enclave": "other",
    # Already covered elsewhere; listed so the coverage report counts them.
    "Main": "main",
    "PartnerTalk": "lore",
    "PasserBy": "lore",
}

# Season-1 cutscenes predate the ``Main_`` prefix.  Only numeric chapter tokens
# are mainline; ``GalGame_ChapterMana`` etc. are agent stories.
LEGACY_MAIN_GALGAME_RE = re.compile(r"^GalGame_Chapter(\d+)_")

# Tags that are developer test tables, not shipped content.
_TEST_TAG_RE = re.compile(r"(?:^|[^a-z])test|emotiontest|testemoji", re.IGNORECASE)

_GENERIC_RE = re.compile(
    r"^(?P<cat>[A-Za-z]+)_(?P<kind>[A-Za-z]+)(?:_(?P<tag>.+?))?_(?P<scene>\d{2,})_(?P<suffix>.+)$"
)
_LEGACY_GALGAME_RE = re.compile(r"^GalGame_(?P<tag>[A-Za-z][^_]*)_(?P<scene>\d+)_(?P<suffix>.+)$")
_PREFIX_CHAT_RE = re.compile(
    r"^(?P<prefix>(?:Side|PhotoSide|Companion|Activity|Store|Other|Enclave|PartnerTalk|PasserBy)(?:Chat|Bubble))_(?P<tag>[^_]+)_(?P<rest>.+)$"
)
_AUTO_EVENT_RE = re.compile(r"^AutoEvent(?P<scene>\d+)_(?P<suffix>\d+)$")
_LEGACY_LOWER_RE = re.compile(r"^Galgame_(?P<tag>[^_]+)_(?P<scene>\d+)_(?P<suffix>.+)$")
_LEGACY_CHAT_RE = re.compile(r"^Chat_(?P<tag>Chapter[^_]+)_(?P<scene>[^_]+)_(?P<suffix>.+)$")
_PREFIX_CHAT_DOMAINS = {
    "Side": "side",
    "PhotoSide": "side",
    "Companion": "companion",
    "Activity": "activity",
    "Store": "other",
    "Other": "other",
    "Enclave": "other",
    "PartnerTalk": "lore",
    "PasserBy": "lore",
}
# Timeline subtitles: mainline ``TL_*`` keys are handled by ``parse_tl_main_key``;
# non-mainline ``TL_*`` keys (``TL_Activity*``, ``TL_PartnerDate*``, etc.) are classified here.
_AVATAR_DIALOGUE_RE = re.compile(r"^(?P<family>Chat|Bubble)_Avatar_(?P<scene>[^_]+)_(?P<suffix>.+)$")
_BUBBLE_ASTRA_RE = re.compile(r"^BubbleAstra_(?P<scene>\d+)_(?P<suffix>.+)$")
_ONGOING_CINEMA_RE = re.compile(r"^Activity_OngoingCinema_(?P<scene>[^_]+)_(?P<suffix>.+)$")
_BATTLE_TOWER_INTRO_RE = re.compile(r"^BattleTownerIntro_(?P<scene>\d+)_(?P<suffix>.+)$")
_BATTLE_TOWER_CHAT_RE = re.compile(r"^BattleTowner(?P<season>S\d+)_Chat_(?P<scene>[^_]+)_(?P<suffix>.+)$")
_SIDE_NUM_RE = re.compile(r"^Side_\d+_(?P<tag>[^_]+)_(?P<scene>\d+)_(?P<suffix>.+)$")
_LOWER_SIDE_RE = re.compile(r"^(?P<kind>sidechat|sidebubble)_(?P<tag>[^_]+)_(?P<rest>.+)$")
_SIDE_BUBBLE_CHAT_RE = re.compile(r"^SideBubbleChat_(?P<tag>[^_]+)_(?P<scene>[^_]+)_(?P<suffix>.+)$")
_CONCEAL_CHAT_RE = re.compile(r"^ConcealChat_(?P<tag>[^_]+)_(?P<scene>[^_]+)_(?P<suffix>.+)$")
_CLUE_LIMBO_RE = re.compile(r"^Clue_(?P<tag>Limbo\d+)_(?P<scene>[^_]+)_(?P<suffix>.+)$")
_INLEVEL_PREFIX_RE = re.compile(r"^InLevel(?P<family>Chat|Bubble)_(?P<tag>[^_]+)_(?P<scene>[^_]+)_(?P<suffix>.+)$")
_INLEVEL_ONGOING_RE = re.compile(r"^Inlevel_Ongoing_(?P<tag>[^_]+)_(?P<scene>[^_]+)_(?P<suffix>.+)$")
_MAIN_BUBBLE_RE = re.compile(r"^MainBubble_(?P<tag>Chapter[^_]+)_(?P<scene>[^_]+)_(?P<suffix>.+)$")
_BUBBLE_CHAT_RE = re.compile(r"^BubbleChat_(?P<tag>[^_]+)_(?P<scene>[^_]+)_(?P<suffix>.+)$")
_GALGAME_CH0_NEW_RE = re.compile(r"^Galgame_Chapter0_New_(?P<scene>[^_]+)_(?P<suffix>.+)$")
_BUBBLE_CHAPTER_RE = re.compile(r"^Bubble_(?P<tag>Chapter[^_]+)_(?:Inlevel_)?(?P<scene>[^_]+)_(?P<suffix>.+)$")
_BUBBLE_CHAPTER_SINGLE_RE = re.compile(r"^Bubble_(?P<tag>Chapter[^_]+)_Inlevel_(?P<suffix>\d+[MF]?)$")
# Families lore.py extracts (partner talks and dates, street and store NPCs).
# Checked before every other rule so no key is written to two outputs.
LORE_PREFIXES = PARTNER_DIALOGUE_PREFIXES + STREET_DIALOGUE_PREFIXES
# Families another output already covers, so the report does not flag them.
_COVERED_PREFIXES = {
    "CS_": "supplement",
    "Comic_": "supplement",
    "Message_": "lore",
    "Cinema_": "lore",
    "Chat_PartnerTalk_": "lore",
}

# A key "looks like dialogue" when it ends in a scene/line number pair.  Used
# only to find families the registry does not know yet.
_DIALOGUE_SHAPE_RE = re.compile(r"_\d{2,}_\d+[MF]?$")


@dataclass(frozen=True)
class ContentKey:
    key: str
    domain: str
    family: str
    tag: str
    scene: str
    kind: str  # line | name | other
    line_no: int = 0
    sub_no: tuple[int, ...] = ()
    variant: str | None = None
    option: bool = False

    @property
    def group(self) -> str:
        """Stable group id, e.g. ``activity.SayItWithFlowers``."""
        return f"{self.domain}.{self.tag or self.family}"


_NUM_RE = re.compile(r"\d+")


def parse_suffix(suffix: str) -> tuple[str, int, tuple[int, ...], str | None, bool]:
    """Parse line suffixes such as ``001``, ``05_Option1_02F_Main``, ``0002F_01``.

    Returns ``(kind, line_no, sub_numbers, variant, option)``.
    """
    if re.search(r"(?:^|_)(?:Name|name)(?:_|\d|[MF]?$)", suffix):
        match = re.search(r"(?:Name|name)_?\d*([MF])$", suffix)
        variant = match[1] if match else None
        return ("name", 0, (), variant, False)
    core = re.sub(r"_Main$", "", suffix)
    if not re.fullmatch(r"(?:\d+[MF]?|Option\d+[MF]?)(?:_(?:\d+[MF]?|Option\d+[MF]?))*", core, re.IGNORECASE):
        return ("other", 0, (), None, False)
    numbers = [int(n) for n in _NUM_RE.findall(core)]
    if not numbers:
        return ("other", 0, (), None, False)
    variant_match = re.search(r"\d([MF])$", core)
    variant = variant_match.group(1) if variant_match else None
    # ``OptionN_01`` is the choice itself; ``OptionN_02``+ are the replies
    # that follow it, so only the first entry (or a bare ``OptionN``) counts.
    option = bool(re.search(r"Option\d+(?:[MF])?(?:_0*1[MF]?)?$", core, re.IGNORECASE))
    return ("line", numbers[0], tuple(numbers[1:]), variant, option)


def _kind(raw: str) -> str | None:
    if raw in KINDS:
        return KINDS[raw]
    if _ONGOING_RE.match(raw):
        return raw
    return None


def _split_scene_suffix(tokens: list[str]) -> tuple[str, str]:
    """Split trailing line/name/option suffix tokens from scene tokens."""
    if len(tokens) >= 2 and tokens[-2].lower() == "name":
        return "_".join(tokens[:-2]) or "0", "_".join(tokens[-2:])
    if tokens[-1].lower().startswith("name"):
        return "_".join(tokens[:-1]) or "0", tokens[-1]
    if len(tokens) >= 2 and re.fullmatch(r"Option\d+[MF]?", tokens[-2], re.IGNORECASE):
        return "_".join(tokens[:-2]) or "0", "_".join(tokens[-2:])
    return "_".join(tokens[:-1]) or "0", tokens[-1]


def _classify_tl_extra(key: str) -> ContentKey | None:
    rest = key[3:]
    parts = rest.split("_")
    if len(parts) < 2 or _TEST_TAG_RE.search(rest):
        return None
    if parts[0].startswith("PartnerDate"):
        domain = "companion"
        tag = parts[0]
        body = parts[1:]
        if body and (detected := _kind(body[0])):
            family = detected
            body = body[1:]
        else:
            family = "Timeline"
    elif len(parts) >= 3 and parts[0] == "Csr" and parts[1] == "Character":
        domain = "companion"
        tag = parts[2]
        family = "Timeline"
        body = parts[3:]
    elif len(parts) >= 3 and parts[0] == "Csr" and parts[1] in {"MainStory", "MainStroy"}:
        domain = "other"
        tag = "CsrMainStory"
        family = "Timeline"
        body = parts[2:]
    elif parts[0].startswith("Side"):
        domain = "side"
        tag = parts[0]
        body = parts[1:]
        if body and (detected := _kind(body[0])):
            family = detected
            body = body[1:]
        else:
            family = "Timeline"
    elif len(parts) >= 3 and parts[0] in {"Cs", "Csr", "QTE", "TL"}:
        domain = "activity"
        tag = parts[1]
        family = "Timeline"
        body = parts[2:]
    else:
        domain = "activity"
        tag = parts[0]
        body = parts[1:]
        if body and (detected := _kind(body[0])):
            family = detected
            body = body[1:]
        elif body and body[0].lower() == "chatplus":
            family = "ChatPlus"
            body = body[1:]
        else:
            family = "Timeline"
    if not body:
        return None
    scene, suffix = _split_scene_suffix(body) if len(body) >= 2 else ("0", body[0])
    kind, line_no, sub, variant, option = parse_suffix(suffix)
    if kind == "other":
        return None
    return ContentKey(key, domain, family, tag, scene, kind, line_no, sub, variant, option)


def _extra_match(key: str, domain: str, family: str, tag: str, scene: str, suffix: str) -> ContentKey | None:
    if _TEST_TAG_RE.search(tag):
        return None
    scene_clean, scene_variant = split_scene_variant(scene)
    kind, line_no, sub, variant, option = parse_suffix(suffix)
    if kind == "other":
        return None
    return ContentKey(key, domain, family, tag, scene_clean, kind, line_no, sub, variant or scene_variant, option)


def classify_key(key: str) -> ContentKey | None:
    """Classify one TextMap key, or ``None`` when it is not narrative text."""
    if key.startswith(LORE_PREFIXES):
        return ContentKey(key, "lore", "Lore", "", "", "other")
    if key.startswith(("Main_", "MainChat_")):
        return ContentKey(key, "main", "Main", "", "", "other")

    match = LEGACY_MAIN_GALGAME_RE.match(key)
    if match:
        return ContentKey(key, "main", "GalGame", f"Chapter{match.group(1)}", "", "other")

    match = _GENERIC_RE.match(key)
    if match and match["cat"] in CATEGORY_DOMAINS and _kind(match["kind"]):
        domain = CATEGORY_DOMAINS[match["cat"]]
        tag = match["tag"]
        if domain in {"main", "lore"}:
            return ContentKey(key, domain, _kind(match["kind"]) or "", tag or "", match["scene"], "other")
        tag = tag or match["cat"]
        if _TEST_TAG_RE.search(tag):
            return None
        kind, line_no, sub, variant, option = parse_suffix(match["suffix"])
        return ContentKey(key, domain, _kind(match["kind"]) or "", tag, match["scene"], kind, line_no, sub, variant, option)

    match = _LEGACY_GALGAME_RE.match(key)
    if match:
        tag = match["tag"]
        if _TEST_TAG_RE.search(tag):
            return None
        # GalGame_ChapterMana / ChapterQingyi: agent stories.  Other tags
        # (GoldenWeek, Special2VirtualRevenge ...) are limited-time events.
        domain = "companion" if tag.startswith("Chapter") else "activity"
        kind, line_no, sub, variant, option = parse_suffix(match["suffix"])
        return ContentKey(key, domain, "GalGame", tag, match["scene"], kind, line_no, sub, variant, option)

    for prefix, domain in _COVERED_PREFIXES.items():
        if key.startswith(prefix):
            return ContentKey(key, domain, prefix.rstrip("_"), "", "", "other")

    if key.startswith("TL_"):
        tl_main = parse_tl_main_key(key)
        if tl_main is not None and tl_main.kind != "other":
            return ContentKey(key, "main", tl_main.family, tl_main.chapter_token, tl_main.scene, "other")
        return _classify_tl_extra(key)

    for regex, builder in (
        (_AVATAR_DIALOGUE_RE, lambda m: ("companion", m["family"], "Avatar", m["scene"], m["suffix"])),
        (_BUBBLE_ASTRA_RE, lambda m: ("companion", "Bubble", "Astra", m["scene"], m["suffix"])),
        (_ONGOING_CINEMA_RE, lambda m: ("activity", "OngoingCinema", "Cinema", m["scene"], m["suffix"])),
        (_BATTLE_TOWER_INTRO_RE, lambda m: ("activity", "Chat", "BattleTowerIntro", m["scene"], m["suffix"])),
        (_BATTLE_TOWER_CHAT_RE, lambda m: ("activity", "Chat", f"BattleTower{m['season']}", m["scene"], m["suffix"])),
        (_SIDE_NUM_RE, lambda m: ("side", "Chat", m["tag"], m["scene"], m["suffix"])),
        (_SIDE_BUBBLE_CHAT_RE, lambda m: ("side", "Bubble", m["tag"], m["scene"], m["suffix"])),
        (_CONCEAL_CHAT_RE, lambda m: ("side", "Chat", f"Conceal{m['tag']}", m["scene"], m["suffix"])),
        (_CLUE_LIMBO_RE, lambda m: ("hollow", "Chat", m["tag"], m["scene"], m["suffix"])),
        (_INLEVEL_PREFIX_RE, lambda m: ("hollow", m["family"], m["tag"], m["scene"], m["suffix"])),
        (_INLEVEL_ONGOING_RE, lambda m: ("hollow", "Ongoing", m["tag"], m["scene"], m["suffix"])),
        (_MAIN_BUBBLE_RE, lambda m: ("legacy", "Bubble", f"MainBubble{m['tag']}", m["scene"], m["suffix"])),
        (_BUBBLE_CHAT_RE, lambda m: ("legacy", "Bubble", f"BubbleChat{m['tag']}", m["scene"], m["suffix"])),
        (_GALGAME_CH0_NEW_RE, lambda m: ("legacy", "GalGame", "GalgameChapter0New", m["scene"], m["suffix"])),
        (_BUBBLE_CHAPTER_SINGLE_RE, lambda m: ("legacy", "Bubble", f"Bubble{m['tag']}", "0", m["suffix"])),
        (_BUBBLE_CHAPTER_RE, lambda m: ("legacy", "Bubble", f"Bubble{m['tag']}", m["scene"], m["suffix"])),
    ):
        if m := regex.match(key):
            return _extra_match(key, *builder(m))

    if m := _LOWER_SIDE_RE.match(key):
        family = "Bubble" if m["kind"] == "sidebubble" else "Chat"
        tokens = m["rest"].split("_")
        scene, suffix = _split_scene_suffix(tokens) if len(tokens) >= 2 else ("0", tokens[0])
        return _extra_match(key, "side", family, m["tag"], scene, suffix)

    match = _PREFIX_CHAT_RE.match(key)
    if match:
        prefix = match["prefix"]
        family = "Bubble" if prefix.endswith("Bubble") else "Chat"
        domain = _PREFIX_CHAT_DOMAINS[prefix[: -len(family)]]
        tag = match["tag"]
        if domain == "lore":
            return ContentKey(key, domain, family, tag, "", "other")
        if _TEST_TAG_RE.search(tag):
            return None
        rest = match["rest"]
        if rest.startswith("Inlevel_"):
            rest = rest[len("Inlevel_"):]
        scene, _, suffix = rest.partition("_")
        if not suffix:
            scene, suffix = "0", scene
        # SideChat_Chapter03_0002F_01: the F marks the female scene copy.
        scene, variant = split_scene_variant(scene)
        kind, line_no, sub, line_variant, option = parse_suffix(suffix)
        if kind == "line" and line_no == 0 and not sub:
            # ``_00`` rows of SideChat hold the speaker of the conversation.
            kind = "name"
        return ContentKey(key, domain, family, tag, scene, kind, line_no, sub, line_variant or variant, option)

    match = _AUTO_EVENT_RE.match(key)
    if match:
        return ContentKey(key, "hollow", "AutoEvent", "AutoEvent", match["scene"], "line", int(match["suffix"]))

    match = _LEGACY_LOWER_RE.match(key)
    if match and not _TEST_TAG_RE.search(match["tag"]):
        kind, line_no, sub, variant, option = parse_suffix(match["suffix"])
        return ContentKey(key, "legacy", "GalGame", f"Galgame{match['tag']}", match["scene"], kind, line_no, sub, variant, option)

    match = _LEGACY_CHAT_RE.match(key)
    if match:
        kind, line_no, sub, variant, option = parse_suffix(match["suffix"])
        scene, scene_variant = split_scene_variant(match["scene"])
        return ContentKey(key, "legacy", "Chat", f"Chat{match['tag']}", scene, kind, line_no, sub, variant or scene_variant, option)
    return None


def _family_of(key: str) -> str:
    parts = key.split("_")
    head = re.sub(r"\d.*$", "", parts[0]) or parts[0]
    if len(parts) > 1 and _kind(parts[1]):
        return f"{head}_{parts[1]}"
    return head


def coverage_report(text_map) -> dict:
    """Count narrative-looking keys per domain and list unknown families.

    ``unclassified`` holds key families whose shape resembles dialogue but no
    registry rule matched; review them whenever the game version changes.
    """
    domains: Counter[str] = Counter()
    domain_chars: Counter[str] = Counter()
    unknown: Counter[str] = Counter()
    unknown_chars: Counter[str] = Counter()
    examples: dict[str, str] = {}
    for key, value in text_map.items():
        parsed = classify_key(key)
        size = len(value) if isinstance(value, str) else 0
        if parsed is not None:
            domains[parsed.domain] += 1
            domain_chars[parsed.domain] += size
            continue
        if _DIALOGUE_SHAPE_RE.search(key):
            family = _family_of(key)
            unknown[family] += 1
            unknown_chars[family] += size
            examples.setdefault(family, key)
    return {
        "domains": {name: {"keys": domains[name], "chars": domain_chars[name]} for name in sorted(domains)},
        "unclassified": [
            {"family": family, "keys": count, "chars": unknown_chars[family], "example": examples[family]}
            for family, count in sorted(unknown.items(), key=lambda item: -unknown_chars[item[0]])
        ],
    }
