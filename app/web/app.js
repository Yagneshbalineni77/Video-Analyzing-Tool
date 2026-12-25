"use strict";
// Shared pieces and the switch between pages:  #/ upload.js    #/job/<id> result.js    #/report/<id> report.js    #/tally, #/check/<id>, #/quick, #/rules check.js    #/compare/<id>/<id>, #/line plan.js
const LABELS = ["VA", "ENVA", "NVA"], SURE = 0.5;
const MEANS = { VA: "value added", ENVA: "essential, no value added", NVA: "non value added" };
const main = document.getElementById("main"), tip = document.getElementById("tip"), toastBox = document.getElementById("toast");
let timer = 0, unsaved = false, shown = location.hash, page = new AbortController();      // page: ends the listeners of the page we leave

// el("p", {class: "x", onclick: f}, "text", child): text is always set as text, never as HTML. Empty parts (null, false) are left out.
const real = kids => kids.flat(2).filter(x => x !== null && x !== undefined && x !== false);
const fill = (node, ...kids) => node.replaceChildren(...real(kids));
function el(tag, props = {}, ...kids) {
  const e = document.createElement(tag);
  for (const [k, v] of Object.entries(props)) {
    if (k.startsWith("on")) e.addEventListener(k.slice(2), v);
    else if (k in e && k !== "list") e[k] = v;
    else if (k === "class") e.className = v;
    else e.setAttribute(k, v);
  }
  e.append(...real(kids));
  return e;
}
function icon(name) {
  const s = document.createElementNS("http://www.w3.org/2000/svg", "svg"), u = document.createElementNS("http://www.w3.org/2000/svg", "use");
  s.setAttribute("aria-hidden", "true"); u.setAttribute("href", "#i-" + name.toLowerCase()); s.append(u); return s;
}
const mmss = s => { s = Math.floor(s + 0.5); return String(Math.floor(s / 60)).padStart(2, "0") + ":" + String(s % 60).padStart(2, "0"); };
const pct = x => Math.round(x * 100) + "%";
const howSure = r => r.checked ? "Checked by a person" : r.tool ? "The tool is not certain" : r.differ ? "The two models do not agree" : Math.floor(r.sure * 100 + 1e-6) + "% sure";      // rounded down, so 49.5% does not look like the 50% limit
const long = r => r.end - r.start;
const toCheck = r => !r.checked && (r.tool || r.differ || r.sure < SURE);
const title = job => job.name.replace(/\.[^.]+$/, "").replace(/\s+/g, " ");

// The product of a video and its parts: only these parts are named in the steps, and they are the buttons to pick from.
const partsOf = job => job.parts && job.parts.length ? job.parts : PARTS[job.process] || [];
const flat = s => s.toLowerCase().replace(/[^a-z]/g, "");
function guessProduct(name, known) {                          // from the file name: "handle bar assembly 2.mp4" -> "Chair handle bar"
  let best = "", long = 3;
  for (const [k, p] of Object.entries(known)) for (const w of [k.split(",")[0].replace(/^(chair|bed) /i, ""), p.parts[0]]) if (flat(w).length > long && flat(name).includes(flat(w)) && !(p.learned && w === p.parts[0])) { best = k; long = flat(w).length; }
  return best;
}
function productFields(known, now, change, off) {
  const send = () => change({ product: name.value.trim(), parts: name.value.trim() ? parts.value.split(",").map(s => s.trim()).filter(Boolean) : [] });
  const parts = el("input", { type: "text", maxLength: 900, disabled: !!off, value: (now.parts || []).join(", "), placeholder: "main piece first, then the others", onchange: send });
  const name = el("input", { type: "text", list: "products", maxLength: 60, disabled: !!off, value: now.product || "", placeholder: "choose or type a new one", autocomplete: "off", onchange: () => { const k = Object.keys(known).find(x => x.toLowerCase() === name.value.trim().toLowerCase()); parts.value = k ? known[k].parts.join(", ") : ""; send(); } });
  return el("div", { class: "product" }, el("datalist", { id: "products" }, Object.keys(known).map(k => el("option", { value: k }))), el("label", {}, "Product", name), el("label", { class: "wide" }, "Its parts, with commas", parts));
}

function toast(text, bad) {
  toastBox.textContent = text; toastBox.className = bad ? "bad" : ""; toastBox.hidden = false;
  clearTimeout(toast.t); toast.t = setTimeout(() => { toastBox.hidden = true; }, bad ? 7000 : 3000);
}
async function api(path, options) {
  let r;
  try { r = await fetch("api/" + path, options); } catch { throw new Error("The website is not running. Start it again with START WEBSITE."); }
  const data = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(data.error || "Something went wrong.");
  return data;
}
function banner(note) { const b = document.getElementById("banner"); b.hidden = !note || !note.text; b.textContent = note ? note.text : ""; }
const SEEN = "This video was used to train the model, so this result looks better than one for a new video.";
const modelText = m => m.seen ? SEEN : m.test ? `Test model: right about ${Math.round(m.score)}% of the time on videos it has not seen. Check the rows before you use them.` : m.why || "";

function sums(rows) {
  const s = { VA: 0, ENVA: 0, NVA: 0 };
  rows.forEach(r => { s[r.label] += long(r); });
  return { ...s, all: s.VA + s.ENVA + s.NVA };
}
// One cycle: what a person has set, or the suggestion: from the first to the last step with work. The same as detail.py
function cycleOf(rows, said) {
  if (said) return { ...said, set: true };
  const work = rows.filter(r => r.label !== "NVA"), w = work.length ? work : rows;
  return { start: w[0].start, end: w[w.length - 1].end, pieces: 1, set: false };
}
const inside = (rows, c) => rows.map(r => ({ ...r, start: Math.max(r.start, c.start), end: Math.min(r.end, c.end) })).filter(r => long(r) > .04);
// The headline numbers: observed time (the whole video), cycle time per piece, and one bar that adds up to the cycle
function figures(rows, c) {
  const s = sums(inside(rows, c)), n = c.pieces, fig = (t, name) => el("div", { class: "fig" }, el("b", {}, mmss(t)), el("span", {}, name));
  return el("section", { class: "figures", "aria-label": "Totals" },
    fig(rows[rows.length - 1].end, "Observed time"), fig(s.all / n, n > 1 ? "Cycle time per piece" : "Cycle time"), fig((s.VA + s.ENVA) / n, "Cycle without NVA"),
    el("div", { class: "split" }, el("div", { class: "splitbar", "aria-hidden": "true" }, LABELS.filter(k => s[k] > 0).map(k => { const i = el("i", { class: k }); i.style.flexGrow = s[k]; return i; })),
      el("dl", {}, LABELS.map(k => el("div", {}, el("dt", {}, el("i", { class: "key " + k }), k, el("small", {}, MEANS[k])), el("dd", {}, pct(s.all ? s[k] / s.all : 0), el("small", {}, mmss(s[k] / n))))))));
}
// Areas of improvement, most time lost first. jump = play that moment
function improvements(areas, rows, c, jump) {
  if (!areas.length) return null;
  const now = sums(inside(rows, c)).all / c.pieces, best = Math.max(0, now - areas.reduce((a, x) => a + x.save, 0) / c.pieces);
  return el("section", { class: "obs", id: "areas" }, el("h2", {}, "Areas of improvement"),
    el("p", { class: "muted" }, `Most time lost first. If all of it is solved, one cycle could at best go from ${mmss(now)} to ${mmss(best)}. The times are counted from the steps; the suggestions are ideas to check on the floor.`),
    el("ol", { class: "areas" }, areas.map(a => el("li", {},
      el("div", { class: "lost-time" }, el("b", {}, `${Math.round(a.seconds)} s`), el("span", {}, `${pct(a.share)} of the cycle`), el("span", {}, el("i", { class: "key " + a.label }), a.label)),
      el("div", {}, el("h3", {}, a.title), el("p", { class: "muted" }, a.facts),
        el("div", { class: "moments" }, a.moments.map(([x, y]) => jump ? el("button", { type: "button", "aria-label": `Watch ${mmss(x)} to ${mmss(y)}`, onclick: () => jump(x) }, `${mmss(x)}-${mmss(y)}`) : el("span", {}, `${mmss(x)}-${mmss(y)}`)), a.more ? el("span", { class: "muted" }, `and ${a.more} more`) : null),
        a.parts.map(x => el("p", { class: "idea" }, a.parts.length > 1 ? el("b", {}, x.title + ": ") : null, x.idea))),
      el("div", { class: "save" }, a.save >= 1 ? [el("b", {}, `up to ${Math.round(a.save)} s less`), el("span", {}, a.reason)] : el("span", {}, "No saving counted: " + a.reason))))));
}// One lane per category, so it can be read without telling the colours apart
function lanes(rows, length, jump, c) {
  const box = el("div", { class: "lanes" }), s = sums(rows), at = x => (x / length * 100) + "%";
  for (const k of LABELS) {
    const lane = el("div", { class: "lane", role: "img", "aria-label": `${k}: ${pct(s[k] / s.all)} of the video. The list of steps has every moment.` });
    rows.filter(r => r.label === k).forEach(r => {
      const i = el("i", { class: k }); i.style.left = at(r.start); i.style.width = at(long(r));
      i.addEventListener("mousemove", e => {
        tip.replaceChildren(el("b", {}, `${mmss(r.start)} to ${mmss(r.end)}  ${k}`), el("span", {}, r.activity), el("small", {}, howSure(r))); tip.hidden = false;
        tip.style.left = Math.min(e.clientX + 12, innerWidth - tip.offsetWidth - 8) + "px"; tip.style.top = Math.min(e.clientY + 16, innerHeight - tip.offsetHeight - 8) + "px";
      });
      i.addEventListener("mouseleave", () => { tip.hidden = true; });
      lane.append(i);
    });
    if (jump) lane.addEventListener("click", e => { const q = lane.getBoundingClientRect(); jump((e.clientX - q.left) / q.width * length); });
    if (c) for (const [a, b] of [[0, c.start], [c.end, length]]) if (b - a > .1) { const q = el("s", { "aria-hidden": "true" }); q.style.left = at(a); q.style.width = at(b - a); lane.append(q); }      // outside the cycle
    if (c && c.marks) for (const m of c.marks) { const q = el("em", { "aria-hidden": "true" }); q.style.left = at(m); lane.append(q); }      // a piece is finished
    lane.append(el("u", { hidden: true }));
    box.append(el("span", {}, k), lane);
  }
  const step = [5, 10, 15, 30, 60, 120, 300, 600, 1200, 1800].find(q => length / q <= 6) || 3600, ticks = el("div", { class: "ticks" });
  for (let t = 0; t <= length; t += step) { const m = el("span", {}, mmss(t)); m.style.left = at(t); if (t / length < .95) ticks.append(m); }
  box.append(el("span"), ticks);
  return box;
}

// The video with its buttons, turned upright. For the steps page and the checking page.
function player(id, job, length) {
  const video = el("video", { preload: "metadata", playsInline: true, src: `api/jobs/${id}/video` }), picture = el("div", { class: "picture " + (job.turn || "") }, video), toggle = () => video.paused ? video.play().catch(() => {}) : video.pause();
  const now = el("span", {}, "00:00"), play = el("button", { type: "button", class: "play", "aria-label": "Play", onclick: () => toggle() }, icon("play")), rate = el("button", { type: "button", class: "rate", "aria-label": "Speed", onclick: () => { video.playbackRate = video.playbackRate === 1 ? 2 : video.playbackRate === 2 ? .5 : 1; rate.textContent = video.playbackRate + "\u00d7"; } }, "1\u00d7");
  const sound = el("button", { type: "button", "aria-label": "Sound off", onclick: () => { video.muted = !video.muted; sound.replaceChildren(icon(video.muted ? "mute" : "sound")); sound.setAttribute("aria-label", video.muted ? "Sound on" : "Sound off"); } }, icon("sound"));
  video.addEventListener("click", toggle);
  for (const e of ["play", "pause"]) video.addEventListener(e, () => { play.replaceChildren(icon(video.paused ? "play" : "pause")); play.setAttribute("aria-label", video.paused ? "Play" : "Pause"); });
  video.addEventListener("error", () => { picture.replaceChildren(el("p", {}, "This browser cannot play this kind of video. The analysis is not affected.")); });
  return { video, now, toggle, node: el("div", { class: "screen" }, picture, el("div", { class: "controls" }, play, el("span", { class: "clock" }, now, " / ", mmss(length)), rate, sound)) };
}

async function show() {
  if (unsaved && location.hash !== shown) {
    if (!confirm("Your corrections are not saved. Leave this page anyway?")) { history.replaceState(null, "", shown || "#/"); return; }
    unsaved = false;
  }
  shown = location.hash; page.abort(); page = new AbortController(); clearTimeout(timer); tip.hidden = true; document.title = "Video Activity Analysis";
  const [, where, id] = location.hash.match(/^#\/(job|report|check)\/([0-9a-f]{12})$/) || location.hash.match(/^#\/(tally|rules|quick|compare|line)$/) || [], both = location.hash.match(/^#\/compare\/([0-9a-f]{12})(?:\/([0-9a-f]{12}))?$/);
  document.body.dataset.page = both ? "compare" : where === "quick" ? "check" : where || "home";
  try { await (both || where === "compare" ? comparePage(both && both[1], both && both[2]) : where === "line" ? linePage() : where === "job" ? result(id) : where === "report" ? report(id) : where === "check" ? checkPage(id) : where === "quick" ? quickPage() : where === "tally" ? tallyPage() : where === "rules" ? rulesPage() : home()); scrollTo(0, 0); }
  catch (e) { main.replaceChildren(el("div", { class: "lost" }, el("h1", {}, "This page could not be opened"), el("p", {}, e.message), el("a", { class: "button", href: "#/" }, "Back to all videos"))); }
}
addEventListener("hashchange", show);
addEventListener("beforeunload", e => { if (unsaved) e.preventDefault(); });
show();
