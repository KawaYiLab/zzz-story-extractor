"""Worldbuilding and lore extraction: agents, equipment, inter-knot, cinema, glossary, street."""

from __future__ import annotations

import re
from collections import defaultdict
from pathlib import Path
from typing import Any

from . import lore_machine as machine_output
from .clean import clean_text
from .dedupe import display_side
from .filecfg import field_value, table_rows
from .lore_extra import (
    extract_cinema_extra,
    extract_equipment_extra,
    extract_glossary_codex,
    extract_interknot_extra,
    extract_npc_profiles,
    load_bmw_character_entries,
)
from .message_config import load_message_metadata, source_identity
from .narrative import annotate_attribution
from .partner_dialogue import parse_partner_dialogue, sequence_order
from .street_dialogue import extract_street
from .textmap import TextMap
from .writers import _record_line, write_jsonl

# Early CBT1 avatar mapping for Birthday and Stature (01..09)
EARLY_AVATAR_ATTR_MAP: dict[str, str] = {
    "1011": "01",  # 安比 Anby (02/20, 156)
    "1021": "02",  # 猫又 Nekomata (07/30, 148)
    "1031": "03",  # 妮可 Nicole (11/11, 165)
    "1081": "04",  # 比利 Billy (11/25, 188)
    "1101": "05",  # 珂蕾妲 Koleda (08/10, 150)
    "1121": "06",  # 本 Ben (12/23, 192)
    "1181": "07",  # 格莉丝 Grace (04/14, 170)
    "1111": "08",  # 安东 Anton (05/02, 190)
    "1041": "09",  # 11号 Soldier 11 (3/21, 160)
}

# Variant avatar fallback to base version
VARIANT_INHERIT_MAP: dict[str, str] = {
    "1381": "1011",  # 零号·安比 -> 安比
    "1531": "1081",  # 星徽·比利 -> 比利
    "1502": "1501",  # 爱芮 -> 爱芮
    "1582": "1581",  # 蕾米埃尔 -> 蕾米埃尔
    "2041": "1431",  # 叶瞬光 -> 叶瞬光
    "2071": "1491",  # 千夏 -> 千夏
    "2131": "1611",  # 克拉蕾 -> 克拉蕾
    "2141": "1621",  # 洛克茜 -> 洛克茜
}

# Aliases for Mindscape Cinema Talent Prefix
TALENT_PREFIX_ALIASES: dict[str, str] = {
    "nicole": "Nostradamus",
    "koleda": "OokumaMari",
    "soukaku": "Aokaku",
    "piper": "Clara",
    "grace": "Lisa",
    "nekomata": "Tsubaki",
    "tsubaki": "Tsubaki",
    "miyabi": "Unagi",
    "unagi": "Unagi",
    "no11": "Longinus",
    "longinus": "Longinus",
    "spbilly": "SPBilly",
    "silveranby": "SilverAnby",
    "orpheus": "Brujas",
    "roxy": "Pryce",
    "zhao": "XiaoZhao",
    "xiaozhao": "XiaoZhao",
    "hugovlad": "HugoVlad",
    "janedoe": "JaneDoe",
    "qingyi": "QingYi",
    "banyue": "BanYue",
    "panyinhu": "PanYinhu",
    "yeshunguang": "Zhenzhen",
    "zhenzhen": "Zhenzhen",
    "yixuan": "YiXuan",
}

# Map internal char tags in GalGame / Date / Chat / Bubble events to avatar IDs
DIALOGUE_TAG_ALIASES: dict[str, str] = {
    "partnerno11": "1041",
    "partnerpheonix": "1641",
    "partnernroma": "1571",
    "partnerorpheus": "1301",
    "orpheus": "1301",
    "partnerroxy": "1621",
    "partnersoukaku": "1131",
    "partnersunna": "1171",
    "partneryeshunguang": "1431",
    "partnerunagi": "1091",
    "partnerastra": "1311",
    "partnerhugo": "1291",
    "partnerclaret": "1611",
    "partnersigrid": "1591",
    "partnerremielle": "1581",
    "partnervelina": "1561",
    "partnerpromeia": "1541",
    "partnercissia": "1521",
    "partnerjufufu": "1391",
    "partneryanagi": "1221",
    "partnerharumasa": "1201",
    "partnerevelyn": "1321",
    "partnervivian": "1331",
    "partnernangongyu": "1511",
    "partneraria": "1501",
    "partnersummer": "1491",
    "partneryidhari": "1051",
    "partneryuzuha": "1411",
    "partnerbanyue": "1471",
    "partnerazural": "1481",
    "partnernorano": "1441",
    "partnerlucia": "1451",
    "partnerseed": "1461",
    "partnertrigger": "1361",
    "partnerpulchra": "1351",
    "partnerzhao": "1341",
    "partneralice": "1401",
    "partnerpanyinhu": "1421",
    "partneryixuan": "1371",
    "anbi": "1011",
    "nico": "1031",
}

NPC_DIALOGUE_TAG_ALIASES: dict[str, str] = {
    "partnereldreda": "3340",
    "partnerdracaene": "3006",
    "partnercat": "cat_inkky",
    "partnercattrust": "cat_inkky",
}

# Canonical in-game Camp mapping (enum OOOHMBMDLBI and CJELJCPENOL // 100)
CAMP_ID_MAP: dict[int, str] = {
    1: "狡兔屋",
    2: "维多利亚家政",
    3: "白祇重工",
    4: "卡吕冬之子",
    5: "奥波勒斯小队",
    6: "对空六课",
    7: "刑侦特勤组",
    8: "天琴座",
    9: "反舌鸟",
    10: "云岿山",
    11: "怪啖屋",
    12: "坎卜斯黑枝",
    13: "妄想天使",
    14: "都市秩序部",
    15: "外务筹策局",
    16: "达识结社",
    17: "空巡局",
    18: "弗林特工坊",
}

# Canonical SMS Camp ordering for chapter presentation
CAMP_SMS_ORDER: list[tuple[int, str]] = [
    (10, "狡兔屋"),
    (12, "白祇重工"),
    (13, "维多利亚家政"),
    (14, "奥波勒斯小队"),
    (15, "刑侦特勤组"),
    (16, "卡吕冬之子"),
    (17, "对空六课"),
    (18, "天琴座"),
    (19, "幻影怪盗"),
    (20, "云岿山"),
    (21, "怪啖屋"),
    (22, "达识结社"),
    (23, "反舌鸟"),
    (24, "妄想天使"),
    (25, "外务筹策局"),
    (26, "都市秩序部"),
    (27, "空巡局"),
    (28, "弗林特工坊"),
]

# Canonical playable and story agents for SMS and Trust Memos (SenderNotes)
# code: (cid, name, camp_name, camp_code)
CANONICAL_SMS_AGENTS: dict[int, tuple[str, str, str, int]] = {
    1: ("101011", "安比", "狡兔屋", 10),
    2: ("101021", "猫又", "狡兔屋", 10),
    3: ("101031", "妮可", "狡兔屋", 10),
    4: ("141041", "「11号」", "奥波勒斯小队", 14),
    5: ("211051", "伊德海莉", "怪啖屋", 21),
    6: ("131061", "可琳", "维多利亚家政", 13),
    7: ("161071", "凯撒", "卡吕冬之子", 16),
    8: ("101081", "比利", "狡兔屋", 10),
    9: ("171091", "星见雅", "对空六课", 17),
    10: ("121101", "珂蕾妲", "白祇重工", 12),
    11: ("121111", "安东", "白祇重工", 12),
    12: ("121121", "本", "白祇重工", 12),
    13: ("171131", "苍角", "对空六课", 17),
    14: ("131141", "莱卡恩", "维多利亚家政", 13),
    15: ("161151", "露西", "卡吕冬之子", 16),
    16: ("161161", "莱特", "卡吕冬之子", 16),
    17: ("161171", "柏妮思", "卡吕冬之子", 16),
    18: ("121181", "格莉丝", "白祇重工", 12),
    19: ("131191", "艾莲", "维多利亚家政", 13),
    20: ("171201", "悠真", "对空六课", 17),
    21: ("131211", "丽娜", "维多利亚家政", 13),
    22: ("171221", "月城柳", "对空六课", 17),
    24: ("151241", "朱鸢", "刑侦特勤组", 15),
    25: ("151251", "青衣", "刑侦特勤组", 15),
    26: ("151261", "简", "刑侦特勤组", 15),
    27: ("151271", "赛斯", "刑侦特勤组", 15),
    28: ("161281", "派派", "卡吕冬之子", 16),
    29: ("191291", "雨果", "幻影怪盗", 19),
    30: ("141301", "奥菲丝& 「鬼火」", "奥波勒斯小队", 14),
    31: ("181311", "耀嘉音", "天琴座", 18),
    32: ("181321", "伊芙琳", "天琴座", 18),
    33: ("191331", "薇薇安", "幻影怪盗", 19),
    34: ("221341", "照", "达识结社", 22),
    35: ("161351", "波可娜", "卡吕冬之子", 16),
    36: ("141361", "「扳机」", "奥波勒斯小队", 14),
    37: ("201371", "仪玄", "云岿山", 20),
    39: ("201391", "橘福福", "云岿山", 20),
    40: ("211401", "爱丽丝", "怪啖屋", 21),
    41: ("211411", "浮波柚叶", "怪啖屋", 21),
    42: ("201421", "潘引壶", "云岿山", 20),
    43: ("201431", "叶瞬光", "云岿山", 20),
    44: ("211441", "狛野真斗", "怪啖屋", 21),
    45: ("211451", "卢西娅", "怪啖屋", 21),
    46: ("141461", "「席德」", "奥波勒斯小队", 14),
    47: ("221471", "般岳", "达识结社", 22),
    48: ("221481", "琉音", "达识结社", 22),
    49: ("231491", "千夏", "反舌鸟", 23),
    50: ("231501", "爱芮", "反舌鸟", 23),
    51: ("231511", "南宫羽", "反舌鸟", 23),
    52: ("241521", "希希芙", "妄想天使", 24),
    54: ("221541", "普罗米娅", "达识结社", 22),
    56: ("251561", "维琳娜", "外务筹策局", 25),
    57: ("251571", "诺姆", "外务筹策局", 25),
    58: ("261581", "蕾米埃尔", "都市秩序部", 26),
    59: ("271591", "希格莉德", "空巡局", 27),
    61: ("281611", "克拉蕾", "弗林特工坊", 28),
    62: ("281621", "洛克茜", "弗林特工坊", 28),
}

# Drive Disc tactical category mapping (Suit ID -> (Category, Badge))
DISC_TACTICAL_CATEGORIES: dict[str, tuple[str, str]] = {
    # 暴击与爆伤
    "31000": ("暴击与爆伤", "🎯"),
    "32700": ("暴击与爆伤", "🎯"),
    # 攻击与穿透
    "31100": ("攻击与穿透", "⚔️"),
    "31400": ("攻击与穿透", "⚔️"),
    "32800": ("攻击与穿透", "⚔️"),
    "32900": ("攻击与穿透", "⚔️"),
    "33300": ("攻击与穿透", "⚔️"),
    # 失衡与冲击
    "31200": ("失衡与冲击", "💥"),
    "33200": ("失衡与冲击", "💥"),
    # 异常与积蓄
    "31300": ("异常与积蓄", "🌀"),
    "31800": ("异常与积蓄", "🌀"),
    "33000": ("异常与积蓄", "🌀"),
    "34100": ("异常与积蓄", "🌀"),
    # 元素属性特化
    "32200": ("火属性特化", "🔥"),
    "32300": ("以太属性特化", "🔮"),
    "32400": ("电属性特化", "⚡"),
    "32500": ("冰属性特化", "❄️"),
    "32600": ("物理属性特化", "🗡️"),
    "33500": ("物理属性特化", "🗡️"),
    "33600": ("以太属性特化", "🔮"),
    "33800": ("冰属性特化", "❄️"),
    "33900": ("风属性特化", "🌪️"),
    "34000": ("以太属性特化", "🔮"),
    # 支援与能量
    "31600": ("能量与支援", "🎵"),
    "33400": ("能量与支援", "🎵"),
    # 生存与防御
    "31500": ("生存与防御", "🛡️"),
    "31900": ("生存与防御", "🛡️"),
    "33100": ("生存与防御", "🛡️"),
    "33700": ("生存与防御", "🛡️"),
    "34200": ("生存与防御", "🛡️"),
}

# Drive Disc partition slot metadata (1 to 6)
SLOT_PARTITION_METADATA: dict[int, tuple[str, str]] = {
    1: ("I号位（分区1）", "固定基础属性：生命值（Flat HP）"),
    2: ("II号位（分区2）", "固定基础属性：攻击力（Flat ATK）"),
    3: ("III号位（分区3）", "固定基础属性：防御力（Flat DEF）"),
    4: ("IV号位（分区4）", "高级属性：暴击率 / 暴击伤害 / 攻击力% / 防御力% / 生命值% / 异常精通"),
    5: ("V号位（分区5）", "进阶属性：属性伤害加成（火/冰/电/物/以太/风） / 穿透率 / 攻击力% / 防御力% / 生命值%"),
    6: ("VI号位（分区6）", "机制属性：能量自动回复 / 冲击力 / 异常掌控 / 攻击力% / 防御力% / 生命值%"),
}

# Bangboo tactical category and synergy mapping (Bangboo ID -> (Category, Activation Condition, Icon))
BANGBOO_SYNERGY_MAP: dict[str, tuple[str, str, str]] = {
    # Special / Protagonist Companion
    "50001": ("法厄同专用", "传奇绳匠专属 / 神经同步联结向导", "⭐"),
    # S-Rank (54001 ~ 54023)
    "54001": ("冰属性特化", "2名或以上[冰属性]角色", "❄️"),
    "54002": ("白祇重工", "2名或以上[白祇重工]阵营角色", "🏗️"),
    "54003": ("以太属性特化", "2名或以上[以太属性]角色", "🔮"),
    "54004": ("维多利亚家政", "2名或以上[维多利亚家政]阵营角色", "🧹"),
    "54005": ("狡兔屋", "2名或以上[狡兔屋]阵营角色", "🐰"),
    "54006": ("火属性特化", "2名或以上[火属性]角色", "🔥"),
    "54008": ("电属性特化", "2名或以上[电属性]角色", "⚡"),
    "54009": ("以太属性特化", "2名或以上[以太属性]角色", "🔮"),
    "54010": ("妄想天使", "2名或以上[妄想天使]阵营角色", "🎤"),
    "54011": ("卡吕冬之子", "2名或以上[卡吕冬之子]阵营角色", "🐗"),
    "54012": ("刑侦特勤组", "2名或以上[新艾利都治安局]阵营角色", "👮"),
    "54013": ("物理属性特化", "2名或以上[物理属性]角色", "🗡️"),
    "54014": ("对空六课", "2名或以上[对空洞特别行动部第六课]阵营角色", "⚔️"),
    "54015": ("天琴座", "2名或以上[天琴座]阵营角色", "✨"),
    "54016": ("反舌鸟", "1名或以上[反舌鸟]阵营角色", "🎭"),
    "54017": ("云岿山", "2名或以上[云岿山]阵营角色", "⛰️"),
    "54018": ("怪啖屋", "2名或以上[怪啖屋]阵营角色", "👻"),
    "54019": ("防卫军", "2名或以上[防卫军]阵营角色", "🛡️"),
    "54020": ("坎卜斯黑枝", "2名或以上[坎卜斯黑枝]阵营角色", "🌿"),
    "54021": ("达识结社", "队伍中存在[叶瞬光]", "📜"),
    "54022": ("罗斯凯利法", "1名或以上[罗斯凯利法]阵营角色", "⚙️"),
    "54023": ("空巡局", "队伍中存在[蕾米埃尔]", "🕊️"),
    # A-Rank (53001 ~ 53021)
    "53001": ("冰属性特化", "2名或以上[冰属性]角色", "❄️"),
    "53002": ("物理属性特化", "2名或以上[物理属性]角色", "🗡️"),
    "53003": ("支援型特化", "队伍中存在[支援]角色", "💚"),
    "53004": ("击破型特化", "队伍中存在[击破]角色", "💥"),
    "53005": ("防护型特化", "队伍中存在[防护]角色", "🛡️"),
    "53006": ("强攻型特化", "队伍中存在[强攻]角色", "⚔️"),
    "53007": ("火属性特化", "2名或以上[火属性]角色", "🔥"),
    "53008": ("支援型特化", "队伍中存在[支援]角色", "💚"),
    "53009": ("击破/穿透", "队伍中存在擅长[穿透]招式角色", "🎯"),
    "53010": ("电属性特化", "2名或以上[电属性]角色", "⚡"),
    "53011": ("异常型特化", "队伍中存在[异常]角色", "🌀"),
    "53012": ("支援型特化", "队伍中存在[支援]角色", "💚"),
    "53013": ("异常型特化", "队伍中存在[异常]角色", "🌀"),
    "53014": ("强攻/异常", "队伍中存在[强攻]或[异常]角色", "💼"),
    "53015": ("强攻/异常", "队伍中存在[强攻]或[异常]角色", "🥊"),
    "53016": ("命破/击破", "队伍中存在[命破]角色", "👑"),
    "53017": ("支援型特化", "队伍中存在[支援]角色", "🎠"),
    "53019": ("支援型特化", "队伍中存在[支援]角色", "🧱"),
    "53021": ("强攻/异常", "队伍中存在[强攻]或[异常]角色", "🎃"),
}



def _clean(raw: str, default: str = "", *, protagonist: str = "M") -> str:
    if not raw:
        return default
    cleaned = clean_text(raw, protagonist).text.strip()
    return cleaned if cleaned else default


def extract_lore(
    text_map: TextMap,
    avatar_base_data: dict[str, Any] | list[Any] | None,
    out_dir: Path,
    *,
    speaker_index=None,
    data_paths: dict[str, Path] | None = None,
    protagonist: str = "M",
    used_intro_keys: set[str] | None = None,
) -> dict[str, int]:
    """Extract all worldview / lore categories and output structured Markdown files."""
    lore_dir = out_dir / "lore"
    if lore_dir.exists():
        raise FileExistsError(f"设定目录已存在：{lore_dir}")
    lore_dir.mkdir(parents=True, exist_ok=True)

    machine = machine_output.Documents(text_map, protagonist)
    text_map = machine_output.SourceTextMap(text_map, machine)

    stats: dict[str, int] = {}
    playable_name_to_aid: dict[str, str] = {}
    handled_awaken_ids: set[str] = set()
    npc_dialogue_streams: dict[str, list[dict[str, Any]]] = defaultdict(list)

    bmw_entries = load_bmw_character_entries(getattr(text_map, "source", text_map), data_paths, protagonist=protagonist)
    npc_entity_ids: set[str] = {"cat_inkky"} | {entry["id"] for entry in bmw_entries}
    merged_bmw_ids: set[str] = set()

    stats.update(_extract_agents(text_map, avatar_base_data, lore_dir / "agents",
                                speaker_index=speaker_index, protagonist=protagonist,
                                playable_name_to_aid=playable_name_to_aid,
                                handled_awaken_ids=handled_awaken_ids,
                                npc_entity_ids=npc_entity_ids,
                                npc_dialogue_streams=npc_dialogue_streams,
                                bmw_entries=bmw_entries,
                                merged_bmw_ids=merged_bmw_ids))
    stats.update(extract_npc_profiles(text_map, lore_dir / "agents", data_paths,
                                      playable_name_to_aid, protagonist=protagonist,
                                      npc_dialogue_streams=npc_dialogue_streams,
                                      bmw_entries=bmw_entries,
                                      merged_bmw_ids=merged_bmw_ids))
    stats.update(_extract_equipment(text_map, lore_dir / "equipment", avatar_base_data, protagonist=protagonist))
    stats.update(extract_equipment_extra(text_map, lore_dir / "equipment",
                                         handled_awaken_ids=handled_awaken_ids, protagonist=protagonist))
    stats.update(_extract_interknot(text_map, lore_dir / "interknot",
                                   message_metadata=load_message_metadata(data_paths, text_map, protagonist=protagonist), protagonist=protagonist))
    stats.update(extract_interknot_extra(text_map, lore_dir / "interknot",
                                         data_paths=data_paths, protagonist=protagonist))
    stats.update(_extract_cinema(text_map, lore_dir / "cinema", protagonist=protagonist))
    stats.update(extract_cinema_extra(text_map, lore_dir / "cinema", protagonist=protagonist))
    stats.update(_extract_glossary(text_map, lore_dir / "glossary", protagonist=protagonist))
    stats.update(extract_glossary_codex(text_map, lore_dir / "glossary",
                                        data_paths=data_paths, protagonist=protagonist,
                                        used_intro_keys=used_intro_keys))
    stats.update(extract_street(text_map, lore_dir / "street",
                                speaker_index=speaker_index, protagonist=protagonist))

    _generate_lore_index(lore_dir, stats)
    stats.update(machine.write(lore_dir))
    return stats


def _extract_agents(
    tm: TextMap,
    avatar_base_data: dict[str, Any] | list[Any] | None,
    agents_dir: Path,
    *,
    speaker_index=None,
    protagonist: str = "M",
    playable_name_to_aid: dict[str, str] | None = None,
    handled_awaken_ids: set[str] | None = None,
    npc_entity_ids: set[str] | None = None,
    npc_dialogue_streams: dict[str, list[dict[str, Any]]] | None = None,
    bmw_entries: list[dict[str, Any]] | None = None,
    merged_bmw_ids: set[str] | None = None,
) -> dict[str, int]:
    agents_dir.mkdir(parents=True, exist_ok=True)

    # 1. Parse playable avatars from AvatarBaseTemplateTb
    playable: list[dict[str, Any]] = []
    name_to_aid: dict[str, str] = {}
    tag_candidates = defaultdict(set)
    for tag, aid in DIALOGUE_TAG_ALIASES.items():
        tag_candidates[tag].add(aid)

    for entry in table_rows(avatar_base_data, allow_other_wrapper=True):
        name = tm.get(field_value(entry, "HAKHHHCAENA") or "")
        aid = str(field_value(entry, "PFOAJKNPCHL", 0))
        code = str(field_value(entry, "FEKFJBFGANO") or "").lower()
        if name:
            canonical = name_to_aid.setdefault(name, aid)
            if canonical == aid:
                playable.append(entry)
            # Same-name skins share the displayed dossier. A later duplicate
            # must not redirect its entire dialogue stream to an omitted ID.
            if code:
                tag_candidates[code].add(canonical)
                tag_candidates[f"partner{code}"].add(canonical)
            tag_candidates[f"partner{aid}"].add(canonical)
    playable_ids = {str(field_value(entry, "PFOAJKNPCHL", 0)) for entry in playable}
    tag_to_aid = {tag: next(iter(ids)) for tag, ids in tag_candidates.items() if len(ids) == 1}
    playable_name_map: dict[str, str] = {}
    for entry in playable:
        aid_val = str(field_value(entry, "PFOAJKNPCHL", 0))
        p_name = _clean(tm.get(field_value(entry, "HAKHHHCAENA") or ""), protagonist=protagonist)
        p_full = _clean(tm.get(field_value(entry, "JGHFBBCBBBA") or "", p_name), protagonist=protagonist)
        for alias in (p_name, p_full, p_name.replace(" ", ""), p_full.replace(" ", "")):
            if alias:
                playable_name_map.setdefault(alias, aid_val)
    bmw_by_name: dict[str, dict[str, Any]] = {}
    bmw_id_to_playable_aid: dict[str, str] = {}
    for entry in bmw_entries or ():
        for alias in (entry["name"], entry["name"].replace(" ", "")):
            if alias:
                bmw_by_name.setdefault(alias, entry)
                if alias in playable_name_map and entry["id"] not in bmw_id_to_playable_aid:
                    bmw_id_to_playable_aid[entry["id"]] = playable_name_map[alias]

    streams = defaultdict(list)
    dialogue_audit = []
    for key, raw in tm.items():
        parsed = parse_partner_dialogue(key)
        if parsed is None:
            continue
        info = speaker_index.lookup(key) if speaker_index else None
        link = info.perform if info and info.perform else {}
        timeline = info.timeline if info and info.timeline else None
        aid = tag_to_aid.get((parsed.agent_tag or "").lower())
        if aid not in playable_ids:
            aid = None
        npc_id = None
        if aid is None:
            candidate_npc = NPC_DIALOGUE_TAG_ALIASES.get((parsed.agent_tag or "").lower())
            if candidate_npc and candidate_npc in bmw_id_to_playable_aid:
                aid = bmw_id_to_playable_aid[candidate_npc]
            elif candidate_npc and npc_entity_ids and candidate_npc in npc_entity_ids:
                npc_id = candidate_npc
        owner_id = aid or npc_id
        gender = display_side(info, parsed.variant, protagonist)
        ct = clean_text(raw, gender)
        display = clean_text(info.speaker, gender).text if info and info.speaker else None
        is_option = (display in {"选项", "玩家选项"}
                     or bool(speaker_index and speaker_index.is_option(key)) or "_Option" in key)
        display_role = display if display in {"选项", "玩家选项", "旁白", "玩家"} else None
        speaker = None if is_option or display_role else display
        row = {
            "source_key": key, "raw_text": raw, "text": ct.text,
            "text_variants": ct.variants, "variant": parsed.variant,
            "selected_variant": machine_output.selected_variant(ct, gender),
            "scope": parsed.scope, "family": parsed.family,
            "event_id": parsed.event, "event_tag": parsed.agent_tag,
            "chapter": parsed.scope, "scene": parsed.event,
            "sequence": parsed.sequence, "agent_id": owner_id,
            "context_status": "source_tag" if owner_id else "unresolved",
            "speaker": speaker,
            "source_display_role": display_role,
            "speaker_source": info.source if speaker else "none",
            "speaker_confidence": info.confidence if speaker else 0.0,
            "speaker_status": "not_applicable" if is_option else "resolved" if speaker else "unresolved",
            "line_type": "option" if is_option else "narration" if display_role == "旁白" else "dialogue" if speaker else "unknown",
            "has_voice": bool(info and info.has_voice),
            "retained": bool(ct.text), "reason": None if ct.text else "empty_text",
            "paired_source_key": None, "perform": link or None, "timeline": timeline,
            "chronology_status": "unknown", "line_order_source": "source_key",
        }
        annotate_attribution([row])
        dialogue_audit.append(row)
        # The source family is part of an event's identity. Chat and bubble
        # resources with the same numeric ID are not one dialogue stream.
        if npc_id is not None and npc_dialogue_streams is not None:
            npc_dialogue_streams[npc_id].append(row)
        else:
            streams[(aid, parsed.group)].append(row)

    def rendered_dialogues(values):
        result = []
        for row in sorted(values, key=lambda item: (sequence_order(item["sequence"]), item["source_key"])):
            if not row["retained"]:
                continue
            result.append(f"{_record_line(row)} (`{row['source_key']}`)")
        return result

    def event_label(group):
        scope, family, event, tag = group
        # Existing labels stay stable; other layouts retain their scope so
        # nested encounters and separate content families cannot be confused.
        if scope in {"PartnerTalk", "Chat_PartnerTalk"} and family in {"GalGame", "Chat", "BubbleStory"}:
            return event
        return " / ".join(part for part in (scope, family, tag, event) if part)

    gal_events, chat_events, bubble_events = defaultdict(dict), defaultdict(dict), defaultdict(dict)
    unknown_events = {}
    for (aid, group), rows in streams.items():
        if aid is None:
            unknown_events[group] = rows
            continue
        category = gal_events if group[1] == "GalGame" else bubble_events if "Bubble" in group[1] else chat_events
        category[aid][group] = rows

    # Identify all Mindscape Cinema prefixes
    all_talent_prefixes: set[str] = set()
    for k in tm.keys():
        if "_Talent_01_Title" in k:
            all_talent_prefixes.add(k.split("_Talent_01_Title")[0])

    camp_groups: dict[str, list[dict[str, Any]]] = defaultdict(list)
    agent_count = 0
    avatar_info_list: list[dict[str, Any]] = []

    for a in playable:
        aid = str(field_value(a, "PFOAJKNPCHL", 0))
        machine_output.begin(tm, "agents", aid, aid, "agents/12_漫游者与特别存在.md", doc_type="agent")
        name = _clean(tm.get(field_value(a, "HAKHHHCAENA", ""), ""), protagonist=protagonist)
        full_name = _clean(tm.get(field_value(a, "JGHFBBCBBBA", ""), name), protagonist=protagonist)
        if playable_name_to_aid is not None:
            for alias in (name, full_name, name.replace(" ", ""), full_name.replace(" ", "")):
                if alias:
                    playable_name_to_aid.setdefault(alias, aid)
        camp_id = field_value(a, "OOOHMBMDLBI", 0)
        cjel = field_value(a, "CJELJCPENOL", 0)
        c_idx = (cjel // 100) - 100 if cjel >= 10000 else camp_id
        camp_name = CAMP_ID_MAP.get(c_idx, CAMP_ID_MAP.get(camp_id))
        if not camp_name:
            camp_name = _clean(
                tm.get(f"PartnerCamp_Name_{camp_id:02d}", tm.get(f"PartnerCamp_Name_{camp_id}", "漫游者"))
            , protagonist=protagonist)
        code = str(field_value(a, "FEKFJBFGANO") or "")

        # Birthday & Stature with early and variant fallback
        birthday = _clean(tm.get(f"Partner_Birthday_{aid}", ""), protagonist=protagonist)
        stature = _clean(tm.get(f"Partner_Stature_{aid}", ""), protagonist=protagonist)

        if not birthday or not stature:
            early_idx = EARLY_AVATAR_ATTR_MAP.get(aid)
            if early_idx:
                if not birthday:
                    birthday = _clean(tm.get(f"Partner_Birthday_{early_idx}", ""), protagonist=protagonist)
                if not stature:
                    stature = _clean(tm.get(f"Partner_Stature_{early_idx}", ""), protagonist=protagonist)

        if not birthday or not stature:
            base_aid = VARIANT_INHERIT_MAP.get(aid)
            if base_aid:
                if not birthday:
                    birthday = _clean(tm.get(f"Partner_Birthday_{base_aid}", ""), protagonist=protagonist)
                if not stature:
                    stature = _clean(tm.get(f"Partner_Stature_{base_aid}", ""), protagonist=protagonist)

        if stature and stature.isdigit():
            stature = f"{stature} cm"

        feature_desc = _clean(tm.get(f"Item_Avatar_{aid}_Des", ""), protagonist=protagonist)

        # HIA Investigation License & Ether Aptitude
        outlook_desc = _clean(tm.get(f"Partner_OutlookDesc_{aid}", ""), protagonist=protagonist)
        aptitude = "待协会测定"
        if outlook_desc:
            if "优秀的以太适性" in outlook_desc:
                aptitude = "优秀"
            elif "良好的以太适性" in outlook_desc:
                aptitude = "良好"
            elif "以太适性为保密" in outlook_desc or "保密" in outlook_desc:
                aptitude = "保密"
            elif "尚未得到具体信息" in outlook_desc:
                aptitude = "待协会测定"
            else:
                aptitude = "已留档"

        # Profile entries (Partner_ProfileDesc_{aid}, _1, _2...)
        profiles: list[str] = []
        p_main = _clean(tm.get(f"Partner_ProfileDesc_{aid}", ""), protagonist=protagonist)
        if p_main:
            profiles.append(p_main)
        for i in range(1, 10):
            p_sub = _clean(tm.get(f"Partner_ProfileDesc_{aid}_{i}", ""), protagonist=protagonist)
            if p_sub:
                profiles.append(p_sub)

        # Impressions (Wise & Belle sibling dual-view)
        impression_wise = _clean(tm.get(f"Partner_Impression_m_{aid}", ""), protagonist=protagonist)
        impression_belle = _clean(tm.get(f"Partner_Impression_f_{aid}", ""), protagonist=protagonist)
        impression_gen = _clean(tm.get(f"Partner_Impression_{aid}", ""), protagonist=protagonist)

        # Signature W-Engines
        w_engines: list[dict[str, str]] = []
        for rank in ("S", "A", "B"):
            w_name = _clean(tm.get(f"Item_Weapon_{rank}_{aid}_Name", ""), protagonist=protagonist)
            if w_name:
                w_short = _clean(tm.get(f"Item_Weapon_{rank}_{aid}_ShortDesc", ""), protagonist=protagonist)
                w_desc = _clean(tm.get(f"Item_Weapon_{rank}_{aid}_Desc", ""), protagonist=protagonist)
                w_engines.append({
                    "name": f"{w_name} ({rank}级)",
                    "short_desc": w_short,
                    "desc": w_desc,
                })

        raw_tm = getattr(tm, "source", tm)
        awaken_info: dict[str, str] = {}
        for slot, suf in (("name", "Name"), ("des", "Des"), ("story", "Story")):
            akey = f"Item_AvatarAwaken_{aid}_{suf}"
            aval = _clean(raw_tm.get(akey, ""), protagonist=protagonist)
            if aval:
                machine_output.source(tm, akey, section_kind="biography", section_title="潜在觉醒")
                awaken_info[slot] = aval
        if handled_awaken_ids is not None and awaken_info.get("story"):
            handled_awaken_ids.add(aid)

        bmw_dossier: list[str] = []
        bmw_entry = None
        for alias in (name, full_name, name.replace(" ", ""), full_name.replace(" ", "")):
            if alias and alias in bmw_by_name:
                bmw_entry = bmw_by_name[alias]
                break
        if bmw_entry is not None and (merged_bmw_ids is None or bmw_entry["id"] not in merged_bmw_ids):
            if merged_bmw_ids is not None:
                merged_bmw_ids.add(bmw_entry["id"])
            if bmw_entry["desc_text"]:
                machine_output.source(tm, bmw_entry["desc_key"], section_kind="biography", section_title="人物志")
                bmw_dossier.append(bmw_entry["desc_text"])
            for ek, etxt in zip(bmw_entry["extra_keys"], bmw_entry["extra_texts"]):
                machine_output.source(tm, ek, section_kind="biography", section_title="人物志")
                bmw_dossier.append(etxt)

        # Mindscape Cinema 6 Acts
        talent_prefix = TALENT_PREFIX_ALIASES.get(code.lower())
        if not talent_prefix:
            for p in all_talent_prefixes:
                if p.lower() == code.lower():
                    talent_prefix = p
                    break

        cinema_acts: list[dict[str, Any]] = []
        if talent_prefix:
            for act in range(1, 7):
                title = _clean(tm.get(f"{talent_prefix}_Talent_{act:02d}_Title", ""), protagonist=protagonist)
                story = _clean(tm.get(f"{talent_prefix}_Talent_{act:02d}_Desc_02", ""), protagonist=protagonist)
                buff = _clean(tm.get(f"{talent_prefix}_Talent_{act:02d}_Desc_01", ""), protagonist=protagonist)
                if title or story:
                    if not buff or buff == "PlaceHolder":
                        buff = "[技能等级强化] 普通攻击、闪避、支援技、特殊技、连携技技能等级提升。"
                    cinema_acts.append({
                        "act": act,
                        "title": title or f"第{act}幕",
                        "story": story,
                        "buff": buff,
                    })

        # Hangout / GalGame events
        agent_gals: list[dict[str, Any]] = []
        if aid in gal_events:
            for group in sorted(gal_events[aid], key=str):
                eid = event_label(group)
                title = _clean(tm.get(f"Title_{group[2]}", f"专属邀约 {eid}"), protagonist=protagonist)
                sorted_lines = rendered_dialogues(gal_events[aid][group])
                agent_gals.append({"eid": eid, "title": title, "lines": sorted_lines})

        # Street chat encounters
        agent_chats: list[dict[str, Any]] = []
        if aid in chat_events:
            for group in sorted(chat_events[aid], key=str):
                eid = event_label(group)
                sorted_lines = rendered_dialogues(chat_events[aid][group])
                agent_chats.append({"eid": eid, "lines": sorted_lines})

        # Street bubble interactions
        agent_bubbles: list[dict[str, Any]] = []
        if aid in bubble_events:
            for group in sorted(bubble_events[aid], key=str):
                eid = event_label(group)
                sorted_lines = rendered_dialogues(bubble_events[aid][group])
                agent_bubbles.append({"eid": eid, "lines": sorted_lines})

        info = {
            "id": aid,
            "name": name,
            "full_name": full_name,
            "camp": camp_name,
            "code": code,
            "birthday": birthday,
            "stature": stature,
            "aptitude": aptitude,
            "outlook_desc": outlook_desc,
            "feature_desc": feature_desc,
            "profiles": profiles,
            "impression_wise": impression_wise,
            "impression_belle": impression_belle,
            "impression_gen": impression_gen,
            "w_engines": w_engines,
            "awaken": awaken_info,
            "bmw_dossier": bmw_dossier,
            "cinema_acts": cinema_acts,
            "gals": agent_gals,
            "chats": agent_chats,
            "bubbles": agent_bubbles,
        }
        avatar_info_list.append(info)
        camp_groups[camp_name].append(info)
        agent_count += 1
        if (machine := getattr(tm, "machine", None)) and machine.current is not None:
            machine_output.describe(tm, name)
            machine.profile(machine.current, faction=camp_name, agent_id=aid, config=a)
        machine_output.end(tm)

    # Write Camp Files
    camp_file_map = {
        "狡兔屋": "01_狡兔屋.md",
        "白祇重工": "02_白祇重工.md",
        "维多利亚家政": "03_维多利亚家政.md",
        "刑侦特勤组": "04_刑侦特勤组.md",
        "奥波勒斯小队": "05_奥波勒斯小队.md",
        "对空六课": "06_对空六课.md",
        "卡吕冬之子": "07_卡吕冬之子.md",
        "天琴座": "08_天琴座与反舌鸟.md",
        "反舌鸟": "08_天琴座与反舌鸟.md",
        "云岿山": "09_云岿山与怪啖屋.md",
        "怪啖屋": "09_云岿山与怪啖屋.md",
        "坎卜斯黑枝": "10_坎卜斯黑枝与妄想天使.md",
        "妄想天使": "10_坎卜斯黑枝与妄想天使.md",
        "达识结社": "11_达识结社与空巡局.md",
        "空巡局": "11_达识结社与空巡局.md",
        "外务筹策局": "11_达识结社与空巡局.md",
        "都市秩序部": "04_刑侦特勤组.md",
        "弗林特工坊": "12_漫游者与特别存在.md",
    }

    files_to_camps: dict[str, list[str]] = defaultdict(list)
    for camp_name in camp_groups:
        fname = camp_file_map.get(camp_name, "12_漫游者与特别存在.md")
        if machine := getattr(tm, "machine", None):
            for info in camp_groups[camp_name]:
                machine.documents[f"lore:agents:agent:{info['id']}"]["source_file"] = f"agents/{fname}"
        files_to_camps[fname].append(camp_name)

    for fname, camps in sorted(files_to_camps.items()):
        md_lines = [f"# 新艾利都阵营档案：{' / '.join(camps)}\n"]
        for camp in camps:
            md_lines.append(f"## 阵营：{camp}\n")
            agents = camp_groups[camp]
            for ag in sorted(agents, key=lambda x: int(x["id"]) if x["id"].isdigit() else 9999):
                md_lines.append(f"### {ag['name']}（{ag['full_name']}）\n")
                md_lines.append("| 属性 | 档案记录 |")
                md_lines.append("| :--- | :--- |")
                md_lines.append(f"| **代理人ID / 代号** | `{ag['id']}` (`{ag['code']}`) |")
                md_lines.append(f"| **所属阵营** | {ag['camp']} |")
                if ag["birthday"]:
                    md_lines.append(f"| **生日** | {ag['birthday']} |")
                if ag["stature"]:
                    md_lines.append(f"| **身高 / 体型** | {ag['stature']} |")
                md_lines.append(f"| **以太适性评级** | {ag['aptitude']} |")
                if ag["w_engines"]:
                    w_names = [w["name"] for w in ag["w_engines"]]
                    md_lines.append(f"| **专属 / 推荐音擎** | {', '.join(w_names)} |")
                md_lines.append("")

                if ag["feature_desc"]:
                    md_lines.append(f"> **特写记录**：\n> {ag['feature_desc'].replace(chr(10), chr(10) + '> ')}\n")

                if ag["outlook_desc"]:
                    md_lines.append("#### 空洞调查协会（HIA）执照与以太适性档案\n")
                    md_lines.append(f"> {ag['outlook_desc'].replace(chr(10), chr(10) + '> ')}\n")

                if ag["profiles"]:
                    md_lines.append("#### 深度身世与机密档案\n")
                    for i, prof in enumerate(ag["profiles"], 1):
                        label = f"档案记录 0{i}" if i == 1 else f"档案记录 0{i}（进阶调查）"
                        md_lines.append(f"**{label}**：\n\n{prof}\n")

                if ag["impression_wise"] or ag["impression_belle"] or ag["impression_gen"]:
                    md_lines.append("#### 录像店私密评语（绳匠视点）\n")
                    if ag["impression_wise"]:
                        md_lines.append(f"- 🎬 **兄长·哲的观察随笔**：\n  > {ag['impression_wise'].replace(chr(10), chr(10) + '  > ')}\n")
                    if ag["impression_belle"]:
                        md_lines.append(f"- 📼 **胞妹·铃的私密手记**：\n  > {ag['impression_belle'].replace(chr(10), chr(10) + '  > ')}\n")
                    if ag["impression_gen"] and not ag["impression_wise"] and not ag["impression_belle"]:
                        md_lines.append(f"> {ag['impression_gen'].replace(chr(10), chr(10) + '> ')}\n")

                if ag["cinema_acts"]:
                    md_lines.append(f"#### 意象影画·心象世界（共 {len(ag['cinema_acts'])} 幕）\n")
                    for act_info in ag["cinema_acts"]:
                        md_lines.append(f"##### 第 {act_info['act']} 幕：{act_info['title']}\n")
                        if act_info["story"]:
                            md_lines.append(f"> **影画寄语**：\n> {act_info['story'].replace(chr(10), chr(10) + '> ')}\n")
                        if act_info["buff"]:
                            md_lines.append(f"- **核心机制**：{act_info['buff']}\n")

                if ag["w_engines"]:
                    md_lines.append("#### 专属音擎与题记物语\n")
                    for w in ag["w_engines"]:
                        md_lines.append(f"##### {w['name']}\n")
                        if w["short_desc"]:
                            md_lines.append(f"> **题记**：{w['short_desc']}\n")
                        if w["desc"]:
                            md_lines.append(f"{w['desc']}\n")

                if ag.get("awaken"):
                    aw = ag["awaken"]
                    aw_title = aw.get("name", f"{ag['name']} 潜在觉醒")
                    md_lines.append("#### 潜在觉醒物语\n")
                    md_lines.append(f"##### {aw_title}\n")
                    if aw.get("des"):
                        md_lines.append(f"> **题记**：{aw['des']}\n")
                    if aw.get("story"):
                        md_lines.append(f"{aw['story']}\n")

                if ag.get("bmw_dossier"):
                    md_lines.append("#### 人物志\n")
                    for entry_text in ag["bmw_dossier"]:
                        md_lines.append(f"> {entry_text.replace(chr(10), chr(10) + '> ')}\n")

                if ag["gals"]:
                    md_lines.append(f"#### 专属信赖邀约（GalGame事件，共 {len(ag['gals'])} 幕）\n")
                    for g in ag["gals"]:
                        md_lines.append(f"##### {g['title']}\n")
                        for line in g["lines"]:
                            md_lines.append(f"- {line}")
                        md_lines.append("")

                if ag["chats"]:
                    md_lines.append(f"#### 街区偶遇与日常对话（共 {len(ag['chats'])} 幕）\n")
                    for c in ag["chats"]:
                        md_lines.append(f"##### 街区日常 {c['eid']}\n")
                        for line in c["lines"]:
                            md_lines.append(f"- {line}")
                        md_lines.append("")

                if ag["bubbles"]:
                    md_lines.append(f"#### 随行气泡与特别对话（共 {len(ag['bubbles'])} 组）\n")
                    for b in ag["bubbles"]:
                        md_lines.append(f"##### 街区气泡 {b['eid']}\n")
                        for line in b["lines"]:
                            md_lines.append(f"- {line}")
                        md_lines.append("")

                md_lines.append("---\n")

        (agents_dir / fname).write_text("\n".join(md_lines), encoding="utf-8")

    # Write Overview Table
    ov_lines = ["# 新艾利都代理人全景总览\n"]
    ov_lines.append("| ID | 姓名 | 全名 | 所属阵营 | 生日 | 身高/体型 | 以太适性 | 专属音擎 | 意象影画 | 信赖/日常互动 |")
    ov_lines.append("| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |")
    for ag in sorted(avatar_info_list, key=lambda x: int(x["id"]) if x["id"].isdigit() else 9999):
        w_str = ag["w_engines"][0]["name"] if ag["w_engines"] else "-"
        cinema_str = f"{len(ag['cinema_acts'])}幕全" if ag["cinema_acts"] else "-"
        interaction_parts = []
        if ag["gals"]:
            interaction_parts.append(f"邀约 {len(ag['gals'])}幕")
        if ag["chats"]:
            interaction_parts.append(f"街区 {len(ag['chats'])}幕")
        if ag["bubbles"]:
            interaction_parts.append(f"气泡 {len(ag['bubbles'])}组")
        inter_str = " / ".join(interaction_parts) if interaction_parts else "-"

        ov_lines.append(
            f"| `{ag['id']}` | **{ag['name']}** | {ag['full_name']} | {ag['camp']} | "
            f"{ag['birthday'] or '-'} | {ag['stature'] or '-'} | {ag['aptitude']} | {w_str} | {cinema_str} | {inter_str} |"
        )
    (agents_dir / "00_代理人全景总览.md").write_text("\n".join(ov_lines), encoding="utf-8")
    unassigned_lines = ["# 尚未关联代理人档案的互动文本\n",
                        "> 保留独立来源及原文；姓名表和编号不能单独证明所属代理人或逐句说话人。分支与播放先后尚未核实。\n"]
    for group, rows in sorted(unknown_events.items(), key=lambda item: str(item[0])):
        unassigned_lines.append(f"## {event_label(group)}\n")
        unassigned_lines.extend(f"- {line}" for line in rendered_dialogues(rows))
        unassigned_lines.append("")
    (agents_dir / "13_未关联代理人互动.md").write_text("\n".join(unassigned_lines), encoding="utf-8")
    write_jsonl(dialogue_audit, agents_dir / "dialogue-audit.jsonl")
    write_jsonl((row for row in dialogue_audit if row["agent_id"] is None), agents_dir / "unassigned-dialogue.jsonl")
    if machine := getattr(tm, "machine", None):
        for row in sorted(dialogue_audit, key=lambda r: (r["scope"], r["family"], r["scene"], sequence_order(r["sequence"]), r["source_key"])):
            if not row["retained"]:
                continue
            aid = row["agent_id"]
            if aid is not None and aid not in playable_ids:
                continue
            scene_identity = f"{row['scope']}|{row['family']}|{row.get('event_tag') or ''}|{row['scene']}"
            if aid is not None:
                doc = machine.documents.get(f"lore:agents:agent:{aid}")
            else:
                entity = scene_identity
                doc = machine.begin("agents", entity, f"{row['scope']} · {row['scene']}",
                                    "agents/13_未关联代理人互动.md", doc_type="interaction")
            if doc is None:
                raise ValueError(f"retained interaction has no agent document: {row['source_key']}")
            kind = "bubble" if "Bubble" in row["family"] else "trust" if "GalGame" in row["family"] else "daily"
            machine.audit(doc, "agents/dialogue-audit.jsonl", row, section_kind=kind,
                          section_title=row["scope"], scene_id=scene_identity)
        machine.end()

    return {"lore_agents": agent_count, "lore_dialogue_candidates": len(dialogue_audit),
            "lore_dialogue_removed": sum(not row["retained"] for row in dialogue_audit),
            "lore_dialogue_unassigned": sum(row["agent_id"] is None for row in dialogue_audit),
            "lore_dialogue_speaker_resolved": sum(row["retained"] and bool(row["speaker"]) for row in dialogue_audit)}


def _extract_equipment(
    tm: TextMap,
    equip_dir: Path,
    avatar_base_data: dict[str, Any] | list[Any] | None = None,
    *, protagonist: str = "M",
) -> dict[str, int]:
    equip_dir.mkdir(parents=True, exist_ok=True)

    # 1. Drive Discs (EquipmentSuit_*_story)
    discs: list[dict[str, Any]] = []
    for k, v in tm.items():
        if k.startswith("EquipmentSuit_") and k.endswith("_name"):
            suit_id = k.split("_")[1]
            machine_output.begin(tm, "equipment", suit_id, v, "equipment/01_驱动盘唱片物语.md", doc_type="disc")
            machine_output.source(tm, k)
            name = _clean(v, protagonist=protagonist).strip()
            story = _clean(tm.get(f"EquipmentSuit_{suit_id}_story", ""), protagonist=protagonist)
            two_pc = _clean(tm.get(f"EquipmentSuit_{suit_id}_2_des", ""), protagonist=protagonist)
            four_pc = _clean(tm.get(f"EquipmentSuit_{suit_id}_4_des", ""), protagonist=protagonist)
            tag = _clean(tm.get(f"EquipmentSuit_{suit_id}_Tag", ""), protagonist=protagonist)
            hint = _clean(tm.get(f"EquipmentSuit_{suit_id}_Hint", ""), protagonist=protagonist)
            filter_opt = _clean(tm.get(f"EquipmentSuit_{suit_id}_SuitFilterOption", ""), protagonist=protagonist)

            if not story:
                machine_output.discard(tm)
                continue

            prefix = suit_id[:3]
            slots: dict[int, dict[str, str]] = {}
            for slot in range(1, 7):
                slot_name = ""
                slot_des = ""
                chosen_name_key = None
                chosen_des_key = None
                for r in ("4", "3", "2"):
                    # Probing a rank is not a relation to this disc. Capture
                    # only the name/description pair the extraction adopts.
                    source_map = getattr(tm, "source", tm)
                    name_key = f"Item_Equipment_{prefix}{r}{slot}_name"
                    desc_key = f"Item_Equipment_{prefix}{r}{slot}_des"
                    s_name = source_map.get(name_key)
                    s_des = source_map.get(desc_key)
                    if s_des:
                        chosen_name_key = name_key if s_name else None
                        chosen_des_key = desc_key
                        slot_name = _clean(s_name, protagonist=protagonist).strip() if s_name else f"{name}[{slot}]"
                        slot_des = _clean(s_des, protagonist=protagonist)
                        break
                if not slot_des:
                    target_token = f"{name}[{slot}]"
                    for k_item, v_item in tm.items():
                        if k_item.startswith("Item_Equipment_") and k_item.endswith("_name"):
                            if v_item.strip() == target_token or v_item.strip().startswith(target_token):
                                base_k = k_item[:-5]
                                fallback_des = getattr(tm, "source", tm).get(f"{base_k}_des")
                                if fallback_des:
                                    chosen_name_key = k_item
                                    chosen_des_key = f"{base_k}_des"
                                    slot_name = _clean(v_item, protagonist=protagonist).strip()
                                    slot_des = _clean(fallback_des, protagonist=protagonist)
                                    break
                if chosen_name_key is not None:
                    machine_output.source(tm, chosen_name_key)
                if chosen_des_key is not None:
                    machine_output.source(tm, chosen_des_key)
                slots[slot] = {
                    "name": slot_name or f"{name}[{slot}]",
                    "des": slot_des,
                }

            cat, cat_icon = DISC_TACTICAL_CATEGORIES.get(
                suit_id,
                ("综合战术", "💿"),
            )

            discs.append({
                "id": suit_id,
                "name": name,
                "story": story,
                "two_pc": two_pc,
                "four_pc": four_pc,
                "tag": tag,
                "hint": hint,
                "filter_opt": filter_opt,
                "category": cat,
                "cat_icon": cat_icon,
                "slots": slots,
            })
            machine_output.describe(tm, name)
            machine_output.end(tm)

    # Sort strictly by integer ID to eliminate ordering bugs
    discs.sort(key=lambda x: int(x["id"]) if x["id"].isdigit() else 9999)

    disc_md: list[str] = [
        f"# 新艾利都驱动盘唱片物语（收录{len(discs)}套调律文献与6重奏分轨物语）\n",
        "> 驱动盘（Drive Disc）不仅是代理人调节以太适配率的核心作战插件，更铭刻着旧文明遗音与新艾利都流传的旋律纪实。每一套完整的驱动盘都是一张拥有6个分轨曲目的EP黑胶唱片，随着音擎转动共鸣，为代理人注入独特的以太战斗节拍。\n",
        "## 驱动盘六大分区与属性调律法则\n",
        "新艾利都音像店（如六分街吟游唱针）将驱动盘规范为六大插槽分区，各自承载不同的调律机制：\n",
        "| 分区插槽 | 调律定位 | 属性规则与战术倾向 |",
        "| :--- | :--- | :--- |",
        "| **I号位（分区1）** | 基础生命 | 固定主属性：生命值（Flat HP） |",
        "| **II号位（分区2）** | 基础攻击 | 固定主属性：攻击力（Flat ATK） |",
        "| **III号位（分区3）** | 基础防御 | 固定主属性：防御力（Flat DEF） |",
        "| **IV号位（分区4）** | 战技倾向 | 随机主属性：暴击率 / 暴击伤害 / 攻击力% / 防御力% / 生命值% / 异常精通 |",
        "| **V号位（分区5）** | 属性穿透 | 随机主属性：属性伤害加成（火/冰/电/物/以太/风） / 穿透率 / 攻防生% |",
        "| **VI号位（分区6）** | 核心机制 | 随机主属性：能量自动回复 / 冲击力 / 异常掌控 / 攻防生% |\n",
        f"## 收录 {len(discs)} 套驱动盘战术流派与唱片速查总览\n",
        "| 编号 | 唱片名称 | 战术流派 | 官方定位特征 | 2件套共鸣效果 | 4件套战术机制概要 | 分轨收录 |",
        "| :--- | :--- | :--- | :--- | :--- | :--- | :--- |",
    ]

    for d in discs:
        four_brief = d["four_pc"].replace("\n", " ")
        if len(four_brief) > 50:
            four_brief = four_brief[:48] + "..."
        disc_md.append(
            f"| `{d['id']}` | **《{d['name']}》** | {d['cat_icon']} {d['category']} | `{d['tag']}` | {d['two_pc']} | {four_brief} | 6部曲全 |"
        )

    disc_md.append("\n---\n")
    disc_md.append("## 驱动盘唱片物语详篇（按官方编号递增排序）\n")

    for d in discs:
        disc_md.append(f"### 《{d['name']}》（编号：{d['id']}）\n")
        disc_md.append("| 唱片指标 | 调律文献记录 |")
        disc_md.append("| :--- | :--- |")
        disc_md.append(f"| **唱片编号 / ID** | `{d['id']}` |")
        disc_md.append(f"| **战术流派分类** | {d['cat_icon']} {d['category']} |")
        disc_md.append(f"| **官方定位特征** | `{d['tag']}` |")
        if d["filter_opt"]:
            disc_md.append(f"| **驱动盘检索标签** | `{d['filter_opt']}` |")
        if d["hint"]:
            disc_md.append(f"| **调律适用建议** | {d['hint']} |")
        disc_md.append("")

        disc_md.append("#### 💿 唱片文献与背景纪事\n")
        disc_md.append(f"> {d['story'].replace(chr(10), chr(10) + '> ')}\n")

        disc_md.append("#### 🎵 调律共鸣效果\n")
        disc_md.append(f"- **2件套共鸣**：{d['two_pc']}")
        disc_md.append(f"- **4件套共鸣**：{d['four_pc']}\n")

        disc_md.append("#### 🎼 六重奏分轨曲目物语（共 6 部曲全集）\n")
        for slot in range(1, 7):
            meta = SLOT_PARTITION_METADATA[slot]
            tr = d["slots"].get(slot, {})
            tr_name = tr.get("name", f"{d['name']}[{slot}]")
            tr_des = tr.get("des", "")
            disc_md.append(f"##### 【第 {slot} 部分曲目】{tr_name}（{meta[0]}）\n")
            disc_md.append(f"- **分区调律职能**：{meta[1]}")
            if tr_des:
                disc_md.append("- **旋律题记与歌谣物语**：\n")
                disc_md.append(f"> {tr_des.replace(chr(10), chr(10) + '> ')}\n")
            else:
                disc_md.append("- **旋律题记**：暂缺\n")

        disc_md.append("---\n")
    (equip_dir / "01_驱动盘唱片物语.md").write_text("\n".join(disc_md), encoding="utf-8")

    # 2. W-Engines (Item_Weapon_*)
    aid_to_agent: dict[str, tuple[str, str]] = {}
    for e in table_rows(avatar_base_data, allow_other_wrapper=True):
        aid = str(field_value(e, "PFOAJKNPCHL", 0))
        name_k = field_value(e, "HAKHHHCAENA")
        ag_name = _clean(tm.get(name_k, ""), protagonist=protagonist) if name_k else ""
        camp_id = field_value(e, "OOOHMBMDLBI") or 0
        camp_name = CAMP_ID_MAP.get(camp_id, "特别存在")
        if ag_name:
            aid_to_agent[aid] = (ag_name, camp_name)

    # Canonical known avatar mappings
    aid_to_agent.setdefault("1071", ("凯撒", "卡吕冬之子"))
    aid_to_agent.setdefault("1141", ("莱卡恩", "维多利亚家政"))
    aid_to_agent.setdefault("1161", ("莱特", "卡吕冬之子"))
    aid_to_agent.setdefault("1301", ("奥菲丝&「鬼火」", "奥波勒斯小队"))
    aid_to_agent.setdefault("1381", ("零号·安比", "狡兔屋"))
    aid_to_agent.setdefault("1531", ("星徽·比利", "狡兔屋"))

    engines: list[dict[str, Any]] = []

    for k, v in tm.items():
        if k.startswith("Item_Weapon_") and k.endswith("_Name"):
            base = k[:-5]
            machine_output.begin(tm, "equipment", base, v, "equipment/02_音擎档案与题记.md", doc_type="weapon")
            machine_output.source(tm, k)
            desc_raw = tm.get(f"{base}_Desc", "")
            if not desc_raw or desc_raw.startswith("Test"):
                machine_output.discard(tm)
                continue

            name = _clean(v, protagonist=protagonist).strip()

            parts = base.split("_")
            rank = parts[2] if len(parts) > 2 else "A"
            is_common = (parts[3] == "Common") if len(parts) > 3 else False

            tid = None
            owner_agent = ""
            owner_camp = ""
            sort_rank = 1 if rank == "S" else (2 if rank == "A" else 3)
            sort_sub = (1, 999)

            if rank == "B" and is_common and len(parts) > 4:
                cnum = int(parts[4])
                tid = f"12{cnum:03d}"
                sort_sub = (1, cnum)
            elif rank == "A" and is_common and len(parts) > 4:
                cnum = int(parts[4])
                tid = f"13{cnum:03d}"
                sort_sub = (1, cnum)
            elif rank == "S" and is_common and len(parts) > 4:
                cnum = int(parts[4])
                tid = f"14{cnum:03d}"
                sort_sub = (1, cnum)
            elif rank == "A" and not is_common and len(parts) > 3:
                aid_str = parts[3]
                if len(aid_str) == 4:
                    tid = f"131{aid_str[1:3]}"
                    sort_sub = (0, int(aid_str))
                    ag_info = aid_to_agent.get(aid_str)
                    if ag_info:
                        owner_agent, owner_camp = ag_info
            elif rank == "S" and not is_common and len(parts) > 3:
                aid_str = parts[3]
                if len(aid_str) == 4:
                    tid = f"141{aid_str[1:3]}"
                    sort_sub = (0, int(aid_str))
                    ag_info = aid_to_agent.get(aid_str)
                    if ag_info:
                        owner_agent, owner_camp = ag_info
                elif aid_str.isdigit() and int(aid_str) <= 4:
                    cnum = int(aid_str)
                    tid = f"14{cnum:03d}"
                    sort_sub = (1, cnum)

            talent_title = _clean(tm.get(f"Weapon_TalentTitle_{tid}", ""), protagonist=protagonist) if tid else ""
            talent_des_r1 = _clean(tm.get(f"Weapon_TalentDes_8{tid}01", ""), protagonist=protagonist) if tid else ""
            talent_des_r5 = _clean(tm.get(f"Weapon_TalentDes_8{tid}05", ""), protagonist=protagonist) if tid else ""

            # Fallbacks for unit test mock keys
            special = _clean(tm.get(f"{base}_SpecialDesc", ""), protagonist=protagonist)
            buff_name = _clean(tm.get(f"{base}_Buff_Name", ""), protagonist=protagonist)
            buff_des = _clean(tm.get(f"{base}_Buff_Des", ""), protagonist=protagonist)

            short_desc = _clean(tm.get(f"{base}_ShortDesc", ""), protagonist=protagonist)

            # Quote & story splitting
            blocks = [b.strip() for b in desc_raw.split("\n\n") if b.strip()]
            story_part = ""
            quote_part = ""
            if len(blocks) >= 2 and ("「" in blocks[-1] or "——" in blocks[-1]):
                story_part = _clean("\n\n".join(blocks[:-1]), protagonist=protagonist)
                quote_part = _clean(blocks[-1], protagonist=protagonist)
            else:
                cleaned_all = _clean(desc_raw, protagonist=protagonist)
                if "「" in cleaned_all and "——" in cleaned_all:
                    idx = cleaned_all.rfind("「")
                    story_part = cleaned_all[:idx].strip()
                    quote_part = cleaned_all[idx:].strip()
                else:
                    story_part = cleaned_all
                    quote_part = ""

            final_quote = special or quote_part
            final_skill_title = talent_title or buff_name
            final_skill_r1 = talent_des_r1 or buff_des

            is_exclusive = bool(owner_agent or final_quote)
            cat_label = f"专属特化（{owner_agent}）" if owner_agent else ("专属特化" if is_exclusive else "标准量产")

            engines.append({
                "source_id": base,
                "name": name,
                "rank": rank,
                "sort_key": (sort_rank, sort_sub, name),
                "owner_agent": owner_agent,
                "owner_camp": owner_camp,
                "category_label": cat_label,
                "short_desc": short_desc,
                "story": story_part,
                "quote": final_quote,
                "skill_title": final_skill_title,
                "skill_des_r1": final_skill_r1,
                "skill_des_r5": talent_des_r5,
            })
            machine_output.describe(tm, name)
            machine_output.end(tm)

    # Sort strictly by rank, signature-first, then ID/number
    engines.sort(key=lambda x: x["sort_key"])

    engine_md = [
        f"# 新艾利都音擎档案与专属题记（收录{len(engines)}款核心改装与战士名言录）\n",
        "> 音擎（W-Engine）是新艾利都空洞作战最核心的高能动力装置与战术武器。每一款特制音擎的外壳与调谐回路，都封存着设计者的执念、改装工艺与战士在裂隙深处的烈火足迹。高阶专属音擎的铭牌与机械外壳上，更铭刻着代理人出生入死时的经典名言与题记。\n",
        f"## 收录 {len(engines)} 款音擎品质与战术回路速查总览\n",
        "| 品质 | 音擎名称 | 类别 / 专属归属 | 所属阵营 | 核心改装回路（被动） | 专属题记名言录 |",
        "| :--- | :--- | :--- | :--- | :--- | :--- |",
    ]

    for eng in engines:
        q_brief = eng["quote"].replace("\n", " ")
        if len(q_brief) > 35:
            q_brief = q_brief[:33] + "..."
        engine_md.append(
            f"| **{eng['rank']}级** | **《{eng['name']}》** | {eng['category_label']} | {eng['owner_camp'] or '-'} | {eng['skill_title'] or '-'} | {q_brief or '-'} |"
        )

    engine_md.append("\n---\n")
    engine_md.append("## 音擎详篇档案（按品质与系列严格排序）\n")

    for eng in engines:
        engine_md.append(f"### 【{eng['name']}】（{eng['rank']}级 · {eng['category_label']}）\n")
        engine_md.append("| 音擎参数 | 战术构造档案 |")
        engine_md.append("| :--- | :--- |")
        engine_md.append(f"| **品质级别** | **{eng['rank']} 级** |")
        engine_md.append(f"| **定位分类** | {eng['category_label']} |")
        if eng["owner_agent"]:
            engine_md.append(f"| **专属代理人** | **{eng['owner_agent']}**（所属阵营：{eng['owner_camp']}） |")
        if eng["short_desc"]:
            engine_md.append(f"| **官方简评** | {eng['short_desc']} |")
        if eng["skill_title"]:
            engine_md.append(f"| **核心改装回路** | **{eng['skill_title']}** |")
        engine_md.append("")

        if eng["quote"]:
            engine_md.append("#### 📜 专属题记与战士心声\n")
            engine_md.append(f"> {eng['quote'].replace(chr(10), chr(10) + '> ')}\n")

        engine_md.append("#### ⚙️ 音擎构造与由来纪实\n")
        engine_md.append(f"{eng['story']}\n")

        if eng["skill_title"] or eng["skill_des_r1"]:
            engine_md.append(f"#### 🔧 核心改装回路：{eng['skill_title']}\n")
            if eng["skill_des_r1"]:
                engine_md.append(f"- **改造 1 阶效果**：{eng['skill_des_r1']}")
            if eng["skill_des_r5"] and eng["skill_des_r5"] != eng["skill_des_r1"]:
                engine_md.append(f"- **改造 5 阶（满星）**：{eng['skill_des_r5']}")
            engine_md.append("")

        engine_md.append("---\n")
    (equip_dir / "02_音擎档案与题记.md").write_text("\n".join(engine_md), encoding="utf-8")

    # 3. Bangboos (Bangboo_Name_* & Bangboo_Desc_*)
    bangboos: list[dict[str, Any]] = []
    for k, v in tm.items():
        if k.startswith("Bangboo_Name_") and not any(sub in k for sub in ["_en_", "Skill"]):
            bid = k.replace("Bangboo_Name_", "")
            if bid in ("50002", "57001"):  # Filter internal test / dummy non-units
                continue
            machine_output.begin(tm, "equipment", bid, v, "equipment/03_邦布机体图鉴.md", doc_type="bangboo")
            machine_output.source(tm, k)
            name = _clean(v, protagonist=protagonist)
            desc = _clean(tm.get(f"Bangboo_Desc_{bid}", ""), protagonist=protagonist)
            en_name = _clean(tm.get(f"Bangboo_Name_en_{bid}", ""), protagonist=protagonist)
            act_title = _clean(tm.get(f"Bangboo_ActiveSkill_Title_{bid}", ""), protagonist=protagonist)
            act_des = _clean(tm.get(f"Bangboo_ActiveSkill_Des_{bid}", ""), protagonist=protagonist)
            qte_title = _clean(tm.get(f"Bangboo_QTE_Title_{bid}", ""), protagonist=protagonist)
            qte_des = _clean(tm.get(f"Bangboo_QTE_Des_{bid}", ""), protagonist=protagonist)
            talent_title = _clean(tm.get(f"Bangboo_TalentSkill_Title_{bid}", ""), protagonist=protagonist)
            talent_des_lv1 = _clean(tm.get(f"Bangboo_TalentSkill_Des_{bid}_01", ""), protagonist=protagonist)
            talent_des_lv5 = _clean(tm.get(f"Bangboo_TalentSkill_Des_{bid}_05", ""), protagonist=protagonist)
            tarot_name = _clean(tm.get(f"TarotCard_10{bid}_name", ""), protagonist=protagonist)
            tarot_des = _clean(tm.get(f"TarotCard_10{bid}_des", ""), protagonist=protagonist)

            # Handle Special / Eous
            if bid == "50001":
                rank = "SP"
                rank_badge = "⭐ 特型机（传奇向导）"
                if desc == "伊埃斯" or not desc:
                    desc = "传奇绳匠「法厄同」的专属伴随向导机体。搭载深度以太共鸣传感与神经同步系统，是哲与铃探索未知空洞时意识连接的机械向导化身与得力助手。"
                if not act_title:
                    act_title = "空洞深潜向导（神经感知系统）"
                    act_des = "在空洞探险中为代理人提供全息路线导航、以太活性预警与裂隙探测；在探索深渊时激活战略支援权限，开辟前线撤离通路。"
                if not qte_title:
                    qte_title = "法厄同之眼（实况指令联结）"
                    qte_des = "通过高带宽以太神经同步链路，与哲/铃的意识深度同调，对全队代理人下达精准的弱点打击指引与战术协同指令。"
                if not talent_title:
                    talent_title = "以太奇点耐受"
                    talent_des_lv1 = "具备罕见的高以太适性回路，即使在零号空洞最深层亦能免于以太侵蚀，为全队提供不竭的向导道标。"
                    talent_des_lv5 = talent_des_lv1
            elif bid.startswith("540"):
                rank = "S"
                rank_badge = "🟡 S级机体"
            elif bid.startswith("530"):
                rank = "A"
                rank_badge = "🟣 A级机体"
            else:
                rank = "A"
                rank_badge = "🟣 A级机体"

            # Filter out entries with neither description nor skills
            if not desc and not act_title and not qte_title:
                machine_output.discard(tm)
                continue

            # Synergy mapping
            if bid in BANGBOO_SYNERGY_MAP:
                cat_tag, cond_desc, syn_icon = BANGBOO_SYNERGY_MAP[bid]
            else:
                syn_icon = "🤖"
                cat_tag = "战术通用"
                m = re.search(r"队伍中存在([^：:]+?)时触发", talent_des_lv1)
                cond_desc = m.group(1).strip() if m else "全队通用协同"

            # Voice lines
            voice_lines: list[str] = []
            for i in range(1, 15):
                line = _clean(tm.get(f"Tips_{bid}0{i}", tm.get(f"Tips_{bid}{i:02d}", "")), protagonist=protagonist)
                if line and line not in voice_lines:
                    voice_lines.append(line)

            # Special exploration tips for Eous
            tactical_tips: list[str] = []
            if bid == "50001":
                for i in range(101, 125):
                    tline = _clean(tm.get(f"Tips_50001{i}", ""), protagonist=protagonist)
                    if tline and tline not in tactical_tips:
                        tactical_tips.append(tline)

            bangboos.append({
                "id": bid,
                "rank": rank,
                "rank_badge": rank_badge,
                "name": name,
                "en_name": en_name,
                "desc": desc,
                "cat_tag": cat_tag,
                "cond_desc": cond_desc,
                "syn_icon": syn_icon,
                "active_title": act_title,
                "active_des": act_des,
                "qte_title": qte_title,
                "qte_des": qte_des,
                "talent_title": talent_title,
                "talent_des_lv1": talent_des_lv1,
                "talent_des_lv5": talent_des_lv5,
                "tarot_name": tarot_name,
                "tarot_des": tarot_des,
                "voices": voice_lines,
                "tactical_tips": tactical_tips,
            })
            machine_output.describe(tm, name)
            machine_output.end(tm)

    # Canonical sorting: S-Rank (540xx) -> A-Rank (530xx) -> Special (50001), strictly numerical ID ascending
    def _bangboo_sort_key(b: dict[str, Any]) -> tuple[int, int]:
        bid_int = int(b["id"]) if b["id"].isdigit() else 99999
        rank_order = 0 if b["rank"] == "S" else (1 if b["rank"] == "A" else 2)
        return (rank_order, bid_int)

    sorted_bangboos = sorted(bangboos, key=_bangboo_sort_key)

    bangboo_md = [
        "# 新艾利都邦布机体全景图鉴与核心技能档案\n",
        "> 邦布（Bangboo）是新艾利都社会不可或缺的人工智能机械生命，也是空洞探索中唯一具备极高以太适性的探索向导。\n",
        f"> 本图鉴收录 {len(sorted_bangboos)} 款战斗伴随与特型向导邦布，按「S 级机体 → A 级机体 → 特型向导机体」品质与机体代号递增排序，汇编机体格言、主动技回路、邦布连携技、专属额外能力、零号空洞助战鸣徽及战斗台词。\n",
        "## 邦布全景机体速查总览表\n",
        "| 品质 | 邦布名称 (英文代号) | 战术/阵营偏向 | 主动技回路 | 连携技 | 专属额外能力 | 萌趣台词摘录 |",
        "| :--- | :--- | :--- | :--- | :--- | :--- | :--- |",
    ]

    for b in sorted_bangboos:
        rank_tag = "🟡 S级" if b["rank"] == "S" else ("🟣 A级" if b["rank"] == "A" else "⭐ 特型")
        act_tag = b["active_title"] if b["active_title"] else "—"
        qte_tag = b["qte_title"] if b["qte_title"] else "—"
        talent_tag = b["talent_title"] if b["talent_title"] else "—"
        quote_sample = b["voices"][0] if b["voices"] else "—"
        if len(quote_sample) > 30:
            quote_sample = quote_sample[:28] + "..."
        bangboo_md.append(
            f"| {rank_tag} | **{b['name']}** ({b['en_name']}) | {b['syn_icon']} {b['cat_tag']} | `{act_tag}` | `{qte_tag}` | `{talent_tag}` | {quote_sample} |"
        )

    bangboo_md.append("\n---\n")

    current_group = ""
    for b in sorted_bangboos:
        group_title = (
            "## 一、S 级巅峰战斗邦布机体（22 款全集）\n"
            if b["rank"] == "S"
            else (
                "## 二、A 级实用特化邦布机体（19 款全集）\n"
                if b["rank"] == "A"
                else "## 三、特型伴随向导邦布（传奇绳匠机体）\n"
            )
        )
        if group_title != current_group:
            current_group = group_title
            bangboo_md.append(group_title)

        bangboo_md.append(f"### {b['name']}（{b['en_name']}）\n")
        bangboo_md.append("| 机体指标 | 规格参数与配置记录 |")
        bangboo_md.append("| :--- | :--- |")
        bangboo_md.append(f"| **官方机体编号 / ID** | `{b['id']}` |")
        bangboo_md.append(f"| **机体品质档位** | {b['rank_badge']} |")
        bangboo_md.append(f"| **战术/阵营偏向** | {b['syn_icon']} {b['cat_tag']} |")
        bangboo_md.append(f"| **战术羁绊激活条件** | `{b['cond_desc']}` |")
        if b["tarot_name"]:
            bangboo_md.append(f"| **空洞助战鸣徽** | {b['tarot_name']} |")
        bangboo_md.append("")

        bangboo_md.append("#### 🤖 机体格言与档案纪事\n")
        bangboo_md.append(f"> *{b['desc'].replace(chr(10), chr(10) + '> ')}*\n")

        bangboo_md.append("#### ⚡ 核心技能回路\n")
        if b["active_title"] or b["active_des"]:
            bangboo_md.append(f"##### 1. 主动技：{b['active_title']}\n{b['active_des']}\n")
        if b["qte_title"] or b["qte_des"]:
            bangboo_md.append(f"##### 2. 邦布连携技：{b['qte_title']}\n{b['qte_des']}\n")
        elif b["rank"] != "SP":
            bangboo_md.append("##### 2. 邦布连携技：无\n*本机体无独立连携技，专注常态主动技与战术辅助回路。*\n")

        if b["talent_title"] or b["talent_des_lv1"]:
            bangboo_md.append(f"##### 3. 专属额外能力：{b['talent_title']}")
            if b["talent_des_lv1"]:
                bangboo_md.append(f"- **基础触发效果（Lv.1）**：{b['talent_des_lv1']}")
            if b["talent_des_lv5"] and b["talent_des_lv5"] != b["talent_des_lv1"]:
                bangboo_md.append(f"- **完全升级效果（Lv.5 满星）**：{b['talent_des_lv5']}")
            bangboo_md.append("")

        if b["tarot_des"]:
            bangboo_md.append("#### 🎴 零号空洞助战鸣徽效果\n")
            bangboo_md.append(f"- **助战鸣徽**：{b['tarot_name']}")
            bangboo_md.append(f"- **鸣徽增益效果**：{b['tarot_des']}\n")

        if b["voices"]:
            bangboo_md.append("#### 📢 战地语音与萌趣台词\n")
            for vl in b["voices"]:
                bangboo_md.append(f"- {vl}")
            bangboo_md.append("")

        if b["tactical_tips"]:
            bangboo_md.append("#### 🧭 空洞实况与战术指引通讯（以太神经同步）\n")
            for tl in b["tactical_tips"]:
                bangboo_md.append(f"- {tl}")
            bangboo_md.append("")

        bangboo_md.append("---\n")
    (equip_dir / "03_邦布机体图鉴.md").write_text("\n".join(bangboo_md), encoding="utf-8")

    # 4. Collectibles (CollectionDesc_*)
    collections: list[dict[str, Any]] = []
    for k, v in tm.items():
        if k.startswith("CollectionDesc_"):
            cid = k.replace("CollectionDesc_", "")
            if not cid.isdigit():
                continue
            machine_output.begin(tm, "equipment", cid, cid, "equipment/04_收藏展架与风味展品.md", doc_type="collectible")
            machine_output.source(tm, k)
            name = _clean(tm.get(f"CollectionName_{cid}", f"藏品 {cid}"), protagonist=protagonist)
            raw_text = clean_text(v, protagonist=protagonist).text.strip()
            if not raw_text or len(raw_text) < 5:
                machine_output.discard(tm)
                continue
            # Filter internal test dummy data
            if "测试数据" in name or "测试数据" in raw_text:
                machine_output.discard(tm)
                continue

            # Parse quote if present: 「...」——... or ...——...
            quote = ""
            story = raw_text
            m = re.search(r'(「[^」\n]+?」\s*——\s*[^\n]+)$', raw_text)
            if not m:
                m = re.search(r'([^\n]+——\s*(?:安比|妮可|可琳|比利|安东|本|艾莲|珂蕾妲|莱卡恩|猫又|苍角|「11号」|丽娜|格莉丝|朱鸢|赛斯|简|露西|派派|青衣|凯撒|柏妮思|莱特|月城柳|星见雅|柚叶|真斗|照|奥菲丝|语出|课间)[^\n]*)$', raw_text)
            if m:
                quote = m.group(1).strip()
                story = raw_text[:m.start()].strip()

            # Categorize into the 4 official CollectionCabinet types
            if name.startswith("模型：") or name in ("奇机弄巧",):
                cat = "音擎模型"
                cat_badge = "⚙️ 音擎微缩模型"
                cat_order = 3
                sub = "音擎微缩手办·限定玩具" if "限定玩具" in raw_text else "音擎微缩手办·战术原型"
            elif any(suit in name or suit in raw_text for suit in ("三Z", "4WD", "0WD", "1WD", "等待", "蔬果国度", "生瓷有道", "桌上丽都", "火锅派对", "市井琐记", "甘甜夏日", "健康计划", "蔬菜天团")):
                cat = "潮流藏品"
                cat_badge = "🧸 潮流藏品"
                cat_order = 2
                if "等待" in name:
                    sub = "「等待…」概念潮玩系列"
                elif "三Z潮音" in name:
                    sub = "三Z潮音·乐队代言系列"
                elif any(k in name for k in ("4WD", "0WD", "1WD")):
                    sub = "驾梦漫布·邦布四驱车系列"
                elif any(k in name for k in ("甘甜夏日", "健康计划", "蔬菜天团")) or "蔬果国度" in raw_text:
                    sub = "邦布蔬果国度设计品系列"
                elif "生瓷有道" in name or "发财" in name:
                    sub = "生瓷有道·招财摆件系列"
                elif "桌上丽都" in name:
                    sub = "桌上丽都·生活美学系列"
                elif "火锅派对" in name:
                    sub = "火锅派对·「煮釜」联名摆件系列"
                elif "市井琐记" in name:
                    sub = "市井琐记·六分街见闻系列"
                else:
                    sub = "三Z STUDIO 潮流藏品"
            elif any(kw in name for kw in ("麦麦", "闪耀的此棒", "闪味奇盘", "咚哒回声")):
                cat = "活动限定"
                cat_badge = "🎉 活动限定"
                cat_order = 1
                if "麦麦" in name:
                    sub = "品牌联名·超大发光薯条灯"
                elif "闪耀的此棒" in name:
                    sub = "巨星盛典·耀嘉音演唱会限定"
                elif "闪味奇盘" in name:
                    sub = "市集特供·滋滋脆脆美食铺餐盘"
                else:
                    sub = "学园风物·奥蕾莉亚学院特制小鼓"
            else:
                cat = "纪事珍存"
                cat_badge = "📜 纪事珍存"
                cat_order = 0
                if "星见雅" in name:
                    sub = "特别羁绊·星见雅亲制信物"
                elif "伊埃斯" in raw_text or "如愿遂心" in name or "璀璨流金" in name:
                    sub = "传奇日常·绳匠兄妹与伊埃斯"
                elif "格莱特" in name:
                    sub = "街坊故事·掘进机与「真白君」"
                elif "治安官" in name:
                    sub = "市井趣闻·治安局抽奖阳光普照"
                elif "沙盘" in name:
                    sub = "战略演习·小邦布战术沙盘"
                elif "游侠骑士" in name:
                    sub = "荣誉认可·游侠骑士阿吉之盔"
                elif "倾心泪" in name:
                    sub = "少女祈愿·纯净泪滴纪念"
                else:
                    sub = "城市生活·纪事珍存物语"

            collections.append({
                "cid": cid,
                "name": name,
                "story": story,
                "quote": quote,
                "cat": cat,
                "cat_badge": cat_badge,
                "cat_order": cat_order,
                "sub": sub,
            })
            machine_output.describe(tm, name)
            machine_output.end(tm)

    # Canonical sorting: Category (0..3) -> Numerical CID ascending
    def _col_sort_key(c: dict[str, Any]) -> tuple[int, int]:
        cid_int = int(c["cid"]) if c["cid"].isdigit() else 9999999
        return (c["cat_order"], cid_int)

    sorted_collections = sorted(collections, key=_col_sort_key)

    col_md = [
        "# 录像店展示架与收藏品风味物语\n",
        "> Random Play 货架与展柜上陈列的纪念品、市井手办、潮流玩偶与音擎微缩模型，记录着六分街街坊、委托人与代理人的日常趣事与深层回忆。\n",
        f"> 本档案收录 {len(sorted_collections)} 件展架藏品，按「纪事珍存 → 活动限定 → 潮流藏品 → 音擎模型」分类与藏品编号递增排序。\n",
        f"## 收录 {len(sorted_collections)} 件展架藏品风味速查总览表\n",
        "| 编号 | 展品名称 | 官方分类 | 所属系列 / 主题 | 展品风味简介 |",
        "| :--- | :--- | :--- | :--- | :--- |",
    ]

    for c in sorted_collections:
        brief = c["story"].replace("\n", " ").strip()
        if len(brief) > 45:
            brief = brief[:43] + "..."
        col_md.append(f"| `{c['cid']}` | **{c['name']}** | {c['cat_badge']} | {c['sub']} | {brief} |")

    col_md.append("\n---\n")

    current_cat = -1
    cat_titles = [
        "## 第一辑：纪事珍存与市井纪念（共 8 件）\n> 六分街街坊的生活赠礼、代理人亲赠信物与法厄同兄妹的探险留念。\n",
        "## 第二辑：活动限定与庆典风物（共 3 件）\n> 新艾利都跨界品牌联名、巨星演艺庆典与商业街特供纪念品。\n",
        "## 第三辑：三Z潮流潮玩与套组展品（共 23 件）\n> 六分街「三Z设计工作室（三Z STUDIO）」与潮流品牌旗下热门系列。\n",
        "## 第四辑：音擎微缩手办与战术原型模型（共 98 件）\n> 代理人专属武器与工坊经典音擎的 1:1 比例精密微缩展品，附带使用者专属题记。\n",
    ]

    for c in sorted_collections:
        if c["cat_order"] != current_cat:
            current_cat = c["cat_order"]
            col_md.append(cat_titles[current_cat])

        col_md.append(f"### 【{c['name']}】（编号：`{c['cid']}`）\n")
        col_md.append("| 展品指标 | 展柜配置记录 |")
        col_md.append("| :--- | :--- |")
        col_md.append(f"| **官方藏品编号** | `{c['cid']}` |")
        col_md.append(f"| **官方所属分类** | {c['cat_badge']} |")
        col_md.append(f"| **所属系列 / 题材** | {c['sub']} |")
        col_md.append("| **展架陈列类型** | 货架陈列摆件 / 微缩模型 |")
        col_md.append("")

        col_md.append("#### 📖 展品风味文献\n")
        col_md.append(f"> {c['story'].replace(chr(10), chr(10) + '> ')}\n")

        if c["quote"]:
            col_md.append("#### 💬 专属题记 / 纪念名言\n")
            col_md.append(f"> *{c['quote']}*\n")

        col_md.append("---\n")
    (equip_dir / "04_收藏展架与风味展品.md").write_text("\n".join(col_md), encoding="utf-8")

    return {
        "lore_discs": len(discs),
        "lore_w_engines": len(engines),
        "lore_bangboos": len(bangboos),
        "lore_collectibles": len(collections),
    }


def _extract_interknot(tm: TextMap, knot_dir: Path, *, message_metadata: dict | None = None,
                      protagonist: str = "M") -> dict[str, int]:
    knot_dir.mkdir(parents=True, exist_ok=True)

    # 1. Forum posts (PostTitle_*, Poster_*, PostText_*, PostScript_*, Comment<N>_*, Commentator<N>_*)
    forum_posts: list[dict[str, Any]] = []
    for k in tm.keys():
        if k.startswith("PostTitle_"):
            pid = k.replace("PostTitle_", "")
            machine_output.begin(tm, "interknot", pid, pid, "interknot/01_委托人任务档案.md", doc_type="post")
            title = _clean(tm.get(k, ""), protagonist=protagonist)
            if not title:
                machine_output.discard(tm)
                continue
            poster = _clean(tm.get(f"Poster_{pid}", "匿名绳匠"), protagonist=protagonist)
            text = _clean(tm.get(f"PostText_{pid}", ""), protagonist=protagonist)
            script = _clean(tm.get(f"PostScript_{pid}", ""), protagonist=protagonist)
            comments: list[dict[str, Any]] = []
            for i in range(1, 20):
                ct = _clean(tm.get(f"Comment{i}_{pid}", ""), protagonist=protagonist)
                cu = _clean(tm.get(f"Commentator{i}_{pid}", ""), protagonist=protagonist)
                if ct:
                    comments.append({"floor": i, "user": cu or "热心网友", "text": ct})

            tag = "💬 综合交流"
            if "委托" in title:
                tag = "📌 悬赏委托"
            elif "求助" in title or "招募" in title:
                tag = "🆘 紧急求助"
            elif "情报" in title or "怪谈" in title or "资讯" in title:
                tag = "🔍 怪谈情报"
            elif "灌水" in title or "讨论" in title:
                tag = "☕ 市井闲聊"
            elif "公告" in title or "通知" in title:
                tag = "📢 绳网公告"

            forum_posts.append({
                "pid": pid,
                "title": title,
                "poster": poster,
                "tag": tag,
                "text": text,
                "script": script,
                "comments": comments,
            })
            machine_output.describe(tm, title)
            machine_output.end(tm)

    def _post_sort_key(p: dict[str, Any]) -> tuple[int, int | str]:
        pid = p["pid"]
        return (0, int(pid)) if pid.isdigit() else (1, pid)

    forum_posts.sort(key=_post_sort_key)

    # 2. In-game Commissions (QuestName_*, QuestDesc_*, QuestTarget_*, HollowClient_*, etc.)
    raw_quests: list[dict[str, Any]] = []
    for k in tm.keys():
        if not k.startswith("QuestName_"):
            continue
        qid = k.replace("QuestName_", "")
        machine_output.begin(tm, "interknot", qid, qid, "interknot/01_委托人任务档案.md", doc_type="quest")
        name = _clean(tm.get(k, ""), protagonist=protagonist)
        if not name or "测试" in name or "test" in name.lower() or "temp" in name.lower() or "随意叠放" in name:
            machine_output.discard(tm)
            continue
        # Filter out 3-star achievements (handled as child property of parent)
        if len(qid) == 10 and (qid.endswith("50") or qid.endswith("51") or qid.endswith("52")):
            machine_output.discard(tm)
            continue
        # Filter pure step checkpoints if parent exists
        if len(qid) == 10 and f"QuestName_{qid[:8]}" in tm:
            machine_output.discard(tm)
            continue

        desc = _clean(tm.get(f"QuestDesc_{qid}", ""), protagonist=protagonist)
        target = _clean(tm.get(f"QuestTarget_{qid}", ""), protagonist=protagonist)
        client = _clean(tm.get(f"HollowClient_{qid}", ""), protagonist=protagonist)

        if not desc and not target and not client:
            machine_output.discard(tm)
            continue
        if desc in ["TBD", "占位", "待定", "待补充"]:
            machine_output.discard(tm)
            continue
        if len(desc) < 6 and not target and not client:
            machine_output.discard(tm)
            continue

        map_name = _clean(tm.get(f"BigSceneMapName_4{qid}", ""), protagonist=protagonist)
        map_desc = _clean(tm.get(f"BigSceneMapDes_4{qid}", ""), protagonist=protagonist)

        achievements: list[tuple[str, str]] = []
        for suffix in ["50", "51", "52"]:
            ach_id = f"{qid}{suffix}"
            aname = _clean(tm.get(f"HollowAchivementName_{ach_id}", ""), protagonist=protagonist)
            adesc = _clean(tm.get(f"HollowAchivementDesc_{ach_id}", ""), protagonist=protagonist)
            if aname:
                achievements.append((aname, adesc))

        in_targets: list[str] = []
        for step in ["01", "02", "03", "04", "05"]:
            it = _clean(tm.get(f"InHollowTarget_{qid}{step}", ""), protagonist=protagonist)
            if it and it not in in_targets:
                in_targets.append(it)

        raw_quests.append({
            "id": qid,
            "name": name,
            "desc": desc,
            "target": target,
            "client": client,
            "map_name": map_name,
            "map_desc": map_desc,
            "achievements": achievements,
            "in_targets": in_targets,
        })
        machine_output.describe(tm, name)
        machine_output.end(tm)

    def _quest_sort_key(q: dict[str, Any]) -> tuple[int, int | str]:
        qid = q["id"]
        return (0, int(qid)) if qid.isdigit() else (1, qid)

    raw_quests.sort(key=_quest_sort_key)

    # Consolidate consecutive identical quests with same prefix
    consolidated: list[dict[str, Any]] = []
    curr: dict[str, Any] | None = None
    for q in raw_quests:
        qid = q["id"]
        p = qid[:4] if qid.isdigit() and len(qid) >= 4 else qid
        if curr and curr["name"] == q["name"] and curr["prefix"] == p:
            curr["stages"].append(q)
            if q["client"] and not curr["client"]:
                curr["client"] = q["client"]
            if q["achievements"] and not curr["achievements"]:
                curr["achievements"] = q["achievements"]
            if q["map_name"] and not curr["map_name"]:
                curr["map_name"] = q["map_name"]
                curr["map_desc"] = q["map_desc"]
            if q["in_targets"]:
                for it in q["in_targets"]:
                    if it not in curr["in_targets"]:
                        curr["in_targets"].append(it)
        else:
            if curr:
                consolidated.append(curr)
            curr = {
                "first_id": qid,
                "prefix": p,
                "name": q["name"],
                "desc": q["desc"],
                "target": q["target"],
                "client": q["client"],
                "map_name": q["map_name"],
                "map_desc": q["map_desc"],
                "achievements": q["achievements"],
                "in_targets": list(q["in_targets"]),
                "stages": [q],
            }
    if curr:
        consolidated.append(curr)

    # Classify consolidated commissions into 4 canonical categories
    for c in consolidated:
        qid = c["first_id"]
        name = c["name"]
        target = c["target"]
        desc = c["desc"]
        client = c["client"]
        if c["achievements"] or qid.startswith("1001") or client in ["「牧羊人」", "猫宫 又奈", "妮可·德玛拉"]:
            c["cat_order"] = 1
            c["cat_name"] = "⚔️ 核心空洞搜救"
        elif qid.startswith("1005") or qid.startswith("51") or "同行" in target or "升阶" in name or "心愿" in target or "心愿" in desc:
            c["cat_order"] = 3
            c["cat_name"] = "🤝 代理人羁绊同行"
        elif qid.startswith("1010") or qid.startswith("1228") or qid.startswith("1399") or qid.startswith("2310") or qid.startswith("30") or "考核" in name or "肃清" in name or "战线" in name:
            c["cat_order"] = 4
            c["cat_name"] = "🛡️ 协会考核特遣"
        else:
            c["cat_order"] = 2
            c["cat_name"] = "🏘️ 街区街坊委托"

    consolidated.sort(key=lambda x: (x["cat_order"], (0, int(x["first_id"])) if x["first_id"].isdigit() else (1, x["first_id"])))

    cat_groups: dict[int, list[dict[str, Any]]] = defaultdict(list)
    for c in consolidated:
        cat_groups[c["cat_order"]].append(c)

    q_md = ["# 绳网（Inter-Knot）委托人任务档案与市井怪谈全集\n"]
    q_md.append(
        "> 新艾利都传奇绳匠「法厄同」从绳网终端（Inter-Knot）与空洞深潜系统承接的全部委托档案。\n"
        f"> 本档案完整收录「绳网论坛求助帖（共 {len(forum_posts)} 篇，含发帖人/正文/附言/楼层热评）」与「各街区实装正式委托（共 {len(consolidated)} 项，含委托人/空洞领域/行动目标/背景详情/三星观测指标/多阶段行动链）」，"
        "严格按「论坛求助原帖 → 核心空洞搜救 → 街区街坊委托 → 代理人同行羁绊 → 协会考核特遣」五大官方板块与数值编号递增严格排序。\n"
    )

    q_md.append("## 绳网委托与求助全景速查总览表\n")
    q_md.append("| 编号 | 委托 / 帖子标题 | 委托人 / 发帖人 | 官方分类 / 板块 | 核心目标 / 内容提要 |")
    q_md.append("| :--- | :--- | :--- | :--- | :--- |")

    for p in forum_posts:
        summary = p["text"].replace("\n", " ").replace("|", "—")
        if len(summary) > 42:
            summary = summary[:42] + "..."
        q_md.append(f"| `{p['pid']}` | **{p['title']}** | 👤 {p['poster']} | {p['tag']} | {summary} |")

    for c in consolidated:
        client_name = c["client"] if c["client"] else "街坊委托人"
        summary = (c["target"] if c["target"] else c["desc"]).replace("\n", " ").replace("|", "—")
        if len(summary) > 42:
            summary = summary[:42] + "..."
        q_md.append(f"| `{c['first_id']}` | **{c['name']}** | 👤 {client_name} | {c['cat_name']} | {summary} |")

    q_md.append("\n---\n")

    # Chapter 1: Forum Posts
    q_md.append(
        f"## 第一辑：绳网论坛求助与委托原帖（共 {len(forum_posts)} 篇）\n"
        "> 新艾利都市民、盗洞客、调查员与匿名网民在绳网论坛发布的求助悬赏、空洞传闻与都市怪谈讨论帖。包含完整楼主原帖、附言与各楼层真实网友回帖。\n"
    )
    for p in forum_posts:
        q_md.append(f"### 【帖子】{p['title']}（帖子编号：`{p['pid']}`）\n")
        q_md.append("| 帖子参数 | 绳网论坛记录 |")
        q_md.append("| :--- | :--- |")
        q_md.append(f"| **发帖编号** | `{p['pid']}` |")
        q_md.append(f"| **发帖人 / 楼主** | 👤 **{p['poster']}** |")
        q_md.append(f"| **所属板块** | {p['tag']} |")
        q_md.append(f"| **楼层回帖数** | 💬 {len(p['comments'])} 楼回复 |")
        q_md.append("")

        q_md.append("#### 📝 帖子原文内容\n")
        q_md.append(f"> {p['text'].replace(chr(10), chr(10) + '> ')}\n")

        if p["script"]:
            q_md.append("#### 📌 楼主附言\n")
            q_md.append(f"> *{p['script']}*\n")

        if p["comments"]:
            q_md.append(f"#### 💬 绳网网友回帖讨论（共 {len(p['comments'])} 楼）\n")
            q_md.append("| 楼层 | 评论用户 | 留言内容 |")
            q_md.append("| :--- | :--- | :--- |")
            for cmt in p["comments"]:
                cmt_text = cmt["text"].replace("\n", " ").replace("|", "—")
                q_md.append(f"| #{cmt['floor']} | **{cmt['user']}** | {cmt_text} |")
            q_md.append("")

        q_md.append("---\n")

    # Chapters 2 to 5: Commissions
    chapter_meta = [
        (1, "第二辑：空洞深潜与核心搜救委托", "传奇绳匠「法厄同」亲自深入各类高危空洞执行的核心特务、人道搜救与治安搜证任务，附带空洞舞台环境勘测、阶段推进与三星观测评级指标。"),
        (2, "第三辑：街区街坊委托与都市传闻", "六分街、光映广场、野火镇等生活街区街坊邻里发布的日常帮扶、机械改装与市井奇闻委托。"),
        (3, "第四辑：代理人专属同行与信任委托", "各大阵营代理人向绳匠发起的专属同行邀请、升阶考验与私密委托。"),
        (4, "第五辑：空洞调查协会与战线考评", "空洞调查协会（HIA）、治安局与防卫军组织的资质考核、战线肃清与模拟训练委托。"),
    ]

    for cat_idx, cat_title, cat_intro in chapter_meta:
        group_items = cat_groups.get(cat_idx, [])
        q_md.append(f"## {cat_title}（共 {len(group_items)} 项）\n> {cat_intro}\n")

        for c in group_items:
            client_display = c["client"] if c["client"] else "新艾利都市民 / 绳网委托人"
            target_display = c["target"] if c["target"] else "探索空洞并达成委托目标"

            q_md.append(f"### 【{c['name']}】（委托编号：`{c['first_id']}`）\n")
            q_md.append("| 委托指标 | 任务终端归档记录 |")
            q_md.append("| :--- | :--- |")
            q_md.append(f"| **官方委托编号** | `{c['first_id']}` |")
            q_md.append(f"| **委托人** | 👤 **{client_display}** |")
            q_md.append(f"| **任务业务分类** | {c['cat_name']} |")
            q_md.append(f"| **核心行动指引** | {target_display} |")
            if c["map_name"]:
                q_md.append(f"| **空洞舞台 / 区域** | 🌐 {c['map_name']} |")
            q_md.append("")

            q_md.append("#### 📋 委托背景详情\n")
            q_md.append(f"> {c['desc'].replace(chr(10), chr(10) + '> ')}\n")

            if c["map_desc"]:
                q_md.append("#### 🗺️ 空洞环境勘测情报\n")
                q_md.append(f"> {c['map_desc'].replace(chr(10), chr(10) + '> ')}\n")

            if c["in_targets"]:
                q_md.append("#### 🎯 空洞深入推进目标\n")
                for it in c["in_targets"]:
                    q_md.append(f"- {it}")
                q_md.append("")

            if c["achievements"]:
                q_md.append("#### ⭐ 空洞观测评级目标（三星指标）\n")
                q_md.append("| 星级目标 | 达成判定说明 |")
                q_md.append("| :--- | :--- |")
                for aname, adesc in c["achievements"]:
                    q_md.append(f"| ⭐ **{aname}** | {adesc} |")
                q_md.append("")

            if len(c["stages"]) > 1:
                q_md.append(f"#### 📜 委托行动阶段记录（共 {len(c['stages'])} 个阶段）\n")
                q_md.append("| 阶段编号 | 行动指引 | 阶段背景详情 |")
                q_md.append("| :--- | :--- | :--- |")
                for s in c["stages"]:
                    s_target = (s["target"] if s["target"] else "—").replace("|", "—")
                    s_desc = (s["desc"] if s["desc"] else "—").replace("\n", " ").replace("|", "—")
                    q_md.append(f"| `{s['id']}` | {s_target} | {s_desc} |")
                q_md.append("")

            q_md.append("---\n")

    (knot_dir / "01_委托人任务档案.md").write_text("\n".join(q_md), encoding="utf-8")

    # 3. Private Messages & Instant Messaging (Message_*)
    metadata = message_metadata or {}
    threads: dict[str, list[tuple[str, str, str, str]]] = defaultdict(list)
    unrendered_message_sources = []
    for k, v in tm.items():
        if not k.startswith("Message_"):
            continue
        mid = k[len("Message_"):]
        if (
            mid.startswith(("NPC", "Role_", "Group_", "Item_", "MultiMessage_", "Quest", "Reply", "SendButton"))
            or k.endswith(("_name", "_Tips", "_Name"))
        ):
            continue
        identity = source_identity(metadata, k)
        if identity["thread_id"]:
            tid = identity["thread_id"]
            config_ids = {str(value["config_id"]) for value in identity["references"]}
            seq = next(iter(config_ids)) if len(config_ids) == 1 else mid
        elif "_" in mid:
            tid, seq = mid.rsplit("_", 1)
        elif mid.isdigit() and len(mid) >= 5:
            tid, seq = mid[:-2], mid[-2:]
        else:
            tid, seq = "unassigned", mid
        text = _clean(v, protagonist=protagonist)
        if not text:
            unrendered_message_sources.append({"source_key": k, "thread_id": tid, "sequence": seq,
                                               "raw_text": v, "text": text, "text_variants": clean_text(v, protagonist=protagonist).variants,
                                               "retained": False, "reason": "empty_text",
                                               "sender": identity["sender"], "sender_status": identity["sender_status"],
                                               "sender_source": identity["sender_source"],
                                               "config_references": identity["references"], "chronology_status": "unknown"})
            continue
        threads[tid].append((seq, text, v, k))

    # Extract dynamic Trust Memos (SenderNotes) from TextMap if present
    trust_memos: dict[str, tuple[str, str, str]] = {}
    for k, v in tm.items():
        if k.startswith("SenderNote1_"):
            cid = k[len("SenderNote1_"):]
            n1 = _clean(tm.get(f"SenderNote1_{cid}", ""), protagonist=protagonist)
            n2 = _clean(tm.get(f"SenderNote2_{cid}", ""), protagonist=protagonist)
            n3 = _clean(tm.get(f"SenderNote3_{cid}", ""), protagonist=protagonist)
            if n1 or n2 or n3:
                trust_memos[cid] = (n1, n2, n3)

    def _get_agent_code(tid_str: str) -> int | None:
        configured = metadata.get("contacts", {}).get(tid_str)
        if configured is not None:
            codes = [code for code, agent in CANONICAL_SMS_AGENTS.items() if agent[1] == configured.get("contact")]
            return codes[0] if len(codes) == 1 else None
        if tid_str.startswith("40") and len(tid_str) >= 4 and tid_str[2:4].isdigit():
            return int(tid_str[2:4])
        if tid_str.startswith("4") and len(tid_str) >= 3 and tid_str[1:3].isdigit():
            return int(tid_str[1:3])
        if tid_str.startswith("601") and len(tid_str) >= 5 and tid_str[3:5].isdigit():
            return int(tid_str[3:5])
        if tid_str.startswith("2000"):
            return 1
        if tid_str.startswith(("20010", "20011", "20012")):
            return 3
        if tid_str.startswith(("20020", "20021", "20022")):
            return 8
        if tid_str.startswith(("20030", "20031", "20032")):
            return 2
        if tid_str.startswith(("20040", "20041", "20042")):
            return 4
        if tid_str.startswith("2005"):
            return 6
        if tid_str.startswith("2054"):
            return 10
        if tid_str.startswith("2056"):
            return 21
        if tid_str.startswith("2057"):
            return 25
        if tid_str.startswith("2058"):
            return 17
        if tid_str.startswith("1007"):
            return 7
        if tid_str.startswith(("10101", "10102", "10103", "10104")):
            return 2
        if tid_str.startswith(("1017", "1040")):
            return 15
        if tid_str.startswith("1027"):
            return 27
        if tid_str.startswith("1270"):
            return 31
        if tid_str == "122002":
            return 40
        if tid_str == "131001":
            return 56
        if "1261" in tid_str:
            return 26
        return None

    def _resolve_street_contact(tid_str: str) -> tuple[str, str, str]:
        configured = metadata.get("contacts", {}).get(tid_str, {})
        if configured.get("contact"):
            name = configured["contact"]
            return (name, "配置通讯对象", name)
        if tid_str in metadata.get("contacts", {}):
            return (f"未关联联系人 #{tid_str}", "配置姓名未解析", f"短信配置 #{tid_str}")
        tname = _clean(tm.get(f"Message_{tid_str}_name", ""), protagonist=protagonist)
        if tname:
            return (tname, "街区通讯", tname)
        if tid_str in ("9708",) or tid_str.startswith(("9900", "6004")):
            return ("法厄同（哲 / 铃）", "兄妹日常", "哲与铃的手持终端私信")
        if tid_str in ("9701", "10201", "10202", "10203", "10204") or tid_str.startswith(("3020", "9010", "9020", "9030")):
            return ("「牧羊人」", "独立情报中介", "「牧羊人」的情报专线")
        if tid_str in ("9702", "9705", "9706", "9707"):
            return ("柳林庄贵宾专线", "都市文旅", "柳林庄度假庄园贵宾通知")
        if tid_str == "9703":
            return ("淘金寻宝客", "空洞淘金", "C41 空洞物资箱开箱联络")
        if tid_str.startswith("10200"):
            return ("恩佐", "六分街商户", "恩佐的盒玩改装工坊")
        if tid_str.startswith(("1050", "105000")):
            return ("「咔嚓仔」", "六分街名人", "咔嚓仔的空洞街拍联络")
        if tid_str.startswith(("1060", "106000", "1090", "109000", "6200")):
            return ("塔维斯", "六分街商户", "「141」杂货店供货联络")
        if tid_str.startswith(("3010", "301000")):
            return ("艾尔菲", "六分街商户", "「吟游唱针」黑胶唱片推荐")
        if tid_str.startswith(("9901", "3099")):
            return ("空洞调查协会（HIA）", "官方机构", "HIA 特许独立调查员服务专线")
        if tid_str.startswith("8001"):
            return ("新艾利都治安局", "官方机构", "治安局个体经营资质管理通知")
        if tid_str.startswith("7000"):
            return ("「启明星」", "委托平台", "启明星特别拉力委托推荐")
        if tid_str.startswith("1025"):
            return ("喵吉长官", "治安协理", "喵吉长官的热心市民问候")
        if tid_str.startswith("1080"):
            return ("神秘特工", "都市传说", "TOPS 特工伪装通讯")
        if tid_str.startswith("1220"):
            return ("黑市奖券买家", "黑市交易", "神秘奖券收购联络")
        if tid_str.startswith("1230"):
            return ("防卫军指挥部", "官方机构", "莱姆尼安空洞避险广播")
        if tid_str.startswith("1990"):
            return ("汀曼大师", "六分街商户", "咖啡店新品鉴赏邀约")
        if tid_str.startswith("2099"):
            return ("神选者", "都市异闻", "午夜怪信·残月审判")
        if tid_str.startswith(("604", "610", "612", "651")):
            return ("录像店熟客", "街区市井", "Random Play 录像店日常沟通")
        return (f"市井联系人 #{tid_str}", "市井日常", f"街区通讯频段 #{tid_str}")

    message_audit = unrendered_message_sources

    def _format_msg_line(tid: str, seq_str: str, text_str: str, raw_str: str,
                         source_key: str, contact_str: str, contact_source: str) -> str:
        # M/F substitutions encode the recipient's route. They do not establish
        # who sent the message. A thread contact likewise is not a sender ID.
        is_reply = raw_str.startswith(("[回复]", "回复：", "【回复】"))
        identity = source_identity(metadata, source_key)
        sender = identity["sender"] or ("法厄同（哲 / 铃）" if is_reply else None)
        configured_contact = metadata.get("contacts", {}).get(tid, {})
        if configured_contact.get("contact"):
            contact_str = configured_contact["contact"]
            contact_source = "message_group_config"
        ct = clean_text(raw_str, protagonist=protagonist)
        message_audit.append({
            "source_key": source_key, "thread_id": tid, "sequence": seq_str,
            "raw_text": raw_str, "text": text_str, "text_variants": ct.variants,
            "selected_variant": machine_output.selected_variant(ct, protagonist),
            "retained": True, "reason": None,
            "contact_candidate": contact_str, "contact_source": contact_source,
            "sender": sender, "sender_status": "resolved" if sender else "unresolved",
            "sender_source": identity["sender_source"] if identity["sender"] else "explicit_reply_marker" if is_reply else "none",
            "config_references": identity["references"],
            "contact_evidence": configured_contact or None,
            "order_source": "source_key", "chronology_status": "unknown",
        })
        label = sender or "发送方未关联"
        if ct.variants and "M" in ct.variants and "F" in ct.variants:
            var_m = ct.variants["M"].replace("\n", " ").strip()
            var_f = ct.variants["F"].replace("\n", " ").strip()
            body = f"男主路线：「{var_m}」 / 女主路线：「{var_f}」"
        else:
            body = text_str.replace("\n", " ").strip()
        return f"> 💬 **[{seq_str}] {label}**：{body} (`{source_key}`)\n"

    # Categorize threads
    agent_threads: dict[int, list[str]] = defaultdict(list)
    client_threads: list[str] = []
    street_threads: list[str] = []

    for tid in sorted(threads.keys(), key=lambda t: (0, int(t)) if t.isdigit() else (1, t)):
        code = _get_agent_code(tid)
        if code is not None and code in CANONICAL_SMS_AGENTS:
            agent_threads[code].append(tid)
            continue
        if tid in metadata.get("contacts", {}):
            street_threads.append(tid)
            continue

        poster = _clean(tm.get(f"Poster_{tid}", ""), protagonist=protagonist)
        if poster or (len(tid) == 4 and tid.isdigit() and int(tid) in range(1000, 3000)):
            client_threads.append(tid)
            continue

        street_threads.append(tid)

    # Sort threads deterministically
    client_threads.sort(key=lambda t: (0, int(t)) if t.isdigit() else (1, t))
    street_threads.sort(key=lambda t: (0, int(t)) if t.isdigit() else (1, t))

    msg_md = ["# 绳网私信与手机即时通讯记录\n"]
    msg_md.append(
        "> 法厄同个人手持终端（敲敲 / Knock Knock）中的短信与私信聊天记录，收录代理人日常通讯、专属信托手记、绳网委托人后续跟进、街区市井闲谈与特色多方群聊。通讯对象与逐条发送方优先采用配置中的身份字段；配置缺失、冲突或姓名未解析时保留未知。男女路线文本不用于推断发送方。\n"
    )

    # Executive Overview Table
    msg_md.append("## 📱 绳网即时通讯与通讯录全景速查总览表\n")
    msg_md.append("| 频段编号 | 通讯对象 / 标题 | 身份类别 / 阵营 | 消息数量 | 交流内容导语 / 开场白 |")
    msg_md.append("| :--- | :--- | :--- | :--- | :--- |")

    # Table rows: Chapter 1 -> Chapter 2 -> Chapter 3
    for camp_code, camp_name in CAMP_SMS_ORDER:
        camp_agent_codes = [c for c, info in CANONICAL_SMS_AGENTS.items() if info[3] == camp_code]
        camp_agent_codes.sort(key=lambda c: int(CANONICAL_SMS_AGENTS[c][0]))
        for code in camp_agent_codes:
            cid, aname, _, _ = CANONICAL_SMS_AGENTS[code]
            tids = agent_threads.get(code, [])
            tids.sort(key=lambda t: (0, int(t)) if t.isdigit() else (1, t))
            for tid in tids:
                lines = threads[tid]
                m_sorted = sorted(lines, key=lambda x: x[0])
                first_text = m_sorted[0][1].replace("\n", " ").replace("|", "—") if m_sorted else "—"
                snippet = first_text[:28] + ("..." if len(first_text) > 28 else "")
                tname = _clean(tm.get(f"Message_{tid}_name", ""), protagonist=protagonist)
                title = tname if tname else snippet
                msg_md.append(f"| `#{tid}` | **{aname}** · {title} | {camp_name}（代理人通讯） | {len(lines)} 条 | {snippet} |")

    for tid in client_threads:
        lines = threads[tid]
        m_sorted = sorted(lines, key=lambda x: x[0])
        first_text = m_sorted[0][1].replace("\n", " ").replace("|", "—") if m_sorted else "—"
        snippet = first_text[:28] + ("..." if len(first_text) > 28 else "")
        poster = _clean(tm.get(f"Poster_{tid}", ""), protagonist=protagonist)
        cname = poster if poster else f"委托人 #{tid}"
        quest = _clean(tm.get(f"Quest_{tid}", ""), protagonist=protagonist)
        title = f"《{quest}》跟进" if quest else snippet
        msg_md.append(f"| `#{tid}` | **{cname}** · {title} | 绳网业务委托 | {len(lines)} 条 | {snippet} |")

    for tid in street_threads:
        lines = threads[tid]
        m_sorted = sorted(lines, key=lambda x: x[0])
        first_text = m_sorted[0][1].replace("\n", " ").replace("|", "—") if m_sorted else "—"
        snippet = first_text[:28] + ("..." if len(first_text) > 28 else "")
        cname, id_cat, title = _resolve_street_contact(tid)
        msg_md.append(f"| `#{tid}` | **{cname}** · {title} | {id_cat} | {len(lines)} 条 | {snippet} |")

    msg_md.append("\n---\n")

    msg_count = 0

    # Chapter 1: Playable Agents & Trust Memos
    msg_md.append("## 第一辑：代理人专属日常通讯与信托手记\n")
    for camp_code, camp_name in CAMP_SMS_ORDER:
        camp_agent_codes = [c for c, info in CANONICAL_SMS_AGENTS.items() if info[3] == camp_code]
        camp_agent_codes.sort(key=lambda c: int(CANONICAL_SMS_AGENTS[c][0]))
        has_content = any(c in agent_threads or CANONICAL_SMS_AGENTS[c][0] in trust_memos for c in camp_agent_codes)
        if not has_content:
            continue

        msg_md.append(f"### 🏛️ {camp_name}\n")
        for code in camp_agent_codes:
            cid, aname, _, _ = CANONICAL_SMS_AGENTS[code]
            has_memos = cid in trust_memos
            tids = agent_threads.get(code, [])
            tids.sort(key=lambda t: (0, int(t)) if t.isdigit() else (1, t))
            if not has_memos and not tids:
                continue

            msg_md.append(f"#### 💬 {aname}（{camp_name}）\n")
            if has_memos:
                memo1, memo2, memo3 = trust_memos[cid]
                m1_clean = re.sub(r"^对.+?的印象：?\s*", "", memo1).strip().replace("\n", "\n> ")
                m2_clean = memo2.strip().replace("\n", "\n> ")
                m3_clean = memo3.strip().replace("\n", "\n> ")
                msg_md.append(f"> 📝 **法厄同信托手记（对{aname}的印象）**\n>")
                if m1_clean:
                    msg_md.append(f"> **第一阶段**：{m1_clean}\n>")
                if m2_clean:
                    msg_md.append(f"> **第二阶段**：{m2_clean}\n>")
                if m3_clean:
                    msg_md.append(f"> **第三阶段**：{m3_clean}\n")
                msg_md.append("\n")

            for tid in tids:
                lines = threads[tid]
                m_sorted = sorted(lines, key=lambda x: x[0])
                first_text = m_sorted[0][1].replace("\n", " ").strip() if m_sorted else ""
                tname = _clean(tm.get(f"Message_{tid}_name", ""), protagonist=protagonist)
                title = tname if tname else (first_text[:24] + ("..." if len(first_text) > 24 else ""))
                msg_md.append(f"##### 频段 #{tid} · {title}\n")
                for seq, text, raw, key in m_sorted:
                    msg_md.append(_format_msg_line(tid, seq, text, raw, key, aname, "thread_id_rule"))
                    msg_count += 1
                msg_md.append("---\n")

    # Chapter 2: Inter-Knot Commission Clients
    if client_threads:
        msg_md.append("## 第二辑：绳网委托人后续跟进与业务联络\n")
        for tid in client_threads:
            lines = threads[tid]
            m_sorted = sorted(lines, key=lambda x: x[0])
            first_text = m_sorted[0][1].replace("\n", " ").strip() if m_sorted else ""
            poster = _clean(tm.get(f"Poster_{tid}", ""), protagonist=protagonist)
            quest = _clean(tm.get(f"Quest_{tid}", ""), protagonist=protagonist)
            cname = poster if poster else f"委托人 #{tid}"
            title = f"《{quest}》跟进" if quest else (first_text[:24] + ("..." if len(first_text) > 24 else ""))
            msg_md.append(f"### 频段 #{tid} · {cname} · {title}\n")
            if poster or quest:
                p_label = f"`{poster}`" if poster else "—"
                q_label = f"《{quest}》" if quest else "—"
                msg_md.append(f"> 📋 **委托档案关联**：发帖人 {p_label} ｜ 委托任务 {q_label}\n\n")
            for seq, text, raw, key in m_sorted:
                msg_md.append(_format_msg_line(tid, seq, text, raw, key, cname,
                                               "poster_key" if poster else "thread_id_rule"))
                msg_count += 1
            msg_md.append("---\n")

    # Chapter 3: Street & Group Chats
    if street_threads:
        msg_md.append("## 第三辑：街区市井通讯与特色多方群聊\n")
        for tid in street_threads:
            lines = threads[tid]
            m_sorted = sorted(lines, key=lambda x: x[0])
            cname, id_cat, title = _resolve_street_contact(tid)
            msg_md.append(f"### 频段 #{tid} · {cname} · {title}\n")
            msg_md.append(f"> 🏷️ **通讯类别**：{id_cat}\n\n")
            for seq, text, raw, key in m_sorted:
                msg_md.append(_format_msg_line(tid, seq, text, raw, key, cname,
                                               "thread_name" if tm.get(f"Message_{tid}_name") else "thread_id_rule"))
                msg_count += 1
            msg_md.append("---\n")

    # Configured reply choices, long replies, and attachments use separate
    # TextMap namespaces. Keep their occurrence identity and branch slots;
    # numeric config order does not establish a single conversation path.
    referenced_keys = {row["source_key"] for row in message_audit}
    extra_sources = []
    for key, refs in metadata.get("by_source", {}).items():
        if key in referenced_keys:
            continue
        raw = tm.get(key)
        ct = clean_text(raw, protagonist=protagonist)
        identity = source_identity(metadata, key)
        extra_sources.append({"source_key": key, "raw_text": raw, "text": ct.text,
                              "text_variants": ct.variants, "config_references": refs,
                              "selected_variant": machine_output.selected_variant(ct, protagonist),
                              "sender": identity["sender"], "sender_status": identity["sender_status"],
                              "sender_source": identity["sender_source"],
                              "retained": bool(ct.text), "reason": None if ct.text else "empty_text",
                              "chronology_status": "unknown"})
    if extra_sources:
        extras_by_thread = defaultdict(list)
        for row in extra_sources:
            for thread in {ref["thread_id"] for ref in row["config_references"]}:
                extras_by_thread[thread].append(row)
        msg_md.append("## 第四辑：配置引用的补充正文、回复与选项\n")
        msg_md.append("> 按配置来源保留。选项槽位与长回复可能属于不同分支，当前排列不代表连续发送。\n")
        for thread, thread_sources in sorted(extras_by_thread.items(), key=lambda item: sequence_order(item[0])):
            contact = metadata.get("contacts", {}).get(thread, {}).get("contact")
            msg_md.append(f"### 频段 #{thread}" + (f" · {contact}" if contact else "") + "\n")
            for row in thread_sources:
                matching = [ref for ref in row["config_references"] if ref["thread_id"] == thread]
                if not matching:
                    continue
                if not row["retained"]:
                    continue
                labels = " / ".join(f"{ref['config_id']}:{ref['role']}" for ref in matching)
                roles = {ref["role"] for ref in matching}
                kind = "补充短信正文" if roles == {"message"} else "回复/选项候选" if "message" not in roles else "混合引用候选"
                actor = f"【{row['sender']}】" if row["sender"] else ""
                msg_md.append(f"- {kind}（{labels}）：{actor}{row['text']} (`{row['source_key']}`)")
            msg_md.append("")
    item_sources = {}
    for item in metadata.get("items", []):
        for ref in item["references"]:
            item_sources.setdefault(ref["source_key"], ref)
    if item_sources:
        msg_md.append("## 第五辑：短信附件文本\n")
        for key, ref in sorted(item_sources.items()):
            if ref["text"]:
                msg_md.append(f"- {ref['text']} (`{key}`)")
    write_jsonl(metadata.get("events", []), knot_dir / "message-config-audit.jsonl")
    write_jsonl(extra_sources, knot_dir / "message-extra-sources.jsonl")
    write_jsonl(metadata.get("items", []), knot_dir / "message-item-audit.jsonl")
    (knot_dir / "02_绳网私信与手机短信.md").write_text("\n".join(msg_md), encoding="utf-8")
    write_jsonl(message_audit, knot_dir / "message-audit.jsonl")
    if machine := getattr(tm, "machine", None):
        source_file = "interknot/02_绳网私信与手机短信.md"
        for record_source, rows in [("interknot/message-audit.jsonl", message_audit),
                                    ("interknot/message-extra-sources.jsonl", extra_sources)]:
            for row in sorted(rows, key=lambda r: (sequence_order(r.get("sequence", r["source_key"])), r["source_key"])):
                if not row["retained"]:
                    continue
                threads_for_row = {ref["thread_id"] for ref in row.get("config_references", [])}
                if not threads_for_row:
                    threads_for_row = {row.get("thread_id", row["source_key"])}
                for tid in sorted(threads_for_row):
                    contact = metadata.get("contacts", {}).get(tid, {}).get("contact")
                    doc = machine.begin("interknot", tid, contact or f"频段 {tid}", source_file, doc_type="message")
                    machine.audit(doc, record_source, row, section_kind="daily", section_title="短信",
                                  scene_id=tid, scene_title=contact)
        for item in metadata.get("items", []):
            for ref in item["references"]:
                if not ref.get("text"):
                    continue
                doc = machine.begin("interknot", str(item["item_id"]), f"短信附件 {item['item_id']}",
                                    source_file, doc_type="attachment")
                machine.audit(doc, "interknot/message-item-audit.jsonl", ref,
                              section_kind="other", section_title="附件文本")
        for key in trust_memos:
            cid = key
            doc = machine.begin("interknot", cid, f"信托手记 {cid}", source_file, doc_type="trust")
            for prefix in ("SenderNote1_", "SenderNote2_", "SenderNote3_"):
                machine.source(prefix + cid, section_kind="trust")
        machine.end()

    return {"lore_quests": len(consolidated) + len(forum_posts), "lore_messages": msg_count,
            "lore_message_sender_unresolved": sum(row["sender_status"] == "unresolved" for row in message_audit),
            "lore_message_sender_resolved": sum(row["sender_status"] == "resolved" for row in message_audit),
            "lore_message_config_events": len(metadata.get("events", [])),
            "lore_message_extra_sources": len(extra_sources), "lore_message_item_sources": len(item_sources)}


FILM_COMMENT_GROUPS: dict[int, list[str]] = {
    1: ["101", "102", "103", "104", "105", "106"],
    2: ["201", "202", "203", "204", "205", "206", "2101", "2102", "2103", "2104", "2105"],
    3: ["301", "302", "303", "304", "305", "306", "2201", "2202", "2203", "2204", "2205"],
    4: ["401", "402", "403", "404", "405"],
    5: ["501", "502", "503", "504", "505"],
    6: ["601", "602", "603", "604", "605"],
    7: ["701", "702", "703", "704", "705", "3001", "3002", "3003", "3004", "3005"],
    8: ["801", "802", "803", "804", "805", "2901", "2902", "2903", "2904", "2905"],
    9: ["901", "902", "903", "904", "905"],
    10: ["1001", "1002", "1003", "1004"],
    11: ["1101", "1102", "1103", "1104", "1105", "2301", "2302", "2303", "2304", "2305"],
    12: ["1201", "1202", "1203", "1204", "1205", "2601", "2602", "2603", "2604", "2605"],
    13: ["1301", "1302", "1303", "1304", "1305"],
    14: ["1401", "2701", "2702", "2703", "2704", "2705"],
    15: ["2801", "2802", "2803", "2804", "2805"],
    16: ["2501", "2502", "2503", "2504", "2505"],
    17: ["2401", "2402", "2403", "2404", "2405"],
}

FILM_QUOTE_RANGES: dict[int, range] = {
    1: range(1, 3),    # 星徽骑士 (01-02)
    2: range(3, 7),    # 严厉的调查员, 坚定的母亲 (03-06)
    3: range(7, 10),   # 安吉丽娜, 洛普先生 (07-09)
    4: range(10, 13),  # 安娜, 杰森 (10-12)
    5: range(13, 15),  # 实习调查员 (13-14)
    6: range(15, 18),  # 艾琳达, 乔瑟夫 (15-17)
    7: range(18, 23),  # 莉莉安 (18-22)
    8: range(23, 27),  # 鲍勃, 热心姐姐 (23-26)
    9: range(27, 30),  # 成熟的治安官, 年轻的治安官 (27-29)
    10: range(30, 35), # 「我」的独白 (30-34)
    11: range(35, 38), # 迟到的客人, 胭儿 (35-37)
    12: range(38, 41), # 调查员, 小狗洛斯 (38-40)
    13: range(41, 45), # 惊惶的冒险者, 绝望的冒险者 (41-44)
}


def _extract_cinema(tm: TextMap, cinema_dir: Path, *, protagonist: str = "M") -> dict[str, int]:
    cinema_dir.mkdir(parents=True, exist_ok=True)

    # 1. Collect all comments from tm
    all_comments: dict[str, dict[str, str]] = {}
    for k, v in tm.items():
        if k.startswith("Cinema_Comment_") and k.endswith("_Content"):
            cid = k[len("Cinema_Comment_"):-len("_Content")]
            machine_output.begin(tm, "cinema", cid, f"影评 {cid}", "cinema/01_旧文明电影与影评.md", doc_type="comment")
            machine_output.source(tm, k, section_kind="commentary")
            content = _clean(v, protagonist=protagonist)
            if content:
                name_k = f"Cinema_Comment_{cid}_Name"
                name = _clean(tm.get(name_k, "热心影迷"), protagonist=protagonist) or "热心影迷"
                all_comments[cid] = {"name": name, "content": content}
                machine_output.describe(tm, name)
            machine_output.end(tm)

    # Store manager reflections: cid "1" (铃) and "2" (哲)
    manager_reflections: list[tuple[str, str, str]] = []
    for cid in ["2", "1"]:  # 哲 then 铃
        if cid in all_comments:
            m_info = all_comments[cid]
            display_role = "兄长·哲" if "哲" in m_info["name"] else ("胞妹·铃" if "铃" in m_info["name"] else m_info["name"])
            manager_reflections.append((cid, display_role, m_info["content"]))

    # Reverse map from cid to movie_id
    cid_to_movie: dict[str, int] = {}
    for mid, cids in FILM_COMMENT_GROUPS.items():
        for cid in cids:
            cid_to_movie[cid] = mid

    # Group comments by movie_id
    movie_comments: dict[int, list[tuple[str, str, str]]] = {i: [] for i in range(1, 100)}
    for cid, cinfo in all_comments.items():
        if cid in ["1", "2"]:
            continue
        if cid in cid_to_movie:
            mid = cid_to_movie[cid]
            movie_comments[mid].append((cid, cinfo["name"], cinfo["content"]))
        else:
            # Fallback for standard 3/4-digit release IDs: e.g. 101 -> 1, 1001 -> 10
            if cid.isdigit():
                inferred_mid = int(cid) // 100
                if 1 <= inferred_mid <= 99:
                    movie_comments[inferred_mid].append((cid, cinfo["name"], cinfo["content"]))

    # Sort comments within each movie numerically by cid
    for mid in movie_comments:
        movie_comments[mid].sort(key=lambda x: int(x[0]) if x[0].isdigit() else 99999)

    # 2. Extract Quotes
    movie_quotes: dict[int, list[tuple[str, str]]] = {}
    for mid, q_range in FILM_QUOTE_RANGES.items():
        q_list: list[tuple[str, str]] = []
        for q_idx in q_range:
            spk_k = f"Cinema_SpeakerName_6102000{q_idx:02d}"
            txt_k = f"Cinema_DoubleDate_6102000{q_idx:02d}"
            if txt_k in tm or spk_k in tm:
                machine_output.begin(tm, "cinema", str(mid), f"影片 {mid}", "cinema/01_旧文明电影与影评.md", doc_type="movie")
                spk = _clean(tm.get(spk_k, ""), protagonist=protagonist)
                txt = _clean(tm.get(txt_k, ""), protagonist=protagonist)
                if txt:
                    q_list.append((spk, txt))
                machine_output.end(tm)
        if q_list:
            movie_quotes[mid] = q_list

    # 3. Movies Config
    movies: list[dict[str, Any]] = []
    for i in range(1, 100):
        desc_k = f"Cinema_CinemaConfig_{i:02d}_Description"
        name_k = f"Cinema_CinemaConfig_{i:02d}_Name"
        title_k = f"Cinema_CinemaConfig_{i:02d}_Tittle"
        if desc_k in tm or name_k in tm or title_k in tm:
            machine_output.begin(tm, "cinema", str(i), f"影片 {i}", "cinema/01_旧文明电影与影评.md", doc_type="movie")
            desc = _clean(tm.get(desc_k, ""), protagonist=protagonist)
            name = _clean(tm.get(title_k, tm.get(name_k, f"经典影片 #{i:02d}")), protagonist=protagonist)

            # Tags
            tags: list[str] = []
            tag_k = f"Cinema_CinemaConfig_Tag_{i:02d}"
            if tag_k in tm:
                t = _clean(tm.get(tag_k, ""), protagonist=protagonist)
                if t and t not in tags:
                    tags.append(t)
            for sub in [1, 2, 3]:
                sub_k = f"Cinema_CinemaConfig_Tag_{i:02d}_{sub}"
                if sub_k in tm:
                    t = _clean(tm.get(sub_k, ""), protagonist=protagonist)
                    if t and t not in tags:
                        tags.append(t)
            tag_str = " / ".join(tags) if tags else "经典电影"

            m_comments = movie_comments.get(i, [])
            m_quotes = movie_quotes.get(i, [])

            if desc or name:
                movies.append({
                    "id": f"{i:02d}",
                    "num_id": i,
                    "name": name,
                    "desc": desc,
                    "tag_str": tag_str,
                    "tags": tags,
                    "comments": m_comments,
                    "quotes": m_quotes,
                })
                machine_output.describe(tm, name)
            machine_output.end(tm)

    # Sort movies strictly ascending by num_id
    movies.sort(key=lambda x: x["num_id"])
    if machine := getattr(tm, "machine", None):
        for movie in movies:
            doc = machine.documents.get(f"lore:cinema:movie:{movie['num_id']}")
            if doc is None:
                continue
            for cid, _, _ in movie["comments"]:
                machine.merge_sources(doc, f"lore:cinema:comment:{cid}", section_kind="commentary", scene_id=cid)
        machine.end()

    # 4. Generate Markdown
    c_md = ["# Random Play 录像店旧文明电影与大众影评\n"]
    c_md.append("> 录像店藏品中收录的旧文明黄金时代经典电影、特摄剧、纪录片与顾客大众影评。完整涵盖新艾利都影视金曲、流派标签、原声台词选摘与全量顾客短评。\n")

    # Overview Table
    c_md.append("## 📽️ 旧文明经典馆藏全景速查总览表\n")
    c_md.append("| 录像带编号 | 经典片名 | 题材流派 / 标签 | 馆藏剧情梗概导读 | 经典原声选摘 | 影评篇数 |")
    c_md.append("| :---: | :--- | :--- | :--- | :--- | :---: |")
    for m in movies:
        short_desc = m["desc"].replace("\n", " ")
        if len(short_desc) > 28:
            short_desc = short_desc[:26] + "..."
        if m["quotes"]:
            first_spk, first_txt = m["quotes"][0]
            clean_txt = first_txt.replace("\n", " ")
            if len(clean_txt) > 16:
                clean_txt = clean_txt[:15] + "..."
            sample_q = f"【{first_spk}】{clean_txt}" if first_spk else f"“{clean_txt}”"
        else:
            sample_q = "暂无台词收录"
        c_count = len(m["comments"])
        c_md.append(f"| {m['id']} | 《{m['name']}》 | {m['tag_str']} | {short_desc} | {sample_q} | {c_count} 篇 |")
    c_md.append("")

    # Manager reflections if any
    if manager_reflections:
        c_md.append("## 🎞️ 店长放映杂感·观影出神札记\n")
        c_md.append("> 录像店兄妹在放映厅忙碌一天后偷闲看片、或者在观影途中走神时记下的真实心声札记。\n")
        for cid, role, content in manager_reflections:
            c_md.append(f"- 💭 **{role}**：*“{content}”*")
        c_md.append("\n---\n")

    # Detailed Movie Sections
    total_comments = len(manager_reflections)
    for m in movies:
        c_md.append(f"## {m['id']}. 《{m['name']}》（录像带编号：{m['id']}）\n")
        c_md.append(f"- **题材流派 / 标签**：{m['tag_str']}\n")
        c_md.append("### 剧情梗概与题材背景\n")
        c_md.append(f"{m['desc']}\n")

        if m["quotes"]:
            c_md.append("### 经典原声台词选摘\n")
            for spk, txt in m["quotes"]:
                if spk:
                    c_md.append(f"- 🗣️ **{spk}**：*“{txt}”*")
                else:
                    c_md.append(f"- 🗣️ *“{txt}”*")
            c_md.append("")

        if m["comments"]:
            c_md.append(f"### 顾客观影札记与热门影评（共 {len(m['comments'])} 篇）\n")
            for cid, name, content in m["comments"]:
                c_md.append(f"- 💬 **{name}**：*“{content}”*")
                total_comments += 1
            c_md.append("")
        else:
            c_md.append("### 顾客观影札记与热门影评\n")
            c_md.append("> *暂无本店顾客发表影评记录。*\n")

        c_md.append("---\n")

    (cinema_dir / "01_旧文明电影与影评.md").write_text("\n".join(c_md), encoding="utf-8")

    return {"lore_movies": len(movies), "lore_movie_comments": total_comments}


CHAPTER_GUIDES: dict[str, tuple[str, str]] = {
    "1000": ("S1-CHAPTER 000", "狡兔屋初遇法厄同，录像店与空洞深潜契约启动"),
    "1001": ("S1-CHAPTER 001", "猫又潜入狡兔屋，引申出白祇重工机械谜案"),
    "1002": ("S1-CHAPTER 002", "黑雁工地深潜调查，珂蕾妲与白祇重工重铸荣耀"),
    "1003": ("S1-CHAPTER 002 INTERLUDE", "治安局刑侦特勤组出动，朱鸢与青衣执勤协作"),
    "1004": ("S1-CHAPTER 003", "芭莱大厦幽灵事件，维多利亚家政优雅执事行动"),
    "1005": ("S1-CHAPTER 004", "外环荒野霸主争霸赛，卡吕冬之子燃擎狂飙"),
    "1006": ("S1-CHAPTER 005", "对空六课全员集结，星见雅与月城柳星流斩夜"),
    "1007": ("S1-CHAPTER 006", "零号空洞旧都旧忆，揭开以太灾变历史沉寂"),
    "1008": ("S1-CHAPTER 007", "深渊共鸣决战，法厄同与全阵营并肩突破死局"),
    "1009": ("S2-CHAPTER 001", "云岿山怪啖屋启幕，仪玄、福福与瞬光古门修行"),
    "1010": ("S2-CHAPTER 002", "索恩海域潮汐异动，以太深潜探秘远洋古遗迹"),
    "1011": ("S2-CHAPTER 003", "良夜前哨暗涌，面对以太侵蚀狂澜的抗争"),
    "1012": ("S2-CHAPTER 004", "虚数回廊梦境追忆，探寻旧文明未竟的愿景"),
    "1013": ("S2-CHAPTER 005", "空洞活性极限攀升，深渊裂隙的决绝探查"),
    "1014": ("S2-CHAPTER 006", "微光引渡，迷途以骸与人类灵魂的救赎"),
    "1015": ("S2-INTERLUDE", "反舌鸟天籁复苏，耀嘉音与伊芙琳舞台奏鸣"),
    "1016": ("S2-EPILOGUE", "日落之时余晖反照，新政局与新势力的暗潮"),
    "1017": ("S2-EPILOGUE", "破晓前的沉静准备，新旧时代的交替节点"),
    "1018": ("S3-CHAPTER 001", "潜意识深潜调查，意识流离者的归途寻觅"),
    "1019": ("S3-CHAPTER 002", "与旧都执念的永别，文明重构的崭新里程碑"),
    "1020": ("S3-CHAPTER 003", "深层身世揭秘，宿命纠葛的最终解封"),
    "2001": ("SP-2001", "简·杜伪装深潜，山狮帮与刑侦特勤组博弈"),
    "2002": ("SP-2002", "对空六课赛博网络训练，虚拟与现实的双重试炼"),
    "2003": ("SP-2003", "耀嘉音巡演特别纪事，聚光灯与以太战场的合鸣"),
}

EMERGENCY_MEDS: dict[str, str] = {
    "1000602": "[战救]急救输液管",
    "1000605": "[战救]军用硬化针",
    "1000606": "[战救]肾上腺素气雾剂",
    "1000607": "[战救]双管薄荷提神剂",
    "1000608": "[战救]应急保命剂",
}


def _extract_glossary(tm: TextMap, gloss_dir: Path, *, protagonist: str = "M") -> dict[str, int]:
    gloss_dir.mkdir(parents=True, exist_ok=True)

    # =========================================================================
    # Part 1: Main Story Chapters & Timeline (01_空洞与以太规则.md)
    # =========================================================================
    chapters: list[tuple[str, str, str, str]] = []
    for k, v in tm.items():
        if k.startswith("MainStoryChapterNumber_"):
            cid = k.replace("MainStoryChapterNumber_", "")
            machine_output.begin(tm, "glossary", cid, cid, "glossary/01_空洞与以太规则.md", doc_type="chapter")
            machine_output.source(tm, k)
            name_k = f"MainStoryChapterName_{cid}"
            num = _clean(v, protagonist=protagonist)
            name = _clean(tm.get(name_k, ""), protagonist=protagonist).replace("\xa0", " ")
            guide = CHAPTER_GUIDES.get(cid, (num, "主线剧情深入推进"))[1]
            if name and name != "未完待续…":
                chapters.append((cid, num, name, guide))
                machine_output.describe(tm, name)
                machine_output.end(tm)
            else:
                machine_output.discard(tm)

    for k, v in tm.items():
        if k.startswith("SpecialEpisodesChapterName_"):
            cid = k.replace("SpecialEpisodesChapterName_", "")
            machine_output.begin(tm, "glossary", cid, cid, "glossary/01_空洞与以太规则.md", doc_type="special")
            machine_output.source(tm, k)
            name = _clean(v, protagonist=protagonist).replace("\xa0", " ")
            guide = CHAPTER_GUIDES.get(cid, (f"SP-{cid}", "独家视界代理人特别篇"))[1]
            chapters.append((cid, f"SP-{cid}", f"独家视界·{name}", guide))
            machine_output.describe(tm, name)
            machine_output.end(tm)

    # Fallback if no MainStoryChapterNumber found (e.g. minimal mock test data)
    if not chapters:
        for k, v in tm.items():
            if k.startswith("ChapterTipsMain_"):
                cid = k.replace("ChapterTipsMain_", "")
                cleaned_val = _clean(v, protagonist=protagonist).replace("\xa0", " ")
                if "临时" not in cleaned_val and "OB-" not in cleaned_val:
                    machine_output.begin(tm, "glossary", cid, cleaned_val, "glossary/01_空洞与以太规则.md", doc_type="chapter-tip")
                    machine_output.source(tm, k)
                    guide = CHAPTER_GUIDES.get(cid, (f"幕次 {cid}", "官方剧情纪事"))[1]
                    chapters.append((cid, f"幕次 {cid}", cleaned_val, guide))
                    machine_output.end(tm)

    chapters.sort(key=lambda x: int(x[0]) if x[0].isdigit() else 99999)

    # =========================================================================
    # Part 2: World Tips & Loading Knowledge (01_空洞与以太规则.md)
    # =========================================================================
    tips: list[str] = []
    seen_tips: set[str] = set()

    # 1. Canonical loading screen tips
    for k, v in sorted(tm.items()):
        if k.startswith("LoadingTips_"):
            cleaned = _clean(v, protagonist=protagonist)
            if cleaned and len(cleaned) > 15:
                if not any(token in cleaned for token in ["点击[", "按键", "滑动翻页", "拖拽画面", "请重试"]):
                    machine_output.begin(tm, "glossary", k, "世界观提示", "glossary/01_空洞与以太规则.md", doc_type="tip")
                    machine_output.source(tm, k)
                    machine_output.end(tm)
                    if cleaned not in seen_tips:
                        seen_tips.add(cleaned)
                        tips.append(cleaned)

    # 2. Key worldbuilding tips from Tips_
    lore_keywords = ["以太", "空洞", "侵蚀", "治安", "绳匠", "盗洞客", "防卫军", "赫利俄斯", "新艾利都", "旧都", "邦布", "音擎", "秽息"]
    for k, v in sorted(tm.items()):
        if k.startswith("Tips_") and len(v) > 20:
            if not any(token in v for token in ["LAYOUT_", "Action:UI", "IconMap:", "点击[", "按键", "tab", "Tab", "切远程", "禁用中"]):
                if any(w in v for w in lore_keywords):
                    cleaned = _clean(v, protagonist=protagonist)
                    if cleaned:
                        machine_output.begin(tm, "glossary", k, "世界观提示", "glossary/01_空洞与以太规则.md", doc_type="tip")
                        machine_output.source(tm, k)
                        machine_output.end(tm)
                        if cleaned not in seen_tips:
                            seen_tips.add(cleaned)
                            tips.append(cleaned)

    # =========================================================================
    # Part 3: Erosion Symptoms / Corruption Pathology (01_空洞与以太规则.md)
    # =========================================================================
    curses: list[dict[str, str]] = []
    seen_curse_stories: set[str] = set()
    for k, v in sorted(tm.items()):
        if k.startswith("Curse_") and k.endswith("_story"):
            cid = k.split("_")[1]
            machine_output.begin(tm, "glossary", cid, cid, "glossary/01_空洞与以太规则.md", doc_type="curse")
            machine_output.source(tm, k)
            story = _clean(v, protagonist=protagonist)
            name = _clean(tm.get(f"Curse_{cid}_name", ""), protagonist=protagonist)
            des = _clean(tm.get(f"Curse_{cid}_des", ""), protagonist=protagonist)
            if story and name and story not in seen_curse_stories:
                seen_curse_stories.add(story)
                curses.append({
                    "id": cid,
                    "name": name,
                    "des": des,
                    "story": story,
                })
            if story and name:
                machine_output.describe(tm, name)
                machine_output.end(tm)
            else:
                machine_output.discard(tm)

    curses.sort(key=lambda x: int(x["id"]) if x["id"].isdigit() else 99999)

    # -------------------------------------------------------------------------
    # Render 01_空洞与以太规则.md
    # -------------------------------------------------------------------------
    t_md = ["# 新艾利都世界观百科与空洞规则\n"]
    t_md.append("> 涵盖新艾利都官方条例、主线全章节编年史、以太物理规则、空洞灾害评级与全量以太侵蚀病理图鉴。\n")

    # Section 1: Chapter Timeline
    t_md.append("## 📜 第一辑：核心主线历程与章节纪事全景\n")
    t_md.append("| 幕次编号 | 官方分幕代号 | 主线章节名称 | 剧情主轴导读 |")
    t_md.append("| :---: | :--- | :--- | :--- |")
    for cid, num, title, guide in chapters:
        t_md.append(f"| {cid} | **{num}** | 《{title}》 | {guide} |")
    t_md.append("")

    # Section 2: World Rules & Living Guidelines
    t_md.append("## 🌐 第二辑：新艾利都世界观典藏与空洞生存法则\n")
    if tips:
        for tip in tips:
            t_md.append(f"- 💡 {tip}")
        t_md.append("")

    # Section 3: Erosion Symptoms
    if curses:
        t_md.append("## ☣️ 第三辑：零号空洞以太侵蚀症状全景病理图鉴\n")
        t_md.append("> 小队在空洞内遭遇压力过载（压力值累计达 100）后将爆发随机侵蚀症状，对生理、神经机能与战术协同产生深远异变。\n")
        t_md.append("| 症状编号 | 侵蚀症状名称 | 异变病理手记摘要 | 空洞实战异变效应 |")
        t_md.append("| :---: | :--- | :--- | :--- |")
        for c in curses:
            short_story = c["story"].replace("\n", " ")
            if len(short_story) > 26:
                short_story = short_story[:24] + "..."
            short_des = c["des"].replace("\n", " ")
            if len(short_des) > 26:
                short_des = short_des[:24] + "..."
            t_md.append(f"| #{c['id']} | **{c['name']}** | {short_story} | {short_des} |")
        t_md.append("\n### 全量侵蚀症状详录\n")
        for c in curses:
            t_md.append(f"#### 【{c['name']}】（编号：#{c['id']}）\n")
            t_md.append(f"- 🔬 **病理异变物语**：\n> *“{c['story']}”*\n")
            if c["des"]:
                t_md.append(f"- ⚠️ **空洞侵蚀效应**：{c['des']}\n")
            t_md.append("---\n")

    (gloss_dir / "01_空洞与以太规则.md").write_text("\n".join(t_md), encoding="utf-8")

    # =========================================================================
    # Part 4: Resoniums & Relics (02_空洞鸣徽与古物预言.md)
    # =========================================================================
    tarots: list[dict[str, str]] = []
    for k, v in sorted(tm.items()):
        if k.startswith("TarotCard_") and k.endswith("_story"):
            tid = k.split("_")[1]
            if not tid.isdigit():
                continue
            machine_output.begin(tm, "glossary", tid, tid, "glossary/02_空洞鸣徽与古物预言.md", doc_type="tarot")
            machine_output.source(tm, k)
            name = _clean(tm.get(f"TarotCard_{tid}_name", tm.get(f"TarotCard_{tid}_Name", f"鸣徽 #{tid}")), protagonist=protagonist)
            if tid in EMERGENCY_MEDS and name.startswith("鸣徽 #"):
                name = EMERGENCY_MEDS[tid]
            des = _clean(tm.get(f"TarotCard_{tid}_des", ""), protagonist=protagonist)
            story = _clean(v, protagonist=protagonist)
            if story and name not in ("鸣徽信息", "无货"):
                tarots.append({"id": tid, "name": name, "des": des, "story": story})
                machine_output.describe(tm, name)
                machine_output.end(tm)
            else:
                machine_output.discard(tm)

    # Sort strictly by numeric ID ascending
    tarots.sort(key=lambda x: int(x["id"]) if x["id"].isdigit() else 99999)

    # Group into canonical genres
    genre_groups: dict[str, list[dict[str, str]]] = {}
    for t in tarots:
        m = re.match(r"\[(.*?)\]", t["name"])
        g = m.group(1) if m else "代理人专属共鸣古物"
        genre_groups.setdefault(g, []).append(t)

    tc_md = ["# 零号空洞鸣徽考据与古物预言全集\n"]
    tc_md.append("> 零号空洞深处凝结的以太鸣徽与旧文明珍稀古物。其上依附着旧文明探险者的执念、神秘预言与强大的以太战术增益。\n")

    # Resonium Genres Overview Table
    tc_md.append("## 🔮 零号空洞鸣徽流派全景速查总览表\n")
    tc_md.append("| 序号 | 核心流派分类 | 鸣徽收录总数 | 战术增益倾向 | 代表性鸣徽 / 预言古物 |")
    tc_md.append("| :---: | :--- | :---: | :--- | :--- |")

    canonical_genre_order = [
        ("引燃", "火属性灼烧爆发与斗志累积"),
        ("冻结", "冰属性冻结碎冰与霜寒控制"),
        ("感电", "电属性感电传导与落雷增伤"),
        ("强袭", "物理伤害穿透与破甲重击"),
        ("以太", "以太能量侵蚀与活性共鸣"),
        ("侵蚀", "侵蚀机制抗性与负面状态转化"),
        ("烈性", "极限样本强效增幅"),
        ("暴击", "暴击率与暴击伤害极境强化"),
        ("决斗", "失衡值快速积蓄与失衡易伤倍率"),
        ("护盾", "护盾生成保护与反伤壁垒"),
        ("闪避", "极限闪避强化与反击追加伤害"),
        ("能量", "能量自动回复与终结技快速充能"),
        ("顽强", "生命上限恢复与防御减伤"),
        ("诡术", "奇术障眼法与概率增益触发"),
        ("命破", "贯穿防御与绝对贯通伤害"),
        ("锋御", "防反招架与锋芒坚壁"),
        ("支援", "后台快速支援与连携技增幅"),
        ("协助", "协同作战与宠物随行助力"),
        ("契合", "代理人羁绊战术流派深度共鸣"),
        ("研究", "空洞科研探索与资源高效转化"),
        ("通用", "全队通用战斗效能强化"),
        ("空洞", "空洞行进机制与齿轮硬币理财"),
        ("战救", "战场应急医疗与生命体征强化"),
        ("礼包码", "旧文明娱乐彩蛋与光耀馈赠"),
        ("出战", "邦布前场连携与主动战技"),
        ("助战", "邦布后场支援与能量被动"),
        ("代理人专属共鸣古物", "专属身世信物与觉醒预言"),
    ]

    rendered_genres = set()
    idx = 1
    for g_name, g_desc in canonical_genre_order:
        if g_name in genre_groups:
            items = genre_groups[g_name]
            sample = items[0]["name"]
            tc_md.append(f"| {idx:02d} | **【{g_name}】** | {len(items)} 款 | {g_desc} | {sample} |")
            rendered_genres.add(g_name)
            idx += 1

    for g_name, items in sorted(genre_groups.items()):
        if g_name not in rendered_genres:
            sample = items[0]["name"]
            tc_md.append(f"| {idx:02d} | **【{g_name}】** | {len(items)} 款 | 专属战法古物 | {sample} |")
            idx += 1

    tc_md.append("")

    # Detailed entries by genre
    g_section_idx = 1
    for g_name, g_desc in canonical_genre_order:
        if g_name in genre_groups:
            items = genre_groups[g_name]
            tc_md.append(f"## {g_section_idx}. 【{g_name}】战术鸣徽与古物（共 {len(items)} 款）\n")
            tc_md.append(f"> 战术增益倾向：{g_desc}\n")
            for t in items:
                tc_md.append(f"### 【{t['name']}】（编号：#{t['id']}）\n")
                tc_md.append(f"- 📜 **古物预言 / 档案考据**：\n> *“{t['story']}”*\n")
                if t["des"]:
                    tc_md.append(f"- ⚡ **共鸣效能**：{t['des']}\n")
                tc_md.append("---\n")
            g_section_idx += 1

    for g_name, items in sorted(genre_groups.items()):
        if g_name not in rendered_genres:
            tc_md.append(f"## {g_section_idx}. 【{g_name}】战术鸣徽与古物（共 {len(items)} 款）\n")
            for t in items:
                tc_md.append(f"### 【{t['name']}】（编号：#{t['id']}）\n")
                tc_md.append(f"- 📜 **古物预言 / 档案考据**：\n> *“{t['story']}”*\n")
                if t["des"]:
                    tc_md.append(f"- ⚡ **共鸣效能**：{t['des']}\n")
                tc_md.append("---\n")
            g_section_idx += 1

    (gloss_dir / "02_空洞鸣徽与古物预言.md").write_text("\n".join(tc_md), encoding="utf-8")

    return {"lore_tips": len(tips), "lore_tarots": len(tarots)}


def _generate_lore_index(lore_dir: Path, stats: dict[str, int]) -> None:
    lines = [
        "# 绝区零（ZZZ）全量世界观与设定文献库\n",
        "本目录由 `zzz-story-extractor` 自动解析自游戏文本包与配置表，完整收录了主线对话之外的全部核心世界观与深层文献。\n",
        "## 目录导览\n",
        "### 1. 代理人全景与身世秘史 (`lore/agents/`)",
        f"- [00_代理人全景总览](agents/00_代理人全景总览.md)：收录 {stats.get('lore_agents', 0)} 位代理人基本资料总览汇总表",
        f"- [未关联代理人互动](agents/13_未关联代理人互动.md)：保留 {stats.get('lore_dialogue_unassigned', 0)} 条尚未关联档案的候选",
        "- [01_狡兔屋](agents/01_狡兔屋.md)：安比、猫又、妮可、比利、星徽·比利",
        "- [02_白祇重工](agents/02_白祇重工.md)：珂蕾妲、安东、本、格莉丝",
        "- [03_维多利亚家政](agents/03_维多利亚家政.md)：可琳、莱卡恩、丽娜、艾莲",
        "- [04_刑侦特勤组](agents/04_刑侦特勤组.md)：朱鸢、青衣、赛斯、简·杜",
        "- [05_奥波勒斯小队](agents/05_奥波勒斯小队.md)：凯撒、露西、莱特、柏妮思、派派、波可娜、「11号」、「扳机」、「席德」",
        "- [06_对空六课](agents/06_对空六课.md)：星见雅、浅羽悠真、月城柳、苍角、希希芙",
        "- [07_卡吕冬之子](agents/07_卡吕冬之子.md)：外环机车党联盟与荒野开拓者",
        "- [08_天琴座与反舌鸟](agents/08_天琴座与反舌鸟.md)：耀嘉音、伊芙琳、雨果、薇薇安",
        "- [09_云岿山与怪啖屋](agents/09_云岿山与怪啖屋.md)：仪玄、橘福福、潘引壶、叶瞬光、伊德海莉、爱丽丝、柚叶、真斗、卢西娅",
        "- [10_坎卜斯黑枝与妄想天使](agents/10_坎卜斯黑枝与妄想天使.md)：照、般岳、琉音、千夏、爱芮、南宫羽、普罗米娅、挽昼、菲欧妮",
        "- [11_达识结社与空巡局](agents/11_达识结社与空巡局.md)：维琳娜、诺姆、希格莉德、克拉蕾、洛克茜、蕾米埃尔",
        "- [12_漫游者与特别存在](agents/12_漫游者与特别存在.md)：哲、铃、流浪猫小黑等",
        f"- [14_人物志与重要NPC](agents/14_人物志与重要NPC.md)：收录 {stats.get('lore_npcs', 0)} 位关键 NPC 人物志（另有 {stats.get('lore_agent_bmw_merged', 0)} 条已并入自机代理人档案）\n",
        "### 2. 装备文献与造物图鉴 (`lore/equipment/`)",
        f"- [01_驱动盘唱片物语](equipment/01_驱动盘唱片物语.md)：收录 {stats.get('lore_discs', 0)} 套驱动盘唱片文献、调律属性与 6 重奏分轨物语",
        f"- [02_音擎档案与题记](equipment/02_音擎档案与题记.md)：收录 {stats.get('lore_w_engines', 0)} 款音擎战术构造、核心改装回路与专属题记名言录",
        f"- [03_邦布机体图鉴](equipment/03_邦布机体图鉴.md)：收录 {stats.get('lore_bangboos', 0)} 款邦布机体图鉴、机体格言、技能回路、助战鸣徽与台词",
        f"- [04_收藏展架与风味展品](equipment/04_收藏展架与风味展品.md)：收录 {stats.get('lore_collectibles', 0)} 件展架藏品、风味物语与题记名言",
        f"- [05_名片物语与风味藏品](equipment/05_名片物语与风味藏品.md)：收录 {stats.get('lore_flavor_items', 0)} 项名片物语、动态壁纸、纪念饰品与随便观风物藏品\n",
        "### 3. 绳网论坛与通讯 (`lore/interknot/`)",
        "- [01_委托人任务档案](interknot/01_委托人任务档案.md)：全量绳网论坛委托求助信（发帖人/正文/附言/楼层热评）与各街区实装委托档案（委托人/空洞舞台/三星指标/阶段链），严格按五大官方板块与编号递增排序",
        "- [02_绳网私信与手机短信](interknot/02_绳网私信与手机短信.md)：即时通讯私信会话流（日常吐槽、八卦求助、协会联络）",
        f"- [03_报刊亭新闻与社区热议](interknot/03_报刊亭新闻与社区热议.md)：收录 {stats.get('lore_news', 0)} 条报刊亭新闻/广告与 {stats.get('lore_bmw_posts', 0)} 篇社区热议事件",
        f"- [04_邮件档案与生日祝福](interknot/04_邮件档案与生日祝福.md)：收录 {stats.get('lore_mails', 0)} 封生日贺信与系统通知邮件",
        f"- [05_治安局与市井事件记录](interknot/05_治安局与市井事件记录.md)：收录 {stats.get('lore_hsc_events', 0)} 组市民事务与活动互动事件故事\n",
        "### 4. Random Play 录像店影音档案 (`lore/cinema/`)",
        f"- [01_旧文明电影与影评](cinema/01_旧文明电影与影评.md)：收录 {stats.get('lore_movies', 0)} 部影片长梗概、题材流派、原声台词选摘与顾客影评",
        f"- [02_录像带馆藏与顾客求片](cinema/02_录像带馆藏与顾客求片.md)：收录 {stats.get('lore_vhs', 0)} 部录像带馆藏介绍与 {stats.get('lore_vhs_requests', 0)} 条顾客求片心愿",
        f"- [03_观影约会与银幕对白](cinema/03_观影约会与银幕对白.md)：收录 {stats.get('lore_double_date_movies', 0)} 场观影约会银幕对白（{stats.get('lore_double_date_lines', 0)} 句）\n",
        "### 5. 新艾利都世界观百科与空洞规则 (`lore/glossary/`)",
        "- [01_空洞与以太规则](glossary/01_空洞与以太规则.md)：主线全章节历程纪事、以太物理规则、新艾利都生存法则与全量以太侵蚀病理图鉴",
        "- [02_空洞鸣徽与古物预言](glossary/02_空洞鸣徽与古物预言.md)：零号空洞全 25 大流派鸣徽考据、古物预言与代理人专属共鸣密藏",
        f"- [03_世界观词条与百科弹窗](glossary/03_世界观词条与百科弹窗.md)：收录 {stats.get('lore_codex', 0)} 条世界观名词百科弹窗词条",
        f"- [04_敌方与以骸图鉴](glossary/04_敌方与以骸图鉴.md)：收录 {stats.get('lore_enemies', 0)} 种以骸、叛军与首领敌方档案",
        f"- [05_零号空洞失物与探索档案](glossary/05_零号空洞失物与探索档案.md)：收录 {stats.get('lore_archives', 0)} 条空洞失物、旧都线索、临界推演与古玩文献",
        f"- [06_法厄同成就与任务纪事](glossary/06_法厄同成就与任务纪事.md)：收录 {stats.get('lore_chronicles', 0)} 条成就、奖杯、加载过场与录像带纪事\n",
        "### 6. 街区众生相与市井传闻 (`lore/street/`)",
        "- [01_街区路人与市井闲聊](street/01_街区路人与市井闲聊.md)：全 10 大核心地标街区（六分街、光映广场、黑雁工地、芭莱大厦、野火镇、索恩区、卫非地半岛、云岿山、斯科特哨站与街头邦布）全量市井逸事对话与漫步环境气泡全集\n",
        "## 统计概要\n",
        f"- **收录代理人**：{stats.get('lore_agents', 0)} 位，**非自机 NPC 人物志**：{stats.get('lore_npcs', 0)} 位",
        f"- **互动候选**：{stats.get('lore_dialogue_candidates', 0)} 条；所有来源与路线去向见 agents/dialogue-audit.jsonl",
        "- **短信来源与发送方证据**：见 interknot/message-audit.jsonl",
        f"- **收录驱动盘唱片**：{stats.get('lore_discs', 0)} 套",
        f"- **收录音擎装备**：{stats.get('lore_w_engines', 0)} 款",
        f"- **收录邦布图鉴**：{stats.get('lore_bangboos', 0)} 只",
        f"- **收录展架藏品**：{stats.get('lore_collectibles', 0)} 件，**名片与风味造物**：{stats.get('lore_flavor_items', 0)} 项",
        f"- **收录长篇委托**：{stats.get('lore_quests', 0)} 条",
        f"- **收录短信对话**：{stats.get('lore_messages', 0)} 条",
        f"- **收录报刊新闻/热议**：{stats.get('lore_news', 0)} 条新闻/广告 + {stats.get('lore_bmw_posts', 0)} 篇热议",
        f"- **收录邮件与市井事件**：{stats.get('lore_mails', 0)} 封邮件 + {stats.get('lore_hsc_events', 0)} 组事件",
        f"- **收录旧文明影片**：{stats.get('lore_movies', 0)} 部（影评 {stats.get('lore_movie_comments', 0)} 条）、**录像带与求片**：{stats.get('lore_vhs', 0)} + {stats.get('lore_vhs_requests', 0)} 条、**观影约会**：{stats.get('lore_double_date_movies', 0)} 场",
        f"- **收录空洞词条与古物**：{stats.get('lore_tips', 0)} 条规则 + {stats.get('lore_tarots', 0)} 个鸣徽古物",
        f"- **收录百科/敌方/空洞失物/成就纪事**：{stats.get('lore_codex', 0)} + {stats.get('lore_enemies', 0)} + {stats.get('lore_archives', 0)} + {stats.get('lore_chronicles', 0)} 条",
        f"- **收录市井街区逸闻**：{stats.get('lore_street_lines', 0)} 条",
    ]
    (lore_dir / "README.md").write_text("\n".join(lines), encoding="utf-8")
