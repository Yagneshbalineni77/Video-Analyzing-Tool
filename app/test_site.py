"""Checks the website's own logic without a video model: joining rows, the queue's safety checks, corrections and the Excel.

Run:  .venv\\Scripts\\python.exe app\\test_site.py      (uses a temporary folder, never the real jobs)
"""
import io
import json
import os
import sys
import tempfile
import threading

import cv2
import numpy as np
import openpyxl

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.join(HERE, "engine"), os.path.join(HERE, "..", "kaggle")]
import analyse  # noqa: E402
import app as site  # noqa: E402
import areas  # noqa: E402
import describe  # noqa: E402
import detail  # noqa: E402
import plan  # noqa: E402
import products  # noqa: E402
import rules  # noqa: E402
import selfcheck  # noqa: E402
import tally  # noqa: E402
import tools  # noqa: E402

THREE = ["x|VA", "x|ENVA", "x|NVA"]


def sure(classes, *which):
    p = np.full((len(which), len(classes)), .02)
    p[range(len(which)), which] = 1 - .02 * (len(classes) - 1)
    return p


def test_rows():
    r = analyse.rows(sure(THREE, 0, 0, 0, 0, 1, 0, 0, 2, 2, 2), THREE, 1.0, 5.3)          # one half-second flicker of ENVA
    assert [(x["start"], x["end"], x["label"]) for x in r] == [(0, 3.5, "VA"), (3.5, 5.3, "NVA")], r
    acts = ["R1|VA", "R6|VA", "R8|ENVA", "R19|NVA"]
    said = lambda *a, **k: [x["activity"] for x in analyse.rows(*a, **k)]
    p = sure(acts, 0, 0, 2, 2, 3, 3)
    assert said(p, acts, 2.0, 3.0, process="Cladding") == ["Stapling with the staple gun", "Lifting, positioning and aligning parts", "Away from the station, fetching or waiting"]
    assert said(p, acts, 2.0, 3.0, process="Other")[0] == "Fastening (staple, nail or screw)"
    three = sure(THREE, 0, 0, 1, 1, 2, 2)                                                 # names from the add-on never change the label
    r = analyse.rows(three, THREE, 1.0, 3.0, sure(acts, 1, 1, 3, 3, 0, 0), acts, "Packing")
    assert [(x["label"], x["activity"]) for x in r] == [("VA", "Taping"), ("ENVA", "Lifting, positioning and aligning parts"), ("NVA", "Away from the station, fetching or waiting")], r
    q = sure(acts, *[0] * 6, 1, 1, *[0] * 6, 1, 1, 1, 1)                                   # 1 s of taping inside stapling is noise, 2 s is a row
    assert [(x["start"], x["end"]) for x in analyse.rows(q, acts, 1.0, 9.0, process="Other")] == [(0, 7), (7, 9)]
    import train_actions as T                                                             # the two small functions copied from the training code must stay the same
    assert np.allclose(analyse.labels3(q, acts), T.labels3(q, acts)) and np.allclose(analyse.heat(q, 2.2), T.heat(q, 2.2)) and 0 < describe.memory() < 2000
    told, left = [], iter([1.0, 2.0, 4.0])                                                # waits, says why, and goes on as soon as there is enough memory
    assert analyse.wait_for_memory(3.3, lambda: next(left), lambda step: told.append(step), pause=0)[0] == 4.0 and len(told) == 2 and "1.0 of 3.3 GB" in told[0]
    assert analyse.wait_for_memory(3.3, lambda: 1.0, lambda step: None, patience=.05, pause=.01)[0] == 1.0 and os.environ["OPENBLAS_NUM_THREADS"] == "1"
    va, someone = sure(THREE, *[0] * 20), np.array([1] * 5 + [0] * 5 + [1] * 2 + [0] * 8, bool)     # nobody for 2.5 s: ignored; for 4 s: NVA
    r = analyse.rows(va, THREE, 1.0, 10.0, people=someone, empty=.9)
    assert [(x["start"], x["end"], x["label"]) for x in r] == [(0, 6, "VA"), (6, 10, "NVA")] and r[1]["sure"] >= .85 and r[1]["activity"] == "Worker away from the station", r
    assert len(analyse.rows(va, THREE, 1.0, 10.0, people=someone, empty=0)) == 1
    rng = np.random.default_rng(0)
    for _ in range(50):                                                                  # no gaps, no overlaps, nothing under a second
        n = int(rng.integers(4, 80))
        r = analyse.rows(rng.dirichlet([.3] * 3, n), THREE, 2.0, n * .5)
        assert r[0]["start"] == 0 and r[-1]["end"] == n * .5 and all(a["end"] == b["start"] for a, b in zip(r, r[1:]))
        assert len(r) == 1 or min(x["end"] - x["start"] for x in r) >= 1


class Told:
    """Stands in for the picture model: says what it is told for each moment."""
    def __init__(self, process, says):
        self.process, self.says, self.asked = process, says, []

    def ask_all(self, asks):
        for start, end, centre, label in asks:
            assert start <= centre <= end
            self.asked.append(label)
            k, text = self.says(centre)
            yield (label or k, text)


def test_words():
    assert describe.understand("Category: ENVA\nActivity: Placing and position next panel.") == ("ENVA", "Placing and positioning next panel")
    assert describe.understand("Category: NVA\nActivity: Operator away from station; helpers around") == ("NVA", "Operator away from station") and describe.understand("nonsense") == (None, "")
    assert describe.same("Stapling fabric along edge", "Stapling the edge") and not describe.same("Stapling fabric along edge", "Stapling the end corner") and not describe.same("Stapling fabric", "Folding fabric")
    assert "Job: packing panels" in describe.question("Packing", 2) and describe.question("Packing", 2).count("<ov_genai_image_") == 4
    acts = ["R1|VA", "R6|VA", "R8|ENVA", "R19|NVA"]
    p = sure(acts, *[0] * 52, *[2] * 8)                                                   # 26 s stapling, then 4 s placing; from 10 s to 26 s not sure
    again, certain = lambda fixed=None: analyse.rows(p, acts, 1.0, 30.0, process="Cladding", fixed=fixed), np.array([.9] * 20 + [.5] * 32 + [.9] * 8)
    m = Told("Cladding", lambda t: ("VA", "Stapling fabric along edge") if t < 10 else ("ENVA", "Loading the gun") if t < 18 else ("VA", "Stapling the end corner") if t < 26 else ("VA", "Placing next panel"))
    r = describe.improve(m, again(), certain, again)
    assert [(x["label"], x["activity"]) for x in r] == [("VA", "Stapling fabric along edge"), ("ENVA", "Loading the gun"), ("VA", "Stapling the end corner"), ("ENVA", "Placing next panel")], r
    assert r[0]["start"] == 0 and r[-1]["end"] == 30 and all(a["end"] == b["start"] for a, b in zip(r, r[1:])) and all(x["kind"] and "row" not in x for x in r) and m.asked.count(None) >= 1
    other = describe.improve(Told("Other", lambda t: ("NVA", "Cutting foam")), again(), certain, again)      # never tested on "Other": the category stays
    assert [x["label"] for x in other] == ["VA", "ENVA"]
    silent = describe.improve(Told("Cladding", lambda t: (None, "")), again(), certain, again)                # no usable answer: the general names stay
    assert [(x["label"], x["activity"]) for x in silent] == [(x["label"], x["activity"]) for x in again()]
    assert analyse.kind_of("Loading staples into the gun", "ENVA", "Cladding") == "Loading the gun" and analyse.kind_of("xyz", "NVA", "Packing") == "Away, waiting or idle"


def test_detail():
    row = lambda a, b, k, t: dict(start=a, end=b, label=k, activity=t, sure=.9, checked=False)
    r = [row(0, 5, "NVA", "Operator away"), row(5, 15, "VA", "Nailing with the pneumatic nail gun"), row(15, 35, "NVA", "Walking away to fetch more strips"), row(35, 39, "NVA", "Operator stands idle"),
         row(39, 45, "ENVA", "Lifting, positioning and aligning parts: side rail"), row(45, 47, "ENVA", "Loading the gun"), row(47, 65, "VA", "Nailing with the pneumatic nail gun"), row(65, 70, "NVA", "Operator away")]
    c = detail.cycle(r)                                                                   # waiting before and after the work is observed time, not cycle time
    assert c == dict(start=5, end=65, pieces=1, set=False) and detail.times(r, c) == dict(observed=70, cycle=60, VA=28, ENVA=8, NVA=24)
    two = detail.cycle(r, dict(start=10, end=50, pieces=2))
    assert detail.times(r, two) == dict(observed=70, cycle=20, VA=4, ENVA=4, NVA=12) and detail.inside(r, two)[0]["start"] == 10 and two["set"]
    a = areas.find(detail.inside(r, c), "Carpentry")
    assert [(x["label"], x["seconds"], x["save"], x["moments"]) for x in a] == [("NVA", 24, 24, [[15, 39]]), ("ENVA", 6, 0, [[39, 45]])], a
    assert a[0]["parts"][0]["what"] == "strips" and "trolley" in a[0]["parts"][0]["idea"] and len(a[0]["parts"]) == 2 and "24 s in all (40% of the cycle)" in areas.sentence(a[0])
    assert areas.saving(areas.MIDDLE, [2, 3, 5, 10]) == 7 and areas.saving(areas.MIDDLE, [2, 10]) == 0
    s = detail.summary(r, "Carpentry", c)
    assert "observed for 01:10. One cycle takes 01:00" in s and "28 s of 60 s (47%), in 2 runs" in s and "one stop without work, 24 s in all; the longest is 00:15-00:39 (24 s)" in s, s
    whole = [row(0, 60, "VA", "Taping")]
    assert areas.find(whole, "Packing") == [] and "No stop" in detail.summary(whole, "Packing", detail.cycle(whole))
    nothing = [row(0, 9, "NVA", "Waiting")]
    assert detail.times(nothing, detail.cycle(nothing))["cycle"] == 9 and detail.summary(nothing, "Other", detail.cycle(nothing))


def test_rules(tmp):
    rules.FILE = os.path.join(tmp, "rules.json")
    decide = lambda **k: json.dump(dict(rules=k, questions={}), open(rules.FILE, "w"))
    row = lambda a, b, k, t, **m: dict(start=a, end=b, label=k, activity=t, sure=.9, checked=False, **m)
    decide(R24="ENVA")
    assert rules.classes(["R24|NVA", "R18|NVA", "R1|ENVA"]) == ["R24|ENVA", "R18|NVA", "R1|ENVA"]
    there = lambda *n: np.array(sum(([bool(i % 2 == 0)] * x for i, x in enumerate(n)), []))
    r = [row(0, 5, "VA", "Taping"), row(5, 15, "NVA", "Away"), row(15, 20, "VA", "Taping")]
    cut = rules.back(r, there(12, 12, 16))                                                # gone from 6 s to 12 s, then back until the work goes on
    assert [(x["start"], x["end"], x["label"]) for x in cut] == [(0, 5, "VA"), (5, 12, "NVA"), (12, 15, "ENVA"), (15, 20, "VA")] and cut[2]["activity"] == rules.BRING
    for people in (there(40), there(12, 28), there(12, 1, 27), None):                      # always there, never back, missed for half a second, not known
        assert rules.back(r, people) == r
    kind = analyse.KIND["R23|NVA"]
    words = lambda t, **m: rules.settle([row(0, 5, "NVA", t, kind=kind, **m)], "Binding")[0]["label"]
    assert words("Lifting finished panel off the table and carrying it away") == "ENVA" and words("Carrying metal strips to the table") == "ENVA" and words("Walking back with the gun") == "ENVA"
    assert words("Walking away to fetch more strips") == "NVA" and words("Waiting while a helper brings fabric") == "NVA" and words("Operator away, walks back with gun") == "NVA"
    done = [{**row(0, 5, "NVA", "Carrying strips to the table", kind=kind), "checked": True}]
    assert rules.settle(done, "Binding")[0]["label"] == "NVA"                             # a person's answer is never changed
    x = rules.settle([dict(x) for x in cut] + [row(20, 25, "NVA", "Carrying strips to the table", kind=kind)], "Binding")
    again = json.loads(json.dumps(x))
    assert rules.settle(again, "Binding") == x                                            # twice is the same as once
    decide(R28="NVA")
    assert [k["label"] for k in rules.settle(again, "Binding")] == ["VA", "NVA", "NVA", "VA", "NVA"] and again[-1]["kind"] == kind and "raw" not in again[-1]
    decide(R14="NVA", R8="ENVA")                                                          # a changed rule counts, agreeing with the draft changes nothing
    check = rules.settle([row(0, 5, "ENVA", "Checking the edges", kind=analyse.NAMES["R14"]), row(5, 9, "NVA", "Placing a panel", kind=kind)], "Binding")
    assert [k["label"] for k in check] == ["NVA", "NVA"]
    os.remove(rules.FILE)


def test_tools():
    for process, said, wanted in (
            ("Carpentry", "Putting gun down, picking and loading the wire brush", "Putting gun down, picking and loading pins into the nail gun"),
            ("Carpentry", "Picking the wire brush", "Picking the tool"), ("Carpentry", "Stapling the corner", "Nailing the corner"), ("Carpentry", "Picking up a staple gun", "Picking up the nail gun"),
            ("Cladding", "Putting down gun, picking and loading scissors", "Putting down gun, picking and loading staples into the gun"), ("Cladding", "Nailing strip", "Stapling strip"),
            ("Binding", "Aligning strips and picking up hammer", "Aligning strips and picking up the tool"), ("Packing", "Loading the drill", "Loading the tool")):
        assert tools.right(said, process) == wanted, tools.right(said, process)
        assert tools.right(wanted, process) == wanted
    assert tools.right("Folding and taping corner", "Carpentry", "ENVA") == "Folding and handling corner"
    for process, good in (("Carpentry", "Hammer-tapping frame"), ("Carpentry", "Cutting strip with circular saw"), ("Carpentry", "Loading the nail gun"), ("Cladding", "Cutting excess fabric with scissors"),
                          ("Cladding", "Putting gun down, loading staples"), ("Binding", "Loading screws on bit"), ("Binding", "Putting down drill, picking strip"), ("Packing", "Taping carton seams"), ("Other", "Picking the wire brush")):
        assert tools.right(good, process) == good, tools.right(good, process)
    r = dict(start=0, end=5, label="ENVA", activity="Picking the wire brush", sure=.9, checked=False)
    x = rules.settle([dict(r)], "Carpentry")[0]
    assert x["heard"] == r["activity"] and tools.doubt(x, "Carpentry") and analyse.doubtful(x, "Carpentry") and rules.settle([dict(x)], "Carpentry")[0] == x
    assert rules.settle([{**r, "checked": True}], "Carpentry")[0]["activity"] == r["activity"] and not tools.doubt({**x, "checked": True}, "Carpentry")     # a person may name any tool


def test_products():
    parts, right = ["handle bar", "handle", "armrest plate", "screw"], products.right
    for said, wanted in (("Screwing bracket onto headboard piece", "Screwing the part onto the handle bar"), ("Screwing the handle bar to the frame", "Screwing the handle bar to the other part"), ("Placing armrest plates on panel", "Placing armrest plates on the handle bar"),
                         ("Positioning bracket on bit", "Positioning a screw on the bit"), ("Lifting finished panel off the table", "Lifting the finished handle bar off the table"), ("Loading screws on bit", "Loading screws on bit"), ("Operator away from station", "Operator away from station")):
        assert right(said, "Binding", parts) == wanted, right(said, "Binding", parts)
    assert right("Pulling the fabric over the panel edge", "Cladding", ["seat"]) == "Pulling the fabric over the seat" and right("Closing the carton flaps", "Packing", ["seat"]) == "Closing the carton flaps"
    assert right("Placing panel on the frame", "Carpentry", ["wardrobe", "side panel"]) == "Placing panel on the wardrobe" and right("Screwing strip onto headboard", "Binding", []) == "Screwing strip onto headboard"
    r = dict(start=0, end=5, label="VA", activity="Screwing bracket onto headboard piece", kind="Screwing the binding strip onto the panel", sure=.9, checked=False)
    x = rules.settle([dict(r)], "Binding", parts)[0]
    assert x["heard"] == r["activity"] and x["kind"] == "Screwing with the drill" and not tools.doubt(x, "Binding") and rules.settle([dict(x)], "Binding", parts)[0] == x
    assert rules.settle([dict(x)], "Binding")[0]["activity"] == r["activity"] and rules.settle([{**r, "checked": True}], "Binding", parts)[0]["activity"] == r["activity"]


def test_sofa():
    frame, chair = ["frame", "leg", "nail", "screw"], ["recliner", "seat", "clamp", "mechanism", "screw"]       # the sofa frame has nails and screws; the clamp of a recliner is a part
    for process, parts, said, wanted in (
            ("Carpentry", frame, "Screwing the frame joint", "Screwing the frame joint"), ("Carpentry", frame, "Picking up the drill", "Picking up the drill"), ("Carpentry", frame, "Stapling the frame joint", "Nailing the frame joint"),
            ("Carpentry", frame, "Picking the wire brush", "Picking the tool"), ("Carpentry", frame, "Nailing the frame joint", "Nailing the frame joint"), ("Binding", chair, "Screwing the clamp on the seat", "Screwing the clamp on the seat"),
            ("Binding", chair, "Picking the pliers", "Picking the tool")):
        assert tools.right(said, process, "VA", parts) == wanted, tools.right(said, process, "VA", parts)
    assert tools.right("Screwing the frame joint", "Carpentry") == "Nailing the frame joint" and tools.right("Picking the clamp", "Binding") == "Picking the tool"
    work = {"frame carpentry": "Carpentry", "webbing": "Cladding", "cladding": "Cladding", "handle": "Binding", "quality": "Packing"}
    for name, x in products.catalogue().items():                                       # the usual steps of a sofa station must pass the rules unchanged
        if name.startswith("Sofa, "):
            process = next((v for k, v in work.items() if name.split(", ")[1].startswith(k)), "Other")
            for label, steps in x["steps"].items():
                for text in steps:
                    r = rules.settle([dict(start=0, end=5, label=label, activity=text, sure=.9, checked=False)], process, x["parts"])[0]
                    assert r["activity"] == text, (name, process, text, r["activity"])

def test_tally():
    row = lambda a, b, k, t, c=True: dict(start=a, end=b, label=k, activity=t, sure=.9, checked=c)
    first = [row(0, 10, "VA", "Stapling long edge", False), row(10, 20, "NVA", "Operator away", False)]
    now = [row(0, 4, "VA", "stapling  long edge."), row(4, 10, "ENVA", "Loading the gun"), row(10, 16, "NVA", "Operator away"), row(16, 20, "VA", "Stapling the corner", False)]      # the last one is not checked: it does not count
    n, parts = tally.compare(first, now)
    assert n == dict(steps=4, checked=3, seconds=16, category=10, right=10, partly=0) and [p["name"] for p in parts] == ["right", "wrong", "right"], n
    assert tally.verdict("Stapling long edge", "Stapling the corner") == "partly" and tally.verdict("Stapling long edge", "Walking to the rack") == "wrong"
    videos = [(dict(id="a", name="a.mp4", process="Cladding", team=True), first, now, False), (dict(id="b", name="b.mp4", process="Cladding"), first, now, True)]
    o = tally.overall(videos)                                                             # the tool learned from b: listed, not counted
    assert o["all"] == dict(steps=4, checked=3, seconds=16, category=10, right=10, partly=0) and len(o["videos"]) == 2 and o["swaps"] == [dict(said="VA", is_="ENVA", seconds=6, times=1)], o
    assert [v["left_out"] for v in o["videos"]] == ["", "The tool learned from this video"]
    mine = dict(id="c", name="c.mp4", process="Cladding")                               # an uploaded video counts once every step is checked
    assert tally.overall([(mine, first, now, False)])["all"]["seconds"] == 0 and tally.overall([(mine, first, [{**r, "checked": True} for r in now], False)])["all"]["seconds"] == 20
    w = openpyxl.load_workbook(io.BytesIO(tally.workbook(videos, dict(rules={"R1": "VA"}, questions={"Q2": "=1+1"}))))
    assert w.sheetnames == ["Tally", "Checked steps", "Rules"] and w["Tally"].cell(7, 6).value == 10 / 16 and w["Checked steps"].max_row == 7
    assert [c.data_type for c in w["Rules"]["D"] if c.value == "=1+1"] == ["s"] and "VA" in [c.value for c in w["Rules"]["D"]]
    t = tally.training(videos, {}, "now")
    assert [len(v["rows"]) for v in t["videos"]] == [3, 3] and t["videos"][0]["rows"][1] == dict(start=4, end=10, label="ENVA", activity="Loading the gun")
    assert tally.names("Cladding", now)["ENVA"][0] == "Loading the gun" and all(tally.names(p, [])[k] for p in ("Cladding", "Packing", "Other") for k in ("VA", "ENVA", "NVA"))
    assert tally.clean_rules(dict(rules={"R1": "X"}, questions={})) is None and tally.clean_rules([]) is None and tally.clean_rules(dict(rules={"R1": "VA"}, questions={"Q1": " a  b ", "Q2": " "})) == dict(rules={"R1": "VA"}, questions={"Q1": "a b"})


def test_quick():
    row = lambda i: dict(start=i, end=i + 1, label="VA", activity="Taping", sure=.9, checked=False)
    videos = [(dict(id=k, name=k, process="Packing", team=True), [row(i) for i in range(n)], [row(i) for i in range(n)], False) for k, n in (("a", 2), ("b", 5), ("c", 3))]
    order, steps = "", set()
    while (n := tally.next_step(videos))["id"]:
        next(v for v in videos if v[0]["id"] == n["id"])[2][n["at"]]["checked"] = True
        order, steps = order + n["id"], steps | {(n["id"], n["at"])}
    assert order == "abcabcbcbb" and len(steps) == 10 and n["checked"] == 10
    many = lambda *right: tally.spread([dict(seconds=10, category=c, right=c, left_out="") for c in right])
    assert many(5, 5, 5, 5) is None and many(5, 5, 5, 5, 5)["category"] == 0 and .1 < many(0, 10, 0, 10, 5)["category"] < .6


def test_marks():
    row = lambda t, k="VA", s=.9, c=False: dict(label=k, activity=t, kind="Stapling with the staple gun", sure=s, checked=c)
    look = lambda r: analyse.doubtful(r, "Cladding")
    assert not look(row("Stapling long edge")) and look(row("Walking to the rack")) and look(row("Stapling long edge", s=.49)) and not look(row("Walking to the rack", s=.2, c=True))
    assert not analyse.differs(dict(label="VA", activity="xyz", sure=.9, checked=False), "Cladding") and not analyse.differs(dict(label="VA", activity="Taping", kind="Taping"), "Cladding")

def test_picture(tmp):
    """The picture shows the middle of the step, also after the end of the step has moved."""
    w = cv2.VideoWriter(os.path.join(tmp, "video.mp4"), cv2.VideoWriter_fourcc(*"mp4v"), 10, (64, 48))
    for i in range(120):                                                                  # 12 seconds that get brighter by 20 a second
        w.write(np.full((48, 64, 3), i * 2, np.uint8))
    w.release()
    second = lambda a, b: cv2.imread(detail.picture(tmp, "", dict(start=a, end=b))).mean() / 20
    assert abs(second(2, 4) - 3) < .4 and abs(second(2, 10) - 6) < .4 and abs(second(2, 4) - 3) < .4
    for n in os.listdir(tmp):
        os.remove(os.path.join(tmp, n))


def test_plan():
    row = lambda a, b, k, t, **x: dict(start=a, end=b, label=k, activity=t, sure=.9, checked=False, **x)
    rows = [row(0, 4, "NVA", "Away", kind="Away"), row(4, 10, "VA", "Stapling the end", kind="Stapling"), row(10, 12, "ENVA", "Loading", kind="Loading the gun"), row(12, 18, "VA", "Stapling the edge", kind="Stapling"), row(18, 20, "VA", "Stapling", kind="Stapling")]
    s = plan.study(dict(id="1" * 12, name="a.mp4", process="Cladding"), dict(rows=rows, length=20))
    assert s["times"] == dict(observed=20, cycle=16, VA=14, ENVA=2, NVA=0) and s["steps"] == 4 and [(k["name"], k["count"], k["seconds"]) for k in s["kinds"]] == [("Stapling", 2, 14), ("Loading the gun", 1, 2)], s
    s = plan.study(dict(id="1" * 12, name="a.mp4", process="Cladding", team=True), dict(rows=rows, length=20, cycle=dict(start=0, end=20, pieces=2)))
    assert s["times"]["cycle"] == 10 and s["team"] and sum(k["seconds"] for k in s["kinds"]) == 10
    good = plan.clean_line(dict(name=" L  1 ", target="200", minutes=450, stations=[dict(name="A", job="1" * 12, seconds=None, people=2), dict(name="B", seconds="12.5")]))
    assert good == dict(name="L 1", target=200, minutes=450, stations=[dict(name="A", job="1" * 12, seconds=None, people=2), dict(name="B", job="", seconds=12.5, people=1)]), good
    for bad in (None, 3, {}, dict(stations=3), dict(target=0, stations=[]), dict(target="x", stations=[]), dict(minutes=float("nan"), stations=[]), dict(stations=[dict(name="A", people=100)]), dict(stations=[3]), dict(stations=[dict(name="A")] * 61)):
        assert plan.clean_line(bad) is None, bad


def test_check():
    row = lambda a, b, k, t="x", c=False: dict(start=a, end=b, label=k, activity=t, sure=.9, checked=c)
    said = dict(start=2, end=50, pieces=3, marks=[20.0, 34.5, 50.0])
    rows = [row(0, 22.5, "ENVA", "Loading screws on bit"), row(22.5, 33, "VA"), row(33, 50, "ENVA", "Lifting finished panel off the table")]
    c = detail.cycle(rows, said)
    assert c["marks"] == said["marks"] and "marks" not in detail.cycle(rows) and detail.readings(detail.cycle(rows)) is None and detail.times(rows, c)["cycle"] == 16
    r = detail.readings(c)
    assert r["times"] == [18, 14.5, 15.5] and (r["average"], r["low"], r["high"]) == (16, 14.5, 18) and abs(r["spread"] - 1.8) < .01 and r["needed"] == 14, r       # sd of 18, 14.5, 15.5 is 1.803; (40 * sqrt(3 * 774.5 - 48 * 48) / 48) ** 2 = 13.5
    assert detail.readings(dict(start=0, end=9, pieces=1, marks=[9]))["needed"] is None
    look = selfcheck.look(rows, dict(process="Binding"), detail.cycle(rows))
    assert [q["kind"] for q in look] == ["cycle", "long", "none"] and look[0]["moments"] == [[33, 50]] and look[1]["moments"] == [[0, 22.5], [33, 50]], look
    assert "new" in [q["kind"] for q in selfcheck.look(rows, dict(process="Binding", only=["handle"]), c)] and "cycle" not in [q["kind"] for q in selfcheck.look(rows, dict(process="Binding"), c)]
    assert [q["kind"] for q in selfcheck.look([row(0, 21, "VA")], dict(process="Packing"), dict(start=0, end=21, pieces=1, set=True))] == ["long", "one", "none"]
    assert [q["kind"] for q in selfcheck.look([row(0, 5, "VA"), row(5, 30, "NVA")], dict(process="Packing"), dict(start=0, end=30, pieces=1, set=True))] == ["long", "away"]
    assert selfcheck.look([{**x, "checked": True} for x in rows], dict(process="Binding"), c) == [] and selfcheck.pace(rows).startswith("3 steps, 3.6 per minute")


def test_kept(tmp):
    f = dict(sig=np.random.default_rng(0).random((9, 5), np.float32), mot=np.ones((9, 2), np.float32))
    assert analyse.kept(tmp, ["sig"], "") is None                                         # nothing there yet
    analyse.keep(tmp, f, 4.7, "left")
    g, length = analyse.kept(tmp, ["sig", "mot"], "left")
    assert length == 4.7 and sorted(g) == ["mot", "sig"] and all((g[k] == f[k]).all() and g[k].dtype == f[k].dtype for k in f)
    assert analyse.kept(tmp, ["sig"], "") is None and analyse.kept(tmp, ["sig", "dino"], "left") is None      # other turn, or a number is missing
    with open(os.path.join(tmp, "features.npz"), "wb") as o:
        o.write(b"PK broken")
    assert analyse.kept(tmp, ["sig"], "left") is None and os.listdir(tmp) == ["features.npz"]
    os.remove(os.path.join(tmp, "features.npz"))


def test_site(tmp):
    site.JOBS, rules.FILE = tmp, os.path.join(tmp, "rules.json")
    c, at = site.app.test_client(), {"base_url": f"http://127.0.0.1:{site.PORT}"}
    assert c.get("/api/jobs", base_url="http://evil.example").status_code == 403
    assert c.post("/api/jobs?name=a.mp4", data=b"x", headers={"Origin": "http://evil.example"}, **at).status_code == 403
    assert c.post("/api/jobs?name=a.exe", data=b"x", **at).status_code == 400
    assert c.post("/api/jobs?name=a.mp4", data=b"", **at).status_code == 413
    j = c.post("/api/jobs?name=..%2F..%2FMy%20%3Cb%3E%20video.MP4&process=Cladding", data=b"0123456789", **at).get_json()
    i = j["id"]
    assert j["name"] == "My <b> video.MP4" and j["state"] == "waiting" and sorted(os.listdir(os.path.join(tmp, i))) == ["job.json", "video.mp4"]
    for bad in ("..", "zzzzzzzzzzzz", "000000000000"):
        assert c.get(f"/api/jobs/{bad}", **at).status_code == 404
    assert c.get(f"/api/jobs/{i}/excel", **at).status_code == 409
    assert c.get(f"/api/jobs/{i}/video", headers={"Range": "bytes=2-4"}, **at).data == b"234"
    rows = [dict(start=0, end=6, label="VA", activity="=1+1", sure=.9, checked=False), dict(start=6, end=8.5, label="NVA", activity="Waiting", sure=.4, checked=False), dict(start=8.5, end=10, label="ENVA", activity="Placing", sure=.7, checked=False)]
    json.dump(dict(rows=rows, length=10, seconds=3, model=dict(file="t", score=65.5, test=True, actions=False)), open(os.path.join(tmp, i, "result.json"), "w"))
    site.change(i, state="done")
    j = c.get("/api/jobs", **at).get_json()["jobs"][0]
    assert j["strip"] == [[0, 6, "VA"], [6, 8.5, "NVA"], [8.5, 10, "ENVA"]] and j["open"] == 1 and j["length"] == 10
    put = lambda r: c.put(f"/api/jobs/{i}/rows", json=r, **at).status_code
    assert put(rows[:2]) == 400 and put([rows[0], rows[2]]) == 400 and put([{**rows[0], "label": "X"}] + rows[1:]) == 400 and put({"a": 1}) == 400
    fixed = [rows[0], {**rows[1], "label": "ENVA", "activity": "Loading the gun", "checked": True}, rows[2]]
    assert put(fixed) == 200 and c.get(f"/api/jobs/{i}", **at).get_json()["result"]["rows"][1]["label"] == "ENVA"
    assert put([{**fixed[0], "kind": "Stapling"}, {**fixed[1], "kind": ""}, fixed[2]]) == 200                       # an empty general name is found from the words
    assert [x.get("kind") for x in c.get(f"/api/jobs/{i}", **at).get_json()["result"]["rows"]] == ["Stapling", "Loading the gun", None]
    r = c.get(f"/api/jobs/{i}/excel", **at)
    assert r.status_code == 200 and "attachment" in r.headers["Content-Disposition"]
    w = openpyxl.load_workbook(io.BytesIO(r.data), data_only=True)
    assert w.sheetnames == ["Summary", "Areas of improvement", "Steps with pictures", "Elemental activity", "Timeline", "NVA Instances", "Method & Definitions"]
    s = w["Summary"]
    assert [s.cell(k, 2).value for k in (5, 6, 7, 8)] == [6, 4, 0, 10] and [s.cell(k, 2).value for k in (11, 12, 13, 14)] == [10, 0, 10, 1]
    cyc = lambda x: c.put(f"/api/jobs/{i}/cycle", json=x, **at).status_code
    assert [cyc(x) for x in (dict(start=5, end=2, pieces=1), dict(start=0, end=99, pieces=1), dict(start=0, end=9, pieces=0), {}, 3)] == [400] * 5 and cyc(dict(start=1, end=9, pieces=2)) == 200
    s = openpyxl.load_workbook(io.BytesIO(c.get(f"/api/jobs/{i}/excel", **at).data), data_only=True)["Summary"]
    assert s["B8"].value == 4 and c.get("/api/jobs", **at).get_json()["jobs"][0]["cycle"] == 4 and put([{**fixed[0], "kind": "Stapling"}, {**fixed[1], "kind": ""}, fixed[2]]) == 200 and c.get(f"/api/jobs/{i}", **at).get_json()["result"]["cycle"]["pieces"] == 2 and cyc(None) == 200
    assert [cyc(dict(start=0, end=3, pieces=1, marks=m)) for m in ([4, 4.2], [0.5], "ab", [99], 5)] == [400] * 5 and cyc(dict(start=1, end=3, pieces=1, marks=[4, 9])) == 200      # every piece marked: the marks give the end and the number
    v, b = c.get(f"/api/jobs/{i}", **at).get_json(), openpyxl.load_workbook(io.BytesIO(c.get(f"/api/jobs/{i}/excel", **at).data), data_only=True)
    assert v["result"]["cycle"] == dict(start=1, end=9, pieces=2, marks=[4, 9]) and v["readings"]["times"] == [3, 5] and b["Summary"]["B8"].value == 4 and [b["Cycle times"].cell(k, 4).value for k in (2, 3, 5, 6, 7)] == [3, 5, 4, 3, 5], v["readings"]
    assert "cycle" not in [q["kind"] for q in v["check"]] and cyc(None) == 200 and c.get(f"/api/jobs/{i}", **at).get_json()["check"][0]["kind"] == "cycle"
    assert w["Timeline"]["H2"].value == "=1+1" and openpyxl.load_workbook(io.BytesIO(r.data))["Timeline"]["H2"].data_type != "f"      # text from people never becomes a formula
    get = lambda path: c.get(path, **at).get_json()                                      # checking with the engineer
    assert get("/api/studies")["line"] is None and get("/api/studies")["studies"][0]["times"]["cycle"] == 10                # comparing and the line
    assert c.put("/api/line", json=dict(stations=[dict(name="A", people=0)]), **at).status_code == 200 and c.put("/api/line", json=dict(target=-1, stations=[]), **at).status_code == 400 and get("/api/studies")["line"]["stations"][0]["people"] == 1
    assert len(get("/api/jobs")["jobs"]) == 1
    os.remove(os.path.join(tmp, "line.json"))
    site.change(i, team=True)
    assert get("/api/tally")["all"] == dict(steps=3, checked=1, seconds=2.5, category=2.5, right=2.5, partly=0)          # there is no first answer, so the rows are compared with themselves
    json.dump(dict(rows=rows), open(os.path.join(tmp, i, "first_result.json"), "w"))
    assert get("/api/tally")["all"]["category"] == 0 and get(f"/api/jobs/{i}")["tally"]["seconds"] == 2.5 and get("/api/tally/answers")["videos"][0]["rows"] == [dict(start=6, end=8.5, label="ENVA", activity="Loading the gun")]
    assert [x["differ"] for x in get(f"/api/jobs/{i}")["result"]["rows"]] == [True, False, False] and "differ" not in open(os.path.join(tmp, i, "result.json")).read()
    assert openpyxl.load_workbook(io.BytesIO(c.get("/api/tally/excel", **at).data)).sheetnames[0] == "Tally" and "Loading the gun" in get("/api/names?process=Cladding")["ENVA"]
    assert len(get("/api/rules")["rules"]) == 28 and len(get("/api/rules")["questions"]) == 12 and c.put("/api/rules", json={"rules": {"R1": "X"}}, **at).status_code == 400
    assert c.put("/api/rules", json=dict(rules={"R1": "VA"}, questions={"Q1": "own rule"}), **at).status_code == 200 and get("/api/tally")["decided"] == 2 and get("/api/rules")["answers"]["questions"] == {"Q1": "own rule"}
    carry = [rows[0], {**rows[1], "activity": "Carrying strips to the table", "kind": "Waiting or idle"}, rows[2]]      # a changed rule reaches videos that are already here
    assert put(carry) == 200 and c.put("/api/rules", json=dict(rules={"R28": "ENVA"}, questions={}), **at).status_code == 200 and get(f"/api/jobs/{i}")["result"]["rows"][1]["label"] == "ENVA"
    assert c.put("/api/rules", json=dict(rules={"R28": "NVA"}, questions={}), **at).status_code == 200 and get(f"/api/jobs/{i}")["result"]["rows"][1]["label"] == "NVA" and put(fixed) == 200
    os.remove(rules.FILE)
    assert get("/api/jobs")["jobs"] == [] and len(get("/api/tally")["videos"]) == 1              # team videos are not on the home page
    site.change(i, team=False)
    assert len(get("/api/jobs")["jobs"]) == 1 and get("/api/tally")["all"]["checked"] == 0
    stop, codes = threading.Event(), set()
    def look():
        while not stop.is_set():
            codes.add(site.app.test_client().get("/api/jobs", **at).status_code)
    others = [threading.Thread(target=look) for _ in range(3)]                             # somebody reads while we save: Windows must not refuse
    [t.start() for t in others]
    saved = {put(fixed) for _ in range(60)}
    stop.set()
    [t.join() for t in others]
    assert saved == {200} and codes == {200}, (saved, codes)
    assert c.post(f"/api/jobs/{i}/again", **at).status_code == 200 and any(n.startswith("result_before_") for n in os.listdir(os.path.join(tmp, i)))
    assert c.post(f"/api/jobs/{i}/again", **at).status_code == 409
    assert c.delete(f"/api/jobs/{i}", **at).status_code == 200 and os.listdir(tmp) == []
    for page in ("/", "/app.js", "/upload.js", "/result.js", "/report.js", "/check.js", "/check.css", "/plan.js", "/plan.css", "/upload.css", "/app.css", "/theme.css", "/logo.png", "/favicon.png"):
        assert c.get(page, **at).status_code == 200, page


if __name__ == "__main__":
    test_rows()
    print("rows: ok")
    test_words()
    print("words: ok")
    test_detail()
    print("detail: ok")
    test_tally()
    test_quick()
    test_marks()
    print("tally and marks: ok")
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as t:
        test_picture(t)
        print("picture: ok")
        test_rules(t)
        print("rules: ok")
        test_tools()
        print("tools: ok")
        test_products()
        print("products: ok")
        test_sofa()
        print("sofa: ok")
        test_plan()
        print("compare and line: ok")
        test_check()
        print("automatic check and readings: ok")
        test_kept(t)
        print("kept: ok")
        test_site(t)
    print("site: ok")
