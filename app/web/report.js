"use strict";
// The report for the boss: one document, made to be printed or saved as PDF.
async function report(id) {
  const { job, result: res, areas, summary } = await api("jobs/" + id);
  if (!res) { location.hash = "#/"; return; }
  banner({ text: modelText(res.model) });
  const rows = res.rows, c = cycleOf(rows, res.cycle), s = sums(rows), groups = new Map(), open = rows.filter(toCheck).length, checked = rows.filter(r => r.checked).length;
  rows.forEach(r => { const name = r.kind || r.activity, k = r.label + "|" + name, g = groups.get(k) || { label: r.label, activity: name, n: 0, s: 0 }; g.n++; g.s += long(r); groups.set(k, g); });
  const tag = k => el("span", { class: "tag" }, el("i", { class: "key " + k }), k);
  const table = (heads, lines, name) => el("table", { class: name || "" }, el("thead", {}, el("tr", {}, heads.map(h => el("th", { class: h[1] || "" }, h[0])))), el("tbody", {}, lines.map(l => el("tr", {}, l.map((c, i) => el("td", { class: heads[i][1] || "" }, c))))));
  const quality = checked === rows.length ? "A person checked every step." : `The computer made this table. On videos it has not seen it picks the right category about ${Math.round(res.model.score)}% of the time. ${checked ? `A person checked ${checked} of the ${rows.length} steps. ` : "No step has been checked by a person yet. "}${open ? `${open} step${open > 1 ? "s are" : " is"} marked "check".` : ""}${res.model.seen ? " " + SEEN : ""}`;
  document.title = "Report - " + title(job);
  main.replaceChildren(
    el("div", { class: "head noprint paper" }, el("a", { class: "back", href: "#/job/" + id }, icon("back"), "Back to the steps"), el("div", { class: "acts" }, el("a", { class: "button", href: `api/jobs/${id}/excel` }, icon("down"), "Download Excel"), el("button", { type: "button", class: "primary", onclick: () => print() }, icon("page"), "Print or save as PDF"))),
    el("article", { class: "report paper" },
      el("header", {}, el("img", { src: "logo.png", alt: "" }), el("div", {}, el("h1", {}, title(job)), el("p", {}, `Work study from video \u00b7 ${job.process} \u00b7 ${new Date(job.added * 1000).toLocaleDateString([], { day: "numeric", month: "long", year: "numeric" })}`))),
      el("p", { class: "story" }, summary), figures(rows, c), lanes(rows, res.length, null, c),
      improvements(areas, rows, c),
      el("section", {}, el("h2", {}, "Where the time goes"), table([["Activity"], ["Category"], ["Times", "n"], ["Total (s)", "n"], ["Average (s)", "n"], ["Share of the video", "n"]], [...groups.values()].sort((a, b) => b.s - a.s).map(g => [g.activity, tag(g.label), String(g.n), g.s.toFixed(1), (g.s / g.n).toFixed(1), pct(g.s / s.all)]))),
      el("section", {}, el("h2", {}, "Step by step"), table([["#", "n"], ["Picture"], ["Time"], ["Seconds", "n"], ["Category"], ["Activity"]], rows.map((r, i) => [String(i + 1), el("img", { src: `api/jobs/${id}/step/${i}.jpg`, alt: "", onerror: e => e.target.remove() }), `${mmss(r.start)} to ${mmss(r.end)}`, long(r).toFixed(1), tag(r.label), el("span", {}, r.activity, toCheck(r) ? el("em", {}, "check") : null)]), "pics")),
      el("footer", {}, el("p", {}, el("b", {}, "How reliable this is. "), quality), el("p", {}, el("b", {}, "Categories. "), "VA: a tool works on the product. ENVA: needed for the job, but does not change the product, also moving material or the gun. NVA: away from the station, walking with empty hands, waiting, searching or idle."), el("p", {}, el("b", {}, "Cycle time. "), `Observed time is the whole video. The cycle runs from ${mmss(c.start)} to ${mmss(c.end)}, ${c.pieces} piece${c.pieces > 1 ? "s" : ""}, ${c.set ? "set by a person" : "suggested by the tool"}.`))));
}
