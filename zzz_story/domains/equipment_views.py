"""Render equipment catalog sections from collected records."""

from __future__ import annotations

from pathlib import Path

SLOT_PARTITION_METADATA: dict[int, tuple[str, str]] = {
    1: ("I号位（分区1）", "固定基础属性：生命值（Flat HP）"),
    2: ("II号位（分区2）", "固定基础属性：攻击力（Flat ATK）"),
    3: ("III号位（分区3）", "固定基础属性：防御力（Flat DEF）"),
    4: ("IV号位（分区4）", "高级属性：暴击率 / 暴击伤害 / 攻击力% / 防御力% / 生命值% / 异常精通"),
    5: ("V号位（分区5）", "进阶属性：属性伤害加成（火/冰/电/物/以太/风） / 穿透率 / 攻击力% / 防御力% / 生命值%"),
    6: ("VI号位（分区6）", "机制属性：能量自动回复 / 冲击力 / 异常掌控 / 攻击力% / 防御力% / 生命值%"),
}


def write_discs(equip_dir: Path, discs) -> None:
    disc_md: list[str] = [
        f"# 新艾利都驱动盘唱片物语（收录{len(discs)}套调律文献与6重奏分轨物语）\n",
        "> 驱动盘（Drive Disc）不仅是代理人调节以太适配率的核心作战插件，更铭刻着旧文明遗音与新艾利都流传的旋律纪实。每一套完整的驱动盘都是一张拥有6个分轨曲目的EP黑胶唱片，随着音擎转动共鸣，为代理人注入独特的以太战斗节拍。\n",
        "## 驱动盘六大分区与属性调律法则\n",
        "新艾利都音像店（如六分街吟游唱针）将驱动盘规范为六大插槽分区，各自承载不同的调律机制：\n",
        "| 分区插槽 | 调律定位 | 属性规则与战术倾向 |",
        "| :--- | :--- | :--- |",
        "| **I号位（分区1）** | 基础生命 | 固定主属性：生命值（Flat HP） |",
        "| **II号位（分区2）** | 基础攻击 | 固定主属性：攻击力（Flat ATK） |",
        "| **III号位（分区3）** | 基础防御 | 固定主属性：防御力（Flat DEF） |",
        "| **IV号位（分区4）** | 战技倾向 | 随机主属性：暴击率 / 暴击伤害 / 攻击力% / 防御力% / 生命值% / 异常精通 |",
        "| **V号位（分区5）** | 属性穿透 | 随机主属性：属性伤害加成（火/冰/电/物/以太/风） / 穿透率 / 攻防生% |",
        "| **VI号位（分区6）** | 核心机制 | 随机主属性：能量自动回复 / 冲击力 / 异常掌控 / 攻防生% |\n",
        f"## 收录 {len(discs)} 套驱动盘战术流派与唱片速查总览\n",
        "| 编号 | 唱片名称 | 战术流派 | 官方定位特征 | 2件套共鸣效果 | 4件套战术机制概要 | 分轨收录 |",
        "| :--- | :--- | :--- | :--- | :--- | :--- | :--- |",
    ]

    for d in discs:
        four_brief = d["four_pc"].replace("\n", " ")
        if len(four_brief) > 50:
            four_brief = four_brief[:48] + "..."
        disc_md.append(
            f"| `{d['id']}` | **《{d['name']}》** | {d['cat_icon']} {d['category']} | `{d['tag']}` | {d['two_pc']} | {four_brief} | 6部曲全 |"
        )

    disc_md.append("\n---\n")
    disc_md.append("## 驱动盘唱片物语详篇（按官方编号递增排序）\n")

    for d in discs:
        disc_md.append(f"### 《{d['name']}》（编号：{d['id']}）\n")
        disc_md.append("| 唱片指标 | 调律文献记录 |")
        disc_md.append("| :--- | :--- |")
        disc_md.append(f"| **唱片编号 / ID** | `{d['id']}` |")
        disc_md.append(f"| **战术流派分类** | {d['cat_icon']} {d['category']} |")
        disc_md.append(f"| **官方定位特征** | `{d['tag']}` |")
        if d["filter_opt"]:
            disc_md.append(f"| **驱动盘检索标签** | `{d['filter_opt']}` |")
        if d["hint"]:
            disc_md.append(f"| **调律适用建议** | {d['hint']} |")
        disc_md.append("")

        disc_md.append("#### 💿 唱片文献与背景纪事\n")
        disc_md.append(f"> {d['story'].replace(chr(10), chr(10) + '> ')}\n")

        disc_md.append("#### 🎵 调律共鸣效果\n")
        disc_md.append(f"- **2件套共鸣**：{d['two_pc']}")
        disc_md.append(f"- **4件套共鸣**：{d['four_pc']}\n")

        disc_md.append("#### 🎼 六重奏分轨曲目物语（共 6 部曲全集）\n")
        for slot in range(1, 7):
            meta = SLOT_PARTITION_METADATA[slot]
            tr = d["slots"].get(slot, {})
            tr_name = tr.get("name", f"{d['name']}[{slot}]")
            tr_des = tr.get("des", "")
            disc_md.append(f"##### 【第 {slot} 部分曲目】{tr_name}（{meta[0]}）\n")
            disc_md.append(f"- **分区调律职能**：{meta[1]}")
            if tr_des:
                disc_md.append("- **旋律题记与歌谣物语**：\n")
                disc_md.append(f"> {tr_des.replace(chr(10), chr(10) + '> ')}\n")
            else:
                disc_md.append("- **旋律题记**：暂缺\n")

        disc_md.append("---\n")
    (equip_dir / "01_驱动盘唱片物语.md").write_text("\n".join(disc_md), encoding="utf-8")


def write_engines(equip_dir: Path, engines) -> None:
    engine_md = [
        f"# 新艾利都音擎档案与专属题记（收录{len(engines)}款核心改装与战士名言录）\n",
        "> 音擎（W-Engine）是新艾利都空洞作战最核心的高能动力装置与战术武器。每一款特制音擎的外壳与调谐回路，都封存着设计者的执念、改装工艺与战士在裂隙深处的烈火足迹。高阶专属音擎的铭牌与机械外壳上，更铭刻着代理人出生入死时的经典名言与题记。\n",
        f"## 收录 {len(engines)} 款音擎品质与战术回路速查总览\n",
        "| 品质 | 音擎名称 | 类别 / 专属归属 | 所属阵营 | 核心改装回路（被动） | 专属题记名言录 |",
        "| :--- | :--- | :--- | :--- | :--- | :--- |",
    ]

    for eng in engines:
        q_brief = eng["quote"].replace("\n", " ")
        if len(q_brief) > 35:
            q_brief = q_brief[:33] + "..."
        engine_md.append(
            f"| **{eng['rank']}级** | **《{eng['name']}》** | {eng['category_label']} | {eng['owner_camp'] or '-'} | {eng['skill_title'] or '-'} | {q_brief or '-'} |"
        )

    engine_md.append("\n---\n")
    engine_md.append("## 音擎详篇档案（按品质与系列严格排序）\n")

    for eng in engines:
        engine_md.append(f"### 【{eng['name']}】（{eng['rank']}级 · {eng['category_label']}）\n")
        engine_md.append("| 音擎参数 | 战术构造档案 |")
        engine_md.append("| :--- | :--- |")
        engine_md.append(f"| **品质级别** | **{eng['rank']} 级** |")
        engine_md.append(f"| **定位分类** | {eng['category_label']} |")
        if eng["owner_agent"]:
            engine_md.append(f"| **专属代理人** | **{eng['owner_agent']}**（所属阵营：{eng['owner_camp']}） |")
        if eng["short_desc"]:
            engine_md.append(f"| **官方简评** | {eng['short_desc']} |")
        if eng["skill_title"]:
            engine_md.append(f"| **核心改装回路** | **{eng['skill_title']}** |")
        engine_md.append("")

        if eng["quote"]:
            engine_md.append("#### 📜 专属题记与战士心声\n")
            engine_md.append(f"> {eng['quote'].replace(chr(10), chr(10) + '> ')}\n")

        engine_md.append("#### ⚙️ 音擎构造与由来纪实\n")
        engine_md.append(f"{eng['story']}\n")

        if eng["skill_title"] or eng["skill_des_r1"]:
            engine_md.append(f"#### 🔧 核心改装回路：{eng['skill_title']}\n")
            if eng["skill_des_r1"]:
                engine_md.append(f"- **改造 1 阶效果**：{eng['skill_des_r1']}")
            if eng["skill_des_r5"] and eng["skill_des_r5"] != eng["skill_des_r1"]:
                engine_md.append(f"- **改造 5 阶（满星）**：{eng['skill_des_r5']}")
            engine_md.append("")

        engine_md.append("---\n")
    (equip_dir / "02_音擎档案与题记.md").write_text("\n".join(engine_md), encoding="utf-8")


def write_bangboos(equip_dir: Path, sorted_bangboos) -> None:
    bangboo_md = [
        "# 新艾利都邦布机体全景图鉴与核心技能档案\n",
        "> 邦布（Bangboo）是新艾利都社会不可或缺的人工智能机械生命，也是空洞探索中唯一具备极高以太适性的探索向导。\n",
        f"> 本图鉴收录 {len(sorted_bangboos)} 款战斗伴随与特型向导邦布，按「S 级机体 → A 级机体 → 特型向导机体」品质与机体代号递增排序，汇编机体格言、主动技回路、邦布连携技、专属额外能力、零号空洞助战鸣徽及战斗台词。\n",
        "## 邦布全景机体速查总览表\n",
        "| 品质 | 邦布名称 (英文代号) | 战术/阵营偏向 | 主动技回路 | 连携技 | 专属额外能力 | 萌趣台词摘录 |",
        "| :--- | :--- | :--- | :--- | :--- | :--- | :--- |",
    ]

    for b in sorted_bangboos:
        rank_tag = "🟡 S级" if b["rank"] == "S" else ("🟣 A级" if b["rank"] == "A" else "⭐ 特型")
        act_tag = b["active_title"] if b["active_title"] else "—"
        qte_tag = b["qte_title"] if b["qte_title"] else "—"
        talent_tag = b["talent_title"] if b["talent_title"] else "—"
        quote_sample = b["voices"][0] if b["voices"] else "—"
        if len(quote_sample) > 30:
            quote_sample = quote_sample[:28] + "..."
        bangboo_md.append(
            f"| {rank_tag} | **{b['name']}** ({b['en_name']}) | {b['syn_icon']} {b['cat_tag']} | `{act_tag}` | `{qte_tag}` | `{talent_tag}` | {quote_sample} |"
        )

    bangboo_md.append("\n---\n")

    current_group = ""
    for b in sorted_bangboos:
        group_title = (
            "## 一、S 级巅峰战斗邦布机体（22 款全集）\n"
            if b["rank"] == "S"
            else (
                "## 二、A 级实用特化邦布机体（19 款全集）\n"
                if b["rank"] == "A"
                else "## 三、特型伴随向导邦布（传奇绳匠机体）\n"
            )
        )
        if group_title != current_group:
            current_group = group_title
            bangboo_md.append(group_title)

        bangboo_md.append(f"### {b['name']}（{b['en_name']}）\n")
        bangboo_md.append("| 机体指标 | 规格参数与配置记录 |")
        bangboo_md.append("| :--- | :--- |")
        bangboo_md.append(f"| **官方机体编号 / ID** | `{b['id']}` |")
        bangboo_md.append(f"| **机体品质档位** | {b['rank_badge']} |")
        bangboo_md.append(f"| **战术/阵营偏向** | {b['syn_icon']} {b['cat_tag']} |")
        bangboo_md.append(f"| **战术羁绊激活条件** | `{b['cond_desc']}` |")
        if b["tarot_name"]:
            bangboo_md.append(f"| **空洞助战鸣徽** | {b['tarot_name']} |")
        bangboo_md.append("")

        bangboo_md.append("#### 🤖 机体格言与档案纪事\n")
        bangboo_md.append(f"> *{b['desc'].replace(chr(10), chr(10) + '> ')}*\n")

        bangboo_md.append("#### ⚡ 核心技能回路\n")
        if b["active_title"] or b["active_des"]:
            bangboo_md.append(f"##### 1. 主动技：{b['active_title']}\n{b['active_des']}\n")
        if b["qte_title"] or b["qte_des"]:
            bangboo_md.append(f"##### 2. 邦布连携技：{b['qte_title']}\n{b['qte_des']}\n")
        elif b["rank"] != "SP":
            bangboo_md.append("##### 2. 邦布连携技：无\n*本机体无独立连携技，专注常态主动技与战术辅助回路。*\n")

        if b["talent_title"] or b["talent_des_lv1"]:
            bangboo_md.append(f"##### 3. 专属额外能力：{b['talent_title']}")
            if b["talent_des_lv1"]:
                bangboo_md.append(f"- **基础触发效果（Lv.1）**：{b['talent_des_lv1']}")
            if b["talent_des_lv5"] and b["talent_des_lv5"] != b["talent_des_lv1"]:
                bangboo_md.append(f"- **完全升级效果（Lv.5 满星）**：{b['talent_des_lv5']}")
            bangboo_md.append("")

        if b["tarot_des"]:
            bangboo_md.append("#### 🎴 零号空洞助战鸣徽效果\n")
            bangboo_md.append(f"- **助战鸣徽**：{b['tarot_name']}")
            bangboo_md.append(f"- **鸣徽增益效果**：{b['tarot_des']}\n")

        if b["voices"]:
            bangboo_md.append("#### 📢 战地语音与萌趣台词\n")
            for vl in b["voices"]:
                bangboo_md.append(f"- {vl}")
            bangboo_md.append("")

        if b["tactical_tips"]:
            bangboo_md.append("#### 🧭 空洞实况与战术指引通讯（以太神经同步）\n")
            for tl in b["tactical_tips"]:
                bangboo_md.append(f"- {tl}")
            bangboo_md.append("")

        bangboo_md.append("---\n")
    (equip_dir / "03_邦布机体图鉴.md").write_text("\n".join(bangboo_md), encoding="utf-8")


def write_collectibles(equip_dir: Path, sorted_collections) -> None:
    col_md = [
        "# 录像店展示架与收藏品风味物语\n",
        "> Random Play 货架与展柜上陈列的纪念品、市井手办、潮流玩偶与音擎微缩模型，记录着六分街街坊、委托人与代理人的日常趣事与深层回忆。\n",
        f"> 本档案收录 {len(sorted_collections)} 件展架藏品，按「纪事珍存 → 活动限定 → 潮流藏品 → 音擎模型」分类与藏品编号递增排序。\n",
        f"## 收录 {len(sorted_collections)} 件展架藏品风味速查总览表\n",
        "| 编号 | 展品名称 | 官方分类 | 所属系列 / 主题 | 展品风味简介 |",
        "| :--- | :--- | :--- | :--- | :--- |",
    ]

    for c in sorted_collections:
        brief = c["story"].replace("\n", " ").strip()
        if len(brief) > 45:
            brief = brief[:43] + "..."
        col_md.append(f"| `{c['cid']}` | **{c['name']}** | {c['cat_badge']} | {c['sub']} | {brief} |")

    col_md.append("\n---\n")

    current_cat = -1
    cat_titles = [
        "## 第一辑：纪事珍存与市井纪念（共 8 件）\n> 六分街街坊的生活赠礼、代理人亲赠信物与法厄同兄妹的探险留念。\n",
        "## 第二辑：活动限定与庆典风物（共 3 件）\n> 新艾利都跨界品牌联名、巨星演艺庆典与商业街特供纪念品。\n",
        "## 第三辑：三Z潮流潮玩与套组展品（共 23 件）\n> 六分街「三Z设计工作室（三Z STUDIO）」与潮流品牌旗下热门系列。\n",
        "## 第四辑：音擎微缩手办与战术原型模型（共 98 件）\n> 代理人专属武器与工坊经典音擎的 1:1 比例精密微缩展品，附带使用者专属题记。\n",
    ]

    for c in sorted_collections:
        if c["cat_order"] != current_cat:
            current_cat = c["cat_order"]
            col_md.append(cat_titles[current_cat])

        col_md.append(f"### 【{c['name']}】（编号：`{c['cid']}`）\n")
        col_md.append("| 展品指标 | 展柜配置记录 |")
        col_md.append("| :--- | :--- |")
        col_md.append(f"| **官方藏品编号** | `{c['cid']}` |")
        col_md.append(f"| **官方所属分类** | {c['cat_badge']} |")
        col_md.append(f"| **所属系列 / 题材** | {c['sub']} |")
        col_md.append("| **展架陈列类型** | 货架陈列摆件 / 微缩模型 |")
        col_md.append("")

        col_md.append("#### 📖 展品风味文献\n")
        col_md.append(f"> {c['story'].replace(chr(10), chr(10) + '> ')}\n")

        if c["quote"]:
            col_md.append("#### 💬 专属题记 / 纪念名言\n")
            col_md.append(f"> *{c['quote']}*\n")

        col_md.append("---\n")
    (equip_dir / "04_收藏展架与风味展品.md").write_text("\n".join(col_md), encoding="utf-8")
