"""Link private conversations and preserve options, attachments and sender evidence."""

from __future__ import annotations

import re
from collections import defaultdict
from pathlib import Path

from .. import lore_machine as machine_output
from ..clean import clean_text
from ..message_config import source_identity
from ..partner_dialogue import sequence_order
from ..writers import write_jsonl
from .common import (
    _clean,
)
from .contacts import CAMP_SMS_ORDER, CANONICAL_SMS_AGENTS, agent_code, street_contact


def _threads(tm, metadata: dict, protagonist: str):
    threads: dict[str, list[tuple[str, str, str, str]]] = defaultdict(list)
    unrendered_message_sources = []
    for k, v in tm.items():
        if not k.startswith("Message_"):
            continue
        mid = k[len("Message_") :]
        if mid.startswith(
            ("NPC", "Role_", "Group_", "Item_", "MultiMessage_", "Quest", "Reply", "SendButton")
        ) or k.endswith(("_name", "_Tips", "_Name")):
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
            unrendered_message_sources.append(
                {
                    "source_key": k,
                    "thread_id": tid,
                    "sequence": seq,
                    "raw_text": v,
                    "text": text,
                    "text_variants": clean_text(v, protagonist=protagonist).variants,
                    "retained": False,
                    "reason": "empty_text",
                    "sender": identity["sender"],
                    "sender_status": identity["sender_status"],
                    "sender_source": identity["sender_source"],
                    "config_references": identity["references"],
                    "chronology_status": "unknown",
                }
            )
            continue
        threads[tid].append((seq, text, v, k))
    return threads, unrendered_message_sources


def _trust_memos(tm, protagonist: str) -> dict:
    # Extract dynamic Trust Memos (SenderNotes) from TextMap if present
    trust_memos: dict[str, tuple[str, str, str]] = {}
    for k, v in tm.items():
        if k.startswith("SenderNote1_"):
            cid = k[len("SenderNote1_") :]
            n1 = _clean(tm.get(f"SenderNote1_{cid}", ""), protagonist=protagonist)
            n2 = _clean(tm.get(f"SenderNote2_{cid}", ""), protagonist=protagonist)
            n3 = _clean(tm.get(f"SenderNote3_{cid}", ""), protagonist=protagonist)
            if n1 or n2 or n3:
                trust_memos[cid] = (n1, n2, n3)
    return trust_memos


def _format_msg_line(
    metadata,
    protagonist,
    message_audit,
    tid: str,
    seq_str: str,
    text_str: str,
    raw_str: str,
    source_key: str,
    contact_str: str,
    contact_source: str,
) -> str:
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
    message_audit.append(
        {
            "source_key": source_key,
            "thread_id": tid,
            "sequence": seq_str,
            "raw_text": raw_str,
            "text": text_str,
            "text_variants": ct.variants,
            "selected_variant": machine_output.selected_variant(ct, protagonist),
            "retained": True,
            "reason": None,
            "contact_candidate": contact_str,
            "contact_source": contact_source,
            "sender": sender,
            "sender_status": "resolved" if sender else "unresolved",
            "sender_source": identity["sender_source"]
            if identity["sender"]
            else "explicit_reply_marker"
            if is_reply
            else "none",
            "config_references": identity["references"],
            "contact_evidence": configured_contact or None,
            "order_source": "source_key",
            "chronology_status": "unknown",
        }
    )
    label = sender or "发送方未关联"
    if ct.variants and "M" in ct.variants and "F" in ct.variants:
        var_m = ct.variants["M"].replace("\n", " ").strip()
        var_f = ct.variants["F"].replace("\n", " ").strip()
        body = f"男主路线：「{var_m}」 / 女主路线：「{var_f}」"
    else:
        body = text_str.replace("\n", " ").strip()
    return f"> 💬 **[{seq_str}] {label}**：{body} (`{source_key}`)\n"


def _categorize(tm, threads, metadata, protagonist):
    # Categorize threads
    agent_threads: dict[int, list[str]] = defaultdict(list)
    client_threads: list[str] = []
    street_threads: list[str] = []

    for tid in sorted(threads.keys(), key=lambda t: (0, int(t)) if t.isdigit() else (1, t)):
        code = agent_code(tid, metadata)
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
    return agent_threads, client_threads, street_threads


def _overview(tm, threads, agent_threads, client_threads, street_threads, metadata, protagonist):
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
                msg_md.append(
                    f"| `#{tid}` | **{aname}** · {title} | {camp_name}（代理人通讯） | {len(lines)} 条 | {snippet} |"
                )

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
        cname, id_cat, title = street_contact(tid, tm, metadata, protagonist)
        msg_md.append(f"| `#{tid}` | **{cname}** · {title} | {id_cat} | {len(lines)} 条 | {snippet} |")

    msg_md.append("\n---\n")

    return msg_md


def _render_threads(tm, metadata: dict, threads, trust_memos, message_audit, protagonist: str):
    agent_threads, client_threads, street_threads = _categorize(tm, threads, metadata, protagonist)
    msg_md = _overview(tm, threads, agent_threads, client_threads, street_threads, metadata, protagonist)
    msg_count = 0
    # Chapter 1: Playable Agents & Trust Memos
    msg_md.append("## 第一辑：代理人专属日常通讯与信托手记\n")
    for camp_code, camp_name in CAMP_SMS_ORDER:
        camp_agent_codes = [c for c, info in CANONICAL_SMS_AGENTS.items() if info[3] == camp_code]
        camp_agent_codes.sort(key=lambda c: int(CANONICAL_SMS_AGENTS[c][0]))
        has_content = any(
            c in agent_threads or CANONICAL_SMS_AGENTS[c][0] in trust_memos for c in camp_agent_codes
        )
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
                    msg_md.append(
                        _format_msg_line(
                            metadata, protagonist, message_audit, tid, seq, text, raw, key, aname, "thread_id_rule"
                        )
                    )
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
                msg_md.append(
                    _format_msg_line(
                        metadata,
                        protagonist,
                        message_audit,
                        tid,
                        seq,
                        text,
                        raw,
                        key,
                        cname,
                        "poster_key" if poster else "thread_id_rule",
                    )
                )
                msg_count += 1
            msg_md.append("---\n")

    # Chapter 3: Street & Group Chats
    if street_threads:
        msg_md.append("## 第三辑：街区市井通讯与特色多方群聊\n")
        for tid in street_threads:
            lines = threads[tid]
            m_sorted = sorted(lines, key=lambda x: x[0])
            cname, id_cat, title = street_contact(tid, tm, metadata, protagonist)
            msg_md.append(f"### 频段 #{tid} · {cname} · {title}\n")
            msg_md.append(f"> 🏷️ **通讯类别**：{id_cat}\n\n")
            for seq, text, raw, key in m_sorted:
                msg_md.append(
                    _format_msg_line(
                        metadata,
                        protagonist,
                        message_audit,
                        tid,
                        seq,
                        text,
                        raw,
                        key,
                        cname,
                        "thread_name" if tm.get(f"Message_{tid}_name") else "thread_id_rule",
                    )
                )
                msg_count += 1
            msg_md.append("---\n")
    return msg_md, msg_count


def _append_supplemental(tm, metadata: dict, message_audit, msg_md, protagonist: str):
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
        extra_sources.append(
            {
                "source_key": key,
                "raw_text": raw,
                "text": ct.text,
                "text_variants": ct.variants,
                "config_references": refs,
                "selected_variant": machine_output.selected_variant(ct, protagonist),
                "sender": identity["sender"],
                "sender_status": identity["sender_status"],
                "sender_source": identity["sender_source"],
                "retained": bool(ct.text),
                "reason": None if ct.text else "empty_text",
                "chronology_status": "unknown",
            }
        )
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
                kind = (
                    "补充短信正文"
                    if roles == {"message"}
                    else "回复/选项候选"
                    if "message" not in roles
                    else "混合引用候选"
                )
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
    return extra_sources, item_sources


def _write_records(tm, knot_dir: Path, metadata: dict, msg_md, message_audit, extra_sources, trust_memos) -> None:
    write_jsonl(metadata.get("events", []), knot_dir / "message-config-audit.jsonl")
    write_jsonl(extra_sources, knot_dir / "message-extra-sources.jsonl")
    write_jsonl(metadata.get("items", []), knot_dir / "message-item-audit.jsonl")
    (knot_dir / "02_绳网私信与手机短信.md").write_text("\n".join(msg_md), encoding="utf-8")
    write_jsonl(message_audit, knot_dir / "message-audit.jsonl")
    if machine := getattr(tm, "machine", None):
        source_file = "interknot/02_绳网私信与手机短信.md"
        for record_source, rows in [
            ("interknot/message-audit.jsonl", message_audit),
            ("interknot/message-extra-sources.jsonl", extra_sources),
        ]:
            for row in sorted(
                rows, key=lambda r: (sequence_order(r.get("sequence", r["source_key"])), r["source_key"])
            ):
                if not row["retained"]:
                    continue
                threads_for_row = {ref["thread_id"] for ref in row.get("config_references", [])}
                if not threads_for_row:
                    threads_for_row = {row.get("thread_id", row["source_key"])}
                for tid in sorted(threads_for_row):
                    contact = metadata.get("contacts", {}).get(tid, {}).get("contact")
                    doc = machine.begin(
                        "interknot", tid, contact or f"频段 {tid}", source_file, doc_type="message"
                    )
                    machine.audit(
                        doc,
                        record_source,
                        row,
                        section_kind="daily",
                        section_title="短信",
                        scene_id=tid,
                        scene_title=contact,
                    )
        for item in metadata.get("items", []):
            for ref in item["references"]:
                if not ref.get("text"):
                    continue
                doc = machine.begin(
                    "interknot",
                    str(item["item_id"]),
                    f"短信附件 {item['item_id']}",
                    source_file,
                    doc_type="attachment",
                )
                machine.audit(
                    doc, "interknot/message-item-audit.jsonl", ref, section_kind="other", section_title="附件文本"
                )
        for key in trust_memos:
            cid = key
            doc = machine.begin("interknot", cid, f"信托手记 {cid}", source_file, doc_type="trust")
            for prefix in ("SenderNote1_", "SenderNote2_", "SenderNote3_"):
                machine.source(prefix + cid, section_kind="trust")
        machine.end()


def extract_messages(tm, knot_dir: Path, message_metadata: dict | None, protagonist: str) -> dict[str, int]:
    metadata = message_metadata or {}
    threads, message_audit = _threads(tm, metadata, protagonist)
    trust_memos = _trust_memos(tm, protagonist)
    msg_md, msg_count = _render_threads(tm, metadata, threads, trust_memos, message_audit, protagonist)
    extra_sources, item_sources = _append_supplemental(tm, metadata, message_audit, msg_md, protagonist)
    _write_records(tm, knot_dir, metadata, msg_md, message_audit, extra_sources, trust_memos)
    return {
        "lore_messages": msg_count,
        "lore_message_sender_unresolved": sum(row["sender_status"] == "unresolved" for row in message_audit),
        "lore_message_sender_resolved": sum(row["sender_status"] == "resolved" for row in message_audit),
        "lore_message_config_events": len(metadata.get("events", [])),
        "lore_message_extra_sources": len(extra_sources),
        "lore_message_item_sources": len(item_sources),
    }
