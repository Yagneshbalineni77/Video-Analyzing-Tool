"""Areas of improvement: where the cycle loses time, what would help, and how much time that could save at most.

Times, counts, shares and savings are counted from the steps of the video. The suggestions are common industrial engineering ideas, many of them from the
team's own 20 sheets, chosen by the kind of loss and the kind of work. They are ideas to check on the floor, not facts about this video.

The ranking uses five broad areas, because those can be trusted: on the 20 hidden videos the biggest one was the same as in the sheet in 17 videos and
among the sheet's first two in 19. That holds for the time lost, so the list is in that order; the possible saving is less certain. What is inside an area (loading or picking up the gun, away or waiting) is less certain.
"""
import re
import statistics

import rules
from analyse import KIND, NAMES, PLAIN

ALL, OUTSIDE, MIDDLE = "all", "outside", "middle"        # how the possible saving is counted, see saving()
AREAS = {                                                # group: (area, kind of waste, how the saving is counted, idea, {process: a better fitting idea})
    "away": ("Trips away from the table", "Transport", ALL, "Put everything for one piece on a kit trolley beside the table before the cycle starts, so that nobody has to leave during the work.", {
        "Carpentry": "Put all rails, battens and panels for one piece on a trolley beside the bench before the cycle starts.",
        "Cladding": "Keep the next panels and the cut fabric on a kit trolley at the end of the table, so that nobody leaves in the middle of a job.",
        "Binding": "Lay out a counted set of strips and screws for one panel at the table before the cycle starts.",
        "Packing": "Put the next panels, foam and cut cardboard on a trolley beside the packing table. A helper fills it up outside the cycle."}),
    "wait": ("Waiting or standing idle", "Waiting", ALL, "Watch these moments and ask what the worker waits for. A part: keep the next one ready in front of the table. A second person: share the work so that both finish together.", {}),
    "search": ("Searching for parts or tools", "Motion", ALL, "Give every tool and part a fixed, marked place (5S), so that nothing has to be searched for.", {}),
    "talk": ("Talking or phone during the cycle", "Waiting", ALL, "Check whether the talk was about the job. If it was, a clear work instruction at the table saves the question.", {}),
    "redo": ("Rework", "Defects", ALL, "Find the cause first: rework costs the time twice.", {}),
    "hose": ("Untangling the hose", "Motion", ALL, "Bring the air hose down from above, on a spring balancer.", {}),
    "carry": ("Moving material to and from the table", "Transport", MIDDLE, "Raw parts on one side of the table, finished pieces on the other, both at table height. A roller table or trolley moves them without carrying.", {
        "Binding": "A rack with sorted strips at the end of the table, and a roller table or trolley for the panels, keep the way short.",
        "Packing": "A roller table or trolley at table height: panels slide in on one side, the packed box slides off on the other."}),
    "place": ("Positioning and aligning parts by hand", "Motion", MIDDLE, "Stops or a jig on the table bring every part into place with one movement.", {
        "Carpentry": "A stop block or a jig with the part positions brings every rail into place with one movement.",
        "Cladding": "A stop and marks on the table let the panel and the fabric fall into place.",
        "Binding": "A template on the panel shows where each strip goes, without measuring and aligning again.",
        "Packing": "A packing table in the size of the carton, with an end stop, lets the box be closed in one position."}),
    "flip": ("Turning and lifting the piece", "Motion", MIDDLE, "Finish all work on one side before the piece is turned. A tilting table or turning aid makes it one easy movement.", {}),
    "tool": ("Picking up, putting down and moving the tool", "Motion", MIDDLE, "Hang the tool on a balancer above the table: always in reach, never put down.", {"Packing": "Give tape and cutter a fixed place within reach, or on the belt of the packer."}),
    "load": ("Loading the gun", "Motion", MIDDLE, "Fill the gun before the cycle starts, and keep a second loaded gun or a larger magazine within reach.", {"Binding": "A magnetic bit holder and an open screw tray beside the hand save most of these stops."}),
    "stretch": ("Stretching and folding the fabric", "Motion", MIDDLE, "Clamps or a tension bar on the table edge hold the fabric, and cut-out corners fold in one movement.", {}),
    "measure": ("Measuring and marking", "Extra processing", OUTSIDE, "A template or fixed stops with the positions replace measuring on every piece.", {}),
    "record": ("Writing the job record", "Extra processing", OUTSIDE, "A tick sheet or scanner instead of writing by hand, done between two pieces.", {}),
    "tape": ("Finding and preparing the tape", "Motion", OUTSIDE, "A hand dispenser keeps the end of the tape ready and cuts it.", {}),
    "prepare": ("Preparing material during the cycle", "Waiting", OUTSIDE, "Cut, fold and count for several pieces ahead, before the cycle starts.", {"Packing": "Fold cartons and cut corner protectors for several boxes ahead, before the cycle starts."}),
    "check": ("Checking the work in between", "Extra processing", MIDDLE, "One check at the end with a simple gauge, instead of several in between.", {}),
}
BY_RULE = {"R18": "away", "R23": "away", "R19": "wait", "R20": "search", "R21": "talk", "R22": "redo", "R27": "hose", "R24": "carry", "R28": "carry", "R8": "place", "R17": "place", "R10": "flip", "R11": "tool", "R16": "tool",
           "R12": "load", "R9": "stretch", "R13": "measure", "R25": "record", "R26": "tape", "R15": "prepare", "R14": "check"}
BY_NAME = {**{NAMES[k]: g for k, g in BY_RULE.items()}, KIND["R23|NVA"]: "away", KIND["R8|ENVA"]: "place", KIND["R11|ENVA"]: "tool", "Worker away from the station": "away", PLAIN["NVA"]: "away", "Preparing material": "prepare"}
MAIN = {                                                 # the broad areas: (name, how the saving is counted, what is inside)
    "A": ("Away from the table or waiting", ALL, ("away", "wait", "search", "talk", "redo", "hose")),
    "B": ("Moving, positioning and checking the parts", MIDDLE, ("place", "carry", "flip", "check")),
    "C": ("Stretching and folding the fabric", MIDDLE, ("stretch",)),
    "D": ("Handling and loading the tool", MIDDLE, ("tool", "load")),
    "E": ("Work that also fits outside the cycle", OUTSIDE, ("prepare", "record", "measure", "tape")),
}
INSIDE = {g: m for m, (_, _, some) in MAIN.items() for g in some}
UNSURE = .6                                              # below this the words of the step decide the area
LOSS = {"NVA": {"away", "wait", "search", "talk", "redo", "hose", "record", "tape"}, "ENVA": set(AREAS) - {"away", "wait", "search", "talk", "redo"}}
PARTS = {"strips": r"\b(strip|batten)s?\b", "rails": r"\brails?\b", "panels": r"\b(panel|board|plywood|mdf)s?\b", "fabric": r"\b(fabric|cloth)\b", "foam": r"\bfoam\b", "cardboard": r"\b(cardboard|carton|flap)s?\b", "screws": r"\bscrews?\b", "staples": r"\bstaples?\b"}


def kind(row):
    """The general name of the activity: its own if the picture model wrote the text, else the text without the part ("...: side rail")."""
    return row.get("kind") or row["activity"].split(": ")[0]


def group(row):
    """The kind of loss. The timing model decides; the words of the step do where it is unsure, where a person checked the step, and inside the same broad area. None for value added work."""
    label = row["label"]
    if label == "VA":
        return None
    name = BY_NAME.get(kind(row))
    said = None if row["activity"] in BY_NAME else BY_RULE.get(rules.rule(row["activity"]))
    name, said = (g if g in LOSS[label] else None for g in (name, said))
    if label == "NVA":
        return said or name or "away"
    if said and (not name or row["checked"] or row["sure"] < UNSURE or INSIDE[said] == INSIDE[name]):
        return said
    return name

def moments(rows):
    """Steps that touch each other count as one moment."""
    out = []
    for r in rows:
        if out and abs(out[-1][1] - r["start"]) < .05:
            out[-1][1] = r["end"]
        else:
            out.append([r["start"], r["end"]])
    return out


def saving(how, times):
    """At most how many seconds could go. ALL: the loss disappears. OUTSIDE: it is done before or after the cycle.
    MIDDLE: no time is longer than the middle one of this video (needs 4 or more, else no number)."""
    if how != MIDDLE:
        return sum(times)
    middle = statistics.median(times)
    return sum(max(0, t - middle) for t in times) if len(times) >= 4 else 0


def find(rows, process, other=False):
    """The areas of improvement in these steps (the steps of one cycle), most time lost first. other = a product the models never learned: no ideas about strips and rails."""
    whole, found, out = sum(r["end"] - r["start"] for r in rows), {}, []
    for r in rows:
        if g := group(r):
            found.setdefault("A" if r["label"] == "NVA" else INSIDE[g], []).append((g, r))
    for m, some in found.items():
        name, how, _ = MAIN[m]
        when = moments([r for _, r in some])
        times = [b - a for a, b in when]
        total = sum(times)
        if total < max(4, .02 * whole):
            continue
        parts = []
        for g in dict.fromkeys(g for g, _ in some):
            mine = [r for k, r in some if k == g]
            s, (title, waste, _, idea, special) = sum(r["end"] - r["start"] for r in mine), AREAS[g]
            about = {k: sum(r["end"] - r["start"] for r in mine if re.search(p, r["activity"].lower())) for k, p in PARTS.items()} if g in ("away", "carry") else {}
            what = max(about, key=about.get) if about and max(about.values()) >= .3 * s else ""
            parts.append(dict(title=title, waste=waste, what=what, count=len(moments(mine)), seconds=round(s, 1), idea=idea if other and re.search(r"\b(strip|rail|batten|panel)", special.get(process, "")) else special.get(process, idea)))
        parts.sort(key=lambda x: -x["seconds"])
        parts = [x for i, x in enumerate(parts) if not i or x["seconds"] >= max(3, .15 * total)][:3]
        shown = sorted(sorted(when, key=lambda x: x[0] - x[1])[:6])
        out.append(dict(label="NVA" if m == "A" else "ENVA", title=name, count=len(when), seconds=round(total, 1), share=round(total / whole, 3), average=round(total / len(when), 1), middle=round(statistics.median(times), 1),
                        longest=max(when, key=lambda x: x[1] - x[0]), moments=shown, more=len(when) - len(shown), parts=parts, save=round(saving(how, times), 1), how=how))
    return sorted(out, key=lambda a: -a["seconds"])


def sentence(a):
    """The facts of one area as text."""
    from detail import mmss
    b, e = a["longest"]
    one = a["count"] == 1
    return (f"{a['count']} time{'' if one else 's'}, {int(a['seconds'] + .5)} s in all ({a['share']:.0%} of the cycle)" + ("" if one else f", {a['average']:.0f} s on average. The longest: {mmss(b)}-{mmss(e)} ({e - b:.0f} s)") + "."
            + (" Of this: " + ", ".join(f"{x['title'][0].lower() + x['title'][1:]} {int(x['seconds'] + .5)} s" + (f" (mostly {x['what']})" if x["what"] else "") for x in a["parts"]) + "." if len(a["parts"]) > 1 or a["parts"][0]["what"] else ""))


def reason(a):
    """How the possible saving was counted."""
    return {ALL: "if it does not happen any more", OUTSIDE: "if it is done before or after the cycle",
            MIDDLE: f"if none of them takes longer than the middle one ({a['middle']:.1f} s)"}[a["how"]] if a["save"] >= 1 else "too few or too equal times to count a saving"
