"""Reproduce the updated CP4 model from bundled real observations.

Run inside the project with Lisa's service as a sibling:
    python run_refresh.py --rebuild
For an unpacked standalone copy give --lisa-path <price_service.py>.
Without --rebuild only verify the saved forecast and run tests.
No network requests; see docs/REFRESH_2026_12.md for downloading updates.
"""
import argparse
import subprocess
import sys
from pathlib import Path
import pandas as pd
ROOT=Path(__file__).resolve().parent

def main():
    p=argparse.ArgumentParser()
    p.add_argument('--rebuild',action='store_true')
    p.add_argument('--lisa-path',type=Path)
    a=p.parse_args()
    if a.rebuild:
        subprocess.run([sys.executable,'prepare_market_refresh.py'],cwd=ROOT,check=True)
        for phase in ('pretest','test','live'):
            command=['integrated_cif.py','--phase',phase]
            if a.lisa_path is not None:command+=['--lisa-path',str(a.lisa_path.resolve())]
            subprocess.run([sys.executable,*command],cwd=ROOT,check=True)
        subprocess.run([sys.executable,'report_refresh.py'],cwd=ROOT,check=True)
    report=ROOT/'reports/refresh'
    for f in ('final_test_metrics.csv','live_cif_forecast.csv'):
        if not (report/f).is_file():raise FileNotFoundError(f'Run refresh rebuild: missing {f}')
    subprocess.run([sys.executable,'-m','unittest','discover','-s','tests','-v'],cwd=ROOT,check=True)
    print(pd.read_csv(report/'final_test_metrics.csv').to_string(index=False))
    print('Forecast snapshot:',pd.read_csv(report/'live_cif_forecast.csv').as_of.unique().tolist())
if __name__=='__main__':main()
