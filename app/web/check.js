"use strict";
// Checking with the engineer:  #/tally the score and the videos    #/check/<id> one step at a time    #/quick one step from every video in turn    #/rules what counts as VA, ENVA, NVA
// Uses el, fill, icon, api, toast, banner, mmss, pct, long, title, lanes, player, LABELS from app.js and PARTS from result.js.
const WHAT = { VA: "changes the product", ENVA: "needed, changes nothing, also moving material", NVA: "away, empty hands, waiting" };
const of = (a, b) => b ? pct(a / b) : "-";
const put = (path, data) => api(path, { method: "PUT", headers: { "Content-Type": "application/json" }, body: JSON.stringify(data) });
const progress = share => { const i = el("i"); i.style.width = share * 100 + "%"; return el("div", { class: "bar", "aria-hidden": "true" }, i); };

async function tallyPage() {
  const t = await api("tally"), a = t.all; banner(null); document.title = "Check with the engineer";
  const list = (videos, head, about) => videos.length ? el("section", { class: "sheet" }, el("h2", {}, head), el("p", { class: "muted" }, about), el("div", { class: "scroll" }, el("table", {},
    el("thead", {}, el("tr", {}, ["Video", "Work", "Steps checked", "Category right", "Name right", ""].map((h, i) => el("th", { class: i > 2 && i < 5 ? "n" : "" }, h)))),
    el("tbody", {}, videos.map(v => el("tr", {}, el("td", {}, el("a", { href: "#/check/" + v.id }, title(v)), v.checked && v.left_out ? el("small", {}, v.left_out + ", so it does not count in the score") : null), el("td", {}, v.process, el("small", {}, mmss(v.length))),
      el("td", {}, `${v.checked} of ${v.steps}`, progress(v.checked / v.steps)), el("td", { class: "n" }, of(v.category, v.seconds)), el("td", { class: "n" }, of(v.right, v.seconds)),
      el("td", { class: "n" }, el("a", { class: "button" + (v.checked < v.steps ? " primary" : ""), href: "#/check/" + v.id }, !v.checked ? "Check" : v.checked < v.steps ? "Go on" : "Look again")))))))) : null;
  const wrong = (head, heads, lines) => lines.length ? el("section", { class: "sheet" }, el("h2", {}, head), el("div", { class: "scroll" }, el("table", {}, el("thead", {}, el("tr", {}, heads.map((h, i) => el("th", { class: i > 1 ? "n" : "" }, h)))), el("tbody", {}, lines.map(l => el("tr", {}, l.map((c, i) => el("td", { class: i > 1 ? "n" : "" }, c)))))))) : null;
  const tag = k => el("span", { class: "tag" }, el("i", { class: "key " + k }), k);
  const give = k => t.spread ? `, give or take ${Math.round(t.spread[k] * 100)} points` : "";
  fill(main,
    el("div", { class: "head" }, el("div", {}, el("h1", {}, "Check with the engineer"), el("p", { class: "muted" }, "Watch a step together. If the tool is right, press Enter. If not, correct it. Every answer is saved at once.")),
      el("div", { class: "acts" }, el("a", { class: "button", href: "api/tally/excel" }, icon("down"), "Tally as Excel"), el("a", { class: "button", href: "api/tally/answers" }, icon("down"), "Answers for training"))),
    a.seconds ? el("section", { class: "figures four", "aria-label": "Score so far" }, [[of(a.category, a.seconds), "Category right" + give("category")], [of(a.right, a.seconds), "Name right" + give("right")], [of(a.partly, a.seconds), "Name partly right"], [String(a.checked), `Steps checked, ${mmss(a.seconds)} of video`]].map(([n, w]) => el("div", { class: "fig" }, el("b", {}, n), el("span", {}, w)))) : null,
    el("div", { class: "starts" },
      el("a", { href: "#/rules" }, el("b", {}, "1. Agree on the rules"), el("span", {}, "What counts as VA, ENVA and NVA. A decision works at once, for every video."), el("small", {}, `${t.decided} of ${t.decisions} decided`)),
      el("a", { href: "#/quick" }, el("b", {}, "2. Quick check"), el("span", {}, "One step from every team video in turn, picked by chance. This gives a fair score fastest."), el("small", {}, `${t.videos.filter(v => v.team).reduce((n, v) => n + v.checked, 0)} steps checked. 100 is a good start, 200 is better`))),
    list(t.videos.filter(v => v.team), "Team videos", "The tool had never seen these videos when it gave these answers, so the score is what you can expect on a new video. Here you can go through a whole video."),
    list(t.videos.filter(v => !v.team), "Videos you uploaded", "Corrections here also change the Excel and the report of that video."),
    wrong("Categories the tool mixes up", ["Tool said", "Engineer said", "Times", "Seconds"], t.swaps.map(s => [tag(s.said), tag(s.is_), String(s.times), String(Math.round(s.seconds))])),
    wrong("Names that were corrected", ["Tool said", "Engineer said", "", "Seconds"], t.names.map(s => [s.said, s.is_, s.partly ? "partly right" : "wrong", String(Math.round(s.seconds))])));
}

let answered = null, goBack = null;                             // the quick check: the step answered last, and the one to open again
async function quickPage() {
  const n = goBack || await api("tally/next"); goBack = null;
  if (!n.id) { location.hash = "#/tally"; toast("Every step of the team videos is checked"); return; }
  await checkPage(n.id, n);
}
let wanted = null;                                           // the long steps that the automatic check wants to be cut: { id, spots: [[from, to]] }
async function checkPage(id, quick) {
  const signal = page.signal, { job, result: res, tally: before } = await api("jobs/" + id);
  if (!res) { location.hash = "#/tally"; return; }
  const names = await api("names?process=" + encodeURIComponent(job.process)); if (signal.aborted) return;
  const length = res.length, { video, now, toggle, node: screen } = player(id, job, length);
  let focus = wanted && wanted.id === id ? wanted.spots : null; wanted = null;
  let rows = res.rows, only = !job.team && rows.some(toCheck), at = 0, score = before, was = "", over = false, leaving = false, text, again = 0, queue = Promise.resolve();
  const left = r => focus ? !r.checked && focus.some(([a, b]) => r.start > a - .05 && r.end < b + .05) : only ? toCheck(r) : !r.checked, [where, back_, next] = job.team ? ["#/tally", "All videos to check", "Next video"] : ["#/job/" + id, "Back to the result", "Open the result"];
  const undo = [], ask = el("div", { class: "ask" }), strip = el("div", { class: "panel" }), state = el("div", { class: "state-line", role: "status" });
  banner(res.model.seen ? { text: SEEN } : null); document.title = "Check - " + title(job);

  function save() {                                            // one after the other, always the whole table. If it fails, it is tried again until it works
    const body = JSON.parse(JSON.stringify(rows)); unsaved = true; clearTimeout(again);
    queue = queue.then(() => put(`jobs/${id}/rows`, body)).then(r => { score = r.tally; unsaved = false; if (leaving && !signal.aborted) show(); else drawState(); }, e => { toast("Not saved yet, trying again. " + e.message, true); clearTimeout(again); if (!signal.aborted) again = setTimeout(save, 2500); });
  }
  const remember = () => { undo.push(JSON.stringify([rows, at])); if (undo.length > 200) undo.shift(); };
  function change(what) {
    const r = rows[at]; if (Object.entries(what).every(([k, v]) => r[k] === v)) return;
    remember(); Object.assign(r, what, "kind" in r ? { kind: "" } : {}); unsaved = true; draw();      // the server finds the new general name
  }
  function open(k, play = true) {
    at = k; over = false; toastBox.hidden = true; was = JSON.stringify([rows[k].label, rows[k].activity]); video.currentTime = rows[k].start + .01; if (play) video.play().catch(() => {}); draw(); drawStrip();
  }
  function done() {
    if (leaving) return;
    const t = text.value.replace(/\s+/g, " ").trim(); if (t) change({ activity: t });
    remember(); const r = rows[at]; r.checked = true; names[r.label] = [r.activity, ...names[r.label].filter(n => n !== r.activity)];
    if (quick) { answered = { id, at, checked: quick.checked + 1 }; leaving = true; video.pause(); }
    save(); if (!quick) follow();
  }
  function follow() {                                             // the next step that needs an answer, or the end
    let k = rows.findIndex((x, q) => q > at && left(x)); if (k < 0) k = rows.findIndex(left);
    if (k >= 0) return open(k);
    const rest = rows.filter(r => !r.checked).length; over = true; video.pause(); drawStrip();
    fill(ask, el("h2", {}, rest ? "All marked steps are checked" : "All steps of this video are checked"), el("p", {}, "The Excel and the report of this video now use your answers."), el("div", { class: "acts" }, el("a", { class: "button primary", href: where }, next), rest ? el("button", { type: "button", onclick: () => { only = false; focus = null; drawState(); follow(); } }, `Check the other ${rest} too`) : null, el("a", { class: "button", href: `api/jobs/${id}/excel` }, icon("down"), "Download Excel"), el("button", { type: "button", onclick: () => open(0) }, "Look again")));
  }
  const here = () => Math.round(video.currentTime * 10) / 10;
  function cut() {
    const r = rows[at], t = here(); if (t < r.start + .5 || t > r.end - .5) return toast("Pause where the work changes, at least half a second inside the step. Then cut.", true);
    remember(); rows.splice(at, 1, { ...r, end: t, checked: false }, { ...r, start: t, checked: false }); save(); open(at);
  }
  function join() {
    const r = rows[at], n = rows[at + 1]; if (!n) return toast("This is the last step.", true);
    remember(); rows.splice(at, 2, { ...r, end: n.end, checked: false }); save(); open(at);
  }
  function border(k, name) {                                     // the border between step k and k + 1 moves to the moment on the screen
    const a = rows[k], b = rows[k + 1], t = here(); if (!a || !b) return toast(name === "start" ? "The first step starts with the video." : "The last step ends with the video.", true);
    if (t < a.start + .5 || t > b.end - .5) return toast("A step must be at least half a second long.", true);
    remember(); a.end = b.start = t; save(); draw(); drawStrip();
  }
  function back() { if (!undo.length) return toast("Nothing to undo"); const [r, k] = JSON.parse(undo.pop()); rows = r; save(); open(k); }
  const go = d => { if (quick && d < 0 && answered) { goBack = answered; answered = null; show(); } else if (rows[at + d]) open(at + d); };

  function draw() {
    const r = rows[at], changed = JSON.stringify([r.label, r.activity]) !== was, usual = [...((job.steps || {})[r.label] || []), ...(r.label === "ENVA" && job.steps && job.steps.NVA || [])], known = [...new Set([...usual, ...names[r.label], ...rows.filter(x => x.label === r.label).map(x => x.activity)])].filter(n => n !== r.activity).slice(0, Math.max(8, usual.length)), base = r.activity.split(": ")[0];
    const act = (name, key, f) => el("button", { type: "button", onclick: f }, name, el("kbd", {}, key));
    text = el("textarea", { rows: 1, maxLength: 200, value: r.activity, onkeydown: e => { if (e.key === "Enter") { e.preventDefault(); text.blur(); } if (e.key === "Escape") { text.value = r.activity; text.blur(); } }, onchange: () => { const t = text.value.replace(/\s+/g, " ").trim(); if (t) change({ activity: t }); } });
    fill(ask,
      el("div", { class: "when" }, el("b", {}, `Step ${at + 1} of ${rows.length}`), el("span", {}, `${mmss(r.start)} to ${mmss(r.end)}`), el("span", {}, `${long(r).toFixed(1)} s`), r.checked ? el("span", { class: "ok" }, icon("tick"), "Checked") : !job.team && toCheck(r) ? el("span", { class: "mark" }, howSure(r)) : null),
      el("label", {}, el("span", {}, "What happens here?", el("kbd", {}, "E")), text),
      el("div", { class: "picks" }, known.map(n => el("button", { type: "button", onclick: () => change({ activity: n }) }, n))),
      partsOf(job).length ? el("div", { class: "picks part" }, el("span", {}, "Part"), partsOf(job).map(p => el("button", { type: "button", "aria-pressed": String(r.activity.endsWith(": " + p)), onclick: () => change({ activity: r.activity.endsWith(": " + p) ? base : `${base}: ${p}` }) }, p))) : null,
      el("div", { class: "kinds", role: "group", "aria-label": "Category" }, LABELS.map((k, q) => el("button", { type: "button", "data-k": k, "aria-pressed": String(k === r.label), onclick: () => change({ label: k }) }, el("b", {}, el("i", { class: "key " + k }), k), el("kbd", {}, String(q + 1)), el("span", {}, WHAT[k])))),
      el("button", { type: "button", class: "primary next", onclick: done }, changed ? "Save, next step" : "Right, next step", el("kbd", {}, "Enter")),
      el("div", { class: "edits" }, act(quick && answered ? "Last answer" : "Back", "\u2190", () => go(-1)), act("Skip", "\u2192", () => go(1)), act("Cut here", "S", cut), act("Join with next", "J", join), act("Starts now", "[", () => border(at - 1, "start")), act("Ends now", "]", () => border(at, "end")), act("Undo", "Z", back)));
  }
  function drawState() {
    if (quick) return fill(state, progress(Math.min(1, quick.checked / 200)), el("span", {}, `Quick check: ${quick.checked} steps checked`), el("a", { href: "#/tally" }, "See the score"));
    const n = rows.filter(r => r.checked).length;
    fill(state, progress(n / rows.length), el("span", {}, `${n} of ${rows.length} steps checked`), job.team && score.seconds ? el("span", {}, "Tool so far: category ", el("b", {}, of(score.category, score.seconds)), " right, name ", el("b", {}, of(score.right, score.seconds)), " right") : null,
      job.team ? null : el("label", { class: "switch" }, el("input", { type: "checkbox", checked: only, onchange: e => { only = e.target.checked; focus = null; e.target.blur(); drawState(); follow(); } }), el("span"), `Only marked steps, ${rows.filter(toCheck).length} left`));
  }
  function drawStrip() {
    const box = lanes(rows, length, t => { const k = rows.findIndex(r => t >= r.start && t < r.end); if (k >= 0) open(k); }), c = el("b", { class: "cur" });
    c.style.left = rows[at].start / length * 100 + "%"; c.style.width = long(rows[at]) / length * 100 + "%"; box.querySelector(".lane").append(c);      // one frame around all three lanes
    box.querySelectorAll("u").forEach(u => { u.hidden = false; }); strip.replaceChildren(box);
  }
  (function tick() {                                             // the step plays again and again until it is answered
    if (signal.aborted) return;
    const r = rows[at], t = video.currentTime; now.textContent = mmss(t); strip.querySelectorAll("u").forEach(u => { u.style.left = Math.min(t / length, 1) * 100 + "%"; });
    if (!over && (!video.paused || video.ended) && (t >= r.end - .04 || t < r.start - .3)) { video.currentTime = r.start + .01; if (video.ended) video.play().catch(() => {}); }
    requestAnimationFrame(tick);
  })();
  main.addEventListener("click", e => { if (e.detail && document.activeElement.closest("button")) document.activeElement.blur(); }, { signal });      // after a mouse click, Enter means "next step" and does not press that button again
  addEventListener("keydown", e => {
    if (e.ctrlKey || e.metaKey || e.altKey || e.repeat || e.target.closest("textarea, input, select")) return;
    const k = e.key.toLowerCase(), kind = { 1: "VA", 2: "ENVA", 3: "NVA" }[k], todo = { enter: done, s: cut, j: join, "[": () => border(at - 1, "start"), "]": () => border(at, "end"), z: back, arrowleft: () => go(-1), arrowright: () => go(1), " ": toggle, e: () => { text.focus(); text.select(); } }[k];
    if ((k === "enter" || k === " ") && e.target.closest("a, button") || !ask.contains(text) && k !== " " && k !== "z") return;
    if (kind) change({ label: kind }); else if (todo) { e.preventDefault(); todo(); }
  }, { signal });

  main.replaceChildren(
    el("div", { class: "head" }, el("div", {}, el("a", { class: "back", href: where }, icon("back"), back_), el("h1", {}, title(job)), job.team ? el("a", { href: "#/job/" + id }, "Times and areas of improvement") : null), state),
    el("div", { class: "bench check" }, el("div", { class: "viewer" }, screen, strip, el("p", { class: "keys" }, "The step repeats until you answer.  ", el("kbd", {}, "Space"), " stop and play")), ask));
  drawState(); open(quick ? quick.at : Math.max(0, rows.findIndex(left)));
}

async function rulesPage() {
  const { rules, questions, answers } = await api("rules"); banner(null); document.title = "Rules - Check with the engineer";
  let queue = Promise.resolve(); const count = el("span", { class: "muted", role: "status" }), list = el("ol", { class: "rules" }), cases = el("ol", { class: "cases" });
  const save = () => { const body = JSON.parse(JSON.stringify(answers)); draw(); queue = queue.then(() => put("rules", body)).catch(e => toast(e.message, true)); };
  function draw() {
    count.textContent = `${Object.keys(answers.rules).length + Object.keys(answers.questions).length} of ${rules.length + questions.length} decided`;
    cases.replaceChildren(...questions.map(q => {
      const said = answers.questions[q.id], own = el("textarea", { rows: 1, maxLength: 500, placeholder: "Or write your own rule", "aria-label": "Your own rule for: " + q.case, value: said && said !== q.suggested ? said : "", onchange: () => { const t = own.value.trim(); if (t) answers.questions[q.id] = t; else delete answers.questions[q.id]; save(); } });
      return el("li", { class: said ? "decided" : "" }, el("h3", {}, q.case), el("p", { class: "muted" }, "In the sheets so far: " + q.did), el("button", { type: "button", "aria-pressed": String(said === q.suggested), onclick: () => { if (said === q.suggested) delete answers.questions[q.id]; else answers.questions[q.id] = q.suggested; save(); } }, icon("tick"), "Agree: " + q.suggested), own);
    }));
    list.replaceChildren(...rules.map(r => el("li", { class: answers.rules[r.id] ? "decided" : "" }, el("span", {}, r.what, r.label ? null : el("small", {}, "The sheets do not agree here")),
      el("div", { class: "seg", role: "group", "aria-label": r.what }, LABELS.map(k => el("button", { type: "button", "data-k": k, class: !answers.rules[r.id] && k === r.label ? "draft" : "", "aria-pressed": String(answers.rules[r.id] === k), onclick: () => { if (answers.rules[r.id] === k) delete answers.rules[r.id]; else answers.rules[r.id] = k; save(); } }, el("i", { class: "key " + k }), k))))));
  }
  main.replaceChildren(
    el("div", { class: "head" }, el("div", {}, el("a", { class: "back", href: "#/tally" }, icon("back"), "Check with the engineer"), el("h1", {}, "What counts as VA, ENVA and NVA"), el("p", { class: "muted" }, "The engineer decides. A decision counts at once for every step that nobody has checked, in old and new videos.")), count),
    el("section", { class: "sheet" }, el("h2", {}, "Cases where the sheets do not agree"), cases),
    el("section", { class: "sheet" }, el("div", { class: "between" }, el("div", {}, el("h2", {}, "Every activity"), el("p", { class: "muted" }, "The outlined category is the draft. Click it to agree, or click another one.")), el("button", { type: "button", onclick: () => { rules.forEach(r => { if (r.label && !answers.rules[r.id]) answers.rules[r.id] = r.label; }); save(); } }, icon("tick"), "Agree with the rest of the draft")), list));
  draw();
}
