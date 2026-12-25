"""Browser-test-only backend. Not selectable through production configuration.

Run from the repository: python -B -m uvicorn --app-dir tests text_browser_api:app --port 8000
This injects a fake into the REAL production API; it does not simulate ranking.
"""

import asyncio
import json
from pathlib import Path

from healingpath.api import app
from healingpath.text_analysis import AnalysisUnavailable, get_text_analyzer, zero_steps

RECORDS = json.loads((Path(__file__).parent / "fixtures/text_interpretation_ja.json").read_text(encoding="utf-8"))


class BrowserFakeAnalyzer:
    provider, model, timeout_seconds = "fake", "browser-offline", 1

    calls = 0

    async def analyze(self, text):
        type(self).calls += 1
        if text == "Synthetic English preference for greenery.":
            return zero_steps().model_copy(update={"green_pref_step":1})
        if text == "遅延解析の合成テスト。":
            await asyncio.sleep(.3)
            return next(record["expected"] for record in RECORDS if record["id"] == "combined")
        if text == "解析失敗の合成テスト。":
            raise AnalysisUnavailable("provider_error")
        if text == "不正な出力の合成テスト。":
            return {**zero_steps().model_dump(), "stress_step": True}
        return next((record["expected"] for record in RECORDS if record["text"] == text), zero_steps().model_dump())


app.dependency_overrides[get_text_analyzer] = BrowserFakeAnalyzer


@app.get("/api/test-text-analyzer")
def test_backend_identity():
    return {"analyzer": "browser-offline", "calls": BrowserFakeAnalyzer.calls}
