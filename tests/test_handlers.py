import asyncio
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock, MagicMock
from telegram.constants import ChatType
from telegram.error import BadRequest
from utils.logger import setup_logging
setup_logging("CRITICAL")
import bot.handlers as h
from pipeline.orchestrator import PipelineError
from summarizer.analysis_schema import AnalysisResult

def mk_result(**kw):
    base = dict(title="T < & >", summary="S", detailed_summary="D", key_takeaways=["k"], tools_mentioned=[],
                category="C", keywords=["x"], action_items=["a"]); base.update(kw)
    return NS(analysis=AnalysisResult(**base), uploader="Guap", url="https://www.instagram.com/reel/ABC/", shortcode="ABC", cached=False)

def mk_update(text, chat_type=ChatType.PRIVATE):
    status = MagicMock(); status.edit_text = AsyncMock()
    msg = MagicMock(); msg.text = text; msg.chat_id = 1; msg.chat.type = chat_type
    msg.reply_text = AsyncMock(return_value=status)
    return NS(message=msg), msg, status

def fake_pipeline(result=None, exc=None):
    p = MagicMock()
    async def process(url):
        p.url = url
        if exc: raise exc
        return result
    p.process = process
    h.get_pipeline = lambda: p
    return p

async def main():
    u, msg, _ = mk_update("/start"); await h.start_command(u, None)
    print("1 /start :", msg.reply_text.call_args.args[0][:30].replace("\n", " "), "| previews off:", msg.reply_text.call_args.kwargs["link_preview_options"].is_disabled)
    u, msg, _ = mk_update("/help"); await h.help_command(u, None)
    print("2 /help  :", msg.reply_text.call_args.args[0][:22])

    u, msg, _ = mk_update("hello there"); await h.handle_message(u, None)
    print("3 no link, private chat -> hint:", msg.reply_text.call_count == 1)
    u, msg, _ = mk_update("hello there", ChatType.GROUP); await h.handle_message(u, None)
    print("3b no link, group -> silent    :", msg.reply_text.call_count == 0)

    p = fake_pipeline(mk_result())
    u, msg, st = mk_update("check this https://www.instagram.com/reel/ABC/?igsh=1 and https://www.instagram.com/reel/XYZ/")
    await h.handle_message(u, None)
    kw = st.edit_text.call_args.kwargs
    print("4 link   : working msg sent:", msg.reply_text.call_args_list[0].args[0].startswith("Analyzing"),
          "| processed first link:", p.url.endswith("ABC/?igsh=1"),
          "| edited with HTML:", str(kw["parse_mode"]).endswith("HTML"), "| escaped:", "T &lt; &amp; &gt;" in st.edit_text.call_args.args[0],
          "| previews off:", kw["link_preview_options"].is_disabled)

    fake_pipeline(mk_result(detailed_summary=" ".join(f"w{i}" for i in range(2500))))
    u, msg, st = mk_update("https://www.instagram.com/reel/ABC/"); await h.handle_message(u, None)
    print("5 long   : first part edited into status:", st.edit_text.call_count == 1, "| extra messages sent:", msg.reply_text.call_count - 1)

    fake_pipeline(exc=PipelineError("I couldn't access that reel. It may be private, deleted or restricted.", kind="unavailable"))
    u, msg, st = mk_update("https://www.instagram.com/reel/ABC/"); await h.handle_message(u, None)
    print("6 PipelineError -> friendly text:", st.edit_text.call_args.args[0][:40])

    fake_pipeline(exc=RuntimeError("secret token=123 stack detail"))
    u, msg, st = mk_update("https://www.instagram.com/reel/ABC/"); await h.handle_message(u, None)
    shown = st.edit_text.call_args.args[0]
    print("7 unexpected -> generic:", shown, "| leaks detail:", "secret" in shown)

    fake_pipeline(mk_result())
    u, msg, st = mk_update("https://www.instagram.com/reel/ABC/")
    calls = []
    async def flaky(text, **kw):
        calls.append(kw.get("parse_mode"))
        if kw.get("parse_mode"): raise BadRequest("Can't parse entities")
    st.edit_text = flaky
    await h.handle_message(u, None)
    print("8 Telegram rejects HTML -> retried as plain:", calls[0] is not None and calls[1] is None)
asyncio.run(main())