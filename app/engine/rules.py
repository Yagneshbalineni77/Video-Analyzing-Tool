"""What counts as VA, ENVA and NVA: the engineer's decisions, applied to every video.

The models learned the categories from the team's older sheets. The engineer's decisions (page "Rules" of the website, kept in
rules\\engineer_rules.json) come on top. So a decision works at once and without a new training, also for videos that are already analysed:
1. An activity that the engineer put into another category gets that category (classes for the timing model, settle for the words).
2. Moving material or the gun is ENVA. When the worker was out of the picture, comes back and goes on working, he brings the part (back).
Steps that a person has checked are never touched.
"""
import json
import os

import tools
from describe_train import rule
from make_rulebook import RULES

FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "rules", "engineer_rules.json")
DRAFT = {r[0]: r[1] for r in RULES}                      # "ASK" = the sheets do not agree, only the engineer can say it
MOVE = {"R24", "R28"}                                    # moving the finished item, moving parts or the gun
BRING = "Bringing material to the table"
BACK = (2, 2, 30)                                        # half seconds: nobody there for at least 1 s, then back for at least 1 s and at most 15 s
# Looked at one by one on the 20 team videos: 23 such moments. 14 times he had a part in his hands or was already working, 2 times he came back
# with empty hands, 7 times a panel or the edge of the picture hid him. The old sheets do not call it NVA in 63% of that time.
BACK_SURE = .8


def decisions():
    """What the engineer has decided so far: {"rules": {"R24": "ENVA"}, "questions": {"Q1": "..."}}"""
    if not os.path.exists(FILE):
        return dict(rules={}, questions={})
    with open(FILE, encoding="utf-8") as f:
        return json.load(f)


def changed(said=None):
    """The decisions that differ from the draft. Agreeing with the draft changes nothing: that is what the models have learned."""
    said = said or decisions()
    return {**{k: v for k, v in said["rules"].items() if v != DRAFT[k]}, "R28": said["rules"].get("R28", DRAFT["R28"])}


def decided(name, said):
    """The class of the timing model with the decided category: "R24|NVA" -> "R24|ENVA"."""
    k, label = name.split("|")
    return f"{k}|{said[k]}" if k in said and (label == DRAFT[k] or DRAFT[k] == "ASK" and label != "VA") else name


def classes(names):
    said = changed()
    return [decided(n, said) for n in names]


def back(rows, people):
    """Cuts every stretch of NVA at the moment the worker is back in the picture, if he then goes on working. people = is anyone there, per half second."""
    label = changed()["R28"]
    if people is None or label == "NVA":
        return rows
    out, i = [], 0
    while i < len(rows):
        j = i
        while j < len(rows) and rows[j]["label"] == "NVA":
            j += 1
        if j == i:
            out.append(rows[i])
            i += 1
            continue
        a, b = int(round(rows[i]["start"] * 2)), min(int(round(rows[j - 1]["end"] * 2)), len(people))
        t = b
        while t > a and (people[t - 1] or t - 2 >= a and people[t - 2]):         # one half second without him in between does not count
            t -= 1
        gone = t
        while gone > a and not people[gone - 1]:
            gone -= 1
        if t - gone >= BACK[0] and BACK[1] <= b - t <= BACK[2]:
            for r in rows[i:j]:
                if r["start"] < t / 2:
                    out.append({**r, "end": min(r["end"], t / 2)})
            last = rows[j - 1]
            out.append({**last, "start": t / 2, "label": label, "activity": BRING, "sure": BACK_SURE, "rule": "R28", "raw": ["NVA", last["activity"]]})
        else:
            out += rows[i:j]
        i = j
    return out


OLD = {"Screwing the binding strip onto the panel": "Screwing with the drill"}                                     # an earlier general name


def settle(rows, process, parts=None):
    """The category of every step that nobody has checked, by the words of the step and the decisions. Can be done again after every change of the rules.
    parts = the parts of a product that the models have not learned (see products.py)."""
    from analyse import NAMES, kind_of
    said, general = changed(), {v: k for k, v in NAMES.items()}
    for r in rows:
        for k in ("kind", "activity") if not r["checked"] else ("kind",):
            if r.get(k) in OLD:
                r[k] = OLD[r[k]]
        if "raw" in r:
            r["raw"][1] = OLD.get(r["raw"][1], r["raw"][1])
    for r in tools.correct(rows, process, parts):
        if r["checked"]:
            continue
        if "raw" in r:                                   # back to what the models said, then decide again
            r["label"], kind = r.pop("raw")
            r.update(kind=kind) if kind else r.pop("kind", None)
        own = "kind" not in r or r["activity"] == r["kind"]                      # only a general name, no words of its own
        k = r.get("rule") or (general.get(r["activity"]) if own else rule(r["activity"]))
        if k not in said or said[k] == r["label"]:
            continue
        if r["label"] == "NVA" if k in MOVE else r["label"] == DRAFT[k] or DRAFT[k] == "ASK" and r["label"] != "VA":
            r["raw"], r["label"], r["kind"] = [r["label"], r.get("kind")], said[k], kind_of(NAMES[k], said[k], process)
    return rows
