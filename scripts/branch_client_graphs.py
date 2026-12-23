"""Older named city graphs. Read literal references separately from tracing a standalone graph."""

import math
import struct

from zzz_story.playback.city_route import require
from zzz_story.playback.script import Action, Graph, Pin, read_graph
from zzz_story.sources.city_graphs import _document


def read_document(raw, version):
    if version == (1, 7):
        doc = _document(raw)
        require(isinstance(doc, dict), "旧主城图根类型错误")
        return doc
    require(version in ((2, 0), (2, 1)), "不支持的旧主城图版本")
    offset = 0

    def take(size):
        nonlocal offset
        require(size <= len(raw) - offset, "旧主城图数据截断")
        offset += size
        return raw[offset - size:offset]

    def number():
        return int.from_bytes(take(4), "little", signed=True)

    def text():
        return take(take(1)[0]).decode("utf-8")

    def value(depth):
        require(depth < 64, "旧主城图嵌套过深")
        tag = take(1)[0]
        if tag in (1, 2):
            count = number()
            require(0 <= count <= len(raw) - offset, "旧主城图记录数无效")
            if tag == 1:
                return [value(depth + 1) for _ in range(count)]
            result = {}
            for _ in range(count):
                key = text()
                require(key not in result, f"旧主城图字段重复 {key}")
                result[key] = value(depth + 1)
            return result
        if tag == 3:
            return text()
        if tag == 4:
            return number()
        if tag == 6:
            flag = take(1)[0]
            require(flag in (0, 1), "旧主城图布尔值无效")
            return bool(flag)
        if tag == 7:
            result = struct.unpack("<f", take(4))[0]
            require(math.isfinite(result), "旧主城图浮点数无效")
            return result
        raise ValueError(f"旧主城图未知字段类型 {tag}")

    document = value(0)
    require(offset == len(raw) and isinstance(document, dict), "旧主城图存在尾部数据或根类型错误")
    return document


def named_graphs(texts, names, version):
    """Resolve child assets by declared name without inferring playback from a binding."""
    assets = {}
    for name, raw in texts:
        if name:
            assets[name] = raw if name not in assets else None
    pending, seen = set(names), set()
    while pending:
        batch = pending - seen
        pending.clear()
        for name in sorted(batch):
            if version == (1, 6) and name.endswith("_Test") and name not in assets:
                continue
            require(assets.get(name), f"主城图缺失或同名 {name}")
            seen.add(name)
            if version < (2, 2):
                graph = read_document(assets[name], version)
                graph.pop("EditorOnlyData", None)
                children = [entry["GraphName"] for field in ("SubGraph", "ParallelGraph", "MarcoGraph")
                            for entry in graph.get(field, ())]
            else:
                graph = read_graph(assets[name], name)
                require(not graph.has_extensions or graph.bindings, f"主城图子图绑定不完整 {name}")
                children = [b.name for b in graph.bindings.values()]
            require(all(isinstance(n, str) and n for n in children), f"子图名称无效 {name}")
            pending.update(children)
            yield name, graph, children


def _literal(param):
    if not isinstance(param, dict):
        require(type(param) in (int, bool, str, float, type(None)), "旧主城图参数类型不符")
        return param
    kind, value = param["Type"]["MainType"], param["Value"]
    if kind in ("EShowHideMainCityUIMode", "ECreateMainCityNpcType"):
        require(type(value["IntVal"]) is int, "旧主城图枚举值无效")
        return value["IntVal"]
    types = {"Int32": (int,), "String": (str,), "Float": (float, int), "Bool": (bool,)}
    require(type(value) in types.get(kind, ()), f"旧主城图参数类型不符 {kind}")
    return value


def standalone_graph(document, name):
    """Only trace a name-matched, self-contained graph with fully resolved pin links."""
    require(document["GraphName"] == name and document["GraphCategory"] == 3
            and not any(document.get(k) for k in ("ParallelGraph", "SubGraph", "MarcoGraph")),
            f"旧主城图名称、分类或子图不符 {name}")
    graph = Graph(name, {})
    inputs, outputs = set(), set()

    def pin(p, incoming):
        key = p["PortId"]
        link = p.get("ForwardId" if incoming else "BindId", 0)
        dynamic = p.get("Dynamic", False)
        require(type(key) is int and key > 0 and key not in inputs and key not in outputs
                and type(link) is int and link >= 0 and isinstance(p["Name"], str) and type(dynamic) is bool,
                "旧主城图端口无效或重复")
        (inputs if incoming else outputs).add(key)
        return Pin(key, p["Name"], link, _literal(p.get("Param")) if incoming else None, dynamic)

    for n in document["NodeList"]:
        key = n["Id"]
        require(type(key) is int and key not in graph.nodes and n["Name"], "旧主城图节点无效或重复")
        graph.nodes[key] = Action(key, n["Name"], tuple(pin(p, True) for p in n.get("In", ())),
                                  tuple(pin(p, False) for p in n.get("Out", ())))
    for node in graph.nodes.values():
        require(all(p.link in outputs for p in node.inputs if p.link)
                and all(p.link in inputs for p in node.outputs if p.link), "旧主城图端口引用不符")
    for row in document.get("Blackboard", ()):
        require(row["Name"] not in graph.defaults, "旧主城图变量名重复")
        graph.defaults[row["Name"]] = _literal(row["Value"])
    return graph
