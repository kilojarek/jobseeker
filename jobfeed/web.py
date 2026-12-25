"""Polite page reading: honest client name, robots.txt, pauses, no way around a refusal."""

from __future__ import annotations

import html
import re
import subprocess
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from html.parser import HTMLParser

USER_AGENT = "jobfeed/1.0 (personal job search; reads robots.txt)"
CHALLENGE = re.compile(r"just a moment|verify you are human|captcha-delivery|pardon our interruption", re.I)


class Refused(Exception):
    """The site did not give us the page."""


def robots_allow(robots: str, path: str) -> bool:
    """Apply the 'User-agent: *' rules, including * and $ wildcards. The longest match wins."""
    rules, agents, in_rules = [], [], False
    for line in robots.splitlines():
        key, _, value = line.split("#")[0].partition(":")
        key, value = key.strip().lower(), value.strip()
        if key == "user-agent":
            if in_rules:
                agents, in_rules = [], False
            agents.append(value)
        elif key in ("allow", "disallow"):
            in_rules = True
            if "*" in agents and value:
                rules.append((len(value), key == "allow", value))
    best = (0, True)
    for length, allow, value in rules:
        pattern = re.escape(value).replace(r"\*", ".*")
        if pattern.endswith(r"\$"):
            pattern = pattern[:-2] + "$"
        if re.match(pattern, path):
            best = max(best, (length, allow))
    return best[1]


class Reader:
    def __init__(self, pause: float = 3, tries: int = 3):
        self.pause, self.tries = pause, tries
        self._robots: dict[str, str] = {}

    def _open(self, url: str) -> str:
        url = urllib.parse.quote(url, safe="%/:=&?~#+!$,;'@()*[]")
        request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "text/html,*/*"})
        time.sleep(self.pause)
        with urllib.request.urlopen(request, timeout=40) as r:
            data = r.read(20_000_000)
            if data.startswith(b"%PDF"):
                return f"<pre>{html.escape(pdf_text(data))}</pre>"
            return data.decode(r.headers.get_content_charset() or "utf-8", "replace")

    def _check_robots(self, url: str) -> None:
        parts = urllib.parse.urlsplit(url)
        if parts.netloc not in self._robots:
            try:
                self._robots[parts.netloc] = self._open(f"{parts.scheme}://{parts.netloc}/robots.txt")
            except urllib.error.HTTPError as e:
                if e.code not in (404, 410):
                    raise Refused(f"robots.txt answered {e.code}") from None
                self._robots[parts.netloc] = ""
        path = parts.path + ("?" + parts.query if parts.query else "")
        if not robots_allow(self._robots[parts.netloc], path):
            raise Refused("robots.txt does not allow this page")

    def get(self, url: str) -> str:
        """Return the page, or raise Refused. Only passing faults are tried again, never a refusal."""
        for attempt in range(1, self.tries + 1):
            try:
                self._check_robots(url)
                page = self._open(url)
                if len(page_text(page)) < 3000 and CHALLENGE.search(page):
                    raise Refused("asked for a human check")
                return page
            except urllib.error.HTTPError as e:
                problem = f"answered {e.code}"
                if e.code < 500:
                    raise Refused(problem) from None
            except (OSError, TimeoutError) as e:
                problem = f"no answer ({type(e).__name__})"
            if attempt < self.tries:
                time.sleep(self.pause * 5 * attempt)
        raise Refused(problem)


def links(page: str, base: str) -> list[tuple[str, str]]:
    """Return (address, link text) for every link with text."""
    found = []
    for href, label in re.findall(r"<a\b[^>]*?\bhref=[\"']([^\"']+)[\"'][^>]*>(.*?)</a>", page, re.S | re.I):
        text = " ".join(html.unescape(re.sub(r"<[^>]+>", " ", label)).split())
        if text:
            found.append((urllib.parse.urljoin(base, html.unescape(href.strip())).split("#")[0], text))
    return found


def feed_links(page: str) -> list[tuple[str, str]]:
    """Return (address, title) for every item of an RSS feed."""
    try:
        items = ET.fromstring(page.strip()).iter("item")
    except ET.ParseError:
        raise Refused("the feed could not be read") from None
    return [(i.findtext("link", "").strip(), " ".join(html.unescape(i.findtext("title", "")).split())) for i in items]


def pdf_text(data: bytes) -> str:
    """Read a PDF with the pdftotext program."""
    try:
        run = subprocess.run(["pdftotext", "-", "-"], input=data, capture_output=True, timeout=60)
    except (OSError, subprocess.TimeoutExpired) as e:
        raise Refused(f"pdftotext did not run ({type(e).__name__})") from None
    return run.stdout.decode("utf-8", "replace")


class _Text(HTMLParser):
    NEVER_TEXT = {"script", "style", "noscript", "svg"}
    BLOCK = {"p", "div", "br", "li", "tr", "h1", "h2", "h3", "h4", "h5", "h6", "section", "article", "table", "dt", "dd"}

    def __init__(self, skip: set[str]) -> None:
        super().__init__(convert_charrefs=True)
        self.skip = skip
        self.out: list[str] = []
        self.skipping: list[str] = []

    def handle_starttag(self, tag, attrs):
        if tag in self.skip:
            self.skipping.append(tag)
        elif tag in self.BLOCK:
            self.out.append("\n")

    def handle_endtag(self, tag):
        if tag in self.skipping:
            while self.skipping.pop() != tag:
                pass
        elif tag in self.BLOCK:
            self.out.append("\n")

    def handle_data(self, data):
        if not self.skipping:
            self.out.append(data)


def _text(page: str, skip: set[str]) -> str:
    parser = _Text(skip)
    parser.feed(page)
    parser.close()
    lines = (" ".join(line.split()) for line in "".join(parser.out).splitlines())
    return "\n".join(line for line in lines if line)


def page_text(page: str) -> str:
    """The visible text without menus. If a broken menu tag swallows almost everything, the menus stay in."""
    text = _text(page, _Text.NEVER_TEXT | {"nav", "footer"})
    everything = _text(page, _Text.NEVER_TEXT)
    return everything if len(text) < 300 and len(everything) > 1000 else text
