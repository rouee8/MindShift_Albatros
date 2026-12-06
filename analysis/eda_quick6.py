import pandas as pd, numpy as np, sys
pd.set_option('display.width',250); pd.set_option('display.max_columns',60)
df = pd.read_csv(sys.argv[1], low_memory=False)
df['date']=pd.to_datetime(df.SnapshotDate, format='%m/%d/%Y')
last=df[df.date>='2026-10-01']
E='Mean Combined Energy (Wh)'
p=last.pivot_table(index='Model',columns='Query Length',values=E,aggfunc='mean')
# linear fit a + b L
X=np.array([300,1000,1500]);
rows=[]
for m,r in p.iterrows():
    y=r.reindex(X).values
    if np.isnan(y).any(): continue
    b,a=np.polyfit(X,y,1); pred=a+b*X; r2=1-((y-pred)**2).sum()/((y-y.mean())**2).sum()
    rows.append((m,a,b*1000,r2, a/(a+b*1000)))
f=pd.DataFrame(rows,columns=['model','fixed_Wh','Wh_per_1k_tok','r2','fixed_share@1k']).sort_values('fixed_share@1k')
print(f.round(3).to_string())
print('missing energy rows:'); print(df[df[E].isna()][['SnapshotDate','Model','length','Host']])
# same API ID diff host
print(last.groupby(['API ID'])['Host'].nunique().loc[lambda s:s>1])
for api in last.groupby(['API ID'])['Host'].nunique().loc[lambda s:s>1].index:
    print(last[(last['API ID']==api)&(last['Query Length']==1000)][['Model','Host','Hardware',E,'First AnswerToken (s)','MedianTokens/s','PUE','CIF']])
print(df.groupby('Host')['CIF'].value_counts())
print(df.groupby(['Host','CIF'])['date'].agg(['min','max']))
