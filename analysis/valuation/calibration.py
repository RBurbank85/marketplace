"""Offline valuation calibration metrics using known sold outcomes."""

from __future__ import annotations

from dataclasses import dataclass
from statistics import median
from typing import Iterable, Mapping

from pydantic import BaseModel, ConfigDict, Field

from .estimator import ValuationEngine


class CalibrationCase(BaseModel):
    """One representative listing with a known comparable-sale outcome."""

    model_config = ConfigDict(frozen=True)

    title: str
    actual_market_value: float = Field(ge=0)
    comparable_prices: list[float]
    known_opportunity: bool = False
    confidence_threshold: float = Field(default=0.7, ge=0, le=1)


@dataclass(frozen=True)
class CalibrationMetrics:
    """Aggregated calibration results for a fixture set."""

    case_count: int
    median_absolute_percentage_error: float
    mean_absolute_percentage_error: float
    false_positive_rate: float
    high_confidence_recall: float


def calibration_metrics(
    cases: Iterable[CalibrationCase],
    *,
    engine: ValuationEngine,
) -> CalibrationMetrics:
    """Measure valuation accuracy and opportunity classification on known outcomes."""
    records = list(cases)
    if not records:
        raise ValueError("At least one calibration case is required")

    percentage_errors: list[float] = []
    false_positives = 0
    opportunity_cases = 0
    confidently_detected = 0

    for case in records:
        listing: Mapping[str, object] = {
            "title": case.title,
            "price": 0,
        }
        result = engine.value(listing)
        estimated = result.estimated_market_value
        if estimated is None or case.actual_market_value == 0:
            percentage_errors.append(1.0)
        else:
            percentage_errors.append(
                abs(estimated - case.actual_market_value) / case.actual_market_value
            )

        predicted_opportunity = bool(
            estimated is not None
            and result.confidence >= case.confidence_threshold
            and estimated >= case.actual_market_value
        )
        if predicted_opportunity and not case.known_opportunity:
            false_positives += 1
        if case.known_opportunity:
            opportunity_cases += 1
            if predicted_opportunity:
                confidently_detected += 1

    mean_error = sum(percentage_errors) / len(percentage_errors)
    negative_opportunities = sum(not case.known_opportunity for case in records)
    false_positive_rate = (
        false_positives / negative_opportunities if negative_opportunities else 0.0
    )
    high_confidence_recall = (
        confidently_detected / opportunity_cases if opportunity_cases else 0.0
    )
    return CalibrationMetrics(
        case_count=len(records),
        median_absolute_percentage_error=round(median(percentage_errors), 4),
        mean_absolute_percentage_error=round(mean_error, 4),
        false_positive_rate=round(false_positive_rate, 4),
        high_confidence_recall=round(high_confidence_recall, 4),
    )
