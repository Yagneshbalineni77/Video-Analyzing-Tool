"""For the pages "Compare" and "Line balance": the cycle of every video per piece, and where its time goes. Everything is counted from the steps."""
import areas
import detail


def study(job, result):
    """One finished video in numbers, all per piece: the cycle, its categories, and every kind of activity in it."""
    rows, c, kinds = result["rows"], detail.cycle(result["rows"], result.get("cycle")), {}
    some, t = detail.inside(rows, c), detail.times(rows, c)
    for r in some:
        kinds.setdefault((areas.kind(r), r["label"]), []).append(r)
    return dict(id=job["id"], name=job["name"], process=job["process"], product=job.get("product", ""), turn=job.get("turn", ""), team=bool(job.get("team")), length=result["length"],
                cycle=c, times={k: round(v, 2) for k, v in t.items()}, steps=len(some), checked=sum(r["checked"] for r in some),
                kinds=[dict(name=n, label=k, count=len(areas.moments(x)), seconds=round(sum(r["end"] - r["start"] for r in x) / c["pieces"], 2)) for (n, k), x in kinds.items()])


def clean_line(new):
    """The line as a person typed it, or None if something in it cannot be right. Empty numbers stay empty (None)."""
    def number(x, low, high):
        if x is None or x == "":
            return None
        x = float(x)
        if not low <= x <= high:
            raise ValueError
        return round(x, 2)
    try:
        stations = []
        for s in new["stations"]:
            stations.append(dict(name=" ".join(str(s["name"]).split())[:80], job=str(s.get("job") or "")[:12], seconds=number(s.get("seconds"), .1, 1e6), people=int(number(s.get("people") or 1, 1, 99))))
        if len(stations) > 60:
            return None
        return dict(name=" ".join(str(new.get("name", "")).split())[:80], target=number(new.get("target"), 1, 1e6), minutes=number(new.get("minutes"), 1, 1440), stations=stations)
    except (TypeError, KeyError, ValueError, AttributeError, OverflowError):
        return None
