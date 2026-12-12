"""Unit tests for Phase 2 recovery, NPC dialogue attachment, and companion naming."""

from __future__ import annotations

import json
import sys
from pathlib import Path

from zzz_story.content import classify_key
from zzz_story.event_names import infer_companion_names
from zzz_story.extras import extract_extras
from zzz_story.filecfg import PHASE1_TABLE_FIELDS
from zzz_story.lore import extract_lore
from zzz_story.lore_extra import extract_equipment_extra, extract_glossary_codex
from zzz_story.textmap import TextMap

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.check_mcp_lore_sources import check as check_lore_sources  # noqa: E402


def _write_json(path: Path, payload: object) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    return path


def test_bubble_chapter_classification():
    single = classify_key("Bubble_Chapter000_Inlevel_0001")
    assert single is not None
    assert single.domain == "legacy"
    assert single.family == "Bubble"
    assert single.tag == "BubbleChapter000"
    assert single.kind == "line"

    inlevel = classify_key("Bubble_Chapter000_Inlevel_0002_01")
    assert inlevel is not None
    assert inlevel.domain == "legacy"
    assert inlevel.family == "Bubble"
    assert inlevel.scene == "0002"
    assert inlevel.line_no == 1

    name_row = classify_key("Bubble_Chapter00_51_Name01")
    assert name_row is not None
    assert name_row.kind == "name"

    female = classify_key("Bubble_Chapter00_62F_01")
    assert female is not None
    assert female.variant == "F"


def test_hollow_events_orders_and_unattached_intros(tmp_path):
    tm = TextMap(
        {
            "Event_1006_Normal": "欢迎光临！本店只收齿轮硬币~",
            "Event_1006_Skill": "伤害提高{specials(EpCharge)}点",
            "OrderName_101_1": "合作伙伴",
            "OrderTarget_101_1": "[随便观货品]精淬货品",
            "OrderDesc_101_1": "来自某杂货店老板的委托，希望能扩充货品种类。",
            "Intro_1001": "这段剧情提要已经在主线中被使用了。",
            "Intro_1002": "诺姆向哲介绍了邦布记忆筛选芯片计划的后续。",
            "Intro_1003": "占位测试文本",
        },
        "CHS",
    )
    gstats = extract_glossary_codex(tm, tmp_path / "glossary", used_intro_keys={"Intro_1001"})
    assert gstats["lore_archives"] == 1
    assert gstats["lore_chronicles"] == 1
    assert "空洞奇遇 1006" in (tmp_path / "glossary/05_零号空洞失物与探索档案.md").read_text(encoding="utf-8")
    chronicles = (tmp_path / "glossary/06_法厄同成就与任务纪事.md").read_text(encoding="utf-8")
    assert "Intro_1002" not in chronicles or "芯片计划" in chronicles
    assert "已经在主线中被使用了" not in chronicles
    assert "占位测试文本" not in chronicles

    estats = extract_equipment_extra(tm, tmp_path / "equipment")
    assert estats["lore_flavor_items"] == 1
    assert "随便观委托物语" in (tmp_path / "equipment/05_名片物语与风味藏品.md").read_text(encoding="utf-8")


def test_partner_pheonix_eldreda_dracaene_and_cat_inkky_attachment(tmp_path):
    output = tmp_path / "out"
    data_dir = tmp_path / "data"
    bmw_f = PHASE1_TABLE_FIELDS["BMWCharacter"]
    tm_data = {
        "Avatar_1641": "菲欧妮",
        "Partner_OutlookDesc_1641": "良好的以太适性",
        "PartnerTalk_Chat_PartnerPheonix_330221906_01": "菲欧妮小姐，有兴趣合作吗？",
        "BMW_Name_3340": "艾尔妲·挽昼",
        "BMW_Group_3340": "政务统理局",
        "BMW_Desc_3340": "艾尔妲·挽昼的人物志介绍。",
        "PartnerTalk_Chat_PartnerEldreda_330600056_01": "东西我们下周三之前一定送到。",
        "BMW_Name_3006": "德蕾琪娜·挽昼",
        "BMW_Group_3006": "算理中枢局",
        "BMW_Desc_3006": "德蕾琪娜·挽昼的人物志介绍。",
        "PartnerTalk_GalGame_PartnerDracaene_106000001_001": "和德蕾琪娜一起来到房间里。",
        "PartnerTalkChat_PartnerCat_0005_01": "你拿出猫罐头放在了小黑猫面前。",
        "PartnerTalkBubble_PartnerCatTrust_9005_01": "喵呜-呜-呜~",
        "PartnerCamp_Name_12": "坎卜斯黑枝",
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
                {bmw_f["id"]: 3340, bmw_f["name_key"]: "BMW_Name_3340", bmw_f["group_key"]: "BMW_Group_3340", bmw_f["desc_key"]: "BMW_Desc_3340"},
                {bmw_f["id"]: 3006, bmw_f["name_key"]: "BMW_Name_3006", bmw_f["group_key"]: "BMW_Group_3006", bmw_f["desc_key"]: "BMW_Desc_3006"},
            ],
        )
    }
    avatars = [{"PFOAJKNPCHL": 1641, "HAKHHHCAENA": "Avatar_1641", "FEKFJBFGANO": "pheony", "OOOHMBMDLBI": 12}]

    stats = extract_lore(TextMap(tm_data, "CHS"), avatars, output, data_paths=data_paths)
    assert stats["lore_dialogue_unassigned"] == 0
    assert stats["lore_npcs"] == 3  # 3340, 3006, cat_inkky

    docs = {
        row["doc_id"]: row
        for row in (
            json.loads(line)
            for line in (output / "lore/documents.jsonl").read_text(encoding="utf-8").splitlines()
            if line.strip()
        )
        if row.get("record_type") == "document"
    }
    assert any(item["source_key"] == "PartnerTalk_Chat_PartnerPheonix_330221906_01" for item in docs["lore:agents:agent:1641"]["items"])
    assert any(item["source_key"] == "PartnerTalk_Chat_PartnerEldreda_330600056_01" for item in docs["lore:agents:npc:3340"]["items"])
    assert any(item["source_key"] == "PartnerTalk_GalGame_PartnerDracaene_106000001_001" for item in docs["lore:agents:npc:3006"]["items"])
    assert {item["source_key"] for item in docs["lore:agents:npc:cat_inkky"]["items"]} == {
        "PartnerTalkChat_PartnerCat_0005_01",
        "PartnerTalkBubble_PartnerCatTrust_9005_01",
    }

    report = check_lore_sources(output, data_dir)
    assert report["ok"] is True
    assert report["error_count"] == 0


def test_companion_group_naming():
    tm = TextMap(
        {
            "ActivityMainTitle_SeedTV_OB2.2": "奇花异旅",
            "Companion_GalGame_ChapterSeed_16510010_001": "花海边传来微风。",
            "Companion_GalGame_ChapterLycaon_12010010_001": "莱卡恩检查着怀表。",
            "Companion_GalGame_Special3AstraNomicalMoment_18020010_001": "演唱会主题公布。",
            "Companion_GalGame_ChapterAnbySP_46310001_001": "安比握紧了双刀。",
        },
        "CHS",
    )
    names = infer_companion_names(tm, {"ChapterSeed", "ChapterLycaon", "Special3AstraNomicalMoment", "ChapterAnbySP"})
    assert names["ChapterSeed"].name == "「席德」：奇花异旅"
    assert names["ChapterLycaon"].name == "莱卡恩秘闻"
    assert names["Special3AstraNomicalMoment"].name == "独家视界：闪耀的此刻（耀嘉音）"
    assert names["ChapterAnbySP"].name == "零号·安比秘闻"

    records, _ = extract_extras(tm, domains=("companion",))
    labels = {r["chapter"]: r["chapter_label"] for r in records}
    assert labels["companion.ChapterSeed"] == "代理人故事 · 「席德」：奇花异旅"
    assert labels["companion.ChapterLycaon"] == "代理人故事 · 莱卡恩秘闻"


def test_bmw_npc_promoted_to_playable_with_different_code(tmp_path):
    output = tmp_path / "out"
    data_dir = tmp_path / "data"
    bmw_f = PHASE1_TABLE_FIELDS["BMWCharacter"]
    tm_data = {
        "Avatar_1651": "艾尔妲",
        "Avatar_1651_FullName": "艾尔妲·挽昼",
        "Partner_OutlookDesc_1651": "良好的以太适性",
        "BMW_Name_3340": "艾尔妲·挽昼",
        "BMW_Group_3340": "政务统理局",
        "BMW_Desc_3340": "已经成为可玩代理人的艾尔妲人物志。",
        "PartnerTalk_Chat_PartnerEldreda_330600056_01": "即使成为代理人，也要继续处理政务。",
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
            [{bmw_f["id"]: 3340, bmw_f["name_key"]: "BMW_Name_3340", bmw_f["group_key"]: "BMW_Group_3340", bmw_f["desc_key"]: "BMW_Desc_3340"}],
        )
    }
    avatars = [{"PFOAJKNPCHL": 1651, "HAKHHHCAENA": "Avatar_1651", "JGHFBBCBBBA": "Avatar_1651_FullName", "FEKFJBFGANO": "ailda_new", "OOOHMBMDLBI": 1}]
    stats = extract_lore(TextMap(tm_data, "CHS"), avatars, output, data_paths=data_paths)
    assert stats["lore_agent_bmw_merged"] == 1
    assert stats["lore_npcs"] == 0
    docs = {
        row["doc_id"]: row
        for row in (
            json.loads(line)
            for line in (output / "lore/documents.jsonl").read_text(encoding="utf-8").splitlines()
            if line.strip()
        )
        if row.get("record_type") == "document"
    }
    assert any(it["source_key"] == "PartnerTalk_Chat_PartnerEldreda_330600056_01" for it in docs["lore:agents:agent:1651"]["items"])
    assert "lore:agents:npc:3340" not in docs
    report = check_lore_sources(output, data_dir)
    assert report["ok"] is True
    assert report["error_count"] == 0
