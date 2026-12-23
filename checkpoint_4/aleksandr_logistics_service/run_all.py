"""Offline release runner. Never downloads holdout records.
python run_all.py            # verify raw inputs, packaged results and tests
python run_all.py --rebuild  # additionally rerun chronological training/reports
"""
from pathlib import Path
import argparse
import json
import subprocess
import sys
import pandas as pd
import numpy as np
from download_cif import validate_response
from prepare_cif import prepare

ROOT=Path(__file__).resolve().parent

def verify_cache():
    data=ROOT/'data/cif_download'
    months=[x.strftime('%Y%m') for x in pd.period_range('2015-04','2023-09',freq='M')]
    paths=sorted(data.joinpath('cache').glob('*.json'))
    if [p.stem for p in paths]!=months:raise ValueError('Missing or unexpected monthly cache files')
    raw=pd.DataFrame([r for p in paths for r in validate_response(json.loads(p.read_text(encoding='utf-8')),p.stem)])
    rebuilt=prepare(raw)
    bundled=pd.read_csv(data/'route_cif_pretest.csv',parse_dates=['date'])
    key=['date','origin','dest']
    left=rebuilt.sort_values(key).reset_index(drop=True)
    right=bundled.sort_values(key).reset_index(drop=True)
    pd.testing.assert_frame_equal(left[key],right[key])
    for c in ('tonnes','cif_usd_t'):
        np.testing.assert_allclose(left[c],right[c],rtol=1e-10,equal_nan=True)
    if not right.api_month_downloaded.all():raise ValueError('Incomplete original API responses')
    usable=left.tonnes.ge(100)&left.cif_usd_t.gt(0)&np.isfinite(left.cif_usd_t)
    return dict(raw_months=len(months),raw_rows=len(raw),route_months=len(rebuilt),
                valid_prices=int(left.cif_usd_t.notna().sum()),usable_prices=int(usable.sum()),
                last_label_month=left.date.max().strftime('%Y-%m'),raw_cache_matches_processed=True)

def verify_outputs():
    pred=pd.read_csv(ROOT/'reports/rolling_predictions.csv')
    assert pred.target_month.max()<='2023-09'
    assert pred.actual.notna().all()
    assert not pred.duplicated(['origin','dest','as_of','horizon','model']).any()
    selected=pd.read_csv(ROOT/'reports/selected_validation_summary.csv')
    adapt=pd.read_csv(ROOT/'reports/adaptive_interval_metrics.csv').query("method=='adaptive'")
    demo=pd.read_csv(ROOT/'reports/adaptive_demo_forecast.csv')
    assert len(demo)==63
    if 'actual' in demo: assert demo.actual.isna().all()
    assert (demo.p10<=demo.p50).all() and (demo.p50<=demo.p90).all()
    assert (pd.PeriodIndex(demo.latest_calibration_target,freq='M')<=pd.PeriodIndex(demo.as_of,freq='M')-2).all()
    scenarios=pd.read_csv(ROOT/'reports/netback_scenarios_asof_2023_09.csv')
    assert len(scenarios)==252
    blocked=scenarios.status.eq('blocked')
    assert scenarios.loc[blocked,'netback_p50'].isna().all()
    assert scenarios.loc[~blocked,'netback_p50'].notna().all()
    return dict(validation_rows_by_horizon=selected.set_index('horizon').n.to_dict(),
                point_mse_ratio=selected.set_index('horizon').point_mse_ratio.to_dict(),
                adaptive_coverage=adapt.set_index('horizon').coverage.to_dict(),
                adaptive_p50_mse_ratio=adapt.set_index('horizon').central_mse_ratio.to_dict(),
                demonstration_routes=int(demo[['origin','dest']].drop_duplicates().shape[0]),
                scenario_rows=len(scenarios),blocked_rows=int(blocked.sum()),
                holdout_labels_used=False)

def call(*args):
    print('>',*args,flush=True)
    subprocess.run([sys.executable,*args],cwd=ROOT,check=True)

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--rebuild',action='store_true')
    args=parser.parse_args()
    cache=verify_cache()
    print('Cache verified:',cache,flush=True)
    if args.rebuild:
        for script in ('cif_model.py','report_cif.py','adaptive_intervals.py','report_netback.py'):
            call(script)
    final=verify_outputs()
    call('-m','unittest','discover','-s','tests','-v')
    print(json.dumps({**cache,**final,'full_rebuild':args.rebuild},indent=2),flush=True)

if __name__=='__main__':main()
