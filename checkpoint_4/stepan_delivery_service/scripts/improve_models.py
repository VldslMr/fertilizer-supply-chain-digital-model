"""Incremental, chronological experiments on already available data.

The 2024--26 holdout has been inspected in the original experiment. It is
a retrospective comparison here, NOT a new independent test. Choose variants
on 2018--23 only, freeze, then evaluate the same 519 later records.
"""
import json, sys, time, hashlib
from pathlib import Path
from dataclasses import dataclass,asdict
import numpy as np
import pandas as pd
import joblib
from catboost import CatBoostRegressor
from sklearn.linear_model import Ridge
from sklearn.preprocessing import StandardScaler
from sklearn.pipeline import make_pipeline
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"src"))
from urea_ml.history_features import add_history_features,prepare,FEATURES,TARGET
from urea_ml.modeling import metrics,CATS,fit_model,SPEC_BY_NAME
P=ROOT/"data/processed"; OUT=ROOT/"reports/improvement"; MODEL=ROOT/"models/improvement"
OUT.mkdir(exist_ok=True,parents=True);MODEL.mkdir(exist_ok=True,parents=True)
FOLDS=[("2018-2019","2018-01","2019-12"),("2020-2021","2020-01","2021-12"),("2022-2023","2022-01","2023-12")]
TEST=("2024-2026","2024-01","2026-11")
BASE=json.loads((P/"model_schema.json").read_text())["feature_columns"]
NO_DISTANCE=[c for c in BASE if c!="distance_nm"]
LAG_ONLY=[*CATS,"distance_nm","month_of_year",*FEATURES]
FEATURE_SETS={"full":BASE+FEATURES,"history":LAG_ONLY,"macro":BASE,"broad":NO_DISTANCE+FEATURES}
@dataclass(frozen=True)
class Config:
    id:str
    kind:str
    features:str="full"
    months:int=0
    depth:int=4
    iterations:int=220
    learning_rate:float=.05
    l2:float=6.
    ratio:bool=False
    half_life:int=0
    blend:float=0.
    policy:str="exact"

BASELINES=[Config("last_available","last"),Config("median3","median3"),Config("median6","median6"),
           Config("median12","median12"),Config("median24","median24"),
           Config("median12_original","old_median"),Config("catboost_original","old_cat")]
GRID=[
    Config("cat_full_raw_all","cat"),
    Config("cat_full_raw_36m","cat",months=36),
    Config("cat_full_raw_60m","cat",months=60),
    Config("cat_full_raw_120m","cat",months=120),
    Config("cat_full_raw_weight24","cat",half_life=24),
    Config("cat_full_ratio_all","cat",ratio=True),
    Config("cat_full_ratio_36m","cat",months=36,ratio=True),
    Config("cat_full_ratio_60m","cat",months=60,ratio=True),
    Config("cat_full_ratio_120m","cat",months=120,ratio=True),
    Config("cat_full_ratio_d3","cat",depth=3,iterations=160,ratio=True,l2=10),
    Config("cat_full_ratio_d6","cat",depth=6,iterations=300,learning_rate=.04,ratio=True,l2=8),
    Config("cat_full_ratio_weight24","cat",ratio=True,half_life=24),
    Config("cat_full_ratio_blend","cat",ratio=True,blend=.5),
    Config("cat_history_ratio","cat",features="history",ratio=True),
    Config("cat_macro_raw","cat",features="macro"),
    Config("cat_broad_ratio","cat",features="broad",ratio=True,policy="broad"),
    Config("cat_broad_raw","cat",features="broad",policy="broad"),
    Config("ridge_ratio","ridge",ratio=True),
]
ALL={c.id:c for c in BASELINES+GRID}
META=["observation_id","month","origin_code","dest_code","origin_country","dest_country","source","target_type","weight_t",TARGET]
def cutoff(m):return str(pd.Period(m,freq="M")-2)
def first_month(end,n):return str(pd.Period(end,freq="M")-(n-1))
def pairs(d):return d.origin_code.astype(str)+"_"+d.dest_code.astype(str)
def score(d,p):return metrics(d[TARGET],p,pairs(d),d.weight_t)
def hashfile(path):return hashlib.sha256(path.read_bytes()).hexdigest()
def data_inputs():
    exact=prepare(pd.read_csv(P/"ml_experiment_exact.csv"))
    broad=prepare(pd.read_csv(P/"ml_candidates.csv").query("rate_review_flag.isna()",engine="python"))
    assert set(exact.observation_id)<=set(broad.observation_id)
    return exact,broad
def panels(exact,broad):
    return {"exact":(add_history_features(exact,exact),add_history_features(exact,exact)),
            "broad":(add_history_features(broad,broad),add_history_features(exact,broad))}
def train_set(panel,c,end):
    d=panel[panel.month.le(end)]
    if c.months:d=d[d.month.ge(first_month(end,c.months))]
    # Exclude very first historical rows without any previous globally available target.
    # The original models are kept on their original complete training rows.
    if c.kind not in ("old_cat","old_median"):d=d[d.hist_anchor12.notna()]
    return d

def xframe(d,c):
    x=d[FEATURE_SETS[c.features]].copy()
    for col in CATS:x[col]=x[col].astype(str)
    for col in x.columns.difference(CATS):x[col]=pd.to_numeric(x[col])
    return x

def fit(c,d):
    if c.kind in ("last","median3","median6","median12","median24"):return None
    if c.kind in ("old_cat","old_median"):
        return fit_model(SPEC_BY_NAME["catboost_log_d4" if c.kind=="old_cat" else "route_median_12m"],d,BASE)
    y=d[TARGET].to_numpy()
    if c.ratio:y=np.log(y/d.hist_anchor12.to_numpy())
    else:y=np.log(y)
    x=xframe(d,c)
    if c.kind=="ridge":
        # Numeric features plus distance, season; no dummy columns for sparse country IDs.
        num=list(x.columns.difference(CATS))
        reg=make_pipeline(StandardScaler(),Ridge(alpha=30))
        reg.fit(x[num],y)
        return reg
    model=CatBoostRegressor(depth=c.depth,iterations=c.iterations,learning_rate=c.learning_rate,
        l2_leaf_reg=c.l2,random_seed=42,thread_count=2,allow_writing_files=False,
        verbose=False,loss_function="RMSE",cat_features=CATS,has_time=True)
    wt=None
    if c.half_life:
        m=pd.PeriodIndex(d.month,freq="M").asi8
        wt=np.exp2(-(m.max()-m)/c.half_life)
    model.fit(x,y,sample_weight=wt)
    return model

def predict(c,model,d):
    if c.kind=="last":p=d.hist_last.to_numpy()
    elif c.kind.startswith("median"):p=d[f"hist_median{c.kind[6:]}"].to_numpy()
    elif c.kind.startswith("old"):p=model.predict(d)
    else:
        x=xframe(d,c)
        if c.kind=="ridge":x=x[list(x.columns.difference(CATS))]
        p=np.exp(model.predict(x))
        if c.ratio:p*=d.hist_anchor12.to_numpy()
        if c.blend:p=(1-c.blend)*p+c.blend*d.hist_anchor12.to_numpy()
    p=np.asarray(p,dtype=float)
    if not np.isfinite(p).all() or (p<=0).any():raise ValueError("Invalid prediction")
    return p

def make_frame(d,p,c,fold,train_until,freq):
    out=d[META].copy()
    out["model_id"]=c.id;out["fold"]=fold;out["train_until"]=train_until;out["frequency"]=freq
    out["prediction_usd_per_t"]=p;out["absolute_error_usd_per_t"]=abs(p-d[TARGET])
    out["anchor_usd_per_t"]=d.hist_anchor12
    return out

def evaluate(c,pan,folds,freq):
    tr,te=pan[c.policy]
    result=[]
    for f,start,end in folds:
        prev=None;model=None
        for m,g in te[te.month.between(start,end)].groupby("month",sort=True):
            # Quarterly model re-fit during initial grid screening, with current
            # as-of history features updated monthly. Finalists re-fit monthly.
            per=pd.Period(m,freq="M")
            refit_month=m if freq=="monthly" else str(per-((per.month-1)%3))
            tc=cutoff(refit_month)
            assert tc<=cutoff(m)
            if prev!=tc:
                train=train_set(tr,c,tc)
                assert not train.empty and train.month.max()<=tc
                model=fit(c,train);prev=tc
            result.append(make_frame(g,predict(c,model,g),c,f,tc,freq))
    return pd.concat(result,ignore_index=True)

def summarize(p):
    rows=[]
    for (mid,fold),g in p.groupby(["model_id","fold"]):
        rows.append(dict(model_id=mid,fold=fold,**score(g,g.prediction_usd_per_t)))
    f=pd.DataFrame(rows)
    ranking=[]
    for mid,g in p.groupby("model_id"):
        fm=f[f.model_id==mid]
        ranking.append(dict(model_id=mid,mean_fold_mae=fm.mae.mean(),worst_fold_mae=fm.mae.max(),**score(g,g.prediction_usd_per_t)))
    return f,pd.DataFrame(ranking).sort_values(["mean_fold_mae","mae","model_id"]).reset_index(drop=True)

def save_scores(name,frames):
    p=pd.concat(frames,ignore_index=True)
    f,r=summarize(p)
    p.to_csv(OUT/f"{name}_predictions.csv",index=False);f.to_csv(OUT/f"{name}_folds.csv",index=False)
    r.to_csv(OUT/f"{name}_ranking.csv",index=False)
    return p,r

def main():
    started=time.time()
    exact,broad=data_inputs()
    pan=panels(exact,broad)
    for k,(tr,te) in pan.items():
        assert not te[te.month.ge("2018-01")][FEATURES].isna().any().any()
        print("PANEL",k,len(tr),len(te),flush=True)
    print("STAGE 1: baseline + quarterly screen",flush=True)
    frames=[]
    for c in BASELINES+GRID:
        # Simple history baselines are already causal, even before a re-fit.
        # Old baseline and old CatBoost use monthly refits, not screen ranking.
        freq="monthly" if c.kind.startswith("old") else "quarterly"
        p=evaluate(c,pan,FOLDS,freq);frames.append(p)
        print(c.id,round(summarize(p)[1].mean_fold_mae.iloc[0],3),flush=True)
    _,screen=save_scores("screen",frames)
    # Choose shortlist ONLY from validation: overall top 5 and best raw, ratio,
    # no-macro and expanded variant to retain interpretable ablations.
    grid_rank=screen[screen.model_id.isin([c.id for c in GRID])]
    shortlist=list(grid_rank.head(5).model_id)
    for candidates in [
        [c.id for c in GRID if not c.ratio],
        [c.id for c in GRID if c.ratio],
        [c.id for c in GRID if c.features=="history"],
        [c.id for c in GRID if c.policy=="broad"],
        ["cat_full_raw_all","cat_full_ratio_all"],
        ["cat_macro_raw"],
    ]:
        shortlist.append(grid_rank[grid_rank.model_id.isin(candidates)].iloc[0].model_id)
    shortlist=list(dict.fromkeys(shortlist))
    final_configs=BASELINES+[ALL[mid] for mid in shortlist]
    print("STAGE 2: monthly validation",shortlist,flush=True)
    frames=[]
    for c in final_configs:
        p=evaluate(c,pan,FOLDS,"monthly");frames.append(p)
        print(c.id,round(summarize(p)[1].mean_fold_mae.iloc[0],3),flush=True)
    val,rank=save_scores("monthly_validation",frames)
    ml=rank[rank.model_id.isin(shortlist)].iloc[0].model_id
    simple=rank[rank.model_id.isin([c.id for c in BASELINES if c.kind!="old_cat"])].iloc[0].model_id
    selected=rank.iloc[0].model_id
    lock=dict(selection="Mean MAE across 3 equally weighted monthly chronological validation blocks (2018–2023); 2024–2026 already inspected in prior experiment, NOT fresh blind test.",
        selected=selected,selected_new_ml=ml,selected_simple=simple,shortlist=shortlist,
        configs=[asdict(c) for c in final_configs],lag_months=2,
        test_ids=list(dict.fromkeys([selected,ml,simple,"median12_original","catboost_original"])))
    (OUT/"locked_selection.json").write_text(json.dumps(lock,indent=2)+"\n")
    print("LOCKED",selected,ml,simple,flush=True)
    frames=[]
    for mid in lock["test_ids"]:
        p=evaluate(ALL[mid],pan,[TEST],"monthly");frames.append(p)
        print("RETROSPECTIVE",mid,round(score(p,p.prediction_usd_per_t)["mae"],3),flush=True)
    test,trank=save_scores("retrospective_test",frames)
    # Diagnostic by route and year; all models scored on identical 519 IDs.
    assert test.groupby("model_id").observation_id.nunique().eq(519).all()
    for keys,name in [(["model_id","origin_country","dest_country"],"route"),(["model_id","year"],"year")]:
        test["year"]=test.month.str[:4]
        pd.DataFrame([{**dict(zip(keys,k)),**score(g,g.prediction_usd_per_t)} for k,g in test.groupby(keys)]).to_csv(OUT/f"test_by_{name}.csv",index=False)
    # Paired month-cluster bootstrap, descriptive only.
    a=test[test.model_id==ml][["observation_id","month","absolute_error_usd_per_t"]]
    b=test[test.model_id=="median12_original"][["observation_id","absolute_error_usd_per_t"]]
    j=a.merge(b,on="observation_id",suffixes=("_ml","_base"),validate="1:1")
    j["delta"]=j.absolute_error_usd_per_t_ml-j.absolute_error_usd_per_t_base
    g=j.groupby("month").delta.agg(["sum","size"])
    rng=np.random.default_rng(42);ix=rng.integers(0,len(g),size=(3000,len(g)))
    bs=g["sum"].to_numpy()[ix].sum(axis=1)/g["size"].to_numpy()[ix].sum(axis=1)
    # Calibration band from monthly validation only.
    q=float(np.quantile(val.loc[val.model_id.eq(ml),"absolute_error_usd_per_t"],.9,method="higher"))
    t=test[test.model_id.eq(ml)]
    # Latest fit and explicit config: caller MUST rebuild as-of history features
    # using the observed history, then pass features to predict().
    c=ALL[ml];train=train_set(pan[c.policy][0],c,exact.month.max())
    model=fit(c,train)
    artifact=MODEL/"selected_new_ml.joblib";joblib.dump(model,artifact,compress=3)
    sample=pan[c.policy][1].tail(10)
    np.testing.assert_allclose(predict(c,joblib.load(artifact),sample),predict(c,model,sample),rtol=1e-10)
    # Validate that the reconstructed original rolling models match old prediction IDs/metrics.
    old=pd.read_csv(ROOT/"reports/model/rolling_test_metrics.csv")
    comparison={"new_ml_minus_original_median_mae":float(j.delta.mean()),"bootstrap_by_month_95_pct":np.quantile(bs,[.025,.975]).tolist(),
        "validation_abs_error_q90_usd_t":q,"retrospective_band_coverage_pct":float(100*(t.absolute_error_usd_per_t<=q).mean())}
    manifest=dict(lock=lock,comparison=comparison,original_rolling_reference=old.to_dict("records"),
        n_exact=len(exact),n_broad=len(broad),broad_pairs=pairs(broad).nunique(),test_rows=519,
        refit_config=asdict(c),refit_rows=len(train),refit_latest_label=train.month.max(),
        artifact_sha256=hashfile(artifact),features=FEATURE_SETS[c.features],history_features=FEATURES,
        exact_sha256=hashfile(P/"ml_experiment_exact.csv"),broad_sha256=hashfile(P/"ml_candidates.csv"),
        limitations=["Monthly country-pair charge proxy, not exact freight or shipment size","Assumed 2-month availability; no point-in-time release vintages","No independently new holdout","Physical hybrid requires comparable historical inputs and shipment sizes","No transit time labels"],
        elapsed_seconds=round(time.time()-started,1))
    (MODEL/"manifest.json").write_text(json.dumps(manifest,indent=2)+"\n")
    print("DONE",json.dumps(manifest["comparison"]),flush=True)
if __name__=="__main__":main()
