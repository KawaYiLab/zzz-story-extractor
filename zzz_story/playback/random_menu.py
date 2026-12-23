"""Project a two-stage city puzzle using the branch targets of both rounds.

RandomNext selects a menu. RandomChoice group IDs stay in the proof, without
assuming probabilities, button numbers or the order visible to the player.
"""

from __future__ import annotations

import re
from dataclasses import dataclass


def _check(test):
    if not test:
        raise ValueError("invalid_random_menu")


def _target(pair):
    _check(isinstance(pair, list) and len(pair) == 2 and all(type(i) is int for i in pair))
    return tuple(pair)


@dataclass
class _Round:
    prompt: dict
    menus: list[dict[str, int]]
    buttons: dict[str, dict]
    destinations: dict[str, int]
    back: dict

    def shape(self):
        # Ignore the destinations, which depend on the previous input.
        return self.prompt["line_id"], self.prompt.get("speaker"), self.menus, self.back["line_id"]

    def answer(self, dest):
        keys = [key for key, target in self.destinations.items() if target == dest]
        _check(len(keys) == 1 and all(keys[0] in menu for menu in self.menus))
        return self.buttons[keys[0]]["text"]

    def display(self):
        yield {**self.prompt, "_depth": 1}
        first, second = self.menus
        groups = [
            (first.keys() & second.keys(), "随机抽取一组 · 两组共有的候选数字"),
            (first.keys() - second.keys(), "随机菜单 1 独有"),
            (second.keys() - first.keys(), "随机菜单 2 独有"),
        ]
        for keys, label in groups:
            for pos, key in enumerate(k for k in self.buttons if k in keys):
                row = {**self.buttons[key], "_depth": 2, "_candidate": True}
                if pos == 0:
                    row["_gates"] = [(1, label)]
                yield row
        yield {
            **self.back,
            "_depth": 2,
            "_candidate": True,
            "_gates": [(1, "两组均可返回")],
            "_after": [(2, "回到开头的说明")],
        }


class _Script:
    def __init__(self, item, rows):
        proof = item["random_menu"]
        path = item["assets"]["M"]
        _check(
            type(item["special_tape"]) is int
            and item["special_tape"] > 0
            and item["kind"] == "Chat"
            and isinstance(path, str)
            and path
            and path == item["assets"]["F"]
            and type(proof["block"]) is int
            and type(proof["object"]) is int
            and isinstance(proof["cab"], str)
            and proof["cab"]
            and re.fullmatch("[a-f0-9]{64}", proof["sha256"])
        )
        self.parts = proof["sections"]
        _check(isinstance(self.parts, list) and 0 < len(self.parts) <= 128)
        self.used = set()
        self.lookup = {}
        for key in item["lines"]:
            row = rows[key]
            _check(row["line_id"] == key and row.get("selected_variant") is None and row["text"].strip())
            for occ in row["perform"]["occurrences"]:
                if occ["asset"] != path:
                    continue
                address = occ["section"], occ["node"], row["source_key"]
                _check(all(type(x) is int for x in address[:2]) and address not in self.lookup)
                self.lookup[address] = row, occ

    def section(self, s):
        _check(0 <= s < len(self.parts) and s not in self.used)
        self.used.add(s)
        group = self.parts[s]
        _check(isinstance(group, list) and group and all(isinstance(n, dict) and len(n) == 1 for n in group))
        return group

    def at(self, s, n, key, kind="PlayStoryNode"):
        _check(isinstance(key, str) and key)
        row, occ = self.lookup.pop((s, n, key))
        _check(
            occ["node_type"] == "MainCityChat" + kind
            and occ["text_field"] == ("dialogueKey" if kind == "PlayStoryNode" else "textKey")
            and occ["is_option"] is (kind == "TransitionDisplayItem")
        )
        display = {**row, "_address": (s, n), "_choice": None, "_depth": 0}
        if occ.get("hide_name") or kind != "PlayStoryNode":
            display.pop("speaker", None)
        return display

    def spoken(self, s, n):
        keys = self.parts[s][n]["say"]
        _check(isinstance(keys, list) and len(keys) == 1)
        return self.at(s, n, keys[0])

    def terminal(self, s, flag, *, hint=False):
        group = self.section(s)
        i = 1 if hint else 0
        _check(
            len(group) == 2
            and group[i] == {"set": {"TalkChoosen1": flag}}
            and type(group[i]["set"]["TalkChoosen1"]) is int
        )
        return self.spoken(s, 1 - i)

    def read_round(self, s):
        group = self.section(s)
        _check(len(group) == 2 and isinstance(group[1]["random"], list) and len(group[1]["random"]) == 2)
        prompt = self.spoken(s, 0)
        menus, buttons, destinations = [], {}, {}
        back = None
        for dst in group[1]["random"]:
            page = _entry(dst)
            part = self.section(page)
            _check(len(part) == 1 and isinstance(part[0]["shuffle"], list))
            menu, returns = {}, []
            for choice in part[0]["shuffle"]:
                _check(isinstance(choice, list) and len(choice) == 3)
                key, target, bucket = choice
                _check(type(bucket) is int and bucket > 0 and key not in menu)
                row = self.at(page, 0, key, "RandomChoiceDisplayItem")
                if _target(target) == (0, 1):
                    returns.append((row, bucket))
                    continue
                _check(re.fullmatch("[0-9]{3}", row["text"]))
                dest = _entry(target)
                _check(destinations.setdefault(key, dest) == dest)
                menu[key] = bucket
                buttons.setdefault(key, row)
            _check(len(menu) >= 2 and len(returns) == 1)
            button, bucket = returns[0]
            _check(bucket not in menu.values() and (not back or back["line_id"] == button["line_id"]))
            back = button
            menus.append(menu)
        _check(len({r["text"] for r in buttons.values()}) == len(buttons))
        return _Round(prompt, menus, buttons, destinations, back)


def _entry(target):
    s, n = _target(target)
    _check(n == 0 and s > 0)
    return s


def _project(script):
    root = script.section(0)
    _check(len(root) == 4 and root[0] == {"say": []} and isinstance(root[3]["options"], list))
    opening = [script.spoken(0, 1), script.spoken(0, 2)]
    _check(all(isinstance(option, list) and len(option) == 2 for option in root[3]["options"]))
    (start, a), (tips, b) = root[3]["options"]
    entry = script.at(0, 3, start, "TransitionDisplayItem")
    hint = script.at(0, 3, tips, "TransitionDisplayItem")
    first = script.read_round(_entry(a))
    clue = script.terminal(_entry(b), 0, hint=True)

    # Only one first-round destination permits two different outcomes.
    # Before combining the second prompts, prove that every candidate after
    # a wrong first input leads to the same failure, even the winning digits.
    targets = set(first.destinations.values())
    _check(len(targets) == 2)
    branches = {i: script.read_round(i) for i in sorted(targets)}
    split = [i for i, page in branches.items() if len(set(page.destinations.values())) == 2]
    _check(len(split) == 1)
    good = split[0]
    second = branches.pop(good)
    fallback = next(iter(branches.values()))
    _check(second.shape() == fallback.shape() and len(set(fallback.destinations.values())) == 1)
    wrong = next(iter(fallback.destinations.values()))
    _check(wrong in second.destinations.values())
    right = next(i for i in second.destinations.values() if i != wrong)
    error = script.terminal(wrong, 0)
    success = script.terminal(right, 1)
    _check(not script.lookup and len(script.used) == len(script.parts))
    solution = f"先选「{first.answer(good)}」，再选「{second.answer(right)}」"
    return [
        *opening,
        {**entry, "_choice": 1},
        *first.display(),
        *second.display(),
        {**success, "_depth": 1, "_gates": [(1, solution)]},
        {**error, "_depth": 1, "_gates": [(1, "其他数字组合")]},
        {**hint, "_choice": 2},
        {**clue, "_depth": 1},
    ]


def menu_reading(item: dict, rows: dict) -> list[dict]:
    """Verify every occurrence, then collapse only equivalent alternatives in the reading."""
    try:
        result = _project(_Script(item, rows))
        _check(len(result) == len(item["lines"]) and {r["line_id"] for r in result} == set(item["lines"]))
    except (AttributeError, IndexError, KeyError, TypeError, ValueError) as exc:
        raise ValueError("invalid_random_menu") from exc
    return result
