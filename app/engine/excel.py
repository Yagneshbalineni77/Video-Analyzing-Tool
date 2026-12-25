"""Activity rows -> Excel, in the layout the team already uses (Summary, Timeline, NVA Instances, Method & Definitions),
plus "Areas of improvement", "Elemental activity" (time study columns) and how sure the computer was.
The cycle can be changed in the green cells of the Summary: start, end, pieces, rating and allowance.

Totals are formulas on the Timeline sheet, so correcting a row there updates everything. Their results are stored too,
so the numbers also show in Protected View and on phones.
"""
import io

import cv2
import numpy as np
import xlsxwriter

import areas
import detail
import selfcheck
from analyse import SURE, doubtful

COLOURS = {"VA": ("#C6EFCE", "#006100"), "ENVA": ("#FFEB9C", "#7F6000"), "NVA": ("#FFC7CE", "#9C0006")}
MEANING = {
    "VA": "Value Added: a tool works on the product (stapling, screwing, nailing, cutting to size, taping, boxing).",
    "ENVA": "Essential Non Value Added: needed for the job but does not change the product (placing, folding, loading, checking). Moving material is ENVA: coming back with a part, carrying a piece, moving with the gun.",
    "NVA": "Non Value Added: away from the station, walking with empty hands, waiting, searching or idle.",
}

def mmss(s):
    s = int(s + .5)                  # half seconds go up, the same as on the website
    return f"{s // 60:02d}:{s % 60:02d}"


def elements(rows):
    """Every activity once, in order of first appearance: (activity, label, times seen, total seconds)."""
    seen = {}
    for r in rows:
        e = seen.setdefault((r["activity"], r["label"]), [0, 0.0])
        e[0] += 1
        e[1] += r["end"] - r["start"]
    return [(a, k, n, s) for (a, k), (n, s) in seen.items()]


def workbook(job, result, folder=None):
    rows, model, name = result["rows"], result["model"], job["name"].rsplit(".", 1)[0]
    look = [doubtful(r, job["process"]) for r in rows]          # the yellow rows
    out = io.BytesIO()
    wb = xlsxwriter.Workbook(out, {"in_memory": True, "strings_to_formulas": False, "strings_to_urls": False})
    base = {"font_name": "Calibri", "font_size": 11, "border": 1, "border_color": "#BFC7D0", "valign": "vcenter", "text_wrap": True}
    F = lambda **k: wb.add_format({**base, **k})
    head, left, mid = F(bold=True, bg_color="#305d8c", font_color="#FFFFFF", align="center"), F(align="left"), F(align="center")
    num, one, pct, whole = F(align="center", num_format="0.0"), F(align="center", num_format="0.0"), F(align="center", num_format="0.0%"), F(align="center", num_format="0%")
    unsure, bold = F(align="center", num_format="0%", bg_color="#FFE699"), F(align="center", bold=True, bg_color="#eaf0f6")
    bnum, bpct, bleft = F(align="center", bold=True, bg_color="#eaf0f6", num_format="0.0"), F(align="center", bold=True, bg_color="#eaf0f6", num_format="0%"), F(align="left", bold=True, bg_color="#eaf0f6")
    klass = {k: F(bold=True, align="center", bg_color=b, font_color=f) for k, (b, f) in COLOURS.items()}
    title, sub = wb.add_format({"bold": True, "font_size": 15, "font_color": "#305d8c"}), wb.add_format({"italic": True, "font_color": "#555555"})
    given, gpct = F(align="center", num_format="0.0", bg_color="#E2F0D9"), F(align="center", num_format="0%", bg_color="#E2F0D9")      # cells a person may change
    S, I, P, E, T, N, M = (wb.add_worksheet(x) for x in ("Summary", "Areas of improvement", "Steps with pictures", "Elemental activity", "Timeline", "NVA Instances", "Method & Definitions"))
    for ws in (S, I, P, E, T, N, M):
        ws.hide_gridlines(2); ws.set_landscape(); ws.set_paper(9); ws.fit_to_pages(1, 0)
    n, length, c1 = len(rows), sum(r["end"] - r["start"] for r in rows), detail.cycle(rows, result.get("cycle"))
    t1, part = detail.times(rows, c1), lambda r: max(0, min(r["end"], c1["end"]) - max(r["start"], c1["start"]))
    note = f"Test model: right about {model['score']:.0f}% of the time on videos it has not seen. Check the rows before using them." if model["test"] else f"Right about {model['score']:.0f}% of the time on videos it has not seen. Check the yellow rows."
    if model.get("seen"):
        note += " This video was used to train the model, so this result looks better than one for a new video."
    if all(r["checked"] for r in rows):
        note = "Every row was checked by a person."

    # Timeline: the same columns A-H as the team's sheets, then two new ones
    for c, (h, w) in enumerate((("#", 6), ("Start (mm:ss)", 13), ("End (mm:ss)", 13), ("Start (s)", 10), ("End (s)", 10), ("Duration (s)", 13), ("Category", 11), ("Activity", 60), ("Sure", 9), ("Checked by a person", 13), ("In the cycle (s)", 11))):
        T.write(0, c, h, head); T.set_column(c, c, w)
    for i, r in enumerate(rows):
        x = i + 1
        T.write_number(x, 0, x, mid); T.write_string(x, 1, mmss(r["start"]), mid); T.write_string(x, 2, mmss(r["end"]), mid)
        T.write_number(x, 3, r["start"], num); T.write_number(x, 4, r["end"], num); T.write_formula(x, 5, f"=E{x + 1}-D{x + 1}", num, round(r["end"] - r["start"], 1))
        T.write_string(x, 6, r["label"], klass[r["label"]]); T.write_string(x, 7, r["activity"], left)
        T.write_number(x, 8, r["sure"], unsure if look[i] else whole); T.write_string(x, 9, "Yes" if r["checked"] else "", mid)
        T.write_formula(x, 10, f"=MAX(0,MIN(E{x + 1},Summary!$B$13)-MAX(D{x + 1},Summary!$B$12))", num, round(part(r), 1))
    T.data_validation(1, 6, n, 6, {"validate": "list", "source": list(COLOURS)})
    for k, (b, f) in COLOURS.items():
        T.conditional_format(1, 6, n, 6, {"type": "cell", "criteria": "==", "value": f'"{k}"', "format": wb.add_format({"bg_color": b, "font_color": f})})
    T.freeze_panes(1, 0); T.autofilter(0, 0, n, 10); T.repeat_rows(0)
    G, H, D, K = (f"Timeline!${c}$2:${c}${n + 1}" for c in "GHFK")

    S.write(0, 0, f"{name} - Cycle Time & VA / ENVA / NVA Analysis", title); S.write(1, 0, f"Source video: {job['name']} ({mmss(length)}). Process: {job['process']}. {"Product: " + job["product"] + ". " if job.get("product") else ""}{note}", sub)
    for c, (h, w) in enumerate((("One cycle", 52), ("Time (s)", 13), ("Time (min)", 12), ("% of cycle", 12), ("Meaning", 84))):
        S.write(3, c, h, head); S.set_column(c, c, w)
    cyc = t1["cycle"] or 1
    for i, k in enumerate(COLOURS):
        r = 4 + i
        S.write(r, 0, k, klass[k]); S.write_formula(r, 1, f"=SUMIF({G},A{r + 1},{K})/$B$14", num, round(t1[k], 1)); S.write_formula(r, 2, f"=B{r + 1}/60", one, t1[k] / 60)
        S.write_formula(r, 3, f"=B{r + 1}/$B$8", pct, t1[k] / cyc); S.write(r, 4, MEANING[k], left)
    S.write(7, 0, "Cycle time per piece", bleft); S.write_formula(7, 1, "=SUM(B5:B7)", bnum, round(t1["cycle"], 1)); S.write_formula(7, 2, "=B8/60", bnum, t1["cycle"] / 60); S.write_formula(7, 3, "=SUM(D5:D7)", bpct, 1)
    S.write(7, 4, "From the first touch of the first part until the finished piece is put away, divided by the pieces.", left)
    section = wb.add_format({"bold": True, "font_size": 12, "font_color": "#305d8c"})
    S.write(9, 0, "Observed time and cycle time (the green cells can be changed, everything follows)", section)
    by = "set by a person" if c1["set"] else "suggested by the tool: first to last step with work. Please check it"
    count = len(areas.moments([r for r in detail.inside(rows, c1) if r["label"] == "NVA"]))
    std = "=B8*B15*(1+B16)"
    for i, (t, f, v, fmt, about) in enumerate((
            ("Observed time (s)", f"=SUM({D})", round(length, 1), num, "The whole video, from the first to the last picture"),
            ("Cycle starts at (s)", None, c1["start"], given, f"Second of the video, {by}"), ("Cycle ends at (s)", None, c1["end"], given, f"Second of the video, {by}"),
            ("Pieces in this time", None, c1["pieces"], given, "How many finished pieces"), ("Rating of the worker", None, 1, gpct, "100% = normal pace. To be judged by the engineer"),
            ("Allowance", None, 0, gpct, "Personal needs, fatigue, delays. To be set by the engineer"),
            ("Normal time per piece (s)", "=B8*B15", round(t1["cycle"], 1), num, "Cycle time x rating"), ("Standard time per piece (s)", std, round(t1["cycle"], 1), num, "Normal time x (1 + allowance)"),
            ("Cycle time without NVA (s)", "=B5+B6", round(t1["VA"] + t1["ENVA"], 1), num, "VA + ENVA"), ("Stops without work in the cycle", None, count, mid, "Times the worker was away, waiting or idle"),
            ("Rows still to check (yellow)", None, sum(look), mid, "On the Timeline sheet"))):
        S.write(10 + i, 0, t, left)
        S.write_formula(10 + i, 1, f, fmt, v) if f else S.write_number(10 + i, 1, v, fmt)
        S.merge_range(10 + i, 2, 10 + i, 4, about, left)
    S.merge_range(2, 0, 2, 4, detail.summary(rows, job["process"], c1), wb.add_format({"text_wrap": True, "valign": "vcenter", "font_size": 11})); S.set_row(2, 52)
    ch = wb.add_chart({"type": "bar", "subtype": "percent_stacked"})
    for i, k in enumerate(COLOURS):
        ch.add_series({"name": ["Summary", 4 + i, 0], "categories": "={\"Cycle\"}", "values": ["Summary", 4 + i, 1, 4 + i, 1], "fill": {"color": {"VA": "#0F8F6B", "ENVA": "#EDA100", "NVA": "#B3203F"}[k]}, "border": {"color": "#FFFFFF", "width": 1.5}, "gap": 40})
    ch.set_title({"name": "Share of the cycle", "name_font": {"size": 12}}); ch.set_legend({"position": "bottom"}); ch.set_y_axis({"visible": False}); ch.set_x_axis({"num_format": "0%", "major_gridlines": {"visible": True, "line": {"color": "#e1e6ec"}}}); ch.set_size({"width": 620, "height": 190})
    S.insert_chart(22, 0, ch)

    # what could be better, most time lost first
    found = areas.find(detail.inside(rows, c1), job["process"], bool(job.get("only")))
    I.write(0, 0, f"{name}: areas of improvement", title)
    I.write(1, 0, "Counted from the steps when this file was made, most time lost first. The suggestions are ideas to check on the floor. The possible saving is the most that could be reached, not a promise.", sub)
    for c, (h, w) in enumerate((("#", 5), ("Area of improvement", 34), ("Category", 11), ("Kind of waste", 15), ("Times", 8), ("Time (s)", 9), ("% of cycle", 9), ("What happens", 54), ("When (longest first ones)", 26), ("Suggestion", 62), ("Possible saving at most (s)", 13), ("How the saving is counted", 34))):
        I.write(3, c, h, head); I.set_column(c, c, w)
    for i, a in enumerate(found, 1):
        r = 3 + i
        ideas = "\n".join((f"{x['title']}: " if len(a["parts"]) > 1 else "") + x["idea"] for x in a["parts"])
        when = ", ".join(f"{mmss(x)}-{mmss(y)}" for x, y in a["moments"]) + (f" and {a['more']} more" if a["more"] else "")
        I.write_number(r, 0, i, mid); I.write_string(r, 1, a["title"], left); I.write_string(r, 2, a["label"], klass[a["label"]]); I.write_string(r, 3, ", ".join(dict.fromkeys(x["waste"] for x in a["parts"])), mid)
        I.write_number(r, 4, a["count"], mid); I.write_number(r, 5, a["seconds"], num); I.write_number(r, 6, a["share"], whole); I.write_string(r, 7, areas.sentence(a), left); I.write_string(r, 8, when, left); I.write_string(r, 9, ideas, left)
        I.write_number(r, 10, a["save"], num); I.write_string(r, 11, areas.reason(a), left)
        I.set_row(r, 16 * max(2, 1 + len(areas.sentence(a)) // 50, sum(1 + len(x) // 58 for x in ideas.split("\n"))))
    r = 4 + len(found)
    if found:
        I.write(r + 1, 1, "Cycle time now, per piece (s)", bleft); I.write_formula(r + 1, 5, "=Summary!B8", bnum, round(t1["cycle"], 1))
        nva = sum(a["save"] for a in found if a["label"] == "NVA")
        I.write(r + 2, 1, "At best, without the NVA area (s)", bleft); I.write_formula(r + 2, 5, f'=F{r + 2}-SUMIF(C5:C{r},"NVA",K5:K{r})/Summary!B14', bnum, round(t1["cycle"] - nva / c1["pieces"], 1))
        I.write(r + 3, 1, "At best, with all areas solved (s)", bleft); I.write_formula(r + 3, 5, f"=F{r + 2}-SUM(K5:K{r})/Summary!B14", bnum, round(t1["cycle"] - sum(a["save"] for a in found) / c1["pieces"], 1))
    else:
        I.write(4, 1, "No loss of 4 seconds or more was found.", left)
    I.freeze_panes(4, 0)
    # every step with a picture from its middle
    for c, (h, w) in enumerate((("#", 6), ("Picture", 27), ("Time", 15), ("Seconds", 10), ("Category", 11), ("Activity", 62), ("Sure", 9))):
        P.write(0, c, h, head); P.set_column(c, c, w)
    for i, r in enumerate(rows, 1):
        P.set_row(i, 84)
        P.write_number(i, 0, i, mid); P.write_blank(i, 1, None, mid); P.write_string(i, 2, f"{mmss(r['start'])} to {mmss(r['end'])}", mid); P.write_formula(i, 3, f"=Timeline!F{i + 1}", num, round(r["end"] - r["start"], 1))
        P.write_formula(i, 4, f"=Timeline!G{i + 1}", klass[r["label"]], r["label"]); P.write_formula(i, 5, f"=Timeline!H{i + 1}", left, r["activity"]); P.write_number(i, 6, r["sure"], unsure if look[i - 1] else whole)
        pic = detail.picture(folder, job.get("turn", ""), r) if folder else None
        if pic:
            h, w = cv2.imdecode(np.fromfile(pic, np.uint8), cv2.IMREAD_COLOR).shape[:2]
            s = min(184 / w, 104 / h); P.insert_image(i, 1, pic, {"x_scale": s, "y_scale": s, "x_offset": (194 - w * s) / 2, "y_offset": (112 - h * s) / 2, "object_position": 1, "description": f"Step {i}: {r['activity']}"})
    for k, (b, f) in COLOURS.items():
        P.conditional_format(1, 4, n, 4, {"type": "cell", "criteria": "==", "value": f'"{k}"', "format": wb.add_format({"bg_color": b, "font_color": f})})
    P.freeze_panes(1, 0); P.repeat_rows(0)

    E.write(0, 0, f"{name}: elemental activity", title); E.write(1, 0, "The columns of a time study. No. of people, S/P and SMM are left empty for you to fill.", sub)
    for c, (h, w) in enumerate((("S.No", 7), ("Process", 20), ("Activity", 34), ("Elemental activity", 52), ("No. of people", 11), ("NVA / VA / ENVA", 13), ("S/P", 7), ("SMM", 8), ("Times seen", 10), ("Observed time (s)", 12), ("Average time (s)", 13), ("Cycle time per piece (s)", 13))):
        E.write(3, c, h, head); E.set_column(c, c, w)
    for i, (a, k, seen, s) in enumerate(elements(rows)):
        r = 4 + i
        E.write_number(r, 0, i + 1, mid); E.write_string(r, 1, job["process"], left); E.write_string(r, 2, name, left); E.write_string(r, 3, a, left); E.write_string(r, 5, k, klass[k])
        for c in (4, 6, 7): E.write_blank(r, c, None, mid)
        E.write_formula(r, 8, f"=COUNTIFS({H},D{r + 1},{G},F{r + 1})", mid, seen); E.write_formula(r, 9, f"=SUMIFS({D},{H},D{r + 1},{G},F{r + 1})", num, round(s, 1)); E.write_formula(r, 10, f'=IF(I{r + 1}=0,"",J{r + 1}/I{r + 1})', num, s / seen)
        E.write_formula(r, 11, f"=SUMIFS({K},{H},D{r + 1},{G},F{r + 1})/Summary!$B$14", num, round(sum(part(x) for x in rows if (x["activity"], x["label"]) == (a, k)) / c1["pieces"], 1))
    E.freeze_panes(4, 0)

    for c, (h, w) in enumerate((("#", 6), ("Start (mm:ss)", 13), ("End (mm:ss)", 13), ("Duration (s)", 13), ("What happened", 62))):
        N.write(0, c, h, head); N.set_column(c, c, w)
    nva = [r for r in rows if r["label"] == "NVA"]
    for i, r in enumerate(nva, 1):
        N.write_number(i, 0, i, mid); N.write_string(i, 1, mmss(r["start"]), mid); N.write_string(i, 2, mmss(r["end"]), mid); N.write_number(i, 3, round(r["end"] - r["start"], 1), num); N.write_string(i, 4, r["activity"], left)
    z = len(nva) + 1
    read = detail.readings(c1)
    if read:                                             # a person marked every finished piece: the readings like in a stopwatch study
        C, k = wb.add_worksheet("Cycle times"), len(read["times"])
        C.hide_gridlines(2); C.set_paper(9); C.fit_to_pages(1, 0)
        for c, (h, w) in enumerate((("Piece", 34), ("From", 12), ("Finished at", 12), ("Time (s)", 12))):
            C.write(0, c, h, head); C.set_column(c, c, w)
        for i, (a, b, t) in enumerate(zip([c1["start"], *c1["marks"]], c1["marks"], read["times"]), 1):
            C.write_number(i, 0, i, mid); C.write_string(i, 1, mmss(a), mid); C.write_string(i, 2, mmss(b), mid); C.write_number(i, 3, t, num)
        R = f"D2:D{k + 1}"
        for i, (h, f, v) in enumerate((("Average (s)", f"=AVERAGE({R})", read["average"]), ("Shortest (s)", f"=MIN({R})", read["low"]), ("Longest (s)", f"=MAX({R})", read["high"]), ("Standard deviation (s)", f'=IF(COUNT({R})>1,STDEV({R}),"")', read["spread"] or ""),
                                       ("Pieces needed (95% confidence, 5% accuracy)", f'=IF(COUNT({R})>1,MAX(1,ROUNDUP((40*SQRT(COUNT({R})*SUMSQ({R})-SUM({R})^2)/SUM({R}))^2,0)),"")', read["needed"] or ""))):
            C.write(k + 2 + i, 0, h, bleft); C.write_formula(k + 2 + i, 3, f, bnum, v)
    N.write(z, 2, "Total", bold)
    N.write_formula(z, 3, f"=SUM(D2:D{z})", bnum, round(sum(r["end"] - r["start"] for r in nva), 1)) if nva else N.write_number(z, 3, 0, bnum)

    M.set_column(0, 0, 32); M.set_column(1, 1, 112); M.write(0, 0, "Item", head); M.write(0, 1, "Detail", head)
    for i, (a, b) in enumerate((
            ("Method", "Made by the video activity tool on this computer. It looks at 2 pictures a second and listens to the sound; no video leaves the computer."),
            ("How often it is right", note),
            ("Precision", "Start and end times are in steps of half a second."),
            ("VA (Value Added)", MEANING["VA"]), ("ENVA (Essential Non Value Added)", MEANING["ENVA"]), ("NVA (Non Value Added)", MEANING["NVA"]),
            ("Activity names", "Written by a small picture model on this computer that learned from the activities in the team's sheets. It looks at a few pictures of each step. In a check of 21 moments of new videos about two thirds were right, so compare the text with the picture and correct it where needed." if model.get("words") else "Suggested by the computer from the actions in the team's earlier sheets; the tool comes from the process chosen at upload. It does not know which part is handled, so add that by hand where it matters." if model["actions"] else "General names only. This model does not recognise single actions yet."),
            ("Yellow rows", f"The two models of the tool did not agree on the activity, or it was less than {SURE:.0%} sure of the category. On new videos most mistakes are in these rows: watch them and correct them."),
            ("Automatic check", " ".join(f"{q['title']}{'' if q['title'][-1] in '?!' else '.'} {q['text']}" for q in selfcheck.look(rows, job, c1)) or "Nothing special was found."),
            ("Two people in the picture", "The tool gives one label for the whole station, not one per person."),
            ("Observed time", "The whole video, from the first to the last picture."),
            ("Cycle time", f"From {mmss(c1['start'])} to {mmss(c1['end'])} of the video, {c1['pieces']} piece{'' if c1['pieces'] == 1 else 's'}, {by}. If the video starts or ends in the middle of the work, the real cycle is longer than what can be seen."),
            ("Areas of improvement", "Times and moments are counted from the steps. The suggestions are common industrial engineering ideas chosen by the kind of loss. On 20 videos the tool had not seen, its biggest area was the same as in the team's sheet in 17.")), 1):
        M.write(i, 0, a, bleft); M.write(i, 1, b, left)
    wb.close()
    return out.getvalue()
