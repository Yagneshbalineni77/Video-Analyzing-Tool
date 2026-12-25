# No-training test: a visual language model (SigLIP2) only gets plain English descriptions of each class.
# usage: zeroshot.py feat_dir sheets_dir models_dir
import sys, numpy as np, onnxruntime as ort
from tokenizers import Tokenizer
F, R1, R2, M = sys.argv[1:5]
sys.path.insert(0, F + "/..")
from ev import load, ctx, post, C
TXT = {"VA": ["a worker stapling fabric onto a wooden panel with a staple gun", "a worker pressing a pneumatic staple gun on the edge of a panel", "a worker cutting fabric with scissors", "a worker driving a screw with a drill", "a worker shooting nails with a nail gun into wood", "a worker taping a cardboard box shut", "a worker wrapping a product in foam"],
       "ENVA": ["a worker spreading and smoothing fabric on a table", "a worker folding fabric over the corner of a panel by hand", "a worker flipping or positioning a wooden panel on a table", "a worker loading staples into a staple gun"],
       "NVA": ["an empty work table with no worker", "a worker walking away from the table", "workers standing idle and talking", "a worker looking at a phone"]}
tk = Tokenizer.from_file(M + "/sig_tok.json"); tk.enable_truncation(64); tk.enable_padding(length=64, pad_id=0); pad = lambda e: e.ids
S = ort.InferenceSession(M + "/sig_text.onnx", providers=["CPUExecutionProvider"]); E = []
for c in C:
    ids = np.array([pad(e) for e in tk.encode_batch([t.lower() for t in TXT[c]])], np.int64)
    z = S.run(["pooler_output"], {"input_ids": ids})[0]; E.append(z / np.linalg.norm(z, axis=1, keepdims=True))
V = load(F, R1, R2); Y = np.concatenate([v["y"] for v in V.values()]); A, B = [], []
for v in V.values():
    q = np.stack([np.maximum((ctx(v["sig"], 2) @ e.T).max(1), (ctx(v["zoom"], 2) @ e.T).max(1)) for e in E], 1) * 100
    A.append(post(q, 2).argmax(1)); B.append(post((q - q.mean(0)) / q.std(0), 2).argmax(1))
for nm, p in (("as it is", A), ("balanced per video", B)):
    p = np.concatenate(p); print(f"NO TRAINING, {nm}: 3-class {np.mean(p == Y) * 100:.1f}%  VA-or-not {np.mean((p == 0) == (Y == 0)) * 100:.1f}%  says VA/ENVA/NVA {[round((p == i).mean() * 100) for i in range(3)]}  real {[round((Y == i).mean() * 100) for i in range(3)]}")