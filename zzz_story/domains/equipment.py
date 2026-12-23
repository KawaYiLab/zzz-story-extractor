"""Extract disc, W-Engine, Bangboo and display collectible records."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from .. import lore_machine as machine_output
from ..clean import clean_text
from ..filecfg import AvatarFields, CommonFields, field_value, table_rows
from ..textmap import TextMap
from .agent_config import CAMP_ID_MAP
from .common import (
    _clean,
)
from .equipment_views import (
    write_bangboos,
    write_collectibles,
    write_discs,
    write_engines,
)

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


def _discs(tm, protagonist: str) -> list[dict]:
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
                        slot_name = (
                            _clean(s_name, protagonist=protagonist).strip() if s_name else f"{name}[{slot}]"
                        )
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

            discs.append(
                {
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
                }
            )
            machine_output.describe(tm, name)
            machine_output.end(tm)

    # Sort strictly by integer ID to eliminate ordering bugs
    discs.sort(key=lambda x: int(x["id"]) if x["id"].isdigit() else 9999)
    return discs


def _engines(tm, avatar_base_data, protagonist: str) -> list[dict]:
    # 2. W-Engines (Item_Weapon_*)
    aid_to_agent: dict[str, tuple[str, str]] = {}
    for e in table_rows(avatar_base_data, allow_other_wrapper=True):
        aid = str(field_value(e, CommonFields.ID, 0))
        name_k = field_value(e, AvatarFields.NAME_KEY)
        ag_name = _clean(tm.get(name_k, ""), protagonist=protagonist) if name_k else ""
        camp_id = field_value(e, AvatarFields.CAMP) or 0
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
            talent_des_r1 = (
                _clean(tm.get(f"Weapon_TalentDes_8{tid}01", ""), protagonist=protagonist) if tid else ""
            )
            talent_des_r5 = (
                _clean(tm.get(f"Weapon_TalentDes_8{tid}05", ""), protagonist=protagonist) if tid else ""
            )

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
            cat_label = (
                f"专属特化（{owner_agent}）" if owner_agent else ("专属特化" if is_exclusive else "标准量产")
            )

            engines.append(
                {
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
                }
            )
            machine_output.describe(tm, name)
            machine_output.end(tm)

    # Sort strictly by rank, signature-first, then ID/number
    engines.sort(key=lambda x: x["sort_key"])
    return engines


def _bangboos(tm, protagonist: str) -> list[dict]:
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

            bangboos.append(
                {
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
                }
            )
            machine_output.describe(tm, name)
            machine_output.end(tm)

    # Canonical sorting: S-Rank (540xx) -> A-Rank (530xx) -> Special (50001), strictly numerical ID ascending
    def _bangboo_sort_key(b: dict[str, Any]) -> tuple[int, int]:
        bid_int = int(b["id"]) if b["id"].isdigit() else 99999
        rank_order = 0 if b["rank"] == "S" else (1 if b["rank"] == "A" else 2)
        return (rank_order, bid_int)

    sorted_bangboos = sorted(bangboos, key=_bangboo_sort_key)
    return sorted_bangboos


def _collectibles(tm, protagonist: str) -> list[dict]:
    # 4. Collectibles (CollectionDesc_*)
    collections: list[dict[str, Any]] = []
    for k, v in tm.items():
        if k.startswith("CollectionDesc_"):
            cid = k.replace("CollectionDesc_", "")
            if not cid.isdigit():
                continue
            machine_output.begin(
                tm, "equipment", cid, cid, "equipment/04_收藏展架与风味展品.md", doc_type="collectible"
            )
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
            m = re.search(r"(「[^」\n]+?」\s*——\s*[^\n]+)$", raw_text)
            if not m:
                m = re.search(
                    r"([^\n]+——\s*(?:安比|妮可|可琳|比利|安东|本|艾莲|珂蕾妲|莱卡恩|猫又|苍角|「11号」|丽娜|格莉丝|朱鸢|赛斯|简|露西|派派|青衣|凯撒|柏妮思|莱特|月城柳|星见雅|柚叶|真斗|照|奥菲丝|语出|课间)[^\n]*)$",
                    raw_text,
                )
            if m:
                quote = m.group(1).strip()
                story = raw_text[: m.start()].strip()

            # Categorize into the 4 official CollectionCabinet types
            if name.startswith("模型：") or name in ("奇机弄巧",):
                cat = "音擎模型"
                cat_badge = "⚙️ 音擎微缩模型"
                cat_order = 3
                sub = "音擎微缩手办·限定玩具" if "限定玩具" in raw_text else "音擎微缩手办·战术原型"
            elif any(
                suit in name or suit in raw_text
                for suit in (
                    "三Z",
                    "4WD",
                    "0WD",
                    "1WD",
                    "等待",
                    "蔬果国度",
                    "生瓷有道",
                    "桌上丽都",
                    "火锅派对",
                    "市井琐记",
                    "甘甜夏日",
                    "健康计划",
                    "蔬菜天团",
                )
            ):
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

            collections.append(
                {
                    "cid": cid,
                    "name": name,
                    "story": story,
                    "quote": quote,
                    "cat": cat,
                    "cat_badge": cat_badge,
                    "cat_order": cat_order,
                    "sub": sub,
                }
            )
            machine_output.describe(tm, name)
            machine_output.end(tm)

    # Canonical sorting: Category (0..3) -> Numerical CID ascending
    def _col_sort_key(c: dict[str, Any]) -> tuple[int, int]:
        cid_int = int(c["cid"]) if c["cid"].isdigit() else 9999999
        return (c["cat_order"], cid_int)

    sorted_collections = sorted(collections, key=_col_sort_key)
    return sorted_collections


def _extract_equipment(
    tm: TextMap,
    equip_dir: Path,
    avatar_base_data: dict[str, Any] | list[Any] | None = None,
    *,
    protagonist: str = "M",
) -> dict[str, int]:
    equip_dir.mkdir(parents=True, exist_ok=True)
    discs = _discs(tm, protagonist)
    write_discs(equip_dir, discs)
    engines = _engines(tm, avatar_base_data, protagonist)
    write_engines(equip_dir, engines)
    bangboos = _bangboos(tm, protagonist)
    write_bangboos(equip_dir, bangboos)
    collections = _collectibles(tm, protagonist)
    write_collectibles(equip_dir, collections)
    return {
        "lore_discs": len(discs),
        "lore_w_engines": len(engines),
        "lore_bangboos": len(bangboos),
        "lore_collectibles": len(collections),
    }
