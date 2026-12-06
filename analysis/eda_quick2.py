import pandas as pd, numpy as np, sys
pd.set_option('display.width',250); pd.set_option('display.max_columns',60); pd.set_option('display.max_rows',300)
df = pd.read_csv(sys.argv[1], low_memory=False)
for c in ['Company','Size','Hardware','Host','length','ContextWindow','Chatbot Arena','APEX-Agents-AA','CritPt (Physics Reasoning)']:
    print(c, df[c].value_counts(dropna=False).head(15).to_dict())
print(pd.crosstab(df.length, df['Query Length']))
print(df.groupby('Host')[['Hardware','PUE','WUE (Site)','WUE (Source)','CIF','GPUs Power Draw','Non-GPUs Power Draw']].agg(lambda s: sorted(s.unique().tolist())).to_string())
print(df.groupby('Company')['Host'].unique())
# date
d = pd.to_datetime(df.SnapshotDate, format='%m/%d/%Y')
print(d.min(), d.max(), d.nunique())
print(df.groupby(d).size().describe())
print(df.groupby(d)['Model'].nunique().iloc[[0,50,100,200,300,401]])
# ratio checks
for base,unit in [('Energy Consumption of {} Billion Prompts (MWh)',1),('Carbon Emissions of {} Billion Prompts (TonsCO2e)',1),('Water Consumption of {} Billion Prompts (Kiloliter)',1),('Household Energy Equiv. – {}B Prompts (MWh)',1),('University Energy Equiv. – {}B Prompts (MWh)',1),('Atlantic Flight Equiv. – {}B Prompts (TonsCO2e)',1),('Gasoline Car Equiv. – {}B Prompts (TonsCO2e)',1),('Olympic Swimming Pools Equiv. – {}B Prompts (kL)',1),('People Annual Drinking Water Equiv. – {}B Prompts (kL)',1)]:
    a=df[base.format(1)]; 
    print(base, '50/1:', (df[base.format(50)]/a).describe()[['mean','min','max']].round(3).tolist(), '100/1:', (df[base.format(100)]/a).describe()[['mean','min','max']].round(3).tolist())
print('E1B / meanE:', (df['Energy Consumption of 1 Billion Prompts (MWh)']/df['Mean Combined Energy (Wh)']).describe())
print('C1B / meanC:', (df['Carbon Emissions of 1 Billion Prompts (TonsCO2e)']/df['Mean Combined Carbon (gCO2e)']).describe())
print('C/E vs CIF:', ((df['Mean Combined Carbon (gCO2e)']/df['Mean Combined Energy (Wh)'])/df.CIF).describe())
print('Wsite/E vs WUE:', ((df['Mean Combined Water (Site, mL)']/df['Mean Combined Energy (Wh)'])).groupby(df.Host).describe())
print('combined=avg:', (df['Mean Combined Energy (Wh)']-(df['Mean Max Energy (Wh)']+df['Mean Min Energy (Wh)'])/2).abs().max())
print('site+src=tot:', (df['Mean Combined Water (Site & Source, mL)']-df['Mean Combined Water (Site, mL)']-df['Mean Combined Water (Source, mL)']).abs().max())
num = df.select_dtypes('number')
print(num[['Mean Combined Energy (Wh)','Mean Combined Carbon (gCO2e)','Mean Combined Water (Site & Source, mL)','First AnswerToken (s)','MedianFirst Chunk (s)','Artificial Analysis Intelligence Index']].describe().T)
print('neg/zero energy', (df['Mean Combined Energy (Wh)']<=0).sum())
print((df['First AnswerToken (s)']==df['MedianFirst Chunk (s)']).mean())
tps = pd.to_numeric(df['MedianTokens/s'], errors='coerce'); print('tps nonnum', df['MedianTokens/s'][tps.isna()].unique()[:10], tps.describe())
