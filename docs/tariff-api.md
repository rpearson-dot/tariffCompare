# Tariff data format (schema version 1)

`GET /api/v1/export` (header `Authorization: Bearer <token>`) returns
`{"schema_version": 1, "exported_at": "...", "tariffs": [ ... ]}`. `GET /api/v1/tariffs` takes the filters `supplier`, `fuel`, `region`, `payment`. World Assistant reads this when a comparison is run, never on a timer.

One record is **one option**: a supplier has many (fixed 12 months, fixed 24, variable, Economy 7, time of use...) and each is its own record, per fuel, payment method and region.

| field | meaning |
|---|---|
| `id` | this copy's number (not stable across copies; use supplier+name+fuel+payment+region+meter) |
| `supplier`, `name` | who sells it and the tariff's own name |
| `fuel` | `electricity` or `gas` |
| `kind` | `fixed`, `variable`, `tracker`, `time_of_use` |
| `meter` | `single` (one rate), `economy7` (day and night), `multi` (three or more) |
| `payment` | `direct_debit`, `standard_credit`, `prepayment` |
| `region` | distribution region letter A to P, or `""` for everywhere |
| `rates[]` | `{label, pence_per_kwh, bands[]}`; bands are `{start, end, days}` wall-clock `HH:MM` in `Europe/London` and may cross midnight; exactly one rate has no bands (all other hours) |
| `standing_charge_p_day` | pence per day |
| `includes_vat` | **the VAT basis of every price above**. `false` means add VAT (5%) before comparing with a VAT-inclusive tariff |
| `exit_fee_gbp`, `term_months` | exit fee per fuel; fixed term length, if any |
| `valid_from`, `valid_to` | dates on sale |
| `requires_dual_fuel` | only sold with the same supplier's other fuel |
| `eligibility`, `notes`, `code` | in words; the supplier's own product code |
| `source` | `{kind, note, url, read_at}`: how it got in (`octopus_api`, `screenshot`, `pdf`, `text`, `typed`, `import`) |

`POST /api/v1/compare` prices a home's use against the stored tariffs. Its `current_tariffs` (`{electricity: {...}, gas: {...}}`, the same
fields as above) are what the home pays now, given inline and never saved. `POST /api/v1/bill` reads a bill's PDF into its use, region and
current tariffs, ready for that call.

`POST /api/v1/import` accepts the same envelope. A newer `schema_version` than the reader knows is refused, never half-read. Fields are added without bumping the version; a change of meaning bumps it.
