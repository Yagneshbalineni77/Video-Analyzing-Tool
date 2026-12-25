"""Checking with an engineer: how often the tool was right according to a person, and the checked steps as training examples.

A step counts once a person has marked it checked. Its time is then compared with what the computer said first (first_result.json).
The engineer's decisions about the rules (what is VA, ENVA, NVA) are kept in rules\\engineer_rules.json.
"""
import collections
import io
import random
import re

import xlsxwriter

import rules
from analyse import FASTEN, KIND, LABELS, NAMES, SEEN, TOOL
from describe_train import rule
from excel import COLOURS, mmss
from make_rulebook import ORDER, QUESTIONS, RULES

WORDS = {"right": "Right", "partly": "Partly right", "wrong": "Wrong"}


def plain(text):
    return " ".join(re.sub(r"\W+", " ", text.lower()).split())


def verdict(said, meant):
    """right = the person left the words as they were, partly = the same action by the rulebook but a detail was corrected, else wrong."""
    if plain(said) == plain(meant):
        return "right"
    return "partly" if rule(said) == rule(meant) != "other" else "wrong"


def compare(first, now):
    """(numbers in seconds, every checked part next to what the computer had said there)"""
    n = dict(steps=len(now), checked=sum(bool(r["checked"]) for r in now), seconds=0.0, category=0.0, right=0.0, partly=0.0)
    parts = []
    for r in now:
        for f in first if r["checked"] else ():
            a, b = max(r["start"], f["start"]), min(r["end"], f["end"])
            if b - a < .05:
                continue
            name = verdict(f["activity"], r["activity"])
            n["seconds"] += b - a
            n["category"] += (b - a) * (f["label"] == r["label"])
            if name != "wrong":
                n[name] += b - a
            parts.append(dict(start=a, end=b, said_label=f["label"], label=r["label"], said=f["activity"], activity=r["activity"], name=name))
    return n, parts


def overall(videos):
    """videos = [(job, first rows, rows now, learned from it?)]. Not counted: videos the tool has learned from, and uploaded videos
    where only some steps are checked, because those are the marked ones, where the tool is weakest."""
    total, table, swaps, names = collections.Counter(), [], collections.defaultdict(lambda: [0.0, 0]), collections.defaultdict(lambda: [0.0, 0])
    for job, first, now, seen in videos:
        n, parts = compare(first, now)
        why = "The tool learned from this video" if seen else "Not every step is checked" if not job.get("team") and n["checked"] < n["steps"] else ""
        table.append(dict(id=job["id"], name=job["name"], process=job["process"], team=bool(job.get("team")), left_out=why, length=now[-1]["end"], **n))
        if why:
            continue
        total.update(n)
        for p in parts:
            if p["said_label"] != p["label"]:
                swaps[p["said_label"], p["label"]][0] += p["end"] - p["start"]
                swaps[p["said_label"], p["label"]][1] += 1
            if p["name"] != "right":
                names[p["said"], p["activity"], p["name"]][0] += p["end"] - p["start"]
                names[p["said"], p["activity"], p["name"]][1] += 1
    most = lambda d: sorted(d.items(), key=lambda x: -x[1][0])
    return dict(all={k: round(float(total[k]), 1) for k in ("steps", "checked", "seconds", "category", "right", "partly")}, videos=table, spread=spread(table),
                swaps=[dict(said=a, is_=b, seconds=round(s, 1), times=t) for (a, b), (s, t) in most(swaps)],
                names=[dict(said=a, is_=b, partly=v == "partly", seconds=round(s, 1), times=t) for (a, b, v), (s, t) in most(names)[:12]])


def spread(videos, tries=1000):
    """How many points the score may be off (either way, 95%): the counted videos are drawn again and again by chance."""
    n = [(v["seconds"], v["category"], v["right"]) for v in videos if v["seconds"] and not v["left_out"]]
    if len(n) < 5:
        return None
    dice, out = random.Random(0), []
    for _ in range(tries):
        s, a, b = map(sum, zip(*dice.choices(n, k=len(n))))
        out.append((a / s, b / s))
    ends = [sorted(x) for x in zip(*out)]
    return dict(zip(("category", "right"), (round((x[int(.975 * tries)] - x[int(.025 * tries)]) / 2, 3) for x in ends)))


def next_step(videos):
    """The quick tally: one step from every team video in turn, picked by chance (always in the same order), so that few steps already give a fair score."""
    line, checked = [], 0
    for job, first, now, _ in videos:
        if job.get("team"):
            middles = [(f["start"] + f["end"]) / 2 for f in first]
            random.Random(job["id"]).shuffle(middles)
            line.append([(job["id"], next((i for i, r in enumerate(now) if r["start"] <= t < r["end"]), len(now) - 1), now) for t in middles])
            checked += sum(bool(r["checked"]) for r in now)
    for k in range(max(map(len, line), default=0)):
        for id, at, now in (q[k] for q in line if k < len(q)):
            if not now[at]["checked"]:
                return dict(id=id, at=at, round=k + 1, checked=checked)
    return dict(id=None, checked=checked)


def names(process, checked):
    """Activity names to pick from per category: first what people wrote for this kind of work, then the general ones."""
    out = {}
    for k in LABELS:
        wrote = [a for a, _ in collections.Counter(r["activity"] for r in checked if r["label"] == k).most_common(8)]
        known = [c.split("|") for c in rules.classes(SEEN.get(process, "").split() or dict.fromkeys(x for s in SEEN.values() for x in s.split())) + ["R28|ENVA"]]
        general = [TOOL.get(process, FASTEN) if KIND.get(f"{r}|{l}") == FASTEN else NAMES[r] for r, l in known if l == k]
        out[k] = list(dict.fromkeys(wrote + general))[:12]
    return out


def rulebook(answers):
    """Everything the rules page shows, in the order of the draft."""
    by = {r[0]: r for r in RULES}
    return dict(rules=[dict(id=i, label="" if by[i][1] == "ASK" else by[i][1], what=by[i][2], see=(re.findall(r"Q\d", by[i][5]) or [""])[0]) for i in ORDER],
                questions=[dict(id=q[0], case=q[1], did=q[2], suggested=q[3]) for q in QUESTIONS], answers=answers)


def clean_rules(new):
    """The answers of the rules page, or None if something in them is not known."""
    if not isinstance(new, dict) or not isinstance(new.get("rules"), dict) or not isinstance(new.get("questions"), dict):
        return None
    if set(new["rules"]) - set(ORDER) or set(new["rules"].values()) - set(LABELS) or set(new["questions"]) - {q[0] for q in QUESTIONS}:
        return None
    return dict(rules=new["rules"], questions={k: " ".join(str(v).split())[:500] for k, v in new["questions"].items() if str(v).strip()})


def training(videos, answers, made):
    """What a training run needs: the steps a person has checked, and the rules the person decided on."""
    return dict(made=made, rules=answers, videos=[
        dict(name=job["name"], process=job["process"], product=job.get("product", ""), parts=job.get("parts", []), turn=job.get("turn", ""), length=now[-1]["end"],
             rows=[dict(start=r["start"], end=r["end"], label=r["label"], activity=r["activity"]) for r in now if r["checked"]])
        for job, _, now, _ in videos if any(r["checked"] for r in now)])


def workbook(videos, answers):
    """The tally as Excel: the score per video, every checked step next to what the tool said, and the decisions about the rules."""
    out = io.BytesIO()
    wb = xlsxwriter.Workbook(out, {"in_memory": True, "strings_to_formulas": False, "strings_to_urls": False})
    F = lambda **k: wb.add_format({"font_name": "Calibri", "font_size": 11, "border": 1, "border_color": "#BFC7D0", "valign": "vcenter", "text_wrap": True, **k})
    head, left, mid = F(bold=True, bg_color="#305d8c", font_color="#FFFFFF", align="center"), F(align="left"), F(align="center")
    num, pct, sure = F(align="center", num_format="0"), F(align="center", num_format="0%"), F(align="center", bold=True, bg_color="#eaf0f6", num_format="0%")
    bleft, bnum = F(align="left", bold=True, bg_color="#eaf0f6"), F(align="center", bold=True, bg_color="#eaf0f6", num_format="0")
    klass = {k: F(bold=True, align="center", bg_color=b, font_color=f) for k, (b, f) in COLOURS.items()}
    mark = {"right": F(align="center", bg_color="#E6F5EC", font_color="#1C6B45"), "partly": F(align="center", bg_color="#FFF3E0", font_color="#8F5200"), "wrong": F(align="center", bg_color="#FDECEB", font_color="#B3261E")}
    title, sub = wb.add_format({"bold": True, "font_size": 15, "font_color": "#305d8c"}), wb.add_format({"italic": True, "font_color": "#555555"})
    S, C, R = (wb.add_worksheet(x) for x in ("Tally", "Checked steps", "Rules"))
    for ws in (S, C, R):
        ws.hide_gridlines(2); ws.set_landscape(); ws.set_paper(9); ws.fit_to_pages(1, 0)
    o = overall(videos)
    S.write(0, 0, "Tool against engineer", title)
    S.write(1, 0, "Share of the checked time in which the tool was right. Partly right = the action was right, a detail in the name was corrected.", sub)
    for c, (h, w) in enumerate((("Video", 52), ("Process", 13), ("Steps checked", 12), ("Steps", 9), ("Checked time (s)", 13), ("Category right", 12), ("Name right", 12), ("Name partly right", 12), ("In the total", 32))):
        S.write(3, c, h, head); S.set_column(c, c, w)
    line = [v for v in o["videos"] if v["checked"]]
    for i, v in enumerate(line, 4):
        S.write_string(i, 0, v["name"].rsplit(".", 1)[0], left); S.write_string(i, 1, v["process"], mid)
        for c, x in ((2, v["checked"]), (3, v["steps"]), (4, v["seconds"])):
            S.write_number(i, c, x, num)
        for c, k in ((5, "category"), (6, "right"), (7, "partly")):
            S.write_number(i, c, v[k] / v["seconds"], pct)
        S.write_string(i, 8, "No: " + v["left_out"][0].lower() + v["left_out"][1:] if v["left_out"] else "Yes", mid)
    a, z = o["all"], 4 + len(line)
    S.write(z, 0, "Total of the videos that count", bleft); S.write_blank(z, 1, None, bleft); S.write_blank(z, 8, None, bleft)
    for c, k in ((2, "checked"), (3, "steps"), (4, "seconds")):
        S.write_number(z, c, sum(v[k] for v in line if not v["left_out"]), bnum)
    for c, k in ((5, "category"), (6, "right"), (7, "partly")):
        S.write_number(z, c, a[k] / a["seconds"], sure) if a["seconds"] else S.write_string(z, c, "-", bnum)
    for c, (h, w) in enumerate((("Video", 44), ("Start", 9), ("End", 9), ("Seconds", 9), ("Tool: category", 11), ("Engineer: category", 11), ("Tool: activity", 48), ("Engineer: activity", 48), ("Name", 13))):
        C.write(0, c, h, head); C.set_column(c, c, w)
    i = 0
    for job, first, now, _ in videos:
        for p in compare(first, now)[1]:
            i += 1
            C.write_string(i, 0, job["name"].rsplit(".", 1)[0], left); C.write_string(i, 1, mmss(p["start"]), mid); C.write_string(i, 2, mmss(p["end"]), mid); C.write_number(i, 3, round(p["end"] - p["start"], 1), mid)
            C.write_string(i, 4, p["said_label"], klass[p["said_label"]]); C.write_string(i, 5, p["label"], klass[p["label"]]); C.write_string(i, 6, p["said"], left); C.write_string(i, 7, p["activity"], left); C.write_string(i, 8, WORDS[p["name"]], mark[p["name"]])
    C.freeze_panes(1, 0); C.autofilter(0, 0, max(i, 1), 8); C.repeat_rows(0)
    book = rulebook(answers)
    for c, (h, w) in enumerate((("#", 7), ("What happens", 72), ("Draft", 42), ("Engineer's decision", 60))):
        R.write(0, c, h, head); R.set_column(c, c, w)
    for i, q in enumerate(book["questions"] + book["rules"], 1):
        said = answers["questions"].get(q["id"], "") if "case" in q else answers["rules"].get(q["id"], "")
        R.write_string(i, 0, q["id"], mid); R.write_string(i, 1, q.get("case") or q["what"], left); R.write_string(i, 2, q.get("suggested") or q.get("label") or "open", left if "case" in q else klass.get(q["label"], mid)); R.write_string(i, 3, said or "not decided yet", klass.get(said, left))
    R.freeze_panes(1, 0)
    wb.close()
    return out.getvalue()
