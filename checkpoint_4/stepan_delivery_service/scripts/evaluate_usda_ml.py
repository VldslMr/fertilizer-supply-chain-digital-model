"""Ablation: identical CatBoost architecture with/without lagged USDA freight.
Candidate chosen only on pre-2024 monthly chronological validation.
"""
from pathlib import Path
import sys,json,time,hashlib
from dataclasses import replace,asdict
import numpy as np,pandas as pd,joblib
ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT/"src"),str(ROOT/"scripts")]
from urea_ml.usda_features import LEVEL,TREND,add_usda_features
from improve_models import (ALL,FEATURE_SETS,FOLDS,TEST,evaluate,fit,predict,train_set,
                            data_inputs,add_history_features,summarize,score)
P=ROOT/"data/processed"; OUT=ROOT/"reports/freight_ml"; MOD=ROOT/"models/freight_ml"
OUT.mkdir(exist_ok=True,parents=True); MOD.mkdir(exist_ok=True,parents=True)
base=ALL["cat_full_raw_weight24"]
FEATURE_SETS["full_usda_level"]=FEATURE_SETS["full"]+LEVEL
FEATURE_SETS["full_usda_trend"]=FEATURE_SETS["full"]+LEVEL+TREND
CANDIDATES=[base,replace(base,id="cat_usda_level",features="full_usda_level"),
            replace(base,id="cat_usda_level_trend",features="full_usda_trend")]
CONFIGS={c.id:c for c in CANDIDATES}
def sha(p): return hashlib.sha256(p.read_bytes()).hexdigest()
def main():
    start=time.time()
    exact,_=data_inputs()
    checked=pd.read_csv(P/"usda_grain_freight_monthly_checked.csv")
    hist=add_usda_features(add_history_features(exact,exact),checked)
    assert hist.observation_id.tolist()==exact.observation_id.tolist()
    pan={"exact":(hist,hist)}
    validation=pd.read_csv(ROOT/"reports/improvement/monthly_validation_predictions.csv")
    validation=validation[validation.model_id.isin([base.id,"last_available"])].copy()
    oldtest=pd.read_csv(ROOT/"reports/improvement/retrospective_test_predictions.csv")
    oldtest=oldtest[oldtest.model_id.isin([base.id,"last_available","catboost_original"])].copy()
    # Do not train/score on a different observation set.
    refs=set(validation.loc[validation.model_id.eq(base.id),"observation_id"])
    val=[validation]
    for c in CANDIDATES[1:]:
        data=evaluate(c,pan,FOLDS,"monthly")
        assert set(data.observation_id)==refs
        val.append(data)
        print(c.id,"validation MAE",score(data,data.prediction_usd_per_t)["mae"],flush=True)
    val=pd.concat(val,ignore_index=True)
    vf,vr=summarize(val)
    val.to_csv(OUT/"usda_validation_predictions.csv",index=False)
    vf.to_csv(OUT/"usda_validation_folds.csv",index=False)
    vr.to_csv(OUT/"usda_validation_metrics.csv",index=False)
    selected=vr[vr.model_id.isin(CONFIGS)].iloc[0].model_id
    lock={"selected_ml":selected,"selection":"Lowest mean of 3 chronological fold MAEs, 2018–23, among unchanged base CatBoost and two USDA variants; no 2024–26 data used for selection",
          "retrospective_not_blind":True,"asof_month":"2026-12","latest_allowed_label_month":"2026-10","lag_months":2,
          "feature_source":"USDA US-Japan grain dry bulk rate proxy; not urea or a global benchmark",
          "publication_vintage_verified":False}
    (OUT/"usda_locked_selection.json").write_text(json.dumps(lock,indent=2))
    print("LOCKED",selected,flush=True)
    test=[oldtest]
    refs=set(oldtest.loc[oldtest.model_id.eq(base.id),"observation_id"])
    for c in CANDIDATES[1:]:
        data=evaluate(c,pan,[TEST],"monthly")
        assert set(data.observation_id)==refs
        test.append(data)
        print(c.id,"test MAE",score(data,data.prediction_usd_per_t)["mae"],flush=True)
    test=pd.concat(test,ignore_index=True)
    assert test.groupby("model_id").observation_id.nunique().eq(519).all()
    tf,tm=summarize(test)
    test.to_csv(OUT/"usda_test_predictions.csv",index=False)
    tf.to_csv(OUT/"usda_test_folds.csv",index=False)
    tm.to_csv(OUT/"usda_test_metrics.csv",index=False)
    print("TEST",tm[["model_id","n","mae","wape_pct"]].to_string(index=False),flush=True)
    # Frozen December model: no labels beyond October allowed.
    cfg=CONFIGS[selected]
    train=train_set(hist,cfg,lock["latest_allowed_label_month"])
    assert train.month.max()<=lock["latest_allowed_label_month"]
    model=fit(cfg,train)
    path=MOD/"selected_dec2026.joblib";joblib.dump(model,path,compress=3)
    sample=hist[hist.month.eq("2026-11")].head(5)
    np.testing.assert_allclose(predict(cfg,model,sample),predict(cfg,joblib.load(path),sample),rtol=1e-10)
    vs=val[val.model_id.eq(selected)]
    q90=float(np.quantile(vs.absolute_error_usd_per_t,.90,method="higher"))
    tsel=test[test.model_id.eq(selected)]
    meta={**lock,"config":asdict(cfg),"features":FEATURE_SETS[cfg.features],"model_sha256":sha(path),
          "train_rows":len(train),"training_last_month":train.month.max(),"dataset_sha256":sha(P/"ml_experiment_exact.csv"),
          "usda_sha256":sha(P/"usda_grain_freight_monthly_checked.csv"),
          "validation_q90_absolute_error":q90,"retrospective_q90_band_coverage":float((tsel.absolute_error_usd_per_t<=q90).mean()),
          "target_scope":"monthly combined transport charges in USD/t, not direct spot quote or individual parcel"}
    (MOD/"manifest.json").write_text(json.dumps(meta,indent=2))
    print("seconds",round(time.time()-start,1),flush=True)
if __name__=="__main__":main()
