# 剧情语料版本发布检查清单

每次游戏更新走完提取、后端配置和线上 MCP 验收。上传后工具会等后端的导入任务完成，最终回执的 `active=true` 表示语料已生效，版本别名和角色检索别名随 `ikserver-rs` 的服务代码发布。

## 提取与打包

- [ ] 核对本机游戏资源与 ZenlessData 快照对应的游戏版本。记录目标版本、上游提交、新增主线的章节 ID 和官方标题。用本次和上次的语料对照新增章节，按实际资料确认归属。
- [ ] 在提取器仓库根目录运行 `一键提取.cmd`，检查 `out/story-corpus.json.gz` 内的 `manifest.source_version` 与 `manifest.chapters`。确认新增主线有原文，记录章节行数供上线核对。
- [ ] 核对新版本配置有无字段或容器变动，抽查新章演出的原文、梗概和署名，以及新增角色档案和版本涉及的补充资料。提取规则有变更时，在提取器仓库跑 `pytest` 和 `ruff check .`。

## 后端查询

- [ ] **版本别名。** 把核验过的「版本号 → 新增主线章节」登记到后端的 `RELEASES` 表。保留已有映射。该表供目录、检索和顺读共用。 [版本映射代码](https://github.com/KawaYiLab/ikserver-rs/blob/main/crates/story/src/engine/releases.rs)
- [ ] **角色别名。** 对照新旧版本的角色资料和中英文 TextMap。在 `aliases.json` 补上已核验的英文短名和全名，确认中文目标能定位到对应档案。遇到同名或身份歧义时先查源数据。 [角色别名表](https://github.com/KawaYiLab/ikserver-rs/blob/main/crates/story/aliases.json)
- [ ] **MCP 指引。** 看一遍 `chapter_summary` 提示词和总结、查证指引。按版本查询时，应把用户指定的版本号放进 `path`。版本查询报错或为空时，应核对顶层目录的快照版本和章节列表，再用已确认的章节名或 ID 查询。 [提示词](https://github.com/KawaYiLab/ikserver-rs/blob/main/crates/story/src/mcp/prompts.rs) · [使用指引](https://github.com/KawaYiLab/ikserver-rs/tree/main/crates/story/guides/method)
- [ ] 扩充新版本的回归断言，覆盖版本号、上一版本、旧快照缺少目标章节，以及新增英文别名。在后端仓库运行：

  ```powershell
  cargo test -p ik-story --lib --test e2e --test chapter_suggestions --test compact_contract --test profile_contract
  ```

## 上传、部署与验收

- [ ] 运行 `一键上传.cmd`，核对回执中的游戏版本和语料 ID。有后端改动时，按后端部署流程发布，再进行下面的线上验收。单独补版本或角色别名可以复用已生效的兼容语料。 [后端部署手册](https://github.com/KawaYiLab/ikserver-rs/blob/main/deploy/README.md)
- [ ] 用平时客户端连接的 MCP 端点验收。下面以 3.4 为例，后续替换为对应版本、章节和角色。

| 要检查的入口 | 3.4 示例 | 预期 |
| --- | --- | --- |
| 生效快照与版本别名 | `ik_catalog()` | `structuredContent.snapshotVersion` 为 `3.4.0`，`data.releaseAliases` 中 `3.4` 指向 `ch:Chapter250`，且 `available=true` |
| 正式章节 | `ik_catalog(path="ch:Chapter250")`、`ik_catalog(path="长日终尽")` | 都定位到 `ch:Chapter250`，行数与提取清单一致 |
| 版本查询 | `ik_catalog(path="3.4版本")`、`ik_catalog(keyword="3.4")`、`ik_search(keyword="3.4版本")` | `data.rangeInfo.groupIds` 都指向 `ch:Chapter250` |
| 按版本读原文 | `ik_read(docId="3.4.0", limit=1)` | 返回目标章原文 |
| 跨语言角色检索 | `ik_character(name="Lindverne")`、`ik_character(name="林德薇恩")` | 都为 `found`，档案来源一致 |
| 总结入口 | 获取 `chapter_summary`（`chapter="3.4版本"`），再从客户端发起「总结 3.4 剧情」 | 指引使用用户指定版本，实际调用定位到「长日终尽」并读取原文 |

若章节 ID 能读到、版本号查询却返回 `0 篇 · 0 行` 或「没有已确认的主线章节映射」，先核对线上 `releaseAliases` 和后端部署版本。3.4 发布时，线上快照已经是 `3.4.0`，`ch:Chapter250` 有 289 篇、3,189 行，但版本号入口仍缺映射。全库的篇数和行数只能用于核对整份快照，判断某章是否收录时用章节目录。
