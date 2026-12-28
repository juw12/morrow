"""Bits & Tickers, the morning message (Morrow Brief until 28 Dec 2026): turn the published edition (index.html) into social posts.

Pure functions only: parse the page, pick the stories, write the text for each platform and the
Telegram bot's replies. No network, no files. `social_post.py` schedules and delivers the result.
"""
from __future__ import annotations

import datetime as dt
import hashlib
import html as htmllib
import re
import unicodedata
import urllib.parse
import xml.etree.ElementTree as ElementTree
from email.utils import parsedate_to_datetime

from bs4 import BeautifulSoup

# One name for the podcast and the morning message since 28 Dec 2026. It holds an "&": esc() it in Telegram HTML.
BRAND = "Bits & Tickers"
OLD_BRANDS = ("Morrow Brief",)  # what a pinned welcome post may still start with
SITE_URL = "https://juw12.github.io/morrow/"
SITE_SHORT = "juw12.github.io/morrow"
REPO_URL = "https://github.com/juw12/morrow"
CHANNEL_URL = "https://t.me/morrowbrief"
CHANNEL_SHORT = "t.me/morrowbrief"
PODCAST_URL = "https://juw12.github.io/bits-and-tickers/"
PODCAST_SHORT = "juw12.github.io/bits-and-tickers"
PODCAST_FEED = PODCAST_URL + "feed.xml"
MAX_EPISODES = 2  # the news episode and, after a US trading day, The Setup
EPISODE_TITLE = 140
# Cards, state and the bot's feed live on their own branch, so the generator's pushes to main never collide.
DATA_BRANCH = "social-data"
DATA_URL = f"https://raw.githubusercontent.com/juw12/morrow/{DATA_BRANCH}/"
DIGEST_SIZE = 5
# A headline longer than this is cut at a word; a summary shorter than MIN_DEK is dropped, not shown as a stub.
MAX_TITLE = 300
MIN_DEK = 40
DIGEST_DEK = 240  # the longest summary a digest caption gives one story
MIN_THREADS_STORIES = 3  # below this the Threads digest shortens headlines rather than the list
MAX_THREADS_URL = 160
MAX_PER_SECTION = 2
ALERT_MIN_OUTLETS = 3
# Two headlines are on the same news when they share at least SAME_NEWS_WORDS key words and either
# SAME_NEWS_SHARE of the shorter headline's key words or SAME_NEWS_PAIRS pairs of key words in a row
# ("starship flight", "flight 16"). See same_news; tried on 1,510 headlines of 12 Nov to 20 Dec 2026.
SAME_NEWS_WORDS = 3
SAME_NEWS_SHARE = 0.5
SAME_NEWS_PAIRS = 2
# Words that say nothing about which news a headline is about: English and Indonesian function words,
# the trade's filler ("live", "update", "report"), outlets that name themselves, months and weekdays.
HEADLINE_FILLER = frozenset("""
a an the and or but nor of in on at to for from by with without into onto over under about above below after
before since until amid among against as than then so if is are was were be been being has have had do does did
not no yes it its this that these those there here what which who whom whose why how when where will would
can could may might must shall should just now new more most less least very much many some any all each every
other another own same such only also too up down out off again further once says say said ahead next last
first second third one two three four five six seven eight nine ten your you we our us they their them he his
him she her me my get gets got make makes made set sets take takes year years week weeks day days today tonight
tomorrow yesterday time times report reports reported video videos photo photos live watch update updates
updated full via vs dont doesnt isnt wont cant didnt arent news source sources tell tells told according
reportedly exclusive breaking cnbc reuters bloomberg
january february march april may june july august september october november december
jan feb mar apr jun jul aug sep sept oct nov dec monday tuesday wednesday thursday friday saturday sunday
yang dan di ke dari ini itu untuk dengan pada jadi bakal akan saat usai soal kata ada tak tidak bisa juga
masih sudah baru lagi hari kian makin lebih apa bagaimana gimana begini
""".split())
YEAR_PATTERN = re.compile(r"(19|20)\d\d")
# A line of the one-message edition ("<b>3</b>  Headline · <a href=...>Outlet</a>") or of the older
# digest caption ("<b>3.</b> <a href=...>Headline</a>"): how a post frozen before it kept its stories is read.
MESSAGE_LINE = re.compile(
    r'<b>\d+\.?</b>\s+(?:(?P<title>[^\n]*?) · <a href="(?P<url>[^"]+)">|<a href="(?P<url2>[^"]+)">(?P<title2>[^\n]*?)</a>)'
)
# A story whose address sits in one of these parts of its outlet's site is not tech or markets news,
# whatever section the page filed it under. It is left out of the brief; the page is not changed.
OFF_TOPIC_PATHS = frozenset({"lifestyle", "entertainment", "celebrity", "showbiz", "hiburan", "horoscope"})
# The full edition goes out as text messages after the digest. Each stays under Telegram's 4096 with room to spare.
# One Telegram message holds 4,096 characters; the margin covers anything Telegram counts differently.
EDITION_LIMIT = 4000
EDITION_TITLE = 140  # a headline longer than this is shortened in the one-message edition
EDITION_MIN_TITLE = 40
EDITION_DEK = 240  # the longest summary one story gets there
WIB = dt.timezone(dt.timedelta(hours=7), "WIB")
LIMITS = {
    "x": 280,
    "threads": 500,
    "telegram_caption": 1024,
    "telegram_message": 4096,
    "instagram": 2200,
}
TAGLINE = "Tech and markets: one morning message and a daily podcast, every story sourced."
DISCLOSURE = (
    "Automated selection from published reporting. Headlines belong to their outlets; "
    "every story names its source."
)
SECTION_HASHTAGS = {
    "ai": ["AI", "Chips"],
    "big_tech": ["BigTech"],
    "robotics": ["Robotics"],
    "space": ["Space"],
    "technology": ["Tech"],
    "markets_news": ["Markets"],
}
SECTION_COMMANDS = {
    "ai": "/ai",
    "big_tech": "/bigtech",
    "robotics": "/robotics",
    "space": "/space",
    "technology": "/tech",
    "markets_news": "/markets",
}
URL_PATTERN = re.compile(r"https?://\S+")
SENTENCE_BREAK = re.compile(r"[.!?][\"'\u201d\u2019)]*\s+")
# A full stop after one of these does not end a sentence.
ABBREVIATIONS = frozenset(
    "Mr Mrs Ms Dr Prof Inc Corp Co Ltd vs St Jr Sr Gen Sen Rep Gov No Fig approx est "
    "Jan Feb Mar Apr Jun Jul Aug Sep Sept Oct Nov Dec".split()
)
EMOJI_PATTERN = re.compile(
    "[\U0001F000-\U0001FAFF\U00002600-\U000027BF\U0001F1E6-\U0001F1FF\uFE0F\u200D]"
)


# An outlet's trailing label for its own page, such as "(video)" or "[Photos]": not part of the headline.
MEDIA_TAG = re.compile(
    r"\s*[\(\[]\s*(?:videos?|photos?|pics|gallery|watch|audio|podcast|updated?)\s*[\)\]]\s*$",
    re.IGNORECASE,
)


def clean_title(text: str | None) -> str:
    """A headline without the outlet's trailing media tag. A headline that is only a tag is kept."""
    title = clean(text)
    return MEDIA_TAG.sub("", title).strip() or title


def clean(text: str | None) -> str:
    """Collapse whitespace and drop emoji, so an outlet's decorated headline cannot break the no-emoji rule."""
    return re.sub(r"\s+", " ", EMOJI_PATTERN.sub(" ", text or "")).strip()


def story_id(url: str) -> str:
    return hashlib.sha1(url.encode("utf-8")).hexdigest()[:10]


def slugify(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", text.lower()).strip("_")


# --------------------------------------------------------------------------- parsing


def _edition_date(soup: BeautifulSoup) -> dt.date | None:
    title = clean(soup.title.string if soup.title else "")
    match = re.search(r"(\w+) (\d{1,2}), (\d{4})", title)
    if not match:
        return None
    try:
        return dt.datetime.strptime(" ".join(match.groups()), "%B %d %Y").date()
    except ValueError:
        return None


def _section_titles(soup: BeautifulSoup) -> dict[str, str]:
    """Map a section's display title to its id, read from the page's own section blocks."""
    titles = {}
    for block in soup.select('section[id^="s-"]'):
        heading = block.select_one(".block-head h2, h2, h3")
        if heading:
            titles[clean(heading.get_text(" "))] = block["id"][2:]
    return titles


def off_topic(url: str) -> bool:
    """True when the outlet itself filed the article under lifestyle, entertainment or the like."""
    path = re.sub(r"^https?://[^/]+", "", url).split("?", 1)[0].lower()
    return any(part in OFF_TOPIC_PATHS for part in path.split("/"))


def _parse_story(article, section_titles: dict[str, str]) -> dict | None:
    link = article.select_one("a.story-link[href]")
    heading = article.select_one("h2, h3, h4")
    if not link or not heading:
        return None
    url = link["href"].strip()
    title = clean_title(heading.get_text(" "))
    if not url.startswith("http") or not title:
        return None
    kicker = clean(article.select_one(".kicker").get_text(" ")) if article.select_one(".kicker") else ""
    section, _, tag = kicker.partition(" · ")
    block = article.find_parent("section", id=re.compile(r"^s-"))
    section_id = block["id"][2:] if block else section_titles.get(section, slugify(section))
    if not section:
        # Row stories carry no kicker; their section is the block they sit in.
        section = next((name for name, ident in section_titles.items() if ident == section_id), "")
    coverage_tag = article.select_one(".cov")
    coverage_match = re.search(r"\d+", (coverage_tag.get("title") or coverage_tag.get_text()) if coverage_tag else "")
    related = []
    for item in article.select("details.related li a[href]"):
        outlet = item.select_one("b")
        outlet_name = clean(outlet.get_text(" ")) if outlet else ""
        if outlet:
            outlet.extract()
        related.append({"source": outlet_name, "title": clean_title(item.get_text(" ")), "url": item["href"].strip()})
    time_tag = article.select_one("time[datetime]")
    source_tag = article.select_one(".src")
    dek_tag = article.select_one(".dek")
    image_tag = article.select_one("img[src]")
    image = image_tag["src"].strip() if image_tag else ""
    return {
        "id": story_id(url),
        "title": title,
        "url": url,
        "source": clean(source_tag.get_text(" ")) if source_tag else "",
        "section": section,
        "section_id": section_id,
        "tag": tag,
        "dek": clean(dek_tag.get_text(" ")) if dek_tag else "",
        "published_iso": time_tag["datetime"] if time_tag else "",
        "coverage": max(int(coverage_match.group()) if coverage_match else 1, 1 + len(related)),
        "related": related,
        "is_lead": "lead" in (article.get("class") or []),
        # The outlet's own picture for the story, where the page shows one.
        "image": image if image.startswith("https://") else "",
    }


def _parse_markets(soup: BeautifulSoup) -> list[dict]:
    quotes = []
    for card in soup.select(".qcard"):
        name = card.select_one(".qname")
        pct = card.select_one(".qpct")
        price = card.select_one(".qprice")
        number = re.search(r"-?\d+(?:\.\d+)?", pct.get_text() if pct else "")
        if not name or not number:
            continue
        classes = card.get("class") or []
        direction = "up" if "up" in classes else "down" if "down" in classes else "flat"
        quotes.append({
            "name": clean(name.get_text(" ")),
            "pct": abs(float(number.group())),
            "dir": direction,
            "price": clean(price.get_text(" ")) if price else "",
        })
    return quotes


def _parse_stocks(soup: BeautifulSoup) -> list[dict]:
    """Every stock in the page's analysis table: ticker, name, last price and the one-day move.

    The currency comes from the market value the page prints for the same ticker, where it prints one."""
    analysis = soup.select_one("#analysis")
    if not analysis:
        return []
    currencies: dict[str, str] = {}
    for row in analysis.select(".an-row"):
        ticker_tag = row.select_one(".tk b")
        value = re.search(r"Market cap\s+\S+\s+([A-Z]{3})\b", row.get_text(" "))
        if ticker_tag and value:
            currencies.setdefault(clean(ticker_tag.get_text(" ")), value.group(1))
    stocks: list[dict] = []
    seen: set[str] = set()
    for summary in analysis.select(".an-row > summary.tr-cols"):
        ticker_tag = summary.select_one(".tk b")
        name_tag = summary.select_one(".tk small")
        numbers = [clean(cell.get_text(" ")) for cell in summary.find_all("span", class_="n", recursive=False)]
        ticker = clean(ticker_tag.get_text(" ")) if ticker_tag else ""
        if not ticker or ticker in seen or not numbers or not re.search(r"\d", numbers[0]):
            continue
        move = re.fullmatch(r"([+-]?)(\d+(?:\.\d+)?)%", numbers[1].replace("\u2212", "-")) if len(numbers) > 1 else None
        pct = float(move.group(2)) if move else None
        direction = "flat"
        if pct:
            direction = "down" if move.group(1) == "-" else "up"
        seen.add(ticker)
        stocks.append({
            "ticker": ticker,
            "name": clean(name_tag.get_text(" ")) if name_tag else "",
            "price": numbers[0],
            "pct": pct,
            "dir": direction,
            "currency": currencies.get(ticker, ""),
        })
    return stocks


def _parse_brief(soup: BeautifulSoup, story_urls: set[str]) -> list[dict]:
    """The page's 'Also today' list: one line of text and the outlet it links to. Front-page stories are left out."""
    items = []
    for entry in soup.select(".brief-list li"):
        anchor = entry.select_one("a.brief-src[href]")
        if not anchor:
            continue
        url = anchor["href"].strip()
        source = clean(anchor.get_text(" ")).rstrip("\u2197 ").strip()
        anchor.extract()
        # The page joins headline and comment with a full stop, which leaves "?." after a question.
        text = re.sub(r"([?!])\.(?=\s|$)", r"\1", clean(entry.get_text(" ")))
        if url.startswith("http") and text and url not in story_urls:
            items.append({"text": text, "source": source, "url": url})
    return items


def parse_edition(page_html: str) -> dict:
    """Read the published page into {date, updated, stories, markets, stocks, brief}. Stories keep page order."""
    soup = BeautifulSoup(page_html, "html.parser")
    section_titles = _section_titles(soup)
    stories: list[dict] = []
    seen: dict[str, dict] = {}
    for article in soup.select("article.story"):
        story = _parse_story(article, section_titles)
        if not story or off_topic(story["url"]):
            continue
        if story["id"] in seen:
            first = seen[story["id"]]
            first["coverage"] = max(first["coverage"], story["coverage"])
            first["related"] = first["related"] or story["related"]
            continue
        story["order"] = len(stories)
        seen[story["id"]] = story
        stories.append(story)
    edition_date = _edition_date(soup)
    header = soup.select_one("header")
    updated = re.search(r"Updated (\d{1,2}:\d{2})", header.get_text(" ") if header else "")
    return {
        "date": edition_date.isoformat() if edition_date else "",
        "updated": updated.group(1) if updated else "",
        "stories": stories,
        "markets": _parse_markets(soup),
        "stocks": _parse_stocks(soup),
        "brief": _parse_brief(soup, {story["url"] for story in stories}),
    }


# --------------------------------------------------------------------------- selection


def ranked(stories: list[dict]) -> list[dict]:
    """Lead first, then the most widely reported, then the page's own order."""
    return sorted(stories, key=lambda story: (not story["is_lead"], -story["coverage"], story["order"]))


def pick_digest(stories: list[dict], size: int = DIGEST_SIZE, per_section: int = MAX_PER_SECTION) -> list[dict]:
    picked: list[dict] = []
    per_section_count: dict[str, int] = {}
    for story in ranked(stories):
        if len(picked) == size:
            break
        if per_section_count.get(story["section_id"], 0) >= per_section:
            continue
        per_section_count[story["section_id"]] = per_section_count.get(story["section_id"], 0) + 1
        picked.append(story)
    return picked


def alert_candidates(stories: list[dict], used_ids: set[str], sent: list[dict] = (),
                     recent: list[dict] = ()) -> list[dict]:
    """The stories that may still go out as an alert, best first: 3 or more outlets report them, and
    none of them went out already.

    Left out: a story posted today (`used_ids`); a story with any article that a post showed (`sent`, the
    records of `post_stories`), its own or another outlet's; and a story on the same news as one a post
    showed lately (`recent`). So one piece of news never comes as an alert after the morning message or
    another alert already had it.
    """
    sent = list(sent)
    recent_words = [headline_words(record["title"]) for record in recent if record.get("title")]
    picks = []
    for story in ranked(stories):
        if story["coverage"] < ALERT_MIN_OUTLETS or story["id"] in used_ids:
            continue
        if already_sent(story, sent, any_link=True):
            continue
        words = headline_words(story["title"])
        if any(same_news(words, other) for other in recent_words):
            continue
        picks.append(story)
    return picks


def outlet_names(story: dict) -> list[str]:
    names: list[str] = []
    for name in [story["source"]] + [item["source"] for item in story["related"]]:
        if name and name not in names:
            names.append(name)
    return names


def outlet_total(stories: list[dict]) -> int:
    return len({name for story in stories for name in outlet_names(story)})


# --------------------------------------------------------------------------- repeats


def link_key(url: str) -> str:
    """An article's address without scheme, "www.", query, fragment or end slash, so one article has one key
    whatever tracking was added to the link."""
    parts = urllib.parse.urlsplit(url.strip())
    host = parts.netloc.lower().removeprefix("www.")
    return f"{host}{parts.path.rstrip('/')}" if host else url.strip()


def headline_words(title: str) -> list[str]:
    """The key words of a headline in their order: lower case, plain letters, no filler, years or single
    letters, a plural s dropped. "SpaceX's Starship Flight 16 set for launch" gives spacex starship flight 16 launch.
    """
    text = unicodedata.normalize("NFKD", title).replace("\u2019", "").replace("'", "")
    text = text.encode("ascii", "ignore").decode().lower()
    words = []
    for word in re.findall(r"[a-z0-9]+", text):
        if word in HEADLINE_FILLER or YEAR_PATTERN.fullmatch(word) or (len(word) == 1 and not word.isdigit()):
            continue
        if len(word) > 3 and word.endswith("s") and not word.endswith("ss"):
            word = word[:-1]
        words.append(word)
    return words


def same_news(first: list[str], second: list[str]) -> bool:
    """True when two headlines, given as headline_words, are about the same news.

    They share at least 3 key words, and either half the key words of the shorter headline or two pairs of
    words in a row. "Starship Flight 16 moves to Pad 2 as Booster 24 completes first tanking test" and "What
    time will SpaceX launch Starship Flight 16 on double landing test?" share starship, flight, 16 and test,
    and the pairs "starship flight" and "flight 16": the same news. Two headlines that only share a name
    ("Nvidia", "Jensen Huang") are not.
    """
    first_set, second_set = set(first), set(second)
    shared = first_set & second_set
    if len(shared) < SAME_NEWS_WORDS:
        return False
    if len(shared) >= SAME_NEWS_SHARE * min(len(first_set), len(second_set)):
        return True
    pairs = set(zip(first, first[1:])) & set(zip(second, second[1:]))
    return len(pairs) >= SAME_NEWS_PAIRS


def sent_record(story: dict, every_outlet: bool = False) -> dict:
    """What a post keeps of a story it showed: its id, its headline and the links a reader could open.
    An alert links every outlet of its story; the morning message links the story's own outlet only."""
    urls = [story["url"]] + ([item["url"] for item in story["related"]] if every_outlet else [])
    return {
        "id": story["id"],
        "title": story["title"],
        "section": story.get("section", ""),
        "links": sorted({link_key(url) for url in urls if url}),
    }


def post_stories(post: dict) -> list[dict]:
    """The stories a frozen post showed on Telegram, as sent_record gives them.

    A post frozen before posts kept that list (20 Dec 2026) has it read back from its Telegram text: every
    numbered line of the morning message, or the headline and outlet links of an alert."""
    if "sent" in post:
        return post["sent"]
    records: list[dict] = []
    if post.get("kind") == "digest":
        for match in MESSAGE_LINE.finditer(post.get("telegram_edition") or post.get("telegram") or ""):
            title = match["title"] if match["title"] is not None else match["title2"]
            url = htmllib.unescape(match["url"] or match["url2"])
            records.append({"id": story_id(url), "title": htmllib.unescape(re.sub(r"<[^>]+>", "", title)),
                            "section": "", "links": [link_key(url)]})
    else:
        text = post.get("telegram") or ""
        heading = re.match(r"<b>(.*?)</b>", text)
        links = sorted({link_key(htmllib.unescape(url)) for url in re.findall(r'href="([^"]+)"', text)})
        title = htmllib.unescape(heading.group(1)) if heading else ""
        records += [{"id": ident, "title": title, "section": "", "links": links} for ident in post.get("story_ids", [])]
    known = {record["id"] for record in records}
    records += [{"id": ident, "title": "", "section": "", "links": []}
                for ident in post.get("story_ids", []) if ident not in known]
    return records


def already_sent(story: dict, sent: list[dict], any_link: bool = False) -> dict | None:
    """The record of a post that already showed this story, or None.

    Shown means: the same story, the same article (its own link was in a post), or another outlet's article
    that a post linked to, on the same news. A new headline on a story that keeps its address is a repeat.
    With `any_link` (alerts) a story is shown once any of its outlets' articles was in a post, whatever its
    headline: the page counts that article towards the outlets that make it alert-worthy."""
    own = link_key(story["url"])
    others = {link_key(item["url"]) for item in story["related"] if item.get("url")}
    words: list[str] | None = None
    for record in sent:
        if story["id"] == record["id"] or own in record["links"]:
            return record
        if not others.intersection(record["links"]):
            continue
        if any_link:
            return record
        if record.get("title"):
            words = headline_words(story["title"]) if words is None else words
            if same_news(words, headline_words(record["title"])):
                return record
    return None


def one_per_news(stories: list[dict]) -> tuple[list[dict], list[dict]]:
    """Split the stories into those to list and those on the same news as a listed one (folded).

    Of several stories on one piece of news the one ranked first stays (the lead, then the most reported);
    both lists keep the page's order."""
    kept: list[list[str]] = []
    folded_ids: set[str] = set()
    for story in ranked(stories):
        words = headline_words(story["title"])
        if any(same_news(words, other) for other in kept):
            folded_ids.add(story["id"])
        else:
            kept.append(words)
    return ([story for story in stories if story["id"] not in folded_ids],
            [story for story in stories if story["id"] in folded_ids])


# --------------------------------------------------------------------------- text helpers


def x_length(text: str) -> int:
    """Length the way X counts it: every link is 23, most Latin and punctuation 1, the rest 2."""
    total = 0
    for char in unicodedata.normalize("NFC", URL_PATTERN.sub("x" * 23, text)):
        code = ord(char)
        light = (
            code <= 0x10FF
            or 0x2000 <= code <= 0x200D
            or 0x2010 <= code <= 0x201F
            or 0x2032 <= code <= 0x2037
        )
        total += 1 if light else 2
    return total


def visible_length(telegram_html: str) -> int:
    """Telegram counts a caption after entities are parsed, so tags and hrefs do not count."""
    return len(htmllib.unescape(re.sub(r"<[^>]+>", "", telegram_html)))


def truncate(text: str, limit: int, measure=len) -> str:
    """Cut at a word boundary and end with an ellipsis; never returns more than `limit`."""
    if measure(text) <= limit:
        return text
    words = text.split(" ")
    while len(words) > 1:
        words.pop()
        candidate = " ".join(words).rstrip(" ,;:-—–") + "…"
        if measure(candidate) <= limit:
            return candidate
    # A single word that does not fit (a long URL-like token): cut inside it.
    word = words[0]
    while word:
        word = word[:-1]
        if word and measure(word + "…") <= limit:
            return word + "…"
    return ""


def fit_title(build, title: str, limit: int, measure=len) -> str:
    """Return build(title), shortening the title until the whole text fits the limit."""
    overhead = measure(build(""))
    return build(truncate(title, max(limit - overhead, 0), measure))


def sentences(text: str) -> list[str]:
    """Split a summary into sentences without breaking on 'Nov. 13', 'U.S. Navy' or 'Inc. said'."""
    parts: list[str] = []
    start = 0
    for match in SENTENCE_BREAK.finditer(text):
        word = text[start:match.start()].split(" ")[-1].lstrip("\"'\u201c\u2018(")
        following = text[match.end():match.end() + 1]
        if text[match.start()] == "." and (word in ABBREVIATIONS or len(word) <= 1 or "." in word):
            continue
        if not (following.isupper() or following in "\"'\u201c\u2018("):
            continue
        parts.append(text[start:match.end()].strip())
        start = match.end()
    tail = text[start:].strip()
    if tail:
        parts.append(tail)
    return parts


def fit_dek(dek: str, room: int, measure=len, cut: bool = True) -> str:
    """The summary as whole sentences that fit `room`.

    Outlet feeds often end a summary mid-sentence with an ellipsis; that fragment is dropped when a
    whole sentence stands before it. With cut=False nothing is ever shortened inside a sentence: the
    summary is left out instead. With cut=True the last resort is a word-boundary cut with an ellipsis.
    """
    dek = dek.strip()
    if not dek or room < MIN_DEK:
        return ""
    parts = sentences(dek)
    if parts and parts[-1].endswith(("\u2026", "...")):
        parts = parts[:-1]
    kept = ""
    for part in parts:
        candidate = f"{kept} {part}".strip()
        if measure(candidate) > room:
            break
        kept = candidate
    if kept and (kept == dek or len(kept) >= MIN_DEK):
        return kept
    if not cut:
        return ""
    return truncate(dek, room, measure)


def esc(text: str) -> str:
    return htmllib.escape(text, quote=False)


def link(url: str, label: str) -> str:
    return f'<a href="{htmllib.escape(url, quote=True)}">{esc(label)}</a>'


def short_date(date_iso: str) -> str:
    day = dt.date.fromisoformat(date_iso)
    return f"{day:%a} {day.day} {day:%b}"


def long_date(date_iso: str) -> str:
    day = dt.date.fromisoformat(date_iso)
    return f"{day:%A} {day.day} {day:%B} {day.year}"


def outlets_phrase(story: dict, max_names: int = 4) -> str:
    """'5 outlets: Space.com, Spaceflight Now +3', '3 outlets, first: CNBC' or 'via CNBC'.

    The page lists the other outlets only for its lead story. Elsewhere it gives the count alone,
    so the count is kept and only the outlet actually linked is named.
    """
    names = outlet_names(story)
    if story["coverage"] <= 1:
        return f"via {story['source']}"
    if len(names) <= 1:
        return f"{story['coverage']} outlets, first: {story['source']}"
    shown = names[:max_names]
    hidden = story["coverage"] - len(shown)
    return f"{story['coverage']} outlets: {', '.join(shown)}" + (f" +{hidden}" if hidden > 0 else "")


def reported_by(story: dict, max_names: int = 4) -> str:
    """The same fact as outlets_phrase, as a full phrase for captions and cards."""
    phrase = outlets_phrase(story, max_names)
    if phrase.startswith("via "):
        return "Reported by " + phrase[4:]
    return "Reported by " + phrase


def section_line(story: dict, max_names: int = 2) -> str:
    return " · ".join(part for part in (story["section"], outlets_phrase(story, max_names)) if part)


def outlet_links(story: dict) -> str:
    """Every outlet's own article, so the reader picks the source."""
    links = [link(story["url"], story["source"])]
    seen = {story["source"]}
    for item in story["related"]:
        if item["source"] and item["source"] not in seen:
            seen.add(item["source"])
            links.append(link(item["url"], item["source"]))
    return " · ".join(links)


def markets_line(markets: list[dict], count: int = 4) -> str:
    arrows = {"up": "▲", "down": "▼", "flat": "="}
    parts = [f"{quote['name']} {arrows[quote['dir']]}{quote['pct']:.2f}%" for quote in markets[:count]]
    return " · ".join(parts)


def _table(rows: list[tuple[str, str, str]]) -> list[str]:
    """Rows of name, price and move as columns of equal width, for a fixed-width block."""
    name_width = max(len(name) for name, _, _ in rows)
    price_width = max(len(price) for _, price, _ in rows)
    return [f"{name:<{name_width}} {price:>{price_width}} {move}".rstrip() for name, price, move in rows]


def tape_lines(markets: list[dict]) -> list[str]:
    """Every index on the page with its last price and move, as one fixed-width table."""
    arrows = {"up": "▲", "down": "▼", "flat": "="}
    rows = [(quote["name"], str(quote["price"]), f"{arrows[quote['dir']]}{quote['pct']:.2f}%") for quote in markets]
    return ["<pre>" + esc("\n".join(_table(rows))) + "</pre>"] if rows else []


def stock_lines(stocks: list[dict]) -> list[str]:
    """Every stock with its last price and one-day move, as one fixed-width table, tickers in A to Z order.

    US dollars come first. The currency is named only when the page has more than one, so a price in
    rupiah is never read as dollars."""
    arrows = {"up": "▲", "down": "▼", "flat": "="}
    groups: dict[str, list[dict]] = {}
    for stock in sorted(stocks, key=lambda item: item["ticker"]):
        groups.setdefault(stock.get("currency") or "", []).append(stock)
    parts = []
    for currency in sorted(groups, key=lambda name: (name != "USD", name == "", name)):
        rows = []
        for stock in groups[currency]:
            move = "" if stock["pct"] is None else f"{arrows[stock['dir']]}{stock['pct']:.1f}%"
            rows.append((stock["ticker"], str(stock["price"]), move))
        heading = [f"{currency or 'Other'}"] if len(groups) > 1 else []
        parts.append("\n".join([*heading, *_table(rows)]))
    return ["<pre>" + esc("\n\n".join(parts)) + "</pre>"] if parts else []


def edition_numbers(edition_html: str) -> dict[str, int]:
    """The number each story carries in the one-message edition, by the story's link."""
    found = re.findall(r'<b>(\d+)</b>  [^\n]*?<a href="([^"]+)">', edition_html)
    return {htmllib.unescape(url): int(number) for number, url in found}


def hashtags(stories: list[dict], limit: int = 5) -> str:
    tags: list[str] = []
    for story in stories:
        candidates = SECTION_HASHTAGS.get(story["section_id"], []) + [re.sub(r"[^A-Za-z0-9]", "", story["tag"])]
        for tag in candidates:
            if tag and tag not in tags:
                tags.append(tag)
    return " ".join(f"#{tag}" for tag in tags[:limit])


def has_emoji(text: str) -> bool:
    return bool(EMOJI_PATTERN.search(text))


def post_problems(post: dict) -> list[str]:
    """Every rule a post must pass before it is frozen. An empty list means it is safe to send."""
    problems: list[str] = []
    checks = [("telegram", visible_length(post["telegram"]), LIMITS["telegram_caption"]),
              ("threads", len(post["threads"]), LIMITS["threads"]),
              ("instagram", len(post["instagram"]), LIMITS["instagram"])]
    checks += [(f"x {number}", x_length(text), LIMITS["x"]) for number, text in enumerate(post["x"], 1)]
    # Only a digest built from the edition carries the one-message edition; alerts do not.
    if "telegram_edition" in post:
        checks.append(("telegram edition", visible_length(post["telegram_edition"]), LIMITS["telegram_message"]))
    for name, length, limit in checks:
        if length > limit:
            problems.append(f"{name} text is {length}, the limit is {limit}")
        if length == 0:
            problems.append(f"{name} text is empty")
    texts = [post["telegram"], post["threads"], post["instagram"], *post["x"], *post["alts"],
             post.get("telegram_edition", "")]
    if any(has_emoji(text) for text in texts):
        problems.append("emoji in the text")
    if "<a href=" not in post["telegram"]:
        problems.append("telegram text has no link")
    if not all(URL_PATTERN.search(text) for text in [post["threads"], *post["x"]]):
        problems.append("an X or Threads text has no link")
    if len(post["cards"]) != len(post["alts"]) or not post["cards"]:
        problems.append("cards and alt texts do not match")
    return problems


# --------------------------------------------------------------------------- story (alert) posts


def story_telegram(story: dict) -> str:
    title = truncate(story["title"], MAX_TITLE)

    def build(dek: str) -> str:
        lines = [f"<b>{esc(title)}</b>"]
        if dek:
            lines += ["", esc(dek)]
        if len(outlet_names(story)) > 1:
            lines += ["", f"Reported by {story['coverage']} outlets:", outlet_links(story)]
        elif story["coverage"] > 1:
            lines += ["", f"Reported by {story['coverage']} outlets. First: " + outlet_links(story)]
        else:
            lines += ["", "Source: " + outlet_links(story)]
        return "\n".join(lines)

    room = LIMITS["telegram_caption"] - visible_length(build(""))
    return build(fit_dek(story["dek"], room - 2))


def _x_story(story: dict, prefix: str, max_names: int) -> str:
    """One X post: headline, a summary only as whole sentences, the outlets, the source link."""
    def build(title: str, dek: str = "") -> str:
        middle = f"\n\n{dek}" if dek else ""
        return f"{prefix}{title}{middle}\n\n{outlets_phrase(story, max_names)}\n{story['url']}"

    title = truncate(story["title"], max(LIMITS["x"] - x_length(build("")), 0), x_length)
    room = LIMITS["x"] - x_length(build(title)) - 2
    return build(title, fit_dek(story["dek"], room, x_length, cut=False))


def story_x(story: dict) -> str:
    return _x_story(story, "", 3)


def story_threads(story: dict) -> str:
    # Threads counts a link at full length, so a tracking-laden URL gives way to the edition link.
    url = story["url"] if len(story["url"]) <= MAX_THREADS_URL else SITE_URL

    def build(title: str, dek: str = "") -> str:
        middle = f"\n\n{dek}" if dek else ""
        return f"{title}{middle}\n\n{outlets_phrase(story)}\n{url}"

    title = truncate(story["title"], max(LIMITS["threads"] - len(build("")), 0))
    room = LIMITS["threads"] - len(build(title)) - 2
    return build(title, fit_dek(story["dek"], room))


def story_instagram(story: dict) -> str:
    def build(dek: str) -> str:
        lines = [truncate(story["title"], MAX_TITLE), ""]
        if dek:
            lines += [dek, ""]
        lines += [
            reported_by(story, 6),
            "",
            f"Every story links to its source: {SITE_SHORT} (link in bio).",
            DISCLOSURE,
            "",
            hashtags([story]),
        ]
        return "\n".join(lines)

    room = LIMITS["instagram"] - len(build("")) - 2
    return build(fit_dek(story["dek"], room))


def story_alt(story: dict) -> str:
    return truncate(f"{BRAND} card. {story['title']}. {reported_by(story, 6)}.", 400)


def story_post(story: dict, date_iso: str) -> dict:
    return {
        "id": f"story-{story['id']}",
        "kind": "alert",
        "date": date_iso,
        "story_ids": [story["id"]],
        "cards": [f"cards/{date_iso}/{story['id']}.png"],
        "alts": [story_alt(story)],
        "telegram": story_telegram(story),
        "x": [story_x(story)],
        "threads": story_threads(story),
        "instagram": story_instagram(story),
        "sent": [sent_record(story, every_outlet=True)],
    }


# --------------------------------------------------------------------------- digest post


def parse_episodes(feed_xml: str | bytes, date_iso: str) -> list[dict]:
    """The podcast episodes published on that day in Jakarta, oldest first, at most MAX_EPISODES."""
    duration_tag = "{http://www.itunes.com/dtds/podcast-1.0.dtd}duration"
    found = []
    for item in ElementTree.fromstring(feed_xml).iter("item"):
        title, url = clean(item.findtext("title")), (item.findtext("link") or "").strip()
        try:
            published = parsedate_to_datetime(item.findtext("pubDate") or "")
        except (TypeError, ValueError):
            continue
        if not title or not url.startswith(PODCAST_URL) or published.tzinfo is None:
            continue
        if published.astimezone(WIB).date().isoformat() != date_iso:
            continue
        seconds = 0
        try:
            for part in (item.findtext(duration_tag) or "").strip().split(":"):
                seconds = seconds * 60 + int(part)
        except ValueError:
            seconds = 0
        found.append({"title": title, "url": url, "minutes": max(round(seconds / 60), 1) if seconds else 0,
                      "published": published})
    found.sort(key=lambda episode: episode["published"])
    return [{key: value for key, value in episode.items() if key != "published"} for episode in found[:MAX_EPISODES]]


def episode_lines(episodes: list[dict]) -> list[str]:
    """One line per episode: the series as the link, its length, then what it is about."""
    lines = []
    for episode in episodes:
        series, colon, about = episode["title"].partition(": ")
        if not colon:
            series, about = "Listen", episode["title"]
        length = f" · {episode['minutes']} min" if episode["minutes"] else ""
        lines.append(f"{link(episode['url'], series)}{length}\n{esc(truncate(about, EPISODE_TITLE))}")
    return lines


def morning_message(stories: list[dict], edition: dict, episodes: list[dict] = (), limit: int = EDITION_LIMIT) -> str:
    """The one Telegram message of the morning: the top stories, today's episodes, the prices, the full list's link.

    A headline is never dropped. What does not fit goes in this order: summaries, then the stock table (it is
    on the page and in the bot's /tape)."""
    advice = "Not financial advice."
    stocks = edition.get("stocks") or []
    total = len(edition["stories"])

    def build(summary_limit: int, with_stocks: bool) -> str:
        blocks = [f"<b>{esc(BRAND.upper())}</b> · {short_date(edition['date'])}\n"
                  f"The top {len(stories)} of {total} stories from {outlet_total(edition['stories'])} outlets"]
        for number, story in enumerate(stories, 1):
            summary = ""
            if summary_limit and story["dek"] and story["dek"] != story["title"]:
                summary = fit_dek(story["dek"], summary_limit, cut=False)
            blocks.append(_edition_story(number, story, EDITION_TITLE, summary))
        if episodes:
            blocks.append("\n\n".join(["<b><u>TODAY'S PODCAST</u></b>", *episode_lines(episodes)]))
        show_stocks = bool(stocks) and with_stocks
        if edition["markets"]:
            blocks.append("\n".join(["<b><u>INDEXES</u></b> · last close", *tape_lines(edition["markets"]),
                                     *([] if show_stocks else [advice])]))
        if show_stocks:
            blocks.append("\n".join(["<b><u>STOCKS</u></b> · last price, 1-day move", *stock_lines(stocks),
                                     advice]))
        blocks.append(f"All {total} stories, charts and the stock analysis: {link(SITE_URL, SITE_SHORT)}")
        return "\n\n".join(blocks)

    for summary_limit, with_stocks in ((EDITION_DEK, True), (120, True), (0, True), (0, False)):
        text = build(summary_limit, with_stocks)
        if visible_length(text) <= limit:
            break
    return text


def digest_telegram(stories: list[dict], markets: list[dict], date_iso: str) -> str:
    """The caption under the cover card. The lead carries a link to every outlet the page names."""
    limit = LIMITS["telegram_caption"]

    def build(title_budget: int, lead_links: bool = False, lead_dek: str = "") -> str:
        lines = [f"<b>{esc(BRAND)}</b> · {short_date(date_iso)}", ""]
        for number, story in enumerate(stories, 1):
            lines.append(f"<b>{number}.</b> {link(story['url'], truncate(story['title'], title_budget))}")
            if number == 1 and lead_dek:
                lines.append(esc(lead_dek))
            if number == 1 and lead_links and len(outlet_names(story)) > 1:
                hidden = story["coverage"] - len(outlet_names(story))
                more = f" +{hidden}" if hidden > 0 else ""
                lines.append(f"{esc(story['section'])} · {story['coverage']} outlets: {outlet_links(story)}{more}")
            else:
                lines.append(esc(section_line(story)))
            lines.append("")
        if markets:
            lines += [esc("Markets: " + markets_line(markets)), ""]
        lines.append(link(SITE_URL, "Read the full edition"))
        return "\n".join(lines)

    # First choice: full headlines and the lead's outlets as links, plus its summary if whole
    # sentences fit. Then the plain list, shortening headlines only when nothing else is left.
    if stories and visible_length(build(140, lead_links=True)) <= limit:
        room = limit - visible_length(build(140, lead_links=True)) - 1
        return build(140, lead_links=True, lead_dek=fit_dek(stories[0]["dek"], room, cut=False))
    for title_budget in range(140, 30, -10):
        text = build(title_budget)
        if visible_length(text) <= limit:
            return text
    return build(30)


NUMBER_WORDS = {1: "One", 2: "Two", 3: "Three", 4: "Four", 5: "Five", 6: "Six", 7: "Seven", 8: "Eight"}


def digest_x_intro(count: int, date_iso: str) -> str:
    """The thread's first post: the masthead and where the whole edition is. It carries the cover picture.
    On X most readers see only the first post, so the channel link is there and not at the end."""
    stories = f"{NUMBER_WORDS.get(count, count)} of this morning's tech and market stories"
    return (f"{BRAND} · {short_date(date_iso)}\n\n"
            f"{stories} are in the posts below, each with a link to its outlet.\n\n"
            f"The same five with prices and the day's podcast come as one Telegram message at 08:00 "
            f"Jakarta time. Free: {CHANNEL_URL}")


def digest_x(stories: list[dict], date_iso: str) -> list[str]:
    """One thread: the intro with the channel link, then each story with its summary, outlets and link."""
    total = len(stories)
    thread = [digest_x_intro(total, date_iso)]
    for number, story in enumerate(stories, 1):
        thread.append(_x_story(story, f"{number}/{total} ", 2))
    return thread


def digest_threads(stories: list[dict], date_iso: str) -> str:
    """One post. Headlines are printed whole; stories that do not fit are named by outlet instead."""
    def line(number: int, story: dict, title: str) -> str:
        extra = f" +{story['coverage'] - 1}" if story["coverage"] > 1 else ""
        return f"{number}. {title} ({story['source']}{extra})"

    def build(shown: int) -> str:
        lines = [f"{BRAND} · {short_date(date_iso)}", ""]
        lines += [line(number, story, story["title"]) for number, story in enumerate(stories[:shown], 1)]
        rest = stories[shown:]
        if rest:
            outlets = list(dict.fromkeys(story["source"] for story in rest))
            footer = f"+{len(rest)} more from {', '.join(outlets)}. Full edition, every story sourced: {SITE_URL}"
        else:
            footer = f"Full edition, every story linked to its source: {SITE_URL}"
        return "\n".join(lines + ["", footer])

    for shown in range(len(stories), min(MIN_THREADS_STORIES, len(stories)) - 1, -1):
        if len(build(shown)) <= LIMITS["threads"]:
            return build(shown)

    # Headlines too long to print even three whole: keep every story and shorten the headlines.
    def build_short(title_budget: int) -> str:
        lines = [f"{BRAND} · {short_date(date_iso)}", ""]
        lines += [line(number, story, truncate(story["title"], title_budget))
                  for number, story in enumerate(stories, 1)]
        return "\n".join(lines + ["", f"Full edition, every story sourced: {SITE_URL}"])

    for title_budget in range(110, 20, -5):
        if len(build_short(title_budget)) <= LIMITS["threads"]:
            return build_short(title_budget)
    return build_short(20)


def digest_instagram(stories: list[dict], markets: list[dict], date_iso: str) -> str:
    def build(title_budget: int, with_summaries: bool) -> str:
        lines = [f"{BRAND} · {long_date(date_iso)}", ""]
        for number, story in enumerate(stories, 1):
            lines.append(f"{number}. {truncate(story['title'], title_budget)}")
            summary = fit_dek(story["dek"], DIGEST_DEK, cut=False) if with_summaries else ""
            if summary:
                lines.append(f"   {summary}")
            lines += [f"   {reported_by(story, 4)}", ""]
        if markets:
            lines += ["Markets: " + markets_line(markets), ""]
        lines += [
            f"Every story links to its source: {SITE_SHORT} (link in bio).",
            DISCLOSURE,
            "",
            hashtags(stories),
        ]
        return "\n".join(lines)

    if len(build(MAX_TITLE, True)) <= LIMITS["instagram"]:
        return build(MAX_TITLE, True)
    # Shorten the headlines, never the list: every story keeps its line and its outlets.
    for title_budget in range(MAX_TITLE, 40, -20):
        text = build(title_budget, False)
        if len(text) <= LIMITS["instagram"]:
            return text
    return build(40, False)


def _edition_story(number: int, story: dict, title_budget: int, summary: str) -> str:
    """One story of the one-message edition: linked headline, its outlet, and the summary when it has one."""
    title = truncate(story["title"], title_budget)
    if story["source"]:
        extra = f" +{story['coverage'] - 1}" if story["coverage"] > 1 else ""
        line = f"<b>{number}</b>  {esc(title)} · {link(story['url'], story['source'])}{extra}"
    else:
        line = f"<b>{number}</b>  {link(story['url'], title)}"
    return f"{line}\n<i>{esc(summary)}</i>" if summary else line


def edition_telegram(edition: dict, limit: int = EDITION_LIMIT, unlisted: frozenset[str] | set[str] = frozenset()) -> str:
    """The whole edition as ONE Telegram message; see edition_message."""
    return edition_message(edition, limit, unlisted)[0]


def edition_message(edition: dict, limit: int = EDITION_LIMIT,
                    unlisted: frozenset[str] | set[str] = frozenset()) -> tuple[str, list[dict]]:
    """The whole edition as ONE Telegram message.

    Every story on the page is there as a linked headline with its outlet, under its section, in the
    page's order, then every index and every stock of the page's analysis table with its price and
    one-day move. The room that is left goes to summaries, whole sentences only,
    most widely reported story first. A message holds 4,096 characters and a full page needs about
    twice that with every summary, so on a big day the rest of the summaries stay on the page.
    Only when the headlines alone do not fit are they shortened, and after that the list.

    A story in `unlisted` (on the same news as a listed one) is counted like a story that did not fit:
    in the count at the top and in the "+N more stories" at the end, not in the list.
    Returns the message and the stories it lists, in the page's order.
    """
    date_iso = edition["date"]
    stories = edition["stories"]
    if not date_iso or not stories:
        return "", []
    order = [story for story in ranked(stories) if story["id"] not in unlisted]
    summarised = {story["id"] for story in stories if story["dek"] and story["dek"] != story["title"]}

    def listed(shown: int) -> list[dict]:
        keep = {story["id"] for story in order[:shown]}
        return [story for story in stories if story["id"] in keep]

    def build(title_budget: int, summaries: dict[str, str], shown: int) -> str:
        keep = {story["id"] for story in order[:shown]}
        hidden = len(stories) - len(keep)
        count = f"{len(stories)} stories · {outlet_total(stories)} outlets"
        blocks = [f"<b>{esc(BRAND.upper())}</b> · {short_date(date_iso)}\n{count}\nTap the outlet's name to read a story."]
        number = 0
        for section in dict.fromkeys(story["section"] or "More" for story in stories):
            lines = []
            for story in stories:
                if (story["section"] or "More") == section and story["id"] in keep:
                    number += 1
                    lines.append(_edition_story(number, story, title_budget, summaries.get(story["id"], "")))
            if lines:
                blocks.append("\n\n".join([f"<b><u>{esc(section.upper())}</u></b>", *lines]))
        stocks = edition.get("stocks") or []
        if edition["markets"]:
            blocks.append("\n".join(["<b><u>INDEXES</u></b> · last close", *tape_lines(edition["markets"]),
                                     *([] if stocks else ["Not financial advice."])]))
        if stocks:
            blocks.append("\n".join(["<b><u>STOCKS</u></b> · last price, 1-day move", *stock_lines(stocks),
                                     "Not financial advice."]))
        left = [f"+{hidden} more stories"] if hidden else []
        if summarised - set(summaries):
            left.append("every summary")
        if left:
            footer = f"{', '.join(left)}, the charts and the stock analysis".capitalize() + ": "
        else:
            footer = "Charts and the stock analysis: "
        blocks.append(footer + link(SITE_URL, SITE_SHORT))
        return "\n\n".join(blocks)

    def fits(text: str) -> bool:
        return visible_length(text) <= limit

    for title_budget in range(EDITION_TITLE, EDITION_MIN_TITLE - 1, -10):
        if fits(build(title_budget, {}, len(order))):
            break
    else:
        # Even short headlines do not all fit: list as many of the most reported stories as do.
        title_budget = EDITION_MIN_TITLE
        for shown in range(len(order) - 1, 0, -1):
            if fits(build(title_budget, {}, shown)):
                return build(title_budget, {}, shown), listed(shown)
        return build(title_budget, {}, 1), listed(1)
    summaries: dict[str, str] = {}
    for story in order:
        if story["id"] not in summarised:
            continue
        # A summary may make the footer one phrase shorter, never longer, so the room is a safe measure.
        room = limit - visible_length(build(title_budget, summaries, len(order))) - 1
        summary = fit_dek(story["dek"], min(room, EDITION_DEK), cut=False)
        if summary:
            summaries[story["id"]] = summary
    return build(title_budget, summaries, len(order)), listed(len(order))


def digest_post(stories: list[dict], markets: list[dict], date_iso: str, edition: dict | None = None,
                unlisted: frozenset[str] | set[str] = frozenset(), episodes: list[dict] = ()) -> dict:
    """The day's digest. Given the edition, Telegram gets the morning message instead of the caption.

    `sent` records the stories the message shows, and the `unlisted` ones on the same news as one of them, so
    that none is sent again: not as an alert, not in the next mornings' messages. `on_page` records the other
    stories the page had by then: they may lead a later morning, but they are not news enough for an alert."""
    post = {
        "id": f"digest-{date_iso}",
        "kind": "digest",
        "date": date_iso,
        "story_ids": [story["id"] for story in stories],
        "cards": [f"cards/{date_iso}/digest.png"] + [f"cards/{date_iso}/{story['id']}.png" for story in stories],
        "alts": [truncate(f"{BRAND} for {long_date(date_iso)}: " + "; ".join(s["title"] for s in stories), 400)]
        + [story_alt(story) for story in stories],
        "telegram": digest_telegram(stories, markets, date_iso),
        "x": digest_x(stories, date_iso),
        "threads": digest_threads(stories, date_iso),
        "instagram": digest_instagram(stories, markets, date_iso),
    }
    if edition:
        post["telegram_edition"] = morning_message(stories, edition, episodes)
        listed = {story["id"] for story in stories}
        words = [headline_words(story["title"]) for story in stories]
        same = {story["id"] for story in edition["stories"] if story["id"] in unlisted
                and any(same_news(headline_words(story["title"]), other) for other in words)}
        shown = [*stories, *(story for story in edition["stories"] if story["id"] in same - listed)]
        post["on_page"] = [sent_record(story) for story in edition["stories"] if story["id"] not in same | listed]
    else:
        shown = stories
    post["sent"] = [sent_record(story) for story in shown]
    return post


# --------------------------------------------------------------------------- Telegram bot replies


def _story_line(story: dict) -> str:
    extra = f" +{story['coverage'] - 1}" if story["coverage"] > 1 else ""
    return f"• {link(story['url'], truncate(story['title'], 120))} ({esc(story['source'])}{extra})"


def _list_reply(heading: str, stories: list[dict], footer: str = "") -> str:
    lines = [f"<b>{esc(heading)}</b>", ""] + [_story_line(story) for story in stories]
    if footer:
        lines += ["", footer]
    text = "\n".join(lines)
    while visible_length(text) > LIMITS["telegram_message"] and stories:
        stories = stories[:-1]
        text = "\n".join([f"<b>{esc(heading)}</b>", ""] + [_story_line(story) for story in stories])
    return text


def bot_replies(edition: dict) -> dict[str, str]:
    """Every fixed command's reply, pre-rendered, so the bot itself needs no logic or state."""
    stories = edition["stories"]
    date_label = short_date(edition["date"]) if edition["date"] else "today"
    section_names: dict[str, str] = {}
    for story in stories:
        section_names.setdefault(story["section_id"], story["section"])
    section_lines = [f"{command} {esc(section_names[section])}" for section, command in SECTION_COMMANDS.items()
                     if section in section_names]
    names = sorted({name for story in stories for name in outlet_names(story)}, key=str.lower)
    dated = f" ({date_label})" if edition["date"] else ""
    stocks = edition.get("stocks") or []
    tape_label = "index and stock prices" if stocks else "index moves"
    # /start is the welcome: three things to try and what is in today's edition. /help is the full list.
    start_text = "\n".join([
        f"<b>{esc(BRAND)}</b>",
        TAGLINE,
        "",
        "Start with one of these:",
        "/today the five most reported stories",
        "/find <i>word</i> search today's stories, for example /find nvidia",
        "/help every command",
        "",
        f"{len(stories)} stories from {len(names)} outlets in today's edition{esc(dated)}. "
        "Every headline links to the outlet that reported it.",
        "",
        f"The morning message at 08:00 Jakarta time: {link(CHANNEL_URL, CHANNEL_SHORT)}",
        f"The podcast: {link(PODCAST_URL, PODCAST_SHORT)}",
        f"Full edition: {link(SITE_URL, SITE_SHORT)}",
    ])
    help_blocks = [
        ["<b>Today</b>", "/today the five most reported stories", "/full every story in one message"],
        ["<b>Sections</b>", *section_lines] if section_lines else [],
        ["<b>Numbers and sources</b>", f"/tape {tape_label}", "/sources outlets in today's edition"],
        ["<b>Search</b>", "/find <i>word</i> search today's stories, for example /find nvidia"],
        ["<b>About</b>", "/about how stories are chosen", "/privacy what this bot stores"],
        [f"Daily channel: {link(CHANNEL_URL, CHANNEL_SHORT)}", f"Podcast: {link(PODCAST_URL, PODCAST_SHORT)}",
         f"Full edition: {link(SITE_URL, SITE_SHORT)}"],
    ]
    help_text = "\n\n".join(
        ["<b>" + esc(f"{BRAND} · commands") + "</b>"] + ["\n".join(block) for block in help_blocks if block]
    )
    replies = {
        "/start": start_text,
        "/help": help_text,
        "/today": _list_reply(
            f"{BRAND} · {date_label}", pick_digest(stories),
            esc("Markets: " + markets_line(edition["markets"])) if edition["markets"] else "",
        ),
        "/about": "\n".join([
            f"<b>How {esc(BRAND)} works</b>",
            "",
            f"The stories come from Morrow, the {esc(BRAND)} news page, which reads hundreds of headlines and merges "
            "coverage of the same story across outlets.",
            "",
            "• Selection is automated: the most widely reported stories come first.",
            "• Nothing is rewritten. Headlines belong to their outlets and every story links to them.",
            "• A number after an outlet, like +3, counts the other outlets that carried the same story.",
            "• Replies follow the latest edition, so /today changes when the paper does.",
            "",
            "Not financial advice.",
            "",
            f"{link(SITE_URL, 'Full edition')} · {link(REPO_URL, 'Source code')}",
        ]),
        "/privacy": "\n".join([
            "<b>Privacy</b>",
            "",
            "This bot has no database. It keeps no list of users and stores no messages: it reads the command "
            "you send, answers from today's public edition and keeps nothing afterwards.",
            "",
            "No sign-up and no ads. Story links go straight to the outlet; the bot adds nothing to them.",
            "",
            "Telegram carries the message, so Telegram's own privacy policy covers the app itself.",
            "",
            f"The code is public: {link(REPO_URL, 'github.com/juw12/morrow')}",
        ]),
    }
    if edition["date"] and stories:
        replies["/full"] = edition_telegram(edition)
    for section, command in SECTION_COMMANDS.items():
        section_stories = [story for story in ranked(stories) if story["section_id"] == section][:6]
        if section_stories:
            replies[command] = _list_reply(f"{section_names[section]} · {date_label}", section_stories)
    if edition["markets"]:
        tape = [f"<b>Tape · {date_label}</b>", "", "<b>Indexes</b> · last close", *tape_lines(edition["markets"])]
        if stocks:
            tape += ["", "<b>Stocks</b> · last price, 1-day move", *stock_lines(stocks)]
        replies["/tape"] = "\n".join([*tape, "", "Not financial advice."])
    replies["/sources"] = (
        f"<b>{len(stories)} stories from {len(names)} outlets · {date_label}</b>\n\n" + esc(", ".join(names))
    )
    return replies


def search_reply(stories: list[dict], query: str) -> str:
    words = [word for word in re.findall(r"[a-z0-9]+", query.lower()) if len(word) > 1]
    if not words:
        return "Send /find and a word, for example: /find nvidia"
    hits = []
    for story in ranked(stories):
        haystack = " ".join([story["title"], story["dek"], story["tag"], story["source"]]).lower()
        if all(word in haystack for word in words):
            hits.append(story)
    if not hits:
        return f"Nothing on “{esc(query.strip())}” in today's edition. Try /today."
    noun = "story" if len(hits) == 1 else "stories"
    return _list_reply(f"{len(hits)} {noun} on “{query.strip()}”", hits[:6])


# --------------------------------------------------------------------------- public feed


def public_feed(edition: dict, posts: list[dict]) -> dict:
    """What gets published as feed.json on the data branch: today's stories, posts and the bot's replies."""
    return {
        "brand": BRAND,
        "site": SITE_URL,
        "date": edition["date"],
        "updated": edition["updated"],
        "stats": {"stories": len(edition["stories"]), "outlets": outlet_total(edition["stories"])},
        "markets": edition["markets"],
        "stories": [
            {key: story[key] for key in (
                "id", "title", "url", "source", "section", "section_id", "tag", "dek",
                "published_iso", "coverage", "related", "is_lead", "order",
            )}
            for story in edition["stories"]
        ],
        "posts": posts,
        "bot": bot_replies(edition) if edition["date"] else {},
    }
