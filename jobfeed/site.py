"""Build the public page: UK and Poland tabs, near misses, and one RSS feed per country."""

from __future__ import annotations

import datetime as dt
import html
from email.utils import format_datetime
from pathlib import Path

from .store import Store, now

TABS = {"UK": ("uk", "UK"), "PL": ("poland", "Poland")}
APPEAL = {"pay": "clearly better pay", "prestige": "more prestige", "fit": "very close fit"}

CSS = """
:root{--bg:#fbfaf7;--fg:#1d1d1b;--muted:#63625d;--line:#dedbd1;--accent:#1f5f8b;--warn:#8a4b00;--warnbg:#fff3df}
@media (prefers-color-scheme:dark){:root{--bg:#141413;--fg:#ecebe6;--muted:#a3a199;--line:#33322e;--accent:#7cb7e0;--warn:#f0c283;--warnbg:#2d2212}}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--fg);font:16px/1.55 system-ui,-apple-system,sans-serif}
header,main,footer{max-width:46rem;margin:0 auto;padding:0 16px}
header{padding-top:2rem}
h1{margin:0;font-size:1.6rem}
a{color:var(--accent)}
.muted,footer{color:var(--muted);font-size:.875rem}
nav{display:flex;flex-wrap:wrap;gap:.25rem 1.25rem;margin-top:1.25rem;border-bottom:1px solid var(--line)}
nav a{padding:.5rem 0;text-decoration:none;color:var(--muted);border-bottom:3px solid transparent;margin-bottom:-1px}
nav a[aria-current]{color:var(--fg);font-weight:600;border-color:var(--accent)}
nav .rss{margin-left:auto}
.warning{background:var(--warnbg);color:var(--warn);border-radius:6px;padding:.75rem 1rem;margin:1rem 0}
.warning p{margin:0}
article{padding:1.25rem 0;border-bottom:1px solid var(--line)}
article h3{margin:0;font-size:1.1rem;line-height:1.35}
article p{margin:.35rem 0 0}
.flag{font-weight:600;color:var(--warn)}
h2{font-size:1.1rem;margin:1.75rem 0 0}
footer{padding:2rem 16px}
"""


def esc(text) -> str:
    return html.escape(str(text or ""), quote=True)


def is_open(ad: dict) -> bool:
    """Open until the closing date. With no date, open while the site still lists it (runs are two weeks apart)."""
    today = now().date()
    if ad["closes"]:
        return ad["closes"] >= today.isoformat()
    return ad["listed"] >= (today - dt.timedelta(days=17)).isoformat()


def pick(store: Store, state: str, tab: str) -> list[dict]:
    """Open adverts: permanent first, then by strength, then by closing date."""
    ads = [a for a in store.ads.values() if a["state"] == state and tab in a["tabs"] and is_open(a)]
    return sorted(ads, key=lambda a: (a["contract"] != "permanent", -a["strength"], a["closes"] or "9999", a["number"]))


def problems(store: Store) -> list[tuple[str, str, str]]:
    """Return (name, sentence, date it started) for everything that is broken."""
    found = []
    for name, s in sorted(store.status.items()):
        if not s["ok"]:
            what = "New adverts are not being judged" if name == "Judging" else f"{name} could not be read"
            found.append((name, f"{what} since {nice_date(s['since'])}: {s['problem']}.", s["since"]))
    return found


def nice_date(iso: str) -> str:
    d = dt.date.fromisoformat(iso)
    return f"{d.day} {d:%B %Y}"


def contract(ad: dict) -> str:
    if ad["contract"] == "fixed-term":
        return f"Fixed-term{': ' + ad['contract_length'] if ad['contract_length'] else ''}"
    return "Permanent" if ad["contract"] == "permanent" else "Contract type not stated"


def facts(ad: dict) -> list[str]:
    return [f"Closes {nice_date(ad['closes'])}" if ad["closes"] else "No closing date given",
            ad["pay"] or "Pay not stated"]


def article(ad: dict) -> str:
    flag = ' class="flag"' if ad["contract"] != "permanent" else ""
    appeal = f" Stands out for: {APPEAL[ad['appeal']]}." if ad["appeal"] and ad["state"] == "hit" else ""
    missed = f'<p><strong>Missed on:</strong> {esc(ad["near_miss"])}</p>' if ad["state"] == "near" else ""
    return f"""<article id="job-{ad['number']}">
<h3>{ad['number']}. <a href="{esc(ad['url'])}">{esc(ad['title'])}</a></h3>
<p>{esc(' · '.join(x for x in (ad['employer'], ad['place']) if x))}</p>
<p><span{flag}>{esc(contract(ad))}</span> · {esc(' · '.join(facts(ad)))}</p>
<p>{esc(ad['reason'])}{esc(appeal)}</p>{missed}
<p class="muted">Found on {esc(ad['source'])}, added {nice_date(ad['added'][:10])}</p>
</article>"""


def page(site: dict, store: Store, current: str, body: str, feed: str = "") -> str:
    tabs = [("uk", "./", "UK"), ("poland", "poland.html", "Poland"), ("near", "near-misses.html", "Near misses")]
    nav = "".join(f'<a href="{href}"{" aria-current=\"page\"" if key == current else ""}>{label}</a>' for key, href, label in tabs)
    if feed:
        nav += f'<a class="rss" href="{feed}">RSS feed</a>'
    warning = "".join(f"<p>{esc(text)}</p>" for _, text, _ in problems(store))
    warning = f'<div class="warning" role="status">{warning}</div>' if warning else ""
    alternate = f'<link rel="alternate" type="application/rss+xml" title="{esc(site["title"])}" href="{feed}">' if feed else ""
    label = dict((k, name) for k, _, name in tabs)[current]
    stamp = now()
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="robots" content="noindex">
<title>{esc(site['title'])}: {label}</title>
<style>{CSS.strip()}</style>{alternate}
</head><body>
<header><h1>{esc(site['title'])}</h1><p class="muted">{esc(site['description'])}</p>
<nav>{nav}</nav></header>
<main>{warning}
{body}</main>
<footer>Updated {stamp.day} {stamp:%B %Y, %H:%M} UTC. Judged by Claude, so check the advert before relying on any detail.</footer>
</body></html>
"""


def rss(site: dict, store: Store, tab: str, base: str) -> str:
    slug, name = TABS[tab]
    page_url = base + ("" if slug == "uk" else f"{slug}.html")
    items = []
    for name_, text, since in problems(store):
        items.append((f"warning-{name_}-{since}", f"Warning: {text}", page_url, since + "T06:00:00+00:00", text))
    hits = [a for a in store.ads.values() if a["state"] == "hit" and tab in a["tabs"]]
    for ad in sorted(hits, key=lambda a: a["added"], reverse=True)[:50]:
        lines = [" · ".join(x for x in (ad["employer"], ad["place"]) if x), " · ".join([contract(ad), *facts(ad)]), ad["reason"]]
        items.append((f"job-{ad['number']}", f"{ad['number']}. {ad['title']}", ad["url"], ad["added"],
                      "".join(f"<p>{esc(line)}</p>" for line in lines)))
    entries = "\n".join(f"""<item><title>{esc(title)}</title><link>{esc(link)}</link>
<guid isPermaLink="false">{esc(guid)}</guid><pubDate>{format_datetime(dt.datetime.fromisoformat(when))}</pubDate>
<description>{esc(text)}</description></item>""" for guid, title, link, when, text in items)
    return f"""<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0" xmlns:atom="http://www.w3.org/2005/Atom"><channel>
<title>{esc(site['title'])}: {name}</title><link>{esc(page_url)}</link>
<atom:link href="{esc(base)}{slug}.xml" rel="self" type="application/rss+xml"/>
<description>{esc(site['description'])}</description>
<lastBuildDate>{format_datetime(now())}</lastBuildDate>
{entries}
</channel></rss>
"""


def build(config: dict, store: Store, out: Path, base_url: str) -> None:
    site, base = config["site"], base_url.rstrip("/") + "/"
    out.mkdir(parents=True, exist_ok=True)
    near = ""
    for tab, (slug, name) in TABS.items():
        hits = "\n".join(article(a) for a in pick(store, "hit", tab)) or "<p>No matching jobs are open right now.</p>"
        (out / ("index.html" if slug == "uk" else f"{slug}.html")).write_text(page(site, store, slug, hits, f"{slug}.xml"), "utf-8")
        (out / f"{slug}.xml").write_text(rss(site, store, tab, base), "utf-8")
        near += f"<h2>{name}</h2>\n" + ("\n".join(article(a) for a in pick(store, "near", tab)) or "<p>None at the moment.</p>")
    intro = '<p class="muted">These adverts failed on one point only.</p>'
    (out / "near-misses.html").write_text(page(site, store, "near", intro + near), "utf-8")
