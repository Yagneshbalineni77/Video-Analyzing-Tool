"""Teach a small picture model (Qwen3-VL 2B) to say what a worker does, in the words of the team's own sheets.

Each row of a sheet is an example: one picture of the scene and three close pictures of the worker -> "Category: VA / Activity: Stapling the corner".
Only a small add-on (LoRA) is trained. The model itself stays as it is, so the laptop only needs the add-on.
Every score is on hidden jobs: the add-on never saw a video of the job it is scored on.

usage: describe_train.py quick    <videos> <sheets> <scratch> <scratch> [--part 0]          does it all work on this computer? noise instead of pictures, 2 to 3 minutes
       describe_train.py pictures <videos> <sheets> <frames> [--part 0 --parts 2]
       describe_train.py fold     <videos> <sheets> <frames> <out> --part 0 --parts 2      hidden-job tests, FOLDS shared between the cards
       describe_train.py final    <videos> <sheets> <frames> <out>                         the add-on for the laptop, trained on all jobs
       describe_train.py report   <videos> <sheets> <frames> <out>
Finished parts are skipped, so it can be restarted.
"""
import argparse, collections, glob, json, os, random, re, sys, time
import cv2, numpy as np, openpyxl
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from make_rulebook import RULES

MODEL, FOLDS, LABELS = os.environ.get("MODEL", "Qwen/Qwen3-VL-2B-Instruct"), 4, ("VA", "ENVA", "NVA")
FAMILY = {"Binding": "Binding", "Carpentry": "Carpentry", "Packing": "Packing"}            # every other folder is cladding
JOBS = {
    "Cladding": "covering a panel or seat with foam and fabric. The fabric is pulled tight, fixed with a staple gun and trimmed with scissors",
    "Carpentry": "building a wooden part. Strips, rails and plywood are fixed with a nail gun",
    "Binding": "fixing strips and brackets on a panel with a drill and screws",
    "Packing": "packing panels with foam, tape and a carton",
}
ASK = """Job: {job}.
The first picture shows the whole scene. The next three pictures show the main worker close up, {gap} s apart, in time order.
Category: VA = a tool works on the product. ENVA = needed handling. NVA = away, waiting or idle.
Give the category and the activity."""
# name -> [(from second, until second, how to turn it upright)], the same as in features_gpu.py
CW, CCW = cv2.ROTATE_90_CLOCKWISE, cv2.ROTATE_90_COUNTERCLOCKWISE
TURN = {}      # sideways videos, for example {"name of the video": [(0, 1e9, CCW)]}


# ---------------------------------------------------------------- the words
ING = {"pick": "Picking", "place": "Placing", "put": "Putting", "staple": "Stapling", "screw": "Screwing", "nail-gun": "Nailing", "lift": "Lifting", "turn": "Turning", "walk": "Walking", "align": "Aligning",
       "load": "Loading", "reposition": "Repositioning", "re-position": "Repositioning", "move": "Moving", "position": "Positioning", "bring": "Bringing", "carry": "Carrying", "flip": "Flipping", "fold": "Folding",
       "tape": "Taping", "close": "Closing", "slide": "Sliding", "pull": "Pulling", "wrap": "Wrapping", "bend": "Bending", "lay": "Laying", "unfold": "Unfolding", "inspect": "Checking", "check": "Checking", "leave": "Leaving",
       "reach": "Reaching", "adjust": "Adjusting", "press": "Pressing", "cut": "Cutting", "trim": "Trimming", "walks": "Walking", "push": "Pushing", "hold": "Holding", "stand": "Standing", "get": "Getting", "take": "Taking", "set": "Setting"}

def clean(s):
    """The sheet's words without operator numbers and side notes, always starting the same way (Staple -> Stapling)."""
    s = re.sub(r"\([^)]*\)?", " ", str(s)); s = re.sub(r"\b(Op ?\d|Operator \d)\b:?", " ", s); s = re.sub(r"[,;/ -]*\b(clip (starts|ends)|till end of clip|end of clip)\b.*$", "", s, flags=re.I)
    w = re.sub(r"\s+", " ", s).strip(" ,;/-").split(" "); w[0] = ING.get(w[0].lower(), w[0]); s = " ".join(w); return s[:1].upper() + s[1:]

def rule(s): return next((u[0] for u in RULES if re.search(u[3], s.lower())), "other")
SAME = {**dict.fromkeys(("R8", "R10", "R28"), "place, lift or turn"), **dict.fromkeys(("R11", "R16"), "tool or own table"), **dict.fromkeys(("R18", "R19", "R20", "R21", "R23"), "away or waiting")}     # as on the website today
DETAIL = {"corner": "corner", "edge": r"\bedge", "end": r"\bends?\b", "strip": "strip|batten", "rail": r"\brail", "fabric": "fabric|cloth|cover", "panel": "panel|board", "foam": "foam", "carton": "carton|box|flap", "tape": r"\btap", "screw": "screw",
          "gun": r"\bgun", "scissors": "scissor|cutter|trim", "turn": "flip|turn", "fold": "fold|tuck", "pull": "pull|stretch|smooth|taut", "load": "load"}


# ---------------------------------------------------------------- the examples
def job(n): return re.sub(r"\s*\(.*?half.*?\)\s*$", "", n, flags=re.I)      # two halves of one job

def examples(sheets):
    R = []
    for x in sorted(glob.glob(sheets + "/**/*.xlsx", recursive=True)):
        n = os.path.splitext(os.path.basename(x))[0]
        if n.startswith("~$"): continue
        for r in openpyxl.load_workbook(x, data_only=True)["Timeline"].iter_rows(min_row=2, values_only=True):
            if r[6] in LABELS and r[4] > r[3]: R.append(dict(video=n, job=job(n), process=FAMILY.get(os.path.basename(os.path.dirname(x)), "Cladding"), start=float(r[3]), end=float(r[4]), label=r[6], sheet=str(r[7]), text=clean(r[7])))
    J = collections.defaultdict(list)
    for r in R:
        if r["job"] not in J[r["process"]]: J[r["process"]].append(r["job"])
    k, fold = 0, {}
    for p in sorted(J):                                                                      # every process is spread over all folds
        for j in sorted(J[p]): fold[j] = k % FOLDS; k += 1
    for r in R: r["fold"] = fold[r["job"]]
    return R

def moments(a, b, centre):
    """Seconds of the three close pictures: 1 s apart in short steps, 2 s apart in longer ones, never outside the step."""
    gap = 1 if b - a < 5 else 2; return gap, [int(min(max(centre + k * gap, a), b - .01)) for k in (-1, 0, 1)]

def centres(a, b, every=8):
    n = max(1, int(round((b - a) / every))); return [a + (b - a) * (i + .5) / n for i in range(n)]


# ---------------------------------------------------------------- the pictures (the laptop uses the same two functions)
def fit(im, long):
    """Longest side = long, both sides a multiple of 32, not too narrow."""
    h, w = im.shape[:2]; s = long / max(h, w); r = lambda v: max(160, int(round(v * s / 32)) * 32); return cv2.resize(im, (r(w), r(h)), interpolation=cv2.INTER_AREA)

def close(im, people):
    """The main worker with some room around. people = rows of (score, centre x, centre y, width, height) between 0 and 1. The whole picture if nobody is there."""
    H, W = im.shape[:2]; k = people[people[:, 0] >= .4]
    if len(k):
        _, x, y, w, h = k[np.argmax(k[:, 0] * k[:, 3] * k[:, 4])]; x0, x1 = int(max(0, x - .6 * w) * W), int(min(1, x + .6 * w) * W); y0, y1 = int(max(0, y - .6 * h) * H), int(min(1, y + .6 * h) * H)
        if x1 - x0 > 40 and y1 - y0 > 40: im = im[y0:y1, x0:x1]
    return fit(im, 448)

def pictures(A):
    import av, torch
    from transformers import RTDetrV2ForObjectDetection
    dev = "cuda" if torch.cuda.is_available() else "cpu"; det = RTDetrV2ForObjectDetection.from_pretrained("PekingU/rtdetr_v2_r18vd").eval().to(dev)
    names = sorted({r["video"] for r in examples(A.sheets)}); names = names[A.part::A.parts][:A.max or None]; files = {os.path.splitext(os.path.basename(f))[0]: f for f in glob.glob(A.videos + "/**/*.mp4", recursive=True)}
    for n in names:
        d = f"{A.frames}/{n}"; t0 = time.time()
        if os.path.exists(d + "/done"): continue
        os.makedirs(d, exist_ok=True); hold, sec = [], 0
        def flush():
            x = np.stack([cv2.resize(i, (640, 640), interpolation=cv2.INTER_AREA) for _, i in hold]).astype(np.float32).transpose(0, 3, 1, 2) / 255
            with torch.inference_mode(): o = det(pixel_values=torch.from_numpy(x).to(dev))
            P = torch.cat([o.logits.float().sigmoid()[:, :, :1], o.pred_boxes.float()], 2).cpu().numpy()
            for (s, im), p in zip(hold, P):
                for tag, z in (("a", fit(im, 384)), ("b", close(im, p))): cv2.imwrite(f"{d}/{s:05d}{tag}.jpg", z[:, :, ::-1], [cv2.IMWRITE_JPEG_QUALITY, 93])
            hold.clear()
        with av.open(files[n]) as c:
            v = c.streams.video[0]; v.thread_type = "AUTO"
            for f in c.decode(v):
                if f.time is None or f.time < sec: continue
                im = f.to_ndarray(format="rgb24")
                for a, b, r in TURN.get(n, []):
                    if a <= f.time < b: im = cv2.rotate(im, r); break
                hold.append((sec, im)); sec += 1
                if len(hold) == 16: flush()
                if A.max_s and sec > A.max_s: break
        if hold: flush()
        open(d + "/done", "w").write(str(sec)); print(f"  {n:46} {sec} seconds, {time.time() - t0:.0f} s", flush=True)


# ---------------------------------------------------------------- the model
class Describer:
    def __init__(s, A):
        import torch
        from transformers import AutoConfig, AutoProcessor, Qwen3VLForConditionalGeneration as Q
        s.t, s.A, s.dev = torch, A, "cuda" if torch.cuda.is_available() else "cpu"; s.pro = AutoProcessor.from_pretrained(MODEL); s.last = {}
        if A.tiny:                                                                           # a toy model with random weights: checks the code without a GPU
            c = AutoConfig.from_pretrained(MODEL); t, v = c.text_config, c.vision_config; t.num_hidden_layers, t.hidden_size, t.intermediate_size, t.num_attention_heads, t.num_key_value_heads, t.head_dim = 2, 64, 128, 4, 2, 16
            v.depth, v.hidden_size, v.intermediate_size, v.num_heads, v.out_hidden_size, v.deepstack_visual_indexes = 3, 64, 128, 4, 64, [0, 1]
            if getattr(t, "rope_parameters", None): t.rope_parameters = {**t.rope_parameters, "mrope_section": [4, 2, 2]}
            torch.manual_seed(0); s.m = Q(c).to(s.dev); s.half = None
        else:
            s.half = torch.float16 if s.dev == "cuda" else None; s.m = Q.from_pretrained(MODEL, dtype=s.half or torch.float32).to(s.dev)
        s.m.eval()

    def auto(s): return s.t.autocast("cuda", dtype=s.half) if s.half else s.t.autocast("cpu", enabled=False)

    def read(s, r, times, mix=False):
        """One scene picture and three close ones. mix = small random changes, so the model does not learn the pictures by heart."""
        P = []
        for tag, sec in [("a", times[1])] + [("b", x) for x in times]:
            im = None
            for back in range(4):                                                            # the last second of a video may be missing
                im = cv2.imread(f"{s.A.frames}/{r['video']}/{max(0, sec - back):05d}{tag}.jpg")
                if im is not None: break
            if im is None: raise FileNotFoundError(f"no picture for {r['video']} second {sec}")
            P.append(im[:, :, ::-1])
        if mix:
            flip = random.random() < .5 and not re.search(r"\b(left|right)\b", r["text"], re.I); g, b = random.uniform(.8, 1.2), random.uniform(-18, 18)
            P = [np.clip((p[:, ::-1] if flip else p).astype(np.float32) * g + b, 0, 255).astype(np.uint8) for p in P]
            P[1:] = [cv2.resize(p[int(q[0] * p.shape[0]):p.shape[0] - int(q[1] * p.shape[0]), int(q[2] * p.shape[1]):p.shape[1] - int(q[3] * p.shape[1])], (p.shape[1], p.shape[0])) for q in [[random.uniform(0, .07) for _ in range(4)]] for p in P[1:]]
        return [np.ascontiguousarray(p) for p in P]

    def question(s, r, gap):
        return s.pro.apply_chat_template([dict(role="user", content=[dict(type="image")] * 4 + [dict(type="text", text=ASK.format(job=JOBS[r["process"]], gap=gap))])], tokenize=False, add_generation_prompt=True)

    def inputs(s, text, pics): return {k: v.to(s.dev) for k, v in s.pro(text=[text], images=pics, return_tensors="pt").items()}

    def learn(s, R, epochs, seed=0):
        from peft import LoraConfig, get_peft_model
        t = s.t; random.seed(seed); np.random.seed(seed); t.manual_seed(seed)
        s.m = get_peft_model(s.m, LoraConfig(r=16, lora_alpha=16, lora_dropout=.05, target_modules=r".*language_model\.layers\.\d+\.(self_attn\.(q|k|v|o)_proj|mlp\.(gate|up|down)_proj)"))       # alpha = r: strength 1, the same on the laptop
        for p in s.m.parameters():
            if p.requires_grad: p.data = p.data.float()
        if s.half:                                                                           # some models give no valid number in half precision: then use full precision (slower, still fits)
            with t.no_grad(), s.auto():
                fine = all(t.isfinite(s.m(**s.inputs(s.question(r, 1) + r["text"], s.read(r, moments(r["start"], r["end"], r["start"])[1]))).logits[:, -1]).all() for r in R[:3])
            print("  half precision works" if fine else "  half precision does not work, using full precision", flush=True)
            if not fine: s.m.float(); s.half = None
        s.m.enable_input_require_grads(); s.m.gradient_checkpointing_enable(gradient_checkpointing_kwargs=dict(use_reentrant=False)); s.m.train(); s.m.config.use_cache = False
        W = [min(3, len(centres(r["start"], r["end"], 6))) for r in R]; total = sum(W) * epochs; group = 8; steps = max(1, total // group); par = [p for p in s.m.parameters() if p.requires_grad]
        opt = t.optim.AdamW(par, 2e-4, weight_decay=.01); sch = t.optim.lr_scheduler.LambdaLR(opt, lambda q: min((q + 1) / max(1, .06 * steps), max(.05, 1 - q / steps))); sc = t.amp.GradScaler("cuda", enabled=bool(s.half)); t0, n, run, bad = time.time(), 0, [], 0
        print(f"  learning from {len(R)} rows, {total} looks, {sum(p.numel() for p in par) / 1e6:.1f} million numbers", flush=True)
        for e in range(epochs):
            order = [i for i, w in enumerate(W) for _ in range(w)]; random.shuffle(order)
            for i in order:
                r = R[i]; gap, times = moments(r["start"], r["end"], random.uniform(r["start"], r["end"])); answer = f"Category: {r['label']}\nActivity: {r['text']}<|im_end|>\n"
                x = s.inputs(s.question(r, gap) + answer, s.read(r, times, True)); k = len(s.pro.tokenizer(answer, add_special_tokens=False).input_ids); y = x["input_ids"].clone(); y[:, :-k] = -100
                if n == 0: assert s.pro.tokenizer.decode(x["input_ids"][0, -k:]) == answer, "the answer is not at the end of the text"
                with s.auto(): loss = s.m(**x, labels=y).loss
                if not t.isfinite(loss):
                    bad += 1; n += 1; assert bad < 25, "the loss is not a number, also in full precision"
                    if bad == 5 and s.half: print("  half precision stopped working, going on in full precision", flush=True); s.m.float(); s.half = None; sc = t.amp.GradScaler("cuda", enabled=False); opt.zero_grad(set_to_none=True)
                    continue
                sc.scale(loss / group).backward(); run.append(loss.item()); n += 1
                if n % group == 0:
                    sc.unscale_(opt); t.nn.utils.clip_grad_norm_(par, 1.0); sc.step(opt); sc.update(); opt.zero_grad(set_to_none=True); sch.step()
                if n % 200 == 0 or n == total: print(f"    {n}/{total}  loss {np.mean(run[-200:]):.3f}  {(time.time() - t0) / 60:.0f} min, about {(time.time() - t0) / n * (total - n) / 60:.0f} min left", flush=True)
        s.m.gradient_checkpointing_disable(); s.m.eval(); s.m.config.use_cache = True

    def say(s, r, times, gap, start=""):
        """The model's own words. start = how the answer must begin (the category, when the timing model has already decided it)."""
        x = s.inputs(s.question(r, gap) + start, s.read(r, times))
        with s.t.inference_mode(), s.auto(): o = s.m.generate(**x, max_new_tokens=40, do_sample=False)
        return (start + s.pro.tokenizer.decode(o[0, x["input_ids"].shape[1]:], skip_special_tokens=True)).strip()

    def test(s, R, limit=0):
        out, t0 = [], time.time()
        W = [(r, c, (r["end"] - r["start"]) / len(q)) for r in R for q in [centres(r["start"], r["end"])] for c in q]
        for r, c, w in W[:limit or None]:
            gap, times = moments(r["start"], r["end"], c); out.append(dict(video=r["video"], process=r["process"], job=r["job"], at=round(c, 1), seconds=w, label=r["label"], text=r["text"], free=s.say(r, times, gap), given=s.say(r, times, gap, f"Category: {r['label']}\nActivity:")))
        print(f"  tested {len(out)} moments in {(time.time() - t0) / 60:.0f} min", flush=True); return out


def quick(A):
    """Load, learn, answer and save once with a few rows and noise for pictures, so that a problem with this computer shows in minutes."""
    import torch
    t0 = time.time(); R = examples(A.sheets); R = R[A.part::len(R) // 8][:8]; A.frames += f"/noise{A.part}"; rng = np.random.default_rng(0)
    for r in R:
        os.makedirs(f"{A.frames}/{r['video']}", exist_ok=True)
        for s in range(int(r["start"]), int(r["end"]) + 1):
            for tag, w in (("a", 224), ("b", 256)): cv2.imwrite(f"{A.frames}/{r['video']}/{s:05d}{tag}.jpg", rng.integers(0, 255, (384 if tag == "a" else 448, w, 3), dtype=np.uint8))
    d = Describer(A); d.learn(R, 1); r = R[0]; gap, times = moments(r["start"], r["end"], r["start"]); print("  it says:", repr(d.say(r, times, gap, "Category: VA\nActivity:")), flush=True); d.m.save_pretrained(f"{A.out}/ready_{A.part}")
    print(f"card {A.part + 1} works, {time.time() - t0:.0f} s, highest graphics memory {torch.cuda.max_memory_allocated() / 1e9 if torch.cuda.is_available() else 0:.1f} GB", flush=True)

def fold(A):
    R = examples(A.sheets)
    for k in range(FOLDS)[A.part::A.parts]:
        f = f"{A.out}/hidden_{k}.json"
        if os.path.exists(f): continue
        a, b = [r for r in R if r["fold"] != k], [r for r in R if r["fold"] == k]; assert not {r["job"] for r in a} & {r["job"] for r in b}
        if A.max: a, b = a[::max(1, len(a) // A.max)], b[::max(1, len(b) // A.max)]
        print(f"test {k + 1} of {FOLDS}, hidden: {', '.join(sorted({r['job'] for r in b}))}", flush=True); d = Describer(A); d.learn(a, A.epochs); o = d.test(b, A.max); json.dump(o, open(f, "w")); del d
        import gc, torch; gc.collect(); torch.cuda.empty_cache()

def final(A):
    f = A.out + "/addon"
    if os.path.exists(f + "/adapter_model.safetensors"): return
    R = examples(A.sheets); d = Describer(A); use = R[::max(1, len(R) // A.max)] if A.max else R; d.learn(use, A.epochs); d.m.save_pretrained(f)
    import shutil; os.makedirs(A.out + "/check", exist_ok=True); C = []                      # a few answers with their pictures: the laptop must give the same words
    for i, r in enumerate(use[::max(1, len(use) // 12)][:12]):
        gap, times = moments(r["start"], r["end"], (r["start"] + r["end"]) / 2); names = []
        for q, p in enumerate(d.read(r, times)): names.append(f"{i:02d}_{q}.png"); cv2.imwrite(f"{A.out}/check/{names[-1]}", p[:, :, ::-1])
        C.append(dict(pictures=names, prompt=d.question(r, gap), process=r["process"], gap=gap, says=d.say(r, times, gap), sheet=r["text"]))
    json.dump(C, open(A.out + "/check/check.json", "w"), indent=1)

def report(A):
    O = [o for k in range(FOLDS) for o in (json.load(open(f"{A.out}/hidden_{k}.json")) if os.path.exists(f"{A.out}/hidden_{k}.json") else [])]; R = examples(A.sheets); assert O, "no finished tests"
    T = np.array([o["seconds"] for o in O]); L = []; act = lambda s: s.split("Activity:")[-1].strip().split("\n")[0]; cat = lambda s: next((l for l in ("ENVA", "NVA", "VA") if re.search(rf"\b{l}\b", s.split("Activity:")[0])), "")
    has = lambda S: np.array([[bool(re.search(p, x.lower())) for p in DETAIL.values()] for x in S]); true = has([o["text"] for o in O]); say = L.append
    usual = {}
    for o in O:                                                                              # to beat: always the most usual row of the other jobs with the same process and category
        k = (o["job"], o["process"], o["label"])
        if k not in usual:
            c = [r["text"] for r in R if r["job"] != o["job"] and r["process"] == o["process"] and r["label"] == o["label"]] or ["Waiting"]; m = collections.Counter(map(rule, c)).most_common(1)[0][0]; usual[k] = collections.Counter(x for x in c if rule(x) == m).most_common(1)[0][0]
    G = {"always the usual activity": [usual[o["job"], o["process"], o["label"]] for o in O], "picture model": [act(o["given"]) for o in O]}
    say(f"Hidden jobs only. {len(O)} moments, {T.sum() / 60:.0f} minutes, {len({o['job'] for o in O})} jobs. The category is given, as on the website.\n"); say(f"{'':28}{'same action':>12}{'same group':>12}{'details right':>15}{'details found':>15}{'different texts':>17}")
    for n, S in G.items():
        g = has(S); same = np.array([rule(a) == rule(o["text"]) for a, o in zip(S, O)]); grp = np.array([SAME.get(rule(a), rule(a)) == SAME.get(rule(o["text"]), rule(o["text"])) for a, o in zip(S, O)])
        say(f"{n:28}{np.average(same, weights=T):12.1%}{np.average(grp, weights=T):12.1%}{(g & true).sum() / max(1, g.sum()):15.1%}{(g & true).sum() / max(1, true.sum()):15.1%}{len(set(S)):17}")
    say(f"\nCategory from the picture model alone: {np.average([cat(o['free']) == o['label'] for o in O], weights=T):.1%} of the time (the timing model: 67.9%, always VA: {np.average([o['label'] == 'VA' for o in O], weights=T):.1%})")
    say("\nsame action = the rulebook gives both texts the same rule. same group = as the names on the website today.\ndetails right = when it says corner, edge, strip, scissors, ... the sheet says so too. details found = how many of the sheet's details it says.\n")
    g = has(G["picture model"]); say("Per detail (said / right / in the sheets): " + ", ".join(f"{w} {g[:, i].sum()}/{(g & true)[:, i].sum()}/{true[:, i].sum()}" for i, w in enumerate(DETAIL))); say("\nExamples (chosen at random):"); rng = random.Random(0)
    for o in rng.sample(O, min(40, len(O))): say(f"  {o['video'][:34]:34} {int(o['at']) // 60}:{int(o['at']) % 60:02d} {o['label']:4} | sheet: {o['text'][:58]:58} | model: {act(o['given'])[:70]}")
    open(A.out + "/DESCRIBE_RESULTS.txt", "w", encoding="utf-8").write("\n".join(L)); print("\n".join(L))


if __name__ == "__main__":
    p = argparse.ArgumentParser(); p.add_argument("what", choices=["quick", "pictures", "fold", "final", "report"]); p.add_argument("videos"); p.add_argument("sheets"); p.add_argument("frames"); p.add_argument("out", nargs="?", default="")
    p.add_argument("--part", type=int, default=0); p.add_argument("--parts", type=int, default=1); p.add_argument("--epochs", type=int, default=3)
    p.add_argument("--max", type=int, default=0, help="only this many, for a quick check"); p.add_argument("--max_s", type=int, default=0); p.add_argument("--tiny", action="store_true"); A = p.parse_args()
    if A.out: os.makedirs(A.out, exist_ok=True)
    globals()[A.what](A)
