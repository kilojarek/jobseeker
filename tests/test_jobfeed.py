import datetime as dt
import json
import os
import tempfile
import tomllib
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path
from unittest import mock

from jobfeed import judge as judging
from jobfeed.collect import collect
from jobfeed.site import build, pick
from jobfeed.store import ROOT, Store, now
from jobfeed.web import Refused, links, page_text, robots_allow

CONFIG = tomllib.loads((ROOT / "config.toml").read_text("utf-8"))
LATER = (now().date() + dt.timedelta(days=20)).isoformat()
CRITERIA = "Secret wish: lead evaluation work in a large northern university with a permanent contract."


class FakeReader:
    def __init__(self, pages):
        self.pages, self.asked = pages, []

    def get(self, url):
        self.asked.append(url)
        for part, page in self.pages.items():
            if part in url:
                if isinstance(page, Exception):
                    raise page
                return page
        return "<p>Nothing to see here.</p>" * 20


def answer(number, **changes):
    return {"number": number, "verdict": "hit", "tabs": ["UK"], "title": "Head of Evaluation", "employer": "Uni",
            "place": "Leeds", "closes": LATER, "contract": "permanent", "contract_length": "", "pay": "£70,000",
            "strength": 4, "appeal": "pay", "reason": "Leads evaluation across the university.", "near_miss": "", "why_not": "", **changes}


def ad(key, state="to read", source="TASO"):
    today = now().date().isoformat()
    return {"url": f"https://x.org/{key}", "title": key, "source": source, "seen": today, "listed": today, "state": state}


class Tests(unittest.TestCase):
    def setUp(self):
        self.folder = Path(tempfile.mkdtemp())
        self.store = Store(self.folder)
        env = mock.patch.dict(os.environ, {"JOB_CRITERIA": CRITERIA, "CLAUDE_CODE_OAUTH_TOKEN": "x"})
        env.start()
        self.addCleanup(env.stop)

    def judge(self, answers, pages=None, titles=()):
        def ask(system, message, schema, model):
            return {"read": list(titles)} if schema is judging.TRIAGE_SCHEMA else {"adverts": answers}
        judging.judge(CONFIG, self.store, FakeReader(pages or {}), ask)

    def test_robots(self):
        rules = "User-agent: Bad\nDisallow: /\n\nUser-agent: *\nDisallow: /search/*sort\nDisallow: /p$\n"
        self.assertFalse(robots_allow(rules, "/search/?a&sort=1"))
        self.assertFalse(robots_allow(rules, "/p"))
        self.assertTrue(robots_allow(rules, "/pq"))

    def test_reading_pages(self):
        page = '<nav>Menu</nav><script>x</script><div>One<br>Two</div><a class="b" href="/job/ABC123/x"><b>Dean</b></a>'
        self.assertEqual(page_text(page), "One\nTwo\nDean")
        self.assertEqual(links(page, "https://www.jobs.ac.uk/s"), [("https://www.jobs.ac.uk/job/ABC123/x", "Dean")])

    def test_unclosed_menu_does_not_hide_the_advert(self):
        self.assertIn("Teaching post", page_text("<nav>Menu<p>" + "Teaching post. " * 100 + "</p>"))
        self.assertNotIn("Menu", page_text("<nav>Menu</nav><p>" + "Teaching post. " * 50 + "</p>"))

    def test_collecting(self):
        reader = FakeReader({
            "jobs.ac.uk": '<a href="/job/ABC123/x">Associate Dean</a><a href="/job/ABC124/y">PhD Studentship</a>',
            "nauka.gov.pl": '<a href="/oferta/adiunkt-1/">Adiunkt</a>',
            "ibe.edu.pl": Refused("answered 403"),
            "taso.org.uk": "<h1>Careers and opportunities</h1>",
        })
        collect(CONFIG, self.store, reader)
        states = {k: a["state"] for k, a in self.store.ads.items()}
        self.assertEqual(states, {"jobs.ac.uk:ABC123": "new", "jobs.ac.uk:ABC124": "skipped",
                                  "Polish ministry database:adiunkt-1": "new"})
        self.assertFalse(self.store.status["IBE Warsaw"]["ok"])
        self.assertFalse(self.store.status["EvolDir"]["ok"])  # opened, but no adverts on it
        self.assertTrue(self.store.status["TASO"]["ok"])      # no vacancies is normal there
        self.store.ads["jobs.ac.uk:ABC123"]["state"] = "no"
        collect(CONFIG, self.store, reader)
        self.assertEqual(self.store.ads["jobs.ac.uk:ABC123"]["state"], "no")

    def test_job_feed_and_warsaw_list(self):
        def offer(number, ends, status="1"):
            return {"Id": number, "Metadata": {"JobOfferAnnouncement": {
                "Identyfikator": f"{number}/26", "DataPoczatku": "2020-01-01T00:00:00+02:00", "DataKonca": ends, "StatusId": status}}}
        item = "<item><title>{}</title><link>{}</link></item>"
        reader = FakeReader({
            "united-kingdom/feed/?paged=1": "<rss><channel>" + item.format("Lecturer &amp;amp; Lead", "https://jobrxiv.org/job/lecturer-1/")
                                            + item.format("Analyst", "https://jobrxiv.org/?post_type=job_listing&amp;p=77") + "</channel></rss>",
            "united-kingdom/feed/?paged=2": Refused("answered 404"),
            "poland/feed": "<rss><channel></channel></rss>",
            "uw.edu.pl": json.dumps([offer(5, LATER + "T23:59:59+01:00"), offer(6, "2020-02-01T23:59:59+01:00"),
                                     offer(7, None), offer(8, LATER, "-1")]),
        })
        collect(CONFIG, self.store, reader)
        found = {k: (a["url"], a["title"]) for k, a in self.store.ads.items()}
        self.assertEqual(found, {
            "jobRxiv:lecturer-1": ("https://jobrxiv.org/job/lecturer-1/", "Lecturer & Lead"),
            "jobRxiv:77": ("https://jobrxiv.org/?post_type=job_listing&p=77", "Analyst"),
            "University of Warsaw:5": ("https://konkursydlanauczycieli.uw.edu.pl/api/document/5/datafile/pdf",
                                       "University of Warsaw competition 5/26")})
        self.assertTrue(self.store.status["jobRxiv"]["ok"] and self.store.status["University of Warsaw"]["ok"])
        collect(CONFIG, self.store, FakeReader({"uw.edu.pl": "[{}]", "jobrxiv.org": "<html>"}))
        self.assertFalse(self.store.status["jobRxiv"]["ok"] or self.store.status["University of Warsaw"]["ok"])

    def test_missing_advert_text_is_not_judged(self):
        self.store.ads = {"a": ad("a")}
        for state in ("to read", "to read", "unreadable"):
            self.judge([answer(0)], {"/a": "<p>Menu</p>"})
            self.assertEqual(self.store.ads["a"]["state"], state)

    def test_a_missed_start_is_made_up(self):
        for today, last, due in (("2027-01-01", "2026-12-25", True), ("2027-01-02", "2027-01-01", False),
                                 ("2027-01-03", "2026-12-25", True), ("2027-01-15", "2027-01-03", True),
                                 ("2027-01-17", "2027-01-15", False), ("2027-01-16", None, True)):
            self.store.status = {"Judging": {"ok": bool(last), "last_ok": last}}
            with mock.patch("jobfeed.store.now", return_value=dt.datetime.fromisoformat(today + "T05:30:00+00:00")):
                self.assertEqual(self.store.run_is_due(), due, (today, last))

    def test_judging(self):
        self.store.ads = {"a": ad("a"), "b": ad("b"), "c": ad("c"), "d": ad("d", "new"), "e": ad("e", "new"), "f": ad("f")}
        self.judge([answer(0), answer(1, verdict="near", title="B", near_miss="two-year contract"),
                    answer(2, closes="2020-01-01", title="C"), answer(3, title="D", verdict="no"), answer(4)], titles=[0])
        states = {k: a["state"] for k, a in self.store.ads.items()}
        self.assertEqual(states, {"a": "hit", "b": "near", "c": "no", "d": "no", "e": "no", "f": "repeat"})
        self.assertEqual((self.store.ads["a"]["number"], self.store.ads["b"]["number"]), (1, 2))

    def test_rejections_carry_a_reason(self):
        self.store.ads = {"a": ad("a"), "b": ad("b"), "c": ad("c"), "d": ad("d", "new"), "e": ad("e")}
        self.judge([answer(0, verdict="no", why_not="Two-year contract"), answer(1, verdict="no", why_not="Too far for you"),
                    answer(2, closes="2020-01-01")], {"/e": "<p>Ważne do: 18.01.2024</p>"})
        self.assertEqual({k: a["why_not"] for k, a in self.store.ads.items()}, {
            "a": "Two-year contract", "b": "Not a match.", "c": "The closing date has passed.",
            "d": "Rejected on its title; the advert was not opened.", "e": "The closing date has passed."})
        self.assertFalse(any("reason" in a for a in self.store.ads.values()))

    def test_judging_again_keeps_the_number(self):
        self.store.ads = {"a": ad("a"), "b": ad("b")}
        self.judge([answer(0, verdict="near", near_miss="two-year contract"), answer(1, title="B")])
        self.store.ads["a"]["state"] = "to read"
        self.judge([answer(0)])
        self.assertEqual((self.store.ads["a"]["state"], self.store.ads["a"]["number"]), ("hit", 1))

    def test_private_text_stays_private(self):
        self.store.ads = {"a": ad("a"), "b": ad("b")}
        self.judge([answer(0, reason="Lead evaluation work in a large northern university, as wanted."),
                    answer(1, title="B", reason="Your R skills fit.")])
        self.assertEqual({a["reason"] for a in self.store.ads.values()}, {"Fits the search."})

    def test_expired_polish_advert_is_not_sent(self):
        self.store.ads = {"a": ad("a")}
        self.judge([answer(0)], {"/a": "<p>Ważne do: 18.01.2024</p>"})
        self.assertEqual(self.store.ads["a"]["state"], "no")

    def test_failures_are_reported_and_nothing_is_lost(self):
        self.store.ads = {"a": ad("a")}
        with mock.patch.object(judging, "_judge", side_effect=judging.JudgeError("Claude could not sign in")):
            judging.judge(CONFIG, self.store, FakeReader({}))
        self.assertEqual(self.store.ads["a"]["state"], "to read")
        build(CONFIG, self.store, self.folder / "s", "https://k.github.io/j")
        for name in ("index.html", "poland.html", "near-misses.html", "uk.xml", "poland.xml"):
            self.assertIn("New adverts are not being judged since", (self.folder / "s" / name).read_text("utf-8"))

    def test_page(self):
        self.store.ads = {k: ad(k) for k in "abcd"}
        self.judge([answer(0, contract="fixed-term", contract_length="3 years", title="<b>A</b> & co", strength=5),
                    answer(1, title="B", tabs=["UK", "PL"]), answer(2, verdict="near", title="C", near_miss="fixed-term for two years"),
                    answer(3, title="D", closes="")])
        self.assertEqual([a["title"] for a in pick(self.store, "hit", "UK")], ["B", "D", "<b>A</b> & co"])
        self.store.ads["d"]["listed"] = "2020-01-01"  # gone from the site, no closing date
        self.assertNotIn("D", [a["title"] for a in pick(self.store, "hit", "UK")])
        self.store.save()
        build(CONFIG, Store(self.folder), self.folder / "s", "https://k.github.io/j")
        uk = (self.folder / "s/index.html").read_text("utf-8")
        self.assertIn("&lt;b&gt;A&lt;/b&gt; &amp; co", uk)
        self.assertIn("Fixed-term: 3 years", uk)
        self.assertNotIn(">C<", uk)
        self.assertIn("fixed-term for two years", (self.folder / "s/near-misses.html").read_text("utf-8"))
        self.assertEqual(len(ET.parse(self.folder / "s/poland.xml").findall(".//item")), 1)
        self.assertEqual(len(ET.parse(self.folder / "s/uk.xml").findall(".//item")), 3)


if __name__ == "__main__":
    unittest.main()
