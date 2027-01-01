"""Minimal HTML article extractor for Reason Analyzer.

Keeps the article body (title, standfirst, headings, paragraphs, list items, and
pull quotes that are not already in the body). Drops navigation, menus, share
buttons, subscribe prompts, footers, author-biography blocks, related-content
rails, cookie/consent banners, and other page chrome.
"""
from __future__ import annotations

import os, re
from collections import OrderedDict
from html import unescape

from bs4 import BeautifulSoup, NavigableString, Tag

ENDSECTION_MARK = "[[[ENDSECTION]]]"

DROP_TAGS = {
    "script", "style", "noscript", "svg", "form", "button", "nav", "footer",
    "template", "iframe", "object", "picture", "source", "img",
}

DROP_SELECTORS = [
    "header.Page-header", "#menu", ".Page-header", ".PageFooter", "footer",
    ".global-navigation", "share-buttons", ".share-buttons", ".StickyToolbar",
    "sticky-toolbar-desktop", "subscribe-side-rail", ".subscribe-form",
    ".subscription-module-inline-wrapper", ".subscription-basic",
    "[class*='cookie-banner']", "[id*='onetrust']", "[class*='onetrust']",
    "[class*='consent-banner']", "[aria-label='cookie']",
    ".ReadingExperience-afterArticleBody", ".ContactList",
    "[aria-label='Author Information']", ".email-share-modal", ".Page-skipNav",
    "ai-summary", ".RelatedContent", ".related-content", ".recommended",
    "[class*='RelatedArticle']", "[class*='MoreFrom']", ".Promo-content_inline",
    ".heroAnimatedPanel_subTopicLink", ".heroAnimatedPanel_image_wrapper",
    ".heroAnimatedPanel_image", ".mediaWrapper > .heroAnimatedPanel_image_wrapper",
]

BODY_SELECTORS = [
    ".page_content .column",
    ".page_content",
    ".ReadingExperience-articleBody",
    "article .richtext-content",
    ".richtext-content.RichTextElements",
    "article .article-body",
    "article .ArticleBody",
    "[itemprop='articleBody']",
    "article",
    "main .richtext-content",
    "main[role='main']",
    "main",
]

TITLE_SELECTORS = [
    ".heroAnimatedPanel_title",
    "publication-hero h1",
    "article h1",
    ".ArticleHeader h1",
    "h1",
    "meta[property='og:title']",
    "title",
]

AUTHOR_SELECTORS = [
    ".heroAnimatedPanel_details .authors",
    ".authors",
    ".authorBy",
    "[rel='author']",
    "meta[name='author']",
    "meta[property='article:author']",
]

DATE_SELECTORS = [
    ".heroAnimatedPanel_details .date time",
    ".date time",
    "time[datetime]",
    "time",
    "meta[property='article:published_time']",
    "meta[name='date']",
]


def _norm(s: str) -> str:
    s = unescape(s or "")
    s = s.replace("\xa0", " ").replace("&#160;", " ")
    s = s.replace("––", "—").replace("—", "—")
    s = re.sub(r"[ \t]+", " ", s)
    s = re.sub(r"\s+,", ",", s)
    return s.strip()


def _plain(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", (s or "").lower()).strip()


def _text(el) -> str:
    if el is None:
        return ""
    if isinstance(el, NavigableString):
        return _norm(str(el))
    return _norm(el.get_text(" ", strip=True))


def _attr(el, name):
    if el is None:
        return ""
    return _norm(el.get(name) or "")


_NAV_NAMES = re.compile(r"(?:^|[\s_-])(nav|menu|dropdown|megamenu|navbar|submenu)(?:$|[\s_-])", re.I)

def _in_chrome(el):
    """True when a heading sits in navigation, a menu, or a hidden block."""
    for parent in [el] + list(el.parents):
        if getattr(parent, "name", None) in ("nav", "header", "footer"):
            return True
        if not hasattr(parent, "get"):
            continue
        role = (parent.get("role") or "").lower()
        if role in ("navigation", "menu", "menubar"):
            return True
        if str(parent.get("aria-hidden") or "").lower() == "true":
            return True
        if parent.get("hidden") is not None:
            return True
        blob = " ".join(parent.get("class") or []) + " " + (parent.get("id") or "")
        if _NAV_NAMES.search(blob):
            return True
    return False

def _title_words(text):
    return {w for w in re.findall(r"[a-z0-9]+", (text or "").lower()) if len(w) > 2}

def _trim_site_suffix(title):
    title = (title or "").strip()
    return re.sub(r"\s+[|\-–—]\s+[^|\-–—]{2,40}$", "", title).strip() or title

def page_title(soup):
    """Pick the page title from a content heading, not from a menu label."""
    page_title_text = ""
    if soup.title:
        page_title_text = _text(soup.title)
    og = soup.select_one("meta[property='og:title']")
    og_title = _meta_content(og) if og is not None else ""
    target = _title_words(og_title or page_title_text)
    heads = []
    for h in soup.find_all("h1"):
        if _in_chrome(h):
            continue
        text = _text(h)
        if text:
            heads.append(text)
    if heads:
        scored = []
        for text in heads:
            words = _title_words(text)
            overlap = len(words & target) if target else 0
            scored.append((overlap, len(words), text))
        scored.sort(reverse=True)
        if scored[0][0] > 0 or not target:
            return scored[0][2]
        return scored[0][2]
    return _trim_site_suffix(og_title or page_title_text)

def _first(soup, selectors):
    for sel in selectors:
        el = soup.select_one(sel)
        if el:
            return el
    return None


def _meta_content(el):
    if el is None:
        return ""
    if el.name == "meta":
        return _norm(el.get("content") or "")
    return _text(el)


def readable_date(raw) -> str:
    """Turn an ISO timestamp into a readable date. Leave other date text alone."""
    text = (raw or "").strip()
    m = re.match(r"^(\d{4})-(\d{2})-(\d{2})(?:[T\s].*)?$", text)
    if not m:
        return text
    months = "January February March April May June July August September October November December".split()
    month = int(m.group(2))
    if not 1 <= month <= 12:
        return text
    return f"{months[month - 1]} {int(m.group(3))}, {m.group(1)}"


def visible_date(el) -> str:
    if el is None:
        return ""
    if el.name == "meta":
        return readable_date(_norm(el.get("content") or ""))
    # prefer the time element's own text, not a parent "Article … 8 MIN read" wrapper
    if el.name != "time":
        inner = el.find("time")
        if inner:
            el = inner
    stamp = el.get("datetime") if el.name == "time" else ""
    return readable_date(stamp or _text(el))


def is_duplicate(text, pool):
    n = _plain(text)
    if len(n) < 40:
        return False
    for p in pool:
        q = _plain(p)
        if not q:
            continue
        if n == q or (len(n) >= 40 and (n in q or q in n)):
            return True
    return False


def _decompose_chrome(soup, excluded):
    for tag in list(soup.find_all(list(DROP_TAGS))):
        name = tag.name or ""
        # keep time/text containers; images already dropped
        label = {
            "nav": "navigation and menus",
            "footer": "the page footer",
            "form": "subscribe prompts",
            "button": "share buttons",
        }.get(name)
        if label:
            excluded[label] = excluded.get(label, 0) + 1
        tag.decompose()
    for sel in DROP_SELECTORS:
        for el in list(soup.select(sel)):
            label = _exclusion_label(sel, el)
            if label:
                excluded[label] = excluded.get(label, 0) + 1
            el.decompose()


def _exclusion_label(sel, el):
    cls = " ".join(el.get("class") or [])
    blob = (sel + " " + cls + " " + (el.get("aria-label") or "")).lower()
    if any(k in blob for k in ("nav", "menu", "header")):
        return "navigation and menus"
    if "footer" in blob:
        return "the page footer"
    if any(k in blob for k in ("share", "email-share")):
        return "share buttons"
    if any(k in blob for k in ("subscribe", "subscription")):
        return "subscribe prompts"
    if any(k in blob for k in ("cookie", "consent", "onetrust")):
        return "cookie and consent notices"
    if any(k in blob for k in ("contactlist", "author information", "author bio")):
        return "author biographies"
    if "afterarticle" in blob:
        # the after-body rail may be author bios, related links, or both
        el_txt = " ".join((el.get("aria-label") or "", el.get_text(" ", strip=True)[:400])).lower()
        if any(k in el_txt for k in ("author", "managing director", "partner", "contact")) and not any(
            k in el_txt for k in ("related", "recommended", "more from")
        ):
            return "author biographies"
        if any(k in el_txt for k in ("related", "recommended", "more from")):
            return "related content"
        return "author biographies"
    if any(k in blob for k in ("related", "recommended", "morefrom")):
        return "related content"
    if any(k in blob for k in ("sticky", "toolbar", "ai-summary", "bcg-answer")):
        return "page-toolbars and prompts"
    if any(k in blob for k in ("subtopic", "image", "mediawrapper")):
        return "topic tags and decorative media"
    return None



HEADING_MARK = "[[[HEADING]]] "

def blocks_to_text(blocks):
    parts = []
    for kind, text in blocks:
        if kind == "endsection":
            parts.append(ENDSECTION_MARK)
        elif kind == "heading":
            parts.append(HEADING_MARK + text)
        elif kind == "li":
            item = text if text.startswith("- ") else "- " + text
            if parts and parts[-1].startswith("- "):
                parts[-1] = parts[-1] + "\n" + item
            else:
                parts.append(item)
        else:
            parts.append(text)
    return "\n\n".join(parts)


def extract_html(path):
    return _extract(path)


def html_exclusions_note(info):
    """Reader-facing note listing only exclusions this run actually made."""
    if not info:
        return None
    ex = info.get("excluded") or {}
    order = [
        "navigation and menus",
        "share buttons",
        "subscribe prompts",
        "page-toolbars and prompts",
        "cookie and consent notices",
        "topic tags and decorative media",
        "author biographies",
        "related content",
        "the page footer",
        "duplicate pull quotes",
    ]
    found = [p for p in order if ex.get(p)]
    if not found and not (info.get("quotes_dropped") or info.get("quotes_kept") is not None):
        return None
    if not found:
        mid = None
    elif len(found) == 1:
        mid = found[0]
    elif len(found) == 2:
        mid = f"{found[0]} and {found[1]}"
    else:
        mid = ", ".join(found[:-1]) + ", and " + found[-1]
    note = "Only the article's own prose was read from the web page."
    if mid:
        # verb agreement
        if mid.startswith("the "):
            note += " " + mid[0].upper() + mid[1:] + " were left out."
        elif mid == "navigation and menus":
            note += " Navigation and menus were left out."
        else:
            # capitalize first letter
            note += " " + mid[0].upper() + mid[1:] + " were left out."
    if info.get("quotes_dropped") or info.get("quotes_kept"):
        note += " Pull quotes were kept only when they added wording that did not already appear in the body."
    return note


def _extract(path):
    with open(path, "rb") as f:
        raw = f.read()
    try:
        html = raw.decode("utf-8")
    except UnicodeDecodeError:
        html = raw.decode("latin-1", "replace")

    info = {
        "title": "",
        "authors": "",
        "date": "",
        "url": "",
        "excluded": OrderedDict(),
        "quotes_kept": 0,
        "quotes_dropped": 0,
        "format": "webpage",
        "pages": None,
    }

    soup = BeautifulSoup(html, "lxml")
    # Some article pages wrap the body in a form. Keep the words; drop only the form shell.
    for form in list(soup.find_all("form")):
        if len(form.find_all("p")) >= 2 or len(form.get_text(" ", strip=True)) > 400:
            form.unwrap()
    title = page_title(soup)
    info["title"] = title

    auth_el = _first(soup, AUTHOR_SELECTORS)
    authors = _meta_content(auth_el)
    authors = re.sub(r"\s+,", ",", authors)
    authors = re.sub(r"\s+", " ", authors).strip()
    if re.match(r"https?://", authors, re.I):
        authors = ""
    info["authors"] = authors

    date_el = _first(soup, DATE_SELECTORS)
    info["date"] = visible_date(date_el)
    canon = soup.select_one("link[rel='canonical']") or soup.select_one("meta[property='og:url']")
    if canon:
        info["url"] = _norm(canon.get("href") or canon.get("content") or "")

    excluded = info["excluded"]
    _decompose_chrome(soup, excluded)

    take = soup.select_one(".keyTakeAways, .key-takeaways, .KeyTakeaways, .standfirst, .ArticleHeader-subHeadline")
    body = _first(soup, BODY_SELECTORS)

    body_pool = []
    if body:
        for el in body.find_all(["p", "li", "h2", "h3", "h4"]):
            t = _text(el)
            if t:
                body_pool.append(t)

    blocks = []

    def emit(kind, text):
        text = _norm(text)
        if not text:
            return
        blocks.append((kind, text))

    if title:
        emit("heading", title)

    if take:
        ht = take.select_one("h2, h3, .keyTakeAways_title, .standfirst-title")
        heading = _text(ht) if ht else ""
        if heading:
            emit("heading", heading)
        desc = take.select_one(".keyTakeAways_description") or take
        for child in desc.children:
            name = getattr(child, "name", None)
            if name is None:
                t = _norm(str(child))
                if t:
                    emit("p", t)
            elif name == "p":
                emit("p", _text(child))
            elif name == "div" and not child.find("ul") and not child.find(["h2", "h3"]) and _text(child):
                emit("p", _text(child))
        for li in desc.find_all("li"):
            emit("li", _text(li))
        blocks.append(("endsection", ""))

    if body:
        for el in body.find_all(True):
            if el.find_parent(class_=re.compile(r"(^|\s)Quote($|\s)")) and "Quote" not in (el.get("class") or []):
                continue
            classes = el.get("class") or []
            name = el.name
            if "Quote" in classes and "Quote-content" not in classes:
                t = _text(el)
                pool = body_pool + [b[1] for b in blocks if b[0] != "heading"]
                if t and not is_duplicate(t, pool):
                    emit("quote", t)
                    info["quotes_kept"] += 1
                else:
                    if t:
                        info["quotes_dropped"] += 1
                        excluded["duplicate pull quotes"] = excluded.get("duplicate pull quotes", 0) + 1
                continue
            if name == "blockquote" and not el.find_parent(class_=re.compile(r"(^|\s)Quote($|\s)")):
                t = _text(el)
                pool = body_pool + [b[1] for b in blocks if b[0] != "heading"]
                if t and not is_duplicate(t, pool):
                    emit("quote", t)
                    info["quotes_kept"] += 1
                elif t:
                    info["quotes_dropped"] += 1
                    excluded["duplicate pull quotes"] = excluded.get("duplicate pull quotes", 0) + 1
                continue
            if name in ("h2", "h3", "h4", "h5"):
                emit("heading", _text(el))
            elif name == "p":
                t = _text(el)
                if t:
                    emit("p", t)
            elif name == "li" and not el.find_parent(class_=re.compile(r"keyTakeAways|key-takeaways|standfirst", re.I)):
                t = _text(el)
                if t:
                    if not re.search(r"[.!?]$", t):
                        t += "."
                    emit("li", t)

    if not body and not any(k in ("p", "li") for k, _ in blocks):
        main = soup.find("main") or soup.find("article") or soup.body
        if main:
            for el in main.find_all(["h1", "h2", "h3", "p", "li"]):
                t = _text(el)
                if t:
                    emit("heading" if el.name in ("h1", "h2", "h3") else ("li" if el.name == "li" else "p"), t)

    info["blocks"] = len(blocks)
    text = blocks_to_text(blocks)
    return text, info
