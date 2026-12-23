"""Additional calling cards and item stories."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from ..textmap import TextMap
from .common import (
    _clean_raw,
    _emit_doc,
    _num_sort_key,
    _quote_block,
    _raw_map,
)

_SUIBIAN_STORYDESC_RE = re.compile(r"^Item_SuibianTemple_(.+)_StoryDesc(\d+)$")
_SUIBIAN_STORY_RE = re.compile(r"^Item_SuibianTemple_(.+)_story$")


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
    for k in sorted(
        (k for k in raw_tm.keys() if k.startswith("CallingCard_") and k.endswith("_story")), key=_num_sort_key
    ):
        cid = k[len("CallingCard_") : -len("_story")]
        if doc := _emit_doc(
            tm,
            "equipment",
            "calling_card",
            cid,
            f"名片 {cid}",
            "equipment/05_名片物语与风味藏品.md",
            [
                ("name", f"CallingCard_{cid}_name", "introduction"),
                ("des", f"CallingCard_{cid}_des", "introduction"),
                ("story", k, "biography"),
            ],
            protagonist=protagonist,
        ):
            cc_docs.append(doc)
    add_group("一、代理人与活动名片物语", cc_docs)

    # 2. LiveWallpaper_*
    wp_docs = []
    for k in sorted(raw_tm.keys()):
        if not k.startswith("LiveWallpaper_story"):
            continue
        suf = k[len("LiveWallpaper_story") :]
        if not suf:
            # Skip generic template containing "{0}".
            continue
        eid = suf.lstrip("_")
        if doc := _emit_doc(
            tm,
            "equipment",
            "wallpaper",
            eid,
            f"动态壁纸 {eid}",
            "equipment/05_名片物语与风味藏品.md",
            [("name", f"LiveWallpaper_name{suf}", "introduction"), ("story", k, "biography")],
            protagonist=protagonist,
        ):
            wp_docs.append(doc)
    add_group("二、动态壁纸影像物语", wp_docs)

    # 3. Item_AvatarAction_Story_*
    act_docs = []
    for k in sorted(raw_tm.keys()):
        if k.startswith("Item_AvatarAction_Story_"):
            aid = k[len("Item_AvatarAction_Story_") :]
            if doc := _emit_doc(
                tm,
                "equipment",
                "avatar_action",
                aid,
                f"纪念动作 {aid}",
                "equipment/05_名片物语与风味藏品.md",
                [
                    ("name", f"Item_AvatarAction_Name_{aid}", "introduction"),
                    ("des", f"Item_AvatarAction_Desc_{aid}", "introduction"),
                    ("story", k, "biography"),
                ],
                protagonist=protagonist,
            ):
                act_docs.append(doc)
    add_group("三、角色纪念动作与赠礼", act_docs)

    # 4. Accessoriy_Desc_*
    acc_docs = []
    for k in sorted((k for k in raw_tm.keys() if k.startswith("Accessoriy_Desc_")), key=_num_sort_key):
        aid = k[len("Accessoriy_Desc_") :]
        if doc := _emit_doc(
            tm,
            "equipment",
            "accessory",
            aid,
            f"绳匠饰品 {aid}",
            "equipment/05_名片物语与风味藏品.md",
            [("name", f"Accessoriy_{aid}", "introduction"), ("story", k, "biography")],
            protagonist=protagonist,
        ):
            acc_docs.append(doc)
    add_group("四、绳匠配饰物语", acc_docs)

    # 5. Item_SuibianTemple_*
    st_docs = []
    for k in sorted(raw_tm.keys()):
        if m := _SUIBIAN_STORYDESC_RE.match(k):
            slug, idx = m.group(1), m.group(2)
            eid = f"{slug}_{idx}"
            if doc := _emit_doc(
                tm,
                "equipment",
                "suibian_item",
                eid,
                f"随便观器物 {eid}",
                "equipment/05_名片物语与风味藏品.md",
                [
                    ("name", f"Item_SuibianTemple_{slug}_Name{idx}", "introduction"),
                    ("des", f"Item_SuibianTemple_{slug}_Desc{idx}", "introduction"),
                    ("story", k, "biography"),
                ],
                protagonist=protagonist,
            ):
                st_docs.append(doc)
        elif m := _SUIBIAN_STORY_RE.match(k):
            slug = m.group(1)
            des_k = (
                f"Item_SuibianTemple_{slug}_des"
                if f"Item_SuibianTemple_{slug}_des" in raw_tm
                else f"Item_SuibianTemple_{slug}_Desc"
            )
            if doc := _emit_doc(
                tm,
                "equipment",
                "suibian_item",
                slug,
                f"随便观器物 {slug}",
                "equipment/05_名片物语与风味藏品.md",
                [
                    ("name", f"Item_SuibianTemple_{slug}_name", "introduction"),
                    ("des", des_k, "introduction"),
                    ("story", k, "biography"),
                ],
                protagonist=protagonist,
            ):
                st_docs.append(doc)
    add_group("五、随便观与卫非地风物藏品", st_docs)

    # 6. Sidebar_Decoration_Item_*_Desc
    dec_docs = []
    for k in sorted(raw_tm.keys()):
        if k.startswith("Sidebar_Decoration_Item_") and k.endswith("_Desc"):
            sid = k[len("Sidebar_Decoration_Item_") : -len("_Desc")]
            txt = _clean_raw(raw_tm, k, protagonist)
            if not txt or txt.startswith("选择此项"):
                continue
            if doc := _emit_doc(
                tm,
                "equipment",
                "decoration",
                sid,
                f"导览装饰 {sid}",
                "equipment/05_名片物语与风味藏品.md",
                [("name", f"Sidebar_Decoration_Item_{sid}", "introduction"), ("story", k, "biography")],
                protagonist=protagonist,
            ):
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
            mid = k[len(prefix) : -len(suffix)]
            if tag == "awaken" and mid in handled_awaken_ids:
                continue
            if doc := _emit_doc(
                tm,
                "equipment",
                "material",
                f"{tag}:{mid}",
                f"造物文献 {mid}",
                "equipment/05_名片物语与风味藏品.md",
                [("name", f"{prefix}{mid}{name_suf}", "introduction"), ("story", k, "biography")],
                protagonist=protagonist,
            ):
                mat_docs.append(doc)
    add_group("七、训练卡、晋升徽章与音擎组件物语", mat_docs)

    # 8. Suibian Temple Trade Orders (OrderDesc_* / OrderName_* / OrderTarget_*)
    order_docs = []
    for k in sorted((k for k in raw_tm.keys() if k.startswith("OrderDesc_")), key=_num_sort_key):
        oid = k[len("OrderDesc_") :]
        if doc := _emit_doc(
            tm,
            "equipment",
            "suibian_order",
            oid,
            f"随便观委托 {oid}",
            "equipment/05_名片物语与风味藏品.md",
            [
                ("name", f"OrderName_{oid}", "introduction"),
                ("target", f"OrderTarget_{oid}", "other"),
                ("desc", k, "biography"),
            ],
            protagonist=protagonist,
        ):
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
