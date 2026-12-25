# Time-aware network (MS-TCN style): watches the whole sequence and decides VA / ENVA / NVA every half second.
# Fixed recipe, nothing is tuned on the hidden video. usage: tcn.py feat zips sbzip "sig+zoom+dino+mot+aud[+vj]" [epochs]
import sys, os, time, json, numpy as np, torch, torch.nn as nn, torch.nn.functional as Fn
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from ev import load, C
torch.set_num_threads(4)

def vj_on_grid(F, n, N):                      # video-model features come every 2 s; spread them onto the 0.5 s grid
    p = f"{F}/{n}.vj.npz"
    if not os.path.exists(p): return None
    d = np.load(p); t, z = d["t"], d["vj"]; g = np.arange(N) * .5 + .25
    i = np.clip(np.searchsorted(t, g), 1, len(t) - 1); w = ((g - t[i - 1]) / (t[i] - t[i - 1]))[:, None].clip(0, 1)
    return ((1 - w) * z[i - 1] + w * z[i]).astype(np.float32)

def inputs(F, V, use):
    X = {}
    for n, v in V.items():
        parts = []
        for u in use:
            if u == "vj":
                z = vj_on_grid(F, n, len(v["y"]) + 99999)
                if z is None: return None
                # labelled rows are a prefix of the 0.5 s grid (y>=0 everywhere in these sheets)
                z = z[:len(v["y"])]
            else: z = v[u]
            z = z - z.mean(0); z = z / (z.std(0) + 1e-6)          # per video: removes room, camera and background noise
            parts.append(z)
        X[n] = np.hstack(parts).astype(np.float32)
    return X

class Stage(nn.Module):
    def __init__(s, i, ch, k, L=10):
        super().__init__(); s.inp = nn.Conv1d(i, ch, 1); s.out = nn.Conv1d(ch, k, 1)
        s.d = nn.ModuleList([nn.Conv1d(ch, ch, 3, padding=2 ** l, dilation=2 ** l) for l in range(L)]); s.p = nn.ModuleList([nn.Conv1d(ch, ch, 1) for _ in range(L)])
    def forward(s, x):
        h = s.inp(x)
        for d, p in zip(s.d, s.p): h = h + Fn.dropout(p(Fn.relu(d(h))), .5, s.training)
        return s.out(h)

class TCN(nn.Module):
    def __init__(s, i, k=3, ch=64, S=4):
        super().__init__(); s.drop = nn.Dropout1d(.5); s.red = nn.Conv1d(i, 128, 1); s.st = nn.ModuleList([Stage(128, ch, k)] + [Stage(k, ch, k) for _ in range(S - 1)])
    def forward(s, x):
        x = s.red(s.drop(x)); o = []
        for i, st in enumerate(s.st): x = st(x if i == 0 else Fn.softmax(x, 1)); o.append(x)
        return o

def train(Xs, Ys, ep, seed=0):
    torch.manual_seed(seed); np.random.seed(seed); m = TCN(Xs[0].shape[1]); opt = torch.optim.Adam(m.parameters(), 5e-4, weight_decay=1e-4)
    cnt = np.bincount(np.concatenate(Ys), minlength=3) + 1; w = torch.tensor((cnt.sum() / cnt / 3) ** .5, dtype=torch.float32)
    for e in range(ep):
        m.train()
        for i in np.random.permutation(len(Xs)):
            x = torch.from_numpy(Xs[i].T[None]); y = torch.from_numpy(Ys[i]).long(); loss = 0
            for o in m(x):
                loss = loss + Fn.cross_entropy(o[0].T, y, weight=w)
                q = Fn.log_softmax(o, 1); loss = loss + .15 * torch.clamp((q[:, :, 1:] - q.detach()[:, :, :-1]) ** 2, 0, 16).mean()
            opt.zero_grad(); loss.backward(); opt.step()
    return m

def predict(ms, X):
    with torch.no_grad():
        return np.mean([Fn.softmax(m.eval()(torch.from_numpy(X.T[None]))[-1][0], 0).numpy().T for m in ms], 0)

def report(name, P, Y, out):
    h = P.argmax(1); q = P.max(1); L = [f"### {name}: 3-class {np.mean(h == Y) * 100:.1f}%  (always VA {np.mean(Y == 0) * 100:.1f}%)  VA-or-not {np.mean((h == 0) == (Y == 0)) * 100:.1f}%"]
    L.append("   found VA/ENVA/NVA " + "/".join(f"{np.mean(h[Y == i] == i) * 100:.0f}%" for i in range(3)) + "   correct when said " + "/".join(f"{np.mean(Y[h == i] == i) * 100:.0f}%" if (h == i).any() else "-" for i in range(3)))
    for th in (.5, .6, .7, .8, .9, .95):
        k = q >= th; L.append(f"   when sure >= {th:.0%}: covers {k.mean() * 100:5.1f}% of the time, right {np.mean((h == Y)[k]) * 100 if k.any() else 0:5.1f}%")
    s = "\n".join(L); print(s, flush=True); open(out, "a", encoding="utf-8").write(s + "\n")

if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8"); F = sys.argv[1]; use = sys.argv[4].split("+"); ep = int(sys.argv[5]) if len(sys.argv) > 5 else 40
    D = load(F, sys.argv[2], sys.argv[3]); X = inputs(F, D, use)
    if X is None: sys.exit("video-model features missing")
    G = sorted({v["g"] for v in D.values()}); G = G[:int(os.environ["QUICK"])] if os.environ.get("QUICK") else G; P, Y, per = [], [], {}; t0 = time.time()
    for g in G:
        tr = [n for n, v in D.items() if v["g"] != g]; te = [n for n, v in D.items() if v["g"] == g]
        ms = [train([X[n] for n in tr], [D[n]["y"] for n in tr], ep, s) for s in range(2)]
        for n in te: p = predict(ms, X[n]); P.append(p); Y.append(D[n]["y"]); per[n] = float(np.mean(p.argmax(1) == D[n]["y"]))
        print(f"  hidden: {g[:44]:44s} done ({time.time() - t0:.0f}s)", flush=True)
    os.makedirs(f"{F}/../results", exist_ok=True); out = f"{F}/../results/results.txt"; report(f"time-aware network, {sys.argv[4]}, {ep} rounds", np.concatenate(P), np.concatenate(Y), out)
    open(out, "a", encoding="utf-8").write("   per video: " + json.dumps({k[:30]: round(v * 100) for k, v in per.items()}) + "\n")
    np.savez(f"{F}/tcn_{sys.argv[4]}.npz", P=np.concatenate(P), Y=np.concatenate(Y))
