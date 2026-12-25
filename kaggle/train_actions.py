"""Train and score the time-aware network on the features from features_gpu.py.

Every score is on hidden jobs: each job is hidden in turn, the network learns from the others and is scored on the hidden one.
The list of versions is fixed in advance (VERSIONS). Each one adds one idea, so we see what each idea brings.

usage: train_actions.py test   <feat> <feat_raw> <sheets> <out> [--part 0 --parts 2] [--epochs 40] [--seeds 3] [--jobs 0] [--only name]
       train_actions.py finish <feat> <feat_raw> <sheets> <out>      report, honest confidence, final weights on all videos
"""
import argparse, collections, glob, json, os, re, sys, time
import numpy as np, openpyxl, torch, torch.nn as nn, torch.nn.functional as Fn
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from make_rulebook import RULES

L3 = ["VA", "ENVA", "NVA"]; DEEP = ("sig", "zoom", "dino"); ABS = ("box", "pers"); DEV = "cuda" if torch.cuda.is_available() else "cpu"
BASE = ["sig", "zoom", "dino", "mot", "aud"]
VERSIONS = {                                                       # name: (features, turned upright?, learn actions?, attention on video tokens?)
    "1 as on the laptop": (BASE, False, False, False),
    "2 + upright": (BASE, True, False, False),
    "3 + people": (BASE + ["box", "pers"], True, False, False),
    "4 + actions": (BASE + ["box", "pers"], True, True, False),
    "5 + video model": (BASE + ["box", "pers", "vj"], True, True, False),
    "6 + video attention": (BASE + ["box", "pers"], True, True, True),
}


def job(n): return re.sub(r"\s*\(.*?half.*?\)\s*$", "", n, flags=re.I)      # two halves of one job


def load(feat, raw, sheets, upright):
    V = {}
    for x in sorted(glob.glob(sheets + "/**/*.xlsx", recursive=True)):
        n = os.path.splitext(os.path.basename(x))[0]
        if n.startswith("~$"): continue
        F = raw if not upright and os.path.exists(f"{raw}/{n}.vis.npz") else feat
        if not os.path.exists(f"{F}/{n}.vis.npz"): print("no features for", n); continue
        v, a, j = np.load(f"{F}/{n}.vis.npz"), np.load(f"{F}/{n}.aud.npz")["aud"], np.load(f"{F}/{n}.vj.npz")
        N = min(len(v["t"]), len(a)); t = np.arange(N) * .5 + .25; y, act = np.full(N, -1), np.full(N, "", object)
        for r in openpyxl.load_workbook(x, data_only=True)["Timeline"].iter_rows(min_row=2, values_only=True):
            if r[6] not in L3: continue
            k = (t >= r[3]) & (t < r[4]); rule = next((u[0] for u in RULES if re.search(u[3], str(r[7]).lower())), "other"); y[k] = L3.index(r[6]); act[k] = f"{rule}|{r[6]}"
        k = y >= 0; l2 = lambda z: z / (np.linalg.norm(z, axis=1, keepdims=True) + 1e-6); d = {u: l2(v[u][:N])[k] for u in DEEP}
        d["mot"], d["aud"] = np.log1p(np.abs(v["mot"][:N]))[k], a[:N][k]
        if "box" in v: d["box"], d["pers"] = v["box"][:N][k], l2(v["pers"][:N])[k] * 27.7     # 27.7 = sqrt(768): brings the numbers near 1
        i = np.clip(np.searchsorted(j["t"], t), 1, len(j["t"]) - 1); w = ((t - j["t"][i - 1]) / (j["t"][i] - j["t"][i - 1])).clip(0, 1)      # clips come every 2 s, answers every 0.5 s
        d["vj"] = ((1 - w)[:, None] * j["vj"][i - 1] + w[:, None] * j["vj"][i])[k]
        V[n] = dict(job=job(n), y=y[k], act=act[k], i=i[k], w=w[k].astype(np.float32), tok=j["tok"] if "tok" in j else None, **{u: z.astype(np.float32) for u, z in d.items()})
    return V


def classes(V):
    """Action classes: rule + label. Small ones (under 30 s, or in one job only) are joined per label, so every class has exactly one label."""
    S, J = collections.Counter(), collections.defaultdict(set)
    for v in V.values():
        for a in v["act"]: S[a] += .5; J[a].add(v["job"])
    keep = sorted(a for a in S if S[a] >= 30 and len(J[a]) >= 2 and not a.startswith("other")); return keep + [f"other|{c}" for c in L3]


def prepare(V, use, names, stats=None):
    """Per-video average removed (room, camera), except for 'people', where 'nobody here' must stay visible."""
    if stats is None: stats = {u: (np.concatenate([V[n][u] for n in names]).mean(0), np.concatenate([V[n][u] for n in names]).std(0) + 1e-3) for u in use if u in ABS}
    X = {}
    for n, v in V.items(): X[n] = np.hstack([(v[u] - stats[u][0]) / stats[u][1] if u in ABS else (v[u] - v[u].mean(0)) / (v[u].std(0) + 1e-6) for u in use]).clip(-8, 8).astype(np.float32)
    return X, stats


class Stage(nn.Module):
    def __init__(s, i, ch, k, L=10):
        super().__init__(); s.inp = nn.Conv1d(i, ch, 1); s.out = nn.Conv1d(ch, k, 1)
        s.d = nn.ModuleList([nn.Conv1d(ch, ch, 3, padding=2 ** l, dilation=2 ** l) for l in range(L)]); s.p = nn.ModuleList([nn.Conv1d(ch, ch, 1) for _ in range(L)])
    def forward(s, x):
        h = s.inp(x)
        for d, p in zip(s.d, s.p): h = h + Fn.dropout(p(Fn.relu(d(h))), .5, s.training)
        return s.out(h)


class Net(nn.Module):
    """MS-TCN: four stages, each corrects the one before. Optional attention picks the important places in the video model's output."""
    def __init__(s, i, k, tok=False, ch=64, S=4):
        super().__init__(); s.drop = nn.Dropout1d(.5); s.red = nn.Conv1d(i, 128, 1); s.st = nn.ModuleList([Stage(128 + (64 if tok else 0), ch, k)] + [Stage(k, ch, k) for _ in range(S - 1)]); s.tok = tok
        if tok: s.tl = nn.Linear(1024, 128); s.pos = nn.Parameter(torch.randn(32, 128) * .02); s.q = nn.Parameter(torch.randn(2, 128) * .02); s.at = nn.MultiheadAttention(128, 4, dropout=.2, batch_first=True); s.tp = nn.Linear(256, 64)
    def forward(s, x, tok=None, i=None, w=None):
        x = s.red(s.drop(x))
        if s.tok:
            h = Fn.dropout(s.tl(Fn.dropout(tok, .3, s.training)), .2, s.training) + s.pos; z = s.at(s.q.expand(len(h), -1, -1), h, h, need_weights=False)[0]; z = s.tp(z.flatten(1))
            x = torch.cat([x, ((1 - w)[:, None] * z[i - 1] + w[:, None] * z[i]).T[None]], 1)
        o = []
        for j, st in enumerate(s.st): x = st(x if j == 0 else Fn.softmax(x, 1)); o.append(x)
        return o


def to_dev(V, X, tok):
    D = {}
    for n, v in V.items():
        D[n] = [torch.from_numpy(X[n].T[None]).to(DEV)]
        if tok: k = torch.from_numpy(v["tok"].astype(np.float32)); k = (k - k.mean(0)) / (k.std(0) + 1e-3); D[n] += [k.clamp(-8, 8).to(DEV), torch.from_numpy(v["i"]).to(DEV), torch.from_numpy(v["w"]).to(DEV)]
    return D


def fit(D, V, names, C, tok, epochs, seed):
    """C = class names; each belongs to one label. Learns the action and the label together (without actions the classes are the three labels)."""
    torch.manual_seed(seed); np.random.seed(seed); lab = [L3.index(c.split("|")[1]) for c in C]; G = torch.zeros(3, len(C), device=DEV); G[lab, range(len(C))] = 1
    ix = {c: q for q, c in enumerate(C)}; cl = lambda n: np.array([ix.get(a if len(C) > 3 else "x|" + a.split("|")[1], ix.get("other|" + a.split("|")[1], 0)) for a in V[n]["act"]])
    Yc = {n: torch.from_numpy(cl(n)).to(DEV) for n in names}; Yl = {n: torch.from_numpy(V[n]["y"]).long().to(DEV) for n in names}
    wt = lambda ys, k: (lambda c: ((c.sum() / c / k) ** .5).clamp(max=4))(torch.bincount(torch.cat(ys), minlength=k).float() + 1); wl, wc = wt(list(Yl.values()), 3), wt(list(Yc.values()), len(C))
    m = Net(D[names[0]][0].shape[1], len(C), tok).to(DEV); opt = torch.optim.Adam(m.parameters(), 5e-4, weight_decay=1e-4)
    for e in range(epochs):
        m.train()
        for q in np.random.permutation(len(names)):
            n = names[q]; loss = 0
            for o in m(*D[n]):
                lp = Fn.log_softmax(o[0], 0); ll = torch.log(G @ lp.exp() + 1e-7); loss = loss + Fn.nll_loss(ll.T, Yl[n], weight=wl) + .15 * torch.clamp((ll[:, 1:] - ll.detach()[:, :-1]) ** 2, 0, 16).mean()
                if len(C) > 3: loss = loss + .5 * Fn.nll_loss(lp.T, Yc[n], weight=wc)
            opt.zero_grad(); loss.backward(); nn.utils.clip_grad_norm_(m.parameters(), 5.); opt.step()
    return m.eval()


@torch.no_grad()
def answer(ms, d): return np.mean([Fn.softmax(m(*d)[-1][0], 0).cpu().numpy().T for m in ms], 0)


def labels3(P, C): return np.stack([P[:, [i for i, c in enumerate(C) if c.endswith("|" + l)]].sum(1) for l in L3], 1)


def test(a):
    todo = [k for k in VERSIONS if not a.only or a.only in k][a.part::a.parts]
    for name in todo:
        f = f"{a.out}/hidden_{name.replace(' ', '_')}.npz"
        if os.path.exists(f): print("already done:", name, flush=True); continue
        use, up, act, tok = VERSIONS[name]; V = load(a.feat, a.feat_raw, a.sheets, up); C = classes(V) if act else ["x|" + l for l in L3]; jobs = sorted({v["job"] for v in V.values()}); R, t0 = {}, time.time()
        for q, g in enumerate(jobs[:a.jobs] if a.jobs else jobs):
            tr = [n for n, v in V.items() if v["job"] != g]; X, _ = prepare(V, use, tr); D = to_dev(V, X, tok); ms = [fit(D, V, tr, C, tok, a.epochs, s) for s in range(a.seeds)]
            for n in V:
                if V[n]["job"] == g: R[n] = answer(ms, D[n])
            print(f"{name}: job {q + 1}/{len(jobs)} hidden and scored, {(time.time() - t0) / 60:.1f} min", flush=True)
        np.savez_compressed(f, classes=np.array(C), **{"P_" + n: p.astype(np.float32) for n, p in R.items()}, **{"Y_" + n: V[n]["y"] for n in R})
    print("TESTS DONE", a.part, flush=True)


def heat(P, T): q = np.exp(np.log(P + 1e-6) / T); return q / q.sum(1, keepdims=True)


def finish(a):
    Q, out = {}, []; say = lambda s: (print(s, flush=True), out.append(s))
    for name in VERSIONS:
        f = f"{a.out}/hidden_{name.replace(' ', '_')}.npz"
        if os.path.exists(f): z = np.load(f); C = [str(c) for c in z["classes"]]; Q[name] = {n[2:]: (labels3(z[n], C), z["Y_" + n[2:]]) for n in z.files if n.startswith("P_")}
    say("Scores on hidden videos. 'gain' is against version 1, with the range from re-drawing the jobs 2000 times (if the range includes 0, the gain is not proven).\n"); say(f"{'version':24s} right  VA-or-not  found VA/ENVA/NVA   gain (points)")
    S, base, rng = {}, None, np.random.default_rng(0)
    for name, R in Q.items():
        J = collections.defaultdict(list)
        for n, (P, Y) in R.items(): J[job(n)].append((P.argmax(1) == Y))
        J = {g: np.concatenate(v) for g, v in J.items()}; P, Y = np.concatenate([r[0] for r in R.values()]), np.concatenate([r[1] for r in R.values()]); h = P.argmax(1); S[name] = np.mean(h == Y) * 100; gain = ""
        if base is None: base = J
        else:
            g = [k for k in J if k in base]; hit, old, num = (np.array([f(k) for k in g]) for f in (lambda k: J[k].sum(), lambda k: base[k].sum(), lambda k: len(J[k]))); r = rng.integers(0, len(g), (2000, len(g))); d = (hit - old)[r].sum(1) / num[r].sum(1) * 100
            gain = f"{(hit - old).sum() / num.sum() * 100:+.1f}  ({np.percentile(d, 5):+.1f} to {np.percentile(d, 95):+.1f})"
        say(f"{name:24s} {S[name]:4.1f}%  {np.mean((h == 0) == (Y == 0)) * 100:4.1f}%     {'/'.join(f'{np.mean(h[Y == i] == i) * 100:3.0f}%' for i in range(3))}      {gain}")
    say(f"{'always saying VA':24s} {np.mean(Y == 0) * 100:4.1f}%"); best = max(S, key=S.get); R = Q[best]; say(f"\nBest: {best}. (Picking the best of several versions makes its score look slightly better than it is.)")
    # honest confidence: one 'temperature' per job, set only from the other jobs
    Ts = np.arange(.6, 8.01, .1); nll = {n: np.array([-np.log(heat(P, T)[np.arange(len(Y)), Y] + 1e-9).sum() for T in Ts]) for n, (P, Y) in R.items()}; q, ok = [], []
    for n, (P, Y) in R.items(): T = Ts[np.sum([v for m, v in nll.items() if job(m) != job(n)] or [nll[n]], 0).argmin()]; H = heat(P, T); q.append(H.max(1)); ok.append(H.argmax(1) == Y)
    q, ok = np.concatenate(q), np.concatenate(ok); T = float(Ts[np.sum(list(nll.values()), 0).argmin()]); say(f"\nAfter correcting the confidence (temperature {T:.1f}):")
    for th in (.5, .6, .7, .8, .9): k = q >= th; say(f"   when sure >= {th:.0%}: {k.mean() * 100:5.1f}% of the time, right {ok[k].mean() * 100 if k.any() else 0:5.1f}%")
    say("\nPer video: " + json.dumps({n: round(float(np.mean(P.argmax(1) == Y)) * 100) for n, (P, Y) in R.items()}))
    open(f"{a.out}/RESULTS.txt", "w", encoding="utf-8").write("\n".join(out) + "\n")
    use, up, act, tok = VERSIONS[best]; V = load(a.feat, a.feat_raw, a.sheets, up); C = classes(V) if act else ["x|" + l for l in L3]; names = list(V); X, stats = prepare(V, use, names); D = to_dev(V, X, tok)
    ms = [fit(D, V, names, C, tok, a.epochs, s) for s in range(a.seeds)]
    torch.save(dict(version=best, use=use, tok=tok, classes=C, temperature=T, inputs=int(D[names[0]][0].shape[1]), stats={u: [torch.from_numpy(np.asarray(z, np.float32)) for z in s] for u, s in stats.items()},
                    rules={r[0]: [r[1], r[2]] for r in RULES}, hidden_score=float(S[best]), states=[{k: v.cpu() for k, v in m.state_dict().items()} for m in ms]), f"{a.out}/final_model.pt")
    print("FINAL WEIGHTS SAVED", f"{a.out}/final_model.pt", round(os.path.getsize(f"{a.out}/final_model.pt") / 1e6, 1), "MB", flush=True)


if __name__ == "__main__":
    ap = argparse.ArgumentParser(); [ap.add_argument(x) for x in ("do", "feat", "feat_raw", "sheets", "out")]; ap.add_argument("--part", type=int, default=0); ap.add_argument("--parts", type=int, default=1)
    ap.add_argument("--epochs", type=int, default=40); ap.add_argument("--seeds", type=int, default=3); ap.add_argument("--jobs", type=int, default=0); ap.add_argument("--only", default=""); a = ap.parse_args(); os.makedirs(a.out, exist_ok=True)
    if DEV == "cpu": torch.set_num_threads(int(os.environ.get("THREADS", 4)))
    {"test": test, "finish": finish}[a.do](a)
