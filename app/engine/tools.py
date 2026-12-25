"""Only tools that are really used in this kind of work may be named.

The picture model sometimes makes a tool up: "loading the wire brush", when the worker loads pins into the nail gun. No sheet of the team has a brush
in it. So every kind of work has its own tools, taken from the 629 rows of the sheets. Another tool is not written: the text says "the tool", or the
gun when something is loaded. What the model said first is kept in "heard", and the step is marked, because it may also be a tool that is new here.
"""
import re

import products

KNOWN = {                                                # every tool the texts may speak of
    "nail gun": r"(?:pneumatic )?nail[- ]?gun", "staple gun": r"staple[- ]?gun|stapler", "drill": r"(?:hand |power )?drill(?: (?:gun|machine|driver))?|screw ?driver",
    "scissors": r"(?:pair of )?scissors?|(?:box |fabric |paper )?cutter|knife|blade", "hammer": r"hammer|mallet", "saw": r"(?:circular |hand )?saw", "tape": r"tape (?:gun|roll|dispenser)",
    "other": r"(?:wire |paint |steel |hand )?brush(?:es)?|sander|sand ?paper|glue gun|spray gun|broom|vacuum(?: cleaner)?|roller|torch|wrench|spanner|pliers|clamps?|chisel|iron",
}
OWN = {"Cladding": ("staple gun", "scissors"), "Carpentry": ("nail gun", "hammer", "saw"), "Binding": ("drill",), "Packing": ("tape", "scissors")}
MAIN = {"Cladding": "the staple gun", "Carpentry": "the nail gun", "Binding": "the drill"}                     # when it names the fastening tool of another kind of work
LOAD = {"Cladding": "staples into the gun", "Carpentry": "pins into the nail gun", "Binding": "a screw on the drill"}
VERB = {"Cladding": "stapling", "Carpentry": "nailing", "Binding": "screwing", "Packing": "fixing"}
VERBS = {"Cladding": "nailing|pinning|screwing|taping", "Carpentry": "stapling|screwing|taping", "Binding": "nailing|pinning|stapling|taping", "Packing": "nailing|pinning|stapling|screwing"}
UNSURE = re.compile(r"scissor|cutter|knife|hammer|mallet|measur", re.I)                                          # on hidden videos the model named these 6 times and was wrong 6 times
THE = r"(?:\b(?:the|a|an|his|another)\s+)?\b"


def right(text, process, label="VA", parts=None):
    """The same text without tools that do not belong to this kind of work. A product with screws also needs a drill (the sofa frame: nails and screws),
    and one of its own parts is no tool (the clamp of a recliner)."""
    if process not in OWN:
        return text
    new, own_parts = text, {products.plain(p) for p in parts or []}
    drill = "screw" in own_parts
    for name, words in KNOWN.items():
        own = name in OWN[process] or name == "drill" and drill
        if name not in ("saw", "hammer") and not (own and name != "scissors"):                                  # "loading the wire brush", "loading scissors": only a gun or a drill is loaded
            new = re.sub(rf"\bloading\s+{THE}(?:{words})\b", "loading " + LOAD.get(process, "the tool"), new, flags=re.I)
        if not own:
            instead = MAIN.get(process, "the tool") if name in ("nail gun", "staple gun", "drill") else "the tool"
            new = re.sub(rf"{THE}(?:{words})\b(?!-)", lambda m: m[0] if products.plain(m[0]) in own_parts else instead, new, flags=re.I)
    new = re.sub(rf"\b(?:{VERBS[process].replace('|screwing', '') if drill else VERBS[process]})\b", VERB[process] if label == "VA" else "handling", new, flags=re.I)      # only VA steps fasten something
    return new[:1].upper() + new[1:] if new != text else text


def correct(rows, process, parts=None):
    """Tools and parts of all steps that nobody has checked. Always from what the model said ("heard"), so it can be done again with other parts."""
    for r in rows:
        if r["checked"]:
            continue
        said = r.pop("heard", r["activity"])
        r["activity"] = products.right(right(said, process, r["label"], parts), process, parts)
        if r["activity"] != said:
            r["heard"] = said
    return rows


def doubt(r, process):
    """Should a person look at the tool?"""
    said = r.get("heard", r["activity"])
    return not r["checked"] and (right(said, process, r["label"]) != said or bool(UNSURE.search(said)))