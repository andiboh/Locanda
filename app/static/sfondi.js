// Le immagini di sfondo delle scene, disegnate dal programma in SVG.
//
// Niente file di immagini e niente servizi a pagamento: ogni ambiente e' fatto di
// strati di sagome (montagne, alberi, case, onde) con i colori del momento del
// giorno. Un generatore di numeri casuali con un "seme" fa si' che la stessa
// scena venga disegnata sempre uguale, ma due scene diverse non si somiglino.

const AMBIENTI = {
  locanda: "La locanda",
  villaggio: "Il villaggio",
  citta: "La città",
  porto: "Il porto",
  mare: "Il mare aperto",
  foresta: "La foresta",
  palude: "La palude",
  montagna: "La montagna",
  strada: "La strada",
  rovine: "Le rovine",
  castello: "Il castello",
  tempio: "Il tempio",
  grotta: "La grotta",
  sotterraneo: "Il sotterraneo",
};
const MOMENTI = { giorno: "Giorno", tramonto: "Tramonto", notte: "Notte" };
// Gli interni non hanno cielo: il momento del giorno non cambia niente.
const INTERNI = new Set(["locanda", "tempio", "grotta", "sotterraneo"]);

// I colori del cielo e dei tre strati (lontano, medio, vicino) per ogni momento.
const COLORI = {
  giorno:   { cielo: ["#6f9cc4", "#d8e3dc"], lontano: "#8fa3ad", medio: "#56705f", vicino: "#2f3f33", luce: "#fff6d8", finestre: "#3b4a52", acqua: ["#4f7f9c", "#20394a"] },
  tramonto: { cielo: ["#2e2b4d", "#e3894f"], lontano: "#7a5263", medio: "#43303f", vicino: "#1f1720", luce: "#ffc27a", finestre: "#ffbf5e", acqua: ["#7d4f5a", "#1d1a2b"] },
  notte:    { cielo: ["#080c1c", "#26304d"], lontano: "#28314c", medio: "#181e35", vicino: "#0b0e1c", luce: "#e8eefc", finestre: "#ffcf73", acqua: ["#1b2846", "#070a16"] },
};

const L = 1600, A = 900;  // la tela: sedici noni, come la TV

// Numeri casuali ripetibili: generatore(seme) is in comune.js: the comic faces on the phone use it too.

const n = (x) => Math.round(x);

// Un crinale: una linea spezzata da sinistra a destra, chiusa in basso.
function crinale(caso, y, ampiezza, passi, colore, punte = false) {
  const punti = [];
  for (let i = 0; i <= passi; i++) {
    const x = (L / passi) * i;
    const alto = punte && i % 2 ? ampiezza * (0.6 + caso() * 0.4) : ampiezza * caso() * (punte ? 0.35 : 1);
    punti.push(`${n(x)},${n(y - alto)}`);
  }
  return `<polygon points="0,${A} ${punti.join(" ")} ${L},${A}" fill="${colore}"/>`;
}

// Abeti: triangoli sovrapposti su un tronco sottile.
function abeti(caso, y, quanti, altezza, colore) {
  let s = "";
  for (let i = 0; i < quanti; i++) {
    const x = caso() * L, h = altezza * (0.6 + caso() * 0.6), w = h * 0.38;
    s += `<polygon points="${n(x)},${n(y - h)} ${n(x - w)},${n(y)} ${n(x + w)},${n(y)}" fill="${colore}"/>`;
  }
  return s + `<rect x="0" y="${n(y)}" width="${L}" height="${A - n(y)}" fill="${colore}"/>`;
}

// Alberi a chioma tonda, per la strada e il villaggio.
function alberiTondi(caso, y, quanti, altezza, colore) {
  let s = "";
  for (let i = 0; i < quanti; i++) {
    const x = caso() * L, h = altezza * (0.7 + caso() * 0.5);
    s += `<rect x="${n(x - 4)}" y="${n(y - h * 0.5)}" width="8" height="${n(h * 0.5)}" fill="${colore}"/>`;
    s += `<circle cx="${n(x)}" cy="${n(y - h * 0.65)}" r="${n(h * 0.35)}" fill="${colore}"/>`;
  }
  return s;
}

// Case con il tetto a punta e le finestre accese la sera.
function case_(caso, y, quante, colore, finestre, alte = 1) {
  let s = "";
  for (let i = 0; i < quante; i++) {
    const w = 70 + caso() * 90, h = (60 + caso() * 70) * alte, x = (L / quante) * i + caso() * 40 - 20;
    s += `<rect x="${n(x)}" y="${n(y - h)}" width="${n(w)}" height="${n(h) + 2}" fill="${colore}"/>`;
    s += `<polygon points="${n(x - 10)},${n(y - h)} ${n(x + w / 2)},${n(y - h - 30 - caso() * 40)} ${n(x + w + 10)},${n(y - h)}" fill="${colore}"/>`;
    if (caso() < 0.3) s += `<rect x="${n(x + w * 0.7)}" y="${n(y - h - 50)}" width="12" height="40" fill="${colore}"/>`;
    for (let f = 0; f < 2; f++) {
      if (caso() < 0.65) s += `<rect x="${n(x + 14 + f * (w - 40))}" y="${n(y - h * 0.65)}" width="14" height="18" fill="${finestre}"/>`;
    }
  }
  return s + `<rect x="0" y="${n(y)}" width="${L}" height="${A - n(y)}" fill="${colore}"/>`;
}

// Edifici alti e torri, per la citta'.
function palazzi(caso, y, quanti, colore, finestre) {
  let s = "";
  for (let i = 0; i < quanti; i++) {
    const w = 60 + caso() * 80, h = 120 + caso() * 220, x = (L / quanti) * i - 20 + caso() * 30;
    s += `<rect x="${n(x)}" y="${n(y - h)}" width="${n(w)}" height="${n(h) + 2}" fill="${colore}"/>`;
    if (caso() < 0.35) {
      s += `<rect x="${n(x + w * 0.3)}" y="${n(y - h - 80)}" width="${n(w * 0.4)}" height="80" fill="${colore}"/>`;
      s += `<polygon points="${n(x + w * 0.25)},${n(y - h - 80)} ${n(x + w * 0.5)},${n(y - h - 150)} ${n(x + w * 0.75)},${n(y - h - 80)}" fill="${colore}"/>`;
    }
    for (let r = 0; r < 4; r++) for (let c = 0; c < 2; c++) {
      if (caso() < 0.35) s += `<rect x="${n(x + 12 + c * (w - 34))}" y="${n(y - h + 25 + r * 40)}" width="10" height="16" fill="${finestre}"/>`;
    }
  }
  return s + `<rect x="0" y="${n(y)}" width="${L}" height="${A - n(y)}" fill="${colore}"/>`;
}

// Canne di palude: steli sottili leggermente piegati, con la pannocchia in cima.
function canne(caso, y, quante, colore) {
  let s = "";
  for (let i = 0; i < quante; i++) {
    const x = caso() * L, h = 80 + caso() * 160, piega = (caso() - 0.5) * 40;
    s += `<path d="M${n(x)},${n(y)} Q${n(x + piega / 2)},${n(y - h / 2)} ${n(x + piega)},${n(y - h)}" stroke="${colore}" stroke-width="4" fill="none"/>`;
    if (caso() < 0.5) s += `<ellipse cx="${n(x + piega)}" cy="${n(y - h)}" rx="5" ry="16" fill="${colore}"/>`;
  }
  return s;
}

// Onde: linee chiare e sottili sull'acqua.
function onde(caso, da, a, quante, colore) {
  let s = "";
  for (let i = 0; i < quante; i++) {
    const y = da + caso() * (a - da), x = caso() * L, w = 40 + caso() * 120 * ((y - da) / (a - da) + 0.3);
    s += `<path d="M${n(x)},${n(y)} q${n(w / 4)},-6 ${n(w / 2)},0 t${n(w / 2)},0" stroke="${colore}" stroke-width="2" fill="none" opacity="0.35"/>`;
  }
  return s;
}

// Colonne, intere o spezzate.
function colonne(caso, y, quante, altezza, colore, spezzate) {
  let s = "";
  for (let i = 0; i < quante; i++) {
    const x = (L / quante) * (i + 0.5) + (caso() - 0.5) * 60, h = altezza * (spezzate ? 0.3 + caso() * 0.7 : 1), w = 46;
    s += `<rect x="${n(x - w / 2 - 8)}" y="${n(y - 16)}" width="${w + 16}" height="16" fill="${colore}"/>`;
    s += `<rect x="${n(x - w / 2)}" y="${n(y - h)}" width="${w}" height="${n(h)}" fill="${colore}"/>`;
    if (spezzate) s += `<polygon points="${n(x - w / 2)},${n(y - h)} ${n(x - w / 6)},${n(y - h - 18)} ${n(x + w / 5)},${n(y - h - 6)} ${n(x + w / 2)},${n(y - h - 22)} ${n(x + w / 2)},${n(y - h)}" fill="${colore}"/>`;
    else s += `<rect x="${n(x - w / 2 - 10)}" y="${n(y - h - 16)}" width="${w + 20}" height="16" fill="${colore}"/>`;
  }
  return s;
}

function stelle(caso, quante, finoA) {
  let s = "";
  for (let i = 0; i < quante; i++) {
    s += `<circle cx="${n(caso() * L)}" cy="${n(caso() * finoA)}" r="${(caso() * 1.6 + 0.4).toFixed(1)}" fill="#fff" opacity="${(0.3 + caso() * 0.6).toFixed(2)}"/>`;
  }
  return s;
}

// Il sole o la luna, con un alone.
function astro(momento, x, y, colori) {
  if (momento === "giorno") return `<circle cx="${x}" cy="${y}" r="150" fill="url(#alone)"/><circle cx="${x}" cy="${y}" r="42" fill="${colori.luce}"/>`;
  if (momento === "tramonto") return `<circle cx="${x}" cy="${y + 160}" r="220" fill="url(#alone)"/><circle cx="${x}" cy="${y + 160}" r="70" fill="${colori.luce}" opacity="0.9"/>`;
  return `<circle cx="${x}" cy="${y}" r="120" fill="url(#alone)"/><circle cx="${x}" cy="${y}" r="34" fill="${colori.luce}"/><circle cx="${x + 12}" cy="${y - 8}" r="30" fill="${colori.cielo[0]}" opacity="0.25"/>`;
}

// Lucciole o scintille che pulsano piano.
function lucciole(caso, quante, da, a, colore) {
  let s = "";
  for (let i = 0; i < quante; i++) {
    const durata = (2 + caso() * 3).toFixed(1);
    s += `<circle cx="${n(caso() * L)}" cy="${n(da + caso() * (a - da))}" r="${(2 + caso() * 2).toFixed(1)}" fill="${colore}">` +
      `<animate attributeName="opacity" values="0.1;1;0.1" dur="${durata}s" begin="${(caso() * 3).toFixed(1)}s" repeatCount="indefinite"/></circle>`;
  }
  return s;
}

// Una fiamma con il suo bagliore, per torce e camini.
// La luce sfuma dal centro verso l'esterno con una sfumatura radiale.
let contaBagliori = 0;
function bagliore(x, y, r, colore) {
  const id = `bagliore${contaBagliori++}`;
  return `<radialGradient id="${id}"><stop offset="0" stop-color="${colore}" stop-opacity="0.8"/>` +
    `<stop offset="0.35" stop-color="${colore}" stop-opacity="0.3"/><stop offset="1" stop-color="${colore}" stop-opacity="0"/></radialGradient>` +
    `<circle cx="${x}" cy="${y}" r="${r}" fill="url(#${id})">` +
    `<animate attributeName="opacity" values="0.85;1;0.8;0.95;0.85" dur="3s" repeatCount="indefinite"/></circle>`;
}

const DISEGNI = {
  montagna(caso, c, m) {
    // La neve: le stesse punte disegnate due volte, chiare e poi scure piu' in basso,
    // cosi' resta chiara solo la cima.
    const seme = caso();
    let s = `<g opacity="0.75">${crinale(generatore(seme), 430, 260, 8, c.luce, true)}</g>`;
    s += crinale(generatore(seme), 490, 260, 8, c.lontano, true);
    s += crinale(caso, 600, 200, 12, c.medio, true);
    s += abeti(caso, 800, 30, 120, c.vicino);
    return s;
  },
  foresta(caso, c) {
    return crinale(caso, 520, 80, 10, c.lontano) + abeti(caso, 600, 40, 200, c.medio) +
      `<rect x="0" y="540" width="${L}" height="120" fill="${c.luce}" opacity="0.08"/>` + abeti(caso, 820, 22, 380, c.vicino);
  },
  palude(caso, c, m) {
    let s = crinale(caso, 560, 60, 10, c.lontano) + abeti(caso, 600, 16, 110, c.medio);
    s += `<rect x="0" y="620" width="${L}" height="${A - 620}" fill="url(#acqua)"/>` + onde(caso, 640, 880, 30, c.luce);
    // Alberi morti: tronchi storti con due rami.
    for (let i = 0; i < 3; i++) {
      const x = 200 + caso() * 1200;
      s += `<path d="M${n(x)},700 L${n(x + 10)},440 M${n(x + 6)},540 L${n(x - 60)},470 M${n(x + 8)},500 L${n(x + 70)},430" stroke="${c.vicino}" stroke-width="12" fill="none" stroke-linecap="round"/>`;
    }
    s += canne(caso, 900, 70, c.vicino);
    if (m !== "giorno") s += lucciole(caso, 40, 450, 820, "#c8ff7a");
    return s;
  },
  mare(caso, c, m) {
    let s = `<rect x="0" y="520" width="${L}" height="${A - 520}" fill="url(#acqua)"/>`;
    s += `<rect x="1060" y="530" width="120" height="330" fill="${c.luce}" opacity="0.12"/>`;
    s += onde(caso, 530, 890, 80, c.luce);
    // Una nave lontana.
    s += `<path d="M300,520 L420,520 L400,540 L320,540 Z M360,520 L360,430 L405,505 Z" fill="${c.medio}"/>`;
    return s;
  },
  porto(caso, c, m) {
    let s = crinale(caso, 520, 50, 6, c.lontano);
    s += `<rect x="0" y="560" width="${L}" height="${A - 560}" fill="url(#acqua)"/>` + onde(caso, 570, 890, 50, c.luce);
    // Il faro, con il fascio di luce la sera.
    s += `<polygon points="1300,560 1320,360 1350,360 1370,560" fill="${c.medio}"/><rect x="1312" y="330" width="46" height="30" fill="${c.finestre}"/>`;
    if (m !== "giorno") s += `<polygon points="1335,345 700,250 700,420" fill="${c.finestre}" opacity="0.12"/>`;
    // Il molo con i pali, e due barche.
    s += `<rect x="0" y="700" width="900" height="26" fill="${c.vicino}"/>`;
    for (let x = 30; x < 900; x += 110) s += `<rect x="${x}" y="700" width="16" height="200" fill="${c.vicino}"/>`;
    s += `<rect x="0" y="726" width="900" height="174" fill="${c.vicino}" opacity="0.35"/>`;
    s += `<path d="M980,760 L1180,760 L1150,800 L1010,800 Z M1070,760 L1070,620 L1140,750 Z" fill="${c.vicino}"/>`;
    s += `<path d="M500,640 L620,640 L600,660 L520,660 Z" fill="${c.medio}"/>`;
    for (let x = 80; x < 900; x += 260) s += `<rect x="${x}" y="640" width="6" height="60" fill="${c.vicino}"/>` + bagliore(x + 3, 636, 18, c.finestre);
    return s;
  },
  villaggio(caso, c) {
    return crinale(caso, 520, 120, 8, c.lontano) + alberiTondi(caso, 640, 14, 110, c.medio) +
      `<rect x="0" y="630" width="${L}" height="${A - 630}" fill="${c.medio}"/>` + case_(caso, 780, 8, c.vicino, c.finestre);
  },
  citta(caso, c) {
    return palazzi(caso, 600, 18, c.lontano, c.finestre) + palazzi(caso, 820, 12, c.vicino, c.finestre);
  },
  strada(caso, c) {
    let s = crinale(caso, 520, 140, 8, c.lontano) + crinale(caso, 640, 60, 10, c.medio);
    s += alberiTondi(caso, 660, 10, 90, c.medio);
    s += `<polygon points="760,640 840,640 1200,${A} 400,${A}" fill="${c.luce}" opacity="0.14"/>`;
    s += alberiTondi(caso, 900, 4, 300, c.vicino);
    return s;
  },
  rovine(caso, c) {
    let s = crinale(caso, 560, 100, 8, c.lontano);
    s += colonne(caso, 700, 7, 300, c.medio, true);
    // Un arco ancora in piedi.
    s += `<path d="M560,760 L560,430 A140,140 0 0 1 840,430 L840,760 L790,760 L790,440 A90,90 0 0 0 610,440 L610,760 Z" fill="${c.vicino}"/>`;
    s += crinale(caso, 840, 60, 14, c.vicino);
    return s;
  },
  castello(caso, c) {
    let s = crinale(caso, 600, 160, 8, c.lontano);
    // Il castello in cima alla collina: mura merlate e tre torri.
    const merli = (x, y, w) => { let m = ""; for (let i = x; i < x + w; i += 24) m += `<rect x="${i}" y="${y - 16}" width="14" height="16" fill="${c.medio}"/>`; return m; };
    s += `<polygon points="300,${A} 700,520 900,520 1300,${A}" fill="${c.medio}"/>`;
    s += `<rect x="620" y="380" width="360" height="150" fill="${c.medio}"/>` + merli(620, 380, 360);
    for (const [x, h] of [[590, 260], [770, 330], [950, 240]]) {
      s += `<rect x="${x}" y="${530 - h}" width="70" height="${h}" fill="${c.medio}"/>` + merli(x, 530 - h, 70);
      s += `<rect x="${x + 28}" y="${530 - h + 50}" width="12" height="20" fill="${c.finestre}"/>`;
    }
    s += abeti(caso, 860, 26, 200, c.vicino);
    return s;
  },
  locanda(caso) {
    let s = `<rect width="${L}" height="${A}" fill="#2a1a10"/>`;
    for (let x = 0; x < L; x += 90) s += `<rect x="${x}" y="0" width="4" height="${A}" fill="#1a0f08"/>`;
    s += `<rect x="0" y="0" width="${L}" height="60" fill="#140b05"/>`;
    for (let x = 100; x < L; x += 380) s += `<rect x="${x}" y="0" width="50" height="${A}" fill="#1c1109"/>`;
    // Il camino acceso a sinistra.
    s += `<rect x="120" y="420" width="360" height="480" fill="#3b2f2a"/><path d="M170,${A} L170,560 A120,90 0 0 1 430,560 L430,${A} Z" fill="#0d0603"/>`;
    s += bagliore(300, 800, 260, "#ff8a2a") + bagliore(300, 820, 120, "#ffc15a");
    // La lanterna appesa e il bancone.
    s += `<line x1="1100" y1="60" x2="1100" y2="260" stroke="#0d0603" stroke-width="4"/><rect x="1080" y="260" width="40" height="56" rx="6" fill="#ffcf73"/>` + bagliore(1100, 288, 140, "#ffb24a");
    s += `<rect x="800" y="700" width="800" height="40" fill="#1a0f08"/><rect x="830" y="740" width="740" height="160" fill="#22140b"/>`;
    s += `<rect x="900" y="640" width="30" height="60" rx="6" fill="#4a3020"/><rect x="1300" y="650" width="26" height="50" rx="6" fill="#4a3020"/>`;
    return s;
  },
  tempio(caso) {
    let s = `<rect width="${L}" height="${A}" fill="url(#tempio)"/>`;
    s += colonne(caso, A, 6, 820, "#1d1d27", false);
    // Raggi di luce dall'alto.
    for (let i = 0; i < 4; i++) {
      const x = 400 + i * 260;
      s += `<polygon points="${x},0 ${x + 60},0 ${x + 220},${A} ${x + 80},${A}" fill="#fff4d0" opacity="0.07"/>`;
    }
    s += `<rect x="650" y="720" width="300" height="180" fill="#14141c"/><rect x="620" y="700" width="360" height="24" fill="#1d1d27"/>`;
    s += bagliore(700, 690, 40, "#ffd27a") + bagliore(900, 690, 40, "#ffd27a");
    return s;
  },
  grotta(caso) {
    let s = `<rect width="${L}" height="${A}" fill="#0e1214"/>`;
    s += bagliore(800, 540, 560, "#2a5a5c") + bagliore(800, 560, 220, "#3fa9a0");
    // Stalattiti in alto e rocce in basso.
    let alto = "", basso = "";
    for (let x = 0; x <= L; x += 60) {
      alto += ` ${x},${n(80 + caso() * 220 * (caso() < 0.3 ? 1.6 : 0.6))} ${x + 30},${n(60 + caso() * 60)}`;
      basso += ` ${x},${n(760 - caso() * 140)}`;
    }
    s += `<polygon points="0,0${alto} ${L},0" fill="#070a0b"/><polygon points="0,${A}${basso} ${L},${A}" fill="#070a0b"/>`;
    s += lucciole(caso, 18, 300, 700, "#7fe0d4");
    return s;
  },
  sotterraneo(caso) {
    let s = `<rect width="${L}" height="${A}" fill="url(#mattoni)"/>`;
    s += `<path d="M640,${A} L640,420 A160,160 0 0 1 960,420 L960,${A} Z" fill="#050404"/>`;
    for (const x of [420, 1180]) {
      s += `<rect x="${x - 8}" y="400" width="16" height="70" fill="#2a1d14"/><path d="M${x},350 q-18,30 0,52 q18,-22 0,-52" fill="#ffb347"/>` + bagliore(x, 380, 200, "#ff9a3c");
    }
    s += `<rect x="0" y="820" width="${L}" height="80" fill="#0b0908"/>`;
    return s;
  },
};

// L'SVG completo: definizioni (sfumature, motivi), cielo, astro e disegno.
function sfondoSvg(ambiente, momento = "notte", seme = "") {
  const disegno = DISEGNI[ambiente] || DISEGNI.locanda;
  const caso = generatore(`${ambiente}-${seme}`);
  const c = COLORI[momento] || COLORI.notte;
  const defs = `<defs>
    <linearGradient id="cielo" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="${c.cielo[0]}"/><stop offset="1" stop-color="${c.cielo[1]}"/></linearGradient>
    <linearGradient id="acqua" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="${c.acqua[0]}"/><stop offset="1" stop-color="${c.acqua[1]}"/></linearGradient>
    <radialGradient id="alone"><stop offset="0" stop-color="${c.luce}" stop-opacity="0.45"/><stop offset="1" stop-color="${c.luce}" stop-opacity="0"/></radialGradient>
    <linearGradient id="tempio" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#3a3548"/><stop offset="1" stop-color="#15131c"/></linearGradient>
    <pattern id="mattoni" width="120" height="60" patternUnits="userSpaceOnUse"><rect width="120" height="60" fill="#2b2522"/><path d="M0,0 H120 M0,30 H120 M60,0 V30 M0,30 V60 M120,30 V60" stroke="#161210" stroke-width="5"/></pattern>
  </defs>`;
  let cielo = "";
  if (!INTERNI.has(ambiente)) {
    cielo = `<rect width="${L}" height="${A}" fill="url(#cielo)"/>`;
    if (momento === "notte") cielo += stelle(caso, 120, 520);
    cielo += astro(momento, n(250 + caso() * 1100), momento === "tramonto" ? 380 : 150, c);
  }
  const svg = `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 ${L} ${A}" preserveAspectRatio="xMidYMid slice" aria-hidden="true">${defs}${cielo}${disegno(caso, c, momento)}</svg>`;
  // Durante la dissolvenza due SVG stanno nella stessa pagina: ogni id deve essere
  // unico, altrimenti il secondo userebbe le sfumature del primo.
  const u = Math.random().toString(36).slice(2, 8);
  return svg.replace(/id="([\w-]+)"/g, `id="$1-${u}"`).replace(/url\(#([\w-]+)\)/g, `url(#$1-${u})`);
}

// Mostra uno sfondo in un contenitore, con una dissolvenza dal precedente.
// Se la scena non e' cambiata non ridisegna niente.
// tinta: "tramonto" or "notte" over a picture painted in daylight (app/scenes.py,
// tint): one picture of a place serves the whole day.
function mostraSfondo(contenitore, ambiente, momento, seme, immagine = null, tinta = null) {
  const chiave = `${ambiente}|${momento}|${seme}|${immagine || ""}|${tinta || ""}`;
  if (!contenitore || contenitore.dataset.chiave === chiave) return;
  contenitore.dataset.chiave = chiave;
  const strato = document.createElement("div");
  strato.className = "strato-sfondo";
  if (immagine && tinta) strato.dataset.tinta = tinta;
  // A painted picture of the place (app/scenes.py) wins over the drawing. The
  // layer fades in only once the picture has arrived: until then, and if it
  // never arrives, the drawing underneath stays on screen.
  const mostra = () => {
    requestAnimationFrame(() => requestAnimationFrame(() => strato.classList.add("visibile")));
    // Finita la dissolvenza, gli strati sotto questo si tolgono.
    setTimeout(() => {
      while (strato.isConnected && contenitore.firstChild !== strato) contenitore.firstChild.remove();
    }, 1600);
  };
  if (immagine) {
    const img = new Image();
    img.className = "scena-dipinta";
    img.alt = "";
    img.onload = mostra;
    // No picture after all (deleted, server restarted): the drawing, as always.
    img.onerror = () => { strato.innerHTML = sfondoSvg(ambiente, momento, seme); mostra(); };
    img.src = immagine;
    strato.append(img);
  } else {
    strato.innerHTML = sfondoSvg(ambiente, momento, seme);
  }
  contenitore.append(strato);
  if (!immagine) mostra();
}
