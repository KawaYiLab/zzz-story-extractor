# 绝区零剧情语料提取器

为绳网剧情档案库 MCP 生成简体中文语料，让 AI 能找到游戏里的任何一段剧情，并按先后读懂它。

已适配绝区零 3.4.0，含第三季第五章「长日终尽」。

在 Windows 上安装 Python 3.11 或更高版本，双击仓库根目录的 **一键提取.cmd**。首次运行会准备 Python 环境并下载文本和配置。工具会自动查找本机游戏资源，用来识别说话人和场景。

提取完成后，供档案库导入的文件是 **out/story-corpus.json.gz**。包内含主线、活动、支线、代理人故事、漫画、过场字幕和设定资料。哲与铃的剧情收在同一包中。再次双击即可更新，成功后才会替换旧包。

提取完原文后，工具会接着生成分季读本、剧情脉络和故事总表，一起装进包里，让 AI 按先后读剧情。这一步目前只适配 3.4.0，还需要本机装有同版本的游戏。条件不满足时照常提取原文，并在结束时说明缺了什么。读本某一步出错时，提取会停下并说明原因，旧包保持不变。整个过程约 12 分钟。

上传会整包替换线上语料，只有原文的包会让线上的读本和总表消失。

只要原文时，运行 `.\.venv\Scripts\python.exe -m zzz_story --no-readings`。

同一游戏版本也可能有多次热更新。一键提取会核对本机资源、静默更新和数据修订号，在上游最近 10 次提交中查找对应的快照。找不到时优先沿用已校验的缓存。任务、演出或回放表与本机不符时仍跳过播放索引。`--data-dir` 始终只读指定的输入表，适合离线复核。

## 在本地查看剧情

提取完成后，可以在仓库根目录用 PowerShell 查剧情。`--route F` 读铃的视角，`--route M` 读哲的视角，省略时两份都显示。

```powershell
$python = ".\.venv\Scripts\python.exe"
# 章节目录和单场对白
& $python -m zzz_story preview --chapter Chapter240 --route F
& $python -m zzz_story preview --chapter Chapter240 --scene 124000028 --route M
# 顺着任务读一章，写成 Markdown
& $python -m zzz_story playback --chapter Chapter240 --route F --dialogue --markdown build/Chapter240-F.md
# 录像带目录和其中一盘
& $python -m zzz_story playback --tapes
& $python -m zzz_story playback --tape 1 --route F --dialogue
# 从任务、演出或一句原文反查前后剧情
& $python -m zzz_story playback --quest 4240504 --route F --dialogue --evidence
& $python -m zzz_story playback --media perform:124000028
& $python -m zzz_story playback --line CH070_Ongoing_110701018_0001 --route F --dialogue --context
```

- `--evidence` 显示任务条件和触发依据，`--context` 展开同场交互与环境对白，`--gaps` 列出还没有定位的原文。
- `--source` 指定其他语料包或提取目录，默认读 `out/story-corpus.json.gz`。
- `--line` 需要完整的原文 ID，不能用搜索结果的行号代替。
- `playback` 需要本机装有同版本的游戏才能生成索引。静态分析得到的路径不保证玩家触发过所有分支。

## 上传到绳网后端

这一步需要绳网管理员账号，只供维护者更新线上档案库。

已有语料包时，直接双击 **一键上传.cmd**。按提示输入绳网管理员的邮箱或用户名和密码，工具会把现有包发到 `https://ik.tiwat.cn`。包传完后由后端在后台校验、建索引并切换，工具会一直显示导入阶段和进度，看到「语料已生效」和语料版本 ID 即表示发布成功。导入失败时会显示原因，线上仍是原来的语料。中途关掉窗口或按 Ctrl-C 只是不再等待，后端会照常导入完，可在管理后台查看结果。

也可以在仓库根目录用 PowerShell 运行同一条上传命令。

```powershell
.\.venv\Scripts\python.exe -m zzz_story upload
```

原有的 `IK_ACCOUNT`、`IK_PASSWORD` 和 `IK_TOKEN` 环境变量仍可用。设置了管理员令牌 `IK_TOKEN` 就会直接上传。自建后端可用 `IK_SERVER` 指定地址。

## 许可与来源

代码采用 [MIT 许可](LICENSE)。游戏文本版权归米哈游所有，请勿公开分发提取的语料。

文本与配置来自 [ZenlessData](https://git.mero.moe/dimbreath/ZenlessData)。演出资源解析参考 [zenless-voice](https://github.com/simon300000/zenless-voice)（MIT），Oodle 解压使用 [pyooz](https://pypi.org/project/pyooz/)（GPLv3）。
