"use strict";
// Two pages for the engineer:  #/compare/<id>/<id> two videos side by side    #/line stations against the takt time
const secs = s => `${(Math.round(s * 10) / 10).toFixed(1)} s`;
const studyName = s => title(s) + (s.product ? ` (${s.product})` : "");
// A choice of videos, the own ones first, the team's 20 behind them
function pickVideo(studies, now, change, label, none) {
  const own = studies.filter(s => !s.team), team = studies.filter(s => s.team), opts = some => some.map(s => el("option", { value: s.id, selected: s.id === now }, `${title(s)} \u00b7 ${s.process} \u00b7 ${mmss(s.times.cycle)}`));
  return el("select", { "aria-label": label, onchange: e => change(e.target.value) }, el("option", { value: "", selected: !now }, none), own.length ? el("optgroup", { label: "Your videos" }, opts(own)) : null, team.length ? el("optgroup", { label: "Team videos" }, opts(team)) : null);
}
const legend = () => el("div", { class: "legend" }, LABELS.map(k => el("span", {}, el("i", { class: "key " + k }), k)));
function hint(node, head, lines) {                             // the small dark box next to the mouse
  node.addEventListener("mousemove", e => { tip.replaceChildren(el("b", {}, head), ...lines.map(l => el("span", {}, l))); tip.hidden = false; tip.style.left = Math.min(e.clientX + 12, innerWidth - tip.offsetWidth - 8) + "px"; tip.style.top = Math.min(e.clientY + 16, innerHeight - tip.offsetHeight - 8) + "px"; });
  node.addEventListener("mouseleave", () => { tip.hidden = true; });
  return node;
}

// ---------------------------------------------------------------- compare two videos
async function comparePage(a, b) {
  const { studies } = await api("studies"), signal = page.signal, find = i => studies.find(s => s.id === i), A = find(a), B = find(b);
  const go = (x, y) => { location.hash = "#/compare" + (x || y ? "/" + (x || y) : "") + (x && y ? "/" + y : ""); };
  const picks = el("div", { class: "pair picks2 noprint" }, el("label", {}, el("span", {}, "Before, or method A"), pickVideo(studies, A && a, v => go(v, B && b), "Before, or method A", "Choose a video")), el("label", {}, el("span", {}, "After, or method B"), pickVideo(studies, B && b, v => A ? go(a, v) : go(v), "After, or method B", "Choose a video")));
  const head = el("div", { class: "head" }, el("div", {}, el("h1", {}, "Compare two videos"), el("p", { class: "muted" }, "The same job before and after a change, or done in two ways. All times are for one piece.")),
    A && B ? el("div", { class: "acts noprint" }, el("button", { type: "button", onclick: () => go(b, a) }, icon("compare"), "Swap"), el("button", { type: "button", class: "primary", onclick: () => print() }, icon("page"), "Print or save as PDF")) : null);
  banner(null);
  if (!A || !B) { fill(main, head, picks, el("p", { class: "empty2" }, studies.length < 2 ? "Two finished videos are needed. Upload one more on the page Videos." : A ? "Now choose the second video." : "Choose two videos to see which steps became faster or slower.")); return; }
  if (a === b) { fill(main, head, picks, el("p", { class: "empty2" }, "This is the same video twice. Choose another one.")); return; }

  const d = B.times.cycle - A.times.cycle, same = Math.abs(d) < .5, share = Math.abs(d) / A.times.cycle, most = Math.max(A.times.cycle, B.times.cycle);
  // every kind of activity in both videos, the biggest change first
  const lines = new Map();
  [A, B].forEach((s, n) => s.kinds.forEach(k => { const key = k.label + "|" + k.name, l = lines.get(key) || { label: k.label, name: k.name, s: [0, 0], n: [0, 0] }; l.s[n] += k.seconds; l.n[n] += k.count; lines.set(key, l); }));
  const table = [...lines.values()].map(l => ({ ...l, d: l.s[1] - l.s[0] })).sort((x, y) => Math.abs(y.d) - Math.abs(x.d)), widest = Math.max(1, ...table.map(l => Math.abs(l.d)));
  const helped = table.filter(l => (d < 0 ? l.d < -.5 : l.d > .5)).slice(0, 2), low = s => s[0].toLowerCase() + s.slice(1);
  const verdict = same ? "Both take the same time per piece." : `B takes ${mmss(Math.abs(d))} ${d < 0 ? "less" : "more"} per piece${share >= 1 ? `, ${(B.times.cycle / A.times.cycle).toFixed(1)} times as long` : `: ${pct(share)} ${d < 0 ? "less" : "more"} time`}.`;
  const why = helped.length && !same ? `Most of it: ${helped.map(l => `${low(l.name)} (${l.d < 0 ? "\u2212" : "+"}${Math.round(Math.abs(l.d))} s)`).join(" and ")}.` : "";
  const warn = [A.process !== B.process ? `These are different kinds of work (${A.process} and ${B.process}), so the times do not say which method is better.` : A.product !== B.product && A.product && B.product ? `These are different products (${A.product} and ${B.product}).` : "",
    A.checked < A.steps || B.checked < B.steps ? "Not all steps have been checked by a person. Check both videos before you decide something with these numbers." : ""].filter(Boolean);

  // both videos, each from the start of its own cycle
  const seats = [A, B].map((s, n) => {
    const p = player(s.id, s, s.cycle.end - s.cycle.start), done = el("div", { class: "badge", hidden: true }, "Finished"); p.video.muted = n === 1; p.video.currentTime = s.cycle.start; p.node.append(done); p.node.querySelector(".controls").classList.add("small");
    return { s, p, done, node: el("div", { class: "seat" }, p.node, el("h2", {}, el("b", { class: "letter" }, "AB"[n]), el("a", { href: "#/job/" + s.id }, studyName(s))), el("p", { class: "muted" }, `${s.process} \u00b7 cycle ${mmss(s.cycle.start)} to ${mmss(s.cycle.end)} of the video${s.cycle.pieces > 1 ? `, ${s.cycle.pieces} pieces` : ""}`)) };
  });
  const both = el("button", { type: "button", class: "primary", onclick: () => {
    const on = seats.some(x => !x.p.video.paused); if (on) { seats.forEach(x => x.p.video.pause()); return; }
    if (seats.every(x => x.p.video.currentTime >= x.s.cycle.end - .1)) seats.forEach(x => { x.p.video.currentTime = x.s.cycle.start; });
    seats.forEach(x => { if (x.p.video.currentTime < x.s.cycle.end - .1) x.p.video.play().catch(() => {}); }); } }, icon("play"), "Play both");
  const back = el("button", { type: "button", onclick: () => seats.forEach(x => { x.p.video.currentTime = x.s.cycle.start; }) }, "Back to the start");
  const speed = el("button", { type: "button", "aria-label": "Speed of both", onclick: () => { const v = seats[0].p.video.playbackRate, w = v === 1 ? 2 : v === 2 ? 4 : 1; seats.forEach(x => { x.p.video.playbackRate = w; }); speed.textContent = w + "\u00d7"; } }, "1\u00d7");
  let playing = null;
  const bars = el("div", { class: "vs" }, seats.map((x, n) => {
    const t = x.s.times, box = el("div", { class: "track" }), bar = el("div", { class: "stack" }); x.mark = el("u"); bar.style.width = t.cycle / most * 100 + "%";
    LABELS.filter(k => t[k] > 0).forEach(k => { const i = el("i", { class: k }, t[k] / most * Math.min(innerWidth - 150, 1230) > 46 ? el("span", {}, mmss(t[k])) : null); i.style.flexGrow = t[k]; bar.append(hint(i, `${"AB"[n]}: ${k}`, [secs(t[k]), `${pct(t[k] / t.cycle)} of the cycle`])); });
    box.append(bar, x.mark); return [el("b", { class: "letter" }, "AB"[n]), box, el("b", { class: "sum" }, mmss(t.cycle))];
  }));
  const change = l => { const box = el("div", { class: "change", "aria-hidden": "true" }), i = el("i", { class: l.d < 0 ? "less" : "more" }); i.style.width = Math.abs(l.d) / widest * 50 + "%"; box.append(i); return box; };
  fill(main, head, picks,
    el("section", { class: "verdict" }, el("p", { class: "big" }, verdict), why ? el("p", {}, why) : null, warn.map(w => el("p", { class: "care" }, w))),
    el("section", { "aria-label": "Time per piece" }, bars, legend()),
    el("div", { class: "together noprint" }, both, back, speed), el("div", { class: "pair" }, seats.map(x => x.node)),
    el("section", { class: "obs" }, el("h2", {}, "What changed"), el("p", { class: "muted" }, "Seconds per piece for every kind of activity, the biggest change first."),
      el("div", { class: "tablebox" }, el("table", { class: "diff" }, el("thead", {}, el("tr", {}, el("th", {}, "Activity"), el("th", {}, "Category"), el("th", { class: "n" }, "A"), el("th", { class: "n" }, "B"), el("th", { class: "n" }, "Change"), el("th", {}, el("span", { class: "ends" }, el("span", {}, "B faster"), el("span", {}, "B slower"))))),
        el("tbody", {}, table.map(l => el("tr", {}, el("td", {}, l.name), el("td", {}, el("span", { class: "tag" }, el("i", { class: "key " + l.label }), l.label)), el("td", { class: "n" }, l.n[0] ? [secs(l.s[0]), el("small", {}, ` ${l.n[0]}\u00d7`)] : "\u2013"), el("td", { class: "n" }, l.n[1] ? [secs(l.s[1]), el("small", {}, ` ${l.n[1]}\u00d7`)] : "\u2013"), el("td", { class: "n" }, `${l.d < -.05 ? "\u2212" : l.d > .05 ? "+" : ""}${secs(Math.abs(l.d))}`), el("td", {}, change(l)))))))));
  (function run() { if (signal.aborted) return; for (const x of seats) { const v = x.p.video, t = v.currentTime, over = t >= x.s.cycle.end - .08; if (over && !v.paused) v.pause(); x.done.hidden = !over; x.p.now.textContent = mmss(Math.max(0, Math.min(t, x.s.cycle.end) - x.s.cycle.start)); x.mark.style.left = Math.min(1, Math.max(0, t - x.s.cycle.start) / x.s.cycle.pieces / most) * 100 + "%"; }
    const on = seats.some(x => !x.p.video.paused); if (on !== playing) { playing = on; both.replaceChildren(icon(on ? "pause" : "play"), on ? "Pause both" : "Play both"); } requestAnimationFrame(run); })();
}

// ---------------------------------------------------------------- the line against the takt time
// All sums of the page in one place. seconds = work on one piece at this station, people = how many do it side by side
function balance(line, studies) {
  const work = line.stations.map((s, i) => { const v = studies.find(x => x.id === s.job), all = v ? v.times.cycle : s.seconds || 0; return { ...s, name: s.name || `Station ${i + 1}`, video: v, all, own: all / s.people, lean: (v ? all - v.times.NVA : all) / s.people }; }).filter(s => s.all > 0);
  const takt = line.target && line.minutes ? line.minutes * 60 / line.target : 0, slow = work.length ? work.reduce((a, b) => b.own > a.own + 1e-9 ? b : a) : null, sum = work.reduce((a, s) => a + s.all, 0), people = work.reduce((a, s) => a + s.people, 0);
  work.forEach(s => { s.need = takt ? Math.max(1, Math.ceil(s.all / takt - 1e-9)) : 0; s.late = takt > 0 && s.own > takt + 1e-9; });
  const lean = Math.max(0, ...work.map(s => s.lean));
  return { work, takt, slow, sum, people, need: work.reduce((a, s) => a + s.need, 0), least: takt ? Math.ceil(sum / takt - 1e-9) : 0, output: slow && line.minutes ? Math.floor(line.minutes * 60 / slow.own + 1e-9) : 0, lean: lean && line.minutes ? Math.floor(line.minutes * 60 / lean + 1e-9) : 0, even: slow ? sum / (people * slow.own) : 0 };
}

async function linePage() {
  const { studies, line: kept } = await api("studies"), line = kept || { name: "", target: null, minutes: null, stations: [] }, result = el("div"), list = el("ol", { class: "stations" });
  banner(null);
  let saving = Promise.resolve();
  const keep = () => { draw(); const body = JSON.stringify({ ...line, stations: line.stations.map(s => { const v = studies.find(x => x.id === s.job); return { name: s.name, job: s.job, people: s.people, seconds: v ? v.times.cycle : s.seconds }; }) }); saving = saving.then(() => api("line", { method: "PUT", headers: { "Content-Type": "application/json" }, body })).catch(e => toast(e.message, true)); };
  const num = (e, low, high) => { const v = Number(e.target.value); if (e.target.value === "" || !(v >= low && v <= high)) { return null; } return v; };
  const top = el("div", { class: "goal" },
    el("label", {}, el("span", {}, "Pieces needed per shift"), el("input", { type: "number", min: 1, max: 1000000, step: 1, value: line.target || "", placeholder: "for example 200", onchange: e => { line.target = num(e, 1, 1e6); keep(); } })),
    el("label", {}, el("span", {}, "Working minutes per shift, without breaks"), el("input", { type: "number", min: 1, max: 1440, step: 1, value: line.minutes || "", placeholder: "for example 450", onchange: e => { line.minutes = num(e, 1, 1440); keep(); } })));

  function stations() {
    fill(list, line.stations.map((s, n) => {
      const v = studies.find(x => x.id === s.job), move = by => { const [x] = line.stations.splice(n, 1); line.stations.splice(n + by, 0, x); stations(); keep(); };
      return el("li", {}, el("b", { class: "letter" }, String(n + 1)),
        el("label", {}, el("span", {}, "Station"), el("input", { type: "text", maxLength: 80, value: s.name, placeholder: "name of the station", onchange: e => { s.name = e.target.value.trim(); keep(); } })),
        el("label", { class: "wide" }, el("span", {}, "Time from"), pickVideo(studies, v && s.job, i => { const x = studies.find(y => y.id === i); if (!s.name && x) s.name = title(x).slice(0, 80); s.job = i; stations(); keep(); }, `Video of station ${n + 1}`, "no video, typed time")),
        el("label", { class: "few" }, el("span", {}, "Seconds per piece"), el("input", { type: "number", min: .1, step: "any", disabled: !!v, value: v ? v.times.cycle.toFixed(1) : s.seconds || "", onchange: e => { s.seconds = num(e, .1, 1e6); keep(); } })),
        el("label", { class: "few" }, el("span", {}, "People side by side"), el("input", { type: "number", min: 1, max: 99, step: 1, value: s.people, onchange: e => { s.people = Math.round(num(e, 1, 99) || 1); e.target.value = s.people; keep(); } })),
        el("div", { class: "order" }, el("button", { type: "button", class: "quiet", disabled: !n, "aria-label": `Move station ${n + 1} up`, onclick: () => move(-1) }, "\u2191"), el("button", { type: "button", class: "quiet", disabled: n === line.stations.length - 1, "aria-label": `Move station ${n + 1} down`, onclick: () => move(1) }, "\u2193"), el("button", { type: "button", class: "quiet", "aria-label": `Remove station ${n + 1}`, onclick: () => { line.stations.splice(n, 1); stations(); keep(); } }, "Remove")));
    }));
  }
  const add = job => { line.stations.push({ name: job ? title(studies.find(s => s.id === job)).slice(0, 80) : "", job: job || "", seconds: null, people: 1 }); stations(); keep(); };

  function draw() {
    const b = balance(line, studies), { work, takt, slow } = b, name = s => s.name;
    if (!work.length) { fill(result, el("p", { class: "empty2" }, "Add the stations of your line. The time of each one comes from its video, or you type it.")); return; }
    const high = Math.max(takt, ...work.map(s => s.own)) * 1.12, fig = (t, text) => el("div", { class: "fig" }, el("b", {}, t), el("span", {}, text)), late = work.filter(s => s.late), loss = work.some(s => s.video && s.video.times.NVA > .5);
    const chart = el("div", { class: "yama" }), plot = el("div", { class: "plot" });
    work.forEach(s => {
      const col = el("div", { class: "col" }), bar = el("div", { class: "pile" + (s === slow ? " slow" : "") }); bar.style.height = s.own / high * 100 + "%";
      for (const [k, t] of s.video ? LABELS.map(k => [k, s.video.times[k]]).filter(x => x[1] > 0) : [["typed", s.all]]) { const i = el("i", { class: k }); i.style.flexGrow = t; bar.append(hint(i, name(s), [k === "typed" ? "typed time" : `${k}: ${secs(t)}`, `${secs(s.all)} per piece, ${s.people} ${s.people > 1 ? "people" : "person"}`])); }
      col.append(el("b", {}, secs(s.own)), bar); plot.append(col);
    });
    if (takt) { const t = el("div", { class: "takt" }, el("span", {}, `Takt ${secs(takt)}`)); t.style.bottom = takt / high * 100 + "%"; plot.append(t); }
    chart.append(plot, el("div", { class: "names" }, work.map(s => el("div", {}, el("span", {}, name(s)), el("small", {}, `${s.people} ${s.people > 1 ? "people" : "person"}`)))));
    const say = !takt ? "Type the pieces per shift and the working minutes to see the takt time." : late.length ? `The line does not reach the target: it makes about ${b.output} of ${line.target} pieces per shift. ${late.length > 1 ? "These stations are" : "This station is"} slower than the takt: ${late.map(name).join(", ")}.` : `The line reaches the target of ${line.target} pieces. ${name(slow)} sets the pace.`;
    fill(result, el("section", { class: "verdict" }, el("p", { class: "big" }, say), loss && line.minutes && b.lean > b.output ? el("p", {}, `Without the NVA time at the stations, the same people could make about ${b.lean} pieces per shift.`) : null),
      el("section", { class: "figures four" }, fig(takt ? secs(takt) : "\u2013", "Takt time: one piece must leave the line this often"), fig(secs(slow.own), `Slowest station: ${name(slow)}`), fig(takt ? `${b.people} \u2192 ${b.need}` : String(b.people), takt ? "People now, and needed for the target" : "People now"), fig(pct(b.even), "Line balance: 100% means nobody waits for the slowest station")),
      el("section", { class: "chart", "aria-label": "Time per piece at every station" }, el("h2", {}, "Time per piece at every station"), chart, el("div", { class: "legend" }, LABELS.map(k => el("span", {}, el("i", { class: "key " + k }), k)), work.some(s => !s.video) ? el("span", {}, el("i", { class: "key typed" }), "typed time") : null)),
      el("section", { class: "obs" }, el("h2", {}, "Station by station"), el("div", { class: "tablebox" }, el("table", {}, el("thead", {}, el("tr", {}, ["Station", "Work on one piece", "People", "One piece leaves every", takt ? "Room until the takt" : null, takt ? "People needed" : null].filter(Boolean).map((h, i) => el("th", { class: i ? "n" : "" }, h)))),
        el("tbody", {}, work.map(s => el("tr", { class: s.late ? "late" : "" }, el("td", {}, name(s), s === slow ? el("em", {}, "slowest") : null), el("td", { class: "n" }, secs(s.all)), el("td", { class: "n" }, String(s.people)), el("td", { class: "n" }, secs(s.own)), takt ? el("td", { class: "n" }, s.late ? `${secs(s.own - takt)} too slow` : secs(takt - s.own)) : null, takt ? el("td", { class: "n" }, String(s.need)) : null))))),
        takt ? el("p", { class: "note" }, `All work together is ${mmss(b.sum)} per piece. Divided by the takt time that is at least ${b.least} ${b.least > 1 ? "people" : "person"}, if the work could be shared perfectly between the stations.`) : null,
        el("p", { class: "note" }, "The times are what the videos show. There is no allowance for rest or breakdowns in them, so plan with some room. If two people work together on one piece, count them as one.")));
  }
  stations(); draw();
  fill(main, el("div", { class: "head" }, el("div", {}, el("h1", {}, "Line balance"), el("p", { class: "muted" }, "Can the line make what is needed, which station is too slow, and how many people does it take?")), el("div", { class: "acts noprint" }, el("button", { type: "button", class: "primary", onclick: () => print() }, icon("page"), "Print or save as PDF"))),
    top, el("section", { class: "build noprint" }, el("h2", {}, "Stations, in the order of the work"), list, el("div", { class: "together" }, pickVideo(studies, "", i => { if (i) add(i); addFrom.value = ""; }, "Add a station from a video", "Add a station from a video"), el("button", { type: "button", onclick: () => add("") }, "Add a station without a video"))), result);
  const addFrom = main.querySelector(".build .together select");
}
