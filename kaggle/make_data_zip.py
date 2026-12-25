"""Packs data\\videos and data\\sheets into kaggle\\data.zip for the private Kaggle dataset (no re-compression, so it is quick).
Leaves out Excel's temporary files.
"""
import os, zipfile
H = os.path.dirname(os.path.abspath(__file__)); D = os.path.join(H, "..", "data"); out = os.path.join(H, "data.zip"); n = {".mp4": 0, ".xlsx": 0}
with zipfile.ZipFile(out, "w", zipfile.ZIP_STORED, allowZip64=True) as z:
    for r, _, fs in os.walk(D):
        for f in sorted(fs):
            e = os.path.splitext(f)[1].lower()
            if e in n and not f.startswith("~$"): z.write(os.path.join(r, f), os.path.join("data", os.path.relpath(os.path.join(r, f), D))); n[e] += 1
bad = zipfile.ZipFile(out).testzip(); print(n, f"{os.path.getsize(out) / 1e9:.2f} GB", "| damaged file:" if bad else "| all files checked, none damaged", bad or "")
