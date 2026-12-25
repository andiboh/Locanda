// A personal shop (app/personal_shop.py): four rooms, one page.
//   Disegna   a new portrait, from the first question to "I keep it"
//   Galleria  the portraits
//   Aspetto   the decoration, and the wishes for whoever looks after the shop
//   Memoria   what the shop has learned: to read, correct, switch off, wipe
//
// The first part looks like bottega-ritratto.html on purpose, but it is separate:
// that page is for guests and must not change when this one does.
// Names, ideas and tastes are written by people or by Claude: always shown as
// text, never as HTML.

const shop = window.location.pathname.split("/").filter(Boolean)[1];
const api = `/api/di/${shop}`;
const page = document.getElementById("page");
const viewer = document.getElementById("viewer");
const tabs = document.getElementById("tabs");
const REASONS = ["Lo stile", "I colori", "L'espressione", "I vestiti", "Il personaggio", "Non somiglia"];
const ROOMS = [["draw", "🖌️", "Disegna"], ["gallery", "🖼️", "Galleria"], ["look", "🎀", "Aspetto"], ["memory", "🧠", "Memoria"]];

// What this place is called (KINDS in personal_shop.py), in the forms Italian needs.
const WORDS = {
  bottega: { the: "la bottega", yours: "nella tua bottega", dressed: "vestita", kept: "La cura" },
  atelier: { the: "l'atelier", yours: "nel tuo atelier", dressed: "vestito", kept: "Lo cura" },
};
const words = () => WORDS[status?.kind] || WORDS.bottega;
const capital = (text) => text[0].toUpperCase() + text.slice(1);

const blank = () => ({ name: "", source: "zero", image: null, style: "", trail: [], questions: [] });
let order = blank();   // the portrait being made; the photo lives only here until it is sent
let status = null;     // the last answer of the server
let mine = null;       // the portrait this page is waiting for
let room = "draw";
let screen = 0;        // grows at every change: a late answer for an old screen is ignored
let drawnWall = "";
let showDiscarded = false;

// Building blocks -----------------------------------------------------------
function make(tag, props = {}, ...children) {
  const node = Object.assign(document.createElement(tag), props);
  node.append(...children.filter((c) => c != null));
  return node;
}
const button = (text, action, secondary = false) =>
  make("button", { type: "button", className: secondary ? "secondario" : "", textContent: text, onclick: action });
const row = (...children) => make("div", { className: "riga-volto" }, ...children);
const panel = (...children) => make("section", { className: "pannello" }, ...children);
const note = (text) => make("p", { className: "tenue", style: "font-size: 0.8em; margin: 0.8em 0 0", textContent: text });
function choice(emoji, text, action, small) {
  const icon = make("span", { className: "emoji", textContent: emoji });
  icon.setAttribute("aria-hidden", "true");
  return make("button", { type: "button", className: "secondario", onclick: action }, icon,
    make("span", {}, text, small ? make("small", { textContent: small }) : null));
}
function alertLine() {
  const line = make("p", { className: "errore" });
  line.setAttribute("role", "alert");
  return line;
}
function show(...children) {
  screen += 1;
  page.replaceChildren(...children.filter((c) => c != null));
  if (page.getBoundingClientRect().top < 0) page.scrollIntoView({ block: "start" });
  return screen;
}
// A button that talks to the server: a problem is always shown, next to it.
const action = (line, work) => async () => {
  line.textContent = "";
  try { await work(); } catch (error) { line.textContent = error.message; }
};

async function call(path, method = "GET", data) {
  let answer;
  try {
    answer = await fetch(api + path, { method, headers: { "Content-Type": "application/json" },
      body: data === undefined ? undefined : JSON.stringify(data) });
  } catch {
    throw new Error("Non riesco a collegarmi. Controlla la connessione e riprova.");
  }
  const body = await answer.json().catch(() => ({}));
  if (!answer.ok) {
    const error = new Error(typeof body.detail === "string" ? body.detail : "Qualcosa non ha funzionato: riprova.");
    error.code = answer.status;
    throw error;
  }
  return body;
}

// A phone photo is 5-12 MB, and an iPhone may use a format Google does not read:
// redrawn here as a JPEG of 1280 points it is light, upright and always readable.
async function shrink(file) {
  const address = URL.createObjectURL(file);
  try {
    const picture = new Image();
    picture.src = address;
    await picture.decode();
    const scale = Math.min(1, 1280 / Math.max(picture.naturalWidth, picture.naturalHeight));
    const canvas = document.createElement("canvas");
    canvas.width = Math.max(1, Math.round(picture.naturalWidth * scale));
    canvas.height = Math.max(1, Math.round(picture.naturalHeight * scale));
    const pen = canvas.getContext("2d");
    pen.fillStyle = "#fff";
    pen.fillRect(0, 0, canvas.width, canvas.height);
    pen.drawImage(picture, 0, 0, canvas.width, canvas.height);
    return canvas.toDataURL("image/jpeg", 0.88);
  } finally {
    URL.revokeObjectURL(address);
  }
}

// The decoration --------------------------------------------------------------
const rgb = (hex) => [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16));
function luminance(colour) {
  const [r, g, b] = colour.map((v) => (v / 255 <= 0.04045 ? v / 255 / 12.92 : ((v / 255 + 0.055) / 1.055) ** 2.4));
  return 0.2126 * r + 0.7152 * g + 0.0722 * b;
}
function contrast(a, b) {
  const [low, high] = [luminance(a), luminance(b)].sort((x, y) => x - y);
  return (high + 0.05) / (low + 0.05);
}
function dress(look) {
  const root = document.documentElement;
  for (const key of ["palette", "lettering", "frame", "pattern"]) root.dataset[key] = look[key];
  root.style.removeProperty("--accento");
  root.style.removeProperty("--su-accento");
  const colours = getComputedStyle(root);
  if (look.accent) {
    // Any colour is welcome, but the words written with it must be readable: it moves
    // towards the colour of the text only as much as needed.
    const ground = rgb(colours.getPropertyValue("--pannello").trim());
    const text = rgb(colours.getPropertyValue("--testo").trim());
    const wanted = rgb(look.accent);
    let accent = wanted;
    for (let step = 1; step <= 10 && contrast(accent, ground) < 4.5; step += 1) {
      accent = wanted.map((v, i) => Math.round(v + ((text[i] - v) * step) / 10));
    }
    const over = [[255, 255, 255], [20, 16, 12]].sort((a, b) => contrast(b, accent) - contrast(a, accent))[0];
    root.style.setProperty("--accento", `rgb(${accent.join(",")})`);
    root.style.setProperty("--su-accento", `rgb(${over.join(",")})`);
  }
  document.querySelector('meta[name="theme-color"]').content = colours.getPropertyValue("--sfondo").trim();
  document.getElementById("title").textContent = document.title = look.name;
  document.getElementById("motto").textContent = look.motto;
  document.getElementById("sign").textContent = look.sign;
}

// The door ----------------------------------------------------------------------
function door() {
  status = null;
  mine = null;
  tabs.hidden = true;
  viewer.close();
  const word = make("input", { type: "password", id: "word", autocomplete: "current-password" });
  const line = alertLine();
  const form = make("form", { className: "altro-volto" }, make("label", { htmlFor: "word", textContent: "La parola segreta" }),
    word, make("button", { textContent: "Entra" }), line);
  form.addEventListener("submit", (event) => {
    event.preventDefault();
    action(line, async () => { await call("/entra", "POST", { password: word.value }); await open(); })();
  });
  show(panel(make("h2", { textContent: "Qui si entra con una parola segreta" }), form));
}

function welcome() {
  tabs.hidden = true;
  const line = alertLine();
  const begin = (learning) => action(line, async () => { await call("/benvenuto", "POST", { on: learning }); await refresh(); enterRoom("draw"); });
  show(panel(
    make("h2", { textContent: `Eccoti ${words().yours}, ${status.owner}!` }),
    make("p", { textContent: "Qui ogni foto, disegno o idea diventa un ritratto. Puoi cambiare nome, insegna, colori e cornici come vuoi tu." }),
    make("p", { textContent: `${capital(words().the)} può anche imparare i tuoi gusti: ricorda le scelte che fai, i ritratti che tieni e quelli che scarti, e li usa per proporti idee più tue. Una proposta su tre resta sempre fuori dal solito, per sorprenderti.` }),
    make("p", { textContent: `Questi ricordi stanno ${status.online ? "in un archivio privato su internet" : `sul computer dove vive ${words().the}`}. ${words().kept} ${status.keeper}, che può leggerli e usarli anche per altri suoi progetti personali. Per creare idee e ritratti, le scelte e le foto passano da Claude e da Google; le foto non vengono conservate.` }),
    make("p", { textContent: "Nella stanza Memoria vedi tutto quello che ha capito, lo correggi, lo spegni o lo cancelli quando vuoi." }),
    row(button("Impara i miei gusti", begin(true)), button("No, senza memoria", begin(false), true)), line));
}

function enterRoom(name) {
  room = name;
  tabs.hidden = false;
  tabs.replaceChildren(...ROOMS.map(([id, emoji, text]) => {
    const tab = make("button", { type: "button", onclick: () => enterRoom(id) }, make("span", { textContent: emoji }), text);
    tab.firstChild.setAttribute("aria-hidden", "true");
    if (id === name) tab.setAttribute("aria-current", "page");
    return tab;
  }));
  dress(status.look); // a decoration tried and not saved goes away
  ({ draw: mine ? waiting : start, gallery, look: lookRoom, memory: memoryRoom })[name]();
}

// Drawing --------------------------------------------------------------------------
function start() {
  if (!status.possible) return void show(panel(make("h2", { textContent: "Il pittore non è ancora arrivato" }), make("p", { textContent: "Manca la chiave di Google sul server." })));
  if (status.left < 1) return void show(panel(make("h2", { textContent: "I colori di questo mese sono finiti" }), make("p", { textContent: "Tornano il primo del mese prossimo. La galleria resta aperta." })));

  const name = make("input", { id: "name", maxLength: 40, autocomplete: "off", placeholder: "Un nome, se ce l'ha", value: order.name });
  name.addEventListener("input", () => { order.name = name.value; });
  const problem = alertLine();
  const file = make("input", { type: "file", accept: "image/*", hidden: true });
  file.addEventListener("change", async () => {
    if (!file.files.length) return;
    problem.textContent = "";
    try {
      order.image = await shrink(file.files[0]);
      confirmImage();
    } catch {
      problem.textContent = "Questa immagine non si apre: provane un'altra.";
    }
    file.value = "";
  });
  const pickFile = (source) => () => { order.source = source; file.click(); };
  show(panel(
    make("label", { htmlFor: "name", textContent: "Di chi è il ritratto?" }), name,
    make("h2", { textContent: "Da cosa partiamo?", style: "margin-top: 0.8em" }),
    make("div", { className: "scelte-volto" },
      choice("📷", "Da una foto", pickFile("foto"), "Il ritratto le somiglierà"),
      choice("🖍️", "Da un disegno", pickFile("disegno"), "Il tuo disegno prende vita"),
      choice("✨", "Da zero", () => { order.source = "zero"; order.image = null; firstQuestion(); }, "Lo inventiamo insieme")),
    file, problem,
    note(`Questo mese ci sono colori per circa ${status.left} ritratti. La foto va a Google solo per disegnare il ritratto e non viene conservata qui.`)));
}

function confirmImage() {
  const drawing = order.source === "disegno";
  show(panel(make("h2", { textContent: drawing ? "È questo il disegno?" : "Va bene questa foto?" }),
    make("img", { className: "anteprima-volto", src: order.image, alt: drawing ? "Il disegno scelto" : "La foto scelta" }),
    row(button("Indietro", start, true), button("Sì, avanti", drawing ? () => { order.trail = []; styleQuestion(); } : firstQuestion))));
}

const thinking = (text) => panel(make("div", { className: "attesa-volto" }, make("p", { textContent: text })));

async function firstQuestion() {
  order.trail = [];
  const here = show(thinking("Un momento..."));
  try {
    const question = await call("/domanda");
    if (here !== screen) return;
    order.questions = [question];
    ask(0);
  } catch (error) { if (here === screen) failed(error.message, firstQuestion); }
}

function progress(index, total) {
  const steps = make("div", { className: "passi-volto" }, ...Array.from({ length: total }, (_, i) => make("span", { className: i <= index ? "fatto" : "" })));
  steps.setAttribute("role", "img");
  steps.setAttribute("aria-label", `Domanda ${index + 1} di ${total}`);
  return steps;
}

// What was on screen and what was touched: this is what the shop learns from.
function remember(question, chosen, how) {
  order.trail = order.trail.filter((c) => c.question !== question.key);
  order.trail.push({ question: question.key, offered: question.options.map((o) => o.text), chosen, how });
}

function ask(index) {
  const question = order.questions[index];
  const answer = (text, how) => {
    remember(question, text, how);
    if (index === 0) nextQuestions(); else if (index === 1) ask(2); else styleQuestion();
  };
  const other = make("input", { maxLength: 120, autocomplete: "off", placeholder: "Scrivilo, o dillo al microfono della tastiera" });
  other.setAttribute("aria-label", "La tua risposta");
  const otherForm = make("form", { className: "altro-volto", hidden: true }, other, make("button", { textContent: "Avanti" }));
  otherForm.addEventListener("submit", (event) => {
    event.preventDefault();
    if (other.value.trim()) answer(other.value.trim(), "own");
  });
  show(panel(progress(index, 4), make("h2", { textContent: question.question }),
    make("div", { className: "scelte-volto" }, ...question.options.map((o) =>
      choice(o.emoji, o.text, () => answer(o.text, o.outside ? "outside" : "choice"), o.outside ? "🎲 fuori dal tuo solito" : ""))),
    row(button("Altro...", () => { otherForm.hidden = false; other.focus(); }, true),
      index === 0 ? button("Altre idee", firstQuestion, true) : null,
      button("Indietro", () => { if (index > 0) ask(index - 1); else if (order.image) confirmImage(); else start(); }, true)),
    otherForm,
    make("div", { style: "margin-top: 0.8em" }, button("Decidi tu il resto", () => { remember(question, "", "surprise"); order.style = ""; draw(); }))));
}

async function nextQuestions() {
  const here = show(thinking("Che bella idea! Ci penso un attimo..."));
  try {
    const { questions } = await call("/domande", "POST", { text: order.trail[0].chosen });
    if (here !== screen) return;
    order.questions = [order.questions[0], ...questions];
    ask(1);
  } catch (error) { if (here === screen) failed(error.message, nextQuestions); }
}

async function styleQuestion() {
  const here = show(thinking("Preparo i pennelli..."));
  try {
    const question = await call("/stili");
    if (here !== screen) return;
    const drawing = order.source === "disegno";
    show(panel(drawing ? null : progress(3, 4), make("h2", { textContent: question.question }),
      make("div", { className: "scelte-volto" }, ...question.options.map((o) =>
        choice(o.emoji, o.text, () => { remember(question, o.text, "choice"); order.style = o.id; draw(); }))),
      row(button("Indietro", drawing ? confirmImage : () => ask(2), true),
        button("Scegli tu", () => { remember(question, "", "surprise"); order.style = ""; draw(); }))));
  } catch (error) { if (here === screen) failed(error.message, styleQuestion); }
}

function waiting() {
  return show(panel(make("div", { className: "attesa-volto" }, make("span", { className: "pennello", textContent: "🖌️" }),
    make("h2", { textContent: "Il pittore è al lavoro" }),
    make("p", { textContent: "Ci vuole meno di un minuto. Intanto puoi girare per le altre stanze." }))));
}

async function draw() {
  const here = waiting();
  try {
    const { id } = await call("/ritratti", "POST", { name: order.name, source: order.source, style: order.style, trail: order.trail,
      image: order.image ? { tipo: "image/jpeg", dati: order.image } : null });
    mine = id;  // even from another room: the portrait is on its way
    await refresh();
  } catch (error) { if (here === screen) failed(error.message, draw); }
}

function failed(message, again) {
  mine = null;
  const line = alertLine();
  line.textContent = message;
  show(panel(make("h2", { textContent: "Il pennello si è inceppato" }), line,
    row(button("Ricomincia", start, true), again ? button("Riprova", again) : null)));
}

function result(p) {
  mine = null;
  const line = alertLine();
  const judge = (verdict, reason) => action(line, async () => {
    await call(`/ritratti/${p.id}`, "POST", { verdict, reason: reason || "" });
    await refresh();
    again(verdict);
  });
  const again = (verdict) => show(panel(
    make("h2", { textContent: verdict === "kept" ? "È in galleria!" : "Va bene, lo metto via" }),
    verdict === "kept" ? card(p, true) : make("p", { textContent: "Lo ritrovi in galleria, tra gli scartati, se cambi idea." }),
    row(verdict === "kept" ? button("Salva", () => save(p), true) : null, button("Rifallo", draw, true),
      button("Un altro ritratto", () => { order = blank(); start(); }))));
  const why = make("div", { hidden: true }, make("p", { textContent: "Che cosa non ti convince?", style: "margin-top: 0.8em" }),
    make("div", { className: "motivi" }, ...REASONS.map((r) => button(r, judge("discarded", r), true)), button("Non lo so", judge("discarded"), true)));
  show(panel(card(p, true), row(button("Non mi convince", () => { why.hidden = false; why.scrollIntoView({ block: "nearest" }); }, true),
    button("Lo tengo", judge("kept"))), why, line));
}

// The gallery -------------------------------------------------------------------------
const imageOf = (p) => `${api}/ritratti/${p.id}`;
const card = (p, big) => make("div", { className: "cartolina" + (big ? " grande" : "") },
  make("img", { src: imageOf(p), alt: `Ritratto: ${p.name}`, loading: big ? "eager" : "lazy" }),
  make("strong", { textContent: p.name }), make("span", { textContent: p.title }),
  big && p.line ? make("span", { textContent: p.line, style: "font-style: italic; margin-top: 0.3em" }) : null);

// On a phone the share sheet can put the picture among the photos; elsewhere it is downloaded.
async function save(p) {
  const link = make("a", { href: imageOf(p), download: `ritratto-${p.name}` });
  try {
    const data = await (await fetch(imageOf(p))).blob();
    const extension = { "image/jpeg": "jpg", "image/webp": "webp" }[data.type] || "png";
    link.download = `ritratto-${p.name}.${extension}`;
    const file = new File([data], link.download, { type: data.type });
    if (matchMedia("(pointer: coarse)").matches && navigator.canShare?.({ files: [file] })) {
      await navigator.share({ files: [file] });
      return;
    }
  } catch (error) {
    if (error.name === "AbortError") return; // the share sheet was closed
  }
  link.click();
}

function openPortrait(p) {
  const line = alertLine();
  const act = (work) => action(line, async () => { await work(); await refresh(); viewer.close(); });
  const verdict = (v) => act(() => call(`/ritratti/${p.id}`, "POST", { verdict: v }));
  const erase = button("Cancella", act(async () => {
    if (!window.confirm(`Cancellare per sempre questo ritratto? Sparisce anche quello che ${words().the} ne ha ricordato.`)) return;
    await call(`/ritratti/${p.id}`, "DELETE");
  }), true);
  erase.classList.add("pericolo");
  viewer.replaceChildren(card(p, true), row(button("Chiudi", () => viewer.close(), true), button("Salva", () => save(p))),
    row(p.verdict === "kept" ? null : button("Lo tengo", verdict("kept"), true),
      p.verdict === "discarded" ? null : button("Scartalo", verdict("discarded"), true), erase), line);
  viewer.showModal();
}
viewer.addEventListener("click", (event) => { if (event.target === viewer) viewer.close(); });

function gallery() {
  drawnWall = JSON.stringify(status.portraits);
  const shown = status.portraits.filter((p) => p.state !== "failed" && (p.verdict === "discarded") === showDiscarded);
  const discarded = status.portraits.filter((p) => p.verdict === "discarded").length;
  const items = shown.map((p) => p.state === "waiting"
    ? make("div", { className: "cartolina" }, make("div", { className: "in-arrivo", textContent: "🖌️" }), make("strong", { textContent: p.name }), make("span", { textContent: "in arrivo..." }))
    : make("button", { type: "button", onclick: () => openPortrait(p) }, card(p)));
  show(make("h2", { textContent: showDiscarded ? "Gli scartati" : "La galleria", style: "margin: 0" }),
    items.length ? make("div", { className: "muro" }, ...items)
      : panel(make("p", { textContent: showDiscarded ? "Nessun ritratto scartato." : "Ancora nessun ritratto: il primo ti aspetta nella stanza Disegna." })),
    discarded || showDiscarded ? row(button(showDiscarded ? "Torna alla galleria" : `Vedi gli scartati (${discarded})`,
      () => { showDiscarded = !showDiscarded; gallery(); }, true)) : null);
}

// The decoration and the wishes -----------------------------------------------------------
async function lookRoom() {
  const look = { ...status.look };
  const line = alertLine();
  const field = (key, text, longest) => {
    const input = make("input", { id: `look-${key}`, value: look[key], maxLength: longest, autocomplete: "off" });
    input.addEventListener("input", () => { look[key] = input.value; dress(look); });
    return [make("label", { htmlFor: input.id, textContent: text }), input];
  };
  const chooser = (key, title) => {
    const group = make("div", { className: "scelta-aspetto" }, ...Object.entries(status.look_choices[key]).map(([id, text]) => {
      const one = button(text, () => {
        look[key] = id;
        if (key === "palette") look.accent = ""; // a new palette comes with its own colour
        for (const b of group.children) b.setAttribute("aria-pressed", b === one);
        dress(look);
      });
      if (key === "palette" || key === "lettering") one.dataset[key] = id;
      one.setAttribute("aria-pressed", look[key] === id);
      return one;
    }));
    group.setAttribute("role", "group");
    group.setAttribute("aria-label", title);
    return [make("h3", { textContent: title }), group];
  };
  const accent = make("input", { type: "color", id: "look-accent", value: look.accent || "#a8475c" });
  accent.addEventListener("input", () => { look.accent = accent.value; dress(look); });
  const saved = action(line, async () => {
    status.look = await call("/aspetto", "POST", look);
    dress(status.look);
    line.textContent = `Fatto: ${words().the} è ${words().dressed} così.`;
  });
  const wishBox = make("section", { className: "pannello" });
  const here = show(panel(make("h2", { textContent: `Vesti ${words().the}` }),
    make("p", { className: "tenue", textContent: "Tocca e guarda: cambia tutto subito, ma resta solo se salvi." }),
    make("div", { className: "campi-aspetto" }, ...field("name", "Il nome", 50), ...field("motto", "Il motto", 90), ...field("sign", "L'insegna (un'emoji)", 8)),
    ...chooser("palette", "Colori"),
    make("div", { className: "campi-aspetto" }, make("label", { htmlFor: "look-accent", textContent: "Oppure un colore tutto tuo per scritte e pulsanti" }), accent),
    ...chooser("lettering", "Scrittura"), ...chooser("frame", "Cornici dei ritratti"), ...chooser("pattern", "Motivo dello sfondo"),
    row(button("Annulla", () => enterRoom("look"), true), button("Salva", saved)), line), wishBox);

  const text = make("textarea", { rows: 3, maxLength: 1000, id: "wish", placeholder: "Vorrei che..." });
  const wishLine = alertLine();
  const draw = (wishes) => wishBox.replaceChildren(make("h2", { textContent: "Vorrei che..." }),
    make("label", { htmlFor: "wish", textContent: `Qualcosa che qui non c'è? Scrivilo: arriva a ${status.keeper}.` }), text,
    make("div", { style: "margin-top: 0.7em" }, button("Manda il desiderio", action(wishLine, async () => {
      const all = await call("/desideri", "POST", { text: text.value });
      text.value = "";
      draw(all);
    }))), wishLine,
    ...wishes.map((w) => make("div", { className: "desiderio" }, w.text,
      make("small", { textContent: w.done ? `✓ Fatto${w.reply ? ": " + w.reply : ""}` : w.reply || "In attesa" }))));
  try {
    const wishes = await call("/desideri");
    if (here === screen) draw(wishes);
  } catch (error) { wishBox.replaceChildren(make("p", { textContent: error.message })); }
}

// The memory ------------------------------------------------------------------------------
async function memoryRoom() {
  const here = show(thinking("Sfoglio il quaderno..."));
  try {
    const memory = await call("/gusti");
    if (here === screen) drawMemory(memory);
  } catch (error) { if (here === screen) failed(error.message, memoryRoom); }
}

function drawMemory(memory) {
  const line = alertLine();
  const change = (path, method, data) => action(line, async () => drawMemory(await call(path, method, data)));
  const own = make("input", { maxLength: 160, autocomplete: "off", placeholder: "Per esempio: mi piacciono i colori del mare" });
  own.setAttribute("aria-label", "Un tuo gusto");
  const form = make("form", { className: "altro-volto" }, own, make("button", { textContent: "Aggiungi" }));
  form.addEventListener("submit", (event) => { event.preventDefault(); change("/gusti", "POST", { text: own.value })(); });
  const wipe = button("Dimentica tutto", action(line, async () => {
    if (!window.confirm(`Cancellare tutto quello che ${words().the} ha imparato? I ritratti restano, i ricordi no.`)) return;
    drawMemory(await call("/memoria", "DELETE"));
  }), true);
  wipe.classList.add("pericolo");
  show(panel(make("h2", { textContent: "Che cosa ho capito di te" }),
    memory.learning ? null : make("p", { textContent: "La memoria è spenta: non annoto niente e non uso quello che so." }),
    ...memory.tastes.map((t) => make("div", { className: "gusto" },
      make("span", {}, t.text, t.state === "mine" ? make("small", { textContent: "scritto da te" }) : null),
      button(t.state === "mine" ? "Togli" : "Non è vero", change(`/gusti/${t.id}`, "DELETE"), true))),
    memory.tastes.length ? null : make("p", { textContent: "Ancora niente. Dopo qualche ritratto tenuto o scartato, qui compaiono le prime frasi." }),
    make("p", { textContent: "Vuoi dirmelo tu?", style: "margin-top: 1em" }), form, line),
  memory.styles.length ? panel(make("h2", { textContent: "Gli stili" }), ...memory.styles.map((s) => make("div", { className: "gusto" },
    make("span", { textContent: s.text }), make("small", { textContent: `tenuti ${s.kept}, scartati ${s.discarded}` })))) : null,
  panel(make("h2", { textContent: "I tuoi ricordi" }),
    make("p", { textContent: `Finora: ${memory.choices} risposte e ${memory.judged} giudizi sui ritratti. Li cura ${status.keeper}, che può usarli anche per altri suoi progetti personali.` }),
    row(button(memory.learning ? "Spegni la memoria" : "Accendi la memoria", change("/memoria", "POST", { on: !memory.learning }), true),
      make("a", { className: "link-pulsante", href: `${api}/dati`, download: "", textContent: "Scarica tutto" }), wipe),
    note("Le frasi le scrive Claude leggendo le scelte e le descrizioni dei ritratti, mai le foto.")),
  row(button("Esci da questo dispositivo", action(line, async () => { await call("/esci", "POST"); door(); }), true)));
}

// The heartbeat -----------------------------------------------------------------------------
async function refresh() {
  try {
    status = await call("");
  } catch (error) {
    if (error.code === 401 && status) door();  // the password was changed
    throw error;
  }
  if (room !== "look") dress(status.look);
  if (mine) {
    const p = status.portraits.find((one) => one.id === mine);
    if (p?.state === "waiting") return;
    if (room !== "draw") { if (room === "gallery" && !viewer.open) gallery(); return; } // it waits in the first room
    if (!p) failed("Questo ritratto è stato cancellato.");
    else if (p.state === "ready") result(p);
    else failed(p.error, draw);
  } else if (room === "gallery" && !viewer.open && JSON.stringify(status.portraits) !== drawnWall) gallery();
}

async function open() {
  await refresh();
  // A restyling made for this shop alone. After the door: before it, there is nothing to dress.
  if (!document.getElementById("custom")) document.head.append(make("link", { id: "custom", rel: "stylesheet", href: `${api}/aspetto.css` }));
  if (status.welcomed) enterRoom("draw"); else welcome();
}

async function loop() {
  // Nothing else can change by itself: the page asks only while a portrait is on its way.
  if ((mine || status?.portraits.some((p) => p.state === "waiting")) && !document.hidden) await refresh().catch(() => {});
  setTimeout(loop, 2000);
}
viewer.addEventListener("close", () => { if (room === "gallery" && status) gallery(); });

const manifest = `/di/${shop}/manifest.webmanifest`;
document.head.append(make("link", { rel: "manifest", href: manifest }));
// Before the door opens the page knows only this: whether it is a shop or an atelier.
fetch(manifest).then((answer) => answer.json()).then((m) => {
  if (!status && m.name) dress({ ...m.first_look, name: m.name });
}).catch(() => {});
open().catch((error) => {
  if (error.code === 401) door();
  else show(panel(make("h2", { textContent: "Qui non risponde nessuno" }), make("p", { textContent: error.message }), row(button("Riprova", () => window.location.reload()))));
}).then(loop);
