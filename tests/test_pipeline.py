import asyncio, os, uuid
from sqlalchemy import text
from utils.logger import setup_logging
setup_logging("CRITICAL")
import pipeline.orchestrator as o
from pipeline.orchestrator import ReelPipeline, PipelineError
from database.connection import init_db, get_session, close_db
from extractor.reel_extractor import ReelData, ReelUnavailableError, TransientExtractionError, ExtractionError
from transcriber.whisper_service import TranscriptResult
from summarizer.analysis_schema import AnalysisResult
from summarizer.gemini_service import AnalysisError, TransientAnalysisError

os.makedirs("downloads", exist_ok=True)
AN = AnalysisResult(title="T", summary="S", detailed_summary="D", key_takeaways=["a"], tools_mentioned=[],
                    category="C", keywords=["k"], action_items=[])
mp3s = []

class Ext:
    def __init__(self, caption="cap", exc=None): self.caption, self.exc, self.calls = caption, exc, 0
    async def extract(self, url):
        self.calls += 1
        if self.exc: raise self.exc
        code = url.rstrip("/").split("/")[-1]
        p = f"downloads/{code}_{uuid.uuid4().hex[:6]}.mp3"; open(p, "wb").write(b"x"); mp3s.append(p)
        return ReelData(url=url, shortcode=code, uploader="Guap", caption=self.caption, hashtags=["a"], audio_path=p)
class Tr:
    def __init__(self, text="hello there everyone out there"): self.text = text
    async def transcribe(self, p): return TranscriptResult(text=self.text, language="en")
class An:
    def __init__(self, exc=None, delay=0): self.exc, self.delay, self.calls = exc, delay, 0
    async def analyze(self, ctx):
        self.calls += 1
        if self.delay: await asyncio.sleep(self.delay)
        if self.exc: raise self.exc
        return AN

def left(): return [p for p in mp3s if os.path.exists(p)]
async def kind(pipe, url):
    try: r = await pipe.process(url); return f"OK cached={r.cached}"
    except PipelineError as e: return f"PipelineError kind={e.kind}"

async def main():
    await init_db()
    async with get_session() as s: await s.execute(text("DELETE FROM reel_records WHERE shortcode LIKE 'PL%'"))
    U = lambda c: f"https://www.instagram.com/reel/{c}/?igsh=zzz"

    p = ReelPipeline(Ext(), Tr(), An())
    print("1 invalid url      :", await kind(p, "https://example.com/x"), "|", await kind(p, ""))
    e, a = Ext(), An(); p = ReelPipeline(e, Tr(), a)
    print("2 first run        :", await kind(p, U("PL001")), "| extractor calls", e.calls, "| mp3 left", len(left()))
    print("3 second run       :", await kind(p, U("PL001")), "| extractor calls", e.calls, "| gemini calls", a.calls)
    print("3b other url form  :", await kind(p, "https://www.instagram.com/reel/PL001/"), "| extractor calls", e.calls)
    print("4 unavailable      :", await kind(ReelPipeline(Ext(exc=ReelUnavailableError("private")), Tr(), An()), U("PL002")))
    print("5 insta transient  :", await kind(ReelPipeline(Ext(exc=TransientExtractionError("t")), Tr(), An()), U("PL003")))
    print("5b extraction other:", await kind(ReelPipeline(Ext(exc=ExtractionError("x")), Tr(), An()), U("PL004")))
    a = An(); print("6 no content       :", await kind(ReelPipeline(Ext(caption=""), Tr(text="you"), a), U("PL005")), "| gemini calls", a.calls, "| mp3 left", len(left()))
    print("7 gemini transient :", await kind(ReelPipeline(Ext(), Tr(), An(exc=TransientAnalysisError("t"))), U("PL006")), "| mp3 left", len(left()))
    print("8 gemini failed    :", await kind(ReelPipeline(Ext(), Tr(), An(exc=AnalysisError("x"))), U("PL007")), "| mp3 left", len(left()))
    print("9 unexpected crash :", await kind(ReelPipeline(Ext(), Tr(), An(exc=RuntimeError("boom"))), U("PL008")), "| mp3 left", len(left()))
    o.PIPELINE_TIMEOUT_S = 0.3
    print("10 timeout         :", await kind(ReelPipeline(Ext(), Tr(), An(delay=2)), U("PL009")), "| mp3 left", len(left()))
    o.PIPELINE_TIMEOUT_S = 300
    async def bad_save(*a, **k): raise RuntimeError("db write failed")
    orig = o.save_reel_record; o.save_reel_record = bad_save
    print("11 save fails      :", await kind(ReelPipeline(Ext(), Tr(), An()), U("PL010")))
    o.save_reel_record = orig
    async with get_session() as s:
        n = (await s.execute(text("SELECT count(*) FROM reel_records WHERE shortcode='PL010'"))).scalar()
    print("11b row saved?     :", n, "(expect 0)")
    class BadSession:
        def __call__(self): raise RuntimeError("db down")
    orig_gs = o.get_session; o.get_session = BadSession()
    e = Ext()
    print("12 cache lookup db down:", await kind(ReelPipeline(e, Tr(), An()), U("PL011")), "| extractor calls", e.calls)
    o.get_session = orig_gs
    async with get_session() as s: await s.execute(text("DELETE FROM reel_records WHERE shortcode LIKE 'PL%'"))
    print("final mp3 left     :", len(left()))
    await close_db()
asyncio.run(main())