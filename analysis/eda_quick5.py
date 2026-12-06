import pandas as pd, numpy as np, sys
pd.set_option('display.width',250); pd.set_option('display.max_columns',60); pd.set_option('display.max_rows',400)
df = pd.read_csv(sys.argv[1], low_memory=False)
df['date']=pd.to_datetime(df.SnapshotDate, format='%m/%d/%Y')
a='Artificial Analysis Intelligence Index'
s=df.groupby(['Model','date'])[a].first().reset_index().sort_values(['Model','date'])
s['chg']=s.groupby('Model')[a].diff().fillna(0)!=0
print(s[s.chg].groupby('date').size())
# example timeline
print(s[s.Model=='GPT-5 (high)'].drop_duplicates(a))
last = df[df.date==df.date.max()]
print(last.Model.nunique(), len(last))
print(last.groupby('Model')[[a,'LiveCodeBench (Coding)','GPQA Diamond (Scientific Reasoning)','IFBench (Instruction Following)','AA-LCR (Long Context Reasoning)','𝜏²-Bench Telecom (Agentic Tool Use)','Terminal-Bench Hard (Agentic Coding & Terminal Use)','AIME 2025 (Competition Math)']].first().to_string())
# models per date stability
print(df.groupby(df.date.dt.to_period('M'))['Model'].nunique())
