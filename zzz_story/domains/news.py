"""Newsstand, community posts, mail and civic events."""

from __future__ import annotations

import re
from collections import defaultdict
from pathlib import Path
from typing import Any

from ..filecfg import PHASE1_TABLE_FIELDS, field_value
from ..textmap import TextMap
from .common import (
    _emit_doc,
    _load_table,
    _num_sort_key,
    _quote_block,
    _raw_map,
    _warn_if_empty,
)

_HSC_STORY_KEY_RE = re.compile(r"^HSC_(V[234])_(.+?)_(Story\d+)$")
_HSC_DAY_KEY_RE = re.compile(r"^HSC_(Event|Option|StoryText)_(Day\d+)_(.+)$")


def _news(tm, raw_tm, knot_dir, data_paths, protagonist) -> tuple[int, int]:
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
            if doc := _emit_doc(
                tm,
                "interknot",
                "news",
                nid,
                f"报刊新闻 {nid}",
                "interknot/03_报刊亭新闻与社区热议.md",
                [("title", tk, "introduction"), ("desc", dk, "biography")],
                protagonist=protagonist,
            ):
                news_docs.append(doc)
                news_table_docs += 1
    _warn_if_empty("FileCfg/NewsstandConfigTemplateTb.json", len(news_rows), news_table_docs)
    for k in sorted(
        (k for k in raw_tm.keys() if k.startswith("NewsTitle_") and k not in seen_news_titles), key=_num_sort_key
    ):
        nid = k[len("NewsTitle_") :]
        if doc := _emit_doc(
            tm,
            "interknot",
            "news",
            nid,
            f"报刊新闻 {nid}",
            "interknot/03_报刊亭新闻与社区热议.md",
            [("title", k, "introduction"), ("desc", f"NewsDesc_{nid}", "biography")],
            protagonist=protagonist,
        ):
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
            if doc := _emit_doc(
                tm,
                "interknot",
                "news_ad",
                aid,
                f"报刊广告 {aid}",
                "interknot/03_报刊亭新闻与社区热议.md",
                [("desc", dk, "other")],
                protagonist=protagonist,
            ):
                ad_docs.append(doc)
                ad_table_docs += 1
    _warn_if_empty("FileCfg/NewsADConfigTemplateTb.json", len(ad_rows), ad_table_docs)
    for k in sorted(
        (k for k in raw_tm.keys() if k.startswith("NewsADDesc_") and k not in seen_ads), key=_num_sort_key
    ):
        aid = k[len("NewsADDesc_") :]
        if doc := _emit_doc(
            tm,
            "interknot",
            "news_ad",
            aid,
            f"报刊广告 {aid}",
            "interknot/03_报刊亭新闻与社区热议.md",
            [("desc", k, "other")],
            protagonist=protagonist,
        ):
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
        if doc := _emit_doc(
            tm,
            "interknot",
            "bmw_post",
            eid,
            f"热议话题 {eid}",
            "interknot/03_报刊亭新闻与社区热议.md",
            specs,
            protagonist=protagonist,
        ):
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
                int(k[len("reply_") :])
                for k in doc["slots"]
                if k.startswith("reply_") and k[len("reply_") :].isdigit()
            )
            for idx in reply_indices:
                u = doc["slots"].get(f"user_{idx}")
                r = doc["slots"].get(f"reply_{idx}")
                if r:
                    news_md.append(f"- **{u or '网友'}**：{r}")
            news_md.append("")
    (knot_dir / "03_报刊亭新闻与社区热议.md").write_text("\n".join(news_md), encoding="utf-8")
    return len(news_docs) + len(ad_docs), len(bmw_posts)


def _mail(tm, raw_tm, knot_dir, data_paths, protagonist) -> int:
    # 2. Mail & Birthday Letters (04_邮件档案与生日祝福.md)
    mail_docs: list[dict[str, Any]] = []
    for suffix, mid in (("", "birthday_1st"), ("_2nd", "birthday_2nd"), ("_3rd", "birthday_3rd")):
        if doc := _emit_doc(
            tm,
            "interknot",
            "mail",
            mid,
            f"生日贺信 {mid}",
            "interknot/04_邮件档案与生日祝福.md",
            [
                ("title", f"PlayerBirthday_EmailTitle{suffix}", "introduction"),
                ("sender", f"PlayerBirthday_EmailSender{suffix}", "introduction"),
                ("body", f"PlayerBirthday_Email{suffix}", "biography"),
            ],
            protagonist=protagonist,
            title_slots=("title",),
        ):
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
            if doc := _emit_doc(
                tm,
                "interknot",
                "mail",
                f"cfg:{eid}",
                f"系统邮件 {eid}",
                "interknot/04_邮件档案与生日祝福.md",
                [("title", tk, "introduction"), ("sender", sk, "introduction"), ("body", dk, "biography")],
                protagonist=protagonist,
                title_slots=("title",),
            ):
                mail_docs.append(doc)
                cfg_mail_docs += 1
    _warn_if_empty("FileCfg/EmailConfigTemplateTb.json", len(mail_rows), cfg_mail_docs)

    for k in sorted(raw_tm.keys()):
        if k.startswith("SystemEmail_EmailDesc_") and k not in seen_mail_descs:
            suf = k[len("SystemEmail_EmailDesc_") :]
            if doc := _emit_doc(
                tm,
                "interknot",
                "mail",
                f"sys:{suf}",
                f"系统邮件 {suf}",
                "interknot/04_邮件档案与生日祝福.md",
                [
                    ("title", f"SystemEmail_EmailTitle_{suf}", "introduction"),
                    ("sender", f"SystemEmail_Sender_{suf}", "introduction"),
                    ("body", k, "biography"),
                ],
                protagonist=protagonist,
                title_slots=("title",),
            ):
                mail_docs.append(doc)
        elif k.startswith("SystemEmail_Email_") and k not in seen_mail_descs:
            suf = k[len("SystemEmail_Email_") :]
            if doc := _emit_doc(
                tm,
                "interknot",
                "mail",
                f"notice:{suf}",
                f"通知邮件 {suf}",
                "interknot/04_邮件档案与生日祝福.md",
                [("body", k, "biography")],
                protagonist=protagonist,
            ):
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
    return len(mail_docs)


def _events(tm, raw_tm, knot_dir, protagonist) -> int:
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

    _HSC_FIELD_ORDER = (
        "Name",
        "Outline",
        "Detail",
        "Event",
        "Option01",
        "EventReturn01Option",
        "EventReturn01",
        "Option02",
        "EventReturn02Option",
        "EventReturn02",
    )
    hsc_docs: list[dict[str, Any]] = []
    for gid in sorted(hsc_groups.keys(), key=_num_sort_key):
        entries = hsc_groups[gid]
        entries.sort(
            key=lambda item: (
                _HSC_FIELD_ORDER.index(item[0]) if item[0] in _HSC_FIELD_ORDER else 50,
                item[0],
                item[1],
            )
        )
        specs = []
        for slot, key in entries:
            skind = "introduction" if slot == "Name" else "biography"
            specs.append((slot, key, skind))
        if doc := _emit_doc(
            tm,
            "interknot",
            "hsc_event",
            gid,
            f"市井事件 {gid}",
            "interknot/05_治安局与市井事件记录.md",
            specs,
            protagonist=protagonist,
            title_slots=("Name",),
        ):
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
    return len(hsc_docs)


def extract_interknot_extra(
    tm: TextMap,
    knot_dir: Path,
    data_paths: dict[str, Path] | None = None,
    *,
    protagonist: str = "M",
) -> dict[str, int]:
    knot_dir.mkdir(parents=True, exist_ok=True)
    raw_tm = _raw_map(tm)
    news, posts = _news(tm, raw_tm, knot_dir, data_paths, protagonist)
    return {
        "lore_news": news,
        "lore_bmw_posts": posts,
        "lore_mails": _mail(tm, raw_tm, knot_dir, data_paths, protagonist),
        "lore_hsc_events": _events(tm, raw_tm, knot_dir, protagonist),
    }
