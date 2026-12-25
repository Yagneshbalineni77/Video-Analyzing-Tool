"""The automatic check of every result: what a person should look at before using the numbers. It only points at things, it changes nothing.

It runs every time a result is shown, so it follows every correction. The limits come from the 20 team videos (hidden-job test):
of the tool's ENVA steps of 10 s or longer 47% held two or more steps of the team's sheet, of its VA steps of 20 s or longer 59%.
"""
import re

import detail

LONG = {"VA": 20, "ENVA": 10, "NVA": 15}                 # seconds from which on a step often hides several actions
PACE = (1.9, 8.2)                                        # steps per minute in the team's own sheets, slowest and fastest video
AWAY = 20                                                # seconds
DONE = r"\bfinished\b|\bcarry(ing)?\b.*\baway\b"          # words of a step in which a finished piece leaves
SHOWN = 8


def spots(rows):
    return [[r["start"], r["end"]] for r in rows]


def look(rows, job, c):
    """[dict(kind, title, text, moments, more)], the most important first. c = the cycle (see detail.cycle)."""
    out, open_ = [], [r for r in rows if not r["checked"]]
    if not open_ and c["set"]:
        return out
    whole, by = rows[-1]["end"] - rows[0]["start"], {k: sum(r["end"] - r["start"] for r in rows if r["label"] == k) for k in LONG}

    def add(kind, title, text, some=()):
        some = sorted(sorted(some, key=lambda r: r["start"] - r["end"])[:SHOWN], key=lambda r: r["start"]) if some else []
        out.append(dict(kind=kind, title=title, text=text, moments=spots(some)))

    if not c["set"]:
        t = detail.times(rows, c)["cycle"]
        done = [r for r in rows if re.search(DONE, r["activity"].lower())]
        add("cycle", "Is this one piece?", f"The tool took the whole work as one piece, so the cycle time is {detail.mmss(t)}. If the video shows more pieces, play it and press \"Piece finished\" each time one is done."
            + (" These steps speak of a finished piece:" if done else ""), done)
    long = [r for r in open_ if r["end"] - r["start"] >= LONG[r["label"]]]
    if long:
        add("long", f"{len(long)} long step{'s' if len(long) > 1 else ''}", "About half of such long steps held two or more actions on the team's videos. Watch them and cut them where the action changes.", long)
    if job.get("only"):
        add("new", "A product the models never learned", "They learned from 20 videos of bed parts. Expect more mistakes in the categories here, so check every step.")
    if open_ and whole >= 15:
        k = max(by, key=by.get)
        if by[k] >= .95 * whole:
            add("one", f"Nearly everything is {k}", "That is unusual for a whole cycle. Look for moments of another kind.")
        elif not by["VA"]:
            add("one", "No value added work was found", "Either this job has none, such as cleaning or checking, or the tool missed it.")
    away = [r for r in open_ if r["label"] == "NVA" and r["end"] - r["start"] >= AWAY]
    if away:
        add("away", f"{sum(r['end'] - r['start'] for r in away):.0f} s away or waiting in one go", "If the worker is only outside the picture and still works on the piece, this is not NVA.", away)
    if open_ and not by["NVA"]:
        add("none", "No NVA was found", "That is possible when the worker never leaves, waits or searches: picking up parts and tools counts as ENVA. Watch once whether that is so here.")
    return out


def pace(rows):
    """How detailed the table is, as a sentence."""
    minutes = (rows[-1]["end"] - rows[0]["start"]) / 60
    n = len(rows) / minutes if minutes else 0
    return f"{len(rows)} step{'s' if len(rows) != 1 else ''}, {n:.1f} per minute. The team's own sheets have {PACE[0]} to {PACE[1]} per minute." if minutes >= .25 else ""
