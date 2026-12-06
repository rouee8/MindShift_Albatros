import pandas as pd, numpy as np, sys
pd.set_option('display.width',250); pd.set_option('display.max_columns',60); pd.set_option('display.max_rows',300)
df = pd.read_csv(sys.argv[1], low_memory=False)
df['tps']=pd.to_numeric(df['MedianTokens/s'].str.replace(',',''),errors='coerce')
L=df['Query Length']; 
for lat in ['First AnswerToken (s)','MedianFirst Chunk (s)']:
  t=(L/df.tps + df[lat])/3600
  Pmax = df['GPUs Power Draw']*df['Max GPU Power Utilization'] + df['Non-GPUs Power Draw']*df['Non-GPU Power Utilization']
  Pmin = df['GPUs Power Draw']*df['Min GPU Power Utilization'] + df['Non-GPUs Power Draw']*df['Non-GPU Power Utilization']
  emax = t*Pmax*df.PUE*1000; emin=t*Pmin*df.PUE*1000
  r1=df['Mean Max Energy (Wh)']/emax; r2=df['Mean Min Energy (Wh)']/emin
  print(lat, r1.describe().round(4).to_dict(), r2.describe().round(4).to_dict())
print(df.groupby('Host')[['Max GPU Power Utilization','Min GPU Power Utilization','Non-GPU Power Utilization']].agg(lambda s: sorted(s.unique().tolist())))
print(df.groupby('Size')[['Max GPU Power Utilization','Min GPU Power Utilization','Non-GPU Power Utilization']].agg(lambda s: sorted(s.unique().tolist())))
k=df[df.duplicated(['SnapshotDate','Model','length'],keep=False)].sort_values(['SnapshotDate','Model','length'])
print(k[['SnapshotDate','Model','API ID','Host','length','Mean Combined Energy (Wh)','First AnswerToken (s)','MedianTokens/s']].head(12))
print(k.Model.value_counts().head(10))
m = df.groupby('Model').agg(company=('Company','first'),size=('Size','first'),host=('Host',lambda s: '/'.join(sorted(s.unique()))),n=('Model','size'),first=('SnapshotDate','first'),
  ndates=('SnapshotDate','nunique'),aaii=('Artificial Analysis Intelligence Index','median'),E=('Mean Combined Energy (Wh)','median'),lat=('First AnswerToken (s)','median'),tps=('tps','median')).sort_values('E')
print(m.to_string())
