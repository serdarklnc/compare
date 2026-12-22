from __future__ import annotations

import argparse
import sys

from compare.comparator import (
    CompareError,
    compare_local_files,
    compare_local_with_github,
)
from compare.gui import launch_gui


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="compare",
        description="İki Python (.py) dosyasını (Lokal ↔ GitHub veya Lokal ↔ Lokal) karşılaştırır.",
    )
    parser.add_argument(
        "local_file",
        nargs="?",
        default="",
        help="Lokal Python dosya yolu (opsiyonel; verilirse arayüze doldurulur).",
    )
    parser.add_argument(
        "target",
        nargs="?",
        default="",
        help="GitHub dosya URL'si veya --local modunda ikinci lokal dosya yolu.",
    )
    parser.add_argument(
        "--local",
        action="store_true",
        help="GitHub yerine iki lokal dosyayı karşılaştırma modunda aç.",
    )
    parser.add_argument(
        "--cli",
        action="store_true",
        help="Tkinter arayüzü yerine komut satırında unified diff yazdır.",
    )
    parser.add_argument(
        "--ignore-whitespace",
        action="store_true",
        help="Satır başı ve sonundaki boşluk farklarını yok say.",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)

    if args.cli:
        if not args.local_file or not args.target:
            parser.error("--cli kullanımı için local_file ve target parametreleri gereklidir.")
        try:
            if args.local:
                result = compare_local_files(
                    args.local_file,
                    args.target,
                    ignore_whitespace=args.ignore_whitespace,
                )
            else:
                result = compare_local_with_github(
                    args.local_file,
                    args.target,
                    ignore_whitespace=args.ignore_whitespace,
                )
        except CompareError as exc:
            print(f"Hata: {exc}", file=sys.stderr)
            return 1

        if result.is_identical:
            print("Sonuç: İki dosya içerik olarak BİREBİR AYNI.")
            return 0

        print("Sonuç: Dosyalar FARKLI. Değişiklikler aşağıdadır:\n")
        for line in result.unified_diff:
            print(line)
        return 0

    mode = "local" if args.local else "github"
    launch_gui(
        initial_local=args.local_file,
        initial_remote=args.target,
        initial_mode=mode,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
