"""How well does a big open picture model (Qwen3.6-35B-A3B, Apache-2.0) understand the team's videos, without any training?

It looks at the same moments as the hidden-job test of the small model (describe_train.py), but with more pictures: also what happened up to
12 s before and after. It runs in llama.cpp's server on this machine only; nothing is reachable from outside.

usage: big_look.py quick  <server program> <model> <picture part> <out>                       does it see pictures at all? about 5 minutes with loading
       big_look.py ask    <server program> <model> <picture part> <out> --sheets --frames     all moments, one by one, saved as they come
       big_look.py report - - - <out> --sheets
Finished moments are skipped, so it can be restarted.
"""
import argparse, base64, collections, json, os, random, re, subprocess, sys, time, urllib.error, urllib.request
import cv2, numpy as np
import describe_train as D

PORT = int(os.environ.get("BIG_PORT", "8099")); URL = f"http://127.0.0.1:{PORT}"
AROUND = (3, 6, 9, 12)                                                                       # seconds before and after
SHAPE = dict(type="object", properties=dict(seen=dict(type="string", maxLength=300), tool=dict(type="string", maxLength=40), part=dict(type="string", maxLength=60), activity=dict(type="string", maxLength=90),
             category=dict(type="string", enum=["VA", "ENVA", "NVA"]), sure=dict(type="integer", minimum=0, maximum=100)), required=["seen", "tool", "part", "activity", "category", "sure"], additionalProperties=False)
ASK = """These pictures come from one factory video. Job: {job}.
Say what the main worker does at the moment called NOW. The pictures before and after only help you to understand it.

Rules for the category:
- VA: a tool is working on the product at this moment (stapling, nailing, screwing, cutting it, taping or closing the carton, putting the product into the carton).
- ENVA: needed, but it changes nothing on the product: placing, aligning, folding, stretching, turning, lifting, checking, picking up, putting down or loading a tool. Moving material or the gun is also ENVA, for example coming back with a part.
- NVA: the worker is away, walks with empty hands, waits, or does nothing for the job.
Holding a tool is not enough for VA: it must be working on the product.

Answer with:
seen: one or two short sentences, what the hands and the tool do before, NOW and after. Only what the pictures show.
tool: the tool in the hands, "none" if there is none, "not clear" if you cannot see which one it is. Never guess a tool.
part: the part being handled and where (for example: long edge, corner, end strip), or "none".
activity: 3 to 9 words, like a line in a time study, starting with a verb in -ing.
category: VA, ENVA or NVA.
sure: 0 to 100."""


class Server:
    def __init__(s, A):
        s.A, s.p = A, None; s.log = open(A.out + "/server.log", "ab"); s.start()

    def start(s):
        s.stop(); has = subprocess.run([s.A.program, "--help"], capture_output=True, text=True); has = has.stdout + has.stderr
        cmd = [s.A.program, "-m", s.A.model, "--mmproj", s.A.eyes, "-ngl", "99", "-c", "16384", "-np", "1", "--host", "127.0.0.1", "--port", str(PORT)]
        for flag in ("--jinja",): cmd += [flag] if flag in has else []
        t0 = time.time(); s.p = subprocess.Popen(cmd, stdout=s.log, stderr=subprocess.STDOUT)
        while time.time() - t0 < 1500:
            if s.p.poll() is not None: raise RuntimeError(f"the server stopped while loading (code {s.p.returncode}):\n" + s.tail())
            try:
                if urllib.request.urlopen(URL + "/health", timeout=5).status == 200: print(f"  model loaded in {time.time() - t0:.0f} s", flush=True); return
            except (urllib.error.URLError, OSError): time.sleep(2)
        raise RuntimeError("the model did not load within 25 minutes:\n" + s.tail())

    def tail(s): s.log.flush(); return open(s.A.out + "/server.log", encoding="utf-8", errors="replace").read()[-2500:]

    def stop(s):
        if s.p and s.p.poll() is None: s.p.terminate(); s.p.wait(60)

    def say(s, parts, shape):
        """parts = texts and pictures (BGR) in order."""
        c = [dict(type="text", text=x) if isinstance(x, str) else dict(type="image_url", image_url=dict(url="data:image/jpeg;base64," + base64.b64encode(cv2.imencode(".jpg", x, [cv2.IMWRITE_JPEG_QUALITY, 93])[1].tobytes()).decode())) for x in parts]
        q = dict(messages=[dict(role="user", content=c)], temperature=0, max_tokens=500, chat_template_kwargs=dict(enable_thinking=False), response_format=dict(type="json_schema", json_schema=dict(name="answer", strict=True, schema=shape)))
        r = urllib.request.Request(URL + "/v1/chat/completions", json.dumps(q).encode(), {"Content-Type": "application/json"})
        m = json.loads(urllib.request.urlopen(r, timeout=600).read())["choices"][0]["message"]["content"]; return json.loads(m[m.index("{"):m.rindex("}") + 1])


def quick(A):
    """Three plain pictures in a row: it must name the colours in the right order. Finds nonsense answers and pictures that are mixed up."""
    s = Server(A); colours = dict(red=(0, 0, 230), green=(0, 160, 0), blue=(230, 0, 0)); order = ["blue", "red", "green"]; t0 = time.time(); parts = []
    for i, k in enumerate(order): im = np.full((320, 320, 3), 255, np.uint8); cv2.circle(im, (160, 160), 110, colours[k], -1); parts += [f"Picture {i + 1}:", im]
    f = dict(type="string", enum=["red", "green", "blue", "none"]); r = s.say(parts + ["Which colour is the circle in each picture?"], dict(type="object", properties=dict(first=f, second=f, third=f), required=["first", "second", "third"], additionalProperties=False)); s.stop()
    print("  it says:", r, f"after {time.time() - t0:.0f} s"); assert [r["first"], r["second"], r["third"]] == order, "The model does not see the pictures correctly"; print("the big model sees the pictures in the right order", flush=True)


def moments(sheets):
    """The same moments as in describe_train.Describer.test."""
    return [dict(video=r["video"], process=r["process"], job=r["job"], at=round(c, 1), start=r["start"], end=r["end"], centre=c, seconds=(r["end"] - r["start"]) / len(q), label=r["label"], text=r["text"])
            for r in D.examples(sheets) for q in [D.centres(r["start"], r["end"])] for c in q]


def question(m, frames):
    """Text and pictures in time order, a label before every picture. No words of the sheet are in it."""
    def pic(sec, tag, back=1):
        for k in range(back):
            im = cv2.imread(f"{frames}/{m['video']}/{max(0, sec - k):05d}{tag}.jpg") if sec >= 0 else None
            if im is not None: return im
    gap, times = D.moments(m["start"], m["end"], m["centre"]); now, out = times[1], []
    for d in reversed(AROUND):
        im = pic(now - d, "a")
        if im is not None: out += [f"{d} s before:", im]
    out += ["NOW, the whole scene:", pic(now, "a", 4)]
    for t, w in zip(times, ("just before", "exactly", "just after")): out += [f"NOW, close up, {w}:", pic(t, "b", 4)]
    for d in AROUND:
        im = pic(now + d, "a")
        if im is not None: out += [f"{d} s after:", im]
    if any(x is None for x in out): raise FileNotFoundError(f"no picture for {m['video']} at {now} s")
    return out + [ASK.format(job=D.JOBS[m["process"]])]


def ask(A):
    f = A.out + "/answers.jsonl"; done = {(o["video"], o["at"], o["start"]) for o in map(json.loads, open(f, encoding="utf-8"))} if os.path.exists(f) else set()
    M = moments(A.sheets); random.Random(1).shuffle(M)                                       # by chance, so that also a run that stops early gives a fair score
    M = [m for m in M if (m["video"], m["at"], m["start"]) not in done][:A.max or None]; print(f"{len(done)} moments are finished, {len(M)} to go", flush=True)
    if not M: return
    s, t0, bad, n = Server(A), time.time(), 0, 0
    with open(f, "a", encoding="utf-8") as g:
        for m in M:
            if (time.time() - t0) / 3600 > A.hours: print("time is up, the rest can be done in a second run", flush=True); break
            for attempt in (0, 1):
                try: m["says"] = s.say(question(m, A.frames), SHAPE); break
                except FileNotFoundError: raise
                except Exception as e:                                                       # a crash of the server or an answer that is cut off
                    bad += 1; told = isinstance(e, urllib.error.HTTPError); print("  problem:", str(e)[:200], e.read()[:300] if told else "", flush=True); assert bad < 40, "too many problems:\n" + s.tail()
                    time.sleep(2)
                    if s.p.poll() is not None or not told and not isinstance(e, ValueError): s.start()
            else: continue
            g.write(json.dumps(m, ensure_ascii=False) + "\n"); g.flush(); n += 1
            if n <= 3 or n % 50 == 0:
                per = (time.time() - t0) / n; print(f"    {n}/{len(M)}  {per:.1f} s each, about {per * (len(M) - n) / 60:.0f} min left | sheet: {m['label']} {m['text'][:45]} | model: {m['says']['category']} {m['says']['activity'][:60]}", flush=True)
    s.stop(); print(f"{n} moments answered, {bad} problems", flush=True); assert n, "no answers"


def report(A):
    O = [json.loads(l) for l in open(A.out + "/answers.jsonl", encoding="utf-8")]; L = []; say = L.append; T = np.array([o["seconds"] for o in O]); total = len(moments(A.sheets))
    old = np.array([o["label"] for o in O]); new = np.array(["ENVA" if o["label"] == "NVA" and D.rule(o["text"]) in ("R24", "R28") else o["label"] for o in O]); got = np.array([o["says"]["category"] for o in O]); sure = np.array([o["says"]["sure"] for o in O])
    avg = lambda x, w=None: np.average(x, weights=T if w is None else T * w) if w is None or (T * w).sum() else float("nan")
    say(f"Big open model, no training. {len(O)} of {total} moments, {T.sum() / 60:.0f} minutes, {len({o['job'] for o in O})} jobs.\n")
    say(f"Category right, engineer's rule (material movement = ENVA): {avg(got == new):.1%}"); say(f"Category right, sheets as they were:                         {avg(got == old):.1%}")
    say(f"To compare, sheets as they were: small trained picture model alone 71.9%, always VA {avg(old == 'VA'):.1%}\n")
    rng, jobs = np.random.default_rng(0), sorted({o["job"] for o in O}); J = np.array([o["job"] for o in O]); B = []
    for _ in range(2000): w = sum((J == j).astype(float) for j in rng.choice(jobs, len(jobs))); B.append(avg(got == new, w))
    say(f"Range by chance of the first number (other videos of the same kind): {np.percentile(B, 2.5):.1%} to {np.percentile(B, 97.5):.1%}\n")
    for l in D.LABELS: say(f"  {l:4} found {avg(got == new, new == l):6.1%}   right when it says so {avg(got == new, got == l):6.1%}")
    say("")
    for p in sorted({o["process"] for o in O}): w = np.array([o["process"] == p for o in O]); say(f"  {p:10} {avg(got == new, w):6.1%}  ({w.sum()} moments)")
    say("")
    for a, b in ((0, 60), (60, 80), (80, 90), (90, 101)):
        w = (sure >= a) & (sure < b)
        if w.any(): say(f"  says {a:2} to {b - 1:3}% sure: right {avg(got == new, w):6.1%}  ({w.sum()} moments)")
    has = lambda S: np.array([[bool(re.search(p, x.lower())) for p in D.DETAIL.values()] for x in S]); true, g = has([o["text"] for o in O]), has([o["says"]["activity"] + " " + o["says"]["part"] for o in O])
    grp = np.array([D.SAME.get(D.rule(o["says"]["activity"]), D.rule(o["says"]["activity"])) == D.SAME.get(D.rule(o["text"]), D.rule(o["text"])) for o in O])
    say(f"\nSame group of action as the sheet {avg(grp):.1%} | details right {(g & true).sum() / max(1, g.sum()):.1%}, details found {(g & true).sum() / max(1, true.sum()):.1%}"); say("(The small model had learned the words of the sheets, this one has not, so its words differ more even when it is right. The final comparison is made by eye.)")
    say("\nTools it named:")
    for p in sorted({o["process"] for o in O}): say(f"  {p:10} " + ", ".join(f"{t} {n}x" for t, n in collections.Counter(o["says"]["tool"].lower().strip() for o in O if o["process"] == p).most_common(8)))
    say(f"\nMixed up most: " + ", ".join(f"{a} called {b} {n}x" for (a, b), n in collections.Counter((a, b) for a, b in zip(new, got) if a != b).most_common(4))); say("\nExamples (chosen at random):")
    for o in random.Random(0).sample(O, min(40, len(O))): say(f"  {o['video'][:30]:30} {int(o['at']) // 60}:{int(o['at']) % 60:02d} | sheet: {o['label']:4} {o['text'][:52]:52} | model: {o['says']['category']:4} {o['says']['activity'][:60]}")
    open(A.out + "/BIG_RESULTS.txt", "w", encoding="utf-8").write("\n".join(L)); print("\n".join(L))


if __name__ == "__main__":
    p = argparse.ArgumentParser(); p.add_argument("what", choices=["quick", "ask", "report"]); p.add_argument("program"); p.add_argument("model"); p.add_argument("eyes"); p.add_argument("out")
    p.add_argument("--sheets"); p.add_argument("--frames"); p.add_argument("--max", type=int, default=0); p.add_argument("--hours", type=float, default=9.5); A = p.parse_args(); os.makedirs(A.out, exist_ok=True)
    globals()[A.what](A)
