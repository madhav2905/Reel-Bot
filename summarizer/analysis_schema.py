from pydantic import BaseModel, Field, ValidationInfo, field_validator, model_validator

# Maximum number of items allowed in each list field
MAX_ITEMS = {
    "key_takeaways": 5,
    "tools_mentioned": 10,
    "keywords": 8,
    "action_items": 4
}
MAX_TITLE_CHARS = 100

def _clean_list(items: list[str], limit: int) -> list[str]:
    """
    Clean a list by trimming whitespace, removing empty items and case-insensitive duplicates, and enforcing a maximum length.
    """
    if items is None:
        return []

    if isinstance(items, str):
        items = [items]

    if not isinstance(items, list):
        return []

    seen: set[str] = set()
    cleaned: list[str] = []

    for item in items:
        text = str(item).strip()
        key = text.lower()

        if not text or key in seen:
            continue

        seen.add(key)
        cleaned.append(text)

        if len(cleaned) == limit:
            break

    return cleaned

class AnalysisResult(BaseModel):
    """
    Structured analysis of a single Instagram Reel.
    This model defines the expected Gemini response structure and validates the generated analysis.
    """
    title: str = Field(description="A short, descriptive title in your own words, under 80 characters.")
    summary: str = Field(description="A 2-3 sentence summary covering the main message.")
    detailed_summary: str = Field(description="A 4-6 sentence summary covering the key points in order.")
    key_takeaways: list[str] = Field(description="3-5 specific points a viewer should remember. Fewer are acceptable if content is limited.")
    tools_mentioned: list[str] = Field(description="Tools, apps, platforms or technologies explicitly named. Empty list if none.")
    category: str = Field(description="A short topic label of 1-3 words.")
    keywords: list[str] = Field(description="5-8 specific topic keywords, not generic social media terms.")
    action_items: list[str] = Field(description="2-4 practical steps a viewer could take. Empty list if none.")

    # String validation
    @field_validator("title", "summary", "detailed_summary", "category", mode="before")
    @classmethod
    def _clean_string(cls, value: object) -> str:
        """Trim whitespace from string fields."""
        if value is None:
            return ""

        if not isinstance(value, str):
            raise ValueError("Expected a string value")

        return value.strip()

    # List validation
    @field_validator("key_takeaways", "tools_mentioned", "keywords", "action_items", mode="before")
    @classmethod
    def _clean_items(cls, value: object, info: ValidationInfo) -> list[str]:
        """Clean list fields and enforce their respective item limits."""
        return _clean_list(value, MAX_ITEMS[info.field_name])

    # Model-level validation
    @model_validator(mode="after")
    def _validate_result(self) -> "AnalysisResult":
        """Validate required fields and apply sensible fallback values."""

        if not self.title:
            raise ValueError("Title cannot be empty")

        if not self.summary:
            raise ValueError("Summary cannot be empty")

        if len(self.title) > MAX_TITLE_CHARS:
            self.title = (
                self.title[:MAX_TITLE_CHARS - 1].rstrip() + "…"
            )

        if not self.detailed_summary:
            self.detailed_summary = self.summary

        if not self.category:
            self.category = "Other"

        return self