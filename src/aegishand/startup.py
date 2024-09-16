"""Command-line parsing and the desktop-control permission prompt."""

from __future__ import annotations

import argparse
import sys
from collections.abc import Sequence
from typing import TextIO

from aegishand import __version__

PERMISSION_PHRASE = "ENABLE AEGISHAND CONTROL"


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python main.py",
        description="AegisHand AI: webcam hand-gesture control with explicit permission and safety checks.",
    )

    run_mode = parser.add_mutually_exclusive_group()
    run_mode.add_argument("--camera", action="store_true", help="Show the raw webcam preview.")
    run_mode.add_argument("--hands", action="store_true", help="Show hand tracking and the HUD. No desktop control.")
    run_mode.add_argument(
        "--cursor",
        action="store_true",
        help="Run the gesture runtime in preview mode. Add --control to allow real desktop actions.",
    )
    run_mode.add_argument(
        "--replay",
        metavar="FILE",
        help="Run a landmark recording through the gesture rules and report what would have happened.",
    )

    parser.add_argument(
        "--control",
        action="store_true",
        help="With --cursor: allow real desktop control after typing the permission phrase.",
    )
    parser.add_argument(
        "--record",
        metavar="FILE",
        help="With --hands or --cursor: save hand landmarks and keys (never images) to FILE.",
    )
    parser.add_argument("--profile", default=None, help="Gesture profile from config/gestures.yaml.")
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")

    return parser


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.control and not args.cursor:
        parser.error("--control only works together with --cursor.")

    if args.record and not (args.hands or args.cursor):
        parser.error("--record only works together with --hands or --cursor.")

    return args


def ask_for_permission(stream: TextIO | None = None) -> bool:
    """Read one line and return True only for the exact permission phrase."""
    source = stream if stream is not None else sys.stdin

    try:
        line = source.readline()
    except (EOFError, KeyboardInterrupt):
        return False

    return line.strip() == PERMISSION_PHRASE
