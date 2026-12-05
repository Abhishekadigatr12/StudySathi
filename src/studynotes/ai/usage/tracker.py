"""Sanitized local usage and failover event tracking."""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any


@dataclass(frozen=True)
class UsageEvent:
    provider: str
    account_id: str
    model: str | None
    status: str
    input_tokens: int | None = None
    output_tokens: int | None = None
    estimated_cost_usd: float | None = None
    duration_seconds: float | None = None
    error_category: str | None = None
    fallback_from: str | None = None
    fallback_to: str | None = None
    fallback_from_model: str | None = None
    fallback_to_model: str | None = None
    model_changed: bool = False
    pricing_observed_at: str | None = None
    run_id: str | None = None
    stage: str | None = None
    spending_warning: bool = False
    quality_tier_from: int | None = None
    quality_tier_to: int | None = None
    quality_downgrade: bool | None = None
    retry_after_seconds: float | None = None
    retry_count: int = 0
    timestamp: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class UsageTracker:
    def __init__(self, path: Path | str | None = None) -> None:
        self.path = Path(path) if path is not None else None
        self.events: list[UsageEvent] = []
        if self.path and self.path.is_file():
            self.events.extend(self._read_existing())

    def record(self, event: UsageEvent) -> None:
        if not event.timestamp:
            event = UsageEvent(**{**event.to_dict(), "timestamp": datetime.now(UTC).isoformat()})
        self.events.append(event)
        if self.path:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with self.path.open("a", encoding="utf-8") as stream:
                stream.write(json.dumps(event.to_dict(), sort_keys=True) + "\n")

    def monthly_cost(self, account_id: str, *, now: datetime | None = None) -> float:
        current = now or datetime.now(UTC)
        total = 0.0
        for event in self.events:
            if event.account_id != account_id or event.estimated_cost_usd is None:
                continue
            try:
                timestamp = datetime.fromisoformat(event.timestamp)
            except ValueError:
                continue
            if (timestamp.year, timestamp.month) == (current.year, current.month):
                total += event.estimated_cost_usd
        return total

    def report(self, *, run_id: str | None = None) -> dict[str, Any]:
        events = [event for event in self.events if run_id is None or event.run_id == run_id]
        known_costs = [
            event.estimated_cost_usd for event in events if event.estimated_cost_usd is not None
        ]
        return {
            "summary": {
                "events": len(events),
                "successful_requests": sum(event.status == "success" for event in events),
                "failovers": sum(event.fallback_from is not None for event in events),
                "input_tokens": sum(event.input_tokens or 0 for event in events),
                "output_tokens": sum(event.output_tokens or 0 for event in events),
                "estimated_cost_usd": sum(known_costs) if known_costs else None,
                "unknown_cost_events": sum(
                    event.status == "success" and event.estimated_cost_usd is None
                    for event in events
                ),
                "spending_warnings": sum(event.spending_warning for event in events),
            },
            "events": [event.to_dict() for event in events],
        }

    def _read_existing(self) -> list[UsageEvent]:
        events = []
        try:
            with self.path.open(encoding="utf-8") as stream:
                for line in stream:
                    try:
                        value = json.loads(line)
                        if isinstance(value, dict):
                            events.append(UsageEvent(**value))
                    except (json.JSONDecodeError, TypeError):
                        continue
        except OSError:
            return []
        return events
