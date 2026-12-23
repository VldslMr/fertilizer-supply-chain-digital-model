"""Reproducible monthly country-pair data preparation (no model fitting)."""
from pathlib import Path
import json
import re
import unicodedata
import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
KEY = ["month", "origin_code", "dest_code"]
SOURCE_RANK = {"comexstat": 0, "us_census": 0, "un_comtrade": 1}
MIN_BULK_T = 1000  # diagnostic cutoff on monthly flow, NOT shipment size
MIN_COVERAGE = 0.95
MACRO_LAG = 2  # conservative calendar-month availability proxy, not vintage history
ALIASES = {
    "Bahrein": 48, "Faroe Islands": 234, "Hong Kong": 344,
    "Russia": 643, "Turkey": 792, "United States": 842,
    "Virgin Islands (UK)": 92, "Brunei": 96, "Czech Republic": 203,
    "Dominican Republic": 214, "Korea, South": 410,
    # Not assigned to a UN Comtrade residual partner category.
    "Taiwan": 158, "Liechtenstein": 438,
}
EXTRA_COUNTRIES = [
    dict(country_code=158, country_name="Taiwan (source label)", region_id="E_ASIA", region_name="East Asia excl. China"),
    dict(country_code=438, country_name="Liechtenstein", region_id="OTHER_EUROPE", region_name="Other Europe"),
]


def norm(value):
    return re.sub("[^a-z0-9]", "", unicodedata.normalize("NFKD", str(value)).encode("ascii", "ignore").decode().lower())


def country_map(root):
    r = pd.read_csv(root / "data/reference/sea_corridors/work/routepack/country_region_map.csv")
    r = pd.concat([r, pd.DataFrame(EXTRA_COUNTRIES)], ignore_index=True)
    by_name = {norm(n): int(c) for n, c in zip(r.country_name, r.country_code)}
    by_name.update({norm(n): c for n, c in ALIASES.items()})
    return r, by_name


def cast_columns(df, columns):
    for col in columns:
        df[col] = pd.to_numeric(df[col], errors="coerce")
    return df


def read_brazil(root, name_to_code):
    parts = []
    for path in sorted((root / "data/raw/comexstat").glob("*.csv")):
        d = pd.read_csv(path, sep=";", encoding="utf-8-sig", dtype=str).apply(lambda c: c.str.strip())
        d["source_file"] = path.name
        d["source_row"] = np.arange(2, len(d)+2)
        parts.append(d)
    d = pd.concat(parts, ignore_index=True)
    assert d["SH6 Code"].eq("310210").all() and d["Via"].eq("MARITIMA").all()
    assert not d.duplicated(["Year", "Month", "Country", "State", "URF", "SH6 Code", "Via"]).any()
    d = cast_columns(d, ["Net Weight", "Freight (US$)", "Insurance (US$)", "US$ FOB", "CIF Value (US$)"])
    d["origin_code"] = d.Country.map(lambda n: name_to_code.get(norm(n)))
    assert not d.origin_code.isna().any(), d.loc[d.origin_code.isna(),"Country"].unique()
    d["dest_code"] = 76
    d["month"] = d.Year + "-" + d.Month.str.extract(r"^(\d+)", expand=False).str.zfill(2)
    d["weight_t"] = d["Net Weight"] / 1000
    d["freight_usd"] = d["Freight (US$)"]
    d["insurance_usd"] = d["Insurance (US$)"]
    d["fob_usd"] = d["US$ FOB"]
    d["cif_usd"] = d["CIF Value (US$)"]
    d["charges_usd"] = d.freight_usd + d.insurance_usd
    d["source"] = "comexstat"
    d["target_type"] = "declared_freight_plus_insurance"
    d["customs_unit"] = d.URF
    d["subnational_area"] = d.State
    d["origin_source_name"] = d.Country
    d["origin_source_code"] = ""
    consistent = (d.cif_usd-d.fob_usd-d.charges_usd).abs() <= 1
    d["eligible"] = (d.weight_t>0)&(d.freight_usd>0)&(d.insurance_usd>=0)&(d.fob_usd>0)&consistent
    d["ineligible_reason"] = np.select(
        [~(d.weight_t>0), ~(d.freight_usd>0), ~(d.insurance_usd>=0), ~(d.fob_usd>0), ~consistent],
        ["invalid_weight","missing_or_zero_freight","invalid_insurance","invalid_fob","cif_identity_mismatch"],
        default="")
    return d, {"raw_rows":len(d),"country_detail_rows":len(d),"cif_identity_mismatches":int((~consistent).sum())}


def read_usa(root, name_to_code):
    p=root/"data/raw/us_census/data-3.csv"
    a=pd.read_csv(p,dtype=str)
    assert a.I_COMMODITY.eq("310210").all() and a.COMM_LVL.eq("HS6").all()
    assert not a.duplicated(["YEAR","MONTH","CTY_CODE","DISTRICT","I_COMMODITY","COMM_LVL"]).any()
    countries=a[a.CTY_CODE.str.fullmatch(r"[1-9][0-9]{3}",na=False)].copy()
    nums=["VES_WGT_MO","VES_CHA_MO","VES_VAL_MO"]
    countries=cast_columns(countries,nums)
    total=countries[countries.DISTRICT.eq("-")].set_index(["YEAR","MONTH","CTY_CODE"])[nums]
    district=countries[~countries.DISTRICT.eq("-")].copy()
    summed=district.groupby(["YEAR","MONTH","CTY_CODE"])[nums].sum()
    check=summed.join(total,rsuffix="_total",how="outer")
    bad=0
    for col in nums:
        bad+=int((check[col].isna() | check[col+"_total"].isna() | ((check[col]-check[col+"_total"]).abs()>1)).sum())
    assert bad==0, f"US district totals mismatch: {bad}"
    d=district
    d["source_file"]=p.name
    d["source_row"]=d.index+2
    d["origin_code"]=d.CTY_NAME.map(lambda n:name_to_code.get(norm(n)))
    assert not d.origin_code.isna().any(), d.loc[d.origin_code.isna(),"CTY_NAME"].unique()
    d["dest_code"]=842
    d["month"]=d.YEAR+"-"+d.MONTH.str.zfill(2)
    d["weight_t"]=d.VES_WGT_MO/1000
    d["charges_usd"]=d.VES_CHA_MO
    # Customs/vessel trade valuation is retained distinctly, not called FOB.
    d["customs_value_usd"]=d.VES_VAL_MO
    d["source"]="us_census"
    d["target_type"]="vessel_import_charges"
    d["customs_unit"]=d.DISTRICT+" - "+d.DIST_NAME
    d["subnational_area"]=""
    d["origin_source_name"]=d.CTY_NAME
    d["origin_source_code"]=d.CTY_CODE
    d["eligible"]=(d.weight_t>0)&(d.charges_usd>0)
    d["ineligible_reason"]=np.select([~(d.weight_t>0),~(d.charges_usd>0)],["invalid_weight","missing_or_zero_charges"],default="")
    return d,{"raw_rows":len(a),"country_detail_rows":len(d),"excluded_group_or_total_rows":len(a)-len(d),"district_total_mismatches":bad}


def read_comtrade(root):
    parts=[]
    expected={"typeCode":"C","freqCode":"M","flowCode":"M","cmdCode":"310210","motCode":"2100","customsCode":"C00","partner2Code":"0"}
    for p in sorted((root/"data/raw/un_comtrade/monthly_import").glob("*.csv")):
        a=pd.read_csv(p,dtype=str)
        for k,v in expected.items():assert a[k].eq(v).all(),(p,k)
        a["source_file"]=p.name
        a["source_row"]=np.arange(2,len(a)+2)
        parts.append(a)
    a=pd.concat(parts,ignore_index=True)
    assert not a.duplicated(["period","reporterCode","partnerCode","partner2Code","flowCode","cmdCode","motCode","customsCode"]).any()
    d=a[a.partnerISO.str.fullmatch("[A-Z]{3}",na=False)&a.partnerCode.ne("0")].copy()
    d["origin_code"]=pd.to_numeric(d.partnerCode)
    d["dest_code"]=pd.to_numeric(d.reporterCode)
    d["month"]=d.period.str[:4]+"-"+d.period.str[4:6]
    d=cast_columns(d,["netWgt","cifvalue","fobvalue"])
    d["weight_t"]=d.netWgt/1000
    d["cif_usd"]=d.cifvalue
    d["fob_usd"]=d.fobvalue
    d["charges_usd"]=d.cif_usd-d.fob_usd
    d["source"]="un_comtrade"
    d["target_type"]="cif_minus_fob_proxy"
    d["origin_source_name"]=d.partnerDesc
    d["origin_source_code"]=d.partnerCode
    d["customs_unit"]=""
    d["subnational_area"]=""
    d["un_is_reported"]=d.isReported.eq("true")
    d["un_is_aggregate"]=d.isAggregate.eq("true")
    d["un_weight_estimated"]=d.isNetWgtEstimated.eq("true")
    d["eligible"]=(d.weight_t>0)&(d.cif_usd>d.fob_usd)&(d.fob_usd>0)
    d["ineligible_reason"]=np.select(
        [~(d.weight_t>0),~(d.cif_usd>0)|~(d.fob_usd>0),~(d.charges_usd>0)],
        ["invalid_weight","missing_or_zero_cif_fob","nonpositive_cif_minus_fob"],default="")
    return d,{"raw_rows":len(a),"country_detail_rows":len(d),"excluded_world_or_special_rows":len(a)-len(d)}


DETAIL_COLS=["source","source_file","source_row","month","origin_code","dest_code","origin_source_code","origin_source_name","customs_unit","subnational_area","weight_t","charges_usd","freight_usd","insurance_usd","cif_usd","fob_usd","customs_value_usd","target_type","un_is_reported","un_is_aggregate","un_weight_estimated","eligible","ineligible_reason"]
MONEY=["charges_usd","freight_usd","insurance_usd","cif_usd","fob_usd","customs_value_usd"]


def standardized_detail(d):
    return d.reindex(columns=DETAIL_COLS)


def aggregate_source(d):
    gcols=["source","target_type"]+KEY
    d=d.copy()
    d["known_weight_t"]=d.weight_t.where(d.weight_t>0,0)
    d["eligible_weight_t"]=d.weight_t.where(d.eligible,0)
    total=d.groupby(gcols,dropna=False).agg(
        detail_rows=("eligible","size"),eligible_detail_rows=("eligible","sum"),
        total_known_weight_t=("known_weight_t","sum"),weight_t=("eligible_weight_t","sum")).reset_index()
    v=d[d.eligible].copy()
    monetary=v.groupby(gcols)[MONEY].sum(min_count=1).reset_index()
    files=v.groupby(gcols).source_file.agg(lambda s:";".join(sorted(set(s)))).reset_index(name="source_files")
    flags=v.groupby(gcols)[["un_is_reported","un_is_aggregate","un_weight_estimated"]].agg(
        lambda x: x.dropna().any() if x.notna().any() else np.nan).reset_index()
    out=total.merge(monetary,on=gcols,how="left",validate="1:1").merge(files,on=gcols,how="left",validate="1:1").merge(flags,on=gcols,how="left",validate="1:1")
    out["mass_coverage"]=out.weight_t/out.total_known_weight_t.replace(0,np.nan)
    out["cost_usd_per_t"]=out.charges_usd/out.weight_t.replace(0,np.nan)
    out["freight_only_usd_per_t"]=out.freight_usd/out.weight_t.replace(0,np.nan)
    out["insurance_usd_per_t"]=out.insurance_usd/out.weight_t.replace(0,np.nan)
    out["positive_target"]=out.cost_usd_per_t.gt(0)&out.weight_t.gt(0)
    out["coverage_ok"]=out.mass_coverage.ge(MIN_COVERAGE)
    out["estimated_weight"]=out.un_weight_estimated.eq(True)
    return out


def select_sources(all_source):
    """Select one target per country-pair/month; prioritize valid national data over UN proxy."""
    valid=all_source[all_source.positive_target].copy()
    valid["source_rank"]=valid.source.map(SOURCE_RANK)
    valid["overlap_n"]=valid.groupby(KEY).source.transform("size")
    valid=valid.sort_values(KEY+["coverage_ok","estimated_weight","source_rank","source"],ascending=[True,True,True,False,True,True,True])
    valid["selected"]=~valid.duplicated(KEY,keep="first")
    overlap=valid[valid.overlap_n.gt(1)].copy()
    overlap=overlap.merge(valid[valid.selected][KEY+["source","cost_usd_per_t","weight_t"]].rename(columns={"source":"selected_source","cost_usd_per_t":"selected_cost_usd_per_t","weight_t":"selected_weight_t"}),on=KEY,validate="m:1")
    overlap["difference_usd_per_t"]=overlap.cost_usd_per_t-overlap.selected_cost_usd_per_t
    return valid[valid.selected].drop(columns=["source_rank","selected"]).copy(),overlap


def macro_data(root):
    p=root/"data/raw/world_bank/CMO-Historical-Data-Monthly.xlsx"
    a=pd.read_excel(p,sheet_name="Monthly Prices",header=None,engine="openpyxl")
    cols={str(v).strip():i for i,v in enumerate(a.iloc[4])}
    series={"Crude oil, Brent":"brent_usd_bbl","Crude oil, average":"crude_avg_usd_bbl",
            "Coal, Australian":"coal_australia_usd_t","Natural gas, US":"gas_us_usd_mmbtu",
            "Natural gas, Europe":"gas_europe_usd_mmbtu","Urea":"urea_usd_t"}
    w=a[a[0].astype(str).str.fullmatch(r"\d{4}M\d{2}")].copy()
    macro=pd.DataFrame({"month":w[0].str.replace("M","-",regex=False)})
    for name,key in series.items():macro[key]=pd.to_numeric(w[cols[name]],errors="coerce")
    macro=macro.reset_index(drop=True)
    p=root/"data/raw/ny_fed/gscpi_data.xls"
    g=pd.read_excel(p,sheet_name="GSCPI Monthly Data",engine="xlrd")
    g["month"]=pd.to_datetime(g.Date,format="%d-%b-%Y",errors="coerce").dt.strftime("%Y-%m")
    g["gscpi"]=pd.to_numeric(g.GSCPI,errors="coerce")
    g=g.dropna(subset=["month","gscpi"])[["month","gscpi"]]
    assert not macro.month.duplicated().any() and not g.month.duplicated().any()
    result=macro.merge(g,on="month",how="outer",validate="1:1").sort_values("month")
    return result[result.month.ge("1998-01")].reset_index(drop=True)


def attach_geography(d,countries,root):
    for side in ["origin","dest"]:
        r=countries.rename(columns={"country_code":side+"_code","country_name":side+"_country","region_id":side+"_region","region_name":side+"_region_name"})
        d=d.merge(r,on=side+"_code",how="left",validate="m:1")
    # Match the existing directed ports through their explicit Comtrade country codes.
    base=root/"baseline/urea_logistics_module/logistics/data"
    p=pd.read_csv(base/"ports.csv")
    r=pd.read_csv(base/"routes.csv")
    r=r[r.scenario.eq("normal")].copy()
    r=r.merge(p[["port_id","comtrade_country_code","region_id"]].rename(columns={"port_id":"origin_port_id","comtrade_country_code":"origin_code","region_id":"origin_region"}),on="origin_port_id",validate="m:1")
    r=r.merge(p[["port_id","comtrade_country_code","region_id"]].rename(columns={"port_id":"dest_port_id","comtrade_country_code":"dest_code","region_id":"dest_region"}),on="dest_port_id",validate="m:1")
    assert not r.duplicated(["origin_code","dest_code"]).any()
    exact=r[["origin_code","dest_code","route_id","origin_port_id","dest_port_id","distance_nm"]].rename(columns={"route_id":"reference_route_id","origin_port_id":"reference_origin_port","dest_port_id":"reference_dest_port","distance_nm":"exact_distance_nm"})
    d=d.merge(exact,on=["origin_code","dest_code"],how="left",validate="m:1")
    rg=r.groupby(["origin_region","dest_region"]).distance_nm.agg(["median","min","max","count"]).reset_index().rename(columns={"median":"region_proxy_distance_nm","min":"region_proxy_min_nm","max":"region_proxy_max_nm","count":"region_reference_routes"})
    d=d.merge(rg,on=["origin_region","dest_region"],how="left",validate="m:1")
    d["distance_nm"]=d.exact_distance_nm.fillna(d.region_proxy_distance_nm)
    d["route_match_type"]=np.select([d.exact_distance_nm.notna(),d.region_proxy_distance_nm.notna()],["country_pair_reference","same_directed_region_proxy"],default="no_reference")
    return d


def prepare(root=ROOT):
    root=Path(root)
    interim=root/"data/interim"; processed=root/"data/processed"; reports=root/"reports"
    for path in (interim,processed,reports):path.mkdir(parents=True,exist_ok=True)
    countries,names=country_map(root)
    details=[]; stats={}
    for reader,args in [(read_brazil,(root,names)),(read_usa,(root,names)),(read_comtrade,(root,))]:
        frame,audit=reader(*args)
        d=standardized_detail(frame)
        source=d.source.iloc[0]
        audit["eligible_detail_rows"]=int(d.eligible.sum())
        audit["ineligible_reasons"]={str(k):int(v) for k,v in d.loc[~d.eligible,"ineligible_reason"].value_counts().items()}
        stats[source]=audit
        d.to_csv(interim/f"{source}_detail.csv",index=False)
        details.append(d)
    all_source=pd.concat([aggregate_source(d) for d in details],ignore_index=True)
    all_source.to_csv(interim/"source_country_month.csv",index=False)
    for source,x in all_source.groupby("source"):
        stats[source]["source_country_month_rows"]=len(x)
        stats[source]["positive_country_month_rows"]=int(x.positive_target.sum())
        stats[source]["positive_mass_coverage_ge_95"]=int((x.positive_target&x.coverage_ok).sum())
    result,overlap=select_sources(all_source)
    overlap.to_csv(reports/"source_overlap.csv",index=False)
    result=attach_geography(result,countries,root)
    macro=macro_data(root)
    macro.to_csv(processed/"macro_monthly.csv",index=False)
    result["macro_month"]=(pd.PeriodIndex(result.month,freq="M")-MACRO_LAG).astype(str)
    macro_lag=macro.rename(columns={"month":"macro_month",**{c:c+"_lag2" for c in macro.columns if c!="month"}})
    result=result.merge(macro_lag,on="macro_month",how="left",validate="m:1")
    result["year"]=result.month.str[:4].astype(int)
    result["month_of_year"]=result.month.str[5:].astype(int)
    result["bulk_monthly_flow"]=result.weight_t.ge(MIN_BULK_T)
    result["rate_review_flag"]=np.select([result.cost_usd_per_t.lt(1),result.cost_usd_per_t.gt(300)],["under_1_usd_t","over_300_usd_t"],default="")
    result["model_candidate"]=result.bulk_monthly_flow & result.coverage_ok & ~result.estimated_weight & result.origin_region.notna() & result.dest_region.notna() & result.origin_code.ne(result.dest_code)
    result=result.sort_values(KEY).reset_index(drop=True)
    result.insert(0,"observation_id",result.month+"_"+result.origin_code.astype(str)+"_"+result.dest_code.astype(str))
    assert not result.duplicated(KEY).any()
    result.to_csv(processed/"freight_country_month.csv",index=False)
    ml=result[result.model_candidate].copy()
    ml.to_csv(processed/"ml_candidates.csv",index=False)
    exact=ml[ml.route_match_type.eq("country_pair_reference")]
    exact.to_csv(processed/"ml_candidates_exact_corridors.csv",index=False)
    dist=ml[ml.distance_nm.notna()]
    dist.to_csv(processed/"ml_candidates_with_distance.csv",index=False)
    # Safer starting set. Suspicious targets are retained in ml_candidates and reported,
    # but not included in the conservative experiment view. Sensitivity can include them.
    core=dist[dist.rate_review_flag.eq("")].copy()
    core_exact=core[core.route_match_type.eq("country_pair_reference")].copy()
    features=["origin_code","dest_code","origin_region","dest_region","distance_nm","month_of_year",
              "brent_usd_bbl_lag2","crude_avg_usd_bbl_lag2","coal_australia_usd_t_lag2",
              "gas_us_usd_mmbtu_lag2","gas_europe_usd_mmbtu_lag2","urea_usd_t_lag2","gscpi_lag2"]
    meta=["observation_id","month","source","target_type","route_match_type","reference_route_id",
          "origin_country","dest_country","weight_t","un_is_reported","un_is_aggregate","rate_review_flag"]
    for name,frame in [("ml_experiment_exact.csv",core_exact),("ml_experiment_with_proxy.csv",core)]:
        frame[meta+features+["cost_usd_per_t"]].to_csv(processed/name,index=False)
    (processed/"model_schema.json").write_text(json.dumps({
        "target":"cost_usd_per_t","unit":"USD per metric tonne; combined import transport charge proxy",
        "feature_columns":features,"categorical_features":["origin_code","dest_code","origin_region","dest_region"],
        "metadata_not_predictors":meta,"time_split_column":"month",
        "forbidden_predictors":["cost_usd_per_t","charges_usd","freight_usd","insurance_usd","cif_usd","fob_usd","customs_value_usd","weight_t","freight_only_usd_per_t","insurance_usd_per_t"],
        "warning":"Reference distance is not observed port-to-port distance; lags use latest available historical revisions, not point-in-time vintage data."
    },ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    routes=pd.read_csv(root/"baseline/urea_logistics_module/logistics/data/routes.csv")
    routes=routes[routes.scenario.eq("normal")][["route_id","origin_port_id","dest_port_id","distance_nm"]]
    cnt=exact.groupby("reference_route_id").agg(candidate_rows=("observation_id","size"),first_month=("month","min"),last_month=("month","max")).reset_index()
    cnt2=core_exact.groupby("reference_route_id").size().reset_index(name="core_rows")
    rc=routes.merge(cnt,left_on="route_id",right_on="reference_route_id",how="left",validate="1:1").merge(cnt2,left_on="route_id",right_on="reference_route_id",how="left",validate="1:1")
    rc=rc.drop(columns=["reference_route_id_x","reference_route_id_y"])
    for c in ["candidate_rows","core_rows"]:rc[c]=rc[c].fillna(0).astype(int)
    rc.to_csv(reports/"baseline_route_coverage.csv",index=False)
    # Separate direct freight label: do not confuse it with combined import charges.
    direct=ml[ml.source.eq("comexstat")].copy()
    direct.to_csv(processed/"brazil_direct_freight_candidates.csv",index=False)
    def summary(x):
        return {"rows":len(x),"months":int(x.month.nunique()),"first_month":str(x.month.min()),"last_month":str(x.month.max()),"origins":int(x.origin_code.nunique()),"destinations":int(x.dest_code.nunique()),"country_pairs":len(x[["origin_code","dest_code"]].drop_duplicates()),"by_source":{k:int(v) for k,v in x.source.value_counts().items()},"by_route_match":{k:int(v) for k,v in x.route_match_type.value_counts().items()},"total_weight_t":float(x.weight_t.sum()),"median_usd_per_t":float(x.cost_usd_per_t.median()) if len(x) else None}
    metrics={"thresholds":{"min_monthly_weight_t":MIN_BULK_T,"min_mass_coverage":MIN_COVERAGE,"macro_calendar_lag":MACRO_LAG},"sources":stats,
        "overlap_unique_keys":len(overlap[KEY].drop_duplicates()),"overlap_rows":len(overlap),"overlap_excluded_duplicates":int((~overlap.selected).sum()),
        "all_positive_source_keys_before_dedup":int(all_source.positive_target.sum()),
        "all_clean_country_month":summary(result),"model_candidates":summary(ml),"exact_corridors":summary(exact),"with_distance":summary(dist),"brazil_direct_freight_candidates":summary(direct),
        "route_coverage_exact_pairs":int(exact.reference_route_id.nunique()),"experiment_exact":summary(core_exact),"experiment_with_proxy":summary(core),
        "same_country_rows_excluded_from_model":int(result.origin_code.eq(result.dest_code).sum()),
        "candidate_review_rate_rows":int(ml.rate_review_flag.ne("").sum()),
        "candidate_missing_macro":{c:int(ml[c].isna().sum()) for c in macro_lag if c!="macro_month"},
        "sensitivity_monthly_weight_t":{str(t):int((result.weight_t.ge(t)&result.coverage_ok&~result.estimated_weight&result.origin_region.notna()&result.dest_region.notna()&result.origin_code.ne(result.dest_code)).sum()) for t in (100,1000,5000)},
        "checks":{"unique_country_month_keys":True,"national_priority_no_duplicate":True,"us_district_totals_match":True,"macro_month_before_target":bool((result.macro_month<result.month).all())}}
    (reports/"preprocessing_audit.json").write_text(json.dumps(metrics,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    result.groupby("year").agg(rows=("observation_id","size"),model_candidates=("model_candidate","sum"),exact_country_reference=("route_match_type",lambda s:s.eq("country_pair_reference").sum())).reset_index().to_csv(reports/"dataset_by_year.csv",index=False)
    result.groupby(["dest_country","source"]).agg(rows=("observation_id","size"),model_candidates=("model_candidate","sum"),weight_t=("weight_t","sum")).reset_index().to_csv(reports/"dataset_by_destination.csv",index=False)
    return metrics
