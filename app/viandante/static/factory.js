// The page of the factory. The server keeps everything: here there is only what
// is on screen (view), drawn again from its answer at every change.

const TABS = { personaggio: "Personaggi", nemico: "Nemici", ambiente: "Ambienti", palco: "Palco" };
const INVENT = { personaggio: "Inventa un personaggio", nemico: "Inventa un nemico", ambiente: "Inventa un ambiente" };
const START = { personaggio: "È lui", nemico: "È lui", ambiente: "È questo" };
const BASE = { personaggio: "riposo", nemico: "riposo", ambiente: "insieme" };
const API = "/api/viandante";
// How much each layer follows the finger: near things move more than far ones.
const DEPTH = { sfondo: 0.12, terreno: 0.45, "primo-piano": 1, fogliame: 0.8 };

let state = null;
let timer = null;
// panels: the closed parts someone opened. fixing and note: the correction being written.
// latest: something was just asked for, so the newest version is the one to look at.
const CLOSED = { part: null, latest: false, version: null, marking: false, fixing: false, note: "" };
const view = { tab: "personaggio", key: null, ...CLOSED, panels: new Set(), radius: 0.12, stage: {}, idea: null };
let bank = null;  // the questions that need no waiting (questions.json)

const page = document.getElementById("page");

/** An element with its properties and children. Texts are always text, never HTML. */
function el(tag, props = {}, ...children) {
  const node = document.createElement(tag);
  for (const [name, value] of Object.entries(props)) {
    if (name.startsWith("on")) node.addEventListener(name.slice(2), value);
    else if (name in node && name !== "list") node[name] = value;
    else node.setAttribute(name, value);
  }
  node.append(...children.flat().filter((c) => c !== null && c !== undefined && c !== false));
  return node;
}

/** A closed part that stays as one left it when the page is drawn again. */
function panel(id, title, ...content) {
  return el("details", { open: view.panels.has(id), ontoggle: (event) => { view.panels[event.target.open ? "add" : "delete"](id); } },
    el("summary", {}, title), el("div", { className: "stack" }, content));
}

const euros = (n) => `${n.toFixed(2).replace(".", ",")}\u00a0€`;
const image = (key, version) => `${API}/immagini/${key}/${version}.webp`;
const subject = () => state.subjects.find((s) => s.key === view.key);
const usable = (s) => Object.keys(s.in_use).length > 0;
const readyVersions = (s) => Object.keys(s.versions).filter((v) => s.versions[v].state === "ready" && !s.versions[v].aside);
const cover = (s) => s.in_use[s.base_part] ?? readyVersions(s).at(-1);

let messageTimer = null;
function say(text) {
  const box = document.getElementById("message");
  box.textContent = text;
  box.hidden = !text;
  clearTimeout(messageTimer);
  messageTimer = setTimeout(() => { box.hidden = true; }, 7000);
}

async function call(path, method = "GET", body) {
  let answer;
  try {
    answer = await fetch(API + path, { method, headers: body ? { "Content-Type": "application/json" } : {}, body: body && JSON.stringify(body) });
  } catch {
    throw new Error("Il server non risponde: controlla che sia acceso.");
  }
  const data = await answer.json().catch(() => ({}));
  if (!answer.ok) throw new Error(typeof data.detail === "string" ? data.detail : "Richiesta non riuscita.");
  return data;
}

/** Sends a change, with its button switched off meanwhile, and draws the answer. */
async function change(event, path, method, body, after) {
  const button = event?.submitter ?? event?.currentTarget;
  if (button) button.disabled = true;
  try {
    const answer = await call(path, method, body);
    state = answer.subjects ? answer : await call("");
    after?.(answer);
    draw();
  } catch (error) {
    say(error.message);
    if (button) button.disabled = false;
  }
}

// Drawing again would take away words written and not sent yet: a text one can see
// that is no longer the one it started with. (The correction is kept in view.note.)
function writing() {
  const active = document.activeElement;
  if (page.contains(active) && /INPUT|TEXTAREA|SELECT/.test(active.tagName)) return true;
  return [...page.querySelectorAll("form input, form textarea")].some((f) => f.id !== "note" && (f.checkVisibility?.() ?? true) && f.value !== (f.dataset.first ?? ""));
}

// While something is being painted the page looks again every few seconds.
function follow() {
  clearTimeout(timer);
  const busy = state.subjects.some((s) => Object.values(s.versions).some((v) => v.state === "waiting"));
  if (!busy || view.idea) return;
  timer = setTimeout(async () => {
    const before = JSON.stringify(state);
    try {
      const next = await call("");
      if (JSON.stringify(next) !== before && !writing()) { state = next; draw(); return; }
    } catch { /* the phone may have lost the network for a moment: it tries again */ }
    follow();
  }, 4000);
}

function open(key) {
  Object.assign(view, { key, ...CLOSED, idea: null });
  view.panels.clear();
  draw();
  scrollTo(0, 0);
}

// The list ------------------------------------------------------------------

function subjectForm(values, label, send) {
  const first = (text) => ({ value: text, "data-first": text });
  const tags = values.tags.join(", ");
  const name = el("input", { id: "name", ...first(values.name), required: true, maxLength: 60, autocomplete: "off" });
  const description = el("textarea", { id: "description", ...first(values.description), required: true, maxLength: 2000, rows: 7 });
  const labels = el("input", { id: "tags", ...first(tags), autocapitalize: "none" });
  return el("form", { onsubmit: (event) => {
    event.preventDefault();
    send(event, { name: name.value, description: description.value, tags: labels.value.split(",") });
  } },
    el("label", {}, "Nome", name),
    el("label", {}, "Che cosa si vede", description),
    el("label", {}, "Etichette, separate da virgole", labels),
    el("div", {}, el("button", { className: "wash green" }, label)));
}

/** What is still to do for a subject, in two or three words. */
function progress(s) {
  if (Object.values(s.versions).some((v) => v.state === "waiting")) return "Sto dipingendo…";
  if (!s.in_use[s.base_part]) return readyVersions(s).length ? "Da scegliere" : "Da dipingere";
  const missing = Object.keys(s.parts).length - Object.keys(s.in_use).length;
  if (!missing) return "Completo";
  const [one, many] = s.kind === "ambiente" ? ["strato", "strati"] : ["posa", "pose"];
  return missing === 1 ? `Manca 1 ${one}` : `Mancano ${missing} ${many}`;
}

function list() {
  const mine = state.subjects.filter((s) => s.kind === view.tab);
  const ready = state.starters.filter((s) => s.kind === view.tab);
  const cards = mine.map((s) => {
    const first = cover(s);
    return el("button", { className: "card", onclick: () => open(s.key) },
      el("span", { className: "frame" }, first ? el("img", { src: image(s.key, first), alt: "", loading: "lazy" }) : null),
      el("strong", {}, s.name),
      el("span", { className: "soft" }, progress(s)));
  });
  return [
    el("div", {}, el("button", { className: "wash green big", onclick: () => startIdea(view.tab) }, INVENT[view.tab])),
    mine.length > 0 && el("div", { className: `cards ${view.tab === "ambiente" ? "places" : ""}` }, cards),
    ready.length > 0 && el("section", { className: "stack" }, el("p", { className: "soft" }, "Già descritti, pronti da dipingere:"),
      el("div", { className: "row" }, ready.map((s) => el("button", { className: "wash yellow",
        onclick: (event) => change(event, "/pronti", "POST", { name: s.name }, (a) => open(a.key)) }, s.name)))),
  ];
}

// Inventing: one question at a time, with an answer already written ------------

const DRAFT = "viandante-idea-";
const random = (all) => all[Math.floor(Math.random() * all.length)];
const shuffled = (all) => all.map((one) => [Math.random(), one]).sort((a, b) => a[0] - b[0]).map(([, one]) => one);

/** The answers stay on this phone until the subject is made: iOS may close the page meanwhile. */
function keepDraft(idea) {
  try {
    if (idea.answers.length) localStorage.setItem(DRAFT + idea.kind, JSON.stringify(idea.answers));
    else localStorage.removeItem(DRAFT + idea.kind);
  } catch { /* private browsing: it goes on without a draft */ }
}

async function startIdea(kind) {
  try {
    bank ??= await (await fetch("/viandante/static/questions.json")).json();
  } catch {
    say("Il server non risponde: controlla che sia acceso.");
    return;
  }
  let answers = [];
  try { answers = JSON.parse(localStorage.getItem(DRAFT + kind)) ?? []; } catch { /* no draft */ }
  // ready: questions written by Claude for these answers. seen: ideas already proposed.
  view.idea = { kind, answers, ready: [], asked: [], seen: [], now: null, result: null, turn: 0 };
  if (answers.length) prepare();
  nextQuestion();
  draw();
  scrollTo(0, 0);
}

const answered = (idea, topic) => topic !== "altro" && idea.answers.some((a) => a.topic === topic);

/** Asks Claude, without waiting, for questions that fit the answers given so far. */
async function prepare() {
  const idea = view.idea;
  const turn = ++idea.turn;
  try {
    const { questions } = await call("/domande", "POST", { kind: idea.kind, answers: idea.answers, seen: idea.seen.slice(-40) });
    if (turn === idea.turn && questions.length) idea.ready = questions;  // an older answer is no longer to the point
  } catch { /* the ready-made questions are enough */ }
}

/** The next question: one of Claude's if there is, otherwise a ready-made one. The first is always who or what. */
function nextQuestion() {
  const idea = view.idea;
  const fresh = (q) => !answered(idea, q.topic) && !idea.asked.includes(q.question);
  const mine = bank[idea.kind];
  let found = mine[0];
  if (idea.answers.length) {
    idea.ready = idea.ready.filter(fresh);
    found = idea.ready.shift() ?? random(mine.filter(fresh));
    if (!found) {
      // All seen: the ones passed over can come back.
      const left = mine.filter((q) => !answered(idea, q.topic) && q.question !== idea.now?.question);
      idea.asked = [];
      found = random(left) ?? null;
    }
  }
  idea.now = found && { topic: found.topic, question: found.question, ideas: shuffled(found.ideas), at: 0, asking: false };
  if (found) { idea.asked.push(found.question); showIdea(); }
}

const proposal = (idea) => idea.now.ideas[idea.now.at % idea.now.ideas.length];

/** Notes what is on screen and, before the ideas end, gets others for the same question. */
async function showIdea() {
  const { idea } = view;
  const { now } = idea;
  idea.seen.push(proposal(idea));
  if (now.asking || now.at < now.ideas.length - 3) return;
  now.asking = true;
  try {
    const { questions: [more] } = await call("/domande", "POST", { kind: idea.kind, answers: idea.answers,
      seen: [...new Set([...now.ideas, ...idea.seen])].slice(-40), again: { topic: now.topic, question: now.question } });
    if (more) {
      now.ideas.splice(now.at % now.ideas.length + 1, 0, ...more.ideas);
      now.asking = false;
    }
  } catch { /* the ideas already there go round again */ }
}

function answerIdea(text) {
  const { idea } = view;
  idea.answers.push({ topic: idea.now.topic, question: idea.now.question, answer: text.trim() });
  keepDraft(idea);
  prepare();
  nextQuestion();
  draw();
}

async function describeIdea(event) {
  const { idea } = view;
  const button = event.currentTarget;
  button.disabled = true;
  button.textContent = "Metto insieme le risposte…";
  try {
    idea.result = await call("/descrizione", "POST", { kind: idea.kind, answers: idea.answers });
  } catch (error) {
    say(error.message);
  }
  if (view.idea !== idea) return;
  draw();
  if (idea.result) scrollTo(0, 0);
}

/** Puts the subject in the archive and starts two pictures to choose from. */
async function makeIdea(event, values) {
  const { idea } = view;
  const button = event.submitter;
  button.disabled = true;
  try {
    const { key } = await call("/soggetti", "POST", { ...values, kind: idea.kind });
    keepDraft({ kind: idea.kind, answers: [] });
    const base = BASE[idea.kind];
    let problem = "";
    if (state.possible) await call(`/soggetti/${key}/dipingi`, "POST", { parts: [base], count: 2 }).catch((error) => { problem = error.message; });
    state = await call("");
    open(key);
    if (problem) say(problem);
  } catch (error) {
    say(error.message);
    button.disabled = false;
  }
}

function inventing() {
  const { idea } = view;
  const back = el("div", {}, el("button", { onclick: () => open(null) }, `Torna a ${TABS[idea.kind].toLowerCase()}`));
  if (idea.result) {
    const { result } = idea;
    const name = el("input", { id: "name", value: result.name, required: true, maxLength: 60, autocomplete: "off" });
    const description = el("textarea", { id: "description", value: result.description, required: true, maxLength: 2000, rows: 9 });
    const keep = () => { Object.assign(result, { name: name.value, description: description.value }); };
    return [back, el("h2", {}, idea.answers.length ? "Eccolo a parole" : INVENT[idea.kind]),
      el("form", { onsubmit: (event) => { event.preventDefault(); keep(); makeIdea(event, result); } },
        el("label", {}, "Nome", name),
        el("label", {}, "Che cosa si vede. Puoi cambiare tutto.", description),
        el("div", {}, el("button", { className: "wash green big" }, state.possible ? `Dipingine due, ${euros(costOf(idea.kind) * 2)}` : "Metti in archivio")),
        el("div", {}, el("button", { type: "button", onclick: () => { idea.result = null; draw(); } }, "Torna alle domande")))];
  }
  const full = idea.answers.length >= 12 || !idea.now;
  const own = el("input", { id: "own", maxLength: 300, placeholder: "Oppure scrivi la tua", autocomplete: "off", enterKeyHint: "send", "aria-label": "La tua risposta" });
  const said = idea.answers.length > 0 && el("ul", { className: "answers" }, idea.answers.map((a, i) => el("li", {}, el("span", {}, a.answer),
    el("button", { "aria-label": `Togli: ${a.answer}`, onclick: () => {
      idea.answers.splice(i, 1);
      keepDraft(idea);
      if (!idea.answers.length || !idea.now) nextQuestion();
      if (idea.answers.length) prepare();
      draw();
    } }, "Togli"))));
  return [back,
    !full && el("section", { className: "question" },
      el("p", {}, idea.now.question),
      el("p", { className: "proposal", role: "status" }, proposal(idea)),
      el("div", { className: "two" },
        el("button", { className: "wash green", onclick: () => answerIdea(proposal(idea)) }, "Mi piace"),
        el("button", { className: "wash", onclick: () => { idea.now.at += 1; showIdea(); draw(); } }, "Altra idea")),
      el("form", { className: "own", onsubmit: (event) => { event.preventDefault(); if (own.value.trim()) answerIdea(own.value); } },
        own, el("button", { className: "wash yellow" }, "Uso questa")),
      idea.answers.length > 0 ? el("button", { onclick: () => { nextQuestion(); draw(); } }, "Fammi un'altra domanda")
        : el("button", { onclick: () => { idea.result = { name: "", description: "", tags: [] }; draw(); } }, "Scrivo io tutta la descrizione")),
    said && el("section", { className: "stack" }, el("h3", {}, "Fin qui"), said,
      idea.answers.length > 1 || full ? el("div", {}, el("button", { className: "wash green big", onclick: describeIdea }, "Basta così, componi"))
        : el("p", { className: "soft" }, "Ancora una risposta e si può già dipingere."),
      el("div", {}, el("button", { onclick: () => { keepDraft({ kind: idea.kind, answers: [] }); startIdea(idea.kind); } }, "Ricomincia da capo")))];
}

// One subject ---------------------------------------------------------------

async function sendFile(event, s, part) {
  const file = event.target.files[0];
  if (!file) return;
  say("Carico e ritaglio…");
  try {
    let data = file;
    // Other formats (HEIC from an iPhone) and very large files are made JPEG here.
    if (!["image/png", "image/jpeg", "image/webp"].includes(file.type) || file.size > 6e6) {
      const bitmap = await createImageBitmap(file);
      const scale = Math.min(1, 2400 / Math.max(bitmap.width, bitmap.height));
      const canvas = el("canvas", { width: bitmap.width * scale, height: bitmap.height * scale });
      canvas.getContext("2d").drawImage(bitmap, 0, 0, canvas.width, canvas.height);
      data = await new Promise((done) => canvas.toBlob(done, "image/jpeg", 0.93));
    }
    const dati = await new Promise((done, fail) => {
      const reader = new FileReader();
      reader.onload = () => done(reader.result);
      reader.onerror = fail;
      reader.readAsDataURL(data);
    });
    await change(null, `/soggetti/${s.key}/carica`, "POST", { part, image: { tipo: data.type, dati } }, () => { Object.assign(view, { version: null, latest: true }); say(""); });
  } catch {
    say("Questa immagine non si legge.");
  }
}

/** The picture. While a new one is being painted the one before stays, faded, under a line that says so. */
function easel(s, part, id, before) {
  const info = s.versions[id];
  const frame = (...content) => el("div", { className: `frame ${s.kind === "ambiente" ? "full" : ""}` }, content);
  if (!info) return frame(el("p", {}, s.kind === "ambiente" ? "Questo strato manca ancora" : "Questa posa manca ancora"));
  if (info.state === "failed") return frame(el("p", { className: "wrong" }, info.error));
  if (info.state === "waiting") {
    return frame(before && el("div", { className: "holder faded" }, el("img", { src: image(s.key, before), alt: "" })),
      el("p", { className: "working", role: "status" }, "Sto dipingendo, un minuto circa…"));
  }
  const marks = Object.values(info.marks).map((m) => {
    const node = el("span", { className: "mark" });
    Object.assign(node.style, { left: `${m.x * 100}%`, top: `${m.y * 100}%`, width: `${m.r * 200}%` });
    return node;
  });
  const holder = el("div", { style: "position:relative" }, el("img", { src: image(s.key, id), alt: `${s.name}, ${s.parts[part].label}` }), marks);
  if (view.marking) holder.addEventListener("click", (event) => {
    const box = holder.getBoundingClientRect();
    view.marking = false;
    change(null, `/soggetti/${s.key}/${id}/punto`, "POST", { name: "luci", r: view.radius,
      x: (event.clientX - box.left) / box.width, y: (event.clientY - box.top) / box.height }, () => say(""));
  });
  return frame(el("div", { className: "holder" }, holder));
}

/** At most three things to do, the ones that make sense for the picture on screen. */
function actions(s, id) {
  const info = s.versions[id];
  const isBase = view.part === s.base_part;
  const base = s.in_use[s.base_part];
  const busy = (part) => Object.values(s.versions).some((v) => v.part === part && v.state === "waiting");
  const missing = base ? Object.keys(s.parts).filter((p) => p !== s.base_part && !s.in_use[p] && !busy(p)) : [];
  const newest = () => { Object.assign(view, { version: null, latest: true, fixing: false, note: "" }); };
  const paint = (parts, count = 1) => (event) => change(event, `/soggetti/${s.key}/dipingi`, "POST", { parts, count }, newest);
  const wash = (colour, text, onclick) => el("button", { className: `wash ${colour}`, disabled: !state.possible, onclick }, text);
  const allMissing = missing.length > 1 && wash("yellow", `Dipingi ${s.kind === "ambiente" ? "gli altri" : "le altre"} ${missing.length}, ${euros(s.cost * missing.length)}`, paint(missing));

  if (info?.state === "waiting") return allMissing && el("div", { className: "row" }, allMissing);
  if (!info) return el("div", { className: "row" }, isBase ? wash("green", `Dipingine due, ${euros(s.cost * 2)}`, paint([view.part], 2)) : wash("green", `Dipingi questa, ${euros(s.cost)}`, paint([view.part])), allMissing);
  if (info.state === "failed") return el("div", { className: "row" }, wash("green", `Riprova, ${euros(s.cost)}`, paint([view.part])));

  const inUse = s.in_use[info.part] === id;
  if (view.fixing) {
    const note = el("textarea", { id: "note", maxLength: 600, required: true, value: view.note, oninput: (event) => { view.note = event.target.value; },
      placeholder: isBase || s.kind === "ambiente" ? "Per esempio: il mantello più chiaro e la spada più corta" : "Che cosa tocca terra, dove sono busto, mani e oggetti, quanto è alta la figura rispetto a quando è in piedi" });
    const pose = !isBase && s.kind !== "ambiente";
    // Two different jobs: retouching this picture, or drawing the figure again in another position.
    return el("form", { onsubmit: (event) => {
      event.preventDefault();
      change(event, `/soggetti/${s.key}/dipingi`, "POST", { correct: id, note: note.value, gesture: event.submitter?.value === "gesture" }, newest);
    } }, el("label", {}, pose ? "Descrivi il gesto che vuoi, oppure un ritocco." : "Che cosa cambio? Il resto rimane com'è.", note),
      el("div", { className: "row" },
        pose && el("button", { className: "wash green", value: "gesture", disabled: !state.possible }, `Nuovo gesto, ${euros(s.cost)}`),
        el("button", { className: `wash ${pose ? "" : "green"}`, value: "retouch", disabled: !state.possible }, `${pose ? "Solo un ritocco" : "Cambia"}, ${euros(s.cost)}`),
        el("button", { type: "button", onclick: () => { view.fixing = false; draw(); } }, "Lascia stare")));
  }
  return el("div", { className: "stack" },
    info.warnings.map((w) => el("p", { className: "wrong" }, w)),
    info.outdated && inUse && el("p", { className: "wrong" }, "Nasce da un'immagine di partenza che non usi più: se non le somiglia, rifalla."),
    isBase && !base && el("p", {}, "È quella giusta? Tutte le altre nasceranno da questa."),
    isBase && inUse && allMissing,
    el("div", { className: "row" },
      !inUse && el("button", { className: "wash green", onclick: (event) => change(event, `/soggetti/${s.key}/${id}/usa`, "POST", undefined) }, isBase ? START[s.kind] : "Usa questa"),
      wash("", `Rifalla, ${euros(s.cost)}`, paint([view.part])),
      el("button", { onclick: () => { view.fixing = true; draw(); document.getElementById("note").focus(); } }, "Cambia qualcosa")));
}

/** Everything one needs now and then, out of the way. */
function others(s, id) {
  const info = s.versions[id];
  const ready = info?.state === "ready";
  const style = state.styles[state.style];
  const isModel = style.model?.subject === s.key && style.model?.version === id;
  const post = (what, body) => (event) => change(event, `/soggetti/${s.key}/${id}/${what}`, "POST", body);
  const file = el("input", { type: "file", accept: "image/*", hidden: true, onchange: (event) => sendFile(event, s, view.part) });
  const size = el("input", { id: "radius", type: "range", min: 2, max: 40, value: view.radius * 100, oninput: (event) => { view.radius = event.target.value / 100; } });
  const label = el("input", { id: "pose-label", required: true, maxLength: 40 });
  const words = el("input", { id: "pose-words", required: true, maxLength: 400 });
  return panel("others", "Altro",
    panel("description", "Descrizione",
      subjectForm(s, "Salva", (event, values) => change(event, `/soggetti/${s.key}`, "PUT", values, () => say("Salvato. Vale per le prossime immagini.")))),
    s.kind !== "ambiente" && panel("pose", "Aggiungi una posa",
      el("form", { onsubmit: (event) => { event.preventDefault(); change(event, `/soggetti/${s.key}/pose`, "POST", { label: label.value, words: words.value }, () => { view.panels.clear(); }); } },
        el("label", {}, "Nome della posa", label), el("label", {}, "Che cosa fa", words), el("div", {}, el("button", { className: "wash green" }, "Aggiungi")))),
    s.kind !== "ambiente" && ready && panel("point", "Segna un punto per il gioco",
      el("p", { className: "soft" }, "Serve dove il gioco disegna qualcosa di suo, come le luci nella pancia del Mangialumi."),
      el("label", {}, "Grandezza", size),
      el("div", { className: "row" },
        el("button", { onclick: () => { view.marking = true; draw(); say("Ora tocca il centro del punto sulla figura."); scrollTo(0, 0); } }, info.marks.luci ? "Sposta il punto" : "Metti il punto"),
        info.marks.luci && el("button", { onclick: post("punto", { name: "luci", remove: true }) }, "Togli il punto"))),
    el("div", { className: "links" },
      el("button", { onclick: () => file.click() }, "Carica un'immagine mia"), file,
      ready && el("a", { className: "button", href: image(s.key, id), download: `${s.key}-${info.part}.webp` }, "Scarica questa immagine"),
      ready && view.part === s.base_part && !isModel && el("button", { onclick: useStyle(s, id) }, "Usa il suo stile per tutti i disegni"),
      info && info.state !== "waiting" && el("button", { onclick: post("da-parte", { aside: !info.aside }) }, info.aside ? "Riprendi questa versione" : "Metti da parte questa versione"),
      !Object.keys(s.versions).length && el("button", { onclick: (event) => change(event, `/soggetti/${s.key}`, "DELETE", undefined, () => { view.key = null; }) }, "Togli dall'archivio")));
}

const useStyle = (s, id) => (event) => change(event, "/stile", "PUT", { text: state.styles[state.style].text, subject: s.key, version: id },
  () => say("Da ora tutto si dipinge in questo stile."));

function oneSubject(s) {
  view.part ??= s.base_part;
  const all = Object.keys(s.versions).filter((v) => s.versions[v].part === view.part).reverse();
  const shown = all.filter((v) => !s.versions[v].aside);
  const inUse = s.in_use[view.part];
  const arriving = s.versions[shown[0]]?.state === "waiting";
  const current = view.version ?? (view.latest || arriving ? shown[0] : inUse ?? shown[0]);
  const base = s.in_use[s.base_part];
  const before = inUse ?? shown.find((v) => s.versions[v].state === "ready");
  const busy = (part) => Object.values(s.versions).some((v) => v.part === part && v.state === "waiting");
  const go = (changes) => () => { Object.assign(view, { ...CLOSED, part: view.part, ...changes }); draw(); };

  const poses = base && el("div", { className: "strip", role: "group", "aria-label": s.kind === "ambiente" ? "Strati" : "Pose" },
    Object.entries(s.parts).map(([part, { label }]) => el("button", { "aria-pressed": part === view.part, onclick: go({ part }) },
      el("span", { className: "frame" }, s.in_use[part] ? el("img", { src: image(s.key, s.in_use[part]), alt: "" }) : busy(part) ? "…" : "+"), label)));
  const versions = all.length > 1 && el("div", { className: "strip small", role: "group", "aria-label": "Versioni" },
    [...shown, ...all.filter((v) => s.versions[v].aside)].map((v) => {
      const info = s.versions[v];
      const text = info.state === "waiting" ? "in arrivo" : info.state === "failed" ? "non riuscita" : inUse === v ? "in uso" : info.aside ? "da parte" : "";
      return el("button", { "aria-pressed": v === current, "aria-label": `Versione ${all.length - all.indexOf(v)}${text ? `, ${text}` : ""}`, onclick: go({ version: v }) },
        el("span", { className: `frame ${info.aside ? "aside" : ""}` }, info.state === "ready" ? el("img", { src: image(s.key, v), alt: "" }) : info.state === "waiting" ? "…" : "!"),
        inUse === v ? "in uso" : info.aside ? "da parte" : "");
    }));
  const noModel = base && current === base && view.part === s.base_part && !state.styles[state.style].model;

  return el("article", { className: "stack" },
    el("div", {}, el("button", { onclick: () => open(null) }, `Torna a ${TABS[s.kind].toLowerCase()}`), el("h2", {}, s.name)),
    poses,
    el("div", { className: "subject" },
      el("div", { className: "stack easel" }, easel(s, view.part, current, before), versions),
      el("div", { className: "stack" },
        actions(s, current),
        noModel && el("p", {}, "Ti convince anche lo stile? ", el("button", { onclick: useStyle(s, base) }, "Usalo per tutti i disegni")),
        others(s, current))));
}

// The stage: everything together, as in the game ------------------------------

function stage() {
  const pick = (kind) => state.subjects.filter((s) => s.kind === kind && usable(s));
  const chosen = {};
  const pickers = Object.entries({ ambiente: "Ambiente", personaggio: "Personaggio", nemico: "Nemico" }).map(([kind, label]) => {
    const all = pick(kind);
    if (!all.length) return null;
    chosen[kind] = all.find((s) => s.key === view.stage[kind]) ?? all[0];
    return el("label", {}, label, el("select", { id: `stage-${kind}`, onchange: (event) => { view.stage[kind] = event.target.value; draw(); } },
      all.map((s) => new Option(s.name, s.key, false, s === chosen[kind]))));
  });
  if (!Object.keys(chosen).length) return [el("p", {}, "Qui vedrai ambiente, personaggio e nemico insieme, come nel gioco. Prima dipingi e scegli almeno un'immagine.")];
  const box = el("div", { id: "stage", role: "img", "aria-label": "Scena di prova" });
  const place = chosen.ambiente;
  const moving = [];
  const layer = (part) => {
    if (!place?.in_use[part]) return;
    const node = el("img", { className: "layer", src: image(place.key, place.in_use[part]), alt: "" });
    moving.push([node, DEPTH[part] ?? 0.12, "translateX(-50%) "]);
    box.append(node);
  };
  const separate = Boolean(place?.in_use.sfondo);
  layer(separate ? "sfondo" : "insieme");
  if (separate) layer("terreno");
  for (const [kind, x] of [["personaggio", 0.25], ["nemico", 0.73]]) {
    const s = chosen[kind];
    if (!s) continue;
    const poses = Object.keys(s.in_use);
    const pose = (view.stage[`${kind}-pose`] ?? 0) % poses.length;
    const info = s.versions[s.in_use[poses[pose]]];
    const node = el("img", { className: "actor", src: image(s.key, s.in_use[poses[pose]]), alt: `${s.name}, ${s.parts[poses[pose]].label}`,
      onclick: () => { view.stage[`${kind}-pose`] = pose + 1; draw(); } });
    // One scale for all the figures: 1024 points of canvas are 64% of the stage.
    Object.assign(node.style, { height: `${info.height / 1024 * 64}%`, left: `${x * 100}%`, bottom: `${(1 - state.ground_line) * 100 - 4}%` });
    moving.push([node, DEPTH.terreno, `translateX(${-info.anchor * 100}%) `]);
    box.append(node);
  }
  if (separate) ["primo-piano", "fogliame"].forEach(layer);
  let from = null;
  const move = (shift) => moving.forEach(([node, depth, first]) => { node.style.transform = `${first}translateX(${shift * depth}px)`; });
  move(0);
  box.addEventListener("pointerdown", (event) => { from = event.clientX; });
  box.addEventListener("pointermove", (event) => { if (from !== null) move(Math.max(-60, Math.min(60, (event.clientX - from) * 0.5))); });
  for (const end of ["pointerup", "pointercancel", "pointerleave"]) box.addEventListener(end, () => { from = null; move(0); });
  return [el("div", { className: "stack" }, box, el("p", { className: "soft" }, "Trascina col dito per vedere la profondità. Tocca una figura per cambiarle posa."), el("div", { className: "pickers" }, pickers))];
}

// Style and money ------------------------------------------------------------

function styleAndMoney() {
  const style = state.styles[state.style];
  const text = el("textarea", { id: "style", "data-first": style.text, value: style.text, maxLength: 2000, rows: 8 });
  const limit = el("input", { id: "limit", "data-first": String(state.limit), type: "number", min: 0, max: 50, step: 0.5, value: state.limit, inputMode: "decimal" });
  const send = (event, model) => change(event, "/stile", "PUT", { text: text.value, ...(model ? model : {}) }, () => say("Stile salvato. Vale per le prossime immagini."));
  const old = Object.keys(state.styles).filter((k) => k !== state.style).reverse();
  return [
    el("section", { className: "stack" }, el("h2", {}, "Lo stile di tutto"),
      el("p", {}, style.model ? "Ogni immagine nuova imita questo modello e segue le parole qui sotto." : "Per ora ci sono solo parole. Quando un'immagine ti convince, aprila e scegli «Usa il suo stile per tutti i disegni»: le altre la imiteranno."),
      style.model && el("div", { className: "row" }, el("span", { className: "frame", style: "width:160px;height:160px" }, el("img", { src: image(style.model.subject, style.model.version), alt: "Il modello di stile" })),
        el("button", { onclick: (event) => send(event, null) }, "Togli il modello")),
      el("form", { onsubmit: (event) => { event.preventDefault(); send(event, style.model); } }, el("label", {}, "Le parole dello stile", text), el("div", {}, el("button", { className: "wash green" }, "Salva lo stile"))),
      old.length > 0 && el("details", {}, el("summary", {}, "Stili di prima"), old.map((k) => el("div", { className: "stack" }, el("p", { className: "soft" }, state.styles[k].text, state.styles[k].model ? " (con un'immagine modello)" : ""),
        el("div", {}, el("button", { onclick: (event) => change(event, "/stile", "PUT", { text: state.styles[k].text, ...(state.styles[k].model ?? {}) }) }, "Torna a questo")))))),
    el("section", { className: "stack" }, el("h2", {}, "La spesa"),
      el("p", {}, `Una figura costa circa ${euros(state.costs.personaggio)}, uno strato di ambiente ${euros(state.costs.ambiente)}. È una stima prudente: il conto vero lo fa Google, e il credito è lo stesso della Bottega.`),
      el("form", { onsubmit: (event) => { event.preventDefault(); change(event, "/limite", "PUT", { limit: Number(limit.value) }); } },
        el("label", {}, "Limite al mese, in euro", limit), el("div", {}, el("button", { className: "wash green" }, "Salva il limite")))),
    el("section", { className: "stack" }, el("h2", {}, "Portale via"),
      el("p", {}, "Un file ZIP con tutte le immagini in uso e un catalogo che le descrive, pronto per il gioco o per un altro progetto."),
      el("div", {}, el("a", { className: "button wash yellow", style: "display:inline-block", href: `${API}/pacchetto`, download: "viandante.zip" }, "Scarica il pacchetto"))),
  ];
}

const costOf = (kind) => state.costs[kind];

function draw() {
  document.getElementById("money").replaceChildren(el("button", { ...(view.tab === "stile" ? { "aria-current": "page" } : {}),
    onclick: () => { view.tab = "stile"; open(null); } }, el("b", {}, euros(state.left)), "Stile e spesa"));
  document.getElementById("tabs").replaceChildren(...Object.entries(TABS).map(([tab, text]) =>
    el("button", { ...(tab === view.tab ? { "aria-current": "page" } : {}), onclick: () => { view.tab = tab; open(null); } }, text)));
  const s = subject();
  const content = view.idea ? inventing() : s ? [oneSubject(s)] : view.tab === "palco" ? stage() : view.tab === "stile" ? styleAndMoney() : list();
  page.replaceChildren(...[!state.possible && el("p", { className: "wrong" }, "Manca la chiave di Google (GEMINI_API_KEY nel file .env): puoi caricare immagini, ma non dipingere."), ...content].filter(Boolean));
  follow();
}

try {
  state = await call("");
  draw();
} catch (error) {
  page.replaceChildren(el("p", { className: "wrong" }, error.message));
}
