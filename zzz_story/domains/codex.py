"""Glossary, enemies, Hollow archives and quest chronicles."""

from __future__ import annotations

import re
from collections import defaultdict
from pathlib import Path
from typing import Any

from ..filecfg import PHASE1_TABLE_FIELDS, field_value
from ..textmap import TextMap
from .common import (
    _clean_raw,
    _emit_doc,
    _load_table,
    _num_sort_key,
    _quote_block,
    _raw_map,
    _warn_if_empty,
)

_LORE_KEYWORDS = (
    "以太",
    "空洞",
    "新艾利都",
    "旧都",
    "赫利俄斯",
    "法厄同",
    "绳匠",
    "邦布",
    "以骸",
    "TOPS",
    "治安",
    "防卫",
    "辉金",
    "业核",
    "始主",
    "罗塞塔",
    "称颂会",
    "虚狩",
    "罗斯凯利法",
    "布亚斯特",
    "澄辉坪",
    "随便观",
    "HDD",
    "代理人",
    "调查员",
    "协会",
    "盗洞客",
    "卡洛丝",
    "亚契",
    "尼尼微",
    "牲鬼",
    "墨利诺厄",
)
_POPUP_COMBAT_BOILERPLATE = re.compile(
    r"^(?:全队|暴击|失衡|进入战场|触发\[|发动\[|点击\[|属性异常造成的伤害|"
    r"战斗结束时全队|造成.*伤害|生命值|能量|护盾|角色造成的伤害|选择此项)"
)


_EVENT_KEY_RE = re.compile(r"^Event_(\d+)_(.+)$")
_INTRO_PLACEHOLDER_RE = re.compile(r"测试|Test|PlaceHolder|TBD|跳过|占位|黑屏|刷怪|\bTL\b|gal", re.IGNORECASE)
_POPUP_TUTORIAL_TITLE_RE = re.compile(
    r"(?:教学|玩法说明|玩法介绍|操作方式|操作说明|操作介绍|操作和规则|射击说明|"
    r"特训目标说明|特训说明|战斗说明|活动说明|规则说明|词条说明|委托时限说明|"
    r"按键说明|详情说明|奖励说明|关于旅程指引|无法进行超前点映|模式切换)"
)
_CJK_RE = re.compile(r"[\u4e00-\u9fff]")


def _popups(tm, raw_tm, gloss_dir, protagonist) -> int:
    # 1. PopUp Codex (03_世界观词条与百科弹窗.md)
    codex_docs: list[dict[str, Any]] = []
    for key in sorted(raw_tm.keys()):
        if not key.startswith("PopUp_Content_"):
            continue
        pid = key[len("PopUp_Content_") :]
        content = _clean_raw(raw_tm, key, protagonist)
        if not content:
            continue
        title_key = f"PopUp_Title_{pid}"
        title = _clean_raw(raw_tm, title_key, protagonist)
        if not title and len(pid) > 2 and pid[-2:].isdigit():
            alt_key = f"PopUp_Title_{pid[:-2]}"
            alt_title = _clean_raw(raw_tm, alt_key, protagonist)
            if alt_title:
                title_key, title = alt_key, alt_title
        combined = f"{title} {content}"
        is_lore_id = pid.startswith(("99986", "99923")) or "角色介绍" in title
        has_lore_kw = any(kw in combined for kw in _LORE_KEYWORDS)
        if not is_lore_id:
            if _POPUP_TUTORIAL_TITLE_RE.search(title):
                continue
            if len(content) < 25:
                continue
            if not has_lore_kw and (len(content) < 60 or _POPUP_COMBAT_BOILERPLATE.match(content)):
                continue
        doc = _emit_doc(
            tm,
            "glossary",
            "codex",
            pid,
            f"词条 {pid}",
            "glossary/03_世界观词条与百科弹窗.md",
            [("title", title_key, "introduction"), ("content", key, "biography")],
            protagonist=protagonist,
        )
        if doc:
            codex_docs.append(doc)

    codex_md = [
        "# 新艾利都世界观词条与百科弹窗\n",
        f"> 收录游戏内弹出的世界观名词解释、机制档案与角色/系统百科词条（共 {len(codex_docs)} 条）。\n",
    ]
    for doc in codex_docs:
        codex_md.append(f"## {doc['title']}（`{doc['id']}`）\n")
        if content := doc["slots"].get("content"):
            codex_md.append(f"{_quote_block(content)}\n")
    (gloss_dir / "03_世界观词条与百科弹窗.md").write_text("\n".join(codex_md), encoding="utf-8")
    return len(codex_docs)


def _enemies(tm, raw_tm, gloss_dir, data_paths, protagonist) -> int:
    # 2. Enemy / Ethereal / Boss Bestiary (04_敌方与以骸图鉴.md)
    schema = PHASE1_TABLE_FIELDS["MonsterCard"]
    monster_rows = _load_table(data_paths, "FileCfg/MonsterCardConfigTemplateTb.json")
    bestiary_candidates: list[tuple[str, str, str, str, str, str]] = []
    if monster_rows:
        for row in sorted(
            monster_rows,
            key=lambda r: (len(str(field_value(r, schema["id"], ""))), str(field_value(r, schema["id"], ""))),
        ):
            mid = str(field_value(row, schema["id"], ""))
            if not mid:
                continue
            name_k = str(field_value(row, schema["name_key"], "") or "")
            desc_k = str(field_value(row, schema["desc_key"], "") or "")
            group_k = str(field_value(row, schema["group_key"], "") or "")
            quote_k = str(field_value(row, schema["quote_key"], "") or "")
            skill_k = str(field_value(row, schema["skill_key"], "") or "")
            bestiary_candidates.append((mid, name_k, group_k, desc_k, quote_k, skill_k))
    else:
        for key in sorted((k for k in raw_tm.keys() if k.startswith("CardDesc_")), key=_num_sort_key):
            mid = key[len("CardDesc_") :]
            bestiary_candidates.append(
                (mid, f"CardName_{mid}", "", key, f"CardQuote_{mid}", f"CardSkillDesc_{mid}")
            )

    seen_cards: set[tuple[str, str, str]] = set()
    enemy_docs: list[dict[str, Any]] = []
    for mid, name_k, group_k, desc_k, quote_k, skill_k in bestiary_candidates:
        name = _clean_raw(raw_tm, name_k, protagonist)
        desc = _clean_raw(raw_tm, desc_k, protagonist)
        quote = _clean_raw(raw_tm, quote_k, protagonist)
        if not desc or "测试" in name or "Test" in name:
            continue
        sig = (name or mid, desc, quote)
        if sig in seen_cards:
            continue
        seen_cards.add(sig)
        doc = _emit_doc(
            tm,
            "glossary",
            "enemy",
            mid,
            name or f"敌方档案 {mid}",
            "glossary/04_敌方与以骸图鉴.md",
            [
                ("name", name_k, "introduction"),
                ("group", group_k, "introduction"),
                ("desc", desc_k, "biography"),
                ("quote", quote_k, "commentary"),
                ("skill", skill_k, "other"),
            ],
            protagonist=protagonist,
        )
        if doc:
            enemy_docs.append(doc)
    if monster_rows:
        _warn_if_empty("FileCfg/MonsterCardConfigTemplateTb.json", len(monster_rows), len(enemy_docs))

    enemy_md = [
        "# 法厄同敌方与以骸图鉴\n",
        f"> 收录空洞调查协会与法厄同图鉴中的以骸、叛军、治安局机甲及首领敌人档案（共 {len(enemy_docs)} 条，已去重变体重复条目）。\n",
    ]
    for doc in enemy_docs:
        grp = doc["slots"].get("group", "")
        header = f"## {doc['title']}" + (f" · {grp}" if grp else "") + f"（`{doc['id']}`）\n"
        enemy_md.append(header)
        if desc := doc["slots"].get("desc"):
            enemy_md.append(f"{_quote_block(desc)}\n")
        if quote := doc["slots"].get("quote"):
            enemy_md.append(f"- **档案引语**：*{quote}*\n")
        if skill := doc["slots"].get("skill"):
            enemy_md.append(f"- **战斗机制**：{skill}\n")
    (gloss_dir / "04_敌方与以骸图鉴.md").write_text("\n".join(enemy_md), encoding="utf-8")
    return len(enemy_docs)


def _text_archives(tm, raw_tm, protagonist, add_archive_section):
    # 3a. ClueDesc_*
    clue_items = []
    for k in sorted((k for k in raw_tm.keys() if k.startswith("ClueDesc_")), key=_num_sort_key):
        cid = k[len("ClueDesc_") :]
        if doc := _emit_doc(
            tm,
            "glossary",
            "archive",
            f"clue:{cid}",
            f"线索 {cid}",
            "glossary/05_零号空洞失物与探索档案.md",
            [("name", f"ClueName_{cid}", "introduction"), ("desc", k, "biography")],
            protagonist=protagonist,
        ):
            clue_items.append(doc)
    add_archive_section("一、剧情证物与调查线索", clue_items)

    # 3b. Item_ClueItem_*
    clueitem_items = []
    for k in sorted(raw_tm.keys()):
        if k.startswith("Item_ClueItem_") and k.endswith("_story"):
            cid = k[len("Item_ClueItem_") : -len("_story")]
            if doc := _emit_doc(
                tm,
                "glossary",
                "archive",
                f"clueitem:{cid}",
                f"旧都失物 {cid}",
                "glossary/05_零号空洞失物与探索档案.md",
                [
                    ("name", f"Item_ClueItem_{cid}_name", "introduction"),
                    ("des", f"Item_ClueItem_{cid}_des", "introduction"),
                    ("story", k, "biography"),
                ],
                protagonist=protagonist,
            ):
                clueitem_items.append(doc)
    add_archive_section("二、旧都失物与空洞遗留物", clueitem_items)

    # 3c. MiniScape_Collectable_*
    mini_items = []
    for k in sorted(
        (k for k in raw_tm.keys() if k.startswith("MiniScape_Collectable_CollectDes__")), key=_num_sort_key
    ):
        cid = k[len("MiniScape_Collectable_CollectDes__") :]
        if doc := _emit_doc(
            tm,
            "glossary",
            "archive",
            f"miniscape:{cid}",
            f"墨利诺厄藏品 {cid}",
            "glossary/05_零号空洞失物与探索档案.md",
            [("name", f"MiniScape_Collectable_CollectName__{cid}", "introduction"), ("desc", k, "biography")],
            protagonist=protagonist,
        ):
            mini_items.append(doc)
    add_archive_section("三、「墨利诺厄」空洞曜变结晶调查", mini_items)

    # 3d. LimboClueSystem_*
    limbo_items = []
    for k in sorted(
        (k for k in raw_tm.keys() if k.startswith("LimboClueSystem_ResearchDesc_")), key=_num_sort_key
    ):
        cid = k[len("LimboClueSystem_ResearchDesc_") :]
        if doc := _emit_doc(
            tm,
            "glossary",
            "archive",
            f"limbo_research:{cid}",
            f"迷失之地探究 {cid}",
            "glossary/05_零号空洞失物与探索档案.md",
            [("name", f"LimboClueSystem_ResearchName_{cid}", "introduction"), ("desc", k, "biography")],
            protagonist=protagonist,
        ):
            limbo_items.append(doc)
    for k in sorted(
        (k for k in raw_tm.keys() if k.startswith("LimboClueSystem_CowStoryDesc_")), key=_num_sort_key
    ):
        cid = k[len("LimboClueSystem_CowStoryDesc_") :]
        if doc := _emit_doc(
            tm,
            "glossary",
            "archive",
            f"limbo_cow:{cid}",
            f"枯萎之都特殊区域 {cid}",
            "glossary/05_零号空洞失物与探索档案.md",
            [
                ("name", f"LimboClueSystem_CowName_{cid}", "introduction"),
                ("func", f"LimboClueSystem_CowFunctionDesc_{cid}", "other"),
                ("desc", k, "biography"),
            ],
            protagonist=protagonist,
        ):
            limbo_items.append(doc)
    add_archive_section("四、零号空洞·迷失之地与枯萎之都", limbo_items)

    # 3e. VoidFrontRecord*
    vf_items = []
    for prefix, subkind in (("VoidFrontRecordShow_", "voidfront_show"), ("VoidFrontRecord_", "voidfront_end")):
        for k in sorted((k for k in raw_tm.keys() if k.startswith(prefix + "Tex_")), key=_num_sort_key):
            cid = k[len(prefix + "Tex_") :]
            if doc := _emit_doc(
                tm,
                "glossary",
                "archive",
                f"{subkind}:{cid}",
                f"临界推演记录 {cid}",
                "glossary/05_零号空洞失物与探索档案.md",
                [
                    ("name", f"{prefix}Name_{cid}", "introduction"),
                    ("des", f"{prefix}Des_{cid}", "introduction"),
                    ("desc", k, "biography"),
                ],
                protagonist=protagonist,
            ):
                vf_items.append(doc)
    add_archive_section("五、临界推演与空洞战线结局", vf_items)


def _antiques(tm, raw_tm, data_paths, protagonist, add_archive_section):
    # 3f. AntiqueTextCollection*
    ant_schema = PHASE1_TABLE_FIELDS["AntiqueText"]
    ant_rows = _load_table(data_paths, "FileCfg/AntiqueTextCollectionTemplateTb.json")
    ant_items = []
    seen_ant: set[str] = set()
    ant_table_docs = 0
    for row in ant_rows:
        aid = str(field_value(row, ant_schema["id"], ""))
        ck = str(field_value(row, ant_schema["content_key"], "") or "")
        nk = str(field_value(row, ant_schema["name_key"], "") or "")
        tk = str(field_value(row, ant_schema["time_key"], "") or "")
        if aid and ck:
            seen_ant.add(ck)
            if doc := _emit_doc(
                tm,
                "glossary",
                "archive",
                f"antique:{aid}",
                f"古玩文献 {aid}",
                "glossary/05_零号空洞失物与探索档案.md",
                [("name", nk, "introduction"), ("time", tk, "introduction"), ("desc", ck, "biography")],
                protagonist=protagonist,
            ):
                ant_items.append(doc)
                ant_table_docs += 1
    _warn_if_empty("FileCfg/AntiqueTextCollectionTemplateTb.json", len(ant_rows), ant_table_docs)
    for k in sorted(raw_tm.keys()):
        if k.startswith("AntiqueTextCollection_") and k.endswith("_Content") and k not in seen_ant:
            aid = k[len("AntiqueTextCollection_") : -len("_Content")]
            if doc := _emit_doc(
                tm,
                "glossary",
                "archive",
                f"antique:{aid}",
                f"古玩文献 {aid}",
                "glossary/05_零号空洞失物与探索档案.md",
                [
                    ("name", f"AntiqueTextCollection_{aid}_Name", "introduction"),
                    ("time", f"AntiqueTextCollection_{aid}_Time", "introduction"),
                    ("desc", k, "biography"),
                ],
                protagonist=protagonist,
            ):
                ant_items.append(doc)
    add_archive_section("六、辉瓷矿区与古玩文献收藏", ant_items)


def _collectables(tm, raw_tm, data_paths, protagonist, add_archive_section):
    # 3g. CollectDesc_*, CampNodeDesc_*, BMW_Treasure*
    misc_items = []
    for k in sorted((k for k in raw_tm.keys() if k.startswith("CollectDesc_")), key=_num_sort_key):
        cid = k[len("CollectDesc_") :]
        if len(_clean_raw(raw_tm, k, protagonist)) < 8:
            continue
        if doc := _emit_doc(
            tm,
            "glossary",
            "archive",
            f"collect:{cid}",
            f"空洞事件格 {cid}",
            "glossary/05_零号空洞失物与探索档案.md",
            [("name", f"CollectName_{cid}", "introduction"), ("desc", k, "biography")],
            protagonist=protagonist,
        ):
            misc_items.append(doc)

    seen_camp_texts: set[str] = set()
    for k in sorted((k for k in raw_tm.keys() if k.startswith("CampNodeDesc_")), key=_num_sort_key):
        cid = k[len("CampNodeDesc_") :]
        txt = _clean_raw(raw_tm, k, protagonist)
        if not txt or (txt.startswith("这里是战术的图书馆") and txt in seen_camp_texts):
            continue
        seen_camp_texts.add(txt)
        if doc := _emit_doc(
            tm,
            "glossary",
            "archive",
            f"campnode:{cid}",
            f"阵营实战笔记 {cid}",
            "glossary/05_零号空洞失物与探索档案.md",
            [("name", f"CampNodeName_{cid}", "introduction"), ("desc", k, "biography")],
            protagonist=protagonist,
        ):
            misc_items.append(doc)

    tr_schema = PHASE1_TABLE_FIELDS["BMWTreasure"]
    tr_rows = _load_table(data_paths, "FileCfg/BMWTreasureCollectionConfigTemplateTb.json")
    seen_tr_keys: set[str] = set()
    tr_table_docs = 0
    for row in tr_rows:
        tid = str(field_value(row, tr_schema["id"], ""))
        dk = str(field_value(row, tr_schema["desc_key"], "") or "")
        nk = str(field_value(row, tr_schema["name_key"], "") or "")
        sk = str(field_value(row, tr_schema["simple_name_key"], "") or "")
        if tid and dk:
            seen_tr_keys.add(dk)
            if doc := _emit_doc(
                tm,
                "glossary",
                "archive",
                f"bmw_treasure:{tid}",
                f"第三季图鉴藏品 {tid}",
                "glossary/05_零号空洞失物与探索档案.md",
                [("name", nk, "introduction"), ("simple", sk, "introduction"), ("desc", dk, "biography")],
                protagonist=protagonist,
            ):
                misc_items.append(doc)
                tr_table_docs += 1
    _warn_if_empty("FileCfg/BMWTreasureCollectionConfigTemplateTb.json", len(tr_rows), tr_table_docs)
    for k in sorted(raw_tm.keys()):
        if k.startswith("BMW_TreasureDesc_") and k not in seen_tr_keys:
            tid = k[len("BMW_TreasureDesc_") :]
            num = str(int(tid)) if tid.isdigit() else tid
            if doc := _emit_doc(
                tm,
                "glossary",
                "archive",
                f"bmw_treasure:{tid}",
                f"第三季图鉴藏品 {tid}",
                "glossary/05_零号空洞失物与探索档案.md",
                [("name", f"BMW_TreasureName_{num}", "introduction"), ("desc", k, "biography")],
                protagonist=protagonist,
            ):
                misc_items.append(doc)
    add_archive_section("七、空洞机制节点、战术笔记与第三季图鉴藏品", misc_items)


def _encounters(tm, raw_tm, protagonist, add_archive_section):
    # 3h. Non-combat Hollow encounters (Event_<id>_*)
    ev_groups: dict[str, list[tuple[str, str]]] = defaultdict(list)
    for k in sorted(raw_tm.keys()):
        if not k.startswith("Event_"):
            continue
        m = _EVENT_KEY_RE.match(k)
        if not m:
            continue
        raw_val = raw_tm.get(k, "")
        if not isinstance(raw_val, str) or "{specials" in raw_val or "{Ability" in raw_val:
            continue
        if len(_clean_raw(raw_tm, k, protagonist)) < 8:
            continue
        ev_groups[m.group(1)].append((m.group(2), k))
    ev_items = []
    for eid in sorted(ev_groups.keys(), key=_num_sort_key):
        specs = [(slot, key, "biography") for slot, key in ev_groups[eid]]
        if doc := _emit_doc(
            tm,
            "glossary",
            "archive",
            f"hollow_event:{eid}",
            f"空洞奇遇 {eid}",
            "glossary/05_零号空洞失物与探索档案.md",
            specs,
            protagonist=protagonist,
            title_slots=(),
        ):
            ev_items.append(doc)
    add_archive_section("八、零号空洞奇遇与邦布商人事件", ev_items)


def _archives(tm, raw_tm, gloss_dir, data_paths, protagonist) -> int:
    # 3. Zero Hollow Lost Items & Investigation Archives (05_零号空洞失物与探索档案.md)
    archive_sections: list[tuple[str, list[dict[str, Any]]]] = []

    def add_archive_section(title: str, items: list[dict[str, Any]]) -> None:
        if items:
            archive_sections.append((title, items))

    _text_archives(tm, raw_tm, protagonist, add_archive_section)
    _antiques(tm, raw_tm, data_paths, protagonist, add_archive_section)
    _collectables(tm, raw_tm, data_paths, protagonist, add_archive_section)
    _encounters(tm, raw_tm, protagonist, add_archive_section)
    archive_total = sum(len(items) for _, items in archive_sections)
    archive_md = [
        "# 零号空洞失物、旧都线索与探索档案\n",
        f"> 收录空洞探索失物、旧都线索、迷失之地探究、墨利诺厄曜变结晶、临界推演结局与古玩文献（共 {archive_total} 条）。\n",
    ]
    for sec_title, items in archive_sections:
        archive_md.append(f"## {sec_title}（{len(items)} 条）\n")
        for doc in items:
            archive_md.append(f"### {doc['title']}（`{doc['id']}`）\n")
            for slot, _, text in doc["lines"]:
                if slot in ("name", "title"):
                    continue
                archive_md.append(f"{_quote_block(text)}\n")
    (gloss_dir / "05_零号空洞失物与探索档案.md").write_text("\n".join(archive_md), encoding="utf-8")
    return archive_total


def _chronicles(tm, raw_tm, gloss_dir, used_intro_keys, protagonist) -> int:
    # 4. Achievements, Trophies & Quest Chronicles (06_法厄同成就与任务纪事.md)
    chronicle_docs: list[dict[str, Any]] = []
    ach_items: list[dict[str, Any]] = []
    for k in sorted((k for k in raw_tm.keys() if k.startswith("AchievementDes_")), key=_num_sort_key):
        aid = k[len("AchievementDes_") :]
        if doc := _emit_doc(
            tm,
            "glossary",
            "chronicle",
            f"ach:{aid}",
            f"成就 {aid}",
            "glossary/06_法厄同成就与任务纪事.md",
            [("name", f"AchievementName_{aid}", "introduction"), ("desc", k, "other")],
            protagonist=protagonist,
        ):
            ach_items.append(doc)
    trophy_items: list[dict[str, Any]] = []
    for k in sorted((k for k in raw_tm.keys() if k.startswith("PlayStation_Trophy_Des_")), key=_num_sort_key):
        tid = k[len("PlayStation_Trophy_Des_") :]
        if doc := _emit_doc(
            tm,
            "glossary",
            "chronicle",
            f"trophy:{tid}",
            f"奖杯 {tid}",
            "glossary/06_法厄同成就与任务纪事.md",
            [("name", f"PlayStation_Trophy_Name_{tid}", "introduction"), ("desc", k, "other")],
            protagonist=protagonist,
        ):
            trophy_items.append(doc)
    loading_items: list[dict[str, Any]] = []
    for k in sorted((k for k in raw_tm.keys() if k.startswith("LoadingQuest_")), key=_num_sort_key):
        lid = k[len("LoadingQuest_") :]
        if len(_clean_raw(raw_tm, k, protagonist)) < 4:
            continue
        if doc := _emit_doc(
            tm,
            "glossary",
            "chronicle",
            f"loading:{lid}",
            f"任务加载纪事 {lid}",
            "glossary/06_法厄同成就与任务纪事.md",
            [("desc", k, "biography")],
            protagonist=protagonist,
        ):
            loading_items.append(doc)
    vhs_perf_items: list[dict[str, Any]] = []
    seen_vhs_perf: set[tuple[str, str]] = set()
    for k in sorted((k for k in raw_tm.keys() if k.startswith("Quest_VHSPerformDesc_")), key=_num_sort_key):
        vid = k[len("Quest_VHSPerformDesc_") :]
        vname = _clean_raw(raw_tm, f"Quest_VHSPerformName_{vid}", protagonist)
        vdesc = _clean_raw(raw_tm, k, protagonist)
        if not vdesc or (vname, vdesc) in seen_vhs_perf:
            continue
        seen_vhs_perf.add((vname, vdesc))
        if doc := _emit_doc(
            tm,
            "glossary",
            "chronicle",
            f"vhs_perform:{vid}",
            vname or f"录像带纪事 {vid}",
            "glossary/06_法厄同成就与任务纪事.md",
            [("name", f"Quest_VHSPerformName_{vid}", "introduction"), ("desc", k, "biography")],
            protagonist=protagonist,
        ):
            vhs_perf_items.append(doc)

    seen_intro_keys = used_intro_keys or set()
    intro_items: list[dict[str, Any]] = []
    for k in sorted(
        (k for k in raw_tm.keys() if k.startswith("Intro_") and k not in seen_intro_keys), key=_num_sort_key
    ):
        iid = k[len("Intro_") :]
        cleaned = _clean_raw(raw_tm, k, protagonist)
        if len(_CJK_RE.findall(cleaned)) < 4 or _INTRO_PLACEHOLDER_RE.search(cleaned):
            continue
        if doc := _emit_doc(
            tm,
            "glossary",
            "chronicle",
            f"intro:{iid}",
            f"剧情提要 {iid}",
            "glossary/06_法厄同成就与任务纪事.md",
            [("desc", k, "biography")],
            protagonist=protagonist,
        ):
            intro_items.append(doc)

    chronicle_docs = ach_items + trophy_items + loading_items + vhs_perf_items + intro_items
    chr_md = [
        "# 法厄同成就、奖杯与任务纪事\n",
        f"> 收录游戏成就、奖杯、黑屏加载过场、录像带任务与场景提要补遗（共 {len(chronicle_docs)} 条）。\n",
    ]
    for title, items in (
        ("一、法厄同成就录", ach_items),
        ("二、新艾利都奖杯纪念", trophy_items),
        ("三、任务加载过场纪事", loading_items),
        ("四、录像带任务演出提要", vhs_perf_items),
        ("五、剧情与委托场景提要补遗", intro_items),
    ):
        if not items:
            continue
        chr_md.append(f"## {title}（{len(items)} 条）\n")
        for doc in items:
            desc = doc["slots"].get("desc", "")
            chr_md.append(f"- **{doc['title']}** (`{doc['id']}`): {desc}")
        chr_md.append("")
    (gloss_dir / "06_法厄同成就与任务纪事.md").write_text("\n".join(chr_md), encoding="utf-8")
    return len(chronicle_docs)


def extract_glossary_codex(
    tm: TextMap,
    gloss_dir: Path,
    data_paths: dict[str, Path] | None = None,
    *,
    protagonist: str = "M",
    used_intro_keys: set[str] | None = None,
) -> dict[str, int]:
    gloss_dir.mkdir(parents=True, exist_ok=True)
    raw_tm = _raw_map(tm)
    return {
        "lore_codex": _popups(tm, raw_tm, gloss_dir, protagonist),
        "lore_enemies": _enemies(tm, raw_tm, gloss_dir, data_paths, protagonist),
        "lore_archives": _archives(tm, raw_tm, gloss_dir, data_paths, protagonist),
        "lore_chronicles": _chronicles(tm, raw_tm, gloss_dir, used_intro_keys, protagonist),
    }
