"""Build the corpus consumed by the InterKnot story archive."""

import argparse
import os
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

import requests

from .bundle import write_bundle
from .extract import extract
from .playback.preview import playback
from .preview import preview
from .readings import add_readings, missing_basis
from .upload import DEFAULT_SERVER, upload_bundle

DEFAULT_BUNDLE = Path("out/story-corpus.json.gz")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="zzz-story", description="默认提取绳网剧情档案库语料。")
    parser.add_argument("--output", type=Path, help="生成新包的位置，默认 out/story-corpus.json.gz")
    parser.add_argument("--data-dir", type=Path, help="使用本地数据快照，跳过联网更新")
    parser.add_argument("--game-dir", type=Path, help="手动指定本地游戏目录")
    parser.add_argument("--no-readings", action="store_true", help="只提取原文，不生成读本、剧情脉络和故事总表")
    commands = parser.add_subparsers(dest="command")
    view = commands.add_parser("preview", help="本地查看章节目录、任务步骤或单场剧情")
    view.add_argument("--source", type=Path, default=DEFAULT_BUNDLE, help="V2 语料包或提取目录")
    selection = view.add_mutually_exclusive_group()
    selection.add_argument("--quest", type=int, help="任务配置 ID")
    selection.add_argument("--scene", help="场景号，保留前导零")
    view.add_argument("--chapter", help="章节标识，如 Chapter240")
    view.add_argument("--family", help="剧情类型，章节目录默认全部，单场默认 GalGame")
    view.add_argument("--route", choices=("M", "F"), help="M 为哲，F 为铃，默认保留双主角")
    play = commands.add_parser("playback", help="按任务触发关系查看演出或回放")
    play.add_argument("--source", type=Path, default=DEFAULT_BUNDLE, help="含播放索引的 V2 包或目录")
    subject = play.add_mutually_exclusive_group(required=True)
    subject.add_argument("--chapter", help="主线章节，如 Chapter240")
    subject.add_argument("--quest", type=int, help="步骤 ID、独立委托父任务 ID，或已核对回放条件的父任务 ID")
    subject.add_argument("--access", type=int, help="从主菜单 AccessConfig ID 反查第一季独立委托")
    subject.add_argument("--episode", type=int, help="回放 ID")
    subject.add_argument("--opening", action="store_true", help="按配置读取开场流程")
    subject.add_argument("--battle", type=int, help="查看旧版战斗前后的演出")
    subject.add_argument("--tapes", action="store_true", help="列出录像带和归属未确认的回放")
    subject.add_argument("--tape", type=int, help="整盘录像带 ID")
    subject.add_argument("--media", help="反查演出触发来源，如 perform:124000028 或 ongoing:112401093")
    subject.add_argument("--line", help="按原文行 ID 反查演出，可附 --dialogue --context 查看原文和相邻回放")
    play.add_argument("--scene", help="与 --chapter 合用，按文本场景反查所有对应演出")
    play.add_argument("--family", help="文本场景类型，默认 GalGame")
    play.add_argument("--route", choices=("M", "F"), help="M 为哲，F 为铃，默认保留双主角")
    play.add_argument("--dialogue", action="store_true", help="附演出对应的原文")
    play.add_argument("--sequence", action="store_true", help="顺读 Chapter070 或第一季独立委托，可指定所属步骤，需指定主角")
    play.add_argument("--context", action="store_true", help="附相邻任务目标、回放条件、同场独立事件和环境对白")
    play.add_argument("--evidence", action="store_true", help="显示条件、脚本、节点和回调")
    play.add_argument("--gaps", action="store_true", help="按章节列出未定位步骤、回放分歧和原文")
    play.add_argument("--markdown", type=Path, help="写入本地 .md 文件")
    upload = commands.add_parser("upload", help="上传已有的语料包")
    upload.add_argument("--server", default=os.environ.get("IK_SERVER") or DEFAULT_SERVER, help="绳网后端地址")
    upload.add_argument("--account", default=os.environ.get("IK_ACCOUNT"), help="管理员邮箱或用户名")
    upload.add_argument("--token", default=os.environ.get("IK_TOKEN"), help="管理员会话令牌")
    args = parser.parse_args(argv)
    if args.command and any((args.output, args.data_dir, args.game_dir, args.no_readings)):
        parser.error("--output、--data-dir、--game-dir、--no-readings 仅用于提取")
    if args.command == "playback":
        try:
            view_text = playback(
                args.source,
                chapter=args.chapter,
                quest=args.quest,
                access=args.access,
                episode=args.episode,
                opening=args.opening,
                battle=args.battle,
                tapes=args.tapes,
                tape=args.tape,
                media=args.media,
                line=args.line,
                scene=args.scene,
                family=args.family,
                route=args.route,
                dialogue=args.dialogue,
                sequence=args.sequence,
                context=args.context,
                evidence=args.evidence,
                gaps=args.gaps,
            )
            if args.markdown:
                if args.markdown.suffix.lower() != ".md" or args.markdown.resolve() == args.source.resolve():
                    raise ValueError("请指定独立的 .md 文件")
                args.markdown.parent.mkdir(parents=True, exist_ok=True)
                args.markdown.write_text(view_text + "\n", encoding="utf-8")
                print(f"已写入 {args.markdown}")
            else:
                print(view_text)
        except (OSError, EOFError, ValueError, KeyError, TypeError, IndexError) as exc:
            print(f"播放预览失败：{exc}", file=sys.stderr)
            return 1
        return 0
    if args.command == "preview":
        try:
            print(
                preview(
                    args.source,
                    quest=args.quest,
                    scene=args.scene,
                    chapter=args.chapter,
                    family=args.family,
                    route=args.route,
                )
            )
        except (OSError, EOFError, ValueError, KeyError, TypeError) as exc:
            print(f"预览失败：{exc}", file=sys.stderr)
            return 1
        return 0
    destination = (args.output or DEFAULT_BUNDLE).resolve()
    if args.command == "upload":
        try:
            upload_bundle(destination, args.server, account=args.account, token=args.token)
        except requests.RequestException as exc:
            print(f"未收到绳网后端的确认（{type(exc).__name__}）。请检查网络和后端地址后重试。", file=sys.stderr)
            return 1
        except (OSError, RuntimeError) as exc:
            print(f"上传未完成：{exc}", file=sys.stderr)
            return 1
        return 0
    try:
        destination.parent.mkdir(parents=True, exist_ok=True)
        with TemporaryDirectory(dir=destination.parent, prefix=".extract-") as temporary:
            work = Path(temporary) / "corpus"
            work.mkdir()
            options = {
                key: value
                for key, value in (("game_dir", args.game_dir), ("data_dir", args.data_dir))
                if value is not None
            }
            extract(out_dir=work, **options)
            skipped = "已指定 --no-readings" if args.no_readings else missing_basis(work)
            if not skipped:
                try:
                    add_readings(work, Path(temporary) / "readings")
                except RuntimeError as exc:
                    raise RuntimeError(f"{exc}。原有语料包没有改动。"
                                       "只需要原文时，在仓库根目录运行 .\\.venv\\Scripts\\python.exe -m zzz_story --no-readings") from exc
            staged = Path(temporary) / "story-corpus.json.gz"
            print("正在打包绳网剧情语料……", flush=True)
            write_bundle(work, staged)
            staged.replace(destination)
    except (OSError, ValueError, RuntimeError) as exc:
        print(f"提取失败：{exc}", file=sys.stderr)
        return 1
    if skipped:
        print(f"提取完成，但只有原文，不含读本、剧情脉络和故事总表：{skipped}。")
        print("上传会整包替换线上语料，线上已有的读本、剧情脉络和故事总表也会消失。")
    else:
        print("提取完成，已包含读本、剧情脉络和故事总表。")
    print(f"语料包位于 {destination}")
    return 0
