from datetime import UTC, datetime

from studynotes.ai.usage.tracker import UsageEvent, UsageTracker


def test_report_summarizes_only_estimates_and_preserves_unknown_costs():
    tracker = UsageTracker()
    tracker.record(
        UsageEvent(
            "openai",
            "work",
            "model-a",
            "success",
            input_tokens=10,
            output_tokens=5,
            estimated_cost_usd=0.01,
            timestamp=datetime.now(UTC).isoformat(),
            run_id="run-1",
            stage="outline",
        )
    )
    tracker.record(
        UsageEvent(
            "gemini",
            "personal",
            "model-b",
            "success",
            input_tokens=7,
            output_tokens=3,
            run_id="run-2",
            stage="notes",
        )
    )

    report = tracker.report(run_id="run-1")
    full_report = tracker.report()

    assert report["summary"]["estimated_cost_usd"] == 0.01
    assert report["events"][0]["stage"] == "outline"
    assert full_report["summary"]["estimated_cost_usd"] == 0.01
    assert full_report["summary"]["unknown_cost_events"] == 1
    assert full_report["summary"]["input_tokens"] == 17


def test_report_cost_is_unknown_when_no_pricing_is_available():
    tracker = UsageTracker()
    tracker.record(UsageEvent("fake", "acct", "model", "success"))

    assert tracker.report()["summary"]["estimated_cost_usd"] is None
