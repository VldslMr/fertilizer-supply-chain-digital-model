"""Assistant-reviewed headline-only labels. No claim of independent human annotation.
Indices refer to original annotation_sample.csv ordering; validate article IDs via manifest.
"""
from pathlib import Path
import pandas as pd
ROOT=Path(__file__).resolve().parents[1]
# Individually reviewed row numbers (zero based). Scope: nitrogen fertilizer / ammonia
# supply, demand, trade; broad fertilizer regulation, material logistics disruptions.
# Generic production/market data without commodity or clear plant context remain unknown.
GROUPS={
 'plant_outage': [10,42,107,118,131,162,179,181,184,210,236,246,288,347],
 'plant_restart':[1,8,52,60,66,72,167,174,264,265],
 'export_restriction':[141,191,193,201,214,223,229,232,235,252,263,269,271,283,310,327,342],
 'export_easing':[195,217,224,226,297,302,312,317],
 'shipping_disruption':[151],
 'shipping_easing':[237,244,272,277,279,289],
 'trade_report':[15,19,23,63,65,88,91,96,102,129,134,137,147,152,239,273,313,345],
 'market_other':[9,12,33,35,41,47,53,61,73,108,136,140,149,150,160,164,175,187,190,199,200,204,205,250,254,255,260,268,270,276,298,301,303,331],
 'irrelevant':[0,4,6,11,13,14,17,21,24,25,27,30,34,36,38,39,43,45,46,49,51,54,56,57,58,59,62,68,69,71,74,75,77,79,80,81,84,86,87,89,93,94,97,98,101,103,104,106,109,110,111,112,113,114,115,116,119,120,121,123,124,126,127,132,135,138,139,142,145,146,148,154,155,156,159,161,163,165,166,168,169,172,173,176,177,178,180,182,183,186,188,192,194,196,198,202,203,207,208,209,211,212,213,215,216,218,220,221,222,225,228,230,231,233,234,240,241,243,245,247,248,249,251,253,256,258,259,261,262,266,267,274,278,280,281,285,286,287,290,291,292,294,295,299,304,305,306,307,308,311,314,315,316,318,319,320,321,323,324,326,328,329,330,332,334,336,337,338,339,341,343,344,346,348,349],
}
# Explicitly adverse supply/cost signals, not measured price impact. Proposals count
# only as risk signals (not enacted restrictions); uncertain risk left unlabelled.
RISK_OTHER={12,175,205,250,255,260,273}
UNCERTAIN_RISK={117,195,254,317,270,136,140,160,164,190,199,204,331,237,244,272,277,279,289}
PROPOSED={1,10,33,42,52,53,66,108,118,136,149,162,175,179,190,200,201,205,206,214,223,224,229,232,235,246,252,254,260,264,268,269,271,272,277,289,298,301,302,303,312,317,327,331}
# Only volumes explicitly reported for urea in heading; never confuse annual plan with exports.
VOLUMES={53:(650000,'annual_production_target_up_to')}

def annotate(df):
    assert len(df)==350 and df.article_id.is_unique
    assert df.iloc[0].article_id=='07322bb35a211ed0'
    manifest=pd.read_csv(ROOT/'data/raw/annotation_manifest.csv')
    assert df.article_id.astype(str).tolist()==manifest.article_id.astype(str).tolist(), 'Original row ordering changed'
    labels={i:k for k,inds in GROUPS.items() for i in inds}
    assert len(labels)==sum(map(len,GROUPS.values()))
    out=df.copy()
    out['relevance_review']= [ 'uncertain' if i not in labels else 'irrelevant' if labels[i]=='irrelevant' else 'relevant' for i in range(len(df))]
    out['event_type_review']=[labels.get(i,'uncertain') for i in range(len(df))]
    risk=[]
    for i,k in enumerate(out.event_type_review):
        if k in ('uncertain','irrelevant') or i in UNCERTAIN_RISK: risk.append(pd.NA)
        elif k in ('plant_outage','export_restriction','shipping_disruption') or i in RISK_OTHER: risk.append(1)
        else: risk.append(0)
    out['risk_review']=pd.array(risk,dtype='Int64')
    out['event_status_review']=['proposal_or_plan' if i in PROPOSED else 'headline_report' if i in labels and labels[i]!='irrelevant' else '' for i in range(len(df))]
    out['volume_tonnes_headline']= [VOLUMES.get(i,(None,''))[0] for i in range(len(df))]
    out['volume_scope_headline']= [VOLUMES.get(i,(None,''))[1] for i in range(len(df))]
    out['review_basis']='assistant_read_each_headline_only'
    out['human_verified']=0
    out['review_comment']=['Не хватает сведений о продукте/событии; требуется статья' if k=='uncertain' else 'Не относится к выбранному азотному/логистическому контуру по заголовку' if k=='irrelevant' else 'Предварительная метка по заголовку; проверить полный текст и сюжет' for k in out.event_type_review]
    return out
if __name__=='__main__':
    d=pd.read_csv(ROOT/'data/raw/annotation_sample.csv')
    annotate(d).to_csv(ROOT/'data/raw/news_headline_review_350.csv',index=False,encoding='utf-8-sig')
