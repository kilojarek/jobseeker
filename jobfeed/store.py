"""The feed's memory: data/ads.json (what was seen and decided) and data/status.json (what is broken)."""

from __future__ import annotations

import datetime as dt
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def now() -> dt.datetime:
    return dt.datetime.now(dt.timezone.utc)


def _load(path: Path, default):
    return json.loads(path.read_text("utf-8")) if path.exists() else default


def _save(path: Path, value) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, indent=1, ensure_ascii=False, sort_keys=True) + "\n", "utf-8")


class Store:
    def __init__(self, folder: Path = ROOT / "data"):
        self.folder = folder
        self.ads: dict[str, dict] = _load(folder / "ads.json", {})
        self.status: dict[str, dict] = _load(folder / "status.json", {})

    def save(self) -> None:
        _save(self.folder / "ads.json", self.ads)
        _save(self.folder / "status.json", self.status)

    def works(self, name: str) -> None:
        self.status[name] = {"ok": True, "last_ok": now().date().isoformat()}

    def fails(self, name: str, problem: str) -> None:
        old = self.status.get(name, {})
        since = old.get("since") if old.get("ok") is False else None
        self.status[name] = {"ok": False, "problem": problem, "since": since or now().date().isoformat(),
                             "last_ok": old.get("last_ok")}

    def run_is_due(self) -> bool:
        """Has nothing been judged since the latest 1st or 15th? GitHub can drop a scheduled start, so it tries on three days."""
        today = now().date()
        start = today.replace(day=15 if today.day >= 15 else 1)
        return (self.status.get("Judging", {}).get("last_ok") or "") < start.isoformat()

    def forget_old(self, days: int) -> None:
        limit = (now() - dt.timedelta(days=days)).date().isoformat()
        self.ads = {k: a for k, a in self.ads.items() if a["seen"] >= limit}

    def next_number(self) -> int:
        return max((a.get("number", 0) for a in self.ads.values()), default=0) + 1
