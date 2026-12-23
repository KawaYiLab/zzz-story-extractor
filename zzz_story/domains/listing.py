"""Generate a table of contents after all registered domains finish."""

from pathlib import Path


def write_index(lore_dir: Path, stats: dict[str, int]) -> None:
    lines = [
        "# 绝区零（ZZZ）全量世界观与设定文献库\n",
        "本目录由 `zzz-story-extractor` 自动解析自游戏文本包与配置表，完整收录了主线对话之外的全部核心世界观与深层文献。\n",
        "## 目录导览\n",
        "### 1. 代理人全景与身世秘史 (`lore/agents/`)",
        f"- [00_代理人全景总览](agents/00_代理人全景总览.md)：收录 {stats.get('lore_agents', 0)} 位代理人基本资料总览汇总表",
        f"- [未关联代理人互动](agents/13_未关联代理人互动.md)：保留 {stats.get('lore_dialogue_unassigned', 0)} 条尚未关联档案的候选",
        "- [01_狡兔屋](agents/01_狡兔屋.md)：安比、猫又、妮可、比利、星徽·比利",
        "- [02_白祇重工](agents/02_白祇重工.md)：珂蕾妲、安东、本、格莉丝",
        "- [03_维多利亚家政](agents/03_维多利亚家政.md)：可琳、莱卡恩、丽娜、艾莲",
        "- [04_刑侦特勤组](agents/04_刑侦特勤组.md)：朱鸢、青衣、赛斯、简·杜",
        "- [05_奥波勒斯小队](agents/05_奥波勒斯小队.md)：凯撒、露西、莱特、柏妮思、派派、波可娜、「11号」、「扳机」、「席德」",
        "- [06_对空六课](agents/06_对空六课.md)：星见雅、浅羽悠真、月城柳、苍角、希希芙",
        "- [07_卡吕冬之子](agents/07_卡吕冬之子.md)：外环机车党联盟与荒野开拓者",
        "- [08_天琴座与反舌鸟](agents/08_天琴座与反舌鸟.md)：耀嘉音、伊芙琳、雨果、薇薇安",
        "- [09_云岿山与怪啖屋](agents/09_云岿山与怪啖屋.md)：仪玄、橘福福、潘引壶、叶瞬光、伊德海莉、爱丽丝、柚叶、真斗、卢西娅",
        "- [10_坎卜斯黑枝与妄想天使](agents/10_坎卜斯黑枝与妄想天使.md)：照、般岳、琉音、千夏、爱芮、南宫羽、普罗米娅、挽昼、菲欧妮",
        "- [11_达识结社与空巡局](agents/11_达识结社与空巡局.md)：维琳娜、诺姆、希格莉德、克拉蕾、洛克茜、蕾米埃尔",
        "- [12_漫游者与特别存在](agents/12_漫游者与特别存在.md)：哲、铃、流浪猫小黑等",
        f"- [14_人物志与重要NPC](agents/14_人物志与重要NPC.md)：收录 {stats.get('lore_npcs', 0)} 位关键 NPC 人物志（另有 {stats.get('lore_agent_bmw_merged', 0)} 条已并入自机代理人档案）\n",
        "### 2. 装备文献与造物图鉴 (`lore/equipment/`)",
        f"- [01_驱动盘唱片物语](equipment/01_驱动盘唱片物语.md)：收录 {stats.get('lore_discs', 0)} 套驱动盘唱片文献、调律属性与 6 重奏分轨物语",
        f"- [02_音擎档案与题记](equipment/02_音擎档案与题记.md)：收录 {stats.get('lore_w_engines', 0)} 款音擎战术构造、核心改装回路与专属题记名言录",
        f"- [03_邦布机体图鉴](equipment/03_邦布机体图鉴.md)：收录 {stats.get('lore_bangboos', 0)} 款邦布机体图鉴、机体格言、技能回路、助战鸣徽与台词",
        f"- [04_收藏展架与风味展品](equipment/04_收藏展架与风味展品.md)：收录 {stats.get('lore_collectibles', 0)} 件展架藏品、风味物语与题记名言",
        f"- [05_名片物语与风味藏品](equipment/05_名片物语与风味藏品.md)：收录 {stats.get('lore_flavor_items', 0)} 项名片物语、动态壁纸、纪念饰品与随便观风物藏品\n",
        "### 3. 绳网论坛与通讯 (`lore/interknot/`)",
        *(
            [
                f"- [任务步骤](interknot/任务步骤.md) 收录 {stats['lore_quest_steps']} 个任务步骤，按配置中的连接分组"
            ]
            if stats.get("lore_quest_steps")
            else []
        ),
        "- [01_委托人任务档案](interknot/01_委托人任务档案.md)：全量绳网论坛委托求助信（发帖人/正文/附言/楼层热评）与各街区实装委托档案（委托人/空洞舞台/三星指标/阶段链），严格按五大官方板块与编号递增排序",
        "- [02_绳网私信与手机短信](interknot/02_绳网私信与手机短信.md)：即时通讯私信会话流（日常吐槽、八卦求助、协会联络）",
        f"- [03_报刊亭新闻与社区热议](interknot/03_报刊亭新闻与社区热议.md)：收录 {stats.get('lore_news', 0)} 条报刊亭新闻/广告与 {stats.get('lore_bmw_posts', 0)} 篇社区热议事件",
        f"- [04_邮件档案与生日祝福](interknot/04_邮件档案与生日祝福.md)：收录 {stats.get('lore_mails', 0)} 封生日贺信与系统通知邮件",
        f"- [05_治安局与市井事件记录](interknot/05_治安局与市井事件记录.md)：收录 {stats.get('lore_hsc_events', 0)} 组市民事务与活动互动事件故事\n",
        "### 4. Random Play 录像店影音档案 (`lore/cinema/`)",
        f"- [01_旧文明电影与影评](cinema/01_旧文明电影与影评.md)：收录 {stats.get('lore_movies', 0)} 部影片长梗概、题材流派、原声台词选摘与顾客影评",
        f"- [02_录像带馆藏与顾客求片](cinema/02_录像带馆藏与顾客求片.md)：收录 {stats.get('lore_vhs', 0)} 部录像带馆藏介绍与 {stats.get('lore_vhs_requests', 0)} 条顾客求片心愿",
        f"- [03_观影约会与银幕对白](cinema/03_观影约会与银幕对白.md)：收录 {stats.get('lore_double_date_movies', 0)} 场观影约会银幕对白（{stats.get('lore_double_date_lines', 0)} 句）\n",
        "### 5. 新艾利都世界观百科与空洞规则 (`lore/glossary/`)",
        "- [01_空洞与以太规则](glossary/01_空洞与以太规则.md)：主线全章节历程纪事、以太物理规则、新艾利都生存法则与全量以太侵蚀病理图鉴",
        "- [02_空洞鸣徽与古物预言](glossary/02_空洞鸣徽与古物预言.md)：零号空洞全 25 大流派鸣徽考据、古物预言与代理人专属共鸣密藏",
        f"- [03_世界观词条与百科弹窗](glossary/03_世界观词条与百科弹窗.md)：收录 {stats.get('lore_codex', 0)} 条世界观名词百科弹窗词条",
        f"- [04_敌方与以骸图鉴](glossary/04_敌方与以骸图鉴.md)：收录 {stats.get('lore_enemies', 0)} 种以骸、叛军与首领敌方档案",
        f"- [05_零号空洞失物与探索档案](glossary/05_零号空洞失物与探索档案.md)：收录 {stats.get('lore_archives', 0)} 条空洞失物、旧都线索、临界推演与古玩文献",
        f"- [06_法厄同成就与任务纪事](glossary/06_法厄同成就与任务纪事.md)：收录 {stats.get('lore_chronicles', 0)} 条成就、奖杯、加载过场与录像带纪事\n",
        "### 6. 街区众生相与市井传闻 (`lore/street/`)",
        "- [01_街区路人与市井闲聊](street/01_街区路人与市井闲聊.md)：全 10 大核心地标街区（六分街、光映广场、黑雁工地、芭莱大厦、野火镇、索恩区、卫非地半岛、云岿山、斯科特哨站与街头邦布）全量市井逸事对话与漫步环境气泡全集\n",
        "## 统计概要\n",
        f"- **收录代理人**：{stats.get('lore_agents', 0)} 位，**非自机 NPC 人物志**：{stats.get('lore_npcs', 0)} 位",
        f"- **互动候选**：{stats.get('lore_dialogue_candidates', 0)} 条；所有来源与路线去向见 agents/dialogue-audit.jsonl",
        "- **短信来源与发送方证据**：见 interknot/message-audit.jsonl",
        f"- **收录驱动盘唱片**：{stats.get('lore_discs', 0)} 套",
        f"- **收录音擎装备**：{stats.get('lore_w_engines', 0)} 款",
        f"- **收录邦布图鉴**：{stats.get('lore_bangboos', 0)} 只",
        f"- **收录展架藏品**：{stats.get('lore_collectibles', 0)} 件，**名片与风味造物**：{stats.get('lore_flavor_items', 0)} 项",
        f"- **收录长篇委托**：{stats.get('lore_quests', 0)} 条",
        f"- **收录短信对话**：{stats.get('lore_messages', 0)} 条",
        f"- **收录报刊新闻/热议**：{stats.get('lore_news', 0)} 条新闻/广告 + {stats.get('lore_bmw_posts', 0)} 篇热议",
        f"- **收录邮件与市井事件**：{stats.get('lore_mails', 0)} 封邮件 + {stats.get('lore_hsc_events', 0)} 组事件",
        f"- **收录旧文明影片**：{stats.get('lore_movies', 0)} 部（影评 {stats.get('lore_movie_comments', 0)} 条）、**录像带与求片**：{stats.get('lore_vhs', 0)} + {stats.get('lore_vhs_requests', 0)} 条、**观影约会**：{stats.get('lore_double_date_movies', 0)} 场",
        f"- **收录空洞词条与古物**：{stats.get('lore_tips', 0)} 条规则 + {stats.get('lore_tarots', 0)} 个鸣徽古物",
        f"- **收录百科/敌方/空洞失物/成就纪事**：{stats.get('lore_codex', 0)} + {stats.get('lore_enemies', 0)} + {stats.get('lore_archives', 0)} + {stats.get('lore_chronicles', 0)} 条",
        f"- **收录市井街区逸闻**：{stats.get('lore_street_lines', 0)} 条",
    ]
    (lore_dir / "README.md").write_text("\n".join(lines), encoding="utf-8")
