"use strict";
// The first page: look at the video, say which job it is, start. Below it: every video as a card with its own timeline.
// Uses el, icon, api, toast, banner, mmss, pct, title from app.js.
const JOBS = [["Cladding", "Staple gun"], ["Carpentry", "Nail gun"], ["Binding", "Screws"], ["Packing", "Wrap, tape, box"]];
const guessJob = name => /clad/i.test(name) ? "Cladding" : /bind/i.test(name) ? "Binding" : /pack/i.test(name) ? "Packing" : /carp|mdf/i.test(name) ? "Carpentry" : "";
const aboutTime = s => s < 55 ? `about ${Math.max(10, Math.round(s / 10) * 10)} seconds` : `about ${Math.round(s / 60)} minute${Math.round(s / 60) > 1 ? "s" : ""}`;

function home() {
  const staged = [], thumbs = new Map(), cards = new Map();
  let known = {}; api("products").then(k => { known = k; staged.forEach(guess); if (staged.length) drawSide(); }, () => {});
  const guess = s => { if (s.product === undefined) { s.product = guessProduct(s.file.name, known); s.parts = s.product ? known[s.product].parts : []; } };
  let at = 0, busy = false, speed = 0;                       // speed = seconds of work per second of video, from finished videos
  const finder = el("div", { class: "finder" }), side = el("div", { class: "setup" }), reel = el("div", { class: "reel" }), list = el("div", { class: "cards" });
  const studio = el("section", { class: "studio", "aria-label": "New analysis" }, el("div", { class: "studio-in" }, el("div", {}, finder, reel), side));
  const heading = el("h2", { class: "shelf" }, "Your videos");
  main.replaceChildren(studio, heading, list);

  studio.addEventListener("dragover", e => { e.preventDefault(); studio.classList.add("over"); });
  studio.addEventListener("dragleave", e => { if (!studio.contains(e.relatedTarget)) studio.classList.remove("over"); });
  studio.addEventListener("drop", e => { e.preventDefault(); studio.classList.remove("over"); add([...e.dataTransfer.files]); });

  function add(files) {
    if (busy) return toast("Wait until the upload is finished", true);
    const good = files.filter(f => /\.(mp4|mov|m4v|avi|mkv|webm)$/i.test(f.name));
    if (good.length < files.length) toast("Only video files can be added: mp4, mov, m4v, avi, mkv or webm", true);
    if (!good.length) return;
    at = staged.length;
    good.forEach(f => { const job = guessJob(f.name); staged.push({ file: f, url: URL.createObjectURL(f), job, guessed: !!job, turn: "", length: 0 }); if (Object.keys(known).length) guess(staged.at(-1)); });
    draw();
  }
  const picker = () => { const i = el("input", { type: "file", multiple: true, accept: "video/*,.mkv,.avi", "aria-label": "Choose videos", onchange: () => { add([...i.files]); i.value = ""; } }); return i; };
  function drop(i) { const old = staged[i].url; setTimeout(() => URL.revokeObjectURL(old), 1000); staged.splice(i, 1); at = Math.max(0, Math.min(at, staged.length - 1)); }

  function draw() { drawFinder(); drawReel(); drawSide(); }

  function drawFinder() {
    const s = staged[at];
    finder.className = "finder" + (s ? " loaded" : "");
    if (!s) {
      finder.replaceChildren(el("label", { class: "empty" }, picker(), el("strong", {}, "Drop a work video here"), el("span", {}, "or click to choose. Film from the first touch of the first part until the finished piece is put away."), el("small", {}, "Up to 4 GB. It stays on this computer.")), el("div", { class: "marks", "aria-hidden": "true" }));
      return;
    }
    const v = el("video", { src: s.url + "#t=0.5", muted: true, preload: "metadata", playsInline: true }), stage = el("div", { class: "picture " + s.turn }, v);
    const time = el("span", {}, "00:00"), whole = el("span", {}, ""), scrub = el("input", { type: "range", min: 0, max: 1000, value: 0, "aria-label": "Look through the video", oninput: () => { v.currentTime = scrub.value / 1000 * v.duration; } });
    v.addEventListener("loadedmetadata", () => { s.length = v.duration; whole.textContent = mmss(v.duration); drawStart(); });
    v.addEventListener("timeupdate", () => { time.textContent = mmss(v.currentTime); scrub.value = v.currentTime / v.duration * 1000 || 0; });
    v.addEventListener("error", () => { stage.replaceChildren(el("p", {}, "No preview for this kind of video. It can still be analysed.")); scrub.disabled = true; });
    const turn = way => () => { s.turn = s.turn && s.turn !== way ? "" : way; stage.className = "picture " + s.turn; };      // the other way first brings it back upright
    finder.replaceChildren(stage,
      el("div", { class: "tools" }, el("button", { type: "button", onclick: turn("left") }, icon("left"), "Turn left"), el("button", { type: "button", onclick: turn("right") }, icon("right"), "Turn right")),
      el("div", { class: "ruler" }, time, scrub, whole));
  }

  function drawReel() {
    reel.hidden = !staged.length;
    reel.replaceChildren(...staged.map((s, i) => el("span", { class: "clip" + (i === at ? " on" : "") },
      el("button", { type: "button", title: s.file.name, "aria-pressed": String(i === at), onclick: () => { at = i; draw(); } }, s.file.name),
      el("button", { type: "button", class: "x", disabled: busy, "aria-label": "Remove " + s.file.name, onclick: () => { drop(i); draw(); } }, "\u00d7"))),
      el("label", { class: "more" }, picker(), "Add more"));
  }

  const start = el("button", { type: "button", class: "go", onclick: send }), hint = el("p", { class: "hint", role: "status" });
  function drawStart() {
    const open = staged.findIndex(s => !s.job), n = staged.length, length = staged.reduce((a, s) => a + s.length, 0);
    if (busy) return;
    start.disabled = !n || open >= 0; start.style.removeProperty("--done");
    start.textContent = n > 1 ? `Analyse ${n} videos` : "Analyse this video";
    hint.textContent = !n ? "Add a video to begin." : open >= 0 ? (n > 1 ? `Choose the job for ${staged[open].file.name}.` : "Choose the job to continue.") : speed && length ? `Takes ${aboutTime(length * speed)}. You can close this page meanwhile.` : "You can close this page while it works.";
  }
  function drawSide() {
    const s = staged[at];
    side.replaceChildren(...[el("h1", {}, "Which job is it?"), el("p", { class: "lead" }, s && s.guessed ? "Picked from the file name. Change it if it is wrong." : "It decides which tool is named in the Excel."),
      el("div", { class: "jobs", role: "radiogroup", "aria-label": "Job" }, JOBS.map(([job, tool]) => el("label", { class: "job" }, el("input", { type: "radio", name: "job", value: job, checked: !!s && s.job === job, disabled: !s || busy, onchange: () => { s.job = job; s.guessed = false; drawStart(); } }), icon(job), el("b", {}, job), el("span", {}, tool)))),
      el("label", { class: "other" }, el("input", { type: "radio", name: "job", value: "Other", checked: !!s && s.job === "Other", disabled: !s || busy, onchange: () => { s.job = "Other"; s.guessed = false; drawStart(); } }), " Another job (the tool is not named)"),
      s ? productFields(known, s, p => Object.assign(s, p), busy) : null, start, hint].filter(Boolean));
    drawStart();
  }

  async function send() {
    busy = true; drawReel(); side.querySelectorAll("input").forEach(i => { i.disabled = true; }); start.disabled = true;
    let failed = 0; const total = staged.length;
    for (let k = 1; staged.length > failed; k++) {
      const s = staged[failed];
      try {
        await new Promise((ok, no) => {
          const x = new XMLHttpRequest(); x.open("POST", "api/jobs?" + new URLSearchParams({ name: s.file.name, process: s.job, turn: s.turn, product: s.product || "", parts: (s.parts || []).join(",") }));
          x.upload.onprogress = e => { const p = pct(e.loaded / e.total); start.style.setProperty("--done", p); start.textContent = total > 1 ? `Uploading ${k} of ${total}: ${p}` : `Uploading ${p}`; };
          x.onload = () => { if (x.status === 200) return ok(); let m; try { m = JSON.parse(x.responseText).error; } catch { /* no message */ } no(new Error(m || "Upload failed.")); };
          x.onerror = () => no(new Error("Upload failed. Is the website still running?"));
          x.setRequestHeader("Content-Type", "application/octet-stream"); x.send(s.file);
        });
        drop(failed); refresh();
      } catch (e) { failed++; toast(`${s.file.name}: ${e.message}`, true); }
    }
    busy = false; at = 0; draw();
    if (total > failed) { toast(total - failed > 1 ? `${total - failed} videos are in the queue` : "The video is in the queue"); heading.scrollIntoView({ behavior: matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth" }); }
  }

  // ---------------------------------------------------------------- the videos
  const act = (path, options, done) => async () => { try { await api(path, options); toast(done); refresh(); } catch (e) { toast(e.message, true); } };
  function strip(j) {
    const s = { VA: 0, ENVA: 0, NVA: 0 }; j.strip.forEach(([a, b, k]) => { s[k] += b - a; });
    return el("div", { class: "result" }, el("div", { class: "strip", "aria-hidden": "true" }, j.strip.map(([a, b, k]) => { const i = el("i", { class: k }); i.style.flexGrow = b - a; return i; })),
      el("div", { class: "shares" }, Object.entries(s).map(([k, v]) => el("span", {}, el("i", { class: "key " + k }), `${k} ${pct(v / j.length)}`)), el("span", { class: "muted" }, `Observed ${mmss(j.length)}, cycle ${mmss(j.cycle)}`), j.open ? el("span", { class: "muted" }, `${j.open} to check`) : null));
  }
  function card(j, place) {
    if (!thumbs.has(j.id)) { const v = el("video", { src: `api/jobs/${j.id}/video#t=1`, muted: true, preload: "metadata", tabIndex: -1, "aria-hidden": "true" }); thumbs.set(j.id, el("div", { class: "thumb" }, v)); }
    const thumb = thumbs.get(j.id); thumb.className = "thumb " + j.turn; const done = j.state === "done";
    const added = new Date(j.added * 1000).toLocaleString([], { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" });
    return el("article", { class: "vcard" }, thumb, el("div", { class: "about" }, el("h3", {}, done ? el("a", { href: "#/job/" + j.id }, title(j)) : title(j)), el("p", { class: "muted" }, `${j.process} \u00b7 ${added}`),
      done && j.strip ? strip(j) : null,
      j.state === "running" ? el("div", {}, el("span", {}, `${j.step}, ${pct(j.share)}`), el("div", { class: "bar" }, el("i", { style: `width: ${j.share * 100}%` }))) : null,
      j.state === "waiting" ? el("span", { class: "state" }, place ? `Waiting, ${place} before it` : "Starting") : null,
      j.state === "failed" ? el("p", { class: "why" }, j.error) : null),
      el("div", { class: "do" }, done ? [el("a", { class: "button primary", href: "#/job/" + j.id }, "Open"), el("a", { class: "button", href: `api/jobs/${j.id}/excel` }, "Excel"), el("a", { class: "button", href: "#/report/" + j.id }, "Report")] : null,
        j.state === "failed" ? el("button", { onclick: act(`jobs/${j.id}/again?turn=${j.turn}`, { method: "POST" }, "Back in the queue") }, "Try again") : null,
        j.state !== "running" ? el("button", { class: "quiet", "aria-label": "Delete " + j.name, onclick: () => confirm(`Delete "${j.name}" and its result from this website?`) && act("jobs/" + j.id, { method: "DELETE" }, "Deleted")() }, "Delete") : null));
  }
  async function refresh() {
    clearTimeout(timer);
    try {
      const { jobs, model } = await api("jobs");
      if (!list.isConnected) return;
      banner(model === "final_model.pt" ? null : { text: model ? "Test model, until the Kaggle training is finished. Check every result before you use it." : "No trained model is installed yet, so videos cannot be analysed. Put final_model.pt into the models folder." });
      const rates = jobs.filter(j => j.seconds && j.length > 20).map(j => j.seconds / j.length).sort((a, b) => a - b), was = speed;
      speed = rates.length ? rates[rates.length >> 1] : 0; if (speed !== was) drawStart();
      heading.hidden = !jobs.length;
      const line = jobs.filter(j => j.state === "waiting" || j.state === "running").reverse().map(j => j.id), nodes = [];
      for (const j of jobs) {                                 // only cards that changed are drawn again, so the pictures do not flicker
        const place = line.indexOf(j.id), key = JSON.stringify([j, place]); let c = cards.get(j.id);
        if (!c || c.key !== key) { const n = card(j, place); if (c) c.node.replaceWith(n); c = { key, node: n }; cards.set(j.id, c); }
        nodes.push(c.node);
      }
      if (nodes.length !== list.children.length || nodes.some((n, i) => list.children[i] !== n)) list.replaceChildren(...nodes);
    } catch (e) { toast(e.message, true); }
    if (list.isConnected) timer = setTimeout(refresh, 2000);
  }
  draw(); refresh();
}
