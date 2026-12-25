"""One video -> activity rows (start, end, VA / ENVA / NVA, activity, how sure).

Started by app.py as its own process:  python analyse.py <job folder>
Reads job.json and the video in that folder, prints progress as JSON lines, writes result.json.
"""
import functools
import glob
import json
import os
import re
import subprocess
import sys
import time
import zipfile

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", ".."))
sys.path[:0] = [HERE, os.path.join(ROOT, "kaggle")]
import rules  # noqa: E402
import tools  # noqa: E402

LABELS = ["VA", "ENVA", "NVA"]
NAMES = {
    "R1": "Stapling", "R2": "Nailing / pinning", "R3": "Driving screws / drilling", "R4": "Cutting or trimming the product",
    "R5": "Wrapping the product in foam", "R6": "Taping", "R7": "Putting the product into the carton and closing it",
    "R8": "Placing and aligning parts", "R9": "Stretching or folding fabric", "R10": "Lifting or turning the job",
    "R11": "Picking up, putting down or changing a tool", "R12": "Loading the gun", "R13": "Measuring and marking",
    "R14": "Checking the work", "R15": "Preparing packing material", "R16": "Moving around the own table",
    "R17": "Tapping parts into place", "R18": "Walking to fetch material or tools", "R19": "Waiting or idle",
    "R20": "Searching for parts or tools", "R21": "Talking / phone", "R22": "Rework", "R23": "Away from the station",
    "R24": "Carrying the finished item away", "R25": "Writing the job record", "R26": "Preparing the tape roll",
    "R27": "Untangling the gun hose", "R28": rules.BRING,
}
PLAIN = {"VA": "Working on the product", "ENVA": "Handling / preparing", "NVA": "Away, waiting or idle"}
# What each process fastens with. True for all 17 cladding, carpentry and binding sheets of the team; packing has no such tool.
TOOL = {"Cladding": "Stapling with the staple gun", "Carpentry": "Nailing with the pneumatic nail gun", "Binding": "Screwing with the drill"}
# Actions the model cannot tell apart reliably share one name.
KIND = {
    **dict.fromkeys(("R1|VA", "R2|VA", "R3|VA"), "Fastening (staple, nail or screw)"),
    **dict.fromkeys(("R8|ENVA", "R10|ENVA"), "Lifting, positioning and aligning parts"),
    **dict.fromkeys(("R1|ENVA", "R2|ENVA", "R3|ENVA", "R11|ENVA", "R16|ENVA"), "Handling the tool or moving along the table"),
    **dict.fromkeys(("R18|NVA", "R19|NVA", "R20|NVA", "R21|NVA", "R23|NVA"), "Away from the station, fetching or waiting"),
    "R9|VA": "Folding packing material around the product",
}
# Actions seen for 10 s or more in the team's sheets of each process. Others are not offered (no taping in carpentry).
SEEN = {
    "Binding": "R3|VA R8|ENVA R12|ENVA R23|NVA R10|ENVA R13|ENVA R11|ENVA R18|NVA R15|ENVA R24|NVA",
    "Carpentry": "R2|VA R8|ENVA R23|NVA R14|ENVA R19|NVA R10|ENVA R11|ENVA R15|ENVA R18|NVA R17|ENVA R4|VA R24|ENVA R24|NVA R16|ENVA",
    "Cladding": "R1|VA R9|ENVA R8|ENVA R23|NVA R10|ENVA R14|ENVA R12|ENVA R11|ENVA R1|ENVA R16|ENVA R19|NVA R25|ENVA R4|VA R21|NVA R18|NVA R27|NVA R15|ENVA R24|ENVA",
    "Packing": "R6|VA R7|VA R19|NVA R15|ENVA R8|ENVA R5|VA R14|ENVA R9|VA R10|ENVA R23|NVA R18|NVA R24|NVA R24|ENVA R6|ENVA R9|ENVA R26|NVA R26|ENVA R7|ENVA",
}
FASTEN = KIND["R1|VA"]
NEAR = {rules.BRING, KIND["R8|ENVA"]}      # bringing a part and placing it: one runs into the other
SHORTEST = 2          # half seconds: anything shorter than 1 second joins its neighbour
SHORT_NAME = 4        # a different name with the same label must last 2 seconds
EMPTY = 6             # half seconds: nobody in the picture for 3 seconds or longer counts as NVA (only if the model file says so)
SURE = .5             # a step that is less sure than this is marked, so that a person looks at it
PATIENCE = 600        # seconds to wait for memory before the picture model is left out


def used_in_training(name):
    """True if the team's sheets hold one with the name of this video: the full model learned from all of them."""
    def key(x):
        return "".join(c for c in os.path.splitext(os.path.basename(x))[0].lower() if c.isalnum())
    return key(name) in {key(x) for x in glob.glob(os.path.join(ROOT, "data", "sheets", "**", "*.xlsx"), recursive=True)}


def model_file():
    """The trained weights: the real ones if they are there, otherwise the test model."""
    for name in ("final_model.pt", "test_model.pt"):
        p = os.path.join(ROOT, "models", name)
        if os.path.exists(p):
            return p
    return None


def answers(features, m):
    """Share of certainty per action class, one row per half second (average of all trained copies)."""
    import torch
    from train_actions import ABS, DEEP, Net, answer
    v = dict(features)
    for u in DEEP:
        if u in v:
            v[u] = v[u] / (np.linalg.norm(v[u], axis=1, keepdims=True) + 1e-6)
    v["mot"] = np.log1p(np.abs(v["mot"]))
    if "pers" in v:
        v["pers"] = v["pers"] / (np.linalg.norm(v["pers"], axis=1, keepdims=True) + 1e-6) * 27.7
    parts = []
    for u in m["use"]:                                   # exactly as in train_actions.prepare
        z = v[u].astype(np.float32)
        if u in ABS:
            mean, sd = (s.numpy() for s in m["stats"][u])
            parts.append((z - mean) / sd)
        else:
            parts.append((z - z.mean(0)) / (z.std(0) + 1e-6))
    x = torch.from_numpy(np.hstack(parts).clip(-8, 8).astype(np.float32).T[None])
    nets = []
    for s in m["states"]:
        net = Net(m["inputs"], len(m["classes"]), m["tok"])
        net.load_state_dict(s)
        nets.append(net.eval())
    return answer(nets, [x])


def labels3(P, classes):
    """Share of certainty per category, from the share per action."""
    return np.stack([P[:, [i for i, c in enumerate(classes) if c.endswith("|" + l)]].sum(1) for l in LABELS], 1)


def heat(P, T):
    """Honest certainty: the raw answers are too sure of themselves. These two are the same as in kaggle\\train_actions.py, but do not load torch."""
    q = np.exp(np.log(P + 1e-6) / T)
    return q / q.sum(1, keepdims=True)


def names(A, classes, y, process):
    """The most likely activity name per half second, among those that fit the label y and the process."""
    seen = set(rules.classes(SEEN[process].split())) if process in SEEN else set(classes)
    text = [KIND.get(c) or NAMES.get(c.split("|")[0], PLAIN[c.split("|")[1]]) for c in classes]
    out = np.array([PLAIN[LABELS[k]] for k in y], object)
    for k, label in enumerate(LABELS):
        ok = [i for i, c in enumerate(classes) if c.endswith("|" + label) and c in seen]
        if not ok or not (y == k).any():
            continue
        kinds = sorted({text[i] for i in ok})
        share = np.stack([A[:, [i for i in ok if text[i] == t]].sum(1) for t in kinds], 1)
        out[y == k] = np.array(kinds, object)[share.argmax(1)][y == k]
    if process != "Packing":
        out[out == NAMES["R15"]] = "Preparing material"
    if process in TOOL:
        out[out == FASTEN] = TOOL[process]
    return out


@functools.lru_cache(maxsize=8192)
def kind_of(text, label, process):
    """The general name for an activity somebody typed, found with the rulebook's words. The totals are grouped by it."""
    from make_rulebook import RULES
    rule = next((u[0] for u in RULES if re.search(u[3], text.lower())), None)
    kind = KIND.get(f"{rule}|{label}") or NAMES.get(rule, PLAIN[label])
    if process != "Packing" and kind == NAMES["R15"]:
        return "Preparing material"
    return TOOL.get(process, FASTEN) if kind == FASTEN else kind


def differs(r, process):
    """Do the picture model's words speak of another action than the timing model found?"""
    said = {r.get("kind") or r["activity"], kind_of(r["activity"], r["label"], process)}
    return bool(r.get("kind")) and r["activity"] != r["kind"] and len(said) > 1 and said != NEAR


def doubtful(r, process):
    """Should a person look at this step? On the 20 hidden videos this marks 38% of the time. Category and action were both right in 19% of it and in 76% of the rest;
    with only the marked steps corrected, the category goes from 70% to 88% right, category and action together from 54% to 85%."""
    return not r["checked"] and (r["sure"] < SURE or differs(r, process) or tools.doubt(r, process))


def rows(P, classes, temperature, length, A=None, actions=None, process="", people=None, empty=0, fixed=None):
    """Half-second answers -> table rows. The label is decided first, then the name of the activity.
    fixed = categories (0, 1, 2) that the picture model has decided per half second, -1 where it has not.
    people = is anyone in the picture; empty = how often "nobody there" is really NVA (0 switches that rule off)."""
    L = heat(labels3(P, classes), temperature)
    away = np.zeros(len(L), bool)
    if empty and people is not None:
        i = 0
        while i < len(L):
            j = i
            while j < len(L) and people[j] == people[i]:
                j += 1
            away[i:j] = not people[i] and j - i >= EMPTY
            i = j
        L[away] = np.maximum(L[away], [0, 0, empty])
        L[away, :2] *= ((1 - L[away, 2]) / (L[away, :2].sum(1) + 1e-9)).clip(max=1)[:, None]
    y = L.argmax(1)
    if fixed is not None:
        y = np.where(fixed >= 0, fixed, y)
    if A is None and len(classes) > 3:
        A, actions = P, classes
    text = names(A, actions, y, process) if A is not None else np.array([PLAIN[LABELS[k]] for k in y], object)
    text[away & (y == 2)] = "Worker away from the station"
    runs = []                                            # [first, last + 1, (label, activity)]
    for i, what in enumerate(zip(y.tolist(), text)):
        if runs and runs[-1][2] == what:
            runs[-1][1] = i + 1
        else:
            runs.append([i, i + 1, what])
    while len(runs) > 1:                                 # shortest flicker first, into a neighbour with the same label if there is one, else the longer one
        near = lambda q: [n for n in (q - 1, q + 1) if 0 <= n < len(runs)]
        same = lambda q: any(runs[n][2][0] == runs[q][2][0] for n in near(q))
        short = [q for q in range(len(runs)) if runs[q][1] - runs[q][0] < (SHORT_NAME if same(q) else SHORTEST)]
        if not short:
            break
        k = min(short, key=lambda q: runs[q][1] - runs[q][0])
        side = near(k)
        to = max(side, key=lambda q: (runs[q][2][0] == runs[k][2][0], runs[q][1] - runs[q][0]))
        runs[to][0], runs[to][1] = min(runs[to][0], runs[k][0]), max(runs[to][1], runs[k][1])
        del runs[k]
        joined = [runs[0]]
        for r in runs[1:]:
            if r[2] == joined[-1][2]:
                joined[-1][1] = r[1]
            else:
                joined.append(r)
        runs = joined
    out = []
    for i, (a, b, (k, activity)) in enumerate(runs):
        end = length if i == len(runs) - 1 else b * .5
        out.append(dict(start=round(a * .5, 1), end=round(max(end, a * .5 + .1), 1), label=LABELS[k], activity=activity, sure=round(float(L[a:b, k].mean()), 3), checked=False))
    return out


def version(turn):
    """Kept numbers are only good for the same turn of the picture and the same feature code."""
    return f"{turn}|{os.path.getmtime(os.path.join(HERE, 'features.py'))}"


def keep(folder, f, length, turn):
    """Write the numbers about the video into the job folder, so that analysing it again skips the slow first part."""
    new = os.path.join(folder, "features_new.npz")
    np.savez(new, length=length, version=version(turn), **{"f_" + k: v for k, v in f.items()})
    os.replace(new, os.path.join(folder, "features.npz"))


def kept(folder, use, turn):
    """(features, length) from the job folder, or None if they are missing, incomplete or out of date."""
    try:
        with np.load(os.path.join(folder, "features.npz")) as z:
            if str(z["version"]) == version(turn) and all("f_" + u in z.files for u in use):
                return {k[2:]: z[k] for k in z.files if k.startswith("f_")}, float(z["length"])
    except (OSError, ValueError, KeyError, EOFError, zipfile.BadZipFile):
        pass
    return None


def watch(folder, part, say):
    """The part that needs torch: the numbers about the video, then how likely every action is in every half second.
    It runs as a process of its own, so that all its memory is free again when the picture model needs it."""
    import torch
    import features
    torch.set_num_threads(max(1, (os.cpu_count() or 4) // 2))
    turn = json.load(open(os.path.join(folder, "job.json"), encoding="utf-8")).get("turn", "")
    m = torch.load(model_file(), map_location="cpu", weights_only=True)
    if m["tok"]:
        raise NotImplementedError("This model needs the video-attention step, which the laptop program does not have yet.")
    extra, empty = m.get("actions"), m.get("empty", 0)          # add-ons: activity names, and the "nobody there" rule
    use = list(dict.fromkeys(m["use"] + (extra["use"] if extra else []) + (["box"] if empty else [])))
    if not kept(folder, use, turn):
        say(share=.02, step="Loading the models")
        keep(folder, *features.read(next(iter(glob.glob(os.path.join(folder, "video.*")))), use, turn, lambda s: say(share=(.05 + .87 * s) * part, step="Watching and listening to the video")), turn)
    f, length = kept(folder, use, turn)
    say(share=.94 * part, step="Deciding VA / ENVA / NVA")
    facts = dict(classes=m["classes"], temperature=float(m["temperature"]), score=float(m["hidden_score"]), empty=float(empty), length=length, actions=extra["classes"] if extra else None)
    np.savez(os.path.join(folder, "answers.npz"), facts=json.dumps(facts), P=answers(f, m), **({"A": answers(f, extra)} if extra else {}), **({"box": f["box"]} if "box" in f else {}))


def wait_for_memory(need, left, say, patience=PATIENCE, pause=3):
    """Waits until Windows has "need" GB to give and tells the person at the screen what helps. Returns (GB left, seconds waited)."""
    start = time.time()
    while (now := left()) < need and time.time() - start < patience:
        say(step=f"Waiting for memory, {now:.1f} of {need} GB are free. Please close some browser tabs or programs")
        time.sleep(pause)
    return now, time.time() - start


def main(folder, only_watch=False):
    import describe
    say = lambda **k: print(json.dumps(k), flush=True)
    if not model_file():
        raise FileNotFoundError("No trained model yet. Put final_model.pt into the models folder.")
    words = describe.info()                              # the picture model that writes the activities, if it is installed
    part, t0 = .55 if words else 1, time.time()          # it takes about as long as everything before it
    if only_watch:
        return watch(folder, part, say)
    code = subprocess.run([sys.executable, "-u", os.path.abspath(__file__), folder, "watch"], stdout=sys.stdout, stderr=sys.stderr, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).returncode
    if code:
        sys.exit(code)                                   # it has already said what went wrong
    job, found = json.load(open(os.path.join(folder, "job.json"), encoding="utf-8")), os.path.join(folder, "answers.npz")
    with np.load(found) as z:
        m, P, A, box = json.loads(str(z["facts"])), z["P"], z["A"] if "A" in z.files else None, z["box"] if "box" in z.files else None
    os.remove(found)
    m["classes"], m["actions"] = rules.classes(m["classes"]), m["actions"] and rules.classes(m["actions"])
    people = None if box is None else box[:, 20] > 0
    table = lambda fixed=None: rules.back(rows(P, m["classes"], m["temperature"], m["length"], A, m["actions"], job["process"], people, m["empty"], fixed), people)
    r, why = table(), ""
    if words and box is not None:
        left, waited = wait_for_memory(describe.MEMORY, describe.memory, lambda step: say(share=.95 * part, step=step))
        t0 += waited                                     # the page works out from this how long the next video will take
        if left < describe.MEMORY:
            why = f"The steps have general names only: Windows had only {left:.1f} GB of memory left to give and the detailed names need {describe.MEMORY} GB. Close some programs or browser tabs, then press \"Add the detailed names\"."
        else:
            try:
                say(share=.95 * part, step="Loading the picture model")
                d = describe.Describer(next(iter(glob.glob(os.path.join(folder, "video.*")))), job.get("turn", ""), job["process"], box)
                r = describe.improve(d, r, heat(labels3(P, m["classes"]), m["temperature"]).max(1), table, lambda s: say(share=part + (.98 - part) * s, step="Describing every step"))
            except Exception as e:                       # the table without the detailed names is still a full result
                import traceback
                traceback.print_exc()
                r, why = table(), f"The steps have general names only: the picture model stopped ({type(e).__name__})."
    done, file = bool(words) and box is not None and not why, os.path.basename(model_file())
    info = dict(file=file, score=round(words["score"] if done and job["process"] != "Other" else m["score"], 1), words=done, why=why, test=file != "final_model.pt", actions=bool(m["actions"]) or len(m["classes"]) > 3,
                seen=file == "final_model.pt" and used_in_training(job["name"]))
    with open(os.path.join(folder, "result.json"), "w", encoding="utf-8") as o:
        json.dump(dict(rows=rules.settle(r, job["process"], job.get("only")), length=round(m["length"], 1), seconds=round(time.time() - t0, 1), model=info), o)
    say(share=1, step="Done")

if __name__ == "__main__":
    try:
        main(sys.argv[1], sys.argv[2:] == ["watch"])
    except Exception as e:                               # the last line tells app.py what to show the user
        import traceback
        traceback.print_exc()
        print(json.dumps(dict(error=str(e) or type(e).__name__)), flush=True)
        sys.exit(1)
