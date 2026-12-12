from analysis.valuation import ProfitModel


def test_profit_model_accounts_for_discount_fees_shipping_and_repair() -> None:
    profit = ProfitModel(
        marketplace_fee_rate=0.13,
        shipping_cost=10,
        repair_cost=25,
        resale_discount_rate=0.15,
    ).calculate(market_value=400, acquisition_cost=200)

    assert profit.gross_resale_value == 340
    assert profit.marketplace_fee == 44.2
    assert profit.net_profit == 60.8
    assert profit.acquisition_cost == 200


def test_profit_model_supports_listing_specific_overrides() -> None:
    profit = ProfitModel().calculate(
        market_value=500,
        acquisition_cost=300,
        shipping_cost=20,
        repair_cost=40,
        marketplace_fee_rate=0.10,
        resale_discount_rate=0.20,
    )

    assert profit.gross_resale_value == 400
    assert profit.marketplace_fee == 40
    assert profit.net_profit == 0
