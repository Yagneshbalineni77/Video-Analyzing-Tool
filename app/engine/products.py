"""The products and their parts, so that a step never names a part that this product does not have.

The picture model learned its words from beds and sideboards only. In a video of a chair it still says "headboard", "strip" or "panel". So every video
can have a product with its parts (rules\\products.json, filled in on the website). For a product that the models never learned, a part that is not in its
list is not written: the text says the main piece (the first part of the list) or "the part". This corrects words only. It does not teach the models
the product: for that they need videos of it with checked steps.
"""
import json
import os
import re

FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "rules", "products.json")
MATERIAL = {"Cladding": "fabric|cloth|cover|foam", "Packing": "foam|carton|box|flap|cardboard|seam|sheet|protector|paper"}       # belongs to the work, whatever the product is
NOUN = r"headboard|footboard|sideboard|panel|board|plywood|mdf|skin|batten|strip|rail|bracket|bar|block|frame|face|fabric|cloth|cover|foam|cardboard|carton|box|flap|seam|sheet|spacer|protector|(?:sub-?)?assembly|upholstery"
SOME = r"the|an?|its|his|next|other|another|first|second|third|last|new|remaining"
LIKE = r"black|white|grey|brown|dark|blue|metal|wooden|binding|support|side|end|front|back|base|top|long|short|large|small|finished|folded|upright|flat|wrapped|corner|outer|cross"
PHRASE = re.compile(rf"\b(?P<at>(?:onto|on to|on|to|into|in|along|over|across|around|of|from|against|off|at)\s+)?(?P<what>(?:(?:{SOME}|{LIKE}|(?:{NOUN})(?:e?s)?)\s+)*(?:{NOUN})(?P<many>e?s)?(?:\s+(?:piece|edge|end|face|corner|joint)s?)*)\b", re.I)


def catalogue():
    """{product: {"parts": [main piece, ...], "learned": did the models learn it?}}"""
    if not os.path.exists(FILE):
        return {}
    with open(FILE, encoding="utf-8") as f:
        return json.load(f)


def clean(product, parts):
    """What a person typed: (product, [parts]) without doubles and in a sensible length."""
    line = lambda s, n: " ".join(str(s).split()).strip(" ,.;")[:n]
    seen = dict.fromkeys(x.lower() for x in (line(p, 40) for p in list(parts)[:40]) if x)
    return line(product, 60), list(seen)


def plain(s):
    """"the next handle bars" -> "handle bar" """
    s = re.sub(rf"^(?:(?:{SOME})\s+)+", "", s.lower().strip())
    return re.sub(r"(?<=[a-z]{2})(?<!s)s$", "", re.sub(r"(ch|x|sh)es$", r"\1", s))


def right(text, process, parts):
    """The same text without parts that do not belong to this product."""
    if not parts:
        return text
    own, material = [plain(p) for p in parts], MATERIAL.get(process)

    def put(m):
        what, at = plain(m["what"]), m["at"] or ""
        if any(what == o or what.endswith(" " + o) or o.endswith(" " + what) for o in own) or material and re.search(rf"\b(?:{material})$", what):
            return m[0]
        if "finished" in what.split():
            return f"{at}the finished {parts[0]}"
        return at + ("the other part" if at and own[0] in text.lower() else f"the {parts[0]}" if at else "the parts" if m["many"] else "the part")
    kept = []
    names = "|".join(re.escape(o).replace(r"\ ", r"[ -]?") for o in sorted(own, key=len, reverse=True))
    new = re.sub(rf"\b(?:{names})(?:e?s)?\b", lambda m: kept.append(m[0]) or f"\x01{len(kept) - 1}\x02", text, flags=re.I)      # its own parts stay as they are
    new = re.sub("\x01(\\d+)\x02", lambda m: kept[int(m[1])], PHRASE.sub(put, new))
    if new == text:
        return text
    new = re.sub(r"\bthe parts? on (?:the )?bit\b", "a screw on the bit", new, flags=re.I)                     # on the bit there is always a screw
    new = re.sub(r"\b(the \w+(?: \w+)?) and \1\b", r"\1", new)
    return new[:1].upper() + new[1:]