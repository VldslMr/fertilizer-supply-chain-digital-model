"""Checkpoint 3: reproducible futures ablation, no final-test observations."""
import argparse
import sys
from pathlib import Path
import numpy as np
import pandas as pd
from sklearn.linear_model import Ridge
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

HERE = Path(__file__).resolve().parent
ELIZAVETA = HERE.parent / 'elizaveta_models'


def load_futures(path):
    raw = pd.read_csv(path, encoding='utf-8-sig')
    date = pd.to_datetime(raw['Дата'], format='%d.%m.%Y', errors='raise')
    close = pd.to_numeric(raw['Цена'].astype(str).str.replace(r'\s+', '', regex=True)
                          .str.replace('.', '', regex=False).str.replace(',', '.', regex=False), errors='raise')
    daily = pd.Series(close.to_numpy(), index=date, name='futures_price').sort_index()
    if daily.index.has_duplicates or daily.isna().any() or (daily <= 0).any():
        raise ValueError('Duplicate dates, missing or nonpositive prices')
    return daily.loc['2017-07-01':'2023-09-30']  # exclude partial June 2017, holdout


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--futures', type=Path, default=HERE / 'data/raw/ume_investing.csv')
    parser.add_argument('--elizaveta', type=Path, default=ELIZAVETA)
    parser.add_argument('--out', type=Path, default=HERE / 'results')
    args = parser.parse_args()
    sys.path.insert(0, str(args.elizaveta / 'src'))
    from ml_check import SEVEN, VAL_START, TEST_START, make_table, ratio, dm_pvalue
    prices = pd.read_csv(args.elizaveta / 'data/processed/prices_2009_monthly.csv', index_col=0, parse_dates=True).sort_index()
    prices = prices.loc[prices.index < TEST_START]  # remove test before creating targets
    daily = load_futures(args.futures)
    output, predictions = [], []
    args.out.mkdir(parents=True, exist_ok=True)
    for aggregation in ('mean', 'last'):
        f = getattr(daily.resample('MS'), aggregation)()
        extra = pd.DataFrame({'futures_return_1m': f.pct_change(fill_method=None),
                              'futures_basis': f / prices['urea'] - 1}).dropna()
        # Save validation-era engineered features only. No imputation before futures existed.
        extra.to_csv(args.out / f'features_{aggregation}.csv', index_label='date')
        for h in (1, 3):
            table = make_table(prices, h, extra).dropna()
            assert table.index.max() + pd.DateOffset(months=h) < TEST_START
            for alpha in (30, 100, 300):  # sensitivity only, no validation-based model selection
                variants = {'baseline': list(SEVEN), 'return': list(SEVEN) + ['futures_return_1m'],
                            'basis': list(SEVEN) + ['futures_basis'], 'both': list(SEVEN) + list(extra.columns)}
                results = {}
                for name, cols in variants.items():
                    rows = []
                    for origin in table.index[table.index >= VAL_START]:
                        known = table.loc[:origin - pd.DateOffset(months=h)]
                        if len(known) < 18:
                            continue
                        model = make_pipeline(StandardScaler(), Ridge(alpha=alpha))
                        model.fit(known[cols], known['y'])
                        prediction = model.predict(table.loc[[origin], cols])[0]
                        rows.append({'date': origin, 'fact': table.loc[origin, 'y'], 'forecast': prediction})
                    results[name] = pd.DataFrame(rows).set_index('date')
                base = results['baseline']
                for name, res in results.items():
                    assert res.index.equals(base.index)
                    r = float(ratio(res))
                    p = float(dm_pvalue(res.fact-res.forecast, base.fact-base.forecast, h)) if name != 'baseline' else np.nan
                    output.append(dict(aggregation=aggregation, horizon=h, alpha=alpha, model=name,
                                       mse_ratio=r, improvement_vs_baseline_pct=100*(1-r/ratio(base)),
                                       dm_p_vs_baseline=p, n=len(res), start=res.index.min().date(), end=res.index.max().date()))
                    if alpha == 100:
                        predictions.append(res.reset_index().assign(aggregation=aggregation, horizon=h, model=name))
    summary = pd.DataFrame(output)
    summary.to_csv(args.out / 'metrics.csv', index=False)
    pd.concat(predictions, ignore_index=True).to_csv(args.out / 'predictions_alpha100.csv', index=False)
    print(summary.query("alpha == 100").to_string(index=False, float_format=lambda x: f'{x:.6g}'))


if __name__ == '__main__':
    main()
