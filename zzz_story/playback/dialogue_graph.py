"""Validate section-local instructions and compute reachable dialogue branches."""

from __future__ import annotations

from graphlib import CycleError, TopologicalSorter

from .dialogue_loops import Address, mark_returns, menu_exits

_SIDES = {"M", "F"}


def _keys(value) -> bool:
    return isinstance(value, list) and all(isinstance(key, str) and key for key in value)


def control_graph(sections: list, side: str) -> tuple[dict, dict]:
    if side not in _SIDES or not isinstance(sections, list) or not all(isinstance(s, list) for s in sections):
        raise ValueError("invalid_script")
    nodes = {(s, n): node for s, group in enumerate(sections) for n, node in enumerate(group)}
    if (0, 0) not in nodes or len(nodes) > 1024:
        raise ValueError("invalid_entry_or_size")

    boundaries = {}

    def target(pair, *, kind: str) -> Address:
        if not isinstance(pair, list) or len(pair) != 2 or any(type(i) is not int for i in pair):
            raise ValueError("invalid_address")
        if kind == "options" and pair in ([-1, -1], [-1, 0]):
            # Record an unbound selection as an opaque leaf. Never use a
            # negative index to look up the last section in Python.
            return (-1, -1)
        s, n = pair
        if (
            0 <= s < len(sections)
            and n == len(sections[s])
            and (kind == "options" or (kind == "jump" and sections[s]))
        ):
            # An option or jump to one past the last node has no playable address.
            # Retain everything before it, never fall through to another section.
            reason = "后续指向空段" if not sections[s] else "后续指向段末，未找到目标节点"
        elif kind in {"gender", "ui"} and pair == [-1, -1]:
            reason = "界面后续未绑定" if kind == "ui" else "当前视角后续未绑定"
        elif kind == "cancel" and pair == [-1, -1]:
            reason = "取消后续未绑定"
        else:
            reason = None
        if reason is not None:
            leaf = (-3, len(boundaries))
            boundaries[leaf] = {"boundary": reason}
            return leaf
        if tuple(pair) not in nodes:
            raise ValueError("unknown_target")
        return tuple(pair)

    links = {}
    trailing = set()
    for (s, n), node in nodes.items():
        if not isinstance(node, dict) or len(node) != 1:
            raise ValueError("invalid_instruction")
        kind, arg = next(iter(node.items()))
        if (kind == "say" and _keys(arg)) or (
            kind == "set"
            and isinstance(arg, dict)
            and arg
            and _keys(list(arg))
            and all(type(v) is int for v in arg.values())
        ):
            # Sections have no implicit fall-through to the next section.
            links[s, n] = [(s, n + 1)] if (s, n + 1) in nodes else []
            continue
        if (s, n + 1) in nodes and (s, n) not in trailing:
            if kind != "options":
                raise ValueError("instruction_after_branch")
            for j in range(n + 1, len(sections[s])):
                if not isinstance(nodes[s, j], dict) or nodes[s, j].keys() != {"jump"}:
                    raise ValueError("instruction_after_branch")
                trailing.add((s, j))
        if kind == "jump":
            links[s, n] = [target(arg, kind=kind)]
        elif kind == "gender" and isinstance(arg, dict) and arg.keys() == _SIDES:
            links[s, n] = [target(arg[side], kind=kind)]
        elif kind == "options" and isinstance(arg, list) and arg:
            if any(not isinstance(v, list) or len(v) != 2 or not _keys(v[:1]) for v in arg):
                raise ValueError("invalid_option")
            links[s, n] = [target(v[1], kind=kind) for v in arg]
        elif kind == "track" and isinstance(arg, list) and 1 <= len(arg) <= 32:
            if any(
                not isinstance(v, list) or len(v) != 2 or type(v[0]) is not int or v[0] <= 0 for v in arg
            ) or len({v[0] for v in arg}) != len(arg):
                raise ValueError("invalid_quest_track")
            links[s, n] = [target(v[1], kind=kind) for v in arg]
        elif kind == "sync" and type(arg) is int and arg > 0:
            links[s, n] = []
        elif (
            kind == "message"
            and isinstance(arg, list)
            and len(arg) == 2
            and type(arg[0]) is int
            and arg[0] > 0
            and isinstance(arg[1], list)
            and len(arg[1]) in (1, 2)
        ):
            links[s, n] = [target(v, kind="ui") for v in arg[1]]
        elif (
            kind in {"confirm", "ui"}
            and isinstance(arg, list)
            and len(arg) in ((2,) if kind == "confirm" else (1, 2))
        ):
            links[s, n] = [
                target(v, kind="cancel" if kind == "confirm" and i == 1 else kind) for i, v in enumerate(arg)
            ]
        else:
            raise ValueError("unsupported_instruction")
    if trailing and (
        any(child in trailing for children in links.values() for child in children)
        or any(links[address][0] not in nodes for address in trailing)
    ):
        raise ValueError("instruction_after_branch")
    if any((-1, -1) in successors for successors in links.values()):
        nodes[-1, -1] = {"say": []}
        links[-1, -1] = []
    nodes.update(boundaries)
    links.update({leaf: [] for leaf in boundaries})
    mark_returns(nodes, links)
    return nodes, links


def reverse_order(links: dict) -> list[Address]:
    """Only reachable nodes, with each successor processed before its callers."""
    reachable = {}
    pending = [(0, 0)]
    while pending:
        address = pending.pop()
        if address not in reachable:
            reachable[address] = links[address]
            pending.extend(links[address])
    try:
        return list(TopologicalSorter(reachable).static_order())
    except CycleError as exc:
        raise ValueError("loop") from exc


def reunions(nodes: dict, links: dict, *, annotations=()) -> tuple[dict, set[Address], dict, dict]:
    """Nearest node on *every* route out of a choice, possibly none before exit."""
    post = {}
    reunions = {}
    partial = {}
    silent = set()
    order = reverse_order(links)
    exits = menu_exits(nodes, links, order)
    for address in order:
        children = links[address]
        node = nodes[address]
        if (
            address not in annotations
            and not node.get("say")
            and not node.get("options")
            and "return" not in node
            and "boundary" not in node
            and "message" not in node
            and all(c in silent for c in children)
        ):
            silent.add(address)
        shared = set.intersection(*(post[c] for c in children)) if children else set()
        if len(children) > 1:
            reunions[address] = max(shared, key=lambda p: len(post[p]), default=None)
        if len(children) > 2 and "options" in node:
            # Several, but not all, choices may share a response. Partition by
            # the set of arms that must pass through an address, then retain
            # the earliest common address for each subset.
            memberships = {}
            for number, child in enumerate(children, 1):
                for point in post[child] - shared - silent:
                    memberships.setdefault(point, set()).add(number)
            groups = {}
            for point, choices in memberships.items():
                group = frozenset(choices)
                if len(group) > 1 and (group not in groups or len(post[point]) > len(post[groups[group]])):
                    groups[group] = point
            if groups:
                partial[address] = sorted(groups.items(), key=lambda v: (len(v[0]), min(v[0])))
        if address in exits:
            shared = post[exits[address]]
        post[address] = shared | {address}
    return reunions, silent, partial, exits
