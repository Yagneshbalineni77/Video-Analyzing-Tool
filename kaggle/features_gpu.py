"""Turn every video into numbers on an NVIDIA card (Kaggle T4). Same recipe as code\\vis2.py, aud2.py and vjx.py, so the
trained weights also work on the laptop. New: sideways videos are turned upright, and a person detector says who is there.

usage: features_gpu.py <videos folder> <output folder> [--part 0 --parts 2] [--raw] [--max_s 0]
  --raw    only the videos that need turning, but NOT turned (to measure what turning brings)
Finished videos are skipped, so it can be restarted.
"""
import argparse, glob, os, time
import av, cv2, numpy as np, torch
from scipy.signal import stft

ap = argparse.ArgumentParser(); ap.add_argument("videos"); ap.add_argument("out"); ap.add_argument("--part", type=int, default=0); ap.add_argument("--parts", type=int, default=1)
ap.add_argument("--raw", action="store_true"); ap.add_argument("--max_s", type=float, default=0); ap.add_argument("--no_video_model", action="store_true"); A = ap.parse_args()
DEV = "cuda" if torch.cuda.is_available() else "cpu"; HALF = torch.float16 if DEV == "cuda" else torch.float32; cv2.setNumThreads(1)

# name -> [(from second, until second, how to turn it upright)]
CW, CCW = cv2.ROTATE_90_CLOCKWISE, cv2.ROTATE_90_COUNTERCLOCKWISE
TURN = {}      # sideways videos, for example {"name of the video": [(0, 1e9, CCW)]}

def upright(im, name, t):
    if A.raw: return im
    for a, b, r in TURN.get(name, []):
        if a <= t < b: return np.ascontiguousarray(cv2.rotate(im, r))
    return im


# ---------------------------------------------------------------- models (used as they are, not trained)
from transformers import Dinov2Model, RTDetrV2ForObjectDetection, SiglipVisionModel, VJEPA2Model
load = lambda c, r, dt=HALF: c.from_pretrained(r, torch_dtype=dt).eval().to(DEV)
SIG, DINO = load(SiglipVisionModel, "google/siglip2-base-patch16-224"), load(Dinov2Model, "facebook/dinov2-small")
DET = load(RTDetrV2ForObjectDetection, "PekingU/rtdetr_v2_r18vd", torch.float32); VJ = None if A.no_video_model else load(VJEPA2Model, os.environ.get("VJEPA", "facebook/vjepa2-vitl-fpc64-256"))
MU, SD = np.array([.485, .456, .406], np.float32), np.array([.229, .224, .225], np.float32)
sz = lambda b, s=224: cv2.resize(b, (s, s), interpolation=cv2.INTER_AREA)


@torch.inference_mode()
def run(kind, imgs):
    R = []
    for i in range(0, len(imgs), 32):
        X = np.stack(imgs[i:i + 32]).astype(np.float32) / 255
        if kind == "sig": X = (X - .5) / .5
        if kind == "dino": X = (X - MU) / SD
        x = torch.from_numpy(np.ascontiguousarray(X.transpose(0, 3, 1, 2))).to(DEV, torch.float32 if kind == "det" else HALF)
        if kind == "sig": r = SIG(pixel_values=x).pooler_output
        elif kind == "dino": h = DINO(pixel_values=x).last_hidden_state; r = torch.cat([h[:, 0], h[:, 1:].mean(1)], 1)
        else:
            o = DET(pixel_values=x); r = torch.cat([o.logits.float().sigmoid()[:, :, :1], o.pred_boxes.float()], 2)      # COCO class 0 = person: score, cx, cy, w, h
        R.append(r.float().cpu().numpy())
    return np.concatenate(R)


@torch.inference_mode()
def video_model(clips):
    if VJ is None: return np.zeros((len(clips), 2048), np.float32), np.zeros((len(clips), 32, 1024), np.float16)      # only for quick checks
    X = ((np.stack(clips).astype(np.float32) / 255 - MU) / SD).transpose(0, 1, 4, 2, 3)
    z = VJ.get_vision_features(torch.from_numpy(np.ascontiguousarray(X)).to(DEV, HALF)).float().reshape(len(clips), 8, 16, 16, 1024)
    g = z.reshape(len(clips), 8, 256, 1024); f = torch.cat([g.mean((1, 2)), g[:, 4:].mean((1, 2)) - g[:, :4].mean((1, 2))], 1)
    tok = z.reshape(len(clips), 2, 4, 4, 4, 4, 4, 1024).mean((2, 4, 6)).reshape(len(clips), 32, 1024)                    # 2 times x 4 x 4 places
    return f.cpu().numpy(), tok.half().cpu().numpy()


def people(D, ims):
    """Numbers about who is in the picture (4 biggest people), plus a crop of the main person (black if nobody)."""
    F, crops = [], []
    for d, im in zip(D, ims):
        k = d[d[:, 0] >= .4]; k = k[np.argsort(-k[:, 3] * k[:, 4])][:4]; f = np.zeros(23, np.float32); f[:k.size] = k.ravel()
        f[20:] = [min((d[:, 0] >= .4).sum(), 8), d[:, 0].max(), (k[:, 3] * k[:, 4]).sum()]; F.append(f); H, W = im.shape[:2]; c = None
        if len(k):
            _, x, y, w, h = k[np.argmax(k[:, 0] * k[:, 3] * k[:, 4])]; x0, x1 = int(max(0, x - .6 * w) * W), int(min(1, x + .6 * w) * W); y0, y1 = int(max(0, y - .6 * h) * H), int(min(1, y + .6 * h) * H)
            if x1 - x0 > 8 and y1 - y0 > 8: c = sz(im[y0:y1, x0:x1])
        crops.append(c)
    P = np.zeros((len(ims), 768), np.float32); i = [j for j, c in enumerate(crops) if c is not None]
    if i: P[i] = run("sig", [crops[j] for j in i])
    return np.array(F), P


def sound(path):                                                  # identical to code\aud2.py
    SR = 16000
    with av.open(path) as c:
        r = av.AudioResampler(format="s16", layout="mono", rate=SR); x = np.concatenate([q.to_ndarray().ravel() for fr in c.decode(c.streams.audio[0]) for q in r.resample(fr)]).astype(np.float32) / 32768
    if A.max_s: x = x[:int(A.max_s * SR)]
    h = lambda f: 2595 * np.log10(1 + f / 700); _, _, Z = stft(x, SR, nperseg=512, noverlap=352); P = np.abs(Z) ** 2; p = 700 * (10 ** (np.linspace(h(60), h(7800), 42) / 2595) - 1); fr = np.linspace(0, SR / 2, P.shape[0])
    M = np.stack([np.clip(np.minimum((fr - p[i]) / (p[i + 1] - p[i]), (p[i + 2] - fr) / (p[i + 2] - p[i + 1])), 0, None) for i in range(40)]); L = np.log(M @ P + 1e-9)
    L = L - np.median(L, 1, keepdims=True); on = np.clip(np.diff(L, axis=1, prepend=L[:, :1]), 0, None); k = 50; f = []
    for i in range(L.shape[1] // k):
        a, b = L[:, i * k:(i + 1) * k], on[:, i * k:(i + 1) * k]; e = b.mean(0); f.append(np.r_[a.mean(1), a.max(1), b.max(1), e.max(), e.std(), (e > 1.0).sum(), (e > 2.0).sum()])
    return np.array(f, np.float32)


def video(path, name):
    c = av.open(path); st = c.streams.video[0]; st.codec_context.thread_type = "AUTO"
    nxt = 0.0; W, Z, B, T, mo, acc = [], [], [], [], [], []; pg = None; heat = np.zeros((32, 32), np.float32); O = {k: [] for k in ("sig", "zoom", "dino", "box", "pers")}
    vn = 0.0; buf, clips, vT, vF, vK = [], [], [], [], []

    def flush():
        if not W: return
        O["sig"].append(run("sig", W)); O["zoom"].append(run("sig", Z)); O["dino"].append(run("dino", W)); f, p = people(run("det", [sz(b, 640) for b in B]), B); O["box"].append(f); O["pers"].append(p)
        W.clear(); Z.clear(); B.clear()

    def vflush():
        if clips: f, k = video_model(clips); vF.append(f); vK.append(k); clips.clear()

    for fr in c.decode(st):
        t = float(fr.pts * st.time_base)
        if A.max_s and t > A.max_s: break
        pic, vid = t + 1e-3 >= nxt - .14, t + 1e-3 >= vn
        if not (pic or vid): continue
        im = upright(fr.to_ndarray(format="rgb24"), name, t)
        if vid:                                                   # as in code\vjx.py: 8 pictures a second, 16 per clip
            buf.append(sz(im, 256)); vn += 1 / 8
            if len(buf) == 16:
                clips.append(np.stack(buf)); vT.append(t - 1.0); buf = []
                if len(clips) == 8: vflush()
        if not pic: continue
        g = cv2.resize(cv2.cvtColor(im, cv2.COLOR_RGB2GRAY), (64, 64), interpolation=cv2.INTER_AREA).astype(np.float32)    # from here as in code\vis2.py
        if pg is not None:
            (dx, dy), _ = cv2.phaseCorrelate(pg, g); q = np.abs(g - cv2.warpAffine(pg, np.float32([[1, 0, dx], [0, 1, dy]]), (64, 64), borderMode=cv2.BORDER_REPLICATE))
            acc.append(np.r_[q.reshape(4, 16, 4, 16).mean((1, 3)).ravel(), q.mean(), abs(dx), abs(dy)]); h = cv2.resize(q, (32, 32), interpolation=cv2.INTER_AREA)
            if abs(dx) + abs(dy) < 3: heat = .7 * heat + .3 * h
        pg = g
        if t + 1e-3 >= nxt:
            b = cv2.boxFilter(heat, -1, (16, 16), borderType=cv2.BORDER_CONSTANT)[8:25, 8:25]; y, x = np.unravel_index(b.argmax(), b.shape); H, L = im.shape[:2]; y0, x0 = int(y / 32 * H), int(x / 32 * L)
            W.append(sz(im)); Z.append(sz(im[y0:y0 + H // 2, x0:x0 + L // 2])); s = min(1, 960 / max(H, L)); B.append(cv2.resize(im, None, fx=s, fy=s, interpolation=cv2.INTER_AREA) if s < 1 else im)
            mo.append(np.r_[np.mean(acc, 0) if acc else np.zeros(19), y / 16, x / 16]); acc = []; T.append(t); nxt += .5; pg = None
            if len(W) == 64: flush()
    flush(); vflush(); c.close()
    return dict(t=np.array(T), mot=np.array(mo, np.float32), **{k: np.concatenate(v) for k, v in O.items()}), dict(t=np.array(vT, np.float32), vj=np.concatenate(vF), tok=np.concatenate(vK))


if __name__ == "__main__":
    os.makedirs(A.out, exist_ok=True); fs = sorted(glob.glob(A.videos + "/**/*.mp4", recursive=True), key=os.path.getsize);
    if A.raw: fs = [f for f in fs if os.path.splitext(os.path.basename(f))[0] in TURN]
    fs = fs[A.part::A.parts]; t0 = time.time()
    for i, f in enumerate(fs):
        n = os.path.splitext(os.path.basename(f))[0]; o = f"{A.out}/{n}"
        if all(os.path.exists(o + e) for e in (".vis.npz", ".aud.npz", ".vj.npz")): print("already done:", n, flush=True); continue
        t1 = time.time(); np.savez_compressed(o + ".aud.npz", aud=sound(f)); v, j = video(f, n); np.savez_compressed(o + ".vj.npz", **j); np.savez_compressed(o + ".vis.npz", **v)
        print(f"card {A.part}: {i + 1}/{len(fs)} {n}: {len(v['t'])} pictures, {len(j['t'])} clips, someone there {np.mean(v['box'][:, 20] > 0) * 100:.0f}% of the time, {time.time() - t1:.0f}s (total {(time.time() - t0) / 60:.0f} min)", flush=True)
    print("FEATURES DONE", A.part, flush=True)
