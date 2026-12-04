// The comic on the TV: who speaks is shown with a portrait and a balloon.
//
// Comic books have two kinds of text. The narrator speaks in rectangular
// captions; the characters speak in round balloons that point at them. The
// TV does the same:
// - the master's narration is a caption, next to the master's portrait;
// - a line of a non player character ("Mastro Oreste: «Benvenuti!»", a
//   paragraph of its own, as the master is asked to write) is a balloon on
//   the left, with that character's portrait;
// - the action written by a player is a balloon on the right, with the
//   portrait of their character.
//
// Pieraldo, the master, has two faces: "master" while he narrates the game,
// "master-locandiere" while, as the innkeeper, he tells the story before the
// characters (app/innkeeper.py).
//
// Portraits: if the campaign has an image for that name (the ritratti/ folder,
// listed in the room state), the TV shows it. Otherwise it draws a comic face
// by itself, in SVG, always the same for the same name.

const Comic = (() => {
  let codice = "";
  let images = {};       // slug -> version, the names that have an image
  let masterName = "Master";

  // The same rule as the server: "Mastro Oreste" -> "mastro-oreste".
  function slug(name) {
    return String(name).normalize("NFKD").replace(/[̀-ͯ]/g, "").toLowerCase()
      .replace(/[^a-z0-9]+/g, "-").replace(/^-+|-+$/g, "").slice(0, 40);
  }

  // A drawn face ---------------------------------------------------------------
  const SKINS = ["#f3d2b3", "#e8b991", "#d69e74", "#b47852", "#8a5a3c", "#f7dfc9"];
  const HAIRS = ["#2b1d14", "#5a3a22", "#8b5a2b", "#c98b3c", "#e3c27a", "#9a9a9a", "#e9e4da", "#7a2e1f"];
  const CLOTHES = ["#7b2d26", "#2f4f6f", "#3f6b3a", "#6b4a8a", "#8a6a2f", "#2e2e3a", "#9a3f5c", "#33605e"];
  const BACKS = ["#f2c14e", "#7fb7d9", "#e58a6b", "#9bd08a", "#c9a3e6", "#f0a8b8", "#8fd3c7"];
  // Behind every character, drawn or made by Google, the same plain parchment:
  // no scenery, so a portrait never gets mixed up with the scene behind it.
  const PARCHMENT = "#eadbc0";

  function face(name, isMaster) {
    const r = generatore(`ritratto-${name}`);
    const pick = (list) => list[Math.floor(r() * list.length)];
    const skin = pick(SKINS), hair = pick(HAIRS), cloth = pick(CLOTHES), back = PARCHMENT;
    pick(BACKS);  // still drawn, so that every face stays the one it was before
    const style = Math.floor(r() * 6);         // the hair: short, long, bald, bun, hood, hat
    const beard = !isMaster && r() < 0.3;
    const id = `p${Math.random().toString(36).slice(2, 8)}`;
    const ink = 'stroke="#111" stroke-width="3" stroke-linejoin="round"';
    let back_hair = "", front_hair = "";
    if (isMaster) {
      // The master: a hood and a lantern, like a storyteller by the fire.
      back_hair = `<path d="M18 92 Q14 30 50 18 Q86 30 82 92 Z" fill="#3b2a4f" ${ink}/>`;
      front_hair = `<path d="M28 52 Q30 26 50 24 Q70 26 72 52 Q62 34 50 34 Q38 34 28 52 Z" fill="#3b2a4f" ${ink}/>` +
        `<circle cx="80" cy="74" r="7" fill="#ffd76a" stroke="#111" stroke-width="2.5"/>` +
        `<circle cx="80" cy="74" r="13" fill="#ffd76a" opacity="0.35"/>`;
    } else if (style === 0) {
      front_hair = `<path d="M30 46 Q30 22 50 22 Q72 22 70 46 Q64 32 50 32 Q36 32 30 46 Z" fill="${hair}" ${ink}/>`;
    } else if (style === 1) {
      back_hair = `<path d="M26 80 Q22 24 50 22 Q78 24 74 80 Z" fill="${hair}" ${ink}/>`;
      front_hair = `<path d="M30 44 Q34 24 50 24 Q66 24 70 44 Q60 32 48 34 Q38 36 30 44 Z" fill="${hair}" ${ink}/>`;
    } else if (style === 2) {
      front_hair = `<path d="M30 50 Q28 40 32 38 M70 50 Q72 40 68 38" fill="none" ${ink}/>`;
    } else if (style === 3) {
      back_hair = `<circle cx="50" cy="18" r="9" fill="${hair}" ${ink}/>`;
      front_hair = `<path d="M30 46 Q30 24 50 24 Q70 24 70 46 Q62 30 50 30 Q38 30 30 46 Z" fill="${hair}" ${ink}/>`;
    } else if (style === 4) {
      back_hair = `<path d="M20 92 Q16 30 50 20 Q84 30 80 92 Z" fill="${cloth}" ${ink}/>`;
      front_hair = `<path d="M30 50 Q32 28 50 26 Q68 28 70 50 Q60 36 50 36 Q40 36 30 50 Z" fill="${cloth}" ${ink}/>`;
    } else {
      front_hair = `<path d="M24 38 L76 38 L66 32 L54 4 L44 30 L34 32 Z" fill="${cloth}" ${ink}/>`;
    }
    const eyeY = 50, gap = 9;
    const eyes = `<ellipse cx="${50 - gap}" cy="${eyeY}" rx="3.2" ry="4" fill="#111"/><ellipse cx="${50 + gap}" cy="${eyeY}" rx="3.2" ry="4" fill="#111"/>` +
      `<circle cx="${51 - gap}" cy="${eyeY - 1.5}" r="1.1" fill="#fff"/><circle cx="${51 + gap}" cy="${eyeY - 1.5}" r="1.1" fill="#fff"/>` +
      `<path d="M${44 - gap} ${eyeY - 7} L${56 - gap} ${eyeY - 8 + r() * 3}" stroke="#111" stroke-width="2.5" stroke-linecap="round"/>` +
      `<path d="M${44 + gap} ${eyeY - 8 + r() * 3} L${56 + gap} ${eyeY - 7}" stroke="#111" stroke-width="2.5" stroke-linecap="round"/>`;
    const mouth = beard
      ? `<path d="M34 58 Q36 84 50 86 Q64 84 66 58 Q58 66 50 64 Q42 66 34 58 Z" fill="${hair}" ${ink}/><path d="M44 66 Q50 70 56 66" fill="none" stroke="#111" stroke-width="2.5" stroke-linecap="round"/>`
      : `<path d="M43 64 Q50 ${68 + r() * 3} 57 64" fill="none" stroke="#111" stroke-width="2.5" stroke-linecap="round"/>`;
    return `<svg viewBox="0 0 100 100" aria-hidden="true">
      <defs><pattern id="${id}" width="6" height="6" patternUnits="userSpaceOnUse"><circle cx="3" cy="3" r="1.3" fill="#000" opacity="0.18"/></pattern></defs>
      <rect width="100" height="100" fill="${back}"/><rect width="100" height="100" fill="url(#${id})"/>
      ${back_hair}
      <path d="M16 100 Q18 78 50 76 Q82 78 84 100 Z" fill="${isMaster ? "#3b2a4f" : cloth}" ${ink}/>
      <rect x="43" y="66" width="14" height="12" fill="${skin}" ${ink}/>
      <ellipse cx="50" cy="52" rx="20" ry="23" fill="${skin}" ${ink}/>
      <circle cx="${50 - 14}" cy="60" r="3.5" fill="#e0675a" opacity="0.35"/><circle cx="${50 + 14}" cy="60" r="3.5" fill="#e0675a" opacity="0.35"/>
      ${eyes}${mouth}${front_hair}
    </svg>`;
  }

  // The portrait of a name: the image of the campaign, or the drawn face.
  // host: Pieraldo as the innkeeper, who tells the story before the
  // characters; without that image he keeps his master's face.
  function portrait(name, isMaster = false, host = false) {
    const box = document.createElement("figure");
    box.className = "ritratto";
    const key = host && images["master-locandiere"] !== undefined ? "master-locandiere"
      : isMaster || host ? "master" : slug(name);
    isMaster = isMaster || host;
    if (images[key] !== undefined) {
      const img = document.createElement("img");
      img.alt = "";
      img.src = `/api/stanze/${codice}/ritratti/${key}?v=${images[key]}`;
      // If the image does not load, the drawn face takes its place.
      img.onerror = () => { box.innerHTML = face(name, isMaster); };
      box.append(img);
    } else {
      box.innerHTML = face(name, isMaster);
    }
    return box;
  }

  // The story of the master, split into comic blocks ------------------------
  // A line of dialogue: a paragraph that starts with a name (capital letter,
  // at most five words), a colon and an opening quote.
  const LINE = /^([A-ZÀ-ÖØ-Ý][\wÀ-ÖØ-öø-ÿ'’.-]*(?: [\wÀ-ÖØ-öø-ÿ'’.-]+){0,4}):\s*([«"“][\s\S]*)$/;

  // Builds the blocks inside element and returns the "segments": every piece
  // of text on screen with where it starts in the original text. The voice
  // follows the original text, so this is how we know which word it is on.
  // options.host: the story is told by the innkeeper (the prologue), so the
  // captions show his innkeeper portrait instead of the master's.
  function renderStory(element, text, options = {}) {
    element.replaceChildren();
    const segments = [];
    const paragraphs = /[^\n]+(?:\n(?!\s*\n)[^\n]*)*/g;
    let m;
    let narration = null;
    while ((m = paragraphs.exec(text)) !== null) {
      const paragraph = m[0];
      const line = paragraph.trim().match(LINE);
      if (line) {
        narration = null;
        const quoteAt = m.index + paragraph.indexOf(line[2]);
        const block = document.createElement("div");
        block.className = "battuta png";
        const balloon = document.createElement("div");
        balloon.className = "nuvoletta";
        const who = document.createElement("span");
        who.className = "chi";
        who.textContent = line[1];
        const words = document.createElement("span");
        words.className = "parole";
        words.textContent = line[2];
        balloon.append(who, words);
        block.append(portrait(line[1]), balloon);
        element.append(block);
        segments.push({ el: words, text: line[2], start: quoteAt, block });
      } else {
        // Narration: consecutive paragraphs go in the same caption.
        if (!narration) {
          narration = document.createElement("div");
          narration.className = "didascalia";
          const block = document.createElement("div");
          block.className = "battuta narratore";
          block.append(portrait(masterName, true, Boolean(options.host)), narration);
          element.append(block);
          narration.block = block;
        } else {
          narration.append(document.createElement("br"), document.createElement("br"));
        }
        const words = document.createElement("span");
        words.textContent = paragraph;
        narration.append(words);
        segments.push({ el: words, text: paragraph, start: m.index, block: narration.block });
      }
    }
    return segments;
  }

  // An action written by a player: a balloon on the right, with their portrait.
  function renderAction(element, author, text) {
    const block = document.createElement("div");
    block.className = "battuta giocatore";
    const balloon = document.createElement("div");
    balloon.className = "nuvoletta";
    const who = document.createElement("span");
    who.className = "chi";
    who.textContent = author;
    const words = document.createElement("span");
    words.className = "parole";
    words.textContent = text;
    balloon.append(who, words);
    block.append(balloon, portrait(author));
    element.replaceChildren(block);
  }

  return {
    // From the room state: which names have an image, and the master's name.
    update(stato, room) {
      codice = room;
      images = stato.portraits || {};
      if (stato.master_name) masterName = stato.master_name;
    },
    renderStory,
    renderAction,
    portrait,
    face,
    slug,
    LINE,
  };
})();
