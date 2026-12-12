"""Realistic net-profit calculations for marketplace opportunities."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class ProfitModel:
    """Configurable costs used to calculate realized resale profit."""

    marketplace_fee_rate: float = 0.13
    shipping_cost: float = 0.0
    repair_cost: float = 0.0
    resale_discount_rate: float = 0.15

    def __post_init__(self) -> None:
        if not 0 <= self.marketplace_fee_rate <= 1:
            raise ValueError("marketplace_fee_rate must be between 0 and 1")
        if not 0 <= self.resale_discount_rate <= 1:
            raise ValueError("resale_discount_rate must be between 0 and 1")
        if self.shipping_cost < 0:
            raise ValueError("shipping_cost cannot be negative")
        if self.repair_cost < 0:
            raise ValueError("repair_cost cannot be negative")

    def calculate(
        self,
        *,
        market_value: float,
        acquisition_cost: float,
        shipping_cost: float | None = None,
        repair_cost: float | None = None,
        marketplace_fee_rate: float | None = None,
        resale_discount_rate: float | None = None,
    ) -> "NetProfitResult":
        if market_value < 0:
            raise ValueError("market_value cannot be negative")
        if acquisition_cost < 0:
            raise ValueError("acquisition_cost cannot be negative")

        fee_rate = (
            self.marketplace_fee_rate
            if marketplace_fee_rate is None
            else marketplace_fee_rate
        )
        discount_rate = (
            self.resale_discount_rate
            if resale_discount_rate is None
            else resale_discount_rate
        )
        shipping = self.shipping_cost if shipping_cost is None else shipping_cost
        repair = self.repair_cost if repair_cost is None else repair_cost

        if not 0 <= fee_rate <= 1:
            raise ValueError("marketplace_fee_rate must be between 0 and 1")
        if not 0 <= discount_rate <= 1:
            raise ValueError("resale_discount_rate must be between 0 and 1")
        if shipping < 0 or repair < 0:
            raise ValueError("shipping_cost and repair_cost cannot be negative")

        gross_resale_value = market_value * (1 - discount_rate)
        marketplace_fee = gross_resale_value * fee_rate
        net_profit = (
            gross_resale_value - marketplace_fee - shipping - repair - acquisition_cost
        )
        return NetProfitResult(
            gross_resale_value=round(gross_resale_value, 2),
            marketplace_fee=round(marketplace_fee, 2),
            shipping_cost=round(shipping, 2),
            repair_cost=round(repair, 2),
            acquisition_cost=round(acquisition_cost, 2),
            net_profit=round(net_profit, 2),
        )


@dataclass(frozen=True)
class NetProfitResult:
    gross_resale_value: float
    marketplace_fee: float
    shipping_cost: float
    repair_cost: float
    acquisition_cost: float
    net_profit: float
