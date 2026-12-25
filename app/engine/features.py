"""Video -> numbers, on this computer (Intel graphics if present, otherwise the processor).

Same recipe as kaggle/features_gpu.py, which the weights were trained on. If you change one, change the other.
Only the numbers a model asks for are made, so a small model stays fast.
"""
import os

import av
import cv2
import numpy as np
import openvino as ov
from scipy.signal import stft

MODELS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "models")
MU, SD = np.array([.485, .456, .406], np.float32), np.array([.229, .224, .225], np.float32)
TURNS = {"left": cv2.ROTATE_90_COUNTERCLOCKWISE, "right": cv2.ROTATE_90_CLOCKWISE}


def small(im, s=224):
    return cv2.resize(im, (s, s), interpolation=cv2.INTER_AREA)


class Eyes:
    """The ready-made models, loaded only when needed."""

    def __init__(self):
        self.core, self.nets = ov.Core(), {}
        self.device = "GPU" if "GPU" in self.core.available_devices else "CPU"
        self.core.set_property({"CACHE_DIR": os.path.join(MODELS, "cache")})      # prepared once per computer, then loaded quickly

    def net(self, name):
        if name not in self.nets:
            path = {"sig": "sig_vision.onnx", "dino": "dino.onnx", "person": "person.xml", "video": "vjepa_l.xml"}[name]
            path = os.path.join(MODELS, path)
            if not os.path.exists(path):
                raise FileNotFoundError(f"Model file missing: models\\{os.path.basename(path)}")
            m = self.core.read_model(path)
            if name in ("sig", "dino"):
                m.reshape({m.inputs[0]: [8, 3, 224, 224]})
            k = self.core.compile_model(m, self.device)
            out = {"sig": "pooler_output", "dino": "last_hidden_state"}.get(name)
            self.nets[name] = (k, k.output(out) if out else k.output(0))
        return self.nets[name]

    def pictures(self, name, ims):
        k, o = self.net(name)
        res = []
        for i in range(0, len(ims), 8):
            x = np.stack(ims[i:i + 8]).astype(np.float32) / 255
            n = len(x)
            x = (x - .5) / .5 if name == "sig" else (x - MU) / SD
            if n < 8:
                x = np.concatenate([x, np.repeat(x[-1:], 8 - n, 0)])
            res.append(k([np.ascontiguousarray(x.transpose(0, 3, 1, 2))])[o][:n].copy())
        r = np.concatenate(res)
        return np.concatenate([r[:, 0], r[:, 1:].mean(1)], 1) if name == "dino" else r

    def people(self, ims):
        """23 numbers per picture about who is there, and a close look at the main person (zeros if nobody)."""
        k, o = self.net("person")
        numbers, crops = [], []
        for im in ims:
            x = small(im, 640).astype(np.float32).transpose(2, 0, 1)[None] / 255
            d = k([np.ascontiguousarray(x)])[o][0]                       # score, centre x, centre y, width, height
            top = d[d[:, 0] >= .4]
            top = top[np.argsort(-top[:, 3] * top[:, 4])][:4]
            f = np.zeros(23, np.float32)
            f[:top.size] = top.ravel()
            f[20:] = [min((d[:, 0] >= .4).sum(), 8), d[:, 0].max(), (top[:, 3] * top[:, 4]).sum()]
            numbers.append(f)
            crop, (h, w) = None, im.shape[:2]
            if len(top):
                _, cx, cy, bw, bh = top[np.argmax(top[:, 0] * top[:, 3] * top[:, 4])]
                x0, x1 = int(max(0, cx - .6 * bw) * w), int(min(1, cx + .6 * bw) * w)
                y0, y1 = int(max(0, cy - .6 * bh) * h), int(min(1, cy + .6 * bh) * h)
                if x1 - x0 > 8 and y1 - y0 > 8:
                    crop = small(im[y0:y1, x0:x1])
            crops.append(crop)
        look = np.zeros((len(ims), 768), np.float32)
        there = [i for i, c in enumerate(crops) if c is not None]
        if there:
            look[there] = self.pictures("sig", [crops[i] for i in there])
        return np.array(numbers), look

    def clip(self, frames):
        k, o = self.net("video")
        x = ((np.stack(frames).astype(np.float32) / 255 - MU) / SD).transpose(0, 3, 1, 2)[None]
        return k([np.ascontiguousarray(x)])[o][0].copy()


def sound(path):
    """124 numbers per half second about the sound (silence if the video has none)."""
    rate = 16000
    with av.open(path) as c:
        if not c.streams.audio:
            return None
        r = av.AudioResampler(format="s16", layout="mono", rate=rate)
        x = [q.to_ndarray().ravel() for fr in c.decode(c.streams.audio[0]) for q in r.resample(fr)]
    if not x or sum(map(len, x)) < rate:
        return None
    x = np.concatenate(x).astype(np.float32) / 32768
    power = np.abs(stft(x, rate, nperseg=512, noverlap=352)[2]) ** 2
    to_mel = lambda f: 2595 * np.log10(1 + f / 700)
    p = 700 * (10 ** (np.linspace(to_mel(60), to_mel(7800), 42) / 2595) - 1)
    fr = np.linspace(0, rate / 2, power.shape[0])
    bands = np.stack([np.clip(np.minimum((fr - p[i]) / (p[i + 1] - p[i]), (p[i + 2] - fr) / (p[i + 2] - p[i + 1])), 0, None) for i in range(40)])
    loud = np.log(bands @ power + 1e-9)
    loud = loud - np.median(loud, 1, keepdims=True)
    onset = np.clip(np.diff(loud, axis=1, prepend=loud[:, :1]), 0, None)
    rows = []
    for i in range(loud.shape[1] // 50):
        a, b = loud[:, i * 50:(i + 1) * 50], onset[:, i * 50:(i + 1) * 50]
        e = b.mean(0)
        rows.append(np.r_[a.mean(1), a.max(1), b.max(1), e.max(), e.std(), (e > 1.0).sum(), (e > 2.0).sum()])
    return np.array(rows, np.float32)


def read(path, use, turn="", progress=lambda share: None):
    """All the numbers named in `use`, one row per half second. Returns (features, length of the video in seconds)."""
    eyes, want_people, want_video = Eyes(), "box" in use or "pers" in use, "vj" in use
    out = {k: [] for k in ("sig", "zoom", "dino", "box", "pers", "mot")}
    whole, zoomed, full, moved = [], [], [], []
    clips, clip_t, buf = [], [], []
    times, before, heat = [], None, np.zeros((32, 32), np.float32)
    next_pic, next_vid, t = 0.0, 0.0, 0.0

    def flush():
        if not whole:
            return
        for key, ims in (("sig", whole), ("zoom", zoomed), ("dino", whole)):
            if key in use:
                out[key].append(eyes.pictures("dino" if key == "dino" else "sig", ims))
        if want_people:
            f, look = eyes.people(full)
            out["box"].append(f)
            out["pers"].append(look)
        for x in (whole, zoomed, full):
            x.clear()

    with av.open(path) as c:
        st = c.streams.video[0]
        st.codec_context.thread_type = "AUTO"
        length = float(st.duration * st.time_base) if st.duration else float((c.duration or 0) / 1e6)
        first = None
        for fr in c.decode(st):
            if fr.pts is None:
                continue
            t = float(fr.pts * st.time_base)
            first = t if first is None else first
            t -= first
            pic, vid = t + 1e-3 >= next_pic - .14, want_video and t + 1e-3 >= next_vid
            if not (pic or vid):
                continue
            im = fr.to_ndarray(format="rgb24")
            if turn in TURNS:
                im = np.ascontiguousarray(cv2.rotate(im, TURNS[turn]))
            if vid:                                                       # 8 pictures a second, 16 per clip
                buf.append(small(im, 256))
                next_vid += 1 / 8
                if len(buf) == 16:
                    clips.append(eyes.clip(buf))
                    clip_t.append(t - 1.0)
                    buf = []
            if not pic:
                continue
            g = cv2.resize(cv2.cvtColor(im, cv2.COLOR_RGB2GRAY), (64, 64), interpolation=cv2.INTER_AREA).astype(np.float32)
            if before is not None:                                        # movement, with the camera's own movement taken out
                (dx, dy), _ = cv2.phaseCorrelate(before, g)
                q = np.abs(g - cv2.warpAffine(before, np.float32([[1, 0, dx], [0, 1, dy]]), (64, 64), borderMode=cv2.BORDER_REPLICATE))
                moved.append(np.r_[q.reshape(4, 16, 4, 16).mean((1, 3)).ravel(), q.mean(), abs(dx), abs(dy)])
                if abs(dx) + abs(dy) < 3:
                    heat = .7 * heat + .3 * cv2.resize(q, (32, 32), interpolation=cv2.INTER_AREA)
            before = g
            if t + 1e-3 < next_pic:
                continue
            b = cv2.boxFilter(heat, -1, (16, 16), borderType=cv2.BORDER_CONSTANT)[8:25, 8:25]
            y, x = np.unravel_index(b.argmax(), b.shape)
            h, w = im.shape[:2]
            y0, x0 = int(y / 32 * h), int(x / 32 * w)
            whole.append(small(im))
            zoomed.append(small(im[y0:y0 + h // 2, x0:x0 + w // 2]))
            if want_people:
                s = min(1, 960 / max(h, w))
                full.append(cv2.resize(im, None, fx=s, fy=s, interpolation=cv2.INTER_AREA) if s < 1 else im)
            out["mot"].append(np.r_[np.mean(moved, 0) if moved else np.zeros(19), y / 16, x / 16])
            moved, before = [], None
            times.append(t)
            next_pic += .5
            if len(whole) == 32:
                flush()
                progress(min(t / length, 1) if length else 0)
    flush()
    if len(times) < 4:
        raise ValueError("The video is too short or could not be read.")
    f = {k: np.concatenate(v) for k, v in out.items() if k != "mot" and v}
    f["mot"] = np.array(out["mot"], np.float32)
    n = len(times)
    if "aud" in use:
        a = sound(path)
        a = np.zeros((n, 124), np.float32) if a is None else a[:n]
        f["aud"] = np.vstack([a, np.repeat(a[-1:], n - len(a), 0)]) if len(a) < n else a
    if want_video:
        if len(clips) < 2:
            raise ValueError("The video is too short for this model (at least 4 seconds).")
        ct, cv = np.array(clip_t), np.stack(clips)
        g = np.arange(n) * .5 + .25
        i = np.clip(np.searchsorted(ct, g), 1, len(ct) - 1)
        w = ((g - ct[i - 1]) / (ct[i] - ct[i - 1])).clip(0, 1)[:, None]
        f["vj"] = (1 - w) * cv[i - 1] + w * cv[i]
    return f, max(length, t)
