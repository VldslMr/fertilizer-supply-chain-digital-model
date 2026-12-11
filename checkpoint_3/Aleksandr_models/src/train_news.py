"""Pilot text classifier. Evaluation is against assistant headline labels, not human truth."""
from pathlib import Path
import pandas as pd
import numpy as np
import re
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.pipeline import Pipeline, FeatureUnion
from sklearn.linear_model import LogisticRegression
from sklearn.dummy import DummyClassifier
from sklearn.metrics import accuracy_score, f1_score, classification_report, confusion_matrix
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
ROOT=Path(__file__).resolve().parents[1]
DATE_LIMIT=pd.Timestamp('2023-10-01')
VAL_START=pd.Timestamp('2023-01-01')
FAMILY={'plant_outage':'production','plant_restart':'production','export_restriction':'export_policy','export_easing':'export_policy','shipping_disruption':'logistics','shipping_easing':'logistics','trade_report':'market_trade','market_other':'market_trade'}

def make_model():
    return Pipeline([('tfidf',FeatureUnion([('words',TfidfVectorizer(ngram_range=(1,2),min_df=2,sublinear_tf=True,strip_accents='unicode')),('chars',TfidfVectorizer(analyzer='char_wb',ngram_range=(3,5),min_df=2,sublinear_tf=True))])),('clf',LogisticRegression(C=1.0,class_weight='balanced',max_iter=2000,random_state=42))])

def normalize(x): return re.sub(r'[^a-z0-9]+',' ',str(x).lower()).strip()

def load():
    d=pd.read_csv(ROOT/'data/raw/news_headline_review_350.csv',parse_dates=['published_date'])
    assert d.published_date.max()<DATE_LIMIT
    d['normalized_title']=d.text.map(normalize)
    d['relevance_target']=d.relevance_review.map({'relevant':'relevant','irrelevant':'irrelevant'})
    d['risk_target']=d.risk_review.map({0:'not_risk',1:'risk'})
    d['event_family']=d.event_type_review.map(FAMILY)
    return d

def split(d,target):
    q=d.dropna(subset=[target]).copy()
    va=q[q.published_date>=VAL_START].copy();tr=q[q.published_date<VAL_START].copy()
    # Purge shared candidate stories and exactly matching normalized headlines.
    tr=tr[~tr.candidate_story_id.isin(va.candidate_story_id)&~tr.normalized_title.isin(va.normalized_title)]
    assert not set(tr.candidate_story_id)&set(va.candidate_story_id)
    assert tr.published_date.max()<va.published_date.min()<DATE_LIMIT
    return tr,va

def evaluate(d):
    results=[];reports=[];preds=[];matrices=[]
    for target in ['relevance_target','risk_target','event_family']:
        tr,va=split(d,target);classes=sorted(set(tr[target])|set(va[target]));
        for name,model in [('majority_baseline',DummyClassifier(strategy='most_frequent')),('tfidf_logreg',make_model())]:
            model.fit(tr.text,tr[target]);p=model.predict(va.text)
            results.append({'task':target,'model':name,'train_n':len(tr),'validation_n':len(va),'accuracy':accuracy_score(va[target],p),'macro_f1':f1_score(va[target],p,labels=classes,average='macro',zero_division=0),'weighted_f1':f1_score(va[target],p,average='weighted',zero_division=0)})
            report=classification_report(va[target],p,labels=classes,output_dict=True,zero_division=0)
            for k in classes: reports.append({'task':target,'model':name,'class':k,**report[k]})
            cm=confusion_matrix(va[target],p,labels=classes)
            for i,a in enumerate(classes):
                for j,b in enumerate(classes): matrices.append({'task':target,'model':name,'actual':a,'predicted':b,'count':int(cm[i,j])})
            for (_,r),v in zip(va.iterrows(),p):preds.append({'task':target,'model':name,'article_id':r.article_id,'published_date':r.published_date,'text':r.text,'reference_label':r[target],'prediction':v,'correct':r[target]==v})
    return tuple(map(pd.DataFrame,(results,reports,preds,matrices)))

def save(d):
    out=ROOT/'reports/news';out.mkdir(exist_ok=True)
    metrics,report,preds,cm=evaluate(d)
    for name,obj in [('metrics',metrics),('class_metrics',report),('validation_predictions',preds),('confusion_matrices',cm)]:obj.to_csv(out/f'{name}.csv',index=False,encoding='utf-8-sig')
    p=metrics.pivot(index='task',columns='model',values='macro_f1').reindex(['relevance_target','risk_target','event_family']);ax=p.plot.bar(figsize=(8,4),rot=0);ax.set_ylim(0,1);ax.set_ylabel('Macro-F1');ax.set_xlabel('Task');ax.set_xticklabels(['Relevance','Risk (conditional)','Event family']);ax.set_title('2023 validation — provisional headline labels');ax.legend(['Majority baseline','TF-IDF + logistic regression']);ax.grid(axis='y',alpha=.2);plt.tight_layout();plt.savefig(out/'macro_f1.png',dpi=150);plt.close()
    fig,axes=plt.subplots(1,3,figsize=(14,4))
    for ax,target in zip(axes,['relevance_target','risk_target','event_family']):
        t=cm[(cm.task==target)&(cm.model=='tfidf_logreg')].pivot(index='actual',columns='predicted',values='count');ax.imshow(t,cmap='Blues');ax.set_xticks(range(len(t.columns)),t.columns,rotation=35,ha='right');ax.set_yticks(range(len(t.index)),t.index);ax.set_xlabel('Predicted');ax.set_ylabel('Reference');ax.set_title(target)
        for i in range(len(t.index)):
            for j in range(len(t.columns)):ax.text(j,i,t.iloc[i,j],ha='center',va='center',color='white' if t.iloc[i,j]>t.to_numpy().max()/2 else 'black')
    plt.tight_layout();plt.savefig(out/'confusion_matrices.png',dpi=150);plt.close()
    return metrics,report,preds,cm
if __name__=='__main__':
    print(save(load())[0].to_string(index=False))
