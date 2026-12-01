from contextlib import asynccontextmanager
from types import SimpleNamespace

from fastapi import FastAPI
from fastapi.testclient import TestClient

import api.routes as routes
from api.routes import router
from pipeline.orchestrator import PipelineError, PipelineResult, get_pipeline
from summarizer.analysis_schema import AnalysisResult

ANALYSIS = AnalysisResult(
    title="Test reel",
    summary="Short summary.",
    detailed_summary="Longer summary of the reel.",
    key_takeaways=["a", "b"],
    tools_mentioned=["Notion"],
    category="Productivity",
    keywords=["x", "y"],
    action_items=["do it"],
)


class FakePipeline:
    def __init__(self):
        self.outcome = None

    async def process(self, url):
        if isinstance(self.outcome, Exception):
            raise self.outcome
        return self.outcome


fake = FakePipeline()
app = FastAPI()
app.include_router(router)
app.dependency_overrides[get_pipeline] = lambda: fake


@asynccontextmanager
async def fake_session():
    yield None


routes.get_session = fake_session

client = TestClient(app)
BODY = {"url": "https://www.instagram.com/reel/ABC123xyz/"}
ANALYZE = "/api/reels/analyze"

results = []


def check(name, cond):
    results.append(cond)
    print(("PASS" if cond else "FAIL"), name)


# 1. success + cached flag
fake.outcome = PipelineResult("ABC123xyz", BODY["url"], "someone", ANALYSIS, cached=False)
r = client.post(ANALYZE, json=BODY)
check("1a success 200", r.status_code == 200 and r.json()["title"] == "Test reel")
check("1b cached false", r.json()["cached"] is False)

# 2. cached result
fake.outcome = PipelineResult("ABC123xyz", BODY["url"], "someone", ANALYSIS, cached=True)
check("2 cached true", client.post(ANALYZE, json=BODY).json()["cached"] is True)

# 3. every error kind maps to its status; body has detail + kind
for kind, status in routes._STATUS_BY_KIND.items():
    fake.outcome = PipelineError("Friendly message", kind)
    r = client.post(ANALYZE, json=BODY)
    ok = r.status_code == status and r.json() == {"detail": "Friendly message", "kind": kind}
    check(f"3 {kind} -> {status}", ok)

# 4. unexpected exception: 500 and nothing leaked
fake.outcome = RuntimeError("secret internal stacktrace")
r = client.post(ANALYZE, json=BODY)
check("4 unexpected -> 500, no leak", r.status_code == 500 and "secret" not in r.text)

# 5. bad request body
check("5 missing url -> 422", client.post(ANALYZE, json={}).status_code == 422)

# 7. GET /api/reels/{shortcode}
check("7a bad shortcode -> 422", client.get("/api/reels/a!").status_code == 422)


async def none_found(session, shortcode):
    return None


routes.get_reel_by_shortcode = none_found
r = client.get("/api/reels/ABC123xyz")
check("7b missing -> 404", r.status_code == 404 and r.json()["kind"] == "not_found")


async def found(session, shortcode):
    return SimpleNamespace(shortcode=shortcode, url=BODY["url"], uploader="someone")


routes.get_reel_by_shortcode = found
routes.record_to_analysis = lambda rec: ANALYSIS
r = client.get("/api/reels/ABC123xyz")
check("7c found -> 200, cached", r.status_code == 200 and r.json()["cached"] is True)

print(f"\n{sum(results)}/{len(results)} passed")