# Sold-comparable valuation provider selection

MAIE must use completed-sale observations from an authorized source. Scraping
marketplace results or using active listing prices as sold comparables is not
acceptable because it can overstate realized resale value.

The provider contract is `PricingProvider`; implementations return
`ComparableProduct` observations containing a sale price and, when available,
product identity, condition, sale date, and source. Live providers must:

1. Use documented terms and an approved API or licensed data feed.
2. Preserve the source and sale timestamp for each observation.
3. Apply marketplace currency normalization before valuation.
4. Filter out observations outside the selected category and model scope.
5. Record rate limits and quota handling.
6. Fail closed: an unavailable source must produce no valuation, not a zero
   or fabricated estimate.

`FixturePricingProvider` provides fixture-backed validation of this contract.
It is test infrastructure, not a production price source. Production
implementations should remain isolated behind `PricingProvider` so the valuation
engine does not depend on marketplace-specific APIs.
