"""Explicit opt-in synthetic provider evaluation; never run by ordinary pytest."""

import argparse
import asyncio
import json
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlsplit

import httpx

from healingpath.models import CurrentState, Preferences
from healingpath.text_analysis import DisabledAnalyzer, TextInterpretation, get_text_analyzer, resolve_analysis


async def evaluate(backend_url: str | None = None, output: Path | None = None, expected_model: str | None = None) -> int:
    """Use the adapter directly, or its running local backend when only that process has the key."""
    if backend_url:
        parsed = urlsplit(backend_url)
        if parsed.scheme != "http" or parsed.hostname not in {"127.0.0.1", "localhost"} or parsed.username or parsed.password or parsed.query or parsed.fragment or parsed.path not in {"", "/"}:
            raise ValueError("Backend URL must be a local HTTP origin without credentials or a path.")
        backend_url = backend_url.rstrip("/")
    analyzer = None if backend_url else get_text_analyzer()
    if isinstance(analyzer, DisabledAnalyzer):
        print(f"Provider adapter implemented, live provider verification pending ({analyzer.reason}).")
        return 2
    records = json.loads((Path(__file__).resolve().parent.parent / "tests/fixtures/text_interpretation_ja.json").read_text(encoding="utf-8"))
    results = []
    configuration = None
    for record in records:
        expected = TextInterpretation.model_validate(record["expected"])
        if backend_url:
            async with httpx.AsyncClient(timeout=40) as client:
                response = await client.post(backend_url + "/api/recommendations", json={
                    "state": {"stress_level": 5, "cognitive_fatigue": 5, "social_need": 0},
                    "profile": {"green_pref": .5, "water_pref": .5, "open_pref": .5},
                    "max_accept_min": 60, "emotion_text": record["text"],
                })
                response.raise_for_status()
                metadata = response.json()["analysis"]
        else:
            analysis = await resolve_analysis(record["text"], CurrentState(5, 5, 0), Preferences(.5, .5, .5), analyzer)
            metadata = analysis.model_dump()
        observed = {key: metadata[key] for key in ("provider", "model", "prompt_version", "schema_version", "merge_policy_version")}
        if observed["provider"] != "openai" or not observed["model"]:
            raise ValueError("Real OpenAI analyzer not selected; live verification remains pending.")
        if expected_model and observed["model"] != expected_model:
            raise ValueError("Configured model differs from the explicitly requested model.")
        if configuration is not None and observed != configuration:
            raise ValueError("Provider/model/policy configuration changed during evaluation.")
        configuration = observed
        actual = None if metadata["status"] == "fallback" else TextInterpretation.model_validate(metadata["steps"]).model_dump()
        differences = {} if actual is None else {
            key: {"expected": value, "actual": actual[key]}
            for key, value in expected.model_dump().items() if actual[key] != value
        }
        result = {
            "id": record["id"], "text": record["text"], "expected": expected.model_dump(), "actual": actual,
            "status": metadata["status"], "reason_code": metadata["reason_code"],
            "differences": differences, "pass": actual == expected.model_dump(),
        }
        results.append(result)
        print(json.dumps(result, ensure_ascii=True), flush=True)
    summary = {
        "total": len(records), "exact_matches": sum(case["pass"] for case in results),
        "analysis_failures": sum(case["actual"] is None for case in results),
        "field_mismatches": sum(len(case["differences"]) for case in results),
    }
    if output:
        output.write_text(json.dumps({"verified_at_utc": datetime.now(timezone.utc).isoformat(),
            "configuration": configuration, "cases": results, "summary": summary}, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print("Live synthetic evaluation: " + json.dumps(summary))
    return 0 if summary["exact_matches"] == len(records) else 1


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live", action="store_true", help="Explicitly permit synthetic external calls (also requires enabled backend configuration).")
    parser.add_argument("--backend-url", help="Use a running local production backend; its process keeps the provider key.")
    parser.add_argument("--expected-model", help="Stop if the backend reports a different model.")
    parser.add_argument("--output", type=Path, help="Optional synthetic-only field-level JSON evaluation report.")
    args = parser.parse_args()
    if not args.live:
        parser.error("Pass --live to deliberately enable synthetic provider evaluation.")
    try:
        result = asyncio.run(evaluate(args.backend_url, args.output, args.expected_model))
    except (httpx.HTTPError, ValueError, KeyError, TypeError):
        # Do not print transport exceptions or response bodies; these may contain sensitive data.
        print("Evaluation stopped: check backend reachability, real analyzer/model selection, and response schema.")
        result = 2
    raise SystemExit(result)
