"""The website: upload work videos, they are analysed one at a time on this computer, download the Excel and the report.

Start it with "START WEBSITE.bat" in the project folder, then open http://127.0.0.1:8770
Each video gets its own folder in app\\jobs: the video, job.json (state), result.json (rows, with corrections)
and first_result.json (what the computer said before anyone corrected it; useful for training later).
"""
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time
import uuid
from urllib.parse import urlsplit

from flask import Flask, Response, abort, jsonify, request, send_file

os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")    # numpy reserves 0.2 GB per program for threads that nothing here uses
HERE = os.path.dirname(os.path.abspath(__file__))
JOBS, WEB = os.path.join(HERE, "jobs"), os.path.join(HERE, "web")
sys.path.insert(0, os.path.join(HERE, "engine"))
import analyse as engine  # noqa: E402
import areas  # noqa: E402
import detail  # noqa: E402
import excel  # noqa: E402
import plan  # noqa: E402
import products  # noqa: E402
import rules as engineer  # noqa: E402
import selfcheck  # noqa: E402
import tally  # noqa: E402
import tools  # noqa: E402

PORT = int(os.environ.get("PORT", 8770))
HOSTS = {f"127.0.0.1:{PORT}", f"localhost:{PORT}"}
KINDS = {".mp4", ".mov", ".m4v", ".avi", ".mkv", ".webm"}
PROCESSES = {"Cladding", "Binding", "Packing", "Carpentry", "Other"}
LARGEST = 4 * 1024 ** 3
LABELS = {"VA", "ENVA", "NVA"}

app = Flask(__name__, static_folder=WEB, static_url_path="")
lock, wake = threading.RLock(), threading.Event()
running = {}                                             # job id -> process


def folder(i):
    if not re.fullmatch(r"[0-9a-f]{12}", i) or not os.path.isfile(os.path.join(JOBS, i, "job.json")):
        abort(404)
    return os.path.join(JOBS, i)


def load(path):
    with lock, open(path, encoding="utf-8") as f:          # with the lock: Windows cannot swap a file that is being read
        return json.load(f)


def save(path, data):
    with lock:                                           # write next to it, then swap: a crash never leaves half a file
        with open(path + ".new", "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False)
        for wait in (.05, .1, .2, .4, .8, 0):            # another program, such as the virus scanner, may hold the file for a moment
            try:
                return os.replace(path + ".new", path)
            except PermissionError:
                if not wait:
                    raise
                time.sleep(wait)


def change(i, **new):
    with lock:
        p = os.path.join(JOBS, i, "job.json")
        if os.path.exists(p):
            save(p, {**load(p), **new})


def all_jobs():
    with lock:
        found = [load(os.path.join(JOBS, i, "job.json")) for i in os.listdir(JOBS) if os.path.exists(os.path.join(JOBS, i, "job.json"))]
    return sorted(found, key=lambda j: j["added"])


# ---------------------------------------------------------------- the queue: one video at a time

def analyse(job):
    i, d, error = job["id"], os.path.join(JOBS, job["id"]), "The analysis stopped unexpectedly. Details are in log.txt in the job folder."
    change(i, state="running", step="Starting", share=0, error="", started=time.time())
    with open(os.path.join(d, "log.txt"), "w", encoding="utf-8") as log:
        p = subprocess.Popen([sys.executable, "-u", os.path.join(HERE, "engine", "analyse.py"), d], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace",
                             env={**os.environ, "PYTHONIOENCODING": "utf-8"}, creationflags=getattr(subprocess, "BELOW_NORMAL_PRIORITY_CLASS", 0) | getattr(subprocess, "CREATE_NO_WINDOW", 0))
        running[i] = p
        for line in p.stdout:
            log.write(line)
            try:
                k = json.loads(line)
            except ValueError:
                continue
            if isinstance(k, dict) and "error" in k:
                error = k["error"]
            elif isinstance(k, dict) and "share" in k:
                change(i, share=round(k["share"], 3), step=k["step"])
        code = p.wait()
        running.pop(i, None)
    if code == 0 and os.path.exists(os.path.join(d, "result.json")):
        shutil.copyfile(os.path.join(d, "result.json"), os.path.join(d, "first_result.json"))
        change(i, state="done", share=1, step="Done", finished=time.time())
    else:
        change(i, state="failed", step="", error=error)


def work():
    while True:
        job = next((j for j in all_jobs() if j["state"] == "waiting"), None)
        if job:
            try:
                analyse(job)
            except Exception as e:                       # one bad video must not stop the queue
                running.pop(job["id"], None)
                change(job["id"], state="failed", step="", error=str(e))
        else:
            wake.wait(5)
            wake.clear()


# ---------------------------------------------------------------- pages and data

@app.before_request
def only_this_site():
    """Other websites open in the same browser must not be able to use this one."""
    if request.host not in HOSTS:
        abort(403)
    origin = request.headers.get("Origin")
    if request.method not in ("GET", "HEAD") and origin and urlsplit(origin).netloc not in HOSTS:
        abort(403)


@app.after_request
def headers(r):
    r.headers["X-Content-Type-Options"] = "nosniff"
    r.headers["Content-Security-Policy"] = "default-src 'self'; style-src 'self' 'unsafe-inline'; media-src 'self' blob:; frame-ancestors 'none'"
    if request.path.startswith("/api/") or request.path.endswith((".html", ".js", ".css")) or request.path == "/":
        r.headers["Cache-Control"] = "no-store"
    return r


@app.errorhandler(400)
@app.errorhandler(404)
@app.errorhandler(409)
@app.errorhandler(413)
def problem(e):
    return jsonify(error=e.description), e.code


@app.get("/")
def home():
    return app.send_static_file("index.html")


@app.get("/api/jobs")
def jobs():
    model = next((n for n in ("final_model.pt", "test_model.pt") if os.path.exists(os.path.join(HERE, "..", "models", n))), None)
    found = [j for j in all_jobs()[::-1] if not j.get("team")]      # the team videos have their own page, "Check with the engineer"
    for j in found:                                      # enough of the result to draw its small timeline
        p = os.path.join(JOBS, j["id"], "result.json")
        if j["state"] == "done" and os.path.exists(p):
            r = load(p)
            j.update(length=r["length"], cycle=detail.times(r["rows"], detail.cycle(r["rows"], r.get("cycle")))["cycle"], seconds=r["seconds"], strip=[[x["start"], x["end"], x["label"]] for x in r["rows"]], open=sum(engine.doubtful(x, j["process"]) for x in r["rows"]))
    return jsonify(jobs=found, model=model)


@app.post("/api/jobs")
def add():
    """The video is the request body itself, written straight to disk."""
    name = os.path.basename(request.args.get("name", "").replace("\\", "/")).strip()[:150]
    kind, process, turn = os.path.splitext(name)[1].lower(), request.args.get("process", "Other"), request.args.get("turn", "")
    if kind not in KINDS:
        abort(400, "Please choose a video file (mp4, mov, m4v, avi, mkv or webm).")
    if process not in PROCESSES or turn not in ("", "left", "right"):
        abort(400, "Unknown process or turn.")
    size = request.content_length or 0
    if not 0 < size <= LARGEST:
        abort(413, "The video is empty or larger than 4 GB.")
    if shutil.disk_usage(JOBS).free < size + 2 * 1024 ** 3:
        abort(413, "Not enough free space on this computer.")
    i = uuid.uuid4().hex[:12]
    d = os.path.join(JOBS, i)
    os.makedirs(d)
    try:
        got = 0
        with open(os.path.join(d, "video" + kind), "wb") as f:
            while part := request.stream.read(1 << 20):
                f.write(part)
                got += len(part)
        if got != size:
            raise OSError("The upload was cut off. Please try again.")
    except OSError as e:
        shutil.rmtree(d, ignore_errors=True)
        abort(400, str(e))
    job = dict(id=i, name=name, process=process, turn=turn, state="waiting", share=0, step="", error="", added=time.time(), **product_of(request.args.get("product", ""), request.args.get("parts", "").split(",")))
    save(os.path.join(d, "job.json"), job)
    wake.set()
    return jsonify(job)


@app.get("/api/jobs/<i>")
def one(i):
    d = folder(i)
    r = os.path.join(d, "result.json")
    job = load(os.path.join(d, "job.json"))
    job["steps"] = products.catalogue().get(job.get("product"), {}).get("steps", {})      # usual steps to pick from, only for the page
    res = load(r) if job["state"] == "done" and os.path.exists(r) else None
    if not res:
        return jsonify(job=job, result=None)
    rows, c = res["rows"], detail.cycle(res["rows"], res.get("cycle"))
    found = [{**a, "facts": areas.sentence(a), "reason": areas.reason(a)} for a in areas.find(detail.inside(rows, c), job["process"], bool(job.get("only")))]
    text, score = detail.summary(rows, job["process"], c), tally.compare(first_rows(i, rows), rows)[0]
    for x in rows:
        x["differ"], x["tool"] = engine.differs(x, job["process"]), tools.doubt(x, job["process"])     # only for the page, not stored
    return jsonify(job=job, result=res, areas=found, summary=text, tally=score, check=selfcheck.look(rows, job, c), pace=selfcheck.pace(rows), readings=detail.readings(c))


# ---------------------------------------------------------------- products and their parts

def product_of(product, parts):
    """What is kept with a video: product, parts, and only = the parts again if the models never learned this product. New products and parts go into the list."""
    product, parts = products.clean(product, parts)
    if not product:
        return dict(product="", parts=[], only=[])
    with lock:
        known = products.catalogue()
        name = next((k for k in known if k.lower() == product.lower()), product)
        was = known.get(name, dict(parts=[], learned=False))
        parts = parts or was["parts"] or [name.lower()]
        if parts != was["parts"] or name not in known:
            known[name] = {**was, "parts": parts}
            save(products.FILE, known)
    return dict(product=name, parts=parts, only=[] if was["learned"] else parts)


@app.get("/api/products")
def all_products():
    return jsonify(products.catalogue())


@app.put("/api/jobs/<i>/product")
def set_product(i):
    """The product of a video that is already here: the words of all steps that nobody has checked follow at once."""
    d, new = folder(i), request.get_json(silent=True)
    if not isinstance(new, dict) or not isinstance(new.get("parts", []), list):
        abort(400, "The product is not complete.")
    with lock:
        job = load(os.path.join(d, "job.json"))
        if job["state"] != "done":
            abort(409, "Please wait until this video is finished.")
        change(i, **product_of(new.get("product", ""), new.get("parts", [])))
        job = load(os.path.join(d, "job.json"))
        for name in ("result.json", "first_result.json"):
            p = os.path.join(d, name)
            if os.path.exists(p):
                r = load(p)
                engineer.settle(r["rows"], job["process"], job["only"])
                save(p, r)
    return jsonify(ok=True)


@app.put("/api/jobs/<i>/cycle")
def set_cycle(i):
    """Start, end and number of pieces of the cycle, set by a person. marks = the moments when each piece was finished: then they give the end and the number.
    Nothing (null) = back to the suggestion of the tool."""
    p, new = os.path.join(folder(i), "result.json"), request.get_json(silent=True)
    if not os.path.exists(p):
        abort(409, "This video has no result yet.")
    with lock:
        old = load(p)
        old.pop("cycle", None)
        if new is not None:
            try:
                marks = [round(float(t), 1) for t in new.get("marks") or []]
                a, b, n = round(float(new["start"]), 1), marks[-1] if marks else round(float(new["end"]), 1), len(marks) or int(new["pieces"])
            except (TypeError, KeyError, ValueError, AttributeError):
                abort(400, "The cycle is not complete.")
            if any(y - x < .95 for x, y in zip([a, *marks], marks)):
                abort(400, "Every piece must take at least one second.")
            if not 0 <= a < b <= old["length"] + .2 or b - a < 1 or not 1 <= n <= 99:
                abort(400, "The cycle must start before it ends, inside the video, with 1 to 99 pieces.")
            old["cycle"] = dict(start=a, end=b, pieces=n, **({"marks": marks} if marks else {}))
        save(p, old)
    return jsonify(ok=True)


@app.put("/api/jobs/<i>/rows")
def correct(i):
    """Corrections made on the result page. The computer's first answer stays in first_result.json."""
    p = os.path.join(folder(i), "result.json")
    if not os.path.exists(p):
        abort(409, "This video has no result yet.")
    new, old, process = request.get_json(silent=True), load(p), load(os.path.join(folder(i), "job.json"))["process"]
    if not isinstance(new, list) or not 0 < len(new) <= 20000:
        abort(400, "No rows received.")
    rows, at, heard = [], 0.0, {(r["heard"], r["activity"]) for r in old["rows"] if "heard" in r}
    for r in new:
        try:
            a, b, label, text, sure = float(r["start"]), float(r["end"]), r["label"], " ".join(str(r["activity"]).split())[:200], float(r["sure"])
        except (TypeError, KeyError, ValueError):
            abort(400, "A row is not complete.")
        if label not in LABELS or not text or abs(a - at) > .05 or not b > a or not 0 <= sure <= 1:
            abort(400, "Rows must follow each other without gaps, each with a category and an activity.")
        rows.append(dict(start=round(a, 1), end=round(b, 1), label=label, activity=text, sure=sure, checked=bool(r.get("checked"))))
        if "kind" in r:                                  # empty after a person changed the category: find it from the words
            rows[-1]["kind"] = " ".join(str(r["kind"] or "").split())[:200] or engine.kind_of(text, label, process)
        if not rows[-1]["checked"] and (r.get("heard"), text) in heard:      # what the picture model said before a tool or part was corrected; gone when a person writes other words
            rows[-1]["heard"] = r["heard"]
        raw = r.get("raw")
        if not rows[-1]["checked"] and isinstance(raw, list) and len(raw) == 2 and raw[0] in LABELS:      # what the models said before the engineer's rule
            rows[-1]["raw"] = [raw[0], raw[1] and str(raw[1])[:200]]
            if r.get("rule") == "R28":
                rows[-1]["rule"] = "R28"
        at = b
    if abs(at - old["length"]) > .2:
        abort(400, "The rows do not reach the end of the video.")
    save(p, {**old, "rows": rows})
    return jsonify(ok=True, tally=tally.compare(first_rows(i, rows), rows)[0])


# ---------------------------------------------------------------- comparing videos, balancing the line

@app.get("/api/studies")
def studies():
    """Every finished video in numbers, newest first, and the line that was saved last."""
    found = [plan.study(j, load(p)) for j in all_jobs()[::-1] if j["state"] == "done" and os.path.exists(p := os.path.join(JOBS, j["id"], "result.json"))]
    p = os.path.join(JOBS, "line.json")
    return jsonify(studies=found, line=load(p) if os.path.exists(p) else None)


@app.put("/api/line")
def set_line():
    new = plan.clean_line(request.get_json(silent=True))
    if new is None:
        abort(400, "Please check the numbers of the line.")
    save(os.path.join(JOBS, "line.json"), new)
    return jsonify(ok=True)


# ---------------------------------------------------------------- checking with the engineer

def first_rows(i, otherwise):
    """What the computer said before anyone corrected it."""
    p = os.path.join(JOBS, i, "first_result.json")
    return load(p)["rows"] if os.path.exists(p) else otherwise


def finished():
    """[(job, first rows, rows now, did the tool learn from this video?)] of every finished video."""
    found = []
    for j in all_jobs():
        p = os.path.join(JOBS, j["id"], "result.json")
        if j["state"] == "done" and os.path.exists(p):
            r = load(p)
            found.append((j, first_rows(j["id"], r["rows"]), r["rows"], bool(r["model"].get("seen"))))
    return found


def decisions():
    with lock:
        return engineer.decisions()


@app.get("/api/tally")
def score():
    book, said = tally.rulebook(decisions()), decisions()
    return jsonify(**tally.overall(finished()), decided=len(said["rules"]) + len(said["questions"]), decisions=len(book["rules"]) + len(book["questions"]))


@app.get("/api/tally/next")
def next_step():
    return jsonify(tally.next_step(finished()))


@app.get("/api/names")
def names():
    """Names to pick from while checking: what people already wrote for this kind of work, then the general ones."""
    process = request.args.get("process", "")
    return jsonify(tally.names(process, [r for j, _, now, _ in finished() if j["process"] == process for r in now if r["checked"]]))


@app.get("/api/tally/excel")
def tally_sheet():
    r = Response(tally.workbook(finished(), decisions()), mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
    r.headers.set("Content-Disposition", "attachment", filename=f"Tool against engineer {time.strftime('%Y-%m-%d')}.xlsx")
    return r


@app.get("/api/tally/answers")
def answers():
    r = Response(json.dumps(tally.training(finished(), decisions(), time.strftime("%Y-%m-%d %H:%M")), ensure_ascii=False, indent=1), mimetype="application/json")
    r.headers.set("Content-Disposition", "attachment", filename="engineer_answers.json")
    return r


@app.get("/api/rules")
def rules():
    return jsonify(tally.rulebook(decisions()))


@app.put("/api/rules")
def decide():
    new = tally.clean_rules(request.get_json(silent=True))
    if new is None:
        abort(400, "These answers do not fit the rulebook.")
    with lock:                                           # the new rules count at once, for every video that is already here
        save(engineer.FILE, new)
        for j in all_jobs():
            for name in ("result.json", "first_result.json") if j["state"] == "done" else ():
                p = os.path.join(JOBS, j["id"], name)
                if os.path.exists(p):
                    was = load(p)
                    now = json.loads(json.dumps(was))
                    engineer.settle(now["rows"], j["process"], j.get("only"))
                    if now != was:
                        save(p, now)
    return jsonify(ok=True)


@app.post("/api/jobs/<i>/again")
def again(i):
    d = folder(i)
    if load(os.path.join(d, "job.json"))["state"] in ("waiting", "running"):
        abort(409, "This video is already in the queue.")
    turn = request.args.get("turn", "")
    if turn not in ("", "left", "right"):
        abort(400, "Unknown turn.")
    if os.path.exists(os.path.join(d, "result.json")):   # keep earlier corrections, never throw a person's work away
        os.replace(os.path.join(d, "result.json"), os.path.join(d, f"result_before_{int(time.time())}.json"))
    change(i, state="waiting", share=0, step="", error="", turn=turn)
    wake.set()
    return jsonify(ok=True)


@app.delete("/api/jobs/<i>")
def remove(i):
    d = folder(i)
    if i in running or load(os.path.join(d, "job.json"))["state"] == "running":
        abort(409, "This video is being analysed. Wait until it is finished.")
    with lock:
        shutil.rmtree(d, ignore_errors=True)
    return jsonify(ok=True)


@app.get("/api/jobs/<i>/video")
def video(i):
    d = folder(i)
    return send_file(next(os.path.join(d, n) for n in os.listdir(d) if n.startswith("video.")), conditional=True)


@app.get("/api/jobs/<i>/step/<int:n>.jpg")
def step(i, n):
    """The picture of step n (counted from 0)."""
    d = folder(i)
    r = os.path.join(d, "result.json")
    rows = load(r)["rows"] if os.path.exists(r) else []
    pic = detail.picture(d, load(os.path.join(d, "job.json")).get("turn", ""), rows[n]) if n < len(rows) else None
    return send_file(pic) if pic else abort(404, "No picture for this step.")


@app.get("/api/jobs/<i>/excel")
def sheet(i):
    d = folder(i)
    if not os.path.exists(os.path.join(d, "result.json")):
        abort(409, "This video has no result yet.")
    job = load(os.path.join(d, "job.json"))
    r = Response(excel.workbook(job, load(os.path.join(d, "result.json")), d), mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
    r.headers.set("Content-Disposition", "attachment", filename=re.sub(r'[^\w \-().]', "_", os.path.splitext(job["name"])[0], flags=re.ASCII) + ".xlsx")
    return r


if __name__ == "__main__":
    import socket
    from waitress import serve
    with socket.socket() as s:                           # a second copy would disturb the queue of the first
        if s.connect_ex(("127.0.0.1", PORT)) == 0:
            sys.exit(f"The website is already running. Open http://127.0.0.1:{PORT}")
    os.makedirs(JOBS, exist_ok=True)
    for j in all_jobs():                                 # the computer was switched off in the middle: do that video again
        if j["state"] == "running":
            change(j["id"], state="waiting", share=0, step="")
    threading.Thread(target=work, daemon=True).start()
    print(f"Open http://127.0.0.1:{PORT}   (close this window to stop the website)", flush=True)
    serve(app, host="127.0.0.1", port=PORT, threads=8, max_request_body_size=LARGEST + 1, channel_timeout=600)
