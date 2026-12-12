import json
from pathlib import Path

from analysis.valuation import (
    CalibrationCase,
    ComparableProduct,
    InMemoryPricingProvider,
    ValuationEngine,
    calibration_metrics,
)


def test_calibration_metrics_report_error_and_opportunity_rates() -> None:
    fixture = Path(__file__).parent / "fixtures" / "valuation_calibration.json"
    payload = json.loads(fixture.read_text(encoding="utf-8"))
    cases = [CalibrationCase.model_validate(item) for item in payload]

    products = [
        ComparableProduct(
            title=f"{case.title} sold comparable {index}",
            price=price,
            category=(
                "electronics"
                if "iPhone" in case.title or "Sony" in case.title
                else "gaming"
            ),
        )
        for case in cases
        for index, price in enumerate(case.comparable_prices)
    ]
    metrics = calibration_metrics(
        cases,
        engine=ValuationEngine([InMemoryPricingProvider(products)]),
    )

    assert metrics.case_count == 3
    assert metrics.median_absolute_percentage_error <= 0.10
    assert metrics.mean_absolute_percentage_error <= 0.10
    assert 0 <= metrics.false_positive_rate <= 1
    assert 0 <= metrics.high_confidence_recall <= 1
