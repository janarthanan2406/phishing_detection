"""Text normalisation shared by training and the CRIS app (copied verbatim into app/model.py)."""
import re

_URL_RE = re.compile(r"(?i)\b(?:https?://|www\.)\S+")
_EMAIL_RE = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)*")
MAX_CHARS = 5000


def clean_message_text(text: str) -> str:
    """Remove URLs, e-mail addresses and replacement characters; collapse whitespace; truncate."""
    text = str(text or "")[: MAX_CHARS * 4].replace("\ufffd", " ")
    text = _URL_RE.sub(" ", text)
    text = _EMAIL_RE.sub(" ", text)
    text = re.sub(r"\s+", " ", text).strip()
    return text[:MAX_CHARS]


def char_prep(text: str) -> str:
    """Input to the character n-gram features: first 2,000 characters, lower-cased."""
    return str(text)[:2000].lower()
