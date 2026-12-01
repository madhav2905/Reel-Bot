import html

from utils.logger import get_logger
from pipeline.orchestrator import PipelineResult

logger = get_logger(__name__)

MAX_MESSAGE_CHARS = 4096  # Telegram message limit

def _esc(text: str) -> str:
    """Escape &, < and > so reel text can't break Telegram's HTML parsing."""
    return html.escape(text or "", quote=False)

def _numbered(items: list[str]) -> str:
    return "\n".join(f"{i}. {_esc(item)}" for i, item in enumerate(items, 1))

def _hard_split(text: str, limit: int) -> list[str]:
    """Split text longer than `limit` on whitespace without splitting HTML entities."""
    parts: list[str] = []
    while len(text) > limit:
        cut = max(text.rfind("\n", 0, limit), text.rfind(" ", 0, limit))
        if cut <= 0:
            cut = limit

        # Avoid slicing in the middle of an HTML entity like &amp; or &#39;
        amp = text.rfind("&", 0, cut)
        if amp != -1 and ";" not in text[amp:cut]:
            cut = amp if amp > 0 else limit
        chunk = text[:cut].rstrip()
        if not chunk:
            chunk = text[:limit]
            cut = limit
        parts.append(chunk)
        text = text[cut:].lstrip()

    if text:
        parts.append(text)
    return parts

def _build_blocks(result: PipelineResult) -> list[str]:
    a = result.analysis
    blocks: list[str] = []

    header = f"<b>{_esc(a.title)}</b>"
    if result.uploader:
        header += f"\nby {_esc(result.uploader)}"
    blocks.append(header)

    blocks.append(f"<b>Summary</b>\n{_esc(a.summary)}")
    if a.detailed_summary and a.detailed_summary != a.summary:
        blocks.append(f"<b>Details</b>\n{_esc(a.detailed_summary)}")
    if a.key_takeaways:
        blocks.append(f"<b>Key takeaways</b>\n{_numbered(a.key_takeaways)}")
    if a.tools_mentioned:
        blocks.append("<b>Tools mentioned</b>\n" + "\n".join(f"• {_esc(t)}" for t in a.tools_mentioned))
    if a.category:
        blocks.append(f"<b>Category:</b> {_esc(a.category)}")
    if a.keywords:
        blocks.append("<b>Keywords</b>\n" + " · ".join(_esc(k) for k in a.keywords))
    if a.action_items:
        blocks.append(f"<b>Action items</b>\n{_numbered(a.action_items)}")
    if result.url:
        blocks.append(f'<a href="{html.escape(result.url, quote=True)}">Open the original reel</a>')
    return blocks

def format_result(result: PipelineResult) -> list[str]:
    """
    Turn a pipeline result into one or more Telegram messages (HTML).
    Messages are split between sections, so a section is only cut when a single section is longer than a whole message.
    """
    messages: list[str] = []
    current = ""
    for block in _build_blocks(result):
        pieces = [block] if len(block) <= MAX_MESSAGE_CHARS else _hard_split(block, MAX_MESSAGE_CHARS)
        for piece in pieces:
            candidate = f"{current}\n\n{piece}" if current else piece
            if len(candidate) <= MAX_MESSAGE_CHARS:
                current = candidate
            else:
                messages.append(current)
                current = piece
    if current:
        messages.append(current)

    if not messages:
        return ["<b>Reel Summary</b>"]

    if len(messages) > 1:
        logger.info("Result split into %d messages", len(messages))
    return messages