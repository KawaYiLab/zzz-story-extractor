"""Trust events: the order of the levels, and which scenes, messages and talks belong to a quest."""

from collections import Counter
from types import SimpleNamespace

import pytest

from scripts.repair_agent_archive import move_dialogue
from zzz_story.domains.agent_config import DIALOGUE_TAG_ALIASES
from zzz_story.playback.trust_book import TrustBook, archive_rows, letter_threads

QUEST, MOVIE = 12050101, 12050102


def _line(scene, n, text, speaker="甲", *, family="GalGame", scripted=True, sides=None):
    perform = dict(sides=sides) if scripted else None
    return dict(scope="PartnerTalk", family=family, retained=True, scene=scene, source_key=f"{scene}_{n}", event_tag="PartnerX",
                line_type="dialogue" if speaker else "option", speaker=speaker, text=text, perform=perform)


def _message(number, section, text="", options=(), jumps=(0, 0, 0)):
    from zzz_story.filecfg import MessageFields as M

    refs = [dict(role="message", status="text", text=text)] if text else []
    refs += [dict(role=f"option_{n}", status="text", text=t) for n, t in enumerate(options, 1)]
    return dict(thread_id="77", config_id=number, section=section, sender="甲" if text else None, references=refs,
                config_row=dict(zip((M.NEXT_34, M.NEXT_1_34, M.NEXT_2_34), jumps)))


def _book(rows, messages=(), *, side="F", **partner):
    steps = {QUEST * 100 + 1: dict(completion=dict(terms=[])),
             MOVIE * 100 + 1: dict(completion=dict(terms=[dict(arguments="LetterGroupID:77|Status:3")]))}
    quests = {QUEST * 100 + 1: dict(target="去见甲", description="甲在<color=#FFFFFF>门口</color>。"),
              MOVIE * 100 + 1: dict(target="阅读甲的私信")}
    names = {QUEST: "初见", MOVIE: "看电影"}
    stories = SimpleNamespace(rows={}, players={}, quests=quests, index=SimpleNamespace(steps=steps), name=names.get,
                              children={QUEST: [QUEST * 100 + 1], MOVIE: [MOVIE * 100 + 1]})
    partner = dict(partner=1, avatar=1001, agent="甲", group=None, scenes=[],
                   levels=[dict(level=1, upgrade=QUEST, movie=None), dict(level=2, upgrade=None, movie=MOVIE)]) | partner
    return TrustBook(stories, partner, archive_rows(rows), letter_threads(messages), {}, side)


def test_scenes_follow_the_levels_and_not_their_numbers():
    rows = [_line("901", 1, "电影真好看。"), _line("902", 1, "初次见面。")]
    book = _book(rows, scenes=[dict(quest=MOVIE, scene="901", title="散场"), dict(quest=QUEST, scene="902", title="")])
    page = book.page()
    places = [page.index(t) for t in ("信赖 1 级 · 升级任务《初见》", "目标「去见甲」：甲在门口。", "初次见面。", "信赖 2 级 · 观影邀约《看电影》", "剧情场景「散场」", "电影真好看。")]
    assert places == sorted(places) and [r["basis"] for r in book.rows] == ["trust_level"] * 2
    assert "剧情场景「散场」" in "\n".join(book.outline())


def test_two_jobs_of_one_level_have_no_order_in_the_outline_either():
    both = _book([], levels=[dict(level=2, upgrade=QUEST, movie=MOVIE)])
    assert all("\n".join(t).count("谁先谁后未确认") == 2 for t in (both.outline(), both.page().split("\n")))
    assert "谁先谁后" not in "\n".join(_book([]).outline())


def test_a_talk_belongs_to_the_quest_in_its_number():
    page = _book([_line("330010102", 1, "又见面了。", family="Chat"), _line("330010203", 1, "别处的话。", family="Chat")]).page()
    first, second = page.split("观影邀约《看电影》")
    assert "又见面了。" in first and "按编号" in first and "别处的话。" in second


def test_a_talk_matched_by_its_content_says_so():
    chats = [dict(quest=QUEST, scene="330990001", target="去见甲")]
    book = _book([_line("330990001", 1, "门口真冷。", family="Chat")], chats=chats)
    page = book.page()
    assert page.index("没有脚本或编号直接证明") < page.index("（去见甲）") < page.index("门口真冷。") and book.rows[0]["basis"] == "trust_text"


def test_messages_name_the_part_that_each_answer_leads_to():
    messages = [_message(1, 1, "在吗"), _message(2, 1, options=("在", "不在"), jumps=(0, 2, 3)),
                _message(3, 2, "太好了", jumps=(3, 0, 0)), _message(4, 3, "回头见")]
    page = _book([], messages).page()
    assert "### 私信 · 阅读甲的私信" in page and "（回复）不在（接第 3 段）" in page and "太好了（接第 3 段）" in page
    # a quest without any text says so
    assert "没有查到属于这个任务的对白" in page.split("观影邀约《")[0]


def test_drafts_and_the_other_protagonist_stay_out_of_a_scene():
    rows = [_line("901", 1, "定稿。"), _line("901", 2, "旧稿。", scripted=False), _line("901", 3, "哲的话。", "哲", sides=["M"])]
    page = _book(rows, scenes=[dict(quest=QUEST, scene="901", title="")]).page()
    scene, drafts = page.split("脚本没有引用的文本")
    assert "定稿。" in scene and "旧稿。" not in scene and "旧稿。" in drafts and "哲的话。" not in page


def test_the_reviewed_table_is_consistent():
    from zzz_story.playback.stories import StoryIndex

    table = StoryIndex(SimpleNamespace(steps={}, media={}), {}, [], []).trust
    assert len(table) == 62 and max(Counter(p["avatar"] for p in table).values()) == 1
    for partner in table:
        levels = [v["level"] for v in partner["levels"]]
        assert partner["agent"] and levels == sorted(set(levels)) and all(v["upgrade"] or v["movie"] for v in partner["levels"])
        scenes = [s["scene"] for s in partner["scenes"]] + [c["scene"] for c in partner.get("chats", ())]
        assert scenes and len(scenes) == len(set(scenes))
    assert next(p["avatar"] for p in table if p["agent"] == "千夏") == int(DIALOGUE_TAG_ALIASES["partnersunna"]) == 1491


def test_misplaced_dialogue_moves_to_its_own_agent(tmp_path):
    def profile(name, number, body=""):
        return f"### {name}\n\n| **代理人ID** | `{number}` (`x`) |\n\n#### 身世\n\n略。\n\n{body}"

    talk = "##### 街区日常 {n}\n\n- 【{who}】你好 (`PartnerTalk_Chat_{tag}_{n}_01`)\n\n"
    ours, theirs = talk.format(n=1, who="千夏", tag="PartnerSunna"), talk.format(n=2, who="柏妮思", tag="PartnerBurnice")
    head = "#### 街区偶遇与日常对话（共 {n} 幕）\n\n"
    (tmp_path / "07.md").write_text("# 甲\n\n" + profile("柏妮思", 1171, head.format(n=2) + ours + theirs) + profile("派派", 1281), encoding="utf-8")
    (tmp_path / "10.md").write_text("# 乙\n\n" + profile("千夏", 1491) + profile("爱芮", 1501), encoding="utf-8")
    rows = '{"event_tag": "PartnerSunna", "agent_id": "1171"}\n{"event_tag": "PartnerBurnice", "agent_id": "1171"}\n'
    (tmp_path / "dialogue-audit.jsonl").write_text(rows, encoding="utf-8")
    assert move_dialogue(tmp_path) == 1
    assert (tmp_path / "07.md").read_text(encoding="utf-8") == "# 甲\n\n" + profile("柏妮思", 1171, head.format(n=1) + theirs) + profile("派派", 1281)
    assert (tmp_path / "10.md").read_text(encoding="utf-8") == "# 乙\n\n" + profile("千夏", 1491, head.format(n=1) + ours) + profile("爱芮", 1501)
    assert (tmp_path / "dialogue-audit.jsonl").read_text(encoding="utf-8") == rows.replace("1171", "1491", 1)
    with pytest.raises(ValueError, match="已经修正"):
        move_dialogue(tmp_path)
