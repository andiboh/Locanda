// The solo game on the phone (app/solo_routes.py).
//
// The server keeps the game and decides everything; this page shows the last stretch
// of the story and sends what the player touches. Every move carries the number of the
// step it answers to, so a double tap or an old page can never play twice.

const field = (id) => document.getElementById(id);
const code = window.location.pathname.split("/").filter(Boolean).pop();
const API = `/api/solo/${code}`;

let gameId = null;    // the game on screen
let game = null;      // its last state from the server
let shown = null;     // the first line of the log on this screen (an index)
let timer = null;     // the next look at the server, while the master is telling
let busy = false;     // a request is on its way: no second tap

function make(tag, props = {}, ...children) {
  const node = Object.assign(document.createElement(tag), props);
  node.append(...children);
  return node;
}
const button = (text, className, onclick) => make("button", { type: "button", textContent: text, className, onclick });

function warn(text) {
  field("warning").textContent = text;
  field("warning").hidden = !text;
}

async function call(path, data) {
  let answer;
  try {
    answer = await fetch(API + path, data === undefined ? {} : {
      method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(data) });
  } catch (error) {
    throw new Error("La Locanda non risponde: controlla la connessione.");
  }
  const body = await answer.json().catch(() => ({}));
  if (!answer.ok) {
    const problem = new Error(typeof body.detail === "string" ? body.detail : "Qualcosa non ha funzionato: riprova.");
    problem.status = answer.status;
    throw problem;
  }
  return body;
}

function picture(place, moment, seed) {
  field("picture").innerHTML = sfondoSvg(place, moment, seed);
}

// The first page ---------------------------------------------------------------

async function welcome() {
  clearTimeout(timer);
  gameId = game = null;
  const state = await call("");
  document.title = state.title;
  picture("strada", "notte", "piuma");
  field("status").hidden = true;
  field("part").textContent = "Un'avventura per te";
  field("title").textContent = state.title;
  const hero = make("section", { className: "eroe" });
  if (state.hero.face) hero.append(make("img", { src: `${API}/volti/andiboh`, alt: "" }));
  hero.append(make("div", {}, make("h2", { textContent: state.hero.name }),
    make("p", { textContent: state.hero.description }), make("p", { textContent: `«${state.hero.line}»` })));
  field("page").replaceChildren(make("p", { textContent: state.tagline }), hero);

  const old = state.games.map((g) => button(
    g.phase === "ended" ? `Rileggi la fine di ${g.player}` : `Continua la partita di ${g.player}`,
    g.phase === "ended" ? "scelta" : "", () => open(g.id)));
  if (!state.open) {
    field("actions").replaceChildren(...old, make("p", { className: "attesa", textContent: "La serata è chiusa: non si cominciano altre partite." }));
    return;
  }
  const name = make("input", { maxLength: 30, autocomplete: "given-name", placeholder: "Il tuo nome", required: true });
  name.setAttribute("aria-label", "Il tuo nome");
  const form = make("form", {}, name, make("button", { textContent: "Comincia l'avventura" }));
  form.addEventListener("submit", (event) => {
    event.preventDefault();
    send(async () => open((await call("/partite", { player: name.value })).id));
  });
  field("actions").replaceChildren(...old, form);
}

// One game -----------------------------------------------------------------------

// Every tap goes through here: one at a time, and a problem is always shown.
async function send(work) {
  if (busy) return;
  busy = true;
  warn("");
  try {
    await work();
  } catch (error) {
    warn(error.message);
    // 409: the page was behind. The server knows where the story is.
    if (error.status === 409 && gameId) await refresh().catch(() => {});
  } finally {
    busy = false;
  }
}

async function open(id) {
  // The address remembers the game: a reload comes back here.
  history.replaceState(null, "", `#${id}`);
  gameId = id;
  shown = null;
  await refresh();
}

async function refresh() {
  const asked = gameId;
  const state = await call(`/partite/${asked}`);
  if (asked === gameId) receive(state);
}

const working = () => game && (game.phase === "judging" || game.phase === "telling");

function receive(state) {
  const before = game;
  game = state;
  clearTimeout(timer);
  // The stretch to show begins at the player's last action, or at the last scene
  // when the page has just been opened.
  const last = (who) => state.log.findLastIndex((line) => line.who === who);
  if (shown === null) shown = Math.max(last("scene"), last("player"), 0);
  else if (before && last("player") >= before.log.length) shown = last("player");
  draw(!before || before.step !== state.step || before.log.length !== state.log.length);
  if (working()) timer = setTimeout(() => look(), 900);
}

// A look at the server that failed is simply tried again: the phone may have been asleep.
async function look() {
  try {
    await refresh();
    warn("");
  } catch (error) {
    warn(error.message);
    if (error.status !== 404) timer = setTimeout(look, 3000);
  }
}
document.addEventListener("visibilitychange", () => { if (!document.hidden && working()) { clearTimeout(timer); look(); } });

function face(line) {
  return [...game.log.slice(0, line + 1)].reverse().find((l) => l.who === "scene").face;
}

function lineNode(line, index) {
  if (line.who === "player") return make("p", { className: "scelta-fatta", textContent: line.text });
  if (line.who === "event") return make("p", { className: "evento", textContent: line.text });
  if (line.who === "scene") return make("p", { className: "nemico", textContent: line.text });
  if (line.who === "pieraldo") {
    return make("div", { className: "battuta" }, make("img", { src: `${API}/volti/${face(index)}`, alt: "Pieraldo" }),
      make("p", { textContent: line.text }));
  }
  if (line.who === "roll") {
    const sign = line.bonus < 0 ? "−" : "+";
    return make("div", { className: `esito${line.success ? " riuscito" : ""}` }, make("b", { textContent: line.total }),
      make("span", { textContent: `${line.text}: ${line.die} ${sign} ${Math.abs(line.bonus)}, serviva ${line.target}. ${line.success ? "Riuscito!" : "Non è andata."}` }));
  }
  return make("p", { textContent: line.text });
}

function draw(fresh) {
  // A stretch that crosses into a new scene is shown in two pages: first how it went.
  const next = game.log.findIndex((line, i) => i > shown && line.who === "scene");
  const until = next < 0 ? game.log.length : next;
  const lines = game.log.slice(shown, until);
  const sceneAt = game.log.findLastIndex((line, i) => i <= shown && line.who === "scene");
  const scene = game.log[sceneAt];
  const here = next < 0;   // this is the last page: what the server says now is about it

  if (field("picture").dataset.scene !== String(sceneAt)) {
    field("picture").dataset.scene = sceneAt;
    picture(scene.place, scene.moment, `${game.title}-${scene.text}`);
  }
  const number = game.log.slice(0, sceneAt + 1).filter((l) => l.who === "scene").length;
  field("part").textContent = number === 1 ? game.title : `${game.title}, parte ${number}`;
  field("title").textContent = scene.text;
  field("status").hidden = false;
  field("hp").textContent = `❤️ ${game.hp} su ${game.hp_max}`;
  field("hp").setAttribute("aria-label", `Punti ferita: ${game.hp} su ${game.hp_max}`);
  field("feather").textContent = game.feather ? "🪶 accesa" : "🪶 spenta";
  field("feather").classList.toggle("spenta", !game.feather);

  const nodes = lines.map((line, i) => (line.who === "scene" ? null : lineNode(line, shown + i))).filter(Boolean);
  if (here && game.enemy && game.phase !== "ended") {
    nodes.push(make("p", { className: "nemico" }, `${game.enemy.name}, luci nella pancia:`,
      make("span", { textContent: "🔥".repeat(game.enemy.left) + "·".repeat(game.enemy.strength - game.enemy.left) })));
  }
  if (here && game.phase === "ended") {
    nodes.push(make("section", { className: "fine" }, make("h2", { textContent: "Fine del capitolo" }),
      make("p", { textContent: `Sul registro hai scritto: ${game.promise.replace(/^Scrivo: /, "").replace(/^«|»$/g, "")}` }),
      make("p", { textContent: `Andiboh guadagna ${game.xp} punti esperienza: ora ne ha ${game.growth.pe}, il livello ${game.growth.livello + 1} arriva a ${game.growth.pe_a}.` })));
  }
  if (here && working()) {
    nodes.push(make("div", { className: "attesa" }, make("img", { src: `${API}/volti/${scene.face}`, alt: "" }),
      make("p", { textContent: game.phase === "judging" ? "Pieraldo ci pensa su…" : "Pieraldo sfoglia il libro…" })));
  }
  if (sceneAt > 0 || shown > 0) {
    const all = make("details", { className: "riletta" }, make("summary", { textContent: "Rileggi dall'inizio" }));
    all.addEventListener("toggle", () => {
      if (all.open && all.childElementCount === 1) all.append(...game.log.slice(0, shown).map(lineNode));
    });
    nodes.unshift(all);
  }
  field("page").replaceChildren(...nodes);
  field("actions").replaceChildren(...(here ? moves() : [button("Continua", "", () => { shown = next; draw(true); })]));
  if (fresh) window.scrollTo({ top: 0 });
}

// What can be touched now.
function moves() {
  const at = game.step;
  const act = (move) => send(async () => receive(await call(`/partite/${gameId}/azione`, { step: at, ...move })));
  if (game.phase === "rolling") return dice(at);
  if (game.phase === "ended") return [button("Torna all'inizio", "secondario", leave)];
  if (game.phase !== "choosing") return [];
  const free = button("Faccio un'altra cosa…", "altro", () => {
    const words = make("textarea", { rows: 3, maxLength: 300, placeholder: "Scrivi o detta che cosa fai" });
    words.setAttribute("aria-label", "Che cosa fai");
    const form = make("form", {}, words, make("button", { textContent: "Faccio così" }),
      button("Torna alle scelte", "testo", () => draw(false)));
    form.addEventListener("submit", (event) => { event.preventDefault(); act({ words: words.value }); });
    field("actions").replaceChildren(form);
    words.focus();
  });
  return [...game.suggestions.map((text, i) => button(text, "scelta", () => act({ choice: i }))), free,
    button("Esci, la partita resta salvata", "testo", leave)];
}

function leave() {
  history.replaceState(null, "", window.location.pathname);
  send(welcome);
}

function dice(at) {
  const { label, bonus, target } = game.check;
  const die = make("button", { type: "button", className: "dado" });
  die.innerHTML = '<svg viewBox="0 0 100 100" aria-hidden="true"><polygon points="50,3 93,27 93,73 50,97 7,73 7,27"/>' +
    '<polygon points="50,20 80,70 20,70"/><text x="50" y="62">20</text></svg><span>Tocca per tirare</span>';
  die.onclick = () => send(async () => {
    const state = await call(`/partite/${gameId}/tiro`, { step: at });
    const result = state.log.findLast((line) => line.who === "roll");
    die.classList.add("rotola");
    die.querySelector("text").textContent = result.die;
    die.querySelector("span").textContent = result.success ? "Riuscito!" : "Non è andata…";
    await new Promise((done) => setTimeout(done, 1400));
    receive(state);
  });
  return [make("p", { className: "prova", textContent: `${label}: serve ${target}, e hai ${bonus < 0 ? "−" : "+"}${Math.abs(bonus)}` }), die];
}

send(async () => {
  const id = window.location.hash.slice(1);
  if (!/^[0-9a-f]{16}$/.test(id)) return welcome();
  try {
    await open(id);
  } catch (error) {
    if (error.status !== 404) throw error;
    history.replaceState(null, "", window.location.pathname);
    await welcome();
  }
});
