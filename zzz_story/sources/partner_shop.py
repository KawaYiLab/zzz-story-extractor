"""Two conversations looking at one grocery-store actor and two independent bubble cues."""

from __future__ import annotations

import json
import re
from pathlib import Path

from .visit_chats import _reading, signature

PROJECTION = Path(__file__).with_suffix(".json")
ACTOR = "Chat_PartnerName_1011"
END = "LoadingQuest_60004"
NARRATOR = "Chat_PartnerNarrator_Anbi_0_2_1_0_12"
CHAT = 30010212
SHORT = 30010214
BUBBLES = (40010211, 40010213)
SPOKEN = tuple(f"Chat_PartnerTalk_Anbi_0_2_1_{section}_{n}"
               for section, numbers in ((0, (1, 2, 3, 4, 5)), (1, (8, 9)), (2, (10, 11)), (0, (14,))) for n in numbers)
OPTIONS = ("Chat_TalkChoice_Anbi_0_2_1_0_6", "Chat_TalkChoice_Anbi_0_2_1_0_7")
CUES = ("Chat_PartnerBubble_Anbi_0_2_1_0_1", "Chat_PartnerBubble_Anbi_0_2_1_0_13")
ORDER = (*SPOKEN[:5], OPTIONS[0], *SPOKEN[5:7], OPTIONS[1], *SPOKEN[7:9], END)
KEYS = {CHAT: ORDER, SHORT: SPOKEN[-1:], **{n: (k,) for n, k in zip(BUBBLES, CUES, strict=True)}}
ALL = tuple(k for keys in KEYS.values() for k in keys)


def reviewed_shop():
    return json.loads(PROJECTION.read_bytes())


def words(text):
    if text.get(ACTOR) != "安比" or not all(text.get(k) for k in (*ALL, NARRATOR)):
        raise ValueError("安比的杂货店原文或署名不完整")
    values = {k: re.sub(r"\r+\n", "\n", text.get(k)) for k in (*ALL, NARRATOR)}
    if values[END] != values[NARRATOR]:
        raise ValueError("内嵌收尾与同文旁白不符")
    return signature(values)


def script_order(proof, links):
    """Require every exact occurrence. No inferred link between assets."""
    if set(links) != set(ALL) or signature(links) != proof["links"]:
        raise ValueError("安比的杂货店脚本节点、选项或角色字段变化")
    notes = {}
    for n, keys in KEYS.items():
        script = proof["scripts"][str(n)]
        path = script["asset"]
        if any(links[k]["assets"] != [path] or links[k]["sides"] != ["F", "M"] for k in keys):
            raise ValueError("安比的杂货店脚本归属或视角不符")
        if n in BUBBLES:
            key, = keys
            occurrence, = links[key]["occurrences"]
            if (script["cues"] != [[key, 0, 3000]] or occurrence["speaker_slot"] != "A"
                    or [occurrence["start_time"], occurrence["end_time"]] != [0, 3000]):
                raise ValueError("安比相关气泡的时长或槽位变化")
            notes[key] = dict(perform=n, kind="bubble", at=[0, 1], order=1, duration_ms=3000, trigger_verified=False)
            continue
        if script["look"] != [0, 1, 900107] or script["entry"] != [0, 0, ACTOR, 0]:
            raise ValueError("安比杂货店交谈的进场或注视对象变化")
        rows = {k: dict(line_id=k, source_key=k, perform=links[k]) for k in keys}
        order = _reading(script, rows)
        if tuple(order) != keys or any("boundary" in note for note in order.values()):
            raise ValueError("安比杂货店选项与回应的顺序变化")
        if n == CHAT:
            sections = script["sections"]
            if (script["trust"] != [2, 1, 101011] or sections[2][0] != {"set": {"PartnerTalkChoosen": 2}}
                    or sections[2][4] != {"jump": [1, 2]} or order[END]["at"] != [1, 2] or order[END]["depth"]
                    or [order[k]["target"] for k in OPTIONS] != [[1, 0], [2, 0]]):
                raise ValueError("安比杂货店两条分支未在同一处收尾")
        for key, note in order.items():
            kind = "option" if note["choice"] else "narration" if key == END else "dialogue"
            if kind == "dialogue" and note["at"] not in script["occupied"]:
                raise ValueError("杂货店发言没有对应的进场角色")
            notes[key] = dict(perform=n, kind=kind, **note, trigger_verified=False)
    return notes
