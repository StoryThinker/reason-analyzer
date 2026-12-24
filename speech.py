"""YouTube captions and timestamped speech. No API key. (John, Dec 17, 2026)"""
import json, re, urllib.parse, urllib.request

PASTE_HELP = ('YouTube did not share a transcript from here. Open the video, click Show transcript, '
              'copy the text, and paste it into the "Or paste text or a transcript" box above.')
_ID = re.compile(
    r"(?:youtube\.com/(?:watch\?(?:[^#]*&)?v=|shorts/|embed/)|youtu\.be/)([A-Za-z0-9_-]{6,})",
    re.I,
)
_STAMP = re.compile(r"^\[?(?:(\d{1,2}):)?(\d{1,2}):(\d{2})\]?\s+(.*)$")
_STAMP_ONLY = re.compile(r"^\[?(?:(\d{1,2}):)?(\d{1,2}):(\d{2})\]?\s*$")
_BACK = re.compile(r"^(?:yeah|yep|yup|right|uh-huh|uh huh|mm-hmm|mm hmm|okay|ok|sure)[.!]*$", re.I)
# Copying YouTube's Show transcript panel glues the hidden duration onto the timestamp:
# 0:01 + "1 second" becomes 0:011 second, and the spoken words follow with no space.
_YT_DURATION = re.compile(
    r"(?P<ts>(?:\d{1,2}:)?\d{1,2}:\d{2})"
    r"(?P<dur>\d+\s*(?:hours?|hrs?|minutes?|mins?|seconds?|secs?)"
    r"(?:\s*,\s*\d+\s*(?:hours?|hrs?|minutes?|mins?|seconds?|secs?))*)"
    r"(?:Text)?",
    re.I,
)
_ENDS = re.compile(r"[.!?]$")
_CAPTION_TAG = re.compile(r"\[(?:music|applause|laughter|laughs|silence|inaudible|crosstalk|noise)\]", re.I)


def youtube_id(url):
    m = _ID.search(url or "")
    return m.group(1) if m else ""


def clock_label(seconds):
    try:
        n = int(float(seconds))
    except (TypeError, ValueError):
        return "00:00"
    h, rem = divmod(max(0, n), 3600)
    m, s = divmod(rem, 60)
    if h:
        return f"{h}:{m:02d}:{s:02d}"
    return f"{m:02d}:{s:02d}"


def strip_youtube_duration(text):
    """Drop the screen-reader duration glued to a timestamp, and separate the next word."""
    def repl(m):
        return m.group("ts") + " "
    return _YT_DURATION.sub(repl, text or "")


def strip_backchannels(text):
    """Drop short agreement noises so they are not judged as claims."""
    parts = re.split(r"(?<=[.!?])\s+", re.sub(r"\s+", " ", text or "").strip())
    kept = [p for p in parts if p and not _BACK.match(p.strip())]
    return " ".join(kept)


def _stamp_seconds(h, mi, s):
    secs = int(mi) * 60 + int(s)
    if h:
        secs += int(h) * 3600
    return secs


def _split_spoken(text):
    parts = re.split(r"(?<=[.!?])\s+", (text or "").strip())
    return [p.strip() for p in parts if p.strip()]


def rejoin_caption_lines(rows):
    """Join caption lines that do not end a sentence. Each finished sentence keeps the timestamp where it started."""
    out = []
    start, body = None, ""
    for ts, text in rows or []:
        text = _CAPTION_TAG.sub(" ", text or "")
        text = re.sub(r"\s+", " ", text).strip()
        if not text:
            continue
        if not body:
            start, body = ts, text
        else:
            body = (body + " " + text).strip()
        pieces = _split_spoken(body)
        if len(pieces) > 1 or (pieces and _ENDS.search(pieces[0])):
            # Finished sentences keep the time where that sentence began. A leftover fragment keeps the current caption time.
            held = pieces[:-1] if pieces and not _ENDS.search(pieces[-1]) else pieces
            rest = "" if held == pieces else pieces[-1]
            for i, piece in enumerate(held):
                out.append((start if i == 0 else ts, piece))
            if rest:
                start, body = ts, rest
            else:
                start, body = None, ""
    if body:
        out.append((start, body))
    return out


def clean_pasted_transcript(text):
    """Clean a copied YouTube transcript before detection and sentence splitting."""
    raw = _CAPTION_TAG.sub(" ", str(text or ""))
    raw = strip_youtube_duration(raw.replace("\r\n", "\n").replace("\r", "\n"))
    rows = []
    pending = None
    loose = []
    for ln in raw.splitlines():
        line = ln.strip()
        if not line:
            continue
        if "-->" in line:
            loose.append(line)
            continue
        only = _STAMP_ONLY.match(line)
        if only:
            pending = clock_label(_stamp_seconds(only.group(1), only.group(2), only.group(3)))
            continue
        m = _STAMP.match(line)
        if m:
            ts = clock_label(_stamp_seconds(m.group(1), m.group(2), m.group(3)))
            rows.append((ts, m.group(4)))
            pending = None
            continue
        if pending:
            rows.append((pending, line))
            pending = None
            continue
        loose.append(line)
    if not rows or any("-->" in ln for ln in loose):
        return raw
    joined = rejoin_caption_lines(rows)
    lines = [f"{ts} {body}".strip() for ts, body in joined if body]
    if loose and not lines:
        return raw
    return "\n".join(lines)


def captions_to_text(rows):
    """rows: (start_seconds, text). Rolling duplicates are dropped."""
    lines, last = [], ""
    cleaned = []
    for start, text in rows or []:
        text = _CAPTION_TAG.sub(" ", text or "")
        text = re.sub(r"\[[^\]]*\]", " ", text)
        text = re.sub(r"\s+", " ", text).strip()
        if not text or text.lower() == last:
            continue
        last = text.lower()
        body = strip_backchannels(text)
        if not body:
            continue
        cleaned.append((clock_label(start), body))
    for ts, body in rejoin_caption_lines(cleaned):
        lines.append(f"{ts} {body}".strip())
    return "\n".join(lines)


def looks_timestamped(text):
    text = clean_pasted_transcript(text)
    lines = [ln.strip() for ln in (text or "").splitlines() if ln.strip()]
    if len(lines) < 2:
        return False
    hits = sum(1 for ln in lines if _STAMP.match(ln))
    return hits >= 2 and hits >= 0.6 * len(lines)


def parse_timestamped(text):
    """A pasted transcript with times at the start of lines. Returns speech turns."""
    text = clean_pasted_transcript(text)
    turns = []
    for ln in (text or "").splitlines():
        m = _STAMP.match(ln.strip())
        if not m:
            continue
        h, mi, s, body = m.group(1), m.group(2), m.group(3), m.group(4)
        secs = _stamp_seconds(h, mi, s)
        body = strip_backchannels(body)
        if not body:
            continue
        turns.append({"speaker": "Speaker", "time": clock_label(secs), "text": body, "cues": [(clock_label(secs), body)]})
    return turns


def fetch_youtube_title(url, opener=None):
    """Public oEmbed title. Empty string when YouTube does not answer."""
    if not youtube_id(url):
        return ""
    query = urllib.parse.urlencode({"url": url, "format": "json"})
    target = "https://www.youtube.com/oembed?" + query
    try:
        if opener is not None:
            data = opener(target)
        else:
            req = urllib.request.Request(target, headers={"User-Agent": "ReasonAnalyzer/1.0"})
            with urllib.request.urlopen(req, timeout=12) as resp:
                data = json.loads(resp.read().decode("utf-8", "replace"))
        if isinstance(data, (bytes, str)):
            data = json.loads(data)
        title = (data or {}).get("title") or ""
        return re.sub(r"\s+", " ", str(title)).strip()
    except Exception:
        return ""


def fetch_youtube_text(url, fetcher=None):
    """English captions for a YouTube link. fetcher(video_id) is for tests."""
    vid = youtube_id(url)
    if not vid:
        raise ValueError("Please paste a YouTube link, such as youtube.com/watch?v=... or youtu.be/...")
    if fetcher is not None:
        rows = fetcher(vid)
    else:
        rows = _download_english(vid)
    text = captions_to_text(rows)
    if not text.strip():
        raise ValueError(PASTE_HELP)
    return text


def _download_english(vid):
    try:
        from youtube_transcript_api import YouTubeTranscriptApi
    except ImportError:
        raise ValueError(PASTE_HELP)
    try:
        api = YouTubeTranscriptApi()
        try:
            got = api.fetch(vid, languages=["en", "en-US", "en-GB"])
        except TypeError:
            got = YouTubeTranscriptApi.get_transcript(vid, languages=["en", "en-US", "en-GB"])
    except Exception:
        raise ValueError(PASTE_HELP)
    rows = []
    for sn in got or []:
        if isinstance(sn, dict):
            rows.append((sn.get("start") or 0, sn.get("text") or ""))
        else:
            rows.append((getattr(sn, "start", 0) or 0, getattr(sn, "text", "") or ""))
    return rows
