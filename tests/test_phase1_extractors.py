"""Unit tests for Phase 1 dialogue recovery and lore_extra extractors."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

from zzz_story.content import classify_key
from zzz_story.extract import extract
from zzz_story.extras import ExtraStats
from zzz_story.filecfg import PHASE1_TABLE_FIELDS
from zzz_story.keys import parse_key, parse_tl_main_key
from zzz_story.lore import _extract_agents, extract_lore
from zzz_story.lore_extra import (
    extract_cinema_extra,
    extract_equipment_extra,
    extract_glossary_codex,
    extract_interknot_extra,
    extract_npc_profiles,
)
from zzz_story.speakers import SpeakerIndex, SpeakerInfo, SpeakerStats
from zzz_story.street_dialogue import street_source
from zzz_story.textmap import TextMap

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.check_mcp_lore_sources import check as check_lore_sources  # noqa: E402


def _write_json(path: Path, payload: object) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    return path


def _avatar(aid: int, code: str = "anbi", name_key: str = "AvatarAnbi", full_key: str = "") -> dict:
    row = {
        "PFOAJKNPCHL": aid,
        "HAKHHHCAENA": name_key,
        "FEKFJBFGANO": code,
        "OOOHMBMDLBI": 1,
    }
    if full_key:
        row["JGHFBBCBBBA"] = full_key
    return row


@pytest.mark.parametrize(
    "key,chapter,family,scene",
    [
        ("TL_C30_ChatPlus_1721000010_01", "Chapter210", "ChatPlus", "1721000010"),
        ("TL_C30_ChatPlus_Eavesdrop_01_01", "Chapter210", "ChatPlus", "Eavesdrop_01"),
        ("TL_C31_1722000010_01", "Chapter220", "Timeline", "1722000010"),
        ("TL_C31_Explosion_02_010", "Chapter220", "Timeline", "Explosion_02"),
        ("TL_C32_MR1_1_StealthAreaYoukai_010", "Chapter230", "Timeline", "MR1_1_StealthAreaYoukai"),
        ("TL_Csr_C23_1613000010_01", "Chapter130", "Timeline", "Csr_1613000010"),
        ("TL_TL_C29_002_010", "Chapter190", "Timeline", "TL_002"),
        ("TL_Csr_MainStroy_Chap025_50001_01", "Chapter025", "Timeline", "Chap025_50001"),
    ],
)
def test_tl_main_key_parsing(key, chapter, family, scene):
    parsed = parse_tl_main_key(key)
    assert parsed is not None
    assert parsed.family == family
    assert parsed.chapter_token == chapter
    assert parsed.scene == scene
    assert parse_key(key) == parsed


@pytest.mark.parametrize(
    "key,domain,family",
    [
        ("TL_S3Branch_1101_01", "activity", "Timeline"),
        ("TL_Side_99_01_Name_01", "side", "Timeline"),
        ("TL_Activity_1001_Option1_01", "activity", "Timeline"),
        ("TL_Hollow_2001_Name02", "activity", "Timeline"),
        ("TL_PartnerDate_Anbi_01_01", "companion", "Timeline"),
        ("TL_PartnerDate2_Anbi_01_01", "companion", "Timeline"),
        ("TL_Csr_Character_Anbi_01_01", "companion", "Timeline"),
        ("TL_Csr_MainStory_Intro_01", "other", "Timeline"),
        ("Chat_Avatar_10_01", "companion", "Chat"),
        ("Bubble_Avatar_11_01", "companion", "Bubble"),
        ("Activity_OngoingCinema_Cinema_055", "activity", "OngoingCinema"),
        ("Activity_OngoingCinema_Cinema_101_02", "activity", "OngoingCinema"),
        ("Clue_Limbo01_001_02", "hollow", "Chat"),
        ("BattleTownerIntro_01_02", "activity", "Chat"),
        ("BattleTownerS2_Chat_02_03", "activity", "Chat"),
        ("MainBubble_Chapter01_101_02", "legacy", "Bubble"),
        ("BubbleChat_Street_202_03", "legacy", "Bubble"),
        ("Galgame_Chapter0_New_01_02", "legacy", "GalGame"),
        ("Side_13_Tag_001_02", "side", "Chat"),
        ("sidechat_Tag_101_02", "side", "Chat"),
        ("sidebubble_Tag_101_02", "side", "Bubble"),
        ("SideBubbleChat_Tag_101_02", "side", "Bubble"),
        ("InLevelChat_Hollow01_301_02", "hollow", "Chat"),
        ("InLevelBubble_Hollow01_301_02", "hollow", "Bubble"),
        ("Inlevel_Ongoing_Hollow01_301_02", "hollow", "Ongoing"),
        ("BubbleAstra_101_02", "companion", "Bubble"),
        ("ConcealChat_Tag_101_02", "side", "Chat"),
    ],
)
def test_missed_dialogue_classification(key, domain, family):
    classified = classify_key(key)
    assert classified is not None
    assert classified.domain == domain
    assert classified.family == family


def test_avatar_and_ongoing_cinema_group_unification():
    chat_av = classify_key("Chat_Avatar_10_01")
    bubble_av = classify_key("Bubble_Avatar_11_01")
    assert chat_av is not None and bubble_av is not None
    assert chat_av.group == "companion.Avatar"
    assert bubble_av.group == "companion.Avatar"

    oc_single = classify_key("Activity_OngoingCinema_Cinema_055")
    oc_double = classify_key("Activity_OngoingCinema_Cinema_101_02")
    assert oc_single is not None and oc_double is not None
    assert oc_single.group == "activity.Cinema"
    assert oc_double.group == "activity.Cinema"
    assert oc_single.family == "OngoingCinema"
    assert oc_double.family == "OngoingCinema"


def test_street_dialogue_passerby_and_store_npc():
    assert street_source("Chat_PasserBy00_1001_01") is not None
    assert street_source("Chat_StoreNPC_2002_01") is not None


def test_extract_deduplicates_linked_tl_scene(tmp_path, monkeypatch):
    tm_data = {
        "Main_GalGame_Chapter210_1721000030_01": "已关联的主线句。",
        "CS_Chapter210_Cutscene_01": "过场动画的独白台词超过八个字。",
        "TL_C30_ChatPlus_1721000030_01": "已关联的重复 TL 原句。",
        "TL_C30_ChatPlus_1721000030_98": "<color=#FFAF2C>已关联的主线句。</color>",
        "TL_C30_ChatPlus_1721000030_99": "同场景独有的未关联 TL 台词。",
        "TL_C30_ChatPlus_1721000040_01": "未在 Perform 中引用的遗漏 TL 对白。",
        "TL_C30_ChatPlus_1721000050_01": "已关联的主线句。",
        "TL_C30_ChatPlus_1721000060_01": "过场动画的独白台词超过八个字。",
    }
    data_paths = {
        "TextMap/TextMapTemplateTb.json": _write_json(tmp_path / "data/TextMap/TextMapTemplateTb.json", tm_data),
        "FileCfg/ChapterConfigTemplateTb.json": _write_json(
            tmp_path / "data/FileCfg/ChapterConfigTemplateTb.json",
            [{"HIEFBLJIGBM": 210, "GDBJBIOGFDH": "第三季序章"}],
        ),
    }
    speaker_index = SpeakerIndex(
        {
            "Main_GalGame_Chapter210_1721000030_01": SpeakerInfo(
                speaker="铃",
                alias="Belle",
                confidence=1.0,
                source="voice",
                has_voice=True,
                timeline={"text_key": "TL_C30_ChatPlus_1721000030_01"},
            )
        },
        SpeakerStats(),
    )
    monkeypatch.setattr("zzz_story.extract.detect_game_dir", lambda *_a, **_kw: None)
    monkeypatch.setattr("zzz_story.extract.ensure_data", lambda **_kw: data_paths)
    monkeypatch.setattr("zzz_story.extract.build_speaker_index", lambda *_a, **_kw: (speaker_index, SpeakerStats()))
    monkeypatch.setattr("zzz_story.extract.extract_lore", lambda *_a, **_kw: {})
    monkeypatch.setattr("zzz_story.extract.extract_extras", lambda *_a, **_kw: ([], ExtraStats()))

    out_dir = tmp_path / "out"
    stats = extract(out_dir=out_dir, data_dir=tmp_path / "data")
    lines = [
        json.loads(line)
        for line in (out_dir / "story.jsonl").read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    exported_keys = {row["source_key"] for row in lines}
    assert "Main_GalGame_Chapter210_1721000030_01" in exported_keys
    assert "TL_C30_ChatPlus_1721000030_01" not in exported_keys
    assert "TL_C30_ChatPlus_1721000030_98" not in exported_keys
    assert "TL_C30_ChatPlus_1721000030_99" in exported_keys
    assert "TL_C30_ChatPlus_1721000040_01" in exported_keys
    assert "TL_C30_ChatPlus_1721000050_01" not in exported_keys
    assert "TL_C30_ChatPlus_1721000060_01" not in exported_keys
    assert stats.selected_keys == 3


def test_glossary_codex_filters_and_deduplicates(tmp_path):
    data_dir = tmp_path / "data"
    mc_fields = PHASE1_TABLE_FIELDS["MonsterCard"]
    ant_fields = PHASE1_TABLE_FIELDS["AntiqueText"]
    tr_fields = PHASE1_TABLE_FIELDS["BMWTreasure"]
    data_paths = {
        "FileCfg/MonsterCardConfigTemplateTb.json": _write_json(
            data_dir / "FileCfg/MonsterCardConfigTemplateTb.json",
            [
                {
                    mc_fields["id"]: "101",
                    mc_fields["name_key"]: "CardName_101",
                    mc_fields["desc_key"]: "CardDesc_101",
                    mc_fields["group_key"]: "CardGroup_1",
                    mc_fields["quote_key"]: "CardQuote_101",
                    mc_fields["skill_key"]: "CardSkill_101",
                },
                {
                    mc_fields["id"]: "102",
                    mc_fields["name_key"]: "CardName_101",
                    mc_fields["desc_key"]: "CardDesc_101",
                    mc_fields["group_key"]: "CardGroup_1",
                    mc_fields["quote_key"]: "CardQuote_101",
                    mc_fields["skill_key"]: "CardSkill_101",
                },
                {
                    mc_fields["id"]: "999",
                    mc_fields["name_key"]: "CardName_999",
                    mc_fields["desc_key"]: "CardDesc_999",
                    mc_fields["group_key"]: "CardGroup_1",
                },
            ],
        ),
        "FileCfg/AntiqueTextCollectionTemplateTb.json": _write_json(
            data_dir / "FileCfg/AntiqueTextCollectionTemplateTb.json",
            [{
                ant_fields["id"]: "1",
                ant_fields["name_key"]: "Ant_Name_1",
                ant_fields["content_key"]: "Ant_Content_1",
                ant_fields["time_key"]: "Ant_Time_1",
            }],
        ),
        "FileCfg/BMWTreasureCollectionConfigTemplateTb.json": _write_json(
            data_dir / "FileCfg/BMWTreasureCollectionConfigTemplateTb.json",
            [{
                tr_fields["id"]: "1",
                tr_fields["name_key"]: "Tr_Name_1",
                tr_fields["simple_name_key"]: "Tr_Simple_1",
                tr_fields["desc_key"]: "Tr_Desc_1",
            }],
        ),
    }
    tm = TextMap(
        {
            "PopUp_Title_1": "战斗教学",
            "PopUp_Content_1": "全队暴击伤害提升30%，持续10秒，点击[攻击]即可触发。",
            "PopUp_Title_3": "「密码解锁」玩法说明",
            "PopUp_Content_3": "在空洞探索的过程中，绳匠需要根据邦布的提示完成密码序列输入，以便开启下一区域的信号门禁。",
            "PopUp_Title_4": "操作介绍（热焰冲浪）",
            "PopUp_Content_4": "在空洞周边海岸参与热焰冲浪时，拖动摇杆调整滑板方向并点击加速键越过水面上漂浮的障碍物。",
            "PopUp_Title_999310103": "委托时限说明",
            "PopUp_Content_999310103": "请在倒计时结束前进入空洞完成邦布协会委派的任务目标。",
            "PopUp_Title_9998601": "关于辉金",
            "PopUp_Content_9998601": "源自旧都遗迹的特殊以太矿石。",
            "PopUp_Title_2": "空洞纪事",
            "PopUp_Content_2": "在旧都陷落前，赫利俄斯机关曾对第一批以太结晶进行长期封存与逆向观测研究。",
            "CardName_101": "杜拉罕",
            "CardGroup_1": "普通以骸",
            "CardDesc_101": "活跃于零号空洞的以骸个体。",
            "CardQuote_101": "甲胄之下已无生灵。",
            "CardSkill_101": "重击冲锋",
            "CardName_999": "测试怪物",
            "CardDesc_999": "仅供测试。",
            "ClueName_1": "调查备忘",
            "ClueDesc_1": "空洞内的录音笔片段。",
            "Item_ClueItem_1_name": "残破怀表",
            "Item_ClueItem_1_des": "旧都制表。",
            "Item_ClueItem_1_story": "指针停留在零号空洞扩张的那一刻。",
            "MiniScape_Collectable_CollectName__1": "墨利诺厄残片",
            "MiniScape_Collectable_CollectDes__1": "从曜变结晶剥离的样本。",
            "LimboClueSystem_ResearchName_1": "迷失探究",
            "LimboClueSystem_ResearchDesc_1": "迷失之地地层记录。",
            "LimboClueSystem_CowName_1": "枯萎街区",
            "LimboClueSystem_CowFunctionDesc_1": "调查可获得声望。",
            "LimboClueSystem_CowStoryDesc_1": "旧街区残留的广告牌。",
            "VoidFrontRecord_Name_1": "临界推演",
            "VoidFrontRecord_Des_1": "结局提要",
            "VoidFrontRecord_Tex_1": "推演记录正文。",
            "Ant_Name_1": "矿区日志",
            "Ant_Time_1": "旧历前",
            "Ant_Content_1": "辉瓷矿区发现未知共鸣体。",
            "Tr_Name_1": "古董指南针",
            "Tr_Simple_1": "指南针",
            "Tr_Desc_1": "第三季收藏品说明。",
            "AchievementName_1": "初入空洞",
            "AchievementDes_1": "完成首次空洞委托。",
            "PlayStation_Trophy_Name_1": "法厄同之名",
            "PlayStation_Trophy_Des_1": "获得全奖杯。",
            "LoadingQuest_1": "穿过六分街的夜雨，他们推开了录像店的大门。",
            "Quest_VHSPerformName_1": "录像带第一章",
            "Quest_VHSPerformDesc_1": "兄妹二人的第一次营业。",
        },
        "CHS",
    )
    stats = extract_glossary_codex(tm, tmp_path / "glossary", data_paths=data_paths)
    assert stats["lore_codex"] == 2
    assert stats["lore_enemies"] == 1
    assert stats["lore_archives"] == 8
    assert stats["lore_chronicles"] == 4


def test_cinema_equipment_and_interknot_extra(tmp_path):
    ev_f = PHASE1_TABLE_FIELDS["BMWEvent"]
    chat_f = PHASE1_TABLE_FIELDS["BMWNetChat"]
    news_f = PHASE1_TABLE_FIELDS["Newsstand"]
    ad_f = PHASE1_TABLE_FIELDS["NewsAD"]
    mail_f = PHASE1_TABLE_FIELDS["Email"]
    data_paths = {
        "FileCfg/NewsstandConfigTemplateTb.json": _write_json(
            tmp_path / "FileCfg/NewsstandConfigTemplateTb.json",
            [{news_f["id"]: "1", news_f["title_key"]: "NewsTitle_1", news_f["desc_key"]: "NewsDesc_1"}],
        ),
        "FileCfg/NewsADConfigTemplateTb.json": _write_json(
            tmp_path / "FileCfg/NewsADConfigTemplateTb.json",
            [{ad_f["id"]: "1", ad_f["desc_key"]: "NewsADDesc_1"}],
        ),
        "FileCfg/BMWEventNetChatTemplateTb.json": _write_json(
            tmp_path / "FileCfg/BMWEventNetChatTemplateTb.json",
            [{chat_f["id"]: 501, chat_f["user_key"]: "BMWUser_501", chat_f["answer_key"]: "BMWReply_501"}],
        ),
        "FileCfg/BMWEventCollectionConfigTemplateTb.json": _write_json(
            tmp_path / "FileCfg/BMWEventCollectionConfigTemplateTb.json",
            [{ev_f["id"]: "701", ev_f["name_key"]: "BMWName_701", ev_f["content_key"]: "BMWContent_701", ev_f["chat_ids"]: [9991, 9992, 9993, 9994, 501]}],
        ),
        "FileCfg/EmailConfigTemplateTb.json": _write_json(
            tmp_path / "FileCfg/EmailConfigTemplateTb.json",
            [{mail_f["id"]: "9", mail_f["sender_key"]: "MailSender_9", mail_f["title_key"]: "MailTitle_9", mail_f["desc_key"]: "SystemEmail_Email_9"}],
        ),
    }
    tm = TextMap(
        {
            "VHSCollection_Name_1": "最后的大劫案",
            "VHSCollection_Desc_1": "经典帮派题材录像带。",
            "VHSTrending_Desc_1": "想看关于星徽骑士的纪录片。",
            "VHSTrending_Tips_1": "推荐英雄动作片",
            "Cinema_CinemaConfig_01_Tittle": "黎明之前",
            "Cinema_DoubleDate_01_1": "这句台词真让人难忘。",
            "CallingCard_101_name": "安比名片",
            "CallingCard_101_des": "简约设计",
            "CallingCard_101_story": "名片背后的汉堡油渍。",
            "LiveWallpaper_story": "模板占位 {0}",
            "LiveWallpaper_name_101": "夜色六分街",
            "LiveWallpaper_story_101": "动态壁纸影像故事。",
            "Item_AvatarAction_Name_1": "合照",
            "Item_AvatarAction_Desc_1": "纪念姿势",
            "Item_AvatarAction_Story_1": "难忘的夏日瞬间。",
            "Accessoriy_1": "怀表挂饰",
            "Accessoriy_Desc_1": "法厄同日常佩戴的配件。",
            "Item_SuibianTemple_Tea_name": "茶盏",
            "Item_SuibianTemple_Tea_des": "澄辉坪风物",
            "Item_SuibianTemple_Tea_story": "随便观弟子常用的青瓷茶盏。",
            "Sidebar_Decoration_Item_1": "邦布徽章",
            "Sidebar_Decoration_Item_1_Desc": "装饰在绳网侧栏的纪念章。",
            "Item_MonsterCard_1_name": "残骸核心",
            "Item_MonsterCard_1_story": "记录以太侵蚀纹路的训练卡。",
            "Item_AvatarAwaken_1011_Name": "觉醒之印",
            "Item_AvatarAwaken_1011_Story": "已被自机代理人处理的觉醒物语。",
            "Item_AvatarAwaken_9999_Name": "未关联觉醒",
            "Item_AvatarAwaken_9999_Story": "应当作为造物文献保留。",
            "NewsTitle_1": "治安局通告",
            "NewsDesc_1": "六分街今夜交通管制。",
            "NewsADDesc_1": "141 杂货店全场九折。",
            "BMWName_701": "布亚斯特热帖",
            "BMWContent_701": "街头出现了新邦布。",
            "BMWUser_501": "热心市民",
            "BMWReply_501": "我也看到了！",
            "PlayerBirthday_EmailTitle": "生日快乐",
            "PlayerBirthday_EmailSender": "Random Play",
            "PlayerBirthday_Email": "祝你生日快乐！",
            "SystemEmail_Email_9": "来自 EmailConfig 的系统邮件正文。",
            "MailSender_9": "绳网管理员",
            "MailTitle_9": "系统通知",
            "HSC_V3_Name_Story1": "街道翻修工程",
            "HSC_V3_Detail_Story1": "治安局配合六分街完成路灯检修。",
        },
        "CHS",
    )
    cstats = extract_cinema_extra(tm, tmp_path / "cinema")
    assert cstats == {
        "lore_vhs": 1,
        "lore_vhs_requests": 1,
        "lore_double_date_movies": 1,
        "lore_double_date_lines": 1,
    }
    estats = extract_equipment_extra(tm, tmp_path / "equipment", handled_awaken_ids={"1011"})
    assert estats["lore_flavor_items"] == 8  # 6 categories + MonsterCard + awaken_9999 (1011 skipped)
    istats = extract_interknot_extra(tm, tmp_path / "interknot", data_paths=data_paths)
    assert istats == {
        "lore_news": 2,
        "lore_bmw_posts": 1,
        "lore_mails": 2,  # birthday + EmailConfig #9 (SystemEmail_Email_9 not duplicated)
        "lore_hsc_events": 1,
    }
    news_md = (tmp_path / "interknot/03_报刊亭新闻与社区热议.md").read_text(encoding="utf-8")
    assert "**热心市民**：我也看到了！" in news_md


def test_agent_awaken_and_npc_bmw_merge_and_check_sources(tmp_path):
    output = tmp_path / "out"
    data_dir = tmp_path / "data"
    bmw_f = PHASE1_TABLE_FIELDS["BMWCharacter"]
    tm_data = {
        "Avatar_1602": "林德薇恩",
        "Avatar_1602_FullName": "林德薇恩·挽昼",
        "Partner_OutlookDesc_1602": "良好的以太适性",
        "Item_AvatarAwaken_1602_Name": "提尔锋觉醒",
        "Item_AvatarAwaken_1602_Des": "刃锋再鸣",
        "Item_AvatarAwaken_1602_Story": "提尔锋在破晓前重燃微光。",
        "BMW_Name_3126": "林德薇恩·挽昼",
        "BMW_Group_3126": "挽昼",
        "BMW_Desc_3126": "自机代理人的人物志补充条目。",
        "BMW_CharacterKeyDesc_312601": "补充经历一条。",
        "BMW_Name_3006": "德蕾琪娜·挽昼",
        "BMW_Group_3006": "挽昼",
        "BMW_Desc_3006": "非自机关键 NPC 人物志正文。",
        "BMW_CharacterKeyDesc_9999": "测试占位",
        "Item_Weapon_S_1602_Name": "昼星之誓",
        "Item_Weapon_S_1602_Desc": "音擎说明",
        "EquipmentSuit_31000_name": "测试唱片",
        "EquipmentSuit_31000_story": "唱片背景",
        "Bangboo_Name_50001": "邦布一号",
        "Bangboo_Desc_50001": "邦布说明",
        "CollectionName_1": "徽章",
        "CollectionDesc_1": "藏品说明",
        "PostTitle_1001": "求助帖",
        "PostText_1001": "求助正文",
        "Cinema_CinemaConfig_01_Tittle": "星徽骑士",
        "Cinema_CinemaConfig_01_Description": "电影梗概",
        "MainStoryChapterNumber_1000": "序章",
        "MainStoryChapterName_1000": "故事的开端",
        "LoadingTips_001": "空洞调查协会基础准则。",
        "PasserBy_Bubble_Street_01": "街区早安。",
    }
    _write_json(data_dir / "TextMap/TextMapTemplateTb.json", tm_data)
    data_paths = {
        "FileCfg/BMWCharacterCollectionConfigTemplateTb.json": _write_json(
            data_dir / "FileCfg/BMWCharacterCollectionConfigTemplateTb.json",
            [
                {
                    bmw_f["id"]: 3126,
                    bmw_f["name_key"]: "BMW_Name_3126",
                    bmw_f["group_key"]: "BMW_Group_3126",
                    bmw_f["desc_key"]: "BMW_Desc_3126",
                },
                {
                    bmw_f["id"]: 3006,
                    bmw_f["name_key"]: "BMW_Name_3006",
                    bmw_f["group_key"]: "BMW_Group_3006",
                    bmw_f["desc_key"]: "BMW_Desc_3006",
                },
            ],
        )
    }
    avatars = [_avatar(1602, code="lin", name_key="Avatar_1602", full_key="Avatar_1602_FullName")]

    # Direct _extract_agents backwards compatibility check
    agents_only = tmp_path / "agents_only"
    handled: set[str] = set()
    name_map: dict[str, str] = {}
    ag_stats = _extract_agents(
        TextMap(tm_data, "CHS"),
        avatars,
        agents_only,
        playable_name_to_aid=name_map,
        handled_awaken_ids=handled,
    )
    assert ag_stats["lore_agents"] == 1
    assert "1602" in handled
    assert name_map["林德薇恩·挽昼"] == "1602"

    # Full extract_lore + check_mcp_lore_sources
    stats = extract_lore(TextMap(tm_data, "CHS"), avatars, output, data_paths=data_paths)
    assert stats["lore_agent_bmw_merged"] == 1
    assert stats["lore_npcs"] == 1

    docs = {
        row["doc_id"]: row
        for row in (
            json.loads(line)
            for line in (output / "lore/documents.jsonl").read_text(encoding="utf-8").splitlines()
            if line.strip()
        )
        if row.get("record_type") == "document"
    }
    agent_doc = docs["lore:agents:agent:1602"]
    agent_keys = {item["source_key"] for item in agent_doc["items"]}
    assert "Item_AvatarAwaken_1602_Story" in agent_keys
    assert "BMW_Desc_3126" in agent_keys
    assert "BMW_CharacterKeyDesc_312601" in agent_keys
    assert "lore:agents:npc:3006" in docs
    assert docs["lore:agents:npc:3006"]["profile"]["faction"] == "挽昼"
    assert "lore:equipment:material:awaken:1602" not in docs

    report = check_lore_sources(output, data_dir)
    assert report["ok"] is True
    assert report["error_count"] == 0
    assert report["uncovered_legacy_markdown_files"] == []

    agents_md = "\n".join(p.read_text(encoding="utf-8") for p in (output / "lore/agents").glob("*.md") if p.name != "14_人物志与重要NPC.md")
    npc_md = (output / "lore/agents/14_人物志与重要NPC.md").read_text(encoding="utf-8")
    assert "自机代理人的人物志补充条目。" in agents_md
    assert "补充经历一条。" in agents_md
    assert "自机代理人的人物志补充条目。" not in npc_md
    assert "非自机关键 NPC 人物志正文。" in npc_md

    # Direct extract_npc_profiles without machine still skips playable agents
    standalone_npc = tmp_path / "standalone_npc"
    standalone_stats = extract_npc_profiles(TextMap(tm_data, "CHS"), standalone_npc, data_paths, name_map)
    assert standalone_stats["lore_agent_bmw_merged"] == 1
    assert standalone_stats["lore_npcs"] == 1


def test_extract_npc_profiles_skips_duplicate_cids_and_empty_merged_keys(tmp_path):
    bmw_f = PHASE1_TABLE_FIELDS["BMWCharacter"]
    data_paths = {
        "FileCfg/BMWCharacterCollectionConfigTemplateTb.json": _write_json(
            tmp_path / "FileCfg/BMWCharacterCollectionConfigTemplateTb.json",
            [
                {bmw_f["id"]: 3006, bmw_f["name_key"]: "NPC_Name", bmw_f["group_key"]: "NPC_Grp", bmw_f["desc_key"]: "NPC_Desc"},
                {bmw_f["id"]: 3006, bmw_f["name_key"]: "NPC_Name", bmw_f["group_key"]: "NPC_Grp", bmw_f["desc_key"]: "NPC_Desc"},
            ],
        )
    }
    tm = TextMap({"NPC_Name": "卡利内斯", "NPC_Grp": "卡吕冬之子", "NPC_Desc": "卡利内斯的介绍。"}, "CHS")
    stats = extract_npc_profiles(tm, tmp_path / "agents", data_paths, {})
    assert stats["lore_npcs"] == 1


def test_optional_files_and_schema_drift_warnings(tmp_path):
    from zzz_story import fetch

    data_dir = tmp_path / "legacy_data"
    for rel in fetch.REQUIRED_FILES:
        _write_json(data_dir / rel, {})
    paths = fetch.ensure_data(data_dir=data_dir)
    assert set(fetch.REQUIRED_FILES).issubset(paths)
    assert "FileCfg/BMWCharacterCollectionConfigTemplateTb.json" not in paths

    broken_bmw = tmp_path / "broken_bmw/FileCfg/BMWCharacterCollectionConfigTemplateTb.json"
    _write_json(broken_bmw, [{"WRONG_ID": 3340, "WRONG_NAME": "NPC_Name"}])
    with pytest.warns(UserWarning, match="obfuscated column names"):
        extract_npc_profiles(
            TextMap({"NPC_Name": "艾尔妲·挽昼"}, "CHS"),
            tmp_path / "npc_out",
            {"FileCfg/BMWCharacterCollectionConfigTemplateTb.json": broken_bmw},
            {},
        )
