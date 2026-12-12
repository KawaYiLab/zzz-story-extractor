"""Extended worldbuilding & lore extractors (Phase 1): codex, bestiary, hollow archives, cinema, mail, news, NPCs."""

from __future__ import annotations

import re
import sys
import warnings
from collections import defaultdict
from pathlib import Path
from typing import Any

from . import lore_machine as machine_output
from .clean import clean_text
from .fetch import read_json
from .filecfg import PHASE1_TABLE_FIELDS, field_name, field_value, table_rows
from .partner_dialogue import sequence_order
from .textmap import TextMap
from .writers import _record_line

_LORE_KEYWORDS = (
    "以太", "空洞", "新艾利都", "旧都", "赫利俄斯", "法厄同", "绳匠", "邦布",
    "以骸", "TOPS", "治安", "防卫", "辉金", "业核", "始主", "罗塞塔", "称颂会",
    "虚狩", "罗斯凯利法", "布亚斯特", "澄辉坪", "随便观", "HDD", "代理人",
    "调查员", "协会", "盗洞客", "卡洛丝", "亚契", "尼尼微", "牲鬼", "墨利诺厄",
)
_POPUP_COMBAT_BOILERPLATE = re.compile(
    r"^(?:全队|暴击|失衡|进入战场|触发\[|发动\[|点击\[|属性异常造成的伤害|"
    r"战斗结束时全队|造成.*伤害|生命值|能量|护盾|角色造成的伤害|选择此项)"
)
_DOUBLE_DATE_MOVIE_RE = re.compile(r"^Cinema_DoubleDate_(\d{2})_(\d+)$")
_SUIBIAN_STORYDESC_RE = re.compile(r"^Item_SuibianTemple_(.+)_StoryDesc(\d+)$")
_SUIBIAN_STORY_RE = re.compile(r"^Item_SuibianTemple_(.+)_story$")
_HSC_STORY_KEY_RE = re.compile(r"^HSC_(V[234])_(.+?)_(Story\d+)$")
_HSC_DAY_KEY_RE = re.compile(r"^HSC_(Event|Option|StoryText)_(Day\d+)_(.+)$")
_EVENT_KEY_RE = re.compile(r"^Event_(\d+)_(.+)$")
_INTRO_PLACEHOLDER_RE = re.compile(r"测试|Test|PlaceHolder|TBD|跳过|占位|黑屏|刷怪|\bTL\b|gal", re.IGNORECASE)
_POPUP_TUTORIAL_TITLE_RE = re.compile(
    r"(?:教学|玩法说明|玩法介绍|操作方式|操作说明|操作介绍|操作和规则|射击说明|"
    r"特训目标说明|特训说明|战斗说明|活动说明|规则说明|词条说明|委托时限说明|"
    r"按键说明|详情说明|奖励说明|关于旅程指引|无法进行超前点映|模式切换)"
)
_CJK_RE = re.compile(r"[\u4e00-\u9fff]")


def _raw_map(tm: TextMap) -> Any:
    return getattr(tm, "source", tm)


def _clean_raw(raw_tm: Any, key: str, protagonist: str) -> str:
    raw = raw_tm.get(key, "") if key else ""
    if not isinstance(raw, str) or not raw:
        return ""
    return clean_text(raw, protagonist).text.strip()


def _load_table(data_paths: dict[str, Path] | None, rel: str) -> list[dict[str, Any]]:
    if not data_paths:
        return []
    path = data_paths.get(rel)
    if not path or not path.is_file():
        return []
    try:
        return table_rows(read_json(path), allow_other_wrapper=True)
    except Exception:
        return []


def _warn_if_empty(table_rel: str, row_count: int, extracted_count: int) -> None:
    if row_count > 0 and extracted_count == 0:
        msg = f"warning: {table_rel} has {row_count} rows but 0 records extracted; obfuscated column names may need updating"
        print(msg, file=sys.stderr)
        warnings.warn(msg, stacklevel=2)


def _emit_doc(
    tm: TextMap,
    category: str,
    doc_type: str,
    entity_id: str,
    default_title: str,
    source_file: str,
    specs: list[tuple[str, str, str]],
    *,
    protagonist: str = "M",
    title_slots: tuple[str, ...] = ("name", "title"),
    section_title: str = "",
) -> dict[str, Any] | None:
    """Probe raw TextMap keys first; only begin/source non-empty documents."""
    raw_tm = _raw_map(tm)
    resolved: list[tuple[str, str, str, str]] = []
    seen_keys: set[str] = set()
    by_slot: dict[str, str] = {}
    for slot, key, skind in specs:
        if not key or key in seen_keys:
            continue
        text = _clean_raw(raw_tm, key, protagonist)
        if not text:
            continue
        seen_keys.add(key)
        resolved.append((slot, key, skind, text))
        if slot not in by_slot:
            by_slot[slot] = text
    if not resolved:
        return None
    title = next((by_slot[s] for s in title_slots if by_slot.get(s)), "") or default_title
    machine_output.begin(tm, category, entity_id, title, source_file, doc_type=doc_type)
    for _, key, skind, _ in resolved:
        machine_output.source(tm, key, section_kind=skind, section_title=section_title)
    machine_output.end(tm)
    return {
        "id": entity_id,
        "title": title,
        "slots": by_slot,
        "lines": [(slot, key, text) for slot, key, _, text in resolved],
    }


def _quote_block(text: str) -> str:
    return "> " + text.replace("\n", "\n> ")


def _num_sort_key(token: str) -> tuple[int, int, str]:
    digits = re.sub(r"\D", "", token)
    return (0, int(digits), token) if digits else (1, 0, token)


# ---------------------------------------------------------------------------
# 1. Glossary Codex, Bestiary, Hollow Archives & Chronicles
# ---------------------------------------------------------------------------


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

    # 1. PopUp Codex (03_世界观词条与百科弹窗.md)
    codex_docs: list[dict[str, Any]] = []
    for key in sorted(raw_tm.keys()):
        if not key.startswith("PopUp_Content_"):
            continue
        pid = key[len("PopUp_Content_"):]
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
            tm, "glossary", "codex", pid, f"词条 {pid}",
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

    # 2. Enemy / Ethereal / Boss Bestiary (04_敌方与以骸图鉴.md)
    schema = PHASE1_TABLE_FIELDS["MonsterCard"]
    monster_rows = _load_table(data_paths, "FileCfg/MonsterCardConfigTemplateTb.json")
    bestiary_candidates: list[tuple[str, str, str, str, str, str]] = []
    if monster_rows:
        for row in sorted(monster_rows, key=lambda r: (len(str(field_value(r, schema["id"], ""))), str(field_value(r, schema["id"], "")))):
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
            mid = key[len("CardDesc_"):]
            bestiary_candidates.append((mid, f"CardName_{mid}", "", key, f"CardQuote_{mid}", f"CardSkillDesc_{mid}"))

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
            tm, "glossary", "enemy", mid, name or f"敌方档案 {mid}",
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

    # 3. Zero Hollow Lost Items & Investigation Archives (05_零号空洞失物与探索档案.md)
    archive_sections: list[tuple[str, list[dict[str, Any]]]] = []

    def add_archive_section(title: str, items: list[dict[str, Any]]) -> None:
        if items:
            archive_sections.append((title, items))

    # 3a. ClueDesc_*
    clue_items = []
    for k in sorted((k for k in raw_tm.keys() if k.startswith("ClueDesc_")), key=_num_sort_key):
        cid = k[len("ClueDesc_"):]
        if doc := _emit_doc(tm, "glossary", "archive", f"clue:{cid}", f"线索 {cid}",
                             "glossary/05_零号空洞失物与探索档案.md",
                             [("name", f"ClueName_{cid}", "introduction"), ("desc", k, "biography")],
                             protagonist=protagonist):
            clue_items.append(doc)
    add_archive_section("一、剧情证物与调查线索", clue_items)

    # 3b. Item_ClueItem_*
    clueitem_items = []
    for k in sorted(raw_tm.keys()):
        if k.startswith("Item_ClueItem_") and k.endswith("_story"):
            cid = k[len("Item_ClueItem_"):-len("_story")]
            if doc := _emit_doc(tm, "glossary", "archive", f"clueitem:{cid}", f"旧都失物 {cid}",
                                 "glossary/05_零号空洞失物与探索档案.md",
                                 [("name", f"Item_ClueItem_{cid}_name", "introduction"),
                                  ("des", f"Item_ClueItem_{cid}_des", "introduction"),
                                  ("story", k, "biography")],
                                 protagonist=protagonist):
                clueitem_items.append(doc)
    add_archive_section("二、旧都失物与空洞遗留物", clueitem_items)

    # 3c. MiniScape_Collectable_*
    mini_items = []
    for k in sorted((k for k in raw_tm.keys() if k.startswith("MiniScape_Collectable_CollectDes__")), key=_num_sort_key):
        cid = k[len("MiniScape_Collectable_CollectDes__"):]
        if doc := _emit_doc(tm, "glossary", "archive", f"miniscape:{cid}", f"墨利诺厄藏品 {cid}",
                             "glossary/05_零号空洞失物与探索档案.md",
                             [("name", f"MiniScape_Collectable_CollectName__{cid}", "introduction"), ("desc", k, "biography")],
                             protagonist=protagonist):
            mini_items.append(doc)
    add_archive_section("三、「墨利诺厄」空洞曜变结晶调查", mini_items)

    # 3d. LimboClueSystem_*
    limbo_items = []
    for k in sorted((k for k in raw_tm.keys() if k.startswith("LimboClueSystem_ResearchDesc_")), key=_num_sort_key):
        cid = k[len("LimboClueSystem_ResearchDesc_"):]
        if doc := _emit_doc(tm, "glossary", "archive", f"limbo_research:{cid}", f"迷失之地探究 {cid}",
                             "glossary/05_零号空洞失物与探索档案.md",
                             [("name", f"LimboClueSystem_ResearchName_{cid}", "introduction"), ("desc", k, "biography")],
                             protagonist=protagonist):
            limbo_items.append(doc)
    for k in sorted((k for k in raw_tm.keys() if k.startswith("LimboClueSystem_CowStoryDesc_")), key=_num_sort_key):
        cid = k[len("LimboClueSystem_CowStoryDesc_"):]
        if doc := _emit_doc(tm, "glossary", "archive", f"limbo_cow:{cid}", f"枯萎之都特殊区域 {cid}",
                             "glossary/05_零号空洞失物与探索档案.md",
                             [("name", f"LimboClueSystem_CowName_{cid}", "introduction"),
                              ("func", f"LimboClueSystem_CowFunctionDesc_{cid}", "other"),
                              ("desc", k, "biography")],
                             protagonist=protagonist):
            limbo_items.append(doc)
    add_archive_section("四、零号空洞·迷失之地与枯萎之都", limbo_items)

    # 3e. VoidFrontRecord*
    vf_items = []
    for prefix, subkind in (("VoidFrontRecordShow_", "voidfront_show"), ("VoidFrontRecord_", "voidfront_end")):
        for k in sorted((k for k in raw_tm.keys() if k.startswith(prefix + "Tex_")), key=_num_sort_key):
            cid = k[len(prefix + "Tex_"):]
            if doc := _emit_doc(tm, "glossary", "archive", f"{subkind}:{cid}", f"临界推演记录 {cid}",
                                 "glossary/05_零号空洞失物与探索档案.md",
                                 [("name", f"{prefix}Name_{cid}", "introduction"),
                                  ("des", f"{prefix}Des_{cid}", "introduction"),
                                  ("desc", k, "biography")],
                                 protagonist=protagonist):
                vf_items.append(doc)
    add_archive_section("五、临界推演与空洞战线结局", vf_items)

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
            if doc := _emit_doc(tm, "glossary", "archive", f"antique:{aid}", f"古玩文献 {aid}",
                                 "glossary/05_零号空洞失物与探索档案.md",
                                 [("name", nk, "introduction"), ("time", tk, "introduction"), ("desc", ck, "biography")],
                                 protagonist=protagonist):
                ant_items.append(doc)
                ant_table_docs += 1
    _warn_if_empty("FileCfg/AntiqueTextCollectionTemplateTb.json", len(ant_rows), ant_table_docs)
    for k in sorted(raw_tm.keys()):
        if k.startswith("AntiqueTextCollection_") and k.endswith("_Content") and k not in seen_ant:
            aid = k[len("AntiqueTextCollection_"):-len("_Content")]
            if doc := _emit_doc(tm, "glossary", "archive", f"antique:{aid}", f"古玩文献 {aid}",
                                 "glossary/05_零号空洞失物与探索档案.md",
                                 [("name", f"AntiqueTextCollection_{aid}_Name", "introduction"),
                                  ("time", f"AntiqueTextCollection_{aid}_Time", "introduction"),
                                  ("desc", k, "biography")],
                                 protagonist=protagonist):
                ant_items.append(doc)
    add_archive_section("六、辉瓷矿区与古玩文献收藏", ant_items)

    # 3g. CollectDesc_*, CampNodeDesc_*, BMW_Treasure*
    misc_items = []
    for k in sorted((k for k in raw_tm.keys() if k.startswith("CollectDesc_")), key=_num_sort_key):
        cid = k[len("CollectDesc_"):]
        if len(_clean_raw(raw_tm, k, protagonist)) < 8:
            continue
        if doc := _emit_doc(tm, "glossary", "archive", f"collect:{cid}", f"空洞事件格 {cid}",
                             "glossary/05_零号空洞失物与探索档案.md",
                             [("name", f"CollectName_{cid}", "introduction"), ("desc", k, "biography")],
                             protagonist=protagonist):
            misc_items.append(doc)

    seen_camp_texts: set[str] = set()
    for k in sorted((k for k in raw_tm.keys() if k.startswith("CampNodeDesc_")), key=_num_sort_key):
        cid = k[len("CampNodeDesc_"):]
        txt = _clean_raw(raw_tm, k, protagonist)
        if not txt or (txt.startswith("这里是战术的图书馆") and txt in seen_camp_texts):
            continue
        seen_camp_texts.add(txt)
        if doc := _emit_doc(tm, "glossary", "archive", f"campnode:{cid}", f"阵营实战笔记 {cid}",
                             "glossary/05_零号空洞失物与探索档案.md",
                             [("name", f"CampNodeName_{cid}", "introduction"), ("desc", k, "biography")],
                             protagonist=protagonist):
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
            if doc := _emit_doc(tm, "glossary", "archive", f"bmw_treasure:{tid}", f"第三季图鉴藏品 {tid}",
                                 "glossary/05_零号空洞失物与探索档案.md",
                                 [("name", nk, "introduction"), ("simple", sk, "introduction"), ("desc", dk, "biography")],
                                 protagonist=protagonist):
                misc_items.append(doc)
                tr_table_docs += 1
    _warn_if_empty("FileCfg/BMWTreasureCollectionConfigTemplateTb.json", len(tr_rows), tr_table_docs)
    for k in sorted(raw_tm.keys()):
        if k.startswith("BMW_TreasureDesc_") and k not in seen_tr_keys:
            tid = k[len("BMW_TreasureDesc_"):]
            num = str(int(tid)) if tid.isdigit() else tid
            if doc := _emit_doc(tm, "glossary", "archive", f"bmw_treasure:{tid}", f"第三季图鉴藏品 {tid}",
                                 "glossary/05_零号空洞失物与探索档案.md",
                                 [("name", f"BMW_TreasureName_{num}", "introduction"), ("desc", k, "biography")],
                                 protagonist=protagonist):
                misc_items.append(doc)
    add_archive_section("七、空洞机制节点、战术笔记与第三季图鉴藏品", misc_items)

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
        if doc := _emit_doc(tm, "glossary", "archive", f"hollow_event:{eid}", f"空洞奇遇 {eid}",
                             "glossary/05_零号空洞失物与探索档案.md", specs,
                             protagonist=protagonist, title_slots=()):
            ev_items.append(doc)
    add_archive_section("八、零号空洞奇遇与邦布商人事件", ev_items)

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

    # 4. Achievements, Trophies & Quest Chronicles (06_法厄同成就与任务纪事.md)
    chronicle_docs: list[dict[str, Any]] = []
    ach_items: list[dict[str, Any]] = []
    for k in sorted((k for k in raw_tm.keys() if k.startswith("AchievementDes_")), key=_num_sort_key):
        aid = k[len("AchievementDes_"):]
        if doc := _emit_doc(tm, "glossary", "chronicle", f"ach:{aid}", f"成就 {aid}",
                             "glossary/06_法厄同成就与任务纪事.md",
                             [("name", f"AchievementName_{aid}", "introduction"), ("desc", k, "other")],
                             protagonist=protagonist):
            ach_items.append(doc)
    trophy_items: list[dict[str, Any]] = []
    for k in sorted((k for k in raw_tm.keys() if k.startswith("PlayStation_Trophy_Des_")), key=_num_sort_key):
        tid = k[len("PlayStation_Trophy_Des_"):]
        if doc := _emit_doc(tm, "glossary", "chronicle", f"trophy:{tid}", f"奖杯 {tid}",
                             "glossary/06_法厄同成就与任务纪事.md",
                             [("name", f"PlayStation_Trophy_Name_{tid}", "introduction"), ("desc", k, "other")],
                             protagonist=protagonist):
            trophy_items.append(doc)
    loading_items: list[dict[str, Any]] = []
    for k in sorted((k for k in raw_tm.keys() if k.startswith("LoadingQuest_")), key=_num_sort_key):
        lid = k[len("LoadingQuest_"):]
        if len(_clean_raw(raw_tm, k, protagonist)) < 4:
            continue
        if doc := _emit_doc(tm, "glossary", "chronicle", f"loading:{lid}", f"任务加载纪事 {lid}",
                             "glossary/06_法厄同成就与任务纪事.md",
                             [("desc", k, "biography")],
                             protagonist=protagonist):
            loading_items.append(doc)
    vhs_perf_items: list[dict[str, Any]] = []
    seen_vhs_perf: set[tuple[str, str]] = set()
    for k in sorted((k for k in raw_tm.keys() if k.startswith("Quest_VHSPerformDesc_")), key=_num_sort_key):
        vid = k[len("Quest_VHSPerformDesc_"):]
        vname = _clean_raw(raw_tm, f"Quest_VHSPerformName_{vid}", protagonist)
        vdesc = _clean_raw(raw_tm, k, protagonist)
        if not vdesc or (vname, vdesc) in seen_vhs_perf:
            continue
        seen_vhs_perf.add((vname, vdesc))
        if doc := _emit_doc(tm, "glossary", "chronicle", f"vhs_perform:{vid}", vname or f"录像带纪事 {vid}",
                             "glossary/06_法厄同成就与任务纪事.md",
                             [("name", f"Quest_VHSPerformName_{vid}", "introduction"), ("desc", k, "biography")],
                             protagonist=protagonist):
            vhs_perf_items.append(doc)

    seen_intro_keys = used_intro_keys or set()
    intro_items: list[dict[str, Any]] = []
    for k in sorted((k for k in raw_tm.keys() if k.startswith("Intro_") and k not in seen_intro_keys), key=_num_sort_key):
        iid = k[len("Intro_"):]
        cleaned = _clean_raw(raw_tm, k, protagonist)
        if len(_CJK_RE.findall(cleaned)) < 4 or _INTRO_PLACEHOLDER_RE.search(cleaned):
            continue
        if doc := _emit_doc(tm, "glossary", "chronicle", f"intro:{iid}", f"剧情提要 {iid}",
                             "glossary/06_法厄同成就与任务纪事.md",
                             [("desc", k, "biography")],
                             protagonist=protagonist):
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

    return {
        "lore_codex": len(codex_docs),
        "lore_enemies": len(enemy_docs),
        "lore_archives": archive_total,
        "lore_chronicles": len(chronicle_docs),
    }


# ---------------------------------------------------------------------------
# 2. Random Play Cinema Completion
# ---------------------------------------------------------------------------


def extract_cinema_extra(tm: TextMap, cinema_dir: Path, *, protagonist: str = "M") -> dict[str, int]:
    cinema_dir.mkdir(parents=True, exist_ok=True)
    raw_tm = _raw_map(tm)

    # 1. VHS Collection & Trending Requests (02_录像带馆藏与顾客求片.md)
    vhs_docs: list[dict[str, Any]] = []
    for k in sorted((k for k in raw_tm.keys() if k.startswith("VHSCollection_Desc_")), key=_num_sort_key):
        vid = k[len("VHSCollection_Desc_"):]
        if doc := _emit_doc(tm, "cinema", "vhs", vid, f"录像带 {vid}",
                             "cinema/02_录像带馆藏与顾客求片.md",
                             [("name", f"VHSCollection_Name_{vid}", "introduction"), ("desc", k, "biography")],
                             protagonist=protagonist):
            vhs_docs.append(doc)

    req_docs: list[dict[str, Any]] = []
    for k in sorted((k for k in raw_tm.keys() if k.startswith("VHSTrending_Desc_")), key=_num_sort_key):
        rid = k[len("VHSTrending_Desc_"):]
        if doc := _emit_doc(tm, "cinema", "vhs_request", rid, f"顾客求片 #{rid}",
                             "cinema/02_录像带馆藏与顾客求片.md",
                             [("desc", k, "biography"),
                              ("tips", f"VHSTrending_Tips_{rid}", "commentary"),
                              ("all_tips", f"VHSTrending_AllTips_{rid}", "commentary")],
                             protagonist=protagonist):
            req_docs.append(doc)

    vhs_md = [
        "# Random Play 录像带馆藏与顾客求片故事\n",
        f"> 收录本店在架录像带馆藏介绍（{len(vhs_docs)} 部）与顾客租片需求（{len(req_docs)} 条）。\n",
        "## 一、录像带馆藏物语\n",
    ]
    for doc in vhs_docs:
        vhs_md.append(f"### 《{doc['title']}》（`{doc['id']}`）\n")
        if desc := doc["slots"].get("desc"):
            vhs_md.append(f"{_quote_block(desc)}\n")
    vhs_md.append("## 二、顾客求片心愿单\n")
    for doc in req_docs:
        vhs_md.append(f"### 求片记录 #{doc['id']}\n")
        if desc := doc["slots"].get("desc"):
            vhs_md.append(f"{_quote_block(desc)}\n")
        if tips := doc["slots"].get("tips") or doc["slots"].get("all_tips"):
            vhs_md.append(f"- **推荐提示**：{tips}\n")
    (cinema_dir / "02_录像带馆藏与顾客求片.md").write_text("\n".join(vhs_md), encoding="utf-8")

    # 2. Double-Date Cinema Dialogues (03_观影约会与银幕对白.md)
    by_movie: dict[str, list[tuple[int, str]]] = defaultdict(list)
    for k in raw_tm.keys():
        m = _DOUBLE_DATE_MOVIE_RE.match(k)
        if m:
            by_movie[m.group(1)].append((int(m.group(2)), k))

    dd_docs: list[dict[str, Any]] = []
    for mid in sorted(by_movie.keys()):
        movie_name = (
            _clean_raw(raw_tm, f"Cinema_CinemaConfig_{mid}_Tittle", protagonist)
            or _clean_raw(raw_tm, f"Cinema_CinemaConfig_{mid}_Name", protagonist)
            or f"观影约会影片 #{mid}"
        )
        specs = [
            (f"line_{seq}", key, "daily")
            for seq, key in sorted(by_movie[mid], key=lambda item: (item[0], item[1]))
        ]
        if doc := _emit_doc(tm, "cinema", "double_date", mid, movie_name,
                             "cinema/03_观影约会与银幕对白.md", specs,
                             protagonist=protagonist, title_slots=()):
            dd_docs.append(doc)

    dd_md = [
        "# 观影约会与银幕互动对白\n",
        f"> 收录「引力映话」等观影约会中的银幕台词、反应选项与陪同心声（共 {len(dd_docs)} 场）。\n",
    ]
    for doc in dd_docs:
        dd_md.append(f"## {doc['id']}. 《{doc['title']}》\n")
        for _, key, text in doc["lines"]:
            dd_md.append(f"- {text} (`{key}`)")
        dd_md.append("")
    (cinema_dir / "03_观影约会与银幕对白.md").write_text("\n".join(dd_md), encoding="utf-8")

    return {
        "lore_vhs": len(vhs_docs),
        "lore_vhs_requests": len(req_docs),
        "lore_double_date_movies": len(dd_docs),
        "lore_double_date_lines": sum(len(d["lines"]) for d in dd_docs),
    }


# ---------------------------------------------------------------------------
# 3. Calling Cards & Flavor Collectibles
# ---------------------------------------------------------------------------


def extract_equipment_extra(
    tm: TextMap,
    equip_dir: Path,
    *,
    handled_awaken_ids: set[str] | None = None,
    protagonist: str = "M",
) -> dict[str, int]:
    equip_dir.mkdir(parents=True, exist_ok=True)
    raw_tm = _raw_map(tm)
    handled_awaken_ids = handled_awaken_ids or set()

    groups: list[tuple[str, list[dict[str, Any]]]] = []

    def add_group(title: str, docs: list[dict[str, Any]]) -> None:
        if docs:
            groups.append((title, docs))

    # 1. CallingCard_*
    cc_docs = []
    for k in sorted((k for k in raw_tm.keys() if k.startswith("CallingCard_") and k.endswith("_story")), key=_num_sort_key):
        cid = k[len("CallingCard_"):-len("_story")]
        if doc := _emit_doc(tm, "equipment", "calling_card", cid, f"名片 {cid}",
                             "equipment/05_名片物语与风味藏品.md",
                             [("name", f"CallingCard_{cid}_name", "introduction"),
                              ("des", f"CallingCard_{cid}_des", "introduction"),
                              ("story", k, "biography")],
                             protagonist=protagonist):
            cc_docs.append(doc)
    add_group("一、代理人与活动名片物语", cc_docs)

    # 2. LiveWallpaper_*
    wp_docs = []
    for k in sorted(raw_tm.keys()):
        if not k.startswith("LiveWallpaper_story"):
            continue
        suf = k[len("LiveWallpaper_story"):]
        if not suf:
            # Skip generic template containing "{0}".
            continue
        eid = suf.lstrip("_")
        if doc := _emit_doc(tm, "equipment", "wallpaper", eid, f"动态壁纸 {eid}",
                             "equipment/05_名片物语与风味藏品.md",
                             [("name", f"LiveWallpaper_name{suf}", "introduction"), ("story", k, "biography")],
                             protagonist=protagonist):
            wp_docs.append(doc)
    add_group("二、动态壁纸影像物语", wp_docs)

    # 3. Item_AvatarAction_Story_*
    act_docs = []
    for k in sorted(raw_tm.keys()):
        if k.startswith("Item_AvatarAction_Story_"):
            aid = k[len("Item_AvatarAction_Story_"):]
            if doc := _emit_doc(tm, "equipment", "avatar_action", aid, f"纪念动作 {aid}",
                                 "equipment/05_名片物语与风味藏品.md",
                                 [("name", f"Item_AvatarAction_Name_{aid}", "introduction"),
                                  ("des", f"Item_AvatarAction_Desc_{aid}", "introduction"),
                                  ("story", k, "biography")],
                                 protagonist=protagonist):
                act_docs.append(doc)
    add_group("三、角色纪念动作与赠礼", act_docs)

    # 4. Accessoriy_Desc_*
    acc_docs = []
    for k in sorted((k for k in raw_tm.keys() if k.startswith("Accessoriy_Desc_")), key=_num_sort_key):
        aid = k[len("Accessoriy_Desc_"):]
        if doc := _emit_doc(tm, "equipment", "accessory", aid, f"绳匠饰品 {aid}",
                             "equipment/05_名片物语与风味藏品.md",
                             [("name", f"Accessoriy_{aid}", "introduction"), ("story", k, "biography")],
                             protagonist=protagonist):
            acc_docs.append(doc)
    add_group("四、绳匠配饰物语", acc_docs)

    # 5. Item_SuibianTemple_*
    st_docs = []
    for k in sorted(raw_tm.keys()):
        if m := _SUIBIAN_STORYDESC_RE.match(k):
            slug, idx = m.group(1), m.group(2)
            eid = f"{slug}_{idx}"
            if doc := _emit_doc(tm, "equipment", "suibian_item", eid, f"随便观器物 {eid}",
                                 "equipment/05_名片物语与风味藏品.md",
                                 [("name", f"Item_SuibianTemple_{slug}_Name{idx}", "introduction"),
                                  ("des", f"Item_SuibianTemple_{slug}_Desc{idx}", "introduction"),
                                  ("story", k, "biography")],
                                 protagonist=protagonist):
                st_docs.append(doc)
        elif m := _SUIBIAN_STORY_RE.match(k):
            slug = m.group(1)
            des_k = f"Item_SuibianTemple_{slug}_des" if f"Item_SuibianTemple_{slug}_des" in raw_tm else f"Item_SuibianTemple_{slug}_Desc"
            if doc := _emit_doc(tm, "equipment", "suibian_item", slug, f"随便观器物 {slug}",
                                 "equipment/05_名片物语与风味藏品.md",
                                 [("name", f"Item_SuibianTemple_{slug}_name", "introduction"),
                                  ("des", des_k, "introduction"),
                                  ("story", k, "biography")],
                                 protagonist=protagonist):
                st_docs.append(doc)
    add_group("五、随便观与卫非地风物藏品", st_docs)

    # 6. Sidebar_Decoration_Item_*_Desc
    dec_docs = []
    for k in sorted(raw_tm.keys()):
        if k.startswith("Sidebar_Decoration_Item_") and k.endswith("_Desc"):
            sid = k[len("Sidebar_Decoration_Item_"):-len("_Desc")]
            txt = _clean_raw(raw_tm, k, protagonist)
            if not txt or txt.startswith("选择此项"):
                continue
            if doc := _emit_doc(tm, "equipment", "decoration", sid, f"导览装饰 {sid}",
                                 "equipment/05_名片物语与风味藏品.md",
                                 [("name", f"Sidebar_Decoration_Item_{sid}", "introduction"), ("story", k, "biography")],
                                 protagonist=protagonist):
                dec_docs.append(doc)
    add_group("六、功能导览界面装饰", dec_docs)

    # 7. Flavor Materials (MonsterCard items, RAB, AvatarBreakMaterial, WeaponBreak, unhandled AvatarAwaken)
    mat_docs = []
    for prefix, suffix, name_suf, tag in (
        ("Item_MonsterCard_", "_story", "_name", "mc"),
        ("Item_RAB_", "_Story", "_Name", "rab"),
        ("Item_AvatarBreakMaterial_", "_story", "_name", "abm"),
        ("Item_WeaponBreak_", "_story", "_name", "wb"),
        ("Item_AvatarAwaken_", "_Story", "_Name", "awaken"),
    ):
        for k in sorted(raw_tm.keys()):
            if not (k.startswith(prefix) and k.endswith(suffix)):
                continue
            mid = k[len(prefix):-len(suffix)]
            if tag == "awaken" and mid in handled_awaken_ids:
                continue
            if doc := _emit_doc(tm, "equipment", "material", f"{tag}:{mid}", f"造物文献 {mid}",
                                 "equipment/05_名片物语与风味藏品.md",
                                 [("name", f"{prefix}{mid}{name_suf}", "introduction"), ("story", k, "biography")],
                                 protagonist=protagonist):
                mat_docs.append(doc)
    add_group("七、训练卡、晋升徽章与音擎组件物语", mat_docs)

    # 8. Suibian Temple Trade Orders (OrderDesc_* / OrderName_* / OrderTarget_*)
    order_docs = []
    for k in sorted((k for k in raw_tm.keys() if k.startswith("OrderDesc_")), key=_num_sort_key):
        oid = k[len("OrderDesc_"):]
        if doc := _emit_doc(tm, "equipment", "suibian_order", oid, f"随便观委托 {oid}",
                             "equipment/05_名片物语与风味藏品.md",
                             [("name", f"OrderName_{oid}", "introduction"),
                              ("target", f"OrderTarget_{oid}", "other"),
                              ("desc", k, "biography")],
                             protagonist=protagonist):
            order_docs.append(doc)
    add_group("八、随便观委托物语", order_docs)

    total = sum(len(docs) for _, docs in groups)
    md = [
        "# 新艾利都名片物语、壁纸与风味造物\n",
        f"> 收录代理人名片、动态壁纸、纪念饰品、随便观风物与材料物语（共 {total} 项）。\n",
    ]
    for gtitle, docs in groups:
        md.append(f"## {gtitle}（{len(docs)} 项）\n")
        for doc in docs:
            md.append(f"### {doc['title']}（`{doc['id']}`）\n")
            for slot, _, text in doc["lines"]:
                if slot == "name":
                    continue
                md.append(f"{_quote_block(text)}\n")
    (equip_dir / "05_名片物语与风味藏品.md").write_text("\n".join(md), encoding="utf-8")

    return {"lore_flavor_items": total}


# ---------------------------------------------------------------------------
# 4. Newsstand, Community Forum, Mail & HSC Stories
# ---------------------------------------------------------------------------


def extract_interknot_extra(
    tm: TextMap,
    knot_dir: Path,
    data_paths: dict[str, Path] | None = None,
    *,
    protagonist: str = "M",
) -> dict[str, int]:
    knot_dir.mkdir(parents=True, exist_ok=True)
    raw_tm = _raw_map(tm)

    # 1. Newsstand & BMW Community Forum (03_报刊亭新闻与社区热议.md)
    news_schema = PHASE1_TABLE_FIELDS["Newsstand"]
    news_docs: list[dict[str, Any]] = []
    seen_news_titles: set[str] = set()
    news_rows = _load_table(data_paths, "FileCfg/NewsstandConfigTemplateTb.json")
    news_table_docs = 0
    for row in news_rows:
        nid = str(field_value(row, news_schema["id"], ""))
        tk = str(field_value(row, news_schema["title_key"], "") or "")
        dk = str(field_value(row, news_schema["desc_key"], "") or "")
        if nid and (tk or dk):
            if tk:
                seen_news_titles.add(tk)
            if doc := _emit_doc(tm, "interknot", "news", nid, f"报刊新闻 {nid}",
                                 "interknot/03_报刊亭新闻与社区热议.md",
                                 [("title", tk, "introduction"), ("desc", dk, "biography")],
                                 protagonist=protagonist):
                news_docs.append(doc)
                news_table_docs += 1
    _warn_if_empty("FileCfg/NewsstandConfigTemplateTb.json", len(news_rows), news_table_docs)
    for k in sorted((k for k in raw_tm.keys() if k.startswith("NewsTitle_") and k not in seen_news_titles), key=_num_sort_key):
        nid = k[len("NewsTitle_"):]
        if doc := _emit_doc(tm, "interknot", "news", nid, f"报刊新闻 {nid}",
                             "interknot/03_报刊亭新闻与社区热议.md",
                             [("title", k, "introduction"), ("desc", f"NewsDesc_{nid}", "biography")],
                             protagonist=protagonist):
            news_docs.append(doc)

    ad_schema = PHASE1_TABLE_FIELDS["NewsAD"]
    ad_docs: list[dict[str, Any]] = []
    seen_ads: set[str] = set()
    ad_rows = _load_table(data_paths, "FileCfg/NewsADConfigTemplateTb.json")
    ad_table_docs = 0
    for row in ad_rows:
        aid = str(field_value(row, ad_schema["id"], ""))
        dk = str(field_value(row, ad_schema["desc_key"], "") or "")
        if aid and dk:
            seen_ads.add(dk)
            if doc := _emit_doc(tm, "interknot", "news_ad", aid, f"报刊广告 {aid}",
                                 "interknot/03_报刊亭新闻与社区热议.md",
                                 [("desc", dk, "other")],
                                 protagonist=protagonist):
                ad_docs.append(doc)
                ad_table_docs += 1
    _warn_if_empty("FileCfg/NewsADConfigTemplateTb.json", len(ad_rows), ad_table_docs)
    for k in sorted((k for k in raw_tm.keys() if k.startswith("NewsADDesc_") and k not in seen_ads), key=_num_sort_key):
        aid = k[len("NewsADDesc_"):]
        if doc := _emit_doc(tm, "interknot", "news_ad", aid, f"报刊广告 {aid}",
                             "interknot/03_报刊亭新闻与社区热议.md",
                             [("desc", k, "other")],
                             protagonist=protagonist):
            ad_docs.append(doc)

    # BMW Community Forum
    ev_schema = PHASE1_TABLE_FIELDS["BMWEvent"]
    chat_schema = PHASE1_TABLE_FIELDS["BMWNetChat"]
    chat_by_id: dict[str, tuple[str, str]] = {}
    for row in _load_table(data_paths, "FileCfg/BMWEventNetChatTemplateTb.json"):
        cid = field_value(row, chat_schema["id"])
        uk = str(field_value(row, chat_schema["user_key"], "") or "")
        ak = str(field_value(row, chat_schema["answer_key"], "") or "")
        if cid is not None:
            chat_by_id[str(cid)] = (uk, ak)

    ev_rows = _load_table(data_paths, "FileCfg/BMWEventCollectionConfigTemplateTb.json")
    bmw_posts: list[dict[str, Any]] = []
    for row in ev_rows:
        eid = str(field_value(row, ev_schema["id"], ""))
        nk = str(field_value(row, ev_schema["name_key"], "") or "")
        ck = str(field_value(row, ev_schema["content_key"], "") or "")
        if not eid:
            continue
        specs: list[tuple[str, str, str]] = [
            ("title", nk, "introduction"),
            ("content", ck, "biography"),
        ]
        chat_ids = field_value(row, ev_schema["chat_ids"], []) or []
        if isinstance(chat_ids, list):
            for idx, chat_id in enumerate(chat_ids):
                if str(chat_id) in chat_by_id:
                    uk, ak = chat_by_id[str(chat_id)]
                    specs.append((f"user_{idx}", uk, "commentary"))
                    specs.append((f"reply_{idx}", ak, "commentary"))
        if doc := _emit_doc(tm, "interknot", "bmw_post", eid, f"热议话题 {eid}",
                             "interknot/03_报刊亭新闻与社区热议.md",
                             specs, protagonist=protagonist):
            bmw_posts.append(doc)
    _warn_if_empty("FileCfg/BMWEventCollectionConfigTemplateTb.json", len(ev_rows), len(bmw_posts))

    news_md = [
        "# 六分街「嗷呜」报刊亭新闻与布亚斯特社区热议\n",
        f"> 收录报刊亭新闻（{len(news_docs)} 条）、报刊广告（{len(ad_docs)} 条）与第三季社区事件热议（{len(bmw_posts)} 篇）。\n",
        "## 一、报刊亭新闻头条\n",
    ]
    for doc in news_docs:
        news_md.append(f"### {doc['title']}（`{doc['id']}`）\n")
        if desc := doc["slots"].get("desc"):
            news_md.append(f"{_quote_block(desc)}\n")
    if ad_docs:
        news_md.append("## 二、报刊广告栏\n")
        for doc in ad_docs:
            news_md.append(f"- {doc['slots'].get('desc', '')} (`{doc['id']}`)")
        news_md.append("")
    if bmw_posts:
        news_md.append("## 三、布亚斯特社区热点事件与网友热议\n")
        for doc in bmw_posts:
            news_md.append(f"### {doc['title']}（`{doc['id']}`）\n")
            if content := doc["slots"].get("content"):
                news_md.append(f"{_quote_block(content)}\n")
            reply_indices = sorted(
                int(k[len("reply_"):])
                for k in doc["slots"]
                if k.startswith("reply_") and k[len("reply_"):].isdigit()
            )
            for idx in reply_indices:
                u = doc["slots"].get(f"user_{idx}")
                r = doc["slots"].get(f"reply_{idx}")
                if r:
                    news_md.append(f"- **{u or '网友'}**：{r}")
            news_md.append("")
    (knot_dir / "03_报刊亭新闻与社区热议.md").write_text("\n".join(news_md), encoding="utf-8")

    # 2. Mail & Birthday Letters (04_邮件档案与生日祝福.md)
    mail_docs: list[dict[str, Any]] = []
    for suffix, mid in (("", "birthday_1st"), ("_2nd", "birthday_2nd"), ("_3rd", "birthday_3rd")):
        if doc := _emit_doc(tm, "interknot", "mail", mid, f"生日贺信 {mid}",
                             "interknot/04_邮件档案与生日祝福.md",
                             [("title", f"PlayerBirthday_EmailTitle{suffix}", "introduction"),
                              ("sender", f"PlayerBirthday_EmailSender{suffix}", "introduction"),
                              ("body", f"PlayerBirthday_Email{suffix}", "biography")],
                             protagonist=protagonist, title_slots=("title",)):
            mail_docs.append(doc)

    mail_schema = PHASE1_TABLE_FIELDS["Email"]
    seen_mail_descs: set[str] = set()
    mail_rows = _load_table(data_paths, "FileCfg/EmailConfigTemplateTb.json")
    cfg_mail_docs = 0
    for row in mail_rows:
        eid = str(field_value(row, mail_schema["id"], ""))
        sk = str(field_value(row, mail_schema["sender_key"], "") or "")
        tk = str(field_value(row, mail_schema["title_key"], "") or "")
        dk = str(field_value(row, mail_schema["desc_key"], "") or "")
        if eid and dk:
            seen_mail_descs.add(dk)
            if doc := _emit_doc(tm, "interknot", "mail", f"cfg:{eid}", f"系统邮件 {eid}",
                                 "interknot/04_邮件档案与生日祝福.md",
                                 [("title", tk, "introduction"), ("sender", sk, "introduction"), ("body", dk, "biography")],
                                 protagonist=protagonist, title_slots=("title",)):
                mail_docs.append(doc)
                cfg_mail_docs += 1
    _warn_if_empty("FileCfg/EmailConfigTemplateTb.json", len(mail_rows), cfg_mail_docs)

    for k in sorted(raw_tm.keys()):
        if k.startswith("SystemEmail_EmailDesc_") and k not in seen_mail_descs:
            suf = k[len("SystemEmail_EmailDesc_"):]
            if doc := _emit_doc(tm, "interknot", "mail", f"sys:{suf}", f"系统邮件 {suf}",
                                 "interknot/04_邮件档案与生日祝福.md",
                                 [("title", f"SystemEmail_EmailTitle_{suf}", "introduction"),
                                  ("sender", f"SystemEmail_Sender_{suf}", "introduction"),
                                  ("body", k, "biography")],
                                 protagonist=protagonist, title_slots=("title",)):
                mail_docs.append(doc)
        elif k.startswith("SystemEmail_Email_") and k not in seen_mail_descs:
            suf = k[len("SystemEmail_Email_"):]
            if doc := _emit_doc(tm, "interknot", "mail", f"notice:{suf}", f"通知邮件 {suf}",
                                 "interknot/04_邮件档案与生日祝福.md",
                                 [("body", k, "biography")],
                                 protagonist=protagonist):
                mail_docs.append(doc)

    mail_md = [
        "# 绳匠信箱：生日祝福与官方邮件档案\n",
        f"> 收录法厄同生日贺信与系统通知邮件（共 {len(mail_docs)} 封）。\n",
    ]
    for doc in mail_docs:
        sender = doc["slots"].get("sender", "")
        mail_md.append(f"## {doc['title']}" + (f"（发件人：{sender}）" if sender else "") + f" (`{doc['id']}`)\n")
        if body := doc["slots"].get("body"):
            mail_md.append(f"{_quote_block(body)}\n")
    (knot_dir / "04_邮件档案与生日祝福.md").write_text("\n".join(mail_md), encoding="utf-8")

    # 3. HSC Civic / Security Stories (05_治安局与市井事件记录.md)
    hsc_groups: dict[str, list[tuple[str, str]]] = defaultdict(list)
    for k in sorted(raw_tm.keys()):
        if not k.startswith("HSC_"):
            continue
        if m := _HSC_STORY_KEY_RE.match(k):
            ver, field_part, story_id = m.group(1), m.group(2), m.group(3)
            gid = f"{ver}_{story_id}"
            hsc_groups[gid].append((field_part, k))
        elif m := _HSC_DAY_KEY_RE.match(k):
            kind, day, seq = m.group(1), m.group(2), m.group(3)
            hsc_groups[f"Civic_{day}"].append((f"{kind}_{seq}", k))
        elif k.startswith(("HSC_BlackScreen_", "HSC_Note_")):
            hsc_groups["Misc_Notes"].append((k[4:], k))

    _HSC_FIELD_ORDER = ("Name", "Outline", "Detail", "Event", "Option01", "EventReturn01Option",
                        "EventReturn01", "Option02", "EventReturn02Option", "EventReturn02")
    hsc_docs: list[dict[str, Any]] = []
    for gid in sorted(hsc_groups.keys(), key=_num_sort_key):
        entries = hsc_groups[gid]
        entries.sort(key=lambda item: (_HSC_FIELD_ORDER.index(item[0]) if item[0] in _HSC_FIELD_ORDER else 50, item[0], item[1]))
        specs = []
        for slot, key in entries:
            skind = "introduction" if slot == "Name" else "biography"
            specs.append((slot, key, skind))
        if doc := _emit_doc(tm, "interknot", "hsc_event", gid, f"市井事件 {gid}",
                             "interknot/05_治安局与市井事件记录.md",
                             specs, protagonist=protagonist, title_slots=("Name",)):
            hsc_docs.append(doc)

    hsc_md = [
        "# 治安局办证与市井事件互动记录\n",
        f"> 收录市民事务与活动互动事件故事（共 {len(hsc_docs)} 组）。\n",
    ]
    for doc in hsc_docs:
        hsc_md.append(f"## {doc['title']}（`{doc['id']}`）\n")
        for slot, key, text in doc["lines"]:
            if slot == "Name":
                continue
            hsc_md.append(f"- **[{slot}]** {text} (`{key}`)")
        hsc_md.append("")
    (knot_dir / "05_治安局与市井事件记录.md").write_text("\n".join(hsc_md), encoding="utf-8")

    return {
        "lore_news": len(news_docs) + len(ad_docs),
        "lore_bmw_posts": len(bmw_posts),
        "lore_mails": len(mail_docs),
        "lore_hsc_events": len(hsc_docs),
    }


# ---------------------------------------------------------------------------
# 5. Non-Playable Key NPC Profiles & Playable BMW Enrichment
# ---------------------------------------------------------------------------


def load_bmw_character_entries(
    raw_tm: Any,
    data_paths: dict[str, Path] | None,
    *,
    protagonist: str = "M",
) -> list[dict[str, Any]]:
    """Load BMW character collection entries and matching BMW_CharacterKeyDesc_* texts."""
    schema = PHASE1_TABLE_FIELDS["BMWCharacter"]
    rows = _load_table(data_paths, "FileCfg/BMWCharacterCollectionConfigTemplateTb.json")

    key_desc_by_id: dict[str, list[str]] = defaultdict(list)
    for k in sorted(raw_tm.keys()):
        if not k.startswith("BMW_CharacterKeyDesc_"):
            continue
        suf = k[len("BMW_CharacterKeyDesc_"):]
        if suf == "9999":
            continue
        if len(suf) == 4 and suf.isdigit():
            key_desc_by_id[suf].append(k)
        elif len(suf) == 6 and suf.isdigit():
            key_desc_by_id[suf[:4]].append(k)

    entries: list[dict[str, Any]] = []
    seen_cids: set[str] = set()
    for row in rows:
        cid = str(field_value(row, schema["id"], ""))
        nk = str(field_value(row, schema["name_key"], "") or "")
        dk = str(field_value(row, schema["desc_key"], "") or "")
        gk = str(field_value(row, schema["group_key"], "") or "")
        if not cid or cid in seen_cids:
            continue
        name = _clean_raw(raw_tm, nk, protagonist)
        if not name or name == "？？？":
            continue
        seen_cids.add(cid)
        group_name = _clean_raw(raw_tm, gk, protagonist) or "新艾利都"
        desc_text = _clean_raw(raw_tm, dk, protagonist)
        extra_keys: list[str] = []
        extra_texts: list[str] = []
        for ek in key_desc_by_id.get(cid, []):
            if etxt := _clean_raw(raw_tm, ek, protagonist):
                extra_keys.append(ek)
                extra_texts.append(etxt)
        entries.append({
            "id": cid,
            "name": name,
            "group_name": group_name,
            "name_key": nk,
            "group_key": gk,
            "desc_key": dk,
            "desc_text": desc_text,
            "extra_keys": extra_keys,
            "extra_texts": extra_texts,
            "row": row,
        })
    _warn_if_empty("FileCfg/BMWCharacterCollectionConfigTemplateTb.json", len(rows), len(entries))
    return entries


def extract_npc_profiles(
    tm: TextMap,
    agents_dir: Path,
    data_paths: dict[str, Path] | None,
    playable_name_to_aid: dict[str, str],
    *,
    protagonist: str = "M",
    npc_dialogue_streams: dict[str, list[dict[str, Any]]] | None = None,
    bmw_entries: list[dict[str, Any]] | None = None,
    merged_bmw_ids: set[str] | None = None,
) -> dict[str, int]:
    """Attach remaining BMW character dossiers to playable agents or emit NPC profiles."""
    agents_dir.mkdir(parents=True, exist_ok=True)
    raw_tm = _raw_map(tm)
    machine = getattr(tm, "machine", None)
    schema = PHASE1_TABLE_FIELDS["BMWCharacter"]
    npc_streams = npc_dialogue_streams or {}
    entries = bmw_entries if bmw_entries is not None else load_bmw_character_entries(raw_tm, data_paths, protagonist=protagonist)
    already_merged = set(merged_bmw_ids or ())

    npc_docs: list[dict[str, Any]] = []
    merged_count = 0
    for entry in entries:
        cid = entry["id"]
        if cid in already_merged:
            continue
        name = entry["name"]
        group_name = entry["group_name"]
        nk, gk, dk = entry["name_key"], entry["group_key"], entry["desc_key"]
        extra_keys = entry["extra_keys"]
        row = entry["row"]

        aid = playable_name_to_aid.get(name) or playable_name_to_aid.get(name.replace(" ", ""))
        if aid:
            if machine is not None:
                doc = machine.documents.get(f"lore:agents:agent:{aid}")
                if doc is not None:
                    existing_keys = {item.get("source_key") for item in doc.get("items", [])}
                    prev = machine.current
                    machine.current = doc
                    if entry["desc_text"] and dk not in existing_keys:
                        machine.source(dk, section_kind="biography", section_title="人物志")
                    for ek in extra_keys:
                        if ek not in existing_keys:
                            machine.source(ek, section_kind="biography", section_title="人物志")
                    machine.current = prev
            merged_count += 1
            continue

        specs: list[tuple[str, str, str]] = [
            ("name", nk, "introduction"),
            ("group", gk, "introduction"),
            ("desc", dk, "introduction"),
        ]
        for idx, ek in enumerate(extra_keys):
            specs.append((f"key_desc_{idx}", ek, "biography"))
        doc_info = _emit_doc(
            tm, "agents", "npc", cid, name,
            "agents/14_人物志与重要NPC.md",
            specs, protagonist=protagonist,
            title_slots=("name",), section_title="人物志",
        )
        if doc_info:
            if machine is not None:
                mdoc = machine.documents.get(f"lore:agents:npc:{cid}")
                if mdoc is not None:
                    mdoc["profile"] = {
                        "faction": group_name,
                        "facts": [{
                            "field": "faction",
                            "value": group_name,
                            "item_index": None,
                            "source_ref": {
                                "file": "FileCfg/BMWCharacterCollectionConfigTemplateTb.json",
                                "field": field_name(row, schema["group_key"]),
                                "id": cid,
                            },
                        }],
                    }
            npc_docs.append({**doc_info, "group": group_name})

    # Also ensure non-BMW special NPCs (e.g. cat_inkky) with retained dialogue streams become NPC profiles.
    npc_meta = {"cat_inkky": ("流浪猫小黑", "六分街")}
    docs_by_id = {d["id"]: d for d in npc_docs}
    for cid, stream_rows in sorted(npc_streams.items()):
        retained_rows = [r for r in stream_rows if r.get("retained")]
        if not retained_rows:
            continue
        if cid not in docs_by_id and cid in npc_meta:
            npc_name, npc_grp = npc_meta[cid]
            doc_entry = {"id": cid, "title": npc_name, "slots": {}, "lines": [], "group": npc_grp}
            npc_docs.append(doc_entry)
            docs_by_id[cid] = doc_entry
            if machine is not None:
                mdoc = machine.begin("agents", cid, npc_name, "agents/14_人物志与重要NPC.md", doc_type="npc")
                mdoc["profile"] = {
                    "faction": npc_grp,
                    "facts": [{
                        "field": "faction",
                        "value": npc_grp,
                        "item_index": None,
                        "source_ref": {"source": "PartnerCat / PartnerCatTrust", "id": cid},
                    }],
                }
                machine.end()
        if machine is not None:
            mdoc = machine.documents.get(f"lore:agents:npc:{cid}")
            if mdoc is None:
                raise ValueError(f"retained NPC interaction has no NPC document: {cid}")
            for row in sorted(
                retained_rows,
                key=lambda r: (r["scope"], r["family"], r["scene"], sequence_order(r["sequence"]), r["source_key"]),
            ):
                scene_identity = f"{row['scope']}|{row['family']}|{row.get('event_tag') or ''}|{row['scene']}"
                skind = "trust" if row["family"] == "GalGame" else "bubble" if "Bubble" in row["family"] else "daily"
                stitle = f"{row['scope']} · {row['scene']}"
                machine.audit(mdoc, "agents/dialogue-audit.jsonl", row, section_kind=skind,
                              section_title=stitle, scene_id=scene_identity, scene_title=stitle)

    npc_md = [
        "# 新艾利都人物志与重要 NPC 档案\n",
        f"> 收录非自机关键人物的官方人物志与随主线解锁的履历记录（共 {len(npc_docs)} 位）。\n",
    ]
    for doc in npc_docs:
        npc_md.append(f"## {doc['title']}（{doc['group']} · `{doc['id']}`）\n")
        for slot, _, text in doc["lines"]:
            if slot in ("name", "group"):
                continue
            npc_md.append(f"{_quote_block(text)}\n")
        retained_rows = [r for r in npc_streams.get(doc["id"], []) if r.get("retained")]
        if retained_rows:
            by_scene: dict[tuple[str, str, str], list[dict[str, Any]]] = defaultdict(list)
            for row in retained_rows:
                by_scene[(row["scope"], row["family"], row["scene"])].append(row)
            for (scope, family, scene), srows in sorted(by_scene.items()):
                npc_md.append(f"### {scope} · {family} · `{scene}`\n")
                for row in sorted(srows, key=lambda r: (sequence_order(r["sequence"]), r["source_key"])):
                    npc_md.append(f"- {_record_line(row)} (`{row['source_key']}`)")
                npc_md.append("")
    (agents_dir / "14_人物志与重要NPC.md").write_text("\n".join(npc_md), encoding="utf-8")

    return {"lore_npcs": len(npc_docs), "lore_agent_bmw_merged": len(already_merged) + merged_count}
