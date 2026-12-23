"""Message contacts inferred from configured identities and reviewed aliases."""

from __future__ import annotations

from .common import (
    _clean,
)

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


def agent_code(tid_str: str, metadata: dict) -> int | None:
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


def street_contact(tid_str: str, tm, metadata: dict, protagonist: str) -> tuple[str, str, str]:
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
    if tid_str in ("9701", "10201", "10202", "10203", "10204") or tid_str.startswith(
        ("3020", "9010", "9020", "9030")
    ):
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
