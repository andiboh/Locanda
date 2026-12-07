// The camera on the scene, and the key moments.
//
// The camera: the master writes [inquadra: sinistra] in his story (app/cues.py)
// and, when the voice gets there, the scene slides and zooms towards that part
// of the picture, like a camera moving over a still painting. One picture,
// many shots: it costs nothing more than the scene itself.
//
// The key moments: [momento: stella-spezzata] opens a full screen page, like
// the splash page of a comic, with the paragraph that follows as the big
// caption. With an image ready in the campaign (momenti/stella-spezzata.png,
// see app/moments.py) the page shows it; without, it uses the scene itself,
// very close, darker at the edges, while Google paints the picture of the
// moment: when it arrives (a new state) it fades in on the open page.
//
// Both are driven by the dialogue box (dialogue_box.js), which knows where
// the voice is, or which page is on screen when there is no voice.

const Camera = (() => {
  // Where to look (a point of the picture, from 0 to 1) and how close.
  const SHOTS = {
    tutto: [0.5, 0.5, 1],
    sinistra: [0.27, 0.55, 1.7],
    destra: [0.73, 0.55, 1.7],
    centro: [0.5, 0.5, 1.5],
    alto: [0.5, 0.3, 1.6],
    basso: [0.5, 0.72, 1.6],
    vicino: [0.5, 0.55, 2.1],
  };
  let host = null;
  let current = "tutto";

  // To bring the point (fx, fy) to the middle of the screen at zoom s, the
  // picture moves by (0.5 - s * fx) of its size. Clamped, so that the edges
  // of the picture never come into view.
  function transformFor(shot) {
    const [fx, fy, s] = SHOTS[shot];
    if (s === 1) return "none";
    const clamp = (v) => Math.min(0, Math.max(1 - s, v));
    return `translate(${(clamp(0.5 - s * fx) * 100).toFixed(2)}%, ${(clamp(0.5 - s * fy) * 100).toFixed(2)}%) scale(${s})`;
  }

  function look(shot) {
    current = SHOTS[shot] ? shot : "tutto";
    if (host) {
      host.style.setProperty("--camera", transformFor(current));
      host.dataset.shot = current;
    }
  }

  return {
    attach(element) { host = element; },
    look,
    reset() { look("tutto"); },
    get shot() { return current; },
    SHOTS,
  };
})();

// The shots: [scena: navata-altare] in the story (app/shots.py). When the
// voice gets there, the picture of that shot replaces the picture of the
// place, until the next shot or until the group moves to a new place. If the
// picture is still being painted, the place stays and the shot comes in as
// soon as a state says it is ready. The phones follow the server's own idea
// of the shot on screen (stato.scene_shot), which is updated when the story
// is complete: a little earlier than the voice, and that is fine on a phone.
const Shot = (() => {
  let current = null;   // {name, place}
  let ready = {};
  let code = "";
  let place = null;
  let first = true;
  let redraw = () => {};

  return {
    update(stato, room) {
      code = room;
      ready = stato.shots || {};
      place = stato.scena;
      // A new place: its own picture again. Unless the server says the shot on
      // screen belongs to the new place: the master wrote [scena: ...] and then
      // moved there in the same turn (before 7/12 the crypt went back to the stairs).
      if (current && current.place !== place) {
        current = stato.scene_shot === current.name ? { name: current.name, place } : null;
      }
      // A TV that (re)connects in the middle of the evening takes the server's shot.
      if (first && !current && stato.scene_shot) current = { name: stato.scene_shot, place };
      first = false;
    },
    show(name) {
      if (current && current.name === name) return;
      current = { name, place };
      Camera.reset();
      redraw();
    },
    // The address of the picture on screen, or null: then the place's own.
    picture() {
      if (!current || ready[current.name] === undefined) return null;
      return `/api/stanze/${code}/inquadrature/${current.name}?v=${ready[current.name]}`;
    },
    onChange(fn) { redraw = fn; },
    get current() { return current; },
  };
})();

const KeyMoment = (() => {
  let page = null, image = null, caption = null, word = null;
  let code = "", images = {};
  let active = null;   // the cue on screen
  let shotBefore = null;

  function build() {
    page = document.createElement("div");
    page.className = "momento-chiave";
    page.hidden = true;
    page.setAttribute("aria-live", "polite");
    image = document.createElement("img");
    image.alt = "";
    caption = document.createElement("p");
    caption.className = "momento-didascalia";
    word = document.createElement("span");
    word.className = "momento-scritta";
    word.setAttribute("aria-hidden", "true");
    page.append(image, caption, word);
    // A tap closes it, in case someone wants the scene back at once.
    page.addEventListener("click", () => hide());
    document.body.append(page);
  }

  // The picture of the moment on the page, instead of the close-up of the scene.
  function showImage(name) {
    page.classList.remove("senza-immagine");
    image.src = `/api/stanze/${code}/momenti/${name}?v=${images[name]}`;
    image.hidden = false;
    if (shotBefore !== null) { Camera.look(shotBefore); shotBefore = null; }
  }

  function show(cue, text) {
    if (!page) build();
    const same = active && active.name === cue.name && active.at === cue.at;
    caption.textContent = text.slice(cue.at, cue.end).trim();
    if (same) return;   // the story got longer: only the caption changes
    active = cue;
    const ready = images[cue.name] !== undefined;
    page.classList.toggle("senza-immagine", !ready);
    if (ready) {
      showImage(cue.name);
    } else {
      image.removeAttribute("src");
      image.hidden = true;
      // No picture yet: the scene itself, very close.
      shotBefore = Camera.shot;
      Camera.look("vicino");
    }
    word.textContent = cue.word || "";
    word.hidden = !cue.word;
    page.hidden = false;
    document.body.classList.add("in-momento");
    // Only if it is still the moment on screen: two frames later it may be over already.
    requestAnimationFrame(() => requestAnimationFrame(() => { if (active === cue) page.classList.add("on"); }));
  }

  function hide(cue = null) {
    if (!active || (cue && (cue.name !== active.name || cue.at !== active.at))) return;
    active = null;
    page.classList.remove("on");
    document.body.classList.remove("in-momento");
    if (shotBefore !== null) { Camera.look(shotBefore); shotBefore = null; }
    setTimeout(() => { if (!active) page.hidden = true; }, 900);
  }

  return {
    update(stato, room) {
      code = room;
      images = stato.moments || {};
      // The picture painted for the moment on screen has just arrived.
      if (active && page && page.classList.contains("senza-immagine") && images[active.name] !== undefined) {
        showImage(active.name);
      }
    },
    show,
    hide,
    get active() { return active; },
  };
})();
