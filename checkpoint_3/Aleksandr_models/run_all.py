"""Reproduce offline calculations using the bundled historical snapshot."""
from pathlib import Path
import subprocess, sys, os
ROOT=Path(__file__).resolve().parent
STEPS=['build_transport.py','run_experiment.py','train_news.py','analyze_events.py','run_stage7.py','build_monthly.py']
if __name__=='__main__':
    env=os.environ.copy();env['MPLBACKEND']='Agg';env.setdefault('OPENBLAS_NUM_THREADS','1');env.setdefault('OMP_NUM_THREADS','1')
    for script in STEPS:
        print('\n===',script,'===',flush=True)
        subprocess.run([sys.executable,str(ROOT/'src'/script)],cwd=ROOT,env=env,check=True)
    print('All offline calculations completed.',flush=True)
