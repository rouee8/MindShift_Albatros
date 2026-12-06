import pandas as pd, numpy as np, sys
pd.set_option('display.width',250); pd.set_option('display.max_columns',60); pd.set_option('display.max_rows',400)
df = pd.read_csv(sys.argv[1], low_memory=False)
df['date']=pd.to_datetime(df.SnapshotDate, format='%m/%d/%Y')
pct=lambda s: pd.to_numeric(s.astype(str).str.replace('%','').replace({'--':np.nan,'nan':np.nan}),errors='coerce')
Q=['AA-LCR (Long Context Reasoning)','AIME 2025 (Competition Math)','GPQA Diamond (Scientific Reasoning)',"Humanity's Last Exam (Reasoning & Knowledge)",'IFBench (Instruction Following)','LiveCodeBench (Coding)','SciCode (Coding)','Terminal-Bench Hard (Agentic Coding & Terminal Use)','𝜏²-Bench Telecom (Agentic Tool Use)','MMLU-Pro (Reasoning & Knowledge)','AA-OmniscienceAccuracy','GDPval-AA','ArtificialAnalysisOmniscience Index']
for q in Q: print(q, df[q].dropna().unique()[:8])
for q in Q: df[q]=pct(df[q])
df['ArtificialAnalysisOmniscience Index']=pd.to_numeric(df['ArtificialAnalysisOmniscience Index'],errors='coerce')
# temporal stability of AAII per model
g=df.groupby('Model')['Artificial Analysis Intelligence Index'].agg(['min','max','nunique'])
print(g[g['nunique']>1])
for m in ['GPT-5 (high)','Claude 4 Opus','Llama 3.3 70B','Gemini 2.5 Pro Vertex']:
    s=df[df.Model==m].groupby('date')[['Artificial Analysis Intelligence Index','LiveCodeBench (Coding)','GPQA Diamond (Scientific Reasoning)','Terminal-Bench Hard (Agentic Coding & Terminal Use)']].first()
    ch = s[(s.shift()!=s).any(axis=1)]
    print(m); print(ch.head(10))
# coverage by date
cov = df.groupby('date')[['Artificial Analysis Intelligence Index']+Q].apply(lambda x: x.notna().mean()).iloc[::40]
print(cov.round(2).T)
# correlation of quality metrics at model level (latest)
mq = df.groupby('Model')[['Artificial Analysis Intelligence Index']+Q].median()
print(mq.corr().round(2))
