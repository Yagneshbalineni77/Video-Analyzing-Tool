"""What the worker does, in words: a small picture model that learned from the rows of the team's own sheets.

It looks at four pictures of a moment (the whole scene, then the main worker close up three times) and does two things:
1. Where the timing model is less than 60% sure, it gives a second opinion on VA / ENVA / NVA.
2. It names every step ("Stapling fabric along edge" instead of "Stapling with the staple gun"), and splits a long step where the activity changes.

The model is models\\describer, made by kaggle\\install_describer.py. Without it, or with too little free memory, the website
works as before with its general names. The pictures and the question must stay the same as in kaggle\\describe_train.py.
"""
import collections
import ctypes
import json
import os
import re
from concurrent.futures import ThreadPoolExecutor

import av
import cv2
import numpy as np

import analyse
from describe_train import ASK, DETAIL, JOBS, centres, close, fit, moments, rule

MODEL = os.path.join(analyse.ROOT, "models", "describer")
UNSURE = .6              # below this the picture model decides the category
PIECE = 8                # seconds: longer stretches are looked at in pieces of about this length
MEMORY = 3.3             # GB that Windows must still have to give (see memory) before the model is loaded: it takes 3.1
WORK = {**JOBS, "Other": "making a piece of furniture"}
AND = {"pick": "picking", "place": "placing", "align": "aligning", "carry": "carrying", "position": "positioning", "reposition": "repositioning", "put": "putting", "move": "moving", "lift": "lifting",
       "pull": "pulling", "bring": "bringing", "flip": "flipping", "walk": "walking", "lay": "laying", "adjust": "adjusting", "handle": "handling", "smooth": "smoothing", "mark": "marking", "load": "loading", "stretch": "stretching"}


def memory():
    """GB that Windows can still give to programs: free memory plus free space in its page file on the disk. This is what runs out first.
    Free memory alone may be short: Windows then moves what idle programs hold to the disk by itself (tested with 1.3 GB free: normal speed)."""
    class Status(ctypes.Structure):
        _fields_ = [("size", ctypes.c_ulong), ("load", ctypes.c_ulong)] + [(k, ctypes.c_ulonglong) for k in ("total", "free", "limit", "left", "a", "b", "c")]
    s = Status()
    s.size = ctypes.sizeof(Status)
    return s.left / 2 ** 30 if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(s)) else 0

def info():
    """The facts about the installed model, or None if there is none."""
    p = os.path.join(MODEL, "describer.json")
    return json.load(open(p, encoding="utf-8")) if os.path.exists(p) else None


def tidy(text):
    """One clean line: "Placing and position next panel" -> "Placing and positioning next panel".
    Side remarks after a semicolon ("; helpers around") are left out: the model copies them from other videos."""
    text = " ".join(text.strip().split("\n")[0].split(";")[0].split()).strip(" .;,-")[:120]
    text = re.sub(r"(\band |, )(\w+)\b", lambda m: m[1] + AND.get(m[2], m[2]), text)
    return text[:1].upper() + text[1:]


def understand(answer):
    """"Category: VA\\nActivity: Stapling" -> ("VA", "Stapling"). The category is None if it is not one of the three."""
    first, _, rest = answer.partition("Activity:")
    k = re.search(r"\b(ENVA|NVA|VA)\b", first)
    return k and k[1], tidy(rest)


class Describer:
    def __init__(self, video, turn, process, box, folder=MODEL, device=None):
        import openvino as ov
        import openvino_genai as genai
        self.ov, self.process, self.box, self.turn, self.kept = ov, process, box, turn, {}
        self.video = av.open(video) if video else None
        device = device or ("GPU" if "GPU" in ov.Core().available_devices else "CPU")
        self.pipe = genai.VLMPipeline(folder, device, CACHE_DIR=os.path.join(analyse.ROOT, "models", "cache"))
        self.how = genai.GenerationConfig()
        self.how.max_new_tokens, self.how.do_sample, self.how.apply_chat_template = 40, False, False

    def pictures(self, seconds):
        """{second: (whole scene, main worker close up)}"""
        todo = sorted({s for s in seconds if s not in self.kept})
        if todo:
            st = self.video.streams.video[0]
            first = st.start_time or 0
            self.video.seek(int(todo[0] / st.time_base) + first, stream=st)
            im = None
            for fr in self.video.decode(st):
                if fr.pts is None:
                    continue
                im = fr
                while todo and float((fr.pts - first) * st.time_base) >= todo[0]:
                    self.keep(todo.pop(0), im)
                if not todo:
                    break
            for s in todo:                                   # the last second of a video may be missing
                if im is None:
                    raise ValueError("The video could not be read a second time.")
                self.keep(s, im)
        return {s: self.kept[s] for s in seconds}

    def keep(self, second, frame):
        im = frame.to_ndarray(format="rgb24")
        if self.turn:
            im = np.ascontiguousarray(cv2.rotate(im, cv2.ROTATE_90_COUNTERCLOCKWISE if self.turn == "left" else cv2.ROTATE_90_CLOCKWISE))
        self.kept[second] = fit(im, 384), close(im, self.box[min(second * 2, len(self.box) - 1)][:20].reshape(4, 5))

    def answer(self, pictures, question):
        x = [self.ov.Tensor(np.ascontiguousarray(p)[None]) for p in pictures]
        return str(self.pipe.generate(question, images=x, generation_config=self.how))

    def ask_all(self, asks):
        """One (category, words) per (start, end, centre, label or None). With a label the category is already decided.
        The pictures of the next questions are prepared while the model answers."""
        def look(start, end, centre, label):
            gap, times = moments(start, end, centre)
            p = self.pictures(times)
            return [p[times[1]][0]] + [p[t][1] for t in times], gap
        with ThreadPoolExecutor(1) as other:
            ready = collections.deque()
            for i, (_, _, _, label) in enumerate(asks):
                while len(ready) < 3 and i + len(ready) < len(asks):
                    ready.append(other.submit(look, *asks[i + len(ready)]))
                pictures, gap = ready.popleft().result()
                given = f"Category: {label}\nActivity:" if label else ""
                yield understand(given + self.answer(pictures, question(self.process, gap) + given))


def question(process, gap):
    """Word for word what the model saw in training."""
    return "<|im_start|>user\n" + "".join(f"<ov_genai_image_{i}>" for i in range(4)) + ASK.format(job=WORK[process], gap=gap) + "<|im_end|>\n<|im_start|>assistant\n"


def unsure(rows, sure):
    """The stretches of a second or longer inside a step where the timing model is not sure: (start, end) in seconds."""
    out = []
    for r in rows:
        a, b = int(round(r["start"] * 2)), min(int(round(r["end"] * 2)), len(sure))
        i = a
        while i < b:
            j = i
            while j < b and (sure[j] < UNSURE) == (sure[i] < UNSURE):
                j += 1
            if sure[i] < UNSURE and j - i >= 2:
                n = len(centres(i / 2, j / 2, PIECE))
                out += [(r, i + (j - i) * k // n, i + (j - i) * (k + 1) // n) for k in range(n)]
            i = j
    return out


def same(a, b):
    """Do two texts mean the same activity? The same action by the rulebook, and no detail (corner, strip, scissors ...) that speaks against it."""
    x, y = ({w for w, p in DETAIL.items() if re.search(p, t.lower())} for t in (a, b))
    return rule(a) == rule(b) and (x <= y or y <= x)


def improve(model, rows, sure, again, progress=lambda share: None):
    """rows = the table so far, sure = how sure the timing model is per half second, again(fixed) = the table with some categories fixed.
    Returns the new rows: "activity" is the picture model's text, "kind" the general name the totals are grouped by."""
    todo = unsure(rows, sure) if model.process != "Other" else []       # "Other" was never tested: only the words, no second opinion
    fixed, heard, count = np.full(len(sure), -1), [], 0
    whole = len(todo) + sum(len(centres(r["start"], r["end"], PIECE)) for r in rows) / 2        # a guess, only for the progress bar
    for (r, a, b), (label, text) in zip(todo, model.ask_all([(r["start"], r["end"], (a + b) / 4, None) for r, a, b in todo])):
        if label:
            fixed[a:b] = analyse.LABELS.index(label)
            heard.append(((a + b) / 4, label, text))
        count += 1
        progress(min(count / whole, .95))
    pieces = []                                              # [row, start, end, text]
    for r in again(fixed) if todo else rows:
        n = len(centres(r["start"], r["end"], PIECE))
        cuts = [r["start"]] + [round((r["start"] + (r["end"] - r["start"]) * k / n) * 2) / 2 for k in range(1, n)] + [r["end"]]
        for a, b in zip(cuts, cuts[1:]):
            near = [h for h in heard if h[1] == r["label"] and h[2] and abs(h[0] - (a + b) / 2) < min(3, (b - a) / 2)]
            pieces.append([r, a, b, min(near, key=lambda h: abs(h[0] - (a + b) / 2))[2] if near else None])
    asks = [p for p in pieces if p[3] is None]
    for p, (_, text) in zip(asks, model.ask_all([(p[0]["start"], p[0]["end"], (p[1] + p[2]) / 2, p[0]["label"]) for p in asks])):
        p[3] = text
        count += 1
        progress(min(count / (len(todo) + len(asks)), 1))
    out = []
    for r, a, b, text in pieces:
        text = text or r["activity"]
        if out and out[-1]["row"] is r and same(out[-1]["activity"], text):
            out[-1]["end"] = b
            out[-1]["activity"] = max(out[-1]["activity"], text, key=lambda t: sum(bool(re.search(p, t.lower())) for p in DETAIL.values()))
        else:
            out.append({**r, "row": r, "start": a, "end": b, "kind": r["activity"], "activity": text})
    for r in out:
        del r["row"]
    return out
