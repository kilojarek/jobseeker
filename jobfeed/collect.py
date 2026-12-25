"""Collect the addresses and titles of new adverts from every source."""

from __future__ import annotations

import json
import re
import urllib.parse

from .store import Store, now
from .web import Reader, Refused, feed_links, links, page_text


def list_pages(source: dict):
    """Yield groups of page addresses. Within a group, reading stops at the first page with nothing new to it."""
    for page in source["pages"]:
        yield [page["url"].format(page=i, start_page=1 + i, start=1 + 25 * i) for i in range(page["max"])]
    for keyword in source.get("keywords", []):
        quoted = urllib.parse.quote_plus(keyword)
        yield [source["search_url"].format(keyword=quoted, page=i, start=1 + 25 * i) for i in range(source["search_max"])]


def warsaw_links(page: str, base: str) -> list[tuple[str, str]]:
    """The University of Warsaw lists every competition since 2019 as data; keep those open today."""
    today = now().date().isoformat()
    found = []
    try:
        for record in json.loads(page):
            offer = record["Metadata"]["JobOfferAnnouncement"]
            starts, ends = (offer["DataPoczatku"] or "")[:10], (offer["DataKonca"] or "")[:10]
            if starts <= today <= ends and str(offer["StatusId"]) != "-1":
                address = urllib.parse.urljoin(base, f"/api/document/{record['Id']}/datafile/pdf")
                found.append((address, f"University of Warsaw competition {offer['Identyfikator']}"))
    except (ValueError, KeyError, TypeError):
        raise Refused("the list has a new layout") from None
    return found


def read_list(source: dict, page: str, url: str) -> list[tuple[str, str]]:
    kind = source.get("format", "links")
    if kind == "rss":
        return feed_links(page)
    if kind == "warsaw":
        return warsaw_links(page, url)
    return links(page, url)


def read_source(source: dict, reader: Reader) -> dict[str, tuple[str, str]]:
    """Return {id: (address, title)} for all adverts listed now. Raises Refused if the source is broken."""
    found: dict[str, tuple[str, str]] = {}
    pattern = re.compile(source["link"])
    first_text = ""
    for group in list_pages(source):
        in_group: set[str] = set()
        for i, url in enumerate(dict.fromkeys(group)):
            try:
                page = reader.get(url)
            except Refused as e:
                if i and "404" in str(e):   # past the last page
                    break
                raise
            first_text = first_text or page_text(page)
            here = {}
            for link, title in read_list(source, page, url):
                match = pattern.search(link)
                if match:
                    here.setdefault(f"{source['name']}:{match.group(match.lastindex)}", (link, title[:200]))
            if not set(here) - in_group:
                break
            in_group |= set(here)
            for key, value in here.items():
                found.setdefault(key, value)
    if not found:
        expected = source.get("may_be_empty")
        if not (expected and expected.lower() in first_text.lower()):
            raise Refused("the page opened but no adverts were found on it")
    return found


def collect(config: dict, store: Store, reader: Reader) -> None:
    skip = re.compile(config["skip"]["title"], re.I)
    today = now().date().isoformat()
    for source in config["sources"]:
        try:
            found = read_source(source, reader)
        except Refused as e:
            store.fails(source["name"], str(e))
            print(f"{source['name']}: PROBLEM, {e}")
            continue
        store.works(source["name"])
        new = 0
        for key, (link, title) in found.items():
            if key in store.ads:
                store.ads[key]["listed"] = today
                continue
            skipped = bool(skip.search(title.replace("_", " ")))
            store.ads[key] = {"url": link, "title": title, "source": source["name"], "seen": today, "listed": today,
                              "state": "skipped" if skipped else "new"}
            new += not skipped
        print(f"{source['name']}: {len(found)} listed, {new} new to judge")
    store.forget_old(config["limits"]["days_to_keep_ids"])
