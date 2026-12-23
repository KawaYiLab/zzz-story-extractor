"""Reviewed alias and faction tables used by agent and equipment records."""

from __future__ import annotations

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
    "partnersunna": "1491",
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

# Canonical in-game Camp mapping (enum camp and camp group // 100)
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
