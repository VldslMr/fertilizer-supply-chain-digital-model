"""Model families and strict feature contract for monthly charge proxies."""
from dataclasses import dataclass
import numpy as np
import pandas as pd
from sklearn.compose import ColumnTransformer
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler
from sklearn.linear_model import Ridge
from sklearn.ensemble import ExtraTreesRegressor
from catboost import CatBoostRegressor

TARGET="cost_usd_per_t"
SEED=42
CATS=["origin_code","dest_code","origin_region","dest_region"]

@dataclass(frozen=True)
class Spec:
    name:str
    family:str
    params:dict
    transform:str="raw"


SPECS=[
    Spec("global_median","historical",{"kind":"global"}),
    Spec("route_median","historical",{"kind":"route"}),
    Spec("route_median_24m","historical",{"kind":"recent","months":24}),
    Spec("route_median_12m","historical",{"kind":"recent","months":12}),
    Spec("ridge_raw_a1","ridge",{"alpha":1.0}),
    Spec("ridge_raw_a10","ridge",{"alpha":10.0}),
    Spec("ridge_log_a1","ridge",{"alpha":1.0},"log1p"),
    Spec("ridge_log_a10","ridge",{"alpha":10.0},"log1p"),
    Spec("ridge_log_a30","ridge",{"alpha":30.0},"log1p"),
    Spec("extra_trees_log_leaf5","extra_trees",{"min_samples_leaf":5},"log1p"),
    Spec("extra_trees_log_leaf15","extra_trees",{"min_samples_leaf":15},"log1p"),
    Spec("catboost_mae_d4","catboost",{"depth":4,"iterations":350,"learning_rate":.05,"loss_function":"MAE"}),
    Spec("catboost_log_d4","catboost",{"depth":4,"iterations":350,"learning_rate":.05,"loss_function":"RMSE"},"log1p"),
    Spec("catboost_log_d6","catboost",{"depth":6,"iterations":500,"learning_rate":.04,"loss_function":"RMSE"},"log1p"),
    Spec("catboost_log_d4_recent","catboost",{"depth":4,"iterations":350,"learning_rate":.05,"loss_function":"RMSE","half_life_months":48},"log1p"),
]
SPEC_BY_NAME={x.name:x for x in SPECS}


def feature_frame(df,features):
    # Explicit whitelist; no label, current monthly mass, source, post-outcome values, or IDs.
    x=df.loc[:,features].copy()
    if x.isna().any().any():raise ValueError("Missing predictors")
    for c in CATS:x[c]=x[c].astype(str)
    for c in features:
        if c not in CATS:
            x[c]=pd.to_numeric(x[c],errors="raise").astype(float)
    if x.isna().any().any() or not np.isfinite(x[[c for c in features if c not in CATS]]).all().all():
        raise ValueError("Missing or non-finite predictors")
    return x


class HistoricalMedian:
    """Train-only hierarchical medians; no future observations at prediction."""
    def __init__(self,kind="route",months=None):
        self.kind=kind; self.months=months
    @staticmethod
    def _maps(d):
        pair=d.groupby(["origin_code","dest_code"])[TARGET].agg(["median","size"])
        region=d.groupby(["origin_region","dest_region"])[TARGET].agg(["median","size"])
        return ({k:float(v["median"]) for k,v in pair.iterrows() if v["size"]>=3},
                {k:float(v["median"]) for k,v in region.iterrows() if v["size"]>=3},
                float(d[TARGET].median()))
    def fit(self,d):
        self.pair,self.region,self.global_value=self._maps(d)
        if self.kind=="recent":
            end=pd.Period(d.month.max(),freq="M"); start=str(end-(self.months-1))
            recent=d[d.month.ge(start)]
            self.recent_pair,self.recent_region,self.recent_global=self._maps(recent)
        return self
    def predict(self,d):
        out=[]
        for r in d.itertuples():
            pair=(r.origin_code,r.dest_code); region=(r.origin_region,r.dest_region)
            if self.kind=="global":p=self.global_value
            elif self.kind=="recent":
                p=self.recent_pair.get(pair,self.pair.get(pair,self.recent_region.get(region,self.region.get(region,self.recent_global))))
            else:p=self.pair.get(pair,self.region.get(region,self.global_value))
            out.append(p)
        return np.asarray(out,dtype=float)


@dataclass
class FittedModel:
    spec:Spec
    features:list
    estimator:object
    def predict(self,df):
        if self.spec.family=="historical":
            pred=self.estimator.predict(df)
        else:
            pred=self.estimator.predict(feature_frame(df,self.features))
            if self.spec.transform=="log1p":pred=np.expm1(pred)
        pred=np.maximum(np.asarray(pred,dtype=float),0.)
        if not np.isfinite(pred).all():raise ValueError("Non-finite model prediction")
        return pred


def fit_model(spec,train,features):
    assert TARGET not in features and "weight_t" not in features
    if spec.family=="historical":
        return FittedModel(spec,list(features),HistoricalMedian(**spec.params).fit(train))
    x=feature_frame(train,features)
    y=train[TARGET].to_numpy(dtype=float)
    if spec.transform=="log1p":y=np.log1p(y)
    if spec.family in ("ridge","extra_trees"):
        num=[c for c in features if c not in CATS]
        pre=ColumnTransformer([("cat",OneHotEncoder(handle_unknown="ignore",sparse_output=False),CATS),
                               ("num",StandardScaler(),num)],remainder="drop")
        if spec.family=="ridge":reg=Ridge(**spec.params)
        else:reg=ExtraTreesRegressor(n_estimators=180,max_features=.8,random_state=SEED,n_jobs=2,**spec.params)
        est=Pipeline([("pre",pre),("model",reg)]).fit(x,y)
    elif spec.family=="catboost":
        params=spec.params.copy()
        half_life=params.pop("half_life_months",None)
        weights=None
        if half_life:
            month=pd.PeriodIndex(train.month,freq="M").asi8
            weights=np.exp2(-(month.max()-month)/half_life)
        est=CatBoostRegressor(**params,random_seed=SEED,thread_count=2,allow_writing_files=False,
                              verbose=False,l2_leaf_reg=6,cat_features=CATS,has_time=True)
        est.fit(x,y,sample_weight=weights)
    else:raise ValueError(spec.family)
    return FittedModel(spec,list(features),est)


def metrics(y,p,groups=None,weights=None):
    y=np.asarray(y,dtype=float);p=np.asarray(p,dtype=float)
    err=p-y;ae=np.abs(err)
    total=np.sum((y-y.mean())**2)
    result={"n":len(y),"mae":float(ae.mean()),"rmse":float(np.sqrt(np.mean(err**2))),
            "median_ae":float(np.median(ae)),"bias":float(err.mean()),
            "wape_pct":float(100*ae.sum()/np.abs(y).sum()),"r2":float(1-np.sum(err**2)/total) if total>0 else None}
    if groups is not None:
        result["route_macro_mae"]=float(pd.DataFrame({"g":np.asarray(groups),"ae":ae}).groupby("g").ae.mean().mean())
    if weights is not None:result["tonnage_weighted_mae"]=float(np.average(ae,weights=weights))
    return result
