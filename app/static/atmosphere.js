// The atmosphere of the TV: what makes a still picture feel alive.
//
// Three small effects, all drawn by the browser, with no files and no cost:
// 1. Particles over the background: snow, rain, embers by the fire, fireflies
//    in the woods at night, dust in ruins, fog. They depend on the place, the
//    time of day and the weather chosen by the master with cambia_scena.
// 2. A title card: when the scene changes, its name appears in the middle of
//    the screen for a few seconds, like a chapter in a film.
// 3. The story fills up with the voice: the words not yet read are dimmer and
//    light up as the narrator reaches them.
//
// The slow zoom on the background is pure CSS (see style.css, "Ken Burns").
// Everything respects "reduce motion" in the system settings.

const Atmosphere = (() => {
  const still = () => window.matchMedia("(prefers-reduced-motion: reduce)").matches;

  // Particles ---------------------------------------------------------------
  // Which particles for which scene. The weather wins over the place.
  function kindFor(place, moment, weather) {
    if (weather === "neve" || weather === "pioggia" || weather === "nebbia") return weather;
    if (place === "locanda" || place === "castello") return "braci";
    if ((place === "foresta" || place === "palude") && moment !== "giorno") return "lucciole";
    if (["rovine", "tempio", "sotterraneo", "grotta"].includes(place)) return "polvere";
    return null;
  }

  // How each kind of particle is born and moves. Speeds are in screen heights
  // per second, so the effect looks the same on any TV.
  const KINDS = {
    neve: { count: 110, born: (p) => ({ x: Math.random(), y: p ? Math.random() : -0.02, r: 1 + Math.random() * 2.5,
      vx: 0, vy: 0.03 + Math.random() * 0.04, sway: Math.random() * 6, a: 0.55 + Math.random() * 0.4 }),
      color: "255,255,255" },
    pioggia: { count: 160, born: (p) => ({ x: Math.random() * 1.2, y: p ? Math.random() : -0.05, r: 1,
      vx: -0.12, vy: 0.9 + Math.random() * 0.5, a: 0.25 + Math.random() * 0.25 }),
      color: "190,210,235", streak: true },
    braci: { count: 40, born: (p) => ({ x: 0.1 + Math.random() * 0.8, y: p ? Math.random() : 1.02, r: 0.8 + Math.random() * 1.8,
      vx: 0, vy: -(0.03 + Math.random() * 0.05), sway: Math.random() * 6, a: 0.5 + Math.random() * 0.5, life: 0 }),
      color: "255,160,70", glow: true },
    lucciole: { count: 30, born: () => ({ x: Math.random(), y: 0.45 + Math.random() * 0.5, r: 1.5 + Math.random() * 1.5,
      vx: 0, vy: 0, sway: Math.random() * 6, a: Math.random(), wander: true }),
      color: "220,255,140", glow: true },
    polvere: { count: 50, born: () => ({ x: Math.random(), y: Math.random(), r: 0.6 + Math.random() * 1.4,
      vx: 0.004, vy: -0.004, sway: Math.random() * 6, a: 0.15 + Math.random() * 0.25, wander: true }),
      color: "235,220,190" },
    nebbia: { count: 9, born: (p) => ({ x: p ? Math.random() : -0.4, y: 0.45 + Math.random() * 0.5, r: 180 + Math.random() * 200,
      vx: 0.006 + Math.random() * 0.01, vy: 0, a: 0.1 + Math.random() * 0.08, cloud: true }),
      color: "220,225,235" },
  };

  let canvas = null, ctx = null, kind = null, particles = [], last = 0, running = false;

  function setup() {
    canvas = document.createElement("canvas");
    canvas.className = "particelle";
    canvas.setAttribute("aria-hidden", "true");
    // Right after the background, so it is drawn above it and below everything else.
    const background = document.getElementById("sfondo-scena");
    (background || document.body.firstChild).after(canvas);
    ctx = canvas.getContext("2d");
    const fit = () => {
      const ratio = Math.min(window.devicePixelRatio || 1, 2);
      canvas.width = innerWidth * ratio;
      canvas.height = innerHeight * ratio;
      ctx.setTransform(ratio, 0, 0, ratio, 0, 0);
    };
    addEventListener("resize", fit);
    fit();
  }

  function frame(now) {
    if (!kind) { running = false; return; }
    const dt = Math.min(0.05, (now - last) / 1000 || 0);
    last = now;
    const w = innerWidth, h = innerHeight, spec = KINDS[kind];
    ctx.clearRect(0, 0, w, h);
    for (let i = 0; i < particles.length; i++) {
      const p = particles[i];
      const t = now / 1000;
      if (p.wander) {
        // Fireflies and dust drift around a point and blink.
        p.x += Math.sin(t * 0.5 + p.sway) * 0.0006 + (p.vx || 0) * dt;
        p.y += Math.cos(t * 0.4 + p.sway * 2) * 0.0005 + (p.vy || 0) * dt;
        if (p.x < -0.05 || p.x > 1.05 || p.y < -0.05 || p.y > 1.05) particles[i] = spec.born(true);
      } else {
        p.x += (p.vx + (p.sway !== undefined ? Math.sin(t + p.sway) * 0.01 : 0)) * dt;
        p.y += p.vy * dt;
        if (p.y > 1.05 || p.y < -0.05 || p.x > 1.4 || p.x < -0.6) particles[i] = spec.born(false);
      }
      const x = p.x * w, y = p.y * h;
      let alpha = p.a;
      if (kind === "lucciole") alpha = 0.2 + 0.8 * Math.abs(Math.sin(t * 0.8 + p.sway * 3));
      if (kind === "braci") alpha = p.a * Math.min(1, Math.max(0, (p.y - 0.1) * 1.5));
      if (spec.streak) {
        ctx.strokeStyle = `rgba(${spec.color},${alpha})`;
        ctx.lineWidth = 1;
        ctx.beginPath();
        ctx.moveTo(x, y);
        ctx.lineTo(x + p.vx * 30, y + p.vy * 30);
        ctx.stroke();
      } else if (p.cloud) {
        const g = ctx.createRadialGradient(x, y, 0, x, y, p.r);
        g.addColorStop(0, `rgba(${spec.color},${alpha})`);
        g.addColorStop(1, `rgba(${spec.color},0)`);
        ctx.fillStyle = g;
        ctx.fillRect(x - p.r, y - p.r, p.r * 2, p.r * 2);
      } else {
        ctx.fillStyle = `rgba(${spec.color},${alpha})`;
        if (spec.glow) { ctx.shadowColor = `rgba(${spec.color},0.9)`; ctx.shadowBlur = p.r * 4; }
        ctx.beginPath();
        ctx.arc(x, y, p.r, 0, Math.PI * 2);
        ctx.fill();
        ctx.shadowBlur = 0;
      }
    }
    requestAnimationFrame(frame);
  }

  function particlesFor(place, moment, weather) {
    if (!canvas) setup();
    const wanted = still() ? null : kindFor(place, moment, weather);
    if (wanted === kind) return;
    kind = wanted;
    canvas.classList.remove("visibile");
    if (!kind) { ctx.clearRect(0, 0, innerWidth, innerHeight); return; }
    particles = Array.from({ length: KINDS[kind].count }, () => KINDS[kind].born(true));
    requestAnimationFrame(() => canvas.classList.add("visibile"));
    if (!running) { running = true; last = performance.now(); requestAnimationFrame(frame); }
  }

  // Title card ---------------------------------------------------------------
  let card = null;
  // The title comes, stays and goes in one CSS animation (style.css). Before
  // the 5/12 fix a timer took it away after 3.5 seconds, but it was shown two
  // animation frames later: with the TV window covered or in the background
  // the browser pauses the frames, the timer came first, and the title was
  // shown after it, for good.
  function sceneTitle(text) {
    if (!text) return;
    if (!card) {
      card = document.createElement("div");
      card.className = "titolo-scena";
      card.setAttribute("aria-hidden", "true");
      card.addEventListener("animationend", () => card.classList.remove("on"));
      document.body.append(card);
    }
    card.textContent = text;
    card.classList.remove("on");
    void card.offsetWidth;  // the browser takes note: the animation starts again from zero
    card.classList.add("on");
  }

  // The story filling up with the voice -------------------------------------
  // Every piece of text on screen (a "segment", see comic.js) is split into
  // words, and each word remembers where it starts in the original text. While
  // the narrator reads this text, the words beyond what it has read stay dim,
  // and the block being read (a caption or a balloon) is marked as speaking:
  // its portrait lights up.
  let following = null;
  function followVoice(segments, text, isReading, progress) {
    if (still()) return;
    const words = [];
    for (const segment of segments) {
      let offset = segment.start;
      segment.el.replaceChildren(...segment.text.split(/(\s+)/).map((piece) => {
        const start = offset;
        offset += piece.length;
        if (!piece.trim()) return document.createTextNode(piece);
        const span = document.createElement("span");
        span.textContent = piece;
        span.className = "da-leggere";
        words.push({ span, start });
        return span;
      }));
    }
    const length = text.length || 1;
    const mine = following = {};
    const began = performance.now();
    let started = false;
    const reveal = () => {
      words.forEach((w) => w.span.classList.remove("da-leggere"));
      segments.forEach((s) => s.block && s.block.classList.remove("parla"));
    };
    (function step() {
      if (following !== mine) return reveal();
      const reading = isReading(text);
      if (reading) started = true;
      // Finished, replaced, or the voice never started (four seconds): show it all.
      if ((started && !reading) || (!started && performance.now() - began > 4000)) return reveal();
      if (reading) {
        if (progress() >= 1) return reveal();
        const done = progress() * length;
        // A few words ahead of the voice, so the eyes lead the ears a little.
        for (const w of words) w.span.classList.toggle("da-leggere", w.start > done + 25);
        // The block the voice is in: the last one that starts before this point.
        const current = segments.filter((s) => s.start <= done).pop() || segments[0];
        segments.forEach((s) => s.block && s.block.classList.toggle("parla", s.block === current.block));
      }
      requestAnimationFrame(step);
    })();
  }

  return { particlesFor, sceneTitle, followVoice, kindFor };
})();
