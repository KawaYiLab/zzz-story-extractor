"""Hand-reviewed walkthrough notes. Never consumed by the extractor or its coverage."""

from __future__ import annotations

from dataclasses import dataclass

from zzz_story.playback.city_tasks import reward_names
from zzz_story.playback.reading_links import city_anchor, task_anchor

_WIKI = "https://zenless-zone-zero.fandom.com/wiki/"


@dataclass(frozen=True)
class Observation:
    media: int
    tasks: tuple[int, ...]
    action: str
    evidence: str
    keys: tuple[str, str]
    belle: tuple[str, str] | None = None
    prefix: str = "MainChat_Chapter00_"
    joins_at: int | None = None


# Two anchor keys from the local English transcript on the matched route.
# No text, external ordering or inferred quest call is imported from the wiki.
_REVIEW = {
    "Proxy_Business": (
        "绳匠生意",
        (
            Observation(
                3000074,
                (10020079,),
                "在报刊亭刮完卡",
                "独白提到刚才的运气和接下来要去的地方。",
                ("0074_02", "0074_04"),
                belle=("0074_01", "0074_03"),
            ),
            Observation(
                3000004,
                (10020006,),
                "去拉面店找乔普师傅",
                "接委托的对话。客户端还记录了任务目标的视线动作和发言。",
                ("0004_02", "0004_14"),
            ),
            Observation(
                3000044,
                (10020006,),
                "可选 · 再找乔普师傅",
                "同一对象的另一个谈话入口。再次交谈可以跳过。",
                ("0044_01", "0044_02"),
            ),
            Observation(
                3000005,
                (10020048, 10020008),
                "处理完委托再回拉面店",
                "两个连续步骤都要求回去找乔普师傅，无法区分具体是哪一步。",
                ("0005_02", "0005_04"),
            ),
            Observation(
                3000006,
                (10020009,),
                "出发前与家人商量",
                "对话提到妮可找到了线索，并提示去车库。",
                ("0006_02", "0006_03"),
                belle=("0006_02F", "0006_03F"),
            ),
        ),
    ),
    "Emergency": (
        "突发事件",
        (
            Observation(
                3000018,
                (10020061, 10020024),
                "可选 · 在车库再找妮可",
                "相邻两步指向同一个妮可。这里只能定位到这次会面。",
                ("0018_01", "0018_02"),
            ),
        ),
    ),
    "Reconnected": (
        "再次连接",
        (
            Observation(
                3000021,
                (10020012,),
                "与 HDD 交互，准备重连",
                "可以立即出发或暂缓。公开流程还记录了再次交互时重复此段。",
                ("0021_01", "0021_03"),
                belle=("0021_02", "0021_03"),
            ),
        ),
    ),
    "Prologue%3A_Intermission": (
        "序章幕间",
        (
            Observation(
                3000054,
                (10020033,),
                "可选 · 出门前再问一次收带地点",
                "以商量计划为参照。家人会提醒三家店的位置，之后的任务依次指向电玩店、咖啡店、杂货店。",
                ("0054_01", "0054_03"),
                belle=("0054_04", "0054_06"),
            ),
            Observation(
                3000025,
                (10020046, 10020034),
                "在电玩店向亚莎收回录像带",
                "亚莎想起了还带日期。连续两个步骤都指向同一位店员，不能把这段交谈拆成两次。",
                ("0025_07", "0025_12"),
            ),
            Observation(
                3000061,
                (10020046, 10020034),
                "可选 · 再找亚莎",
                "再次交谈时，亚莎邀请店长来玩游戏。无需再次收带。",
                ("0061_01", "0061_03"),
            ),
            Observation(
                30000011,
                (10020053, 10020067),
                "在咖啡店向汀曼大师收回录像带",
                "询问停业原因时，汀曼大师会想起要还带。另一条选项可以直接说明来意。",
                ("30000011_04", "30000011_06"),
                prefix="Main_Chat_Chapter00_",
            ),
            Observation(
                3000026,
                (10020049, 10020070),
                "在「141」杂货店取回录像带",
                "邦布先交还老板借的录像带，随后才为今天是否开店争论。",
                ("0026_01", "0026_05_01"),
            ),
            Observation(
                3000050,
                (10020058,),
                "回店后与赫蒂交谈",
                "赫蒂提出帮忙宣传，邦布「18」答应示范。接下来的任务要求向「18」学习经营。",
                ("0050_05", "0050_24"),
            ),
            Observation(
                3000056,
                (10020060,),
                "可选 · 开店后和家人商量进货",
                "以「18」和赫蒂的任务为进度参照。另找家人搭话时，两个主角视角会谈到不同类型的影片。",
                ("0056_01", "0056_05"),
                belle=("0056_01F", "0056_05F"),
            ),
            Observation(
                3000066,
                (10020066, 10020076),
                "与比利赢下对局后",
                "比利回顾对局，两种评价都会接到告别。两条同名任务都通往夜间休息，无法判定获胜对应其中哪条。",
                ("0066_01", "0066_14"),
                joins_at=10020042,
            ),
        ),
    ),
}


def _matches_steps(obs: Observation, steps: dict, keys: set[int]) -> bool:
    if not keys.issuperset(obs.tasks):
        return False
    if len(obs.tasks) == 1:
        return obs.joins_at is None
    a, b = (steps[k] for k in obs.tasks)
    if a["parent"] != b["parent"] or not a.get("city_targets") or a["city_targets"] != b.get("city_targets"):
        return False
    if obs.joins_at is None:
        return a["chain"] == b["chain"] and a["offset"] + 1 == b["offset"]
    return (
        obs.joins_at in keys
        and steps[obs.joins_at]["parent"] == a["parent"]
        and all(s.get("city_path", {}).get("next") == [obs.joins_at] for s in (a, b))
        and set(steps[obs.joins_at].get("city_path", {}).get("previous", ())) == set(obs.tasks)
    )


def _matches_route(route: list[str], rows: dict, prefix: str, keys: tuple[str, str]) -> bool:
    original = [rows[k]["source_key"] for k in route]
    a, b = (prefix + key for key in keys)
    return a in original and b in original and original.index(a) < original.index(b)


def _links(path: str, anchor: str) -> str:
    return f"[铃]({path}-F.md#{anchor}) · [哲]({path}-M.md#{anchor})"


_EARLY = (
    (
        "Chapter01",
        "An_Uninvited_Guest_%28Chapter_1%29",
        "不速之客",
        (
            Observation(
                3010028,
                (10020106,),
                "导出数据后，猫又第一次提议观看",
                "猫又先夸绳匠能读取邦布记录，接着催促观看。重试入口里没有前面这句。",
                ("40_01", "40_03"),
                prefix="Chat_Chapter1_",
            ),
        ),
    ),
    (
        "Chapter01",
        "Hidden_Stories",
        "被隐瞒的故事",
        (
            Observation(
                3010030,
                (10020112,),
                "请 Fairy 播放剩余录像",
                "这次由猫又和家人一起提出。选择暂缓后，家人还会回应一句。首句的显示名相同，演员编号有差异。",
                ("42_01", "42_06"),
                prefix="Chat_Chapter1_",
            ),
            Observation(
                3010062,
                (10020112,),
                "暂缓后再找猫又",
                "猫又请法厄同看完邦布的记录再下判断。只在选择观看时设置转场。",
                ("0020_01", "0020_02"),
                prefix="MainChat_Chapter01_",
            ),
            Observation(
                3010061,
                (10020112,),
                "可选 · 暂缓后和家人聊聊",
                "家人提议先看录像再判断猫又的话。再次找猫又和找家人不是必须依次进行的两步。",
                ("0019_01", "0019_02"),
                belle=("0019_03", "0019_04"),
                prefix="MainChat_Chapter01_",
            ),
        ),
    ),
    (
        "Chapter02",
        "Problem_Child",
        "问题儿童",
        (
            Observation(
                3020006,
                (10020218,),
                "可选 · 出发前先在车库找安东",
                "安东聊起车子的改装，再问要不要出发。任务目标是回车库开车，不能据此认定必须先和安东说话。",
                ("06_01", "06_04"),
                prefix="Chat_Chapter02_",
            ),
            Observation(
                3020057,
                (10020219,),
                "与车交互，决定是否去工地",
                "安东说明目的地。选择暂缓可以稍后再次交互。两次同名任务都只用于定位这段行程。",
                ("57_01", "57_04"),
                prefix="Chat_Chapter02_",
            ),
            Observation(
                3020003,
                (10020228,),
                "在工地向格莉丝了解委托",
                "格莉丝谈到掘进机，随后询问邦布感官同步。出场和视线指向两个不同对象，这里保留公开流程的对照，不强行绑定。",
                ("03_01", "03_05_01"),
                prefix="Chat_Chapter02_",
            ),
            Observation(
                3020015,
                (10020230,),
                "可选 · 回店后和家人聊聊",
                "家人谈到寻找走失的机械。此处以返回录像店后的委托目标为参照。",
                ("15_01", "15_05"),
                belle=("15_02", "15_06"),
                prefix="Chat_Chapter02_",
            ),
        ),
    ),
)


def early_review(version, index, locations, rows, scope):
    """Guard the manually matched scenes independently of the static caller analysis."""
    if version != "3.4.0":
        return []
    result = []
    for chapter, slug, title, observations in _EARLY:
        cards = []
        for obs in observations:
            token = f"perform:{obs.media}"
            if token not in locations or not _matches_steps(obs, index.steps, scope.get(chapter, set())):
                continue
            owner, path, anchor, loc = locations[token]
            if owner != chapter or not index.media[token].get("dialogue"):
                continue
            if not all(
                _matches_route(loc["routes"].get(side, []), rows, obs.prefix, pair)
                for side, pair in (("M", obs.keys), ("F", obs.belle or obs.keys))
            ):
                continue
            cards.extend(
                [
                    f"- **{obs.action}**　{_links(path, anchor)}",
                    "",
                    f"  {obs.evidence}　参照任务 {_links(chapter, task_anchor(obs.tasks[0]))}",
                    "",
                ]
            )
        if cards:
            result.extend([f"### 《{title}》", "", f"[对照任务记录]({_WIKI}{slug}#Dialogue)", "", *cards])
    if not result:
        return []
    return [
        "## 第一、二章的人工对照",
        "",
        "下面按玩家操作区分首次交谈、暂缓和可选交谈。每段先链接到原文，再给出供核对的任务目标。"
        "公开流程用于辨认情境，不参与脚本推断或覆盖率统计。",
        "",
        *result,
    ]


def early_review_records(version, index, locations, rows, scope, chapter="Chapter02", city_rows=()):
    """Structured form of the manual early-chapter observations."""
    if version != "3.4.0":
        return []
    by_step = {k: index.steps[k] for k in scope.get(chapter, set()) if k in index.steps}
    calls_by_step = {}
    for item in city_rows:
        for source in item.get("sources", ()):
            calls_by_step.setdefault(source["step"], []).append(
                dict(media=item["media"], actions=source.get("actions", []))
            )
    result = []
    for name_chapter, slug, title, observations in _EARLY:
        if name_chapter != chapter:
            continue
        for obs in observations:
            token = f"perform:{obs.media}"
            if token not in locations or not _matches_steps(obs, index.steps, scope.get(chapter, set())):
                continue
            owner, page, anchor, location = locations[token]
            if owner != chapter or not index.media[token].get("dialogue"):
                continue
            if not all(
                _matches_route(location["routes"].get(side, []), rows, obs.prefix, pair)
                for side, pair in (("M", obs.keys), ("F", obs.belle or obs.keys))
            ):
                continue
            tasks = []
            for step in obs.tasks:
                task = by_step.get(step, index.steps.get(step, {}))
                tasks.append(
                    dict(
                        step=step,
                        target=task.get("target") or task.get("title"),
                        city_targets=task.get("city_targets", []),
                        previous=task.get("previous"),
                        next=task.get("next"),
                        city_path=task.get("city_path"),
                        direct_calls=[c for flow in task.get("city_scripts", ()) for c in flow.get("calls", ())],
                        city_media=calls_by_step.get(step, []),
                    )
                )
            result.append(
                dict(
                    method="manual_review",
                    review_status="context_only",
                    context_only=True,
                    trigger_verified=False,
                    chapter=chapter,
                    title=title,
                    source=f"{_WIKI}{slug}#Dialogue",
                    guide_source="https://game8.jp/zenless/609169",
                    media=token,
                    action=obs.action,
                    evidence=obs.evidence,
                    tasks=tasks,
                    joins_at=obs.joins_at,
                    link=f"{page}-F.md#{anchor}",
                    links={side: f"{page}-{side}.md#{anchor}" for side in ("F", "M")},
                    routes=location["routes"],
                )
            )
    return result


def review_page(version: str, index, city, parts, rows: dict, keys: set[int], *, cat=()) -> str | None:
    """Link to existing scene anchors only if the version and both readings still match."""
    if version != "3.4.0":
        return None
    sources = {}
    for records, appendix in ((city, False), (parts, True)):
        for item in records:
            if item["chapter"] != "Chapter00" or not item.get("media"):
                continue
            token = item["media"]
            anchor = f"part-{item['part']}" if appendix else city_anchor(token)
            path = "Chapter00-unplaced" if appendix else "Chapter00"
            sources.setdefault(token, []).append((path, anchor, item["routes"]))
    result = [
        "# 序章 · 主城交互对照",
        "",
        "[返回目录](README.md) · [铃视角](Chapter00-F.md) · [哲视角](Chapter00-M.md)",
        "",
        "这是 3.4.0 客户端原文与社区流程记录的人工对照。点击主角名可读游戏对白。"
        "各节按公开记录中的操作列举，只选取可交叉核对的片段。中间仍有其他任务、战斗和回放。",
        "",
        "同一个任务可能包含可跳过的再次交谈。所列步骤是核查范围，未据此新增客户端触发关系，也未改动主线覆盖统计。"
        "每段上方的主角名链接到对白，下方的主角名链接到任务目标。",
        "",
    ]
    sections = []
    nav = []
    for slug, (name, observations) in _REVIEW.items():
        cards = []
        mentioned_rewards = set()
        for obs in observations:
            token = f"perform:{obs.media}"
            if len(sources.get(token, ())) != 1 or not _matches_steps(obs, index.steps, keys):
                continue
            path, anchor, routes = sources[token][0]
            media = index.media[token]
            if not media.get("dialogue") or not all(routes.get(s) for s in ("F", "M")):
                continue
            if not _matches_route(routes["M"], rows, obs.prefix, obs.keys) or not _matches_route(
                routes["F"], rows, obs.prefix, obs.belle or obs.keys
            ):
                continue
            tasks = "　/　".join(f"`{k}` {_links('Chapter00', task_anchor(k))}" for k in obs.tasks)
            if obs.joins_at:
                tasks += f"　汇合到 `{obs.joins_at}` {_links('Chapter00', task_anchor(obs.joins_at))}"
            cards.extend(
                [
                    f"### {obs.action}",
                    "",
                    f"{obs.evidence}　{_links(path, anchor)}",
                    "",
                    f"参照任务 {tasks}　演出 `{obs.media}`",
                    "",
                ]
            )
            for key in obs.tasks:
                if key in mentioned_rewards or not (reward := index.steps[key].get("city_reward")):
                    continue
                mentioned_rewards.add(key)
                cards.extend(
                    [
                        f"> 进度核对　`{key}` 的一次性奖励包括{reward_names(reward)}。这能区分奖励归属，具体在哪一步发起交谈仍待核实。",
                        "",
                    ]
                )
        if cards:
            target = f"review-{len(nav) + 1}"
            nav.append(f"[{name}](#{target})")
            sections.extend(
                [
                    f'<a id="{target}"></a>',
                    "",
                    f"## {name}",
                    "",
                    f"对照来源　[《{name}》任务步骤与对白记录]({_WIKI}{slug}#Dialogue)",
                    "",
                    *cards,
                ]
            )
    if cat:
        nav.append("[街角的小黑](#cat-photo)")
        sections.extend(cat)
    return "\n".join([*result, " · ".join(nav), "", *sections]) if sections else None


def review_records(version: str, index, city, parts, rows: dict, keys: set[int]) -> list[dict]:
    """Export the manual Chapter00 matches without presenting them as triggers."""
    if version != "3.4.0":
        return []
    sources = {}
    for records, appendix in ((city, False), (parts, True)):
        for item in records:
            if item["chapter"] != "Chapter00" or not item.get("media"):
                continue
            token = item["media"]
            anchor = f"part-{item['part']}" if appendix else city_anchor(token)
            path = "Chapter00-unplaced" if appendix else "Chapter00"
            sources.setdefault(token, []).append((path, anchor, item["routes"]))
    result = []
    for slug, (name, observations) in _REVIEW.items():
        for obs in observations:
            token = f"perform:{obs.media}"
            if len(sources.get(token, ())) != 1 or not _matches_steps(obs, index.steps, keys):
                continue
            path, anchor, routes = sources[token][0]
            media = index.media[token]
            if not media.get("dialogue") or not all(routes.get(side) for side in ("F", "M")):
                continue
            if not _matches_route(routes["M"], rows, obs.prefix, obs.keys) or not _matches_route(
                routes["F"], rows, obs.prefix, obs.belle or obs.keys
            ):
                continue
            result.append(
                dict(
                    chapter="Chapter00",
                    title=name,
                    source=f"{_WIKI}{slug}#Dialogue",
                    media=token,
                    action=obs.action,
                    evidence=obs.evidence,
                    tasks=list(obs.tasks),
                    joins_at=obs.joins_at,
                    context_only=True,
                    trigger_verified=False,
                    method="manual_review",
                    review_status="context_only",
                    link=f"{path}-F.md#{anchor}",
                    links={side: f"{path}-{side}.md#{anchor}" for side in ("F", "M")},
                    routes=routes,
                )
            )
    return result
