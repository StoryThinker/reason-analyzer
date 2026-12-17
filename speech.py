"""YouTube captions and timestamped speech. No API key. (John, Dec 17, 2026)"""
import re

PASTE_HELP = ("YouTube did not share a transcript from here. On the video, click Show transcript, "
              "copy the text, and paste it into the transcript box.")
_ID = re.compile(
    r"(?:youtube\.com/(?:watch\?(?:[^#]*&)?v=|shorts/|embed/)|youtu\.be/)([A-Za-z0-9_-]{6,})",
    re.I,
)
_STAMP = re.compile(r"^\[?(?:(\d{1,2}):)?(\d{1,2}):(\d{2})\]?\s+(.*)$")
_BACK = re.compile(r"^(?:yeah|yep|yup|right|uh-huh|uh huh|mm-hmm|mm hmm|okay|ok|sure)[.!]*$", re.I)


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


def strip_backchannels(text):
    """Drop short agreement noises so they are not judged as claims."""
    parts = re.split(r"(?<=[.!?])\s+", re.sub(r"\s+", " ", text or "").strip())
    kept = [p for p in parts if p and not _BACK.match(p.strip())]
    return " ".join(kept)


def captions_to_text(rows):
    """rows: (start_seconds, text). Rolling duplicates are dropped."""
    lines, last = [], ""
    for start, text in rows or []:
        text = re.sub(r"\[[^\]]*\]", " ", text or "")
        text = re.sub(r"\s+", " ", text).strip()
        if not text or text.lower() == last:
            continue
        last = text.lower()
        body = strip_backchannels(text)
        if not body:
            continue
        lines.append(f"{clock_label(start)} {body}".strip())
    return "\n".join(lines)


def looks_timestamped(text):
    lines = [ln.strip() for ln in (text or "").splitlines() if ln.strip()]
    if len(lines) < 2:
        return False
    hits = sum(1 for ln in lines if _STAMP.match(ln))
    return hits >= 2 and hits >= 0.6 * len(lines)


def parse_timestamped(text):
    """A pasted transcript with times at the start of lines. Returns speech turns."""
    turns = []
    for ln in (text or "").splitlines():
        m = _STAMP.match(ln.strip())
        if not m:
            continue
        h, mi, s, body = m.group(1), m.group(2), m.group(3), m.group(4)
        secs = int(mi) * 60 + int(s)
        if h:
            secs += int(h) * 3600
        body = strip_backchannels(body)
        if not body:
            continue
        turns.append({"speaker": "Speaker", "time": clock_label(secs), "text": body, "cues": [(clock_label(secs), body)]})
    return turns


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
