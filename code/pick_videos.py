"""Which videos of a big folder are worth using?

    python code\\pick_videos.py "D:\\my videos"            (or drag the folder onto CHECK VIDEOS.bat)

Looks at 12 moments of every video and writes a page with pictures, a verdict and the reason, and a suggested pick:
a few good ones from every group of videos that look alike (mostly the same station). Nothing is moved or deleted.
It judges only the filming. Whether the work shown is normal and complete has to be seen by a person.
"""
import base64
import csv
import html
import json
import os
import sys
import time
import webbrowser
from concurrent.futures import ThreadPoolExecutor

import av
import cv2
import numpy as np
from scipy.cluster.hierarchy import fcluster, linkage

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "app", "engine"))
from features import Eyes, small  # noqa: E402

KINDS = (".mp4", ".mov", ".avi", ".mkv", ".m4v", ".3gp", ".webm")
MOMENTS, ALIKE, PER_GROUP = 12, .65, 5


def picture(fr):
    """At most 960 points wide, so that a 4K video does not fill the memory."""
    a = fr.to_ndarray(format="rgb24")
    z = 960 / max(a.shape[:2])
    return cv2.resize(a, None, fx=z, fy=z, interpolation=cv2.INTER_AREA) if z < 1 else a


def moments(path):
    """Length, size and pairs of pictures (a moment, and a third of a second later)."""
    with av.open(path) as c:
        s = c.streams.video[0]
        s.codec_context.thread_type = "AUTO"
        w, h = s.codec_context.width, s.codec_context.height
        length = float(s.duration * s.time_base) if s.duration else float((c.duration or 0) / 1e6)
        start, pairs = float((s.start_time or 0) * s.time_base), []
        for k in range(MOMENTS):
            t = length * (k + .5) / MOMENTS
            c.seek(int((start + t) / s.time_base), stream=s)              # the nearest full picture before that moment
            a = None
            for fr in c.decode(s):
                now = float(fr.pts * s.time_base) if fr.pts is not None else 0
                if a is None:
                    a, t0 = picture(fr), now
                elif now >= t0 + .33:
                    pairs.append((t0 - start, a, picture(fr)))
                    break
    if len(pairs) < 3:
        raise ValueError("could not be read")
    return length, (w, h), pairs


def people(eyes, im):
    """Sure persons in the picture: list of (score, height, area), biggest first."""
    k, o = eyes.net("person")
    d = k([np.ascontiguousarray(small(im, 640).astype(np.float32).transpose(2, 0, 1)[None] / 255)])[o][0]
    d = d[d[:, 0] >= .5]
    return d[np.argsort(-d[:, 3] * d[:, 4])]


def measure(eyes, path, length, wh, pairs):
    h, w = pairs[0][1].shape[:2]
    light, sharp, shake, seen, tall, many, strip, looks = [], [], [], [], [], [], [], []
    turned = np.zeros(3)
    for t, a, b in pairs:
        z = 480 / min(h, w)
        g, g2 = (cv2.resize(cv2.cvtColor(x, cv2.COLOR_RGB2GRAY), None, fx=z, fy=z, interpolation=cv2.INTER_AREA) for x in (a, b))
        light.append(g.mean())
        sharp.append(cv2.Laplacian(g, cv2.CV_64F).var())
        p, q = (cv2.resize(x, (128, 128), interpolation=cv2.INTER_AREA).astype(np.float32) for x in (g, g2))
        (dx, dy), _ = cv2.phaseCorrelate(p, q, cv2.createHanningWindow((128, 128), cv2.CV_32F))
        shake.append(np.hypot(dx, dy) / 128 * 100)
        d = people(eyes, a)
        seen.append(len(d) > 0)
        tall.append(d[0, 4] * h / min(h, w) if len(d) else 0)            # against the short side, so upright and wide videos compare
        many.append(int((d[:, 3] * d[:, 4] >= .35 * d[0, 3] * d[0, 4]).sum()) if len(d) else 0)
        for i, x in enumerate((a, cv2.rotate(a, cv2.ROTATE_90_CLOCKWISE), cv2.rotate(a, cv2.ROTATE_90_COUNTERCLOCKWISE))):
            e = d if i == 0 else people(eyes, x)
            turned[i] += e[:3, 0].sum()
        looks.append(small(a))
    f = eyes.pictures("sig", looks)
    f = (f / np.linalg.norm(f, axis=1, keepdims=True)).mean(0)
    for i in np.linspace(0, len(pairs) - 1, 5).round().astype(int):
        t, a, _ = pairs[i]
        z = 150 / h
        strip.append((t, base64.b64encode(cv2.imencode(".jpg", cv2.cvtColor(cv2.resize(a, None, fx=z, fy=z, interpolation=cv2.INTER_AREA), cv2.COLOR_RGB2BGR), [1, 78])[1]).decode()))
    return dict(length=length, size=f"{wh[0]}x{wh[1]}", short=min(wh), mb=os.path.getsize(path) / 1e6, light=float(np.median(light)), sharp=float(np.median(sharp)),
                shake=float(np.median(shake)), seen=float(np.mean(seen)), tall=float(np.median([x for x in tall if x] or [0])), many=float(np.median([x for x in many if x] or [0])),
                turned=float(max(turned[1:]) / max(turned[0], .3)), strip=strip, look=f)


def judge(m):
    """(points lost, reasons). 3 or more: leave out. 1 or 2: usable. 0: good."""
    r = []
    say = lambda points, text: r.append((points, text))
    if m["length"] < 20: say(3, "too short")
    elif m["length"] > 1200: say(1, "very long, cut it to 2 or 3 pieces of work")
    if m["short"] < 400: say(2, "picture too small")
    if m["light"] < 45: say(3 if m["light"] < 30 else 1, "dark")
    if m["sharp"] < 60: say(3 if m["sharp"] < 25 else 1, "blurred")
    if m["shake"] > 2.5: say(1, "camera moves a lot")
    if m["seen"] < .4: say(3, "worker mostly not in the picture")
    elif m["seen"] < .75: say(1, "worker often out of the picture")
    if m["seen"] >= .4 and m["tall"] < .3: say(3, "filmed from too far away")
    elif m["seen"] >= .4 and m["tall"] < .4: say(1, "a little far away")
    if m["many"] >= 3: say(1, "several workers, say which one to follow")
    if m["turned"] > 1.4: say(1, "sideways, turn it when uploading")
    return sum(p for p, _ in r), [t for _, t in r]


def pick(rows):
    """Groups of videos that look alike, and the best few of each group."""
    ok = rows
    for i, m in enumerate(ok):                                             # the same video saved twice: keep the better picture
        for n in ok[:i]:
            if abs(m["length"] - n["length"]) < .5 and m["look"] @ n["look"] > .97 * np.linalg.norm(m["look"]) * np.linalg.norm(n["look"]) and n["lost"] < 9 > m["lost"]:
                a, b = (n, m) if m["short"] > n["short"] else (m, n)
                a["lost"], a["why"] = 9, ["the same video as " + b["name"]]
    if len(ok) > 2:
        x = np.array([m["look"] for m in ok])
        g = fcluster(linkage(x - x.mean(0), "average", metric="cosine"), ALIKE, "distance")      # what all videos share does not count
    else:
        g = [1] * len(ok)
    size = {k: int((np.array(g) == k).sum()) for k in set(g)}
    order = {k: i + 1 for i, k in enumerate(sorted(size, key=lambda k: -size[k]))}
    for m, k in zip(ok, g):
        m["group"], m["pick"] = order[k], ""
    for k in order.values():
        good = sorted((m for m in ok if m["group"] == k and m["lost"] < 3), key=lambda m: (m["lost"], -min(m["tall"], .8), -m["seen"]))[:PER_GROUP]
        for i, m in enumerate(good):
            m["pick"] = "test" if i == len(good) - 1 and len(good) >= 3 else "use"
    return ok


def page(rows, bad, folder, out):
    clock = lambda s: f"{int(s) // 60}:{int(s) % 60:02}"
    verdict = lambda m: ("Good", "good") if m["lost"] == 0 else ("Usable", "fair") if m["lost"] < 3 else ("Leave out", "bad")
    picked = [m for m in rows if m["pick"]]
    t = ["<!doctype html><meta charset=utf-8><meta name=viewport content='width=device-width'><title>Video check</title><style>"
         "body{font:15px/1.5 'Segoe UI',sans-serif;margin:0 auto;padding:28px;max-width:1180px;color:#1d2433;background:#f7f8f9}h1{margin:0 0 4px;font-size:26px}h2{margin:34px 0 10px;font-size:18px}"
         ".v{display:flex;gap:16px;align-items:center;background:#fff;border:1px solid #e3e5eb;border-radius:10px;padding:10px 14px;margin:8px 0;flex-wrap:wrap}.i{flex:1 1 300px;min-width:0;overflow-wrap:anywhere}"
         ".p{display:flex;gap:4px;flex-wrap:wrap}.p img{height:96px;border-radius:5px;display:block}.t{display:inline-block;padding:1px 9px;border-radius:9px;font-size:13px;font-weight:600;margin-right:6px}"
         ".good{background:#dff3e4;color:#14532d}.fair{background:#fff0cc;color:#6b4500}.bad{background:#fbdcdc;color:#7f1d1d}.use{background:#2a537e;color:#fff}.small{color:#5b6475;font-size:13.5px;overflow-wrap:anywhere}</style>"]
    n = lambda name: sum(verdict(m)[0] == name for m in rows)
    t.append(f"<h1>Video check</h1><div class=small>{html.escape(folder)}</div><p><b>{len(rows)} videos</b>: {n('Good')} good, {n('Usable')} usable, {n('Leave out')} to leave out"
             f"{f', {len(bad)} could not be read' if bad else ''}. <b>{len(picked)} picked</b>, {sum(m['length'] for m in picked) / 60:.0f} minutes of video.</p>"
             "<p class=small>Only the filming is judged. Look at the pictures yourself: is it the right station, and is the work shown from start to end? A group is a set of videos that look alike, mostly one station.</p>")
    for k in sorted({m["group"] for m in rows}):
        q = sorted((m for m in rows if m["group"] == k), key=lambda m: (not m["pick"], m["pick"] == "test", m["lost"], m["name"]))
        t.append(f"<h2>Group {k}: {len(q)} video{'s' * (len(q) > 1)}</h2>")
        for m in q:
            word, css = verdict(m)
            tag = {"use": "<span class='t use'>Picked</span>", "test": "<span class='t use'>Picked, keep aside as the test</span>", "": ""}[m["pick"]]
            t.append(f"<div class=v><div class=i>{tag}<span class='t {css}'>{word}</span><br><b>{html.escape(m['name'])}</b><div class=small>{clock(m['length'])} min, {m['size']}, {m['mb']:.0f} MB"
                     f"{'. ' + html.escape(', '.join(m['why'])[:1].upper() + ', '.join(m['why'])[1:]) if m['why'] else ''}</div></div><div class=p>" + "".join(f"<img alt='at {clock(s)}' title='{clock(s)}' src='data:image/jpeg;base64,{b}'>" for s, b in m["strip"]) + "</div></div>")
    if bad:
        t.append("<h2>Could not be read</h2>" + "".join(f"<div class=v><b>{html.escape(a)}</b> <span class=small>{html.escape(b)}</span></div>" for a, b in bad))
    with open(os.path.join(out, "Video check.html"), "w", encoding="utf-8") as f:
        f.write("".join(t))
    with open(os.path.join(out, "Video check.csv"), "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(["Video", "Group", "Verdict", "Picked", "Reason", "Minutes", "Size", "MB", "Light", "Sharpness", "Shake %", "Worker seen %", "Worker height %", "Workers"])
        for m in sorted(rows, key=lambda m: (m["group"], m["lost"], m["name"])):
            w.writerow([m["name"], m["group"], verdict(m)[0], {"use": "yes", "test": "yes, as the test", "": ""}[m["pick"]], ", ".join(m["why"]), round(m["length"] / 60, 1), m["size"], round(m["mb"]), round(m["light"]), round(m["sharp"]),
                        round(m["shake"], 1), round(m["seen"] * 100), round(m["tall"] * 100), int(m["many"])])


def main():
    folder = os.path.abspath(sys.argv[1].strip('" ')) if len(sys.argv) > 1 else ""
    if not os.path.isdir(folder):
        sys.exit("Give the folder with the videos.")
    files = sorted(os.path.join(a, f) for a, _, fs in os.walk(folder) for f in fs if f.lower().endswith(KINDS))
    if not files:
        sys.exit(f"No videos in {folder}")
    out = os.path.join(HERE, "..", "review", "video check " + time.strftime("%Y-%m-%d %H.%M"))
    eyes, rows, bad, t0 = Eyes(), [], [], time.time()
    pool = ThreadPoolExecutor(3)
    ahead = {f: pool.submit(moments, f) for f in files[:3]}                # the next videos are read while this one is judged
    for i, f in enumerate(files, 1):
        name = os.path.relpath(f, folder)
        if i + 2 < len(files):
            ahead[files[i + 2]] = pool.submit(moments, files[i + 2])
        try:
            m = measure(eyes, f, *ahead.pop(f).result())
            m["name"] = name
            m["lost"], m["why"] = judge(m)
            rows.append(m)
        except Exception as e:                                            # one broken file must not stop the others
            bad.append((name, str(e)[:120]))
        left = (time.time() - t0) / i * (len(files) - i)
        print(f"{i}/{len(files)}  {name[:70]}  (about {left / 60:.0f} min left)", flush=True)
    if not rows:
        sys.exit("None of the videos could be read.")
    os.makedirs(out, exist_ok=True)
    page(pick(rows), bad, folder, out)
    print("\nDone:", os.path.abspath(os.path.join(out, "Video check.html")))
    if "--quiet" not in sys.argv:
        webbrowser.open("file:///" + os.path.abspath(os.path.join(out, "Video check.html")).replace("\\", "/"))
    else:
        print(json.dumps([{k: (round(v, 2) if isinstance(v, float) else v) for k, v in m.items() if k not in ("strip", "look")} for m in rows]))


if __name__ == "__main__":
    main()
