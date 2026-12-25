"""Draft VA / ENVA / NVA rulebook from the labelled sheets.

Usage: python make_rulebook.py <sheets folder> <output.xlsx>
Each timeline row of every sheet is matched to the first rule whose pattern fits its wording,
so the engineers can see how often the sheets already agree with each rule.
"""
import glob, os, re, sys, collections, openpyxl
from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
from openpyxl.worksheet.datavalidation import DataValidation

# id, label, what the camera sees, pattern on the sheet wording, how easy for the camera (expectation), note
# The list order is the matching order (first match wins); ORDER below is the display order.
RULES = [
    ("R12", "ENVA", "Loading staples, screws or nails; clearing a jammed gun", r"\bload|clear(ing)? (the )?(staple|jam)|refill", "Hard: small and short", ""),
    ("R14", "ENVA", "Checking or inspecting the work", r"check|inspect|\bqc\b|examin", "Hard: can look like standing still", ""),
    ("R15", "ENVA", "Preparing packing material at the station (laying out the carton, pulling foam, cutting corner protectors)", r"cutting.*(cardboard|corner protector)|lay(ing)? out|laying (the )?carton|carton (base|blank|sheet)|spreading foam|pulling foam|preparing (the )?(carton|foam|packing)", "Medium", "See question Q5"),
    ("R26", "ASK", "Looking for the tape end, preparing the tape roll", r"tape end|tape roll", "Hard", "See question Q4"),
    ("R22", "NVA", "Rework: undoing or redoing finished work", r"rework|redo|re-do|redoing", "Hard: needs to know it is a redo", "Named in the definitions; not seen in the timelines"),
    ("R21", "NVA", "Talking not about the job, using a phone", r"talk|chat|phone|gestur", "Hard: sound may help", ""),
    ("R19", "NVA", "Waiting or idle: no work on the job", r"wait|idle|no work|little work|not working|pause", "Medium: can look like checking", ""),
    ("R20", "NVA", "Searching for parts or tools", r"search|look(s|ing)? for|hunt", "Hard", ""),
    ("R27", "ASK", "Untangling the gun hose", r"untangl|\bhose\b", "Medium", "See question Q9"),
    ("R24", "ASK", "Carrying the finished item away (to the stack or next section)", r"carr\w*.*(finished|away|next section|stack|past|back to|across|shoulder)|finished.*carr", "Easy to see; label unclear", "See question Q1"),
    ("R23", "NVA", "Operator out of frame or away from the station", r"(?<!partly )out of frame|\baway\b|\bleaves?\b|leaving|absent|station empty|step(s|ping)? (out|away)|turn(s|ing)? away", "Easy: person leaves the picture", ""),
    ("R28", "ENVA", "Moving material or the gun: coming back with a part, bringing it to the table, walking with the gun", r"\bcarr(y|ies|ied|ying)\b|\bbring(s|ing)?\b|\btransport|\breturn\w*\b.*\bwith\b|\b(walk|com|arriv|step)\w*\b.*\bwith\b.*\b(part|piece|panel|board|strip|frame|fabric|foam|carton|box|headboard|rail|roll|bar|gun|drill|tool)s?\b", "Medium", "Decided by the engineer: material movement is ENVA"),
    ("R16", "ENVA", "Moving around their own table or along the job", r"walk(ing|s)? (back|around|to (the )?(other side|other end|end|far end))|move(s|d)? along|moving (around|along)|along the (table|bench|board)|to other side", "Medium", ""),
    ("R18", "NVA", "Walking away from the station to fetch material or tools", r"walk|fetch|go(es|ing)? to", "Easy: person leaves the picture", "See question Q3"),
    ("R1", "VA", "Firing the staple gun into the product", r"stapl", "Easy: gun plus sound", ""),
    ("R2", "VA", "Firing a nail or pin gun into the product", r"nailing|nail-gun|pinning|\bfir(e|es|ing)\b|shoot", "Easy: sound", ""),
    ("R3", "VA", "Drill or screwdriver driving a screw into the product", r"screwing|driv(e|es|ing)\b|drilling|\bscrew (on|metal|remaining|binding|strip|bar|bracket|along|in|the)", "Easy: drill sound", ""),
    ("R6", "VA", "Taping the foam wrap or the carton", r"\btape\b|\btaping\b|\btaped\b", "Medium: tape sound helps", ""),
    ("R5", "VA", "Wrapping the product in foam", r"wrap\w* (foam|.*foam sheet)|foam wrap|wrapping (the )?(headboard|panels?)", "Medium", ""),
    ("R7", "VA", "Putting the product (and its spacers or protectors) into the carton and closing it", r"into (the )?carton|on (the )?box|spacer|protector piece|top cover|\bflaps\b|closing|\bclose|seal|box(ing)? the|seat panel", "Medium", "See question Q6"),
    ("R4", "VA", "Cutting or trimming the product to size (fabric with scissors or knife, strip with saw)", r"\bcut(ting|s)?\b|trimming|trim (excess|fabric|the)", "Medium: scissors are small", "See question Q5"),
    ("R25", "ASK", "Writing the production record or job sheet", r"writ|record|job sheet|paperwork|job papers|log sheet", "Medium", "See question Q2"),
    ("R11", "ENVA", "Picking up, putting down or switching a tool", r"pick(ing)? up (the )?(gun|drill|tool|stapler|scissors)|put(ting)? (the )?[\w ]{0,15}down|set(ting)? down|switch|chang(e|ing) (the )?gun|lifting drill|handle drill|holding gun", "Hard: often under 2 seconds", ""),
    ("R13", "ENVA", "Measuring and marking", r"measur|\bmark", "Hard", ""),
    ("R17", "ENVA", "Hammer-tapping parts into place before fastening", r"hammer", "Medium: sound helps", "See question Q8"),
    ("R9", "ENVA", "Stretching, folding, wrapping or smoothing fabric before stapling", r"stretch|fold|smooth|pull|tuck|dress|spread|wrap|adjust(ing)? (the )?fabric|gather", "Medium: looks like stapling, but no gun sound", ""),
    ("R10", "ENVA", "Flipping, turning or lifting the job at the station", r"flip|turn|lift|rotat|stand(ing)? (the )?(panel|up)|moving panel", "Easy: big movement", ""),
    ("R8", "ENVA", "Picking, placing, positioning or aligning parts at the station (including parts handed over or within reach)", r"pick|plac|position|align|\blay|arrang|fit(ting)?|reach|adjust|tak(e|ing)|receiv|hand(s|ing)? over|label|apply|carr", "Medium", ""),
]
ORDER = ["R1", "R2", "R3", "R4", "R5", "R6", "R7", "R8", "R9", "R10", "R11", "R12", "R13", "R14", "R15", "R16", "R17",
         "R28", "R24", "R18", "R19", "R20", "R21", "R22", "R23", "R25", "R26", "R27"]

QUESTIONS = [
    ("Q1", "Carrying the finished item away from the table to the stack or the next section",
     "ENVA in some sheets, NVA in others.",
     "Material movement is ENVA: lifting it off the table and carrying it to the stack."),
    ("Q2", "Writing the production record or job sheet",
     "ENVA in some sheets. NVA in others: paperwork done while the job sits.",
     "ENVA if the record is required by the process."),
    ("Q3", "Fetching material: coming back into the station with the part, or moving with the gun",
     "Picking panels from the stack right behind the table is ENVA. Walking to a stack to fetch strips or panels is NVA.",
     "From the moment he is back with the part: ENVA, because material movement is ENVA. The same when he moves with the gun."),
    ("Q4", "Looking for the tape end and preparing the tape roll",
     "ENVA in one sheet, NVA in another (hunting for the tape end with the partner away).",
     "ENVA for a normal start of a roll; NVA if it takes long (for example over 10 seconds)."),
    ("Q5", "Cutting: the product vs packing material",
     "Trimming fabric to fit is VA in the cladding sheets. Cutting corner protectors from cardboard is ENVA (preparation).",
     "Cutting the product: VA. Cutting packing material: ENVA."),
    ("Q6", "Packing: putting the product into the carton",
     "Putting panels into the carton is VA. Placing and aligning panels on the foam over the carton is ENVA.",
     "Into the carton and closing it: VA. Laying out and aligning before that: ENVA."),
    ("Q7", "Two or more people at one station doing different things",
     "Some rows label the station by the person doing the most valuable work (stapling while the other writes paperwork: VA).",
     "Label each person separately if the camera can tell them apart; otherwise label the station by its most valuable activity."),
    ("Q8", "Hammer-tapping parts into place (carpentry)",
     "ENVA wherever it was seen.", "ENVA (fitting before fastening)."),
    ("Q9", "Untangling the gun hose or clearing a jam",
     "Clearing staples is ENVA; untangling the hose is NVA.",
     "Clearing a jam: ENVA. Untangling the hose: NVA."),
    ("Q10", "Walking away with empty hands to fetch a part",
     "NVA in nearly all sheets, together with the way back.",
     "Walking away with empty hands: NVA. Only the way back with the part is ENVA."),
    ("Q11", "Where one cycle starts and ends",
     "First to last picture of the video. That is the observed time, not the cycle time.",
     "From the first touch of the first part until the finished piece is put away. Idle time before and after it does not count."),
    ("Q12", "Picking up screws and small parts, or putting the tool down, while standing at the table",
     "ENVA in the sheets. NVA in some other time studies, which can move a large part of a short cycle to NVA.",
     "ENVA, the same as moving material. NVA only when the worker is away, waits or searches."),
]

THIN = Side(style="thin", color="BFBFBF"); BOX = Border(left=THIN, right=THIN, top=THIN, bottom=THIN)
HEAD = PatternFill("solid", fgColor="1F3864"); HFONT = Font(bold=True, color="FFFFFF")
FILL = {"VA": PatternFill("solid", fgColor="C6EFCE"), "ENVA": PatternFill("solid", fgColor="FFEB9C"),
        "NVA": PatternFill("solid", fgColor="FFC7CE"), "ASK": PatternFill("solid", fgColor="D9D9D9")}
WRAP = Alignment(wrap_text=True, vertical="top")


def header(ws, cols, widths):
    ws.append(cols)
    for i, w in enumerate(widths, 1):
        c = ws.cell(row=ws.max_row, column=i); c.fill = HEAD; c.font = HFONT; c.alignment = WRAP; c.border = BOX
        ws.column_dimensions[openpyxl.utils.get_column_letter(i)].width = w


def main(src, out):
    rows = []
    for f in sorted(glob.glob(os.path.join(src, "*", "*.xlsx"))):
        proc = os.path.basename(os.path.dirname(f)).strip(); vid = os.path.basename(f)[:-5]
        for r in openpyxl.load_workbook(f, data_only=True)["Timeline"].iter_rows(min_row=2, values_only=True):
            if r[6] in ("VA", "ENVA", "NVA") and r[7]:
                a = str(r[7]).strip(); rule = next((x for x in RULES if re.search(x[3], a.lower())), None)
                rows.append(dict(proc=proc, vid=vid, start=r[1], end=r[2], s=float(r[5] or 0), c=r[6], a=a, rule=rule))
    total = sum(r["s"] for r in rows)
    stat = collections.defaultdict(lambda: dict(s=0.0, agree=0.0, by=collections.Counter(), ex=collections.Counter()))
    for r in rows:
        if r["rule"]:
            st = stat[r["rule"][0]]; st["s"] += r["s"]; st["by"][r["c"]] += r["s"]; st["ex"][r["a"]] += r["s"]
            if r["rule"][1] == r["c"]: st["agree"] += r["s"]
    matched = sum(st["s"] for st in stat.values())

    wb = openpyxl.Workbook(); ws = wb.active; ws.title = "Read me"
    ws.column_dimensions["A"].width = 110
    for line in [
        "VA / ENVA / NVA rulebook - DRAFT for engineers to approve",
        "",
        "What it is: the fixed rules the video tool will use. The tool first recognises what is happening (column C of 'Rules'), then this rulebook gives the label.",
        f"Where it came from: drafted from the labelled sheets ({total / 60:.0f} minutes, {len(rows)} timeline rows).",
        f"The rules matched {matched / total * 100:.0f}% of the labelled time by wording; the column 'Sheets agree' shows how often the sheets already used the rule's label.",
        "",
        "General rule used:",
        "  VA   = changes the product the customer pays for: fastening, cutting it to size, packing it into its final state.",
        "  ENVA = needed to do the VA work but does not change the product: handling, setting up, loading the tool, checking.",
        "  NVA  = neither: walking away, waiting, searching, talking not about the job, rework.",
        "",
        "What we need from the engineer (about 30 minutes):",
        "  1. 'Rules' sheet: for each rule pick Agree / Change in column H; if Change, pick the right label in column I.",
        "  2. 'Questions' sheet: answer the 12 cases where the sheets disagree with each other.",
        "  3. Add any action that is missing at the bottom of 'Rules'.",
        "",
        "'Evidence' lists every timeline row, the rule it matched and whether the sheet's label agrees; filter column H = No to see disagreements.",
    ]:
        ws.append([line])
    ws["A1"].font = Font(bold=True, size=14)

    ws = wb.create_sheet("Rules")
    header(ws, ["Rule", "Label", "What the camera sees", "Minutes in the sheets", "Sheets agree", "Examples from the sheets",
                "Easy for the camera? (expectation)", "Engineer: Agree / Change", "Engineer: correct label", "Engineer comment", "Note"],
           [6, 8, 48, 11, 10, 62, 24, 14, 13, 30, 22])
    by_id = {x[0]: x for x in RULES}
    for rid in ORDER:
        _, lab, what, _, cam, note = by_id[rid]; st = stat.get(rid)
        mins = round(st["s"] / 60, 1) if st else 0
        agree = (f"{st['agree'] / st['s'] * 100:.0f}%" if lab != "ASK" else
                 " / ".join(f"{k} {v / st['s'] * 100:.0f}%" for k, v in st["by"].most_common())) if st and st["s"] else "not seen"
        ex = "; ".join(a for a, _ in st["ex"].most_common(3)) if st else ""
        ws.append([rid, lab, what, mins, agree, ex, cam, None, None, None, note])
        rr = ws.max_row
        for i in range(1, 12):
            c = ws.cell(row=rr, column=i); c.alignment = WRAP; c.border = BOX
        ws.cell(row=rr, column=2).fill = FILL[lab]; ws.cell(row=rr, column=2).font = Font(bold=True)
    last = ws.max_row
    dv1 = DataValidation(type="list", formula1='"Agree,Change"', allow_blank=True); ws.add_data_validation(dv1); dv1.add(f"H2:H{last + 20}")
    dv2 = DataValidation(type="list", formula1='"VA,ENVA,NVA"', allow_blank=True); ws.add_data_validation(dv2); dv2.add(f"I2:I{last + 20}")
    ws.freeze_panes = "C2"

    ws = wb.create_sheet("Questions")
    header(ws, ["#", "Case", "What the sheets did", "Suggested answer", "Engineer's answer", "Engineer comment"], [5, 40, 60, 45, 30, 30])
    for q in QUESTIONS:
        ws.append(list(q) + [None, None])
        for i in range(1, 7):
            c = ws.cell(row=ws.max_row, column=i); c.alignment = WRAP; c.border = BOX
    ws.freeze_panes = "B2"

    ws = wb.create_sheet("Evidence")
    header(ws, ["Process", "Sheet", "Start", "End", "Seconds", "Sheet label", "Matched rule", "Agrees with rule", "Activity wording"],
           [16, 34, 8, 8, 9, 10, 11, 10, 80])
    for r in rows:
        rid = r["rule"][0] if r["rule"] else ""
        ag = "" if not r["rule"] or r["rule"][1] == "ASK" else ("Yes" if r["rule"][1] == r["c"] else "No")
        ws.append([r["proc"], r["vid"], r["start"], r["end"], r["s"], r["c"], rid, ag, r["a"]])
        ws.cell(row=ws.max_row, column=6).fill = FILL[r["c"]]
    ws.auto_filter.ref = f"A1:I{ws.max_row}"; ws.freeze_panes = "A2"

    os.makedirs(os.path.dirname(out), exist_ok=True); wb.save(out)
    print(f"saved {out}")
    print(f"rows {len(rows)}, matched {matched / total * 100:.1f}% of {total / 60:.1f} min")
    for rid in ORDER:
        st = stat.get(rid); lab = by_id[rid][1]
        if st and st["s"]:
            print(f"  {rid:4s} {lab:4s} {st['s'] / 60:5.1f} min  agree {st['agree'] / st['s'] * 100:4.0f}%  {dict((k, round(v / st['s'] * 100)) for k, v in st['by'].items())}")
        else:
            print(f"  {rid:4s} {lab:4s} not seen")
    um = [r for r in rows if not r["rule"]]
    print(f"unmatched {len(um)} rows, {sum(r['s'] for r in um) / 60:.1f} min")
    for r in um[:15]:
        print("    ", r["c"], "|", r["a"][:90])


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    main(sys.argv[1], sys.argv[2])
