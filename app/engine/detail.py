"""The detail around the table: the cycle, a short summary, and a picture of every step. Everything is counted from the rows."""
import math
import os

import av
import cv2


def mmss(s):
    s = int(s + .5)
    return f"{s // 60:02d}:{s % 60:02d}"


def cycle(rows, said=None):
    """The part of the video that is one cycle: dict(start, end, pieces, set). said = what a person has set on the page.
    Without that it is a suggestion: from the first to the last step with work, so being away before and after the work does not count."""
    if said:
        return dict(start=said["start"], end=said["end"], pieces=said["pieces"], set=True, **({"marks": said["marks"]} if said.get("marks") else {}))
    work = [r for r in rows if r["label"] != "NVA"] or rows
    return dict(start=work[0]["start"], end=work[-1]["end"], pieces=1, set=False)


def readings(c):
    """The time of every single piece, if a person marked when each one was finished: like stopwatch readings. None without marks.
    needed = how many pieces a time study takes for 95% confidence and 5% accuracy, the usual formula of time studies."""
    if not c.get("marks"):
        return None
    x = [round(b - a, 1) for a, b in zip([c["start"], *c["marks"]], c["marks"])]
    n, s, q = len(x), sum(x), sum(v * v for v in x)
    return dict(times=x, average=round(s / n, 1), low=min(x), high=max(x), spread=round(math.sqrt(max(0, n * q - s * s) / (n * (n - 1))), 2) if n > 1 else None, needed=max(1, math.ceil((40 * math.sqrt(max(0, n * q - s * s)) / s) ** 2 - 1e-9)) if n > 1 else None)


def inside(rows, c):
    """The steps of the cycle. A step that is only partly in it is cut."""
    cut = [{**r, "start": max(r["start"], c["start"]), "end": min(r["end"], c["end"])} for r in rows]
    return [r for r in cut if r["end"] - r["start"] > .04]


def times(rows, c):
    """Seconds: the whole video (observed), and for one piece the cycle and its three categories."""
    n = {k: sum(r["end"] - r["start"] for r in inside(rows, c) if r["label"] == k) / c["pieces"] for k in ("VA", "ENVA", "NVA")}
    return dict(observed=rows[-1]["end"] - rows[0]["start"], cycle=sum(n.values()), **n)


def summary(rows, process, c):
    """A few plain sentences about the video, all counted from the rows."""
    from areas import kind, moments
    some, t, low, va = inside(rows, c), times(rows, c), lambda s: s[0].lower() + s[1:], {}
    whole = c["end"] - c["start"]
    for r in some:
        if r["label"] == "VA":
            va.setdefault(kind(r), []).append(r)
    text = f"The {process.lower() + ' ' if process != 'Other' else ''}video was observed for {mmss(t['observed'])}. One cycle takes {mmss(t['cycle'])}" + (f" per piece ({c['pieces']} pieces" if c["pieces"] > 1 else " (")
    text += f"{' ' if c['pieces'] > 1 else ''}from {mmss(c['start'])} to {mmss(c['end'])}{'' if c['set'] else ', suggested by the tool'}). It starts with {low(some[0]['activity'])} and ends with {low(some[-1]['activity'])}."
    if va:
        name, mine = max(va.items(), key=lambda x: sum(r["end"] - r["start"] for r in x[1]))
        s, runs = sum(r["end"] - r["start"] for r in mine), len(moments(mine))
        text += f" The main value added work is {low(name)}: {s:.0f} s of {whole:.0f} s ({s / whole:.0%}), in {runs} run{'s' if runs > 1 else ''}."
    stops = moments([r for r in some if r["label"] == "NVA"])
    if stops:
        a, b = max(stops, key=lambda m: m[1] - m[0])
        text += f" There {'are ' + str(len(stops)) + ' stops' if len(stops) > 1 else 'is one stop'} without work, {sum(y - x for x, y in stops):.0f} s in all; the longest is {mmss(a)}-{mmss(b)} ({b - a:.0f} s)."
    else:
        text += " No stop without work was found."
    return text

def picture(folder, turn, row):
    """A small picture from the middle of the step (a third into long ones), made once and kept in the job folder. Returns its path, or None if the video cannot be read there."""
    long = row["end"] - row["start"]
    at = row["start"] + long * (1 / 2 if long < 20 else 1 / 3)
    out = os.path.join(folder, f"at_{round(at * 100):07d}{turn[:1]}.jpg")        # named after its own moment: a step whose end moves gets a new picture
    if os.path.exists(out):
        return out
    video = next(os.path.join(folder, n) for n in os.listdir(folder) if n.startswith("video."))
    im = None
    try:
        with av.open(video) as c:
            st = c.streams.video[0]
            c.seek(int((at + float((st.start_time or 0) * st.time_base)) / st.time_base), stream=st)
            for fr in c.decode(st):
                im = fr
                if fr.pts is not None and float((fr.pts - (st.start_time or 0)) * st.time_base) >= at:
                    break
    except av.error.FFmpegError:
        pass
    if im is None:
        return None
    im = im.to_ndarray(format="bgr24")
    if turn:
        im = cv2.rotate(im, cv2.ROTATE_90_COUNTERCLOCKWISE if turn == "left" else cv2.ROTATE_90_CLOCKWISE)
    s = min(1, 480 / max(im.shape[:2]))
    ok, data = cv2.imencode(".jpg", cv2.resize(im, None, fx=s, fy=s, interpolation=cv2.INTER_AREA), [cv2.IMWRITE_JPEG_QUALITY, 82])
    if not ok:
        return None
    new = f"{out}.{os.getpid()}.{id(im)}"
    with open(new, "wb") as f:
        f.write(data.tobytes())
    os.replace(new, out)
    return out
