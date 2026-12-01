from typing import Optional
from pydantic import BaseModel, Field

from summarizer.analysis_schema import AnalysisResult

class AnalyzeRequest(BaseModel):
    url: str = Field(..., min_length=1, max_length=500, examples=["https://www.instagram.com/reel/ABC123xyz/"])

class AnalyzeResponse(BaseModel):
    url: str
    shortcode: str
    uploader: Optional[str] = None
    cached: bool
    title: str
    summary: str
    detailed_summary: str
    key_takeaways: list[str]
    tools_mentioned: list[str]
    category: str
    keywords: list[str]
    action_items: list[str]

    @classmethod
    def build(
        cls,
        *,
        shortcode: str,
        url: str,
        uploader: Optional[str],
        cached: bool,
        analysis: AnalysisResult
    ) -> "AnalyzeResponse":
        return cls(
            shortcode=shortcode,
            url=url,
            uploader=uploader,
            cached=cached,
            **analysis.model_dump()
        )

class ErrorResponse(BaseModel):
    detail: str
    kind: str