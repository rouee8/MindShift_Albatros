import pandas as pd, numpy as np, sys
pd.set_option('display.width',250); pd.set_option('display.max_columns',50); pd.set_option('display.max_rows',300)
df = pd.read_csv(sys.argv[1], low_memory=False)
print(df.shape)
print("dups:", df.duplicated().sum(), "key dups:", df.duplicated(['SnapshotDate','Model','length']).sum())
info = pd.DataFrame({'dtype':df.dtypes.astype(str),'null%':(df.isna().mean()*100).round(1),'nuniq':df.nunique(),'ex':df.iloc[0]})
print(info.to_string())
