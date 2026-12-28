"""Morrow Brief: cards (1080 x 1350) for the social posts.

The cards are typographic: text only, in the Morrow palette, with the bundled Source Serif 4 and
Source Sans 3 fonts so a card looks the same on the Linux runner as on a desk.

Two more cards carry the outlets' own pictures, for Telegram only: the photo cover of the digest (a
grid of the day's stories, each numbered as in the message and credited to its outlet) and the photo
card of an alert. They are drawn only when the pictures could be fetched; the text cards always exist.
"""
from __future__ import annotations

import datetime as dt
from functools import lru_cache
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont, ImageOps

import social_feed as feed

WIDTH, HEIGHT = 1080, 1350
MARGIN = 88
FONT_DIR = Path(__file__).resolve().parent.parent / "assets" / "fonts"
FONT_FILES = {
    "serif_bold": "SourceSerif4-Semibold.ttf",
    "serif": "SourceSerif4-Regular.ttf",
    "serif_italic": "SourceSerif4-It.ttf",
    "sans": "SourceSans3-Regular.ttf",
    "sans_bold": "SourceSans3-Semibold.ttf",
}
PALETTE = {
    "paper": "#f7f6f2",
    "ink": "#14161a",
    "ink2": "#474c55",
    "ink3": "#646973",
    "accent": "#b4232c",
    "hairline": "#d9d5cc",
    "up": "#0b7a46",
    "down": "#c32a1f",
}
# Every colour that carries text or data, all drawn on the paper colour. The tests check each pair.
TEXT_COLOURS = ("ink", "ink2", "ink3", "accent", "up", "down")
HEADLINE_SIZES = (104, 96, 88, 80, 74, 68, 62, 56, 52)
HEADLINE_LEADING = 1.1
HEADLINE_LINES = 4  # a story headline is set smaller before it runs to a fifth line
HEADLINE_FILL_LINES = 5  # ... unless a fifth line is what fills the card
HEADLINE_FLOOR = 62  # ... but never smaller than this just to save a line
DEK_SIZES = (46, 42, 38)  # the summary is set as large as its whole sentences allow
DEK_LEADING = 1.36
DEK_GAP = 34  # between the headline and the summary
DEK_BUDGET = 260  # characters of summary a card carries at most
ACCENT_BAR = 20  # the full-bleed bar at the top edge: what marks a card as Morrow Brief at grid size
COVER_LEAD_SIZES = (88, 80, 74, 68, 62, 56, 50, 46)
COVER_ROW_SIZES = (42, 40, 38, 36, 34, 32, 30)
COVER_ROW_LEADING = 1.16
COVER_ROW_PAD = 14  # between a rule and the row's text, above and below
COVER_ROW_META = 32  # the section and outlet line under a row's headline
COVER_ROW_META_SIZE = 22
COVER_LEAD_RATIO = 1.6  # the lead stays at least this much larger than the rows under it


def rgb(name: str) -> tuple[int, int, int]:
    value = PALETTE[name].lstrip("#")
    return tuple(int(value[index:index + 2], 16) for index in (0, 2, 4))


def _channel(value: int) -> float:
    scaled = value / 255
    return scaled / 12.92 if scaled <= 0.03928 else ((scaled + 0.055) / 1.055) ** 2.4


def contrast_ratio(foreground: str, background: str = "paper") -> float:
    """WCAG contrast ratio between two palette colours."""
    def luminance(name: str) -> float:
        red, green, blue = (_channel(value) for value in rgb(name))
        return 0.2126 * red + 0.7152 * green + 0.0722 * blue

    lighter, darker = sorted((luminance(foreground), luminance(background)), reverse=True)
    return (lighter + 0.05) / (darker + 0.05)


@lru_cache(maxsize=None)
def font(role: str, size: int) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(str(FONT_DIR / FONT_FILES[role]), size)


def text_width(text: str, face: ImageFont.FreeTypeFont, tracking: float = 0) -> float:
    return face.getlength(text) + tracking * max(len(text) - 1, 0)


def wrap(text: str, face: ImageFont.FreeTypeFont, max_width: float) -> list[str]:
    lines: list[str] = []
    current = ""
    for word in text.split():
        candidate = f"{current} {word}".strip()
        if current and face.getlength(candidate) > max_width:
            lines.append(current)
            current = word
        else:
            current = candidate
    if current:
        lines.append(current)
    return lines


def clamp_lines(lines: list[str], max_lines: int, face: ImageFont.FreeTypeFont, max_width: float) -> list[str]:
    """Keep at most max_lines, ending the last kept line with an ellipsis if text was dropped."""
    if len(lines) <= max_lines:
        return lines
    kept = lines[:max_lines]
    last = kept[-1].rstrip(" ,;:-")
    while last and face.getlength(last + "…") > max_width:
        last = last.rsplit(" ", 1)[0] if " " in last else last[:-1]
    kept[-1] = last.rstrip(" ,;:-") + "…"
    return kept


def fit_line(text: str, face: ImageFont.FreeTypeFont, max_width: float, tracking: float = 0) -> str:
    """Shorten a single line until it fits, ending with an ellipsis. For outlet-supplied names and labels."""
    if text_width(text, face, tracking) <= max_width:
        return text
    while text and text_width(text.rstrip(" ,;:-·") + "…", face, tracking) > max_width:
        text = text.rsplit(" ", 1)[0] if " " in text else text[:-1]
    return text.rstrip(" ,;:-·") + "…"


class Canvas:
    """A page with a small text API. Records what it draws so the tests can check the layout."""

    def __init__(self) -> None:
        self.image = Image.new("RGB", (WIDTH, HEIGHT), rgb("paper"))
        self.draw = ImageDraw.Draw(self.image)
        self.boxes: list[dict] = []

    def text(self, xy, text, role, size, colour, tracking: float = 0, anchor: str = "left", name: str = "") -> float:
        """Draw one line with its top at xy[1]. Returns the line's width."""
        face = font(role, size)
        width = text_width(text, face, tracking)
        left = xy[0] if anchor == "left" else xy[0] - width
        if tracking:
            cursor = left
            for char in text:
                self.draw.text((cursor, xy[1]), char, font=face, fill=rgb(colour))
                cursor += face.getlength(char) + tracking
        else:
            self.draw.text((left, xy[1]), text, font=face, fill=rgb(colour))
        self.boxes.append({
            "name": name or text[:24],
            "left": left,
            "right": left + width,
            "top": xy[1],
            "bottom": xy[1] + size * 1.2,
            "colour": colour,
        })
        return width

    def block(self, xy, lines, role, size, colour, leading: float, name: str = "") -> float:
        """Draw wrapped lines. Returns the y just below the block."""
        y = xy[1]
        for line in lines:
            self.text((xy[0], y), line, role, size, colour, name=name)
            y += size * leading
        return y

    def rule(self, y: float, colour: str = "hairline", weight: int = 2, left: float = MARGIN, right: float = WIDTH - MARGIN):
        self.draw.rectangle([left, y, right, y + weight - 1], fill=rgb(colour))

    def triangle(self, x: float, y: float, size: float, direction: str, colour: str) -> None:
        if direction == "up":
            points = [(x, y + size), (x + size, y + size), (x + size / 2, y)]
        elif direction == "down":
            points = [(x, y), (x + size, y), (x + size / 2, y + size)]
        else:
            points = [(x, y + size * 0.4), (x + size, y + size * 0.4), (x + size, y + size * 0.6), (x, y + size * 0.6)]
        self.draw.polygon(points, fill=rgb(colour))

    def metrics(self, **extra) -> dict:
        return {
            "size": self.image.size,
            "colours": sorted({box["colour"] for box in self.boxes}),
            "min_left": min(box["left"] for box in self.boxes),
            "max_right": max(box["right"] for box in self.boxes),
            "max_bottom": max(box["bottom"] for box in self.boxes),
            **extra,
        }

    def photo(self, box: tuple[int, int, int, int], picture: Image.Image) -> None:
        """Fill the box with the picture, cropped around a point a little above its centre."""
        left, top, right, bottom = box
        fitted = ImageOps.fit(picture.convert("RGB"), (right - left, bottom - top), Image.LANCZOS, centering=(0.5, 0.4))
        self.image.paste(fitted, (left, top))

    def shade(self, box: tuple[int, int, int, int], strongest: int = 235) -> None:
        """Darken the box from nothing at its top to `strongest` (of 255) at its bottom, for text on a picture."""
        left, top, right, bottom = box
        height = bottom - top
        ramp = Image.new("L", (1, height))
        ramp.putdata([round(strongest * (row / max(height - 1, 1)) ** 0.5) for row in range(height)])
        self.image.paste(Image.new("RGB", (right - left, height), (0, 0, 0)), (left, top), ramp.resize((right - left, height)))

    def save(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        if path.suffix.lower() in (".jpg", ".jpeg"):
            # A card with photographs: as a PNG it would be several megabytes.
            self.image.save(path, format="JPEG", quality=88, optimize=True)
        else:
            self.image.save(path, format="PNG", optimize=True)


def _date_label(date_iso: str) -> str:
    day = dt.date.fromisoformat(date_iso)
    return f"{day:%a} {day.day} {day:%b} {day.year}".upper()


def _masthead(canvas: Canvas, date_iso: str) -> float:
    """Accent bar on the top edge, wordmark left, date right, a double rule under both. Returns the y below it."""
    canvas.draw.rectangle([0, 0, WIDTH, ACCENT_BAR - 1], fill=rgb("accent"))
    canvas.text((MARGIN, 84), feed.BRAND, "serif_bold", 50, "ink", name="wordmark")
    canvas.text((WIDTH - MARGIN, 104), _date_label(date_iso), "sans_bold", 24, "ink3", tracking=2.5,
                anchor="right", name="date")
    canvas.rule(168, "ink", 5)
    canvas.rule(180, "ink", 1)
    return 181


def _footer(canvas: Canvas, right_text: str) -> None:
    canvas.rule(HEIGHT - 150, "hairline", 2)
    site_width = canvas.text((MARGIN, HEIGHT - 122), feed.SITE_SHORT, "sans_bold", 27, "ink2", name="site")
    right_text = fit_line(right_text, font("sans", 27), WIDTH - 2 * MARGIN - site_width - 48)
    canvas.text((WIDTH - MARGIN, HEIGHT - 122), right_text, "sans", 27, "ink3", anchor="right", name="footer_right")


def _fit_headline(title: str, max_width: float, max_height: float, sizes: tuple[int, ...] = HEADLINE_SIZES,
                  prefer_lines: int = 0, floor: int = 0) -> tuple[int, list[str]]:
    """The largest size at which the whole headline fits. With prefer_lines, a size no smaller than
    `floor` that keeps the headline to that many lines wins over a larger one that needs more."""
    fitting = []
    for size in sizes:
        face = font("serif_bold", size)
        lines = wrap(title, face, max_width)
        if len(lines) * size * HEADLINE_LEADING <= max_height and all(face.getlength(line) <= max_width for line in lines):
            fitting.append((size, lines))
    if fitting:
        compact = [item for item in fitting if len(item[1]) <= prefer_lines and item[0] >= floor]
        return compact[0] if compact else fitting[0]
    size = sizes[-1]
    face = font("serif_bold", size)
    max_lines = max(int(max_height // (size * HEADLINE_LEADING)), 1)
    return size, clamp_lines(wrap(title, face, max_width), max_lines, face, max_width)


def _coverage_block(canvas: Canvas, story: dict, top: float) -> None:
    """The card's signature: how many outlets reported the story, and which."""
    inner_width = WIDTH - 2 * MARGIN
    names = feed.outlet_names(story)
    if story["coverage"] <= 1:
        canvas.text((MARGIN, top + 8), "SOURCE", "sans_bold", 24, "ink3", tracking=3, name="coverage_label")
        source = fit_line(story["source"], font("serif_bold", 58), inner_width)
        canvas.text((MARGIN, top + 46), source, "serif_bold", 58, "ink", name="coverage_names")
        return
    numeral = str(story["coverage"])
    numeral_width = canvas.text((MARGIN, top - 26), numeral, "serif_bold", 150, "accent", name="coverage_numeral")
    text_left = MARGIN + numeral_width + 34
    canvas.text((text_left, top + 8), "OUTLETS REPORTED THIS", "sans_bold", 26, "ink3", tracking=3,
                name="coverage_label")
    face = font("sans", 34)
    listing = ", ".join(names) if len(names) > 1 else f"First: {story['source']}"
    hidden = story["coverage"] - len(names)
    if len(names) > 1 and hidden > 0:
        listing += f" +{hidden}"
    lines = clamp_lines(wrap(listing, face, WIDTH - MARGIN - text_left), 2, face, WIDTH - MARGIN - text_left)
    canvas.block((text_left, top + 52), lines, "sans", 34, "ink2", 1.25, name="coverage_names")
    assert inner_width > 0


def _fit_summary(parts: list[str], max_width: float, max_height: float) -> tuple[int, list[str]]:
    """Whole sentences only: as many as fit, then the largest size they fit at. No sentence is ever cut."""
    for count in range(len(parts), 0, -1):
        text = " ".join(parts[:count])
        for size in DEK_SIZES:
            face = font("serif", size)
            lines = wrap(text, face, max_width)
            fits_height = len(lines) * size * DEK_LEADING <= max_height
            if fits_height and all(face.getlength(line) <= max_width for line in lines):
                return size, lines
    return DEK_SIZES[-1], []


def _fit_story(title: str, parts: list[str], max_width: float, max_height: float):
    """Headline and summary set so the least space is left empty above the outlet count.

    Every headline size down to HEADLINE_FLOOR is tried with the summary that fits under it. A card
    that keeps a summary beats one that drops it; after that the fullest card wins. Returns None
    when no size holds the whole headline, and the caller falls back to the older rules."""
    best = None
    for size in HEADLINE_SIZES:
        if size < HEADLINE_FLOOR:
            continue
        face = font("serif_bold", size)
        lines = wrap(title, face, max_width)
        height = len(lines) * size * HEADLINE_LEADING
        if len(lines) > HEADLINE_FILL_LINES or height > max_height:
            continue
        if any(face.getlength(line) > max_width for line in lines):
            continue
        dek_size, dek_lines = DEK_SIZES[-1], []
        if parts:
            dek_size, dek_lines = _fit_summary(parts, max_width, max_height - height - DEK_GAP)
        used = height + (DEK_GAP + len(dek_lines) * dek_size * DEK_LEADING if dek_lines else 0)
        rank = (bool(dek_lines) or not parts, used, size)
        if best is None or rank > best[0]:
            best = (rank, size, lines)
    return (best[1], best[2]) if best else None


def render_story_card(story: dict, date_iso: str, path: Path | None = None) -> dict:
    """One story: kicker, headline, summary, and the outlet count as the signature element."""
    canvas = Canvas()
    inner_width = WIDTH - 2 * MARGIN
    y = _masthead(canvas, date_iso) + 54
    kicker = " · ".join(part for part in (story["section"], story["tag"]) if part).upper()
    if kicker:
        kicker = fit_line(kicker, font("sans_bold", 28), inner_width, 3)
        canvas.text((MARGIN, y), kicker, "sans_bold", 28, "accent", tracking=3, name="kicker")
        y += 62

    coverage_top = HEIGHT - 150 - 178
    content_limit = coverage_top - 60
    # The same rule as the captions: whole sentences, and an outlet's cut-off fragment is left out.
    parts = feed.sentences(feed.fit_dek(story["dek"], DEK_BUDGET, cut=False))
    smallest = font("serif", DEK_SIZES[-1])
    reserve = 0.0
    if parts:
        reserve = DEK_GAP + len(wrap(parts[0], smallest, inner_width)) * DEK_SIZES[-1] * DEK_LEADING
    size, lines = _fit_headline(story["title"], inner_width, content_limit - y - reserve,
                                prefer_lines=HEADLINE_LINES, floor=HEADLINE_FLOOR)
    if not parts or size < HEADLINE_FLOOR:
        # A long headline gets the room before the summary does, and a card with no summary gives
        # the headline one more line before it is set smaller.
        size, lines = _fit_headline(story["title"], inner_width, content_limit - y,
                                    prefer_lines=HEADLINE_LINES + (0 if parts else 1), floor=HEADLINE_FLOOR)
    filled = _fit_story(story["title"], parts, inner_width, content_limit - y)
    if filled:
        size, lines = filled
    y = canvas.block((MARGIN, y), lines, "serif_bold", size, "ink", HEADLINE_LEADING, name="headline")
    dek_size, dek_lines = _fit_summary(parts, inner_width, content_limit - y - DEK_GAP)
    if dek_lines:
        y = canvas.block((MARGIN, y + DEK_GAP), dek_lines, "serif", dek_size, "ink2", DEK_LEADING, name="dek")
    content_bottom = y

    canvas.rule(coverage_top - 34, "hairline", 2)
    _coverage_block(canvas, story, coverage_top)
    _footer(canvas, f"Headline: {story['source']}")
    if path:
        canvas.save(path)
    return canvas.metrics(
        headline_size=size,
        headline_lines=len(lines),
        dek_size=dek_size,
        dek_lines=len(dek_lines),
        dek_text=" ".join(dek_lines),
        overlaps=content_bottom > coverage_top - 34,
        slack=round(max(content_limit - content_bottom, 0)),
    )


def render_cover_card(stories: list[dict], markets: list[dict], date_iso: str, outlet_count: int,
                      path: Path | None = None) -> dict:
    """The digest cover: the lead story set large, the rest as a numbered list, the market tape below."""
    canvas = Canvas()
    inner_width = WIDTH - 2 * MARGIN
    lead, rest = stories[0], stories[1:]
    tape_height = 132 if markets else 0
    list_bottom = HEIGHT - 150 - tape_height - 16
    text_left = MARGIN + 64
    row_width = WIDTH - MARGIN - text_left

    # The lead: kicker, then the headline as large as the space above the list allows.
    y = _masthead(canvas, date_iso) + 50
    outlets = f"{lead['coverage']} OUTLETS" if lead["coverage"] > 1 else lead["source"].upper()
    kicker = " · ".join(part for part in ("THE LEAD", lead["section"].upper(), outlets) if part)
    kicker = fit_line(kicker, font("sans_bold", 26), inner_width, 3)
    canvas.text((MARGIN, y), kicker, "sans_bold", 26, "accent", tracking=3, name="lead_kicker")
    y += 58

    # Each row is as tall as its own headline needs. Nothing is cut if any size avoids it. After that
    # the rows are set as large as they can be while the lead stays clearly larger (COVER_LEAD_RATIO);
    # when no size keeps that ratio, the size that leaves the lead largest wins.
    lead_title = " ".join(lead["title"].split())
    best = None
    for size in COVER_ROW_SIZES:
        face = font("serif_bold", size)
        rows = []
        for story in rest:
            lines = clamp_lines(wrap(story["title"], face, row_width), 2, face, row_width)
            height = 2 * COVER_ROW_PAD + len(lines) * size * COVER_ROW_LEADING + COVER_ROW_META
            rows.append((story, lines, height))
        top = list_bottom - sum(height for _, _, height in rows)
        fitted_size, fitted_lines = _fit_headline(lead["title"], inner_width, top - 30 - y, COVER_LEAD_SIZES)
        rows_whole = all(" ".join(lines) == " ".join(story["title"].split()) for story, lines, _ in rows)
        balanced = fitted_size >= COVER_LEAD_RATIO * size
        rank = (" ".join(fitted_lines) == lead_title, rows_whole, balanced, size if balanced else fitted_size)
        if best is None or rank > best[0]:
            best = (rank, size, rows, top, fitted_size, fitted_lines)
    (lead_whole, rows_whole, _, _), title_size, rows, rows_top, lead_size, lead_lines = best
    clipped = not (lead_whole and rows_whole)

    lead_bottom = canvas.block((MARGIN, y), lead_lines, "serif_bold", lead_size, "ink", HEADLINE_LEADING,
                               name="lead_title")
    overlaps = lead_bottom > rows_top

    y = rows_top
    for number, (story, lines, height) in enumerate(rows, 2):
        canvas.rule(y, "hairline", 2)
        row_top = y + COVER_ROW_PAD
        canvas.text((MARGIN, row_top - 6), str(number), "serif_bold", 48, "accent", name=f"numeral_{number}")
        bottom = canvas.block((text_left, row_top), lines, "serif_bold", title_size, "ink", COVER_ROW_LEADING,
                              name=f"title_{number}")
        outlets = f"{story['coverage']} OUTLETS" if story["coverage"] > 1 else story["source"].upper()
        meta = " · ".join(part for part in (story["section"].upper(), outlets) if part)
        meta = fit_line(meta, font("sans_bold", COVER_ROW_META_SIZE), row_width, 2)
        canvas.text((text_left, bottom + 4), meta, "sans_bold", COVER_ROW_META_SIZE, "ink3", tracking=2,
                    name=f"meta_{number}")
        y += height

    if markets:
        canvas.rule(y, "ink", 2)
        shown = markets[:4]
        column = inner_width / len(shown)
        for index, quote in enumerate(shown):
            left = MARGIN + index * column
            colour = quote["dir"] if quote["dir"] in ("up", "down") else "ink2"
            name = fit_line(quote["name"].upper(), font("sans_bold", 22), column - 20, 1.5)
            canvas.text((left, y + 22), name, "sans_bold", 22, "ink3", tracking=1.5,
                        name=f"quote_name_{index}")
            canvas.triangle(left, y + 70, 22, quote["dir"], colour)
            canvas.text((left + 32, y + 56), f"{quote['pct']:.2f}%", "sans_bold", 40, colour, name=f"quote_pct_{index}")

    count_word = {3: "Three", 4: "Four", 5: "Five", 6: "Six"}.get(len(stories), str(len(stories)))
    _footer(canvas, f"{count_word} stories, read across {outlet_count} outlets")
    if path:
        canvas.save(path)
    return canvas.metrics(rows=len(stories), lead_size=lead_size, lead_lines=len(lead_lines),
                          title_size=title_size, clipped=clipped, overlaps=overlaps)


PHOTO_GRIDS = {6: (2, 3), 4: (2, 2), 3: (1, 3), 2: (1, 2)}  # tiles: (columns, rows)
PHOTO_GRID_MARGIN = 56
PHOTO_GRID_GAP = 20
PHOTO_TITLE_SIZES = {6: (30, 28, 26, 24), 4: (38, 34, 30), 3: (44, 40, 36), 2: (50, 46, 42)}
PHOTO_TITLE_LINES = {6: 3, 4: 4, 3: 3, 2: 4}
PHOTO_WHITE = (255, 255, 255)
STORY_PHOTO_HEIGHT = 430
STORY_PHOTO_SIZES = (74, 68, 62, 56, 52, 46, 42)


def render_photo_cover(tiles: list[dict], date_iso: str, story_count: int, outlet_count: int,
                       path: Path | None = None) -> dict:
    """The digest's photo cover: the outlets' pictures in a grid, one tile per story.

    A tile is {"number", "title", "source", "picture"}: the story's number in the message, its headline,
    the outlet the picture and headline belong to, and the picture as a PIL image. 6, 4, 3 or 2 tiles."""
    columns, rows = PHOTO_GRIDS[len(tiles)]
    canvas = Canvas()
    y = _masthead(canvas, date_iso) + 34
    kicker = fit_line("TODAY IN PICTURES · THE NUMBERS ARE THE STORIES BELOW", font("sans_bold", 24),
                      WIDTH - 2 * MARGIN, 2.5)
    canvas.text((MARGIN, y), kicker, "sans_bold", 24, "accent", tracking=2.5, name="photo_kicker")
    grid_top = y + 58
    grid_bottom = HEIGHT - 150 - 26
    tile_width = (WIDTH - 2 * PHOTO_GRID_MARGIN - (columns - 1) * PHOTO_GRID_GAP) // columns
    tile_height = (grid_bottom - grid_top - (rows - 1) * PHOTO_GRID_GAP) // rows
    pad = 18
    boxes = []
    clipped = False
    for index, tile in enumerate(tiles):
        left = PHOTO_GRID_MARGIN + (index % columns) * (tile_width + PHOTO_GRID_GAP)
        top = grid_top + (index // columns) * (tile_height + PHOTO_GRID_GAP)
        box = (left, top, left + tile_width, top + tile_height)
        boxes.append(box)
        canvas.photo(box, tile["picture"])
        canvas.shade((left, top + tile_height // 4, left + tile_width, top + tile_height))

        # Headline in white on the darkened lower part, with the outlet's name under it.
        text_width_max = tile_width - 2 * pad
        title = " ".join(tile["title"].split())
        for size in PHOTO_TITLE_SIZES[len(tiles)]:
            face = font("serif_bold", size)
            lines = wrap(title, face, text_width_max)
            if len(lines) <= PHOTO_TITLE_LINES[len(tiles)]:
                break
        if len(lines) > PHOTO_TITLE_LINES[len(tiles)]:
            lines = clamp_lines(lines, PHOTO_TITLE_LINES[len(tiles)], face, text_width_max)
            clipped = True
        credit_face = font("sans_bold", 20)
        credit = fit_line(tile["source"].upper(), credit_face, text_width_max, 1.5)
        line_height = size * 1.14
        text_top = top + tile_height - pad - 26 - 8 - len(lines) * line_height
        for line_index, line in enumerate(lines):
            canvas.draw.text((left + pad, text_top + line_index * line_height), line, font=face, fill=PHOTO_WHITE)
        cursor = left + pad
        for char in credit:
            canvas.draw.text((cursor, top + tile_height - pad - 24), char, font=credit_face, fill=(226, 226, 226))
            cursor += credit_face.getlength(char) + 1.5

        # The story's number in the message, on the accent colour.
        if tile.get("number"):
            label = str(tile["number"])
            number_face = font("sans_bold", 30)
            badge_width = max(52, round(number_face.getlength(label)) + 28)
            canvas.draw.rectangle([left, top, left + badge_width, top + 50], fill=rgb("accent"))
            canvas.draw.text((left + (badge_width - number_face.getlength(label)) / 2, top + 6), label,
                             font=number_face, fill=rgb("paper"))

    _footer(canvas, f"{story_count} stories, read across {outlet_count} outlets")
    if path:
        canvas.save(path)
    return canvas.metrics(tiles=len(tiles), boxes=boxes, clipped=clipped, grid_bottom=grid_bottom)


def render_story_photo_card(story: dict, picture: Image.Image, date_iso: str, path: Path | None = None) -> dict:
    """One story with the outlet's picture: picture, kicker, headline, and the outlet count underneath."""
    canvas = Canvas()
    inner_width = WIDTH - 2 * MARGIN
    photo_top = _masthead(canvas, date_iso) + 40
    photo_box = (MARGIN, photo_top, WIDTH - MARGIN, photo_top + STORY_PHOTO_HEIGHT)
    canvas.photo(photo_box, picture)
    y = photo_box[3] + 36
    kicker = " · ".join(part for part in (story["section"], story["tag"]) if part).upper()
    if kicker:
        kicker = fit_line(kicker, font("sans_bold", 28), inner_width, 3)
        canvas.text((MARGIN, y), kicker, "sans_bold", 28, "accent", tracking=3, name="kicker")
        y += 56
    coverage_top = HEIGHT - 150 - 178
    content_limit = coverage_top - 50
    size, lines = _fit_headline(story["title"], inner_width, content_limit - y, STORY_PHOTO_SIZES)
    content_bottom = canvas.block((MARGIN, y), lines, "serif_bold", size, "ink", HEADLINE_LEADING, name="headline")
    canvas.rule(coverage_top - 34, "hairline", 2)
    _coverage_block(canvas, story, coverage_top)
    _footer(canvas, f"Picture and headline: {story['source']}")
    if path:
        canvas.save(path)
    return canvas.metrics(
        headline_size=size,
        headline_lines=len(lines),
        photo_box=photo_box,
        clipped=" ".join(lines) != " ".join(story["title"].split()),
        overlaps=content_bottom > coverage_top - 34,
    )


AVATAR_SIZE = 640
AVATAR_SAFE_RADIUS = 250  # Telegram shows the picture in a circle; everything drawn stays inside this


def render_avatar(path: Path | None = None) -> Image.Image:
    """The profile picture: the Bits & Tickers mark, four bars on near-black with the last one in red.

    The same drawing as the podcast's icon, kept well inside the circle the apps crop to."""
    scale = 4  # drawn large and reduced, so the round corners are smooth
    size = AVATAR_SIZE * scale
    image = Image.new("RGB", (size, size), (27, 26, 23))
    draw = ImageDraw.Draw(image)

    def bar(left: float, top: float, right: float, bottom: float, radius: float, colour: tuple) -> None:
        # Coordinates on the icon's own 256 grid, brought in towards the centre.
        box = [(128 + (value - 128) * 0.70) * size / 256 for value in (left, top, right, bottom)]
        draw.rounded_rectangle(box, radius=radius * 0.70 * size / 256, fill=colour)

    for left, top in ((32, 152), (84, 116), (136, 140)):
        bar(left, top, left + 38, 208, 9, (244, 241, 234))
    bar(188, 48, 226, 208, 9, (226, 74, 45))
    bar(32, 216, 226, 226, 5, (142, 140, 134))
    image = image.resize((AVATAR_SIZE, AVATAR_SIZE), Image.LANCZOS)
    if path is not None:
        path.parent.mkdir(parents=True, exist_ok=True)
        image.save(path)
    return image


def render_post_cards(post: dict, edition: dict, out_dir: Path) -> list[Path]:
    """Render the cards a post needs. A card that already exists is left alone, so it never changes."""
    by_id = {story["id"]: story for story in edition["stories"]}
    stories = [by_id[story_id] for story_id in post["story_ids"] if story_id in by_id]
    written: list[Path] = []
    for relative in post["cards"]:
        path = out_dir / relative
        if path.exists():
            continue
        if path.stem == "digest":
            render_cover_card(stories, edition["markets"], post["date"], feed.outlet_total(edition["stories"]), path)
        elif path.stem in by_id:
            render_story_card(by_id[path.stem], post["date"], path)
        else:
            continue
        written.append(path)
    return written
