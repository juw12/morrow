"""The morning message: five stories, the day's podcast episodes and the prices, under one name."""
import datetime as dt
import unittest
from email.utils import format_datetime

import social_channel as channel
import social_feed as feed
import social_post as post_module
from helpers import FakeResponse, edition_from, story

ITUNES = "http://www.itunes.com/dtds/podcast-1.0.dtd"


def item(title: str, published: dt.datetime, slug: str, duration: str = "00:11:04") -> str:
    return (f"<item><title>{title}</title><link>{feed.PODCAST_URL}episodes/{slug}.html</link>"
            f"<pubDate>{format_datetime(published)}</pubDate><itunes:duration>{duration}</itunes:duration></item>")


def podcast(*items: str) -> bytes:
    return (f'<?xml version="1.0" encoding="utf-8"?><rss xmlns:itunes="{ITUNES}"><channel>'
            + "".join(items) + "</channel></rss>").encode()


def wib(day: int, hour: int, minute: int = 0) -> dt.datetime:
    return dt.datetime(2026, 11, day, hour, minute, tzinfo=feed.WIB)


FEED = podcast(
    item("The Setup: AMD &amp; Apple &lt;pull&gt; back", wib(14, 7, 15), "setup", "601"),
    item("First Tick: A story, plus another", wib(14, 6, 41), "tick"),
    item("First Tick: Yesterday", wib(13, 6, 41), "old"),
)


class PodcastHttp:
    def __init__(self, answer):
        self.answer = answer

    def get(self, url, **_kwargs):
        if isinstance(self.answer, Exception):
            raise self.answer
        return self.answer


class EpisodeTest(unittest.TestCase):
    def test_only_the_days_episodes_come_back_in_the_order_they_came_out(self):
        episodes = feed.parse_episodes(FEED, "2026-11-14")
        self.assertEqual([(e["title"].split(":")[0], e["minutes"]) for e in episodes], [("First Tick", 11), ("The Setup", 10)])

    def test_the_day_is_jakartas_day(self):
        late = dt.datetime(2026, 11, 13, 23, 45, tzinfo=dt.timezone.utc)  # 06:45 on the 14th in Jakarta
        self.assertEqual(len(feed.parse_episodes(podcast(item("First Tick: x", late, "x")), "2026-11-14")), 1)

    def test_a_podcast_that_cannot_be_read_never_stops_the_message(self):
        broken = FakeResponse(200)
        broken.content = b"<rss><chan"
        for answer in (ConnectionError("no route"), FakeResponse(503), broken):
            episodes, line = post_module.todays_episodes(PodcastHttp(answer), "2026-11-14")
            self.assertEqual(episodes, [])
            self.assertTrue(line.startswith("podcast: "))


class MorningMessageTest(unittest.TestCase):
    def setUp(self):
        sections = ("ai", "ai", "space", "robotics", "technology", "markets_news", "big_tech")
        self.edition = edition_from([story(n, section, 9 - n) for n, section in enumerate(sections, 1)])
        self.stories = feed.pick_digest(self.edition["stories"])

    def test_five_stories_the_episodes_the_prices_and_the_full_list(self):
        text = feed.morning_message(self.stories, self.edition, feed.parse_episodes(FEED, "2026-11-14"))
        self.assertEqual(sorted(feed.edition_numbers(text).values()), [1, 2, 3, 4, 5])
        self.assertIn("The top 5 of 7 stories", text)
        self.assertIn(">First Tick</a> · 11 min\nA story, plus another", text)
        self.assertIn("AMD &amp; Apple &lt;pull&gt; back", text)
        self.assertLess(text.index("TODAY'S PODCAST"), text.index("INDEXES"))
        self.assertIn("All 7 stories", text)

    def test_without_an_episode_there_is_no_podcast_heading(self):
        self.assertNotIn("PODCAST", feed.morning_message(self.stories, self.edition))

    def test_a_crowded_day_drops_prices_before_stories(self):
        full = feed.morning_message(self.stories, self.edition)
        stocks = [{"ticker": f"T{n:03}", "price": "1,000.00", "pct": 1.0, "dir": "up", "currency": "USD"} for n in range(300)]
        crowded = feed.morning_message(self.stories, {**self.edition, "stocks": stocks})
        self.assertLessEqual(feed.visible_length(crowded), feed.EDITION_LIMIT)
        self.assertEqual(feed.edition_numbers(crowded), feed.edition_numbers(full))
        self.assertIn("Not financial advice.", crowded)


class OneNameTest(unittest.TestCase):
    def test_no_reader_text_carries_a_bare_ampersand_or_the_old_name(self):
        edition = edition_from([story(n) for n in range(1, 5)])
        for text in [*feed.bot_replies(edition).values(), channel.welcome("bot")[0]]:
            self.assertNotIn("Bits & Tickers", text)
            self.assertNotIn("Morrow Brief", text)


if __name__ == "__main__":
    unittest.main()
