"""Resolve roles per instruction on the selected route without editing source records."""

from __future__ import annotations

from collections import defaultdict


def _identity(path, row):
    if row["_choice"] is not None:
        return None
    occurrences = [
        o
        for o in (row.get("perform") or {}).get("occurrences", ())
        if o["asset"] == path and (o["section"], o["node"]) == row["_address"]
    ]
    if len(occurrences) != 1:
        return None
    hit = occurrences[0]
    if (
        hit.get("node_type") != "MainCityChatPlayStoryNode"
        or hit.get("text_field") != "dialogueKey"
        or hit.get("is_option") is not False
        or hit.get("hide_name") is not False
        or hit.get("is_narration") is not False
        or not isinstance(hit.get("avatar"), str)
        or not hit["avatar"].strip()
        or type(hit.get("actor_id")) is not int
    ):
        return None
    return hit["avatar"], hit["actor_id"]


def project_roles(kind, path, ordered):
    """The menu itself defines the options. A separate speech node can reuse a menu key."""
    needs_name = []
    for row in ordered:
        if row["_choice"] is not None:
            if row.get("line_type") != "option":
                row["_catalog_role"] = row.get("line_type")
                row["line_type"] = "option"
            continue
        if row.get("line_type") == "option":
            row["_catalog_role"] = "option"
            row["line_type"] = "dialogue" if row.get("speaker") else "unknown"
        if kind == "Chat" and not row.get("speaker") and row.get("line_type") in ("narration", "unknown"):
            if identity := _identity(path, row):
                needs_name.append((row, identity))
    if not needs_name:
        return
    # Look up names only inside this script on this side. Static actor IDs alone
    # are reused, and the same display key can mean the other protagonist.
    names = defaultdict(set)
    witnesses = {}
    for row in ordered:
        if not row.get("speaker") or not (identity := _identity(path, row)):
            continue
        names[identity].add(row["speaker"])
        if row.get("speaker_source") == "perform" and row.get("speaker_status") == "resolved":
            witnesses.setdefault(identity, row)
    for row, identity in needs_name:
        source = witnesses.get(identity)
        if source and source["line_id"] != row["line_id"] and len(names[identity]) == 1:
            row["_speaker_witness"] = source["line_id"]
            row["speaker"] = source["speaker"]
            row["line_type"] = "dialogue"
