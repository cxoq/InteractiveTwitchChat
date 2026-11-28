#!/usr/bin/env python3
"""Start InteractiveTwitchChat.

    python run.py                     # go live with config.yaml + rules.py
    python run.py --simulate 1000     # fake chat, no Twitch needed
    python run.py --validate          # only check the config
"""

from __future__ import annotations

import argparse
import asyncio
import sys
from pathlib import Path

from itc.bot import InteractiveBot
from itc.config import Config, ConfigError, detect_config
from itc.logging_setup import setup_logging
from itc.simulate import ChatSimulator


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="run.py",
        description="Interactive Twitch chat bot with OBS + overlay support.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=(
            "Examples:\n"
            "  python run.py\n"
            "  python run.py --simulate 1000 --speed 0   (fast, no credentials)\n"
            "  python run.py --no-obs --open-overlay\n"
        ),
    )
    parser.add_argument("--config", default=None,
                        help="Path to config.yaml (default: ./config.yaml)")
    parser.add_argument("--rules", default="rules.py",
                        help="Path to the user rules file (default: rules.py)")
    parser.add_argument("--simulate", nargs="?", const=1000, type=int,
                        default=None, metavar="MESSAGES",
                        help="Simulate N fake chat messages instead of going live "
                             "(default 1000)")
    parser.add_argument("--speed", type=float, default=0.02, metavar="SECONDS",
                        help="Delay between simulated messages (default 0.02)")
    parser.add_argument("--keep-alive", action="store_true",
                        help="With --simulate, keep running after the messages end")
    parser.add_argument("--no-obs", action="store_true", help="Disable OBS")
    parser.add_argument("--no-overlay", action="store_true",
                        help="Disable the overlay HTTP server")
    parser.add_argument("--open-overlay", action="store_true",
                        help="Open the overlay in your default browser")
    parser.add_argument("--validate", action="store_true",
                        help="Validate config.yaml and exit")
    parser.add_argument("--log-level", default=None,
                        choices=["DEBUG", "INFO", "WARNING", "ERROR"],
                        help="Override the configured log level")
    parser.add_argument("--studio", action="store_true",
                        help="Open the visual block editor instead of running "
                             "rules.py")
    return parser


async def main_async(args: argparse.Namespace) -> int:
    config_path = args.config or detect_config()
    if Path(config_path).name == "config.example.yaml":
        print(
            "No config.yaml found — using config.example.yaml.\n"
            "Copy it to config.yaml and fill in your credentials before going live.",
            file=sys.stderr,
        )
    try:
        config = Config.load(config_path)
    except ConfigError as exc:
        print(f"Configuration error:\n{exc}", file=sys.stderr)
        return 2

    if args.no_obs:
        config.obs.enabled = False
    if args.no_overlay:
        config.overlay.enabled = False
    if args.open_overlay:
        config.overlay.open_browser = True
    if args.simulate is not None:
        # Never moderate real users while simulating.
        config.dry_run = True

    setup_logging(config.logging, args.log_level)

    if args.validate:
        try:
            if args.simulate is None:
                config.twitch.validate()
        except ConfigError as exc:
            print(f"Configuration error:\n{exc}", file=sys.stderr)
            return 2
        print("Config loaded successfully.")
        print(f"  config file : {Path(config_path).resolve()}")
        print(f"  channel     : #{config.channel or '(not set)'}")
        print(f"  bot account : {config.twitch.bot_username or '(not set)'}")
        print(f"  OBS         : {'enabled' if config.obs.enabled else 'disabled'} "
              f"({config.obs.url})")
        print(f"  overlay     : {'enabled' if config.overlay.enabled else 'disabled'} "
              f"({config.overlay.base_url})")
        print(f"  media dir   : {config.media_dir}")
        print(f"  dry run     : {config.dry_run}")
        return 0

    if args.simulate is None:
        try:
            config.twitch.validate()
        except ConfigError as exc:
            print(f"Configuration error:\n{exc}", file=sys.stderr)
            return 2

    bot = InteractiveBot(config)
    try:
        await bot.load_rules(args.rules)
    except Exception as exc:
        print(f"Could not load rules file {args.rules!r}: {exc}", file=sys.stderr)
        return 2

    simulator = None
    if args.simulate is not None:
        simulator = ChatSimulator(
            bot,
            count=args.simulate,
            delay=args.speed,
            keep_alive=args.keep_alive,
        )

    try:
        await bot.run(simulator)
    except KeyboardInterrupt:
        await bot.stop()
    return 0


def main() -> None:
    args = build_parser().parse_args()
    if args.studio:
        from itc.studio.app import main as studio_main

        raise SystemExit(studio_main())
    try:
        raise SystemExit(asyncio.run(main_async(args)))
    except KeyboardInterrupt:
        print("\nStopped.")


if __name__ == "__main__":
    main()
