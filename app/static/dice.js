// The dice on the TV: when someone rolls, a big die appears in the middle of
// the screen, tumbles for a moment and stops on the result.
//
// The server has already rolled (the result is in the diary entry): here we
// only put on a little show. The animation shows random faces that slow down,
// like a real die losing speed, then lands on the true number with a bounce.
// Rolls that arrive while one is on screen wait their turn in a queue.
//
// A short sound goes with it, made by the browser with the Web Audio API (no
// audio files): a few clicks that thin out, like a die on a wooden table.

const DiceShow = (() => {
  const queue = [];
  let showing = false;
  let hurry = false;  // a new story arrived: shorten the pause on the result
  let stage = null;

  // The outline of each die, seen from above, on a 100 by 100 canvas.
  const SHAPES = {
    4: '<polygon points="50,8 94,88 6,88"/>',
    6: '<rect x="12" y="12" width="76" height="76" rx="12"/>',
    8: '<polygon points="50,4 94,50 50,96 6,50"/>',
    10: '<polygon points="50,4 92,40 76,92 24,92 8,40"/>',
    12: '<polygon points="50,4 90,24 96,64 70,94 30,94 4,64 10,24"/>',
    20: '<polygon points="50,3 93,27 93,73 50,97 7,73 7,27"/>' +
        '<polygon class="spigolo" points="50,22 78,70 22,70" />',
    100: '<circle cx="50" cy="50" r="44"/>',
  };

  function build() {
    stage = document.createElement("div");
    stage.className = "dice-stage";
    stage.setAttribute("aria-live", "polite");
    stage.hidden = true;
    stage.innerHTML = '<p class="dice-who"></p><div class="dice-row"></div>' +
      '<p class="dice-total"></p><p class="dice-outcome"></p>';
    document.body.append(stage);
  }

  function dieElement(faces) {
    const die = document.createElement("div");
    die.className = "die";
    die.innerHTML = `<svg viewBox="0 0 100 100" aria-hidden="true">${SHAPES[faces] || SHAPES[6]}</svg>` +
      '<span class="die-number"></span>';
    return die;
  }

  const wait = (ms) => new Promise((done) => setTimeout(done, ms));

  // Who rolls and why: "Franco tira per colpire il goblin".
  function title(entry) {
    const r = entry.risultato;
    const dice = (r.numero || 1) > 1 ? `${r.numero}d${r.facce}` : `d${r.facce}`;
    return entry.motivo ? `${entry.autore}, ${dice} per ${entry.motivo}` : `${entry.autore} tira il ${dice}`;
  }

  async function play(entry) {
    if (!stage) build();
    const r = entry.risultato;
    const rolls = r.tiri || [r.tiro];
    stage.querySelector(".dice-who").textContent = title(entry);
    const row = stage.querySelector(".dice-row");
    const dice = rolls.slice(0, 8).map(() => dieElement(r.facce));
    row.replaceChildren(...dice);
    row.classList.toggle("many", dice.length > 2);
    const total = stage.querySelector(".dice-total");
    const outcome = stage.querySelector(".dice-outcome");
    total.textContent = "";
    outcome.textContent = "";
    outcome.className = "dice-outcome";
    stage.className = "dice-stage";
    stage.hidden = false;
    requestAnimationFrame(() => stage.classList.add("on"));

    // The tumble: faces change fast, then slower and slower.
    const still = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    dice.forEach((d) => d.classList.toggle("rolling", !still));
    rattle();
    let delay = 45;
    for (let time = 0; time < 1300 && !still; time += delay, delay *= 1.12) {
      dice.forEach((d) => { d.querySelector(".die-number").textContent = 1 + Math.floor(Math.random() * r.facce); });
      await wait(delay);
    }
    dice.forEach((d, i) => {
      d.classList.remove("rolling");
      d.classList.add("landed");
      d.querySelector(".die-number").textContent = rolls[i];
    });
    thud();

    // The count, only when there is something to add up.
    if ((r.numero || 1) > 1 || r.modificatore) {
      const mod = r.modificatore ? `, ${r.modificatore > 0 ? "più" : "meno"} ${Math.abs(r.modificatore)} di bonus` : "";
      total.textContent = `${rolls.join(" più ")}${mod}: ${r.totale}`;
    }
    // A natural twenty or a one on the d20 deserves a moment of its own.
    const natural = r.facce === 20 && (r.numero || 1) === 1;
    if (natural && r.tiro === 20) { stage.classList.add("critical"); outcome.textContent = "Venti naturale!"; }
    else if (natural && r.tiro === 1) { stage.classList.add("fumble"); outcome.textContent = "Uno naturale..."; }
    if (entry.cd) {
      const ok = r.totale >= entry.cd;
      outcome.textContent = (outcome.textContent ? outcome.textContent + " " : "") + (ok ? "Riuscito!" : "Non basta.");
      outcome.classList.add(ok ? "ok" : "ko");
    }

    // Long enough to read the result, shorter if the story is moving on.
    for (let t = 0; t < 2600 && !(hurry && t > 900); t += 100) await wait(100);
    stage.classList.remove("on");
    await wait(450);
    stage.hidden = true;
  }

  async function next() {
    if (showing) return;
    showing = true;
    while (queue.length) {
      hurry = queue.length > 1;
      try { await play(queue.shift()); } catch (e) { console.warn("Dado sulla TV:", e); }
    }
    showing = false;
    hurry = false;
  }

  // Sound -----------------------------------------------------------------
  let audio = null;
  function context() {
    if (audio) return audio;
    const Ctx = window.AudioContext || window.webkitAudioContext;
    // Browsers only let a page make sound after someone touched it.
    if (!Ctx || (navigator.userActivation && !navigator.userActivation.hasBeenActive)) return null;
    audio = new Ctx();
    return audio;
  }
  // One click: a very short burst of noise through a filter, like wood on wood.
  function click(ctx, when, loud) {
    const length = Math.floor(ctx.sampleRate * 0.03);
    const buffer = ctx.createBuffer(1, length, ctx.sampleRate);
    const data = buffer.getChannelData(0);
    for (let i = 0; i < length; i++) data[i] = (Math.random() * 2 - 1) * Math.pow(1 - i / length, 4);
    const source = ctx.createBufferSource();
    source.buffer = buffer;
    const filter = ctx.createBiquadFilter();
    filter.type = "bandpass";
    filter.frequency.value = 1800 + Math.random() * 1600;
    filter.Q.value = 3;
    const gain = ctx.createGain();
    gain.gain.value = loud;
    source.connect(filter).connect(gain).connect(ctx.destination);
    source.start(when);
  }
  function rattle() {
    const ctx = context();
    if (!ctx) return;
    let when = ctx.currentTime + 0.02, gap = 0.05;
    for (let i = 0; i < 12; i++, gap *= 1.18) {
      click(ctx, when, 0.5 - i * 0.03);
      when += gap;
    }
  }
  // The landing: a low, soft knock.
  function thud() {
    const ctx = context();
    if (!ctx) return;
    const osc = ctx.createOscillator(), gain = ctx.createGain();
    osc.frequency.setValueAtTime(160, ctx.currentTime);
    osc.frequency.exponentialRampToValueAtTime(60, ctx.currentTime + 0.15);
    gain.gain.setValueAtTime(0.35, ctx.currentTime);
    gain.gain.exponentialRampToValueAtTime(0.001, ctx.currentTime + 0.2);
    osc.connect(gain).connect(ctx.destination);
    osc.start();
    osc.stop(ctx.currentTime + 0.22);
  }

  return {
    // A dice entry of the diary, just arrived (never the old ones on reload).
    show(entry) {
      if (!entry || !entry.risultato) return;
      queue.push(entry);
      next();
    },
    // The master is speaking again: no need to keep the result on screen long.
    hurry() { hurry = true; },
  };
})();
