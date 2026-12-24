from __future__ import annotations

import argparse
import sys
from pathlib import Path
from urllib.parse import urlsplit

from . import __version__, config, pipeline, review, vlm
from .ledger import Ledger


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="snapharvest", description="スマホ写真をローカル VLM で仕分け、研究メモを Obsidian ノートにする")
    p.add_argument("--version", action="version", version=__version__)
    p.add_argument("--config", type=Path, default=config.default_path(), help="設定ファイル（既定: %(default)s）")
    sub = p.add_subparsers(dest="command", required=True)
    sub.add_parser("init", help="設定ファイルとフォルダを作る")
    sub.add_parser("check", help="フォルダと推論エンジンの状態を確かめる")
    run = sub.add_parser("run", help="インボックスを仕分ける")
    run.add_argument("--dry-run", action="store_true", help="判定だけ行い、何も移動・記録しない")
    run.add_argument("--limit", type=_positive, metavar="N", help="最大 N 枚だけ処理する")
    res = sub.add_parser("to-research", help="要確認の画像を研究に移してノートを作る")
    res.add_argument("images", nargs="+", type=Path, metavar="画像", help="要確認フォルダ内のファイル名、またはパス")
    res.add_argument("--field", metavar="分野", help="省略すると VLM が選んだ分野を使う")
    sub.add_parser("review", help="削除候補の確認ページを作り直す")
    args = p.parse_args(argv)
    try:
        return {"init": _init, "check": _check, "run": _run,
                "to-research": _to_research, "review": _review}[args.command](args)
    except (config.ConfigError, OSError) as e:
        print(f"エラー: {e}", file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        print("\n中断しました。続きは次の `snapharvest run` で再開します。", file=sys.stderr)
        return 130


def _positive(s: str) -> int:
    n = int(s)
    if n < 1:
        raise argparse.ArgumentTypeError("1 以上を指定してください")
    return n


def _init(args) -> int:
    path: Path = args.config
    if path.exists():
        print(f"設定ファイルは既にあります: {path}")
    else:
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("x", encoding="utf-8") as f:
            f.write(config.DEFAULT_TOML)
        print(f"設定ファイルを作りました: {path}")
    cfg = config.load(path)
    cfg.work_dir.mkdir(parents=True, exist_ok=True)
    pipeline.prepare(cfg)  # Vault は打ち間違いに気づけるよう、無ければ作らずエラーにする
    print(f"インボックス: {cfg.inbox}\n研究ノート:   {cfg.research}")
    return 0


def _check(args) -> int:
    cfg = config.load(args.config)
    pipeline.prepare(cfg)
    print("OK  フォルダとファイルシステム")
    if urlsplit(cfg.base_url).hostname not in ("localhost", "127.0.0.1", "::1"):
        print(f"注意 {cfg.base_url} はこの PC の外です。画像が外部に送られます")
    try:
        models = vlm.list_models(cfg)
    except (vlm.VLMUnavailable, vlm.VLMError) as e:
        print(f"NG  推論エンジン: {e}")
        return 1
    if cfg.model not in models:
        print(f"NG  モデル {cfg.model} がありません。利用できるもの: {', '.join(models) or 'なし'}")
        return 1
    print(f"OK  推論エンジン（{cfg.model}）")
    return 0


def _run(args) -> int:
    cfg = config.load(args.config)
    r = pipeline.run(cfg, dry_run=args.dry_run, limit=args.limit, log=lambda s: print(s, flush=True))
    return _print_report(cfg, r)


def _to_research(args) -> int:
    cfg = config.load(args.config)
    r = pipeline.to_research(cfg, args.images, args.field, log=lambda s: print(s, flush=True))
    return _print_report(cfg, r)


def _print_report(cfg: config.Config, r: pipeline.Report) -> int:
    print("\n--- 結果 ---")
    for label, n in r.counts.items():
        if n:
            print(f"{label}: {n} 枚")
    if not any(r.counts.values()):
        print("仕分けた画像はありません")
    if r.recovered:
        print(f"前回の中断から復旧: {r.recovered} 枚")
    if r.others:
        print(f"対象外のためインボックスに残したファイル: {len(r.others)} 件")
        for f in r.others:
            print(f"  {f.relative_to(cfg.inbox)}")
    if r.errors:
        print(f"エラー: {len(r.errors)} 件（移動前に失敗した画像は元の場所に残っています）")
        for e in r.errors:
            print(f"  {e}")
    if r.review_page:
        print(f"削除候補の確認ページ: {r.review_page}")
    if r.stopped:
        print(f"推論エンジンが使えないため中止しました: {r.stopped}", file=sys.stderr)
    return 1 if r.stopped or r.errors else 0


def _review(args) -> int:
    cfg = config.load(args.config)
    pipeline.prepare(cfg)
    ledger = Ledger(cfg.ledger)
    try:
        print(review.build(cfg, ledger, pipeline.IMAGE_EXT))
    finally:
        ledger.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
