"""Additional city progress consumers from the same 3.4 FileCfg snapshot.

Only the raw condition column is a predicate. Other references in menu
rows are retained separately. Neither kind establishes a live dialogue call.
"""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass

from ..fetch import sha256_file
from ..filecfg import SEASON_ACCESS_FILES as FILES
from ..filecfg import table_rows
from .legacy_tables import _table
from .playback_tables import Condition, GameplayTables
from .season_conditions import _digest, _members, _rule


@dataclass(frozen=True)
class _Spec:
    key: str
    expression: str
    title: str = ""
    body: str = ""


ACCESS = {
    "Achievement": _Spec("OOBIDKOBEBE", "DEOPJKCFIIJ", "JLFFAJGPIOL", "DPIBMKHIMHH"),
    "HollowFairyConfig": _Spec("DINKDLAGPHB", "CPLHACANHIO", body="MBLOEMCCEAN"),
    "LockTipConfig": _Spec("HIEFBLJIGBM", "GAGKOADEGNB", body="LHAKFPJNKCC"),
    "NewAccessArrayConfig": _Spec("EDLOHLACNMO", "CCLGLIPHAGJ", "DNIMOBCPDHC"),
    "PopupWindowConfig": _Spec("KKKDCDNLIEF", "CPLHACANHIO", "KPPBDOEDEKF", "FBNFMAKGABO"),
    "TeleportConfig": _Spec("HIEFBLJIGBM", "CPLHACANHIO"),
}
REFERENCES = {
    "WorldLevel": ("IAJILPLNHFC", "JHDENCEJGMP", "IBNEMCCFHOL"),
    "CharacterQuestEntry": ("FIPMHEOBMBK", "OEMCFIEFAHE", "HFPDLLJPDEJ"),
}
CONDITIONS = "ConditionConfig"


def _id(n):
    return type(n) is int and n > 0


def _verified_operands(inputs, data, tables):
    """Check *all* ID, kind, argument, value and mode rows before using the optional projections."""
    local = _table(data, CONDITIONS)
    actual = {}
    for r in table_rows(inputs.get(FILES[CONDITIONS]), source=FILES[CONDITIONS]):
        key = r["OMAPIECLBNJ"]
        entry = dict(id=key, kind=r["MFDIOBDABDF"], arguments=r["ALLLCLKFILM"],
                     value=r["FFBDNEJDACC"], mode=r["KHLGBBCGAAP"])
        if (
            type(key) is not int or key in actual or key not in local
            or any(type(entry[f]) is not int for f in ("kind", "value", "mode"))
            or (entry["kind"], entry["arguments"], entry["value"], entry["mode"])
            != (local[key].number(4), local[key].text(1), local[key].number(5), local[key].number(6))
            or tables.conditions.get(key) != Condition(entry["kind"], entry["arguments"])
        ):
            raise ValueError("可选条件表与本地定义不匹配")
        actual[key] = entry
    if not actual or actual.keys() != local.keys() or actual.keys() != tables.conditions.keys():
        raise ValueError("可选条件表缺少本地定义")
    return actual


def _text(row, column, text):
    key = row[column]
    if not isinstance(key, str) or not key or not (value := text.get(key)):
        raise ValueError("配置引用的文本不存在")
    return dict(source_key=key, text=value)


def _project(name, rows, members, tables, text):
    result = []
    seen = set()
    for row in rows:
        if name in REFERENCES:
            key_field, column, title = REFERENCES[name]
            key = row[key_field]
            refs = row[column] if name == "WorldLevel" else [row[column]]
            values = [k for k in refs if k in members]
            if not values:
                continue
            if not all(map(_id, values)) or len(set(values)) != len(values):
                raise ValueError("第一季界面任务编号无效或重复")
            entry = dict(source=name, reader=key, field=column, steps=values, title=_text(row, title, text))
            if name == "WorldLevel":
                entry["parent"] = row["NFHAPLFFECL"]
            else:
                entry["mission"] = row["EAJNKEDAAPM"]
        else:
            spec = ACCESS[name]
            key = row[spec.key]
            rule = _rule(row[spec.expression], tables)
            if not rule or not any(t.get("quest") in members for t in rule["terms"]):
                continue
            entry = dict(source=name, reader=key, field=spec.expression, rule=rule)
            for field in ("title", "body"):
                if column := getattr(spec, field):
                    entry[field] = _text(row, column, text)
            if name == "TeleportConfig":
                entry.update(position=row["ECNHJNKALKH"], area=row["IIPPKJJECCE"], section=row["GKBCKEKIOPL"])
            elif name == "HollowFairyConfig":
                entry.update(group=row["GGNHNKAJPBN"], position=row["EIHLHAHOKEK"])
            elif name == "PopupWindowConfig":
                entry["group"] = row["BMBBFAMAFEJ"]
        if not _id(key) or key in seen:
            raise ValueError("第一季界面配置编号重复或无效")
        seen.add(key)
        result.append(entry)
    return result


def _sources(index, files):
    return {"files": files, "client": index.diagnostics["data"]["tables"][CONDITIONS]["sha256"]}


def _mixed_task_rules(index, members, tables):
    """Decode all operands for reverse lookup only. A task's own expression
    stays unknown to the execution planner when both operators occur.
    """
    for key, step in sorted(index.steps.items()):
        for field in ("activation", "completion"):
            raw = step.get(field, {})
            expr = raw.get("expression", "")
            if not isinstance(expr, str) or "&" not in expr or "|" not in expr:
                continue
            rule = _rule(expr, tables)
            if not rule or not any(t.get("quest") in members for t in rule["terms"]):
                continue
            if (not _id(key) or step.get("id") != key or rule["logic"] != "mixed"
                    or raw != {"expression": expr, "logic": "unknown", "terms": []}):
                raise ValueError("混合任务条件与任务记录不一致")
            yield dict(reader=key, field=field, rule=rule)


def connect_season_access(index, inputs, tables, data, text):
    members = _members(index)
    available = {n: f for n, f in FILES.items() if f in inputs.paths and inputs.paths[f].is_file()}
    if not members or CONDITIONS not in available or len(available) == 1:
        return
    if hashlib.sha256(data.tables[CONDITIONS].data).hexdigest() != _sources(index, {})["client"]:
        raise ValueError("本地条件表与数据来源不一致")
    try:
        operands = _verified_operands(inputs, data, tables)
    except (ValueError, TypeError, KeyError):
        index.diagnostics["season_access"] = dict(status="unavailable", reason="condition_mismatch")
        return
    finally:
        inputs.release(FILES[CONDITIONS])
    gates, refs = [], []
    skipped = []
    for name, path in available.items():
        if name == CONDITIONS:
            continue
        try:
            rows = table_rows(inputs.get(path), source=path)
            items = _project(name, rows, members, tables, text)
            (gates if name in ACCESS else refs).extend(items)
        except (ValueError, TypeError, KeyError):
            skipped.append(name)
        finally:
            inputs.release(path)
    mixed = list(_mixed_task_rules(index, members, tables))
    used = {term["id"] for gate in (*gates, *mixed) for term in gate["rule"]["terms"]}
    values = dict(gates=gates, operands=[operands[k] for k in sorted(used)], references=refs, skipped=skipped)
    if mixed:
        values["mixed_tasks"] = mixed
    sources = {path: sha256_file(inputs.paths[path]) for path in available.values()}
    index.diagnostics["season_access"] = dict(
        status="checked", files=sources, **values, sha256=_digest(values, _sources(index, sources)),
    )
    check_season_access(index)


def _validate_projected(index, values, files):
    members = _members(index)
    skipped = values["skipped"]
    if (
        not members or len(set(skipped)) != len(skipped)
        or not set(skipped) <= {n for n, f in FILES.items() if f in files and n != CONDITIONS}
        or any(e["source"] not in ACCESS for e in values["gates"])
        or any(e["source"] not in REFERENCES for e in values["references"])
    ):
        raise ValueError("第一季配置清单无效")
    operands = {}
    tables = GameplayTables()
    base = {o["id"]: o for o in index.diagnostics.get("season_conditions", {}).get("operands", ())}
    for operand in values["operands"]:
        key = operand["id"]
        if (
            not _id(key) or key in operands or not _id(operand["kind"]) or not _id(operand["value"])
            or type(operand["mode"]) is not int or operand["mode"] != 2
            or not isinstance(operand["arguments"], str) or key in base and base[key] != operand
            or (operand["arguments"] != "" if operand["kind"] == 3007 else operand["value"] != 1)
        ):
            raise ValueError("第一季额外条件定义无效")
        operands[key] = operand
        tables.conditions[key] = Condition(operand["kind"], operand["arguments"])
    seen, used = set(), set()
    for entry in [*values["gates"], *values["references"]]:
        name, key = entry["source"], entry["reader"]
        if (
            not _id(key) or (name, key) in seen or name in values["skipped"]
            or name not in FILES or FILES[name] not in files
        ):
            raise ValueError("第一季配置来源缺失或重复")
        seen.add((name, key))
        if name in ACCESS:
            spec = ACCESS[name]
            rule = entry["rule"]
            if (
                entry["field"] != spec.expression or _rule(rule["expression"], tables) != rule
                or not any(t.get("quest") in members for t in rule["terms"])
            ):
                raise ValueError("第一季解锁条件与任务不匹配")
            used.update(t["id"] for t in rule["terms"])
            fields = [f for f in ("title", "body") if getattr(spec, f)]
        elif name in REFERENCES:
            refs = entry["steps"]
            if (
                not refs or not all(map(_id, refs)) or len(set(refs)) != len(refs)
                or entry["field"] != REFERENCES[name][1] or not set(refs) <= members
                or name == "WorldLevel" and any(index.steps[k]["parent"] != entry["parent"] for k in refs)
                or name == "CharacterQuestEntry" and (len(refs) != 1 or not _id(entry["mission"]))
            ):
                raise ValueError("第一季界面任务引用无效")
            fields = ["title"]
        else:
            raise ValueError("未知的第一季配置来源")
        for field in fields:
            if any(not isinstance(entry[field][k], str) or not entry[field][k] for k in ("source_key", "text")):
                raise ValueError("第一季界面文本无效")
        if (
            name in ("HollowFairyConfig", "PopupWindowConfig") and not _id(entry["group"])
            or name == "HollowFairyConfig" and not _id(entry["position"])
            or name == "TeleportConfig" and (
                not _id(entry["area"]) or not _id(entry["section"])
                or not isinstance(entry["position"], str) or not entry["position"]
            )
        ):
            raise ValueError("第一季提示组或传送点无效")
    if "mixed_tasks" in values:
        expected = list(_mixed_task_rules(index, members, tables))
        if not expected or expected != values["mixed_tasks"]:
            raise ValueError("混合任务条件、参数顺序或来源不同")
        used.update(t["id"] for row in expected for t in row["rule"]["terms"])
    if used != operands.keys():
        raise ValueError("第一季条件引用与定义不一致")
    for records in (index.steps, index.journey):
        for step in records.values():
            for side in ("activation", "completion"):
                for term in step.get(side, {}).get("terms", ()):
                    if (spec := tables.conditions.get(term["id"])) and spec != Condition(
                        term.get("kind"), term.get("arguments")
                    ):
                        raise ValueError("第一季界面与任务条件定义冲突")


def check_season_access(index, manifest_files=None):
    report = index.diagnostics.get("season_access")
    if report is None or report == {"status": "unavailable", "reason": "condition_mismatch"}:
        return
    files = report.get("files", {})
    values = {k: v for k, v in report.items() if k not in ("sha256", "files", "status")}
    if (
        report.get("status") != "checked" or set(values) - {"mixed_tasks"} != {"gates", "operands", "references", "skipped"}
        or len(files) < 2 or FILES[CONDITIONS] not in files or not set(files) <= set(FILES.values())
        or any(not isinstance(h, str) or not re.fullmatch(r"[0-9a-f]{64}", h) for h in files.values())
        or manifest_files is not None and any(manifest_files.get(p, {}).get("sha256") != h for p, h in files.items())
        or report.get("sha256") != _digest(values, _sources(index, files))
    ):
        raise ValueError("第一季界面配置与语料来源不符")
    _validate_projected(index, values, files)
