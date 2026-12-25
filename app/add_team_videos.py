"""Puts the 20 team videos on the page "Check with the engineer", with the answers the tool gave when it had never seen them.

Run:  .venv\\Scripts\\python.exe app\\add_team_videos.py          (add "again" to renew the answers of videos in which nobody has checked a step)

The answers come from the hidden-job tests on Kaggle (results\\kaggle_22dec and results\\describe_23dec) and go through the website's own code.
So an engineer who checks them measures how good the tool is on a new video. A video that is already there is left alone, with its corrections.
"""
import collections
import glob
import hashlib
import json
import os
import shutil
import sys
import time

import av
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, ".."))
sys.path[:0] = [os.path.join(HERE, "engine"), os.path.join(ROOT, "kaggle")]
import analyse  # noqa: E402
import describe  # noqa: E402
import describe_train  # noqa: E402
import rules  # noqa: E402

TEMPERATURE = 2.2                                        # as in models\final_model.pt
TURN = {}                                                # sideways videos, for example {"name of the video": "left"}
NOTE = "The tool had never seen this video when it gave these answers, so this is how good it is on a new one."


class Told:
    """The picture model's answers from the hidden-job test, instead of running it again."""
    def __init__(self, answers):
        self.answers, self.process, self.at = answers, answers[0]["process"], np.array([a["at"] for a in answers])

    def ask_all(self, asks):
        for _, _, centre, label in asks:
            a = self.answers[int(np.abs(self.at - centre).argmin())]
            yield describe.understand(a["free"]) if not label else (label, describe.understand(a["given" if label == a["label"] else "free"])[1])


def hidden_rows(P, classes, told, length, people=None):
    """The same steps as in analyse.main, with the answers of the hidden-job tests."""
    classes = rules.classes(classes)
    again = lambda fixed=None: rules.back(analyse.rows(P, classes, TEMPERATURE, length, process=told.process, fixed=fixed), people)
    return rules.settle(describe.improve(told, again(), analyse.heat(analyse.labels3(P, classes), TEMPERATURE).max(1), again), told.process)


def main(jobs, renew=False):
    feat = os.path.join(ROOT, "features", "kaggle_22dec", "feat")
    z = np.load(os.path.join(ROOT, "results", "kaggle_22dec", "hidden_4_+_actions.npz"))
    classes, answers = [str(c) for c in z["classes"]], collections.defaultdict(list)
    for k in range(describe_train.FOLDS):
        for a in json.load(open(os.path.join(ROOT, "results", "describe_23dec", f"hidden_{k}.json"), encoding="utf-8")):
            answers[a["video"]].append(a)
    files = {os.path.splitext(os.path.basename(f))[0]: f for f in glob.glob(os.path.join(ROOT, "data", "videos", "**", "*.mp4"), recursive=True)}
    line, by = [], collections.defaultdict(list)
    for v in sorted(answers, key=lambda v: len(z["P_" + v])):
        by[answers[v][0]["process"]].append(v)
    while any(by.values()):                              # short ones first, every kind of work in turn
        line += [by[p].pop(0) for p in ("Carpentry", "Binding", "Packing", "Cladding") if by[p]]
    start, new, steps, kept = time.time(), 0, 0, 0
    for n, v in enumerate(line):
        i = hashlib.md5(("team|" + v).encode()).hexdigest()[:12]
        d = os.path.join(jobs, i)
        there = os.path.exists(os.path.join(d, "job.json"))
        if there and (not renew or any(r["checked"] for r in json.load(open(os.path.join(d, "result.json"), encoding="utf-8"))["rows"])):
            kept += 1
            continue
        if not there:
            shutil.rmtree(d, ignore_errors=True)         # left over from a run that was stopped half way
            os.makedirs(d)
        with av.open(files[v]) as c:
            s = c.streams.video[0]
            length = round(float(s.duration * s.time_base), 1)
        rows = hidden_rows(z["P_" + v], classes, Told(answers[v]), length, np.load(os.path.join(feat, v + ".vis.npz"))["box"][:, 20] > 0)
        try:
            if not there:
                os.link(files[v], os.path.join(d, "video.mp4"))              # the same file under a second name: takes no space
        except OSError:
            shutil.copyfile(files[v], os.path.join(d, "video.mp4"))
        result = dict(rows=rows, length=length, seconds=0, model=dict(file="hidden-job test", score=70.4, words=True, why=NOTE, test=False, actions=True, seen=False))
        for name in ("result.json", "first_result.json"):
            json.dump(result, open(os.path.join(d, name), "w", encoding="utf-8"), ensure_ascii=False)
        if not there:
            json.dump(dict(id=i, name=v + ".mp4", process=answers[v][0]["process"], turn=TURN.get(v, ""), team=True, state="done", share=1, step="Done", error="", added=start + n / 100),
                      open(os.path.join(d, "job.json"), "w", encoding="utf-8"), ensure_ascii=False)
        new, steps = new + 1, steps + len(rows)
    print(f"{new} team videos written with {steps} steps, {kept} left as they are")


if __name__ == "__main__":
    main(os.path.join(HERE, "jobs"), sys.argv[1:] == ["again"])
