# UNCTAD-assisted cold-route estimates (v4)

## What is new
The annual source is now an actual input to an estimation function for the 11 country pairs that have no monthly urea target. It is not expanded into artificial monthly targets. The other 19 monthly-covered pairs retain their existing models; 3 pairs remain without statistical price coverage. Port IDs are representative ports, not observed voyages.

The input rates are experimental/estimated UNCTAD–World Bank HS 3102 sea transport charges, annual 2016–2021. HS 3102 includes nitrogenous fertilizers other than urea. Filter provenance: user confirmed HS 3102 / Sea; dimensions were not in the file. The monthly target is a combined transport-charge proxy (also potentially includes insurance). These are not verified spot freight quotes or terminal tariffs.

## Method
For a monthly query, use only monthly observations dated query month minus two months or earlier (assumed publication lag). Exclude the entire target country pair. Compute each eligible donor's median rate in the most recent six available calendar months (at least three observations); divide by that donor's 2016–2021 annual median. The median of donor ratios is the market adjustment. Require at least five donors. Multiply the target pair annual median by this factor. The selected cold-route estimator is a 25% weight on this adjusted reference and 75% on the existing monthly regional/global history fallback. Alternatives were pre-specified: latest-year adjusted, regional market ratio, alternative mixture weights, baseline only. June 2024 is the first assumed eligible month after the May 22, 2024 date visible on the user's screenshot; the December 2026 export is not archived historical vintages. Annual donor estimates may share inputs with monthly customs data.

## Validation
- Selection dates: June 2024–December 2025, 290 eligible observations, each monthly target pair excluded while producing its estimate.
- 2026 evaluation: 128 observations from 18 pairs with annual overlap; identical rows for all methods. For each outer held-out pair, all its monthly labels are removed from internal selection and estimation. Each calibration pair is itself excluded during prediction. The old CatBoost cold predictions were trained through November 2023; latest donor history uses M–2. The 2026 data were previously examined in earlier project analyses, so the results are retrospective, not independent future validation.
- MAE (USD/t): prior cold CatBoost 14.29; prior simple cold fallback 13.86; static latest annual 15.97; nested annual-assisted selection 13.05. WAPE 37.64%, 36.53%, 42.08%, 34.39%, respectively. This is roughly 8.6% lower MAE than old cold ML, and 5.9% lower than simple fallback. Not a claim of accuracy on the 11 unobserved routes.
- Seventeen folds selected the 25% mixture and one selected the 50% mixture; full calibration selected 25%. Do not choose the higher 50% weight just because its retrospective 2026 MAE happened to be lower.
- 11 new estimates for December 2026 use data through October 2026; 12 market donors, market factor 1.7641. No route-specific December rates were observed. MAE on these 11 cannot be measured until actual observations become available. They are approximate, especially for short sea routes and routes with no regional donors.
- Existing models, training data and API remain unchanged.

## Usage
Run from the root (dependencies already in requirements-ml.txt):
```bash
python scripts/evaluate_annual_anchor.py
python scripts/example_annual_delivery.py
python -m unittest discover -s tests -v
```
`src/urea_ml/annual_anchor.py`: dynamic estimator for supported normal route IDs and a month, separate from the previous CatBoost models. `src/urea_ml/annual_delivery.py`: optional server-callable adapter taking origin port, destination port, cargo tonnes and the December 2026 snapshot. Only precomputed directed port pairs are accepted; unsupported pairs return an explicit status (or invalid route error). The function accepts the physical calculator as a callable to validate single-vessel cargo range and return estimated time. This can later be added as a separate endpoint, not a replacement of /logistics/calculate. `scripts/example_annual_delivery.py` shows the call.

The total statistical charge is **reference USD/t × tonnes**; this scaling is an assumption and the historic monthly weights are aggregated flows, not individual voyage sizes. Example Oman–India, 40,000 tonnes: $34.17/t and $1,366,737 indicative total; old physical estimate uses 2026 Q1 rates and returns $628,898 and 17.219 days. The disagreement means the result should be shown as an experimental reference separately, not silently overwrite a commercial price estimate. No independently verified delivery duration is available; distance and time remain physical estimates. The new price is not a forecast of the no-red-sea route or an arbitrary future month.

## Files
- data/processed/unctad_cold_route_estimates.csv — 11 route estimates with component rates, factor, cutoff, donor count.
- reports/unctad_anchor/ — holdout predictions, metrics, selection and test output.
- Existing monthly models and annual data from v3 preserved.
