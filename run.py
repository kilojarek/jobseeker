#!/usr/bin/env python3
"""Job feed. Usage: run.py due | collect | judge | build [--base-url URL]

Python 3.12+, no extra packages. Judging also needs the Claude Code command line tool.
"""

import argparse
import tomllib
from pathlib import Path

from jobfeed.collect import collect
from jobfeed.judge import judge
from jobfeed.site import build
from jobfeed.store import ROOT, Store
from jobfeed.web import Reader


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("step", choices=["due", "collect", "judge", "build"])
    parser.add_argument("--base-url", default="https://kilojarek.github.io/jobseeker/")
    args = parser.parse_args()
    config = tomllib.loads((ROOT / "config.toml").read_text("utf-8"))
    store = Store()
    reader = Reader(pause=config["limits"]["seconds_between_requests"])
    if args.step == "due":
        print(f"due={str(store.run_is_due()).lower()}")
        return
    if args.step == "build":
        build(config, store, Path(ROOT / "_site"), args.base_url)
        return
    {"collect": collect, "judge": judge}[args.step](config, store, reader)
    store.save()


if __name__ == "__main__":
    main()
