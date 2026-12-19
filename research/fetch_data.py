"""Download the public 1-minute XAUUSD file and build data/m1.pkl (not stored in git: 230 MB).
Source: Hugging Face dataset Pcitycrypto/xauusd (CC-BY-4.0). Origin of the data is not stated by its author.
Run once:  python3 research/fetch_data.py
"""
import os, urllib.request
import pandas as pd

URL = "https://huggingface.co/datasets/Pcitycrypto/xauusd/resolve/main/XAUUSD_1m.csv"
DATA = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "data")
os.makedirs(DATA, exist_ok=True)
csv = os.path.join(DATA, "XAUUSD_1m.csv")
if not os.path.exists(csv):
    print("downloading", URL)
    urllib.request.urlretrieve(URL, csv)
df = pd.read_csv(csv, parse_dates=["datetime"], index_col="datetime")
df.columns = ["o", "h", "l", "c", "v"]
df.to_pickle(os.path.join(DATA, "m1.pkl"))
print("rows", len(df), df.index.min(), df.index.max())
