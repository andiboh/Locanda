// The page of the factory. The server keeps everything: here there is only what
// is on screen (view), drawn again from its answer at every change.

const TABS = { personaggio: "Personaggi", nemico: "Nemici", ambiente: "Ambienti", palco: "Palcoscenico", stile: "Stile e spesa" };
const NEW = { personaggio: "Nuovo personaggio", nemico: "Nuovo nemico", ambiente: "Nuovo ambiente" };
const START = { personaggio: "È lui", nemico: "È lui", ambiente: "È questo" };
const LAYERS = ["sfondo", "terreno", "primo-piano", "fogliame"];
const API = "/api/viandante";
// How much each layer follows the finger: near things move more than far ones.
const DEPTH = { sfondo: 0.12, terreno: 0.45, "primo-piano": 1, fogliame: 0.8 };

let state = null;
let timer = null;
const view = { tab: "personaggio", key: null, part: null, version: null, marking: false, radius: 0.12, stage: {} };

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

const euros = (n) => `${n.toFixed(2).replace(".", ",")} €`;
const image = (key, version) => `${API}/immagini/${key}/${version}.webp`;
const subject = () => state.subjects.find((s) => s.key === view.key);
const usable = (s) => Object.keys(s.in_use).length > 0;
const cover = (s) => s.in_use[s.base_part] ?? Object.keys(s.versions).filter((v) => s.versions[v].state === "ready" && !s.versions[v].aside).at(-1);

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

// While something is being painted the page looks again every few seconds. If
// someone is writing it waits: drawing again would take the words away.
function follow() {
  clearTimeout(timer);
  const busy = state.subjects.some((s) => Object.values(s.versions).some((v) => v.state === "waiting"));
  if (!busy) return;
  timer = setTimeout(async () => {
    const before = JSON.stringify(state);
    try {
      const next = await call("");
      const writing = page.contains(document.activeElement) && /INPUT|TEXTAREA|SELECT/.test(document.activeElement.tagName);
      if (JSON.stringify(next) !== before && !writing) { state = next; draw(); return; }
    } catch { /* the phone may have lost the network for a moment: it tries again */ }
    follow();
  }, 4000);
}

function open(key) {
  Object.assign(view, { key, part: null, version: null, marking: false });
  draw();
  scrollTo(0, 0);
}

// The list ------------------------------------------------------------------

function subjectForm(values, label, send) {
  const name = el("input", { id: "name", value: values.name, required: true, maxLength: 60, autocomplete: "off" });
  const description = el("textarea", { id: "description", value: values.description, required: true, maxLength: 2000 });
  const tags = el("input", { id: "tags", value: values.tags.join(", "), autocapitalize: "none" });
  return el("form", { onsubmit: (event) => {
    event.preventDefault();
    send(event, { name: name.value, description: description.value, tags: tags.value.split(",") });
  } },
    el("label", {}, "Nome", name),
    el("label", {}, "Che cosa si vede", description),
    el("label", {}, "Etichette, separate da virgole", tags),
    el("div", {}, el("button", { className: "wash green" }, label)));
}

function list() {
  const mine = state.subjects.filter((s) => s.kind === view.tab);
  const ready = state.starters.filter((s) => s.kind === view.tab);
  const cards = mine.map((s) => {
    const first = cover(s);
    const busy = Object.values(s.versions).some((v) => v.state === "waiting");
    return el("button", { className: "card", onclick: () => open(s.key) },
      el("span", { className: "frame" }, first ? el("img", { src: image(s.key, first), alt: "", loading: "lazy" }) : busy ? "Sto dipingendo…" : "Da dipingere"),
      el("strong", {}, s.name),
      el("span", { className: "soft" }, `${Object.keys(s.in_use).length} su ${Object.keys(s.parts).length} ${s.kind === "ambiente" ? "strati" : "pose"}`));
  });
  return [
    mine.length > 0 && el("div", { className: `cards ${view.tab === "ambiente" ? "places" : ""}` }, cards),
    ready.length > 0 && el("section", { className: "stack" },
      el("h2", {}, "Già descritti, da dipingere"),
      ready.map((s) => el("article", { className: "stack" }, el("h3", {}, s.name), el("p", { className: "soft" }, s.description),
        el("div", {}, el("button", { className: "wash yellow", onclick: (event) => change(event, "/pronti", "POST", { name: s.name }, (a) => open(a.key)) }, `Prepara ${s.name}`))))),
    el("details", { open: !mine.length && !ready.length }, el("summary", {}, NEW[view.tab]),
      subjectForm({ name: "", description: "", tags: [] }, "Metti in archivio",
        (event, values) => change(event, "/soggetti", "POST", { ...values, kind: view.tab }, (a) => open(a.key)))),
  ];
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
    await change(null, `/soggetti/${s.key}/carica`, "POST", { part, image: { tipo: data.type, dati } }, () => { view.version = null; say(""); });
  } catch {
    say("Questa immagine non si legge.");
  }
}

function easel(s, part, id) {
  const info = s.versions[id];
  const whole = s.kind === "ambiente" ? "full" : "";
  if (!info) return el("div", { className: `frame ${whole}` }, el("p", {}, part === s.base_part ? "Ancora da dipingere" : "Questa manca ancora"));
  if (info.state === "waiting") return el("div", { className: `frame ${whole}` }, el("p", {}, "Sto dipingendo: di solito basta un minuto."));
  if (info.state === "failed") return el("div", { className: `frame ${whole}` }, el("p", { className: "wrong" }, info.error));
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
  return el("div", { className: `frame ${whole}` }, el("div", { className: "holder" }, holder));
}

function versionActions(s, id) {
  const info = s.versions[id];
  if (!info || info.state === "waiting") return null;
  const post = (what, body) => (event) => change(event, `/soggetti/${s.key}/${id}/${what}`, "POST", body);
  const aside = el("button", { onclick: post("da-parte", { aside: !info.aside }) }, info.aside ? "Riprendila" : "Metti da parte");
  if (info.state === "failed") return el("div", { className: "row" }, aside);
  const inUse = s.in_use[info.part] === id;
  const base = info.part === s.base_part;
  const style = state.styles[state.style];
  const isModel = style.model?.subject === s.key && style.model?.version === id;
  const note = el("textarea", { id: "note", maxLength: 600, required: true, placeholder: "Per esempio: le corna più corte e il mantello più chiaro" });
  const size = el("input", { id: "radius", type: "range", min: 2, max: 40, value: view.radius * 100, oninput: (event) => { view.radius = event.target.value / 100; } });
  return el("div", { className: "stack" },
    info.warnings.map((w) => el("p", { className: "wrong" }, w)),
    info.outdated && el("p", { className: "wrong" }, "Nasce da un'immagine di partenza che non usi più: potrebbe non somigliare alle altre."),
    el("div", { className: "row" },
      inUse ? el("p", {}, base ? "È l'immagine di partenza: le altre nascono da questa." : "È quella in uso nel gioco.")
        : el("button", { className: "wash green", onclick: post("usa") }, base ? START[s.kind] : "Usa questa"),
      aside,
      el("a", { className: "button", href: image(s.key, id), download: `${s.key}-${info.part}.webp` }, "Scarica")),
    el("details", {}, el("summary", {}, "Correggi qualcosa"),
      el("form", { onsubmit: (event) => {
        event.preventDefault();
        change(event, `/soggetti/${s.key}/dipingi`, "POST", { correct: id, note: note.value }, () => { view.version = null; });
      } }, el("label", {}, "Che cosa cambiare. Il resto rimane com'è.", note),
        el("div", {}, el("button", { className: "wash yellow", disabled: !state.possible }, `Correggi, ${euros(s.cost)}`)))),
    base && el("div", { className: "row" }, isModel ? el("p", {}, "È il modello di stile di tutta la fabbrica.")
      : el("button", { onclick: (event) => change(event, "/stile", "PUT", { text: style.text, subject: s.key, version: id }, () => say("Da ora tutto si dipinge in questo stile.")) }, "Usala come modello di stile")),
    s.kind !== "ambiente" && el("details", { open: view.marking || Boolean(info.marks.luci) }, el("summary", {}, "Segna un punto per il gioco"),
      el("div", { className: "stack" },
        el("p", { className: "soft" }, "Serve dove il gioco disegna qualcosa di suo, come le luci nella pancia del Mangialumi."),
        el("label", {}, "Grandezza", size),
        el("div", { className: "row" },
          el("button", { onclick: () => { view.marking = true; draw(); say("Ora tocca il centro del punto sulla figura."); } }, info.marks.luci ? "Sposta il punto" : "Metti il punto"),
          info.marks.luci && el("button", { onclick: post("punto", { name: "luci", remove: true }) }, "Togli il punto")))));
}

function oneSubject(s) {
  view.part ??= s.base_part;
  const all = Object.keys(s.versions).filter((v) => s.versions[v].part === view.part).reverse();
  const shown = all.filter((v) => !s.versions[v].aside);
  const id = view.version ?? s.in_use[view.part] ?? shown[0];
  // Something newer than the version in use is what one wants to see first.
  const current = view.version ?? (shown[0] > (s.in_use[view.part] ?? "") ? shown[0] : id);
  const base = s.in_use[s.base_part];
  const busy = (part) => Object.values(s.versions).some((v) => v.part === part && v.state === "waiting");
  const missing = Object.keys(s.parts).filter((p) => p !== s.base_part && !s.in_use[p] && !busy(p));
  const paint = (parts, count = 1) => (event) => change(event, `/soggetti/${s.key}/dipingi`, "POST", { parts, count }, () => { view.version = null; });
  const isBase = view.part === s.base_part;
  const file = el("input", { type: "file", accept: "image/*", hidden: true, onchange: (event) => sendFile(event, s, view.part) });
  const label = el("input", { id: "pose-label", required: true, maxLength: 40 });
  const words = el("input", { id: "pose-words", required: true, maxLength: 400 });

  const partStrip = el("div", { className: "strip", role: "group", "aria-label": s.kind === "ambiente" ? "Strati" : "Pose" },
    Object.entries(s.parts).map(([part, { label: text }]) => el("button", {
      "aria-pressed": part === view.part, onclick: () => { Object.assign(view, { part, version: null, marking: false }); draw(); } },
      el("span", { className: "frame" }, s.in_use[part] ? el("img", { src: image(s.key, s.in_use[part]), alt: "" }) : busy(part) ? "…" : "+"), text)));
  const versionStrip = all.length > 1 && el("div", { className: "strip", role: "group", "aria-label": "Versioni" },
    [...shown, ...all.filter((v) => s.versions[v].aside)].map((v) => {
      const info = s.versions[v];
      const text = info.state === "waiting" ? "In arrivo" : info.state === "failed" ? "Non riuscita" : s.in_use[view.part] === v ? "In uso" : info.aside ? "Da parte" : `Versione ${all.length - all.indexOf(v)}`;
      return el("button", { className: s.in_use[view.part] === v ? "in-use" : "", "aria-pressed": v === current, onclick: () => { Object.assign(view, { version: v, marking: false }); draw(); } },
        el("span", { className: "frame" }, info.state === "ready" ? el("img", { src: image(s.key, v), alt: "" }) : info.state === "waiting" ? "…" : "!"), text);
    }));

  return el("article", { className: "stack" },
    el("div", {}, el("button", { onclick: () => open(null) }, `Torna a ${TABS[s.kind].toLowerCase()}`), el("h2", {}, s.name)),
    el("div", { className: "subject" },
      el("div", { className: "stack easel" }, easel(s, view.part, current), versionStrip),
      el("div", { className: "stack" },
        partStrip,
        versionActions(s, current),
        !base && el("p", {}, isBase ? "Dipingine un paio e scegli quella giusta: tutte le altre nasceranno da lì." : "Scegli prima l'immagine di partenza."),
        el("div", { className: "row" },
          (isBase || base) && el("button", { className: "wash", disabled: !state.possible, onclick: paint([view.part]) }, `Dipingi, ${euros(s.cost)}`),
          isBase && !base && el("button", { className: "wash", disabled: !state.possible, onclick: paint([view.part], 2) }, `Dipingine due, ${euros(s.cost * 2)}`),
          el("button", { onclick: () => file.click() }, "Carica un'immagine"), file),
        base && missing.length > 1 && el("div", {}, el("button", { className: "wash yellow", disabled: !state.possible, onclick: paint(missing) },
          `Dipingi ${s.kind === "ambiente" ? `i ${missing.length} strati` : `le ${missing.length} pose`} che mancano, ${euros(s.cost * missing.length)}`)),
        s.kind !== "ambiente" && el("details", {}, el("summary", {}, "Aggiungi una posa"),
          el("form", { onsubmit: (event) => { event.preventDefault(); change(event, `/soggetti/${s.key}/pose`, "POST", { label: label.value, words: words.value }); } },
            el("label", {}, "Nome della posa", label), el("label", {}, "Che cosa fa", words), el("div", {}, el("button", { className: "wash green" }, "Aggiungi")))),
        el("details", {}, el("summary", {}, "Descrizione ed etichette"),
          subjectForm(s, "Salva", (event, values) => change(event, `/soggetti/${s.key}`, "PUT", values, () => say("Salvato. Vale per le prossime immagini."))),
          !all.length && !Object.keys(s.versions).length && el("button", { onclick: (event) => change(event, `/soggetti/${s.key}`, "DELETE", undefined, () => { view.key = null; }) }, "Togli dall'archivio")))));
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
  const text = el("textarea", { id: "style", value: style.text, maxLength: 2000, rows: 8 });
  const limit = el("input", { id: "limit", type: "number", min: 0, max: 50, step: 0.5, value: state.limit, inputMode: "decimal" });
  const send = (event, model) => change(event, "/stile", "PUT", { text: text.value, ...(model ? model : {}) }, () => say("Stile salvato. Vale per le prossime immagini."));
  const old = Object.keys(state.styles).filter((k) => k !== state.style).reverse();
  return [
    el("section", { className: "stack" }, el("h2", {}, "Lo stile di tutto"),
      el("p", {}, style.model ? "Ogni immagine nuova imita questo modello e segue le parole qui sotto." : "Per ora ci sono solo parole. Quando un'immagine ti convince, aprila e scegli «Usala come modello di stile»: le altre la imiteranno."),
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

function draw() {
  document.getElementById("money").replaceChildren(el("b", {}, euros(state.left)), "restano");
  document.getElementById("tabs").replaceChildren(...Object.entries(TABS).map(([tab, text]) =>
    el("button", { ...(tab === view.tab ? { "aria-current": "page" } : {}), onclick: () => { view.tab = tab; open(null); } }, text)));
  const s = subject();
  const content = s ? [oneSubject(s)] : view.tab === "palco" ? stage() : view.tab === "stile" ? styleAndMoney() : list();
  page.replaceChildren(...[!state.possible && el("p", { className: "wrong" }, "Manca la chiave di Google (GEMINI_API_KEY nel file .env): puoi caricare immagini, ma non dipingere."), ...content].filter(Boolean));
  follow();
}

try {
  state = await call("");
  draw();
} catch (error) {
  page.replaceChildren(el("p", { className: "wrong" }, error.message));
}
