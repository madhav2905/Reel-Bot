import re
from typing import Optional
from utils.logger import get_logger

logger = get_logger(__name__)

INSTAGRAM_REEL_PATTERN = re.compile(
    r"^https?://(?:www\.)?(?:instagram\.com|instagr\.am)"
    r"/(?:reel|reels)/([A-Za-z0-9_-]+)"
    r"(?:[/?#]|$)",
    re.IGNORECASE
)

ANY_URL_PATTERN = re.compile(r"https?://[^\s<>\"']+", re.IGNORECASE)

def is_instagram_reel_url(url: str) -> bool:
    """Check whether a URL is an Instagram Reel URL."""
    return extract_reel_shortcode(url) is not None

def extract_reel_shortcode(url: str) -> Optional[str]:
    """Extract the shortcode from an Instagram Reel URL."""
    if not isinstance(url, str) or not url.strip():
        return None

    url = url.strip().rstrip(".,!?;:)")

    match = INSTAGRAM_REEL_PATTERN.match(url)
    return match.group(1) if match else None

def normalize_url(url: str) -> Optional[str]:
    """Return a clean Instagram Reel URL."""
    shortcode = extract_reel_shortcode(url)

    if not shortcode:
        return None

    return f"https://www.instagram.com/reel/{shortcode}/"

def extract_reel_urls(text: str) -> list[str]:
    """Extract, normalize, and deduplicate Instagram Reel URLs."""
    if not isinstance(text, str) or not text.strip():
        return []

    urls = []
    seen = set()

    for candidate in ANY_URL_PATTERN.findall(text):
        normalized = normalize_url(candidate)

        if normalized and normalized not in seen:
            seen.add(normalized)
            urls.append(normalized)

    return urls