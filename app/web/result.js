"use strict";
// The workbench: video and timeline stay in view, every step has a picture and can be corrected.
const PARTS = {                                              // words from the team's own sheets; one click adds the part to a step
  Carpentry: ["side rail", "end rail", "front panel", "base board", "batten", "frame"], Cladding: ["long edge", "short edge", "corner", "fabric", "back cloth", "panel"],
  Binding: ["binding strip", "bracket", "support bar", "panel"], Packing: ["foam", "carton", "corner protector", "panel", "top sheet", "seam"], Other: [] };

async function result(id) {
  const [answer, known] = await Promise.all([api("jobs/" + id), api("products")]), { job, result: res } = answer; let { areas, summary, check, pace, readings } = answer;
  if (!res) { location.hash = "#/"; return; }
  const rows = res.rows, first = JSON.stringify(rows), signal = page.signal;
  let active = -1, only = false, cyc = res.cycle || null, reel = null;          // reel: plays only some moments, one after another
  banner({ text: modelText(res.model) });

  // ---------------------------------------------------------------- video
  const { video, now, toggle, node: screen } = player(id, job, res.length);
  const again = async () => { try { await api(`jobs/${id}/again?turn=${job.turn}`, { method: "POST" }); location.hash = "#/"; } catch (e) { toast(e.message, true); } };
  const jump = (t, go = true, stay = false) => { if (!stay && reel) { reel = null; drawReel(); } video.currentTime = Math.max(0, Math.min(t, res.length - .05)); if (go) video.play().catch(() => {}); follow(); };
  (function tick() { if (signal.aborted) return; if (!video.paused) { follow(); roll(); } requestAnimationFrame(tick); })();
  video.addEventListener("seeked", follow);

  // ---------------------------------------------------------------- parts of the page that follow the rows
  const story = el("p", { class: "story" }), areaBox = el("div"), checkBox = el("section", { class: "autocheck", "aria-label": "Automatic check" });
  const top = el("div"), line = el("div"), cycleBox = el("div", { class: "cycle" }), reelBox = el("div", { class: "reel", role: "group", "aria-label": "Play only some moments" }), badge = el("div", { class: "badge", hidden: true }), count = el("p", { class: "count" }), list = el("ol", { class: "steps" }), bar = el("div", { class: "savebar", role: "region", "aria-label": "Unsaved corrections", hidden: true });
  const cards = rows.map((r, i) => card(r, i));

  function card(r, i) {
    const li = el("li", {}), seg = el("div", { class: "seg", role: "group", "aria-label": `Category of step ${i + 1}` }, LABELS.map(k => el("button", { type: "button", "data-k": k, onclick: () => set(i, { label: k }) }, el("i", { class: "key " + k }), k)));
    const text = el("textarea", { rows: 1, maxLength: 200, "aria-label": `Activity of step ${i + 1}`, value: r.activity, onfocus: () => select(i), onkeydown: e => { if (e.key === "Enter") { e.preventDefault(); text.blur(); } }, onchange: () => { const t = text.value.replace(/\s+/g, " ").trim(); if (t && t !== r.activity) set(i, { activity: t }); else text.value = r.activity; } });
    const tick = el("button", { type: "button", class: "tick", onclick: () => set(i, { checked: !r.checked }, true) }), sure = el("span", { class: "sure" });
    const pic = el("img", { src: `api/jobs/${id}/step/${i}.jpg`, alt: "", loading: "lazy", onerror: () => { pic.remove(); } });
    const parts = el("div", { class: "parts" }, partsOf(job).map(p => el("button", { type: "button", onclick: () => { const base = r.activity.split(": ")[0]; set(i, { activity: r.activity === `${base}: ${p}` ? base : `${base}: ${p}` }); } }, p)));
    li.append(el("button", { type: "button", class: "shot", "aria-label": `Play step ${i + 1} from ${mmss(r.start)}`, onclick: () => { select(i); jump(r.start); } }, pic, el("span", {}, icon("play"))),
      el("div", { class: "what" }, el("div", { class: "when" }, el("b", {}, String(i + 1)), el("span", {}, `${mmss(r.start)} to ${mmss(r.end)}`), el("span", { class: "secs" }, `${long(r).toFixed(1)} s`), sure), text, parts), el("div", { class: "side" }, seg, tick));
    li.addEventListener("click", e => { if (!e.target.closest("button, textarea")) { select(i); jump(r.start, false); } });
    li.paint = () => {
      li.className = (toCheck(r) ? "check " : "") + (i === active ? "on" : ""); seg.querySelectorAll("button").forEach(b => b.setAttribute("aria-pressed", String(b.dataset.k === r.label)));
      text.value = r.activity; sure.textContent = r.checked ? "Checked" : howSure(r); tick.replaceChildren(icon("tick"), r.checked ? "Checked" : "Mark checked"); tick.setAttribute("aria-pressed", String(r.checked));
      parts.querySelectorAll("button").forEach(b => b.setAttribute("aria-pressed", String(r.activity.endsWith(": " + b.textContent))));
    };
    li.paint(); return li;
  }
  function set(i, change, keep) { if (change.label && change.label !== rows[i].label && "kind" in rows[i]) change.kind = "";      // the server finds the new general name
    Object.assign(rows[i], keep ? {} : { checked: true }, change); cards[i].paint(); refresh(); }
  function select(i) { if (i === active) return; const was = active; active = i; if (cards[was]) cards[was].paint(); if (cards[i]) cards[i].paint(); }
  function refresh() {
    const open = rows.filter(toCheck).length, changed = JSON.stringify(rows) !== first; unsaved = changed;
    const c = cycleOf(rows, cyc); top.replaceChildren(figures(rows, c)); line.replaceChildren(lanes(rows, res.length, t => jump(t), c)); drawCycle(c); drawReel(); follow();
    count.replaceChildren(open ? `${open} of ${rows.length} steps are marked. Most mistakes are there, so check those.` : `All ${rows.length} steps are sure enough or checked.`);
    bar.hidden = !changed; if (changed) bar.replaceChildren(el("span", {}, "Your corrections are not saved yet"), el("button", { type: "button", class: "ghost", onclick: () => { Object.assign(rows, JSON.parse(first)); unsaved = false; show(); } }, "Undo all"), el("button", { type: "button", class: "primary", onclick: () => save() }, "Save corrections"));
    list.classList.toggle("only", only);
  }
  function follow() {
    const t = video.currentTime || 0, i = rows.findIndex(r => t >= r.start - .02 && t < r.end - .02); now.textContent = mmss(t);
    line.querySelectorAll("u").forEach(u => { u.hidden = false; u.style.left = Math.min(t / res.length, 1) * 100 + "%"; });
    if (i >= 0 && i !== active && (!video.paused || active < 0) && !list.contains(document.activeElement && document.activeElement.closest("textarea"))) {
      select(i); const c = cards[i], box = list.parentElement;
      if (!video.paused && box.scrollHeight > box.clientHeight) box.scrollTo({ top: c.offsetTop - box.clientHeight / 3, behavior: matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth" });
    }
  }
  async function save(quiet) {
    try { await api(`jobs/${id}/rows`, { method: "PUT", headers: { "Content-Type": "application/json" }, body: JSON.stringify(rows) }); unsaved = false; if (quiet) return true; toast("Saved. The Excel and the report now use your corrections."); await show(); return true; }
    catch (e) { toast(e.message, true); return false; }
  }
  let sending = Promise.resolve();
  async function setCycle(c) {                                   // the page follows at once and the video goes on playing, so that pieces can be marked while watching
    if (unsaved) { if (!await save(true)) return; const t = video.currentTime; try { await sendCycle(c); } catch (e) { toast(e.message, true); } await show(); const v = document.querySelector(".screen video"); if (v) v.currentTime = t; return; }
    cyc = c && c.marks && c.marks.length ? { ...c, end: c.marks[c.marks.length - 1], pieces: c.marks.length } : c; refresh();
    sending = sending.then(() => sendCycle(c)).catch(e => toast(e.message, true)).then(() => api("jobs/" + id)).then(d => { if (signal.aborted || !d.result) return; cyc = d.result.cycle || null; ({ areas, summary, check, pace, readings } = d); refresh(); drawWords(); }).catch(e => toast(e.message, true));
  }
  const sendCycle = c => api(`jobs/${id}/cycle`, { method: "PUT", headers: { "Content-Type": "application/json" }, body: JSON.stringify(c) });
  const here = () => Math.round(video.currentTime * 10) / 10;
  function pieceDone() {
    const { start, end, pieces, marks = [] } = cycleOf(rows, cyc), t = here(), all = [...marks, t].sort((a, b) => a - b), n = all.indexOf(t);
    if (t - (n ? all[n - 1] : start) < 1 || n + 1 < all.length && all[n + 1] - t < 1) return toast(t <= start ? "The cycle starts later. Press \"Starts here\" first." : "Every piece must take at least one second.", true);
    setCycle({ start, end, pieces, marks: all }); toast(`Piece ${n + 1} finished at ${mmss(t)}`);
  }
  function drawCycle(c) {
    const exact = t => `${mmss(Math.floor(t + 1e-6))}.${Math.round(t * 10) % 10}`, { start, end, pieces, marks = [] } = c, put = what => setCycle({ start, end, pieces, ...(marks.length ? { marks } : {}), ...what });
    const times = marks.map((m, i) => m - (i ? marks[i - 1] : start)), sure = readings && readings.times.length === marks.length ? readings : null;
    fill(cycleBox, el("div", {}, el("b", {}, marks.length ? `${marks.length} piece${marks.length > 1 ? "s" : ""}` : "One cycle"), el("span", {}, `${exact(start)} to ${exact(end)}`), el("small", {}, c.set ? "set by a person" : "suggested, please check")),
      el("button", { type: "button", onclick: () => put({ start: here() }) }, "Starts here"), marks.length ? null : el("button", { type: "button", onclick: () => put({ end: here() }) }, "Ends here"), el("button", { type: "button", class: "done", onclick: pieceDone }, icon("tick"), "Piece finished"),
      marks.length ? null : el("label", {}, "Pieces", el("input", { type: "number", min: 1, max: 99, value: pieces, onchange: e => put({ pieces: Number(e.target.value) }) })), c.set ? el("button", { type: "button", class: "quiet", onclick: () => setCycle(null) }, "Use the suggestion") : null,
      marks.length ? el("div", { class: "readings" }, times.map((t, i) => el("span", {}, el("button", { type: "button", "aria-label": `Play piece ${i + 1}`, onclick: () => jump(i ? marks[i - 1] : start) }, el("b", {}, String(i + 1)), ` ${t.toFixed(1)} s`), el("button", { type: "button", class: "off", "aria-label": `Remove the mark of piece ${i + 1}`, onclick: () => { const rest = marks.filter((_, q) => q !== i); setCycle(rest.length ? { start, end, pieces, marks: rest } : null); } }, "\u00d7")))) : null,
      sure ? el("p", {}, `Average ${sure.average.toFixed(1)} s per piece${marks.length > 1 ? `, from ${sure.low.toFixed(1)} to ${sure.high.toFixed(1)} s. A time study needs about ${sure.needed} piece${sure.needed > 1 ? "s" : ""} with this spread (95% confidence, 5% accuracy)${sure.needed > marks.length ? `, so film ${sure.needed - marks.length} more.` : ", so this is enough."}` : ". Mark more pieces for a better average."}`) : null);
  }
  // The words that follow the cycle: the summary, the areas and the automatic check
  function drawWords() {
    fill(story, summary, areas.length ? [" ", el("button", { type: "button", class: "link", onclick: () => document.getElementById("areas").scrollIntoView({ behavior: "smooth" }) }, `See the ${areas.length > 1 ? areas.length + " areas" : "area"} of improvement`)] : null);
    fill(areaBox, improvements(areas, rows, cycleOf(rows, cyc), t => { document.querySelector(".viewer").scrollIntoView({ block: "center" }); jump(t); }));
    checkBox.hidden = !check.length && !pace;
    fill(checkBox, el("div", {}, el("h2", {}, check.length ? `Automatic check: look at ${check.length} thing${check.length > 1 ? "s" : ""}` : "Automatic check: nothing special found"), pace ? el("p", { class: "muted" }, pace) : null),
      check.length ? el("ul", {}, check.map(q => el("li", {}, el("b", {}, q.title), el("p", {}, q.text), q.moments.length || q.kind === "long" ? el("div", { class: "moments" }, q.moments.map(([a, b]) => el("button", { type: "button", "aria-label": `Watch ${mmss(a)} to ${mmss(b)}`, onclick: () => { document.querySelector(".viewer").scrollIntoView({ block: "center" }); jump(a); } }, `${mmss(a)}-${mmss(b)}`)),
        q.kind === "long" ? el("button", { type: "button", class: "cutnow", onclick: async () => { if (unsaved && !await save()) return; wanted = { id, spots: q.moments }; location.hash = "#/check/" + id; } }, "Cut them now") : null) : null))) : null);
  }
  // Play only the lost time: every moment of one kind, one after another. Steps that touch each other are one moment
  const spots = f => rows.reduce((a, r) => { if (f(r)) { const z = a[a.length - 1]; if (z && Math.abs(z[1] - r.start) < .05) z[1] = r.end; else a.push([r.start, r.end]); } return a; }, []);
  function roll() {
    if (!reel || video.seeking || video.currentTime < reel.list[reel.at][1] - .04) return;
    if (++reel.at < reel.list.length) jump(reel.list[reel.at][0], true, true); else { video.pause(); reel = null; toast("That was the last moment."); }
    drawReel();
  }
  function drawReel() {
    const kinds = [["NVA", "NVA", r => r.label === "NVA"], ["ENVA", "ENVA", r => r.label === "ENVA"], ["check", "Marked steps", toCheck]].map(([k, name, f]) => ({ k, name, list: spots(f) })).filter(x => x.list.length);
    reelBox.hidden = !kinds.length;
    fill(reelBox, el("b", {}, "Play only"), kinds.map(x => el("button", { type: "button", "aria-pressed": String(!!reel && reel.k === x.k), onclick: () => { if (reel && reel.k === x.k) { reel = null; video.pause(); } else { reel = { ...x, at: 0 }; jump(x.list[0][0], true, true); } drawReel(); } },
      x.k === "check" ? null : el("i", { class: "key " + x.k }), x.name, el("small", {}, `${x.list.length}\u00d7, ${mmss(x.list.reduce((a, [b, e]) => a + e - b, 0))}`))));
    badge.hidden = !reel; if (reel) { const [a, b] = reel.list[reel.at]; fill(badge, reel.k === "check" ? null : el("i", { class: "key " + reel.k }), `${reel.name}  ${reel.at + 1} of ${reel.list.length}`, el("small", {}, `${mmss(a)} to ${mmss(b)}`)); }
  }
  async function setProduct(p) {
    if (unsaved && !await save(true)) return;
    try { await api(`jobs/${id}/product`, { method: "PUT", headers: { "Content-Type": "application/json" }, body: JSON.stringify(p) }); toast(p.product ? "Product saved. The steps name only its parts now." : "Product removed"); await show(); }
    catch (e) { toast(e.message, true); }
  }
  const go = where => async e => { if (!unsaved) return; e.preventDefault(); if (await save()) location.href = where; };

  addEventListener("keydown", e => {
    if (e.ctrlKey || e.metaKey || e.altKey || e.target.closest("textarea, input, select")) return;
    const k = { 1: "VA", 2: "ENVA", 3: "NVA" }[e.key], step = { ArrowDown: 1, ArrowUp: -1 }[e.key];
    if (e.key === " " && !e.target.closest("button, a")) { e.preventDefault(); toggle(); }
    else if (step) { e.preventDefault(); let i = active; do i += step; while (rows[i] && only && !toCheck(rows[i])); if (rows[i]) { select(i); jump(rows[i].start, false); cards[i].scrollIntoView({ block: "nearest" }); } }
    else if (k && rows[active]) set(active, { label: k });
    else if (e.key.toLowerCase() === "p" && !e.repeat) pieceDone();
    else if (e.key.toLowerCase() === "c" && rows[active]) set(active, { checked: !rows[active].checked }, true);
  }, { signal });

  list.append(...cards); screen.append(badge);
  fill(main,
    el("div", { class: "head" }, el("div", {}, el("a", { class: "back", href: "#/" }, icon("back"), "All videos"), el("h1", {}, title(job)), el("p", { class: "muted" }, `${job.process} \u00b7 ${mmss(res.length)} of video, analysed in ${mmss(res.seconds)}`)),
      el("div", { class: "acts" }, !res.model.words && res.model.why && !rows.some(r => r.checked) ? el("button", { type: "button", onclick: again }, "Add the detailed names") : null, el("a", { class: "button", href: "#/check/" + id, onclick: go("#/check/" + id) }, icon("tick"), "Check step by step"), el("a", { class: "button", href: "#/compare/" + id, onclick: go("#/compare/" + id) }, icon("compare"), "Compare"), el("a", { class: "button", href: "#/report/" + id, onclick: go("#/report/" + id) }, icon("page"), "Report"), el("a", { class: "button primary", href: `api/jobs/${id}/excel`, onclick: go(`api/jobs/${id}/excel`) }, icon("down"), "Download Excel"))),
    el("section", { class: "which", "aria-label": "Product" }, productFields(known, job, setProduct), el("p", {}, !job.product ? "Choose the product, so that the steps name only parts it really has." : (job.only || []).length ? "The models have never learned this product. Its part names come from this list, so please check the steps and the categories." : "")),
    top, story, checkBox,
    el("div", { class: "bench" },
      el("div", { class: "viewer" }, screen, el("div", { class: "panel" }, line, reelBox, cycleBox),
        el("p", { class: "keys" }, el("kbd", {}, "Space"), " play  ", el("kbd", {}, "\u2191"), el("kbd", {}, "\u2193"), " step  ", el("kbd", {}, "1"), el("kbd", {}, "2"), el("kbd", {}, "3"), " VA, ENVA, NVA  ", el("kbd", {}, "C"), " checked  ", el("kbd", {}, "P"), " piece finished")),
      el("section", { class: "worklist", "aria-label": "Steps" }, el("div", { class: "listhead" }, el("div", {}, el("h2", {}, "Steps"), count), el("label", { class: "switch" }, el("input", { type: "checkbox", onchange: e => { only = e.target.checked; refresh(); } }), el("span"), "Only marked steps")), el("div", { class: "scroller" }, list))),
    areaBox, bar);
  drawWords();
  refresh();
}
