// La mappa a quadretti, disegnata in SVG: la stessa sulla TV, sui telefoni e
// sullo schermo del master. Un quadretto vale un metro e mezzo.
//
// Le regole del movimento sono le stesse di app/mappa.py: qui servono solo a
// colorare i quadretti raggiungibili, il server ricontrolla sempre.

const Mappa = (() => {
  const LATO = 10;  // un quadretto nell'SVG
  const METRI = 1.5;
  const BLOCCANO = new Set(["#", "T"]);
  const DIFFICILI = new Set([",", "~"]);

  // I colori del terreno per famiglia di ambienti.
  const TERRENI = {
    legno:  { base: "#6b4a2f", blocco: "#2b1d12", ostacolo: "#3f2a18", acqua: "#3b5f78", difficile: "#5a3e27" },
    pietra: { base: "#5d5b5f", blocco: "#232227", ostacolo: "#3a393f", acqua: "#2f5570", difficile: "#4d4b50" },
    prato:  { base: "#55703f", blocco: "#3a3a34", ostacolo: "#2c4424", acqua: "#3f6b7c", difficile: "#68804a" },
    sabbia: { base: "#a68d5f", blocco: "#4b4235", ostacolo: "#6b5638", acqua: "#3e6f8c", difficile: "#957d52" },
  };
  const FAMIGLIA = {
    locanda: "legno", tempio: "pietra", sotterraneo: "pietra", grotta: "pietra", castello: "pietra", rovine: "pietra",
    citta: "pietra", foresta: "prato", strada: "prato", villaggio: "prato", montagna: "prato", palude: "prato",
    porto: "sabbia", mare: "sabbia",
  };

  const chebyshev = (a, b) => Math.max(Math.abs(a[0] - b[0]), Math.abs(a[1] - b[1]));
  const chiave = (x, y) => `${x},${y}`;

  // Ogni quadretto raggiungibile con il suo costo (come in app/mappa.py).
  function raggiungibili(griglia, da, massimo, occupati) {
    const alto = griglia.length, largo = griglia[0].length;
    const costi = new Map([[chiave(...da), 0]]);
    const coda = [da];
    while (coda.length) {
      const [x, y] = coda.shift();
      for (let dx = -1; dx <= 1; dx++) for (let dy = -1; dy <= 1; dy++) {
        if (!dx && !dy) continue;
        const nx = x + dx, ny = y + dy;
        if (nx < 0 || ny < 0 || nx >= largo || ny >= alto) continue;
        const c = griglia[ny][nx];
        if (BLOCCANO.has(c) || occupati.has(chiave(nx, ny))) continue;
        const costo = costi.get(chiave(x, y)) + (DIFFICILI.has(c) ? 2 : 1);
        if (costo <= massimo && costo < (costi.get(chiave(nx, ny)) ?? massimo + 1)) {
          costi.set(chiave(nx, ny), costo);
          coda.push([nx, ny]);
        }
      }
    }
    return costi;
  }

  // Le gittate normali del manuale, in metri, per le armi e i trucchetti piu' comuni:
  // servono quando la scheda non scrive la distanza.
  const GITTATE = {
    "arco lungo": 45, "arco corto": 24, "balestra pesante": 30, "balestra leggera": 24, "balestra a mano": 9,
    "fionda": 9, "cerbottana": 7.5, "giavellotto": 9, "pugnale": 6, "accetta": 6, "ascia": 6, "lancia": 6,
    "dardo di fuoco": 36, "dardo": 6, "martello leggero": 6, "raggio di gelo": 18, "fiotto acido": 18,
    "deflagrazione occulta": 36, "frusta di spine": 9, "fiamma sacra": 18, "spruzzo velenoso": 3,
  };

  // Le gittate dalla scheda: "fino a 45 metri" diventa trenta quadretti. Senza metri si
  // cerca il nome nella tabella; le armi da mischia come il pugnale valgono "anche lanciato".
  function gittate(personaggio) {
    return (personaggio.attacchi || []).map((a) => {
      const scritta = /(\d+(?:[.,]\d+)?)\s*metri/.exec(a.danni || "");
      let metri = scritta ? parseFloat(scritta[1].replace(",", ".")) : 0;
      if (!metri) {
        const nome = (a.nome || "").toLowerCase();
        const noto = Object.keys(GITTATE).find((k) => nome.includes(k));
        const daMischia = ["pugnale", "accetta", "ascia", "lancia", "martello leggero"].includes(noto);
        if (noto && (!daMischia || nome.includes("lanciat"))) metri = GITTATE[noto];
      }
      return { nome: a.nome, quadretti: metri ? Math.floor(metri / METRI) : 1 };
    });
  }

  const iniziali = (nome) => nome.split(/\s+/).filter((p) => /^[A-Za-zÀ-ú]/.test(p)).slice(0, 2)
    .map((p) => p[0].toUpperCase()).join("") + (/\d+$/.exec(nome) || [""])[0];

  // Crea una mappa in un contenitore. opzioni:
  //   mia: la pedina di questo telefono ("pg:franco"), l'unica che si puo' toccare;
  //        on a team phone, a function that says which pawns belong to the team;
  //   master: true se si puo' muovere qualsiasi pedina dovunque;
  //   nomi: true per scrivere i nomi sotto le pedine (sulla TV);
  //   sposta(chi, x, y): chiamata quando si sceglie dove andare;
  //   legenda: un elemento dove scrivere movimento e gittate.
  function crea(contenitore, opzioni = {}) {
    let vista = null, stato = null, scelta = null;
    const isMine = (chi) => (typeof opzioni.mia === "function" ? opzioni.mia(chi) : chi === opzioni.mia);

    function nomeDi(chi) {
      const [tipo, id] = chi.split(/:(.*)/);
      return tipo === "pg" ? (stato.personaggi[id] || {}).nome || id : id;
    }

    function disegna() {
      if (!vista) { contenitore.replaceChildren(); return; }
      const griglia = vista.griglia, alto = griglia.length, largo = griglia[0].length;
      const t = TERRENI[FAMIGLIA[vista.ambiente] || "pietra"];
      const posizioni = Object.entries(vista.pedine);
      const occupati = (tranne) => new Set(posizioni.filter(([c]) => c !== tranne).map(([, p]) => chiave(p.x, p.y)));
      const sconfitti = new Set((stato.nemici || []).filter((n) => n.pf === 0).map((n) => `nemico:${n.nome}`));

      // Quadretti raggiungibili e gittate della pedina scelta.
      let raggiunti = new Map(), anelli = [], bersagli = new Set();
      if (scelta && vista.pedine[scelta]) {
        const p = vista.pedine[scelta];
        const [tipo, id] = scelta.split(/:(.*)/);
        // Turn by turn: the squares still left in this turn (zero: not your turn).
        const intero = tipo === "pg" ? (vista.velocita[id] ?? 6) : 6;
        const passi = tipo === "pg" && vista.a_turni && !opzioni.master ? (vista.rimasti?.[id] ?? 0) : intero;
        if (!opzioni.master) raggiunti = raggiungibili(griglia, [p.x, p.y], passi, occupati(scelta));
        if (tipo === "pg") {
          const elenco = gittate(stato.personaggi[id] || {});
          const lontana = Math.max(0, ...elenco.map((g) => g.quadretti).filter((q) => q > 1));
          anelli = [1, lontana].filter((q) => q > 0);
          for (const [chi, q] of posizioni) {
            if (chi.startsWith("nemico:") && !sconfitti.has(chi)) {
              const d = chebyshev([p.x, p.y], [q.x, q.y]);
              if (elenco.some((g) => d <= g.quadretti)) bersagli.add(chi);
            }
          }
          if (opzioni.legenda) {
            const fermo = !passi && vista.a_turni;
            const turno = (vista.di_turno || []).includes(scelta) || !(vista.di_turno || []).length;
            const righe = [fermo
              ? (turno ? "Il movimento di questo turno è finito: ora scrivi la tua azione."
                : "Non è il tuo turno: ti muovi quando il master ti chiama.")
              : passi < intero
                ? `In questo turno puoi fare ancora ${(passi * METRI).toLocaleString("it-IT")} metri: i quadretti chiari.`
                : `Ti muovi fino a ${(passi * METRI).toLocaleString("it-IT")} metri: i quadretti chiari.`];
            for (const g of elenco) righe.push(g.quadretti <= 1 ? `${g.nome}: in mischia, accanto.`
              : `${g.nome}: fino a ${(g.quadretti * METRI).toLocaleString("it-IT")} metri, il bordo tratteggiato.`);
            if (bersagli.size) righe.push(`A tiro adesso: ${[...bersagli].map(nomeDi).join(", ")}.`);
            opzioni.legenda.textContent = righe.join(" ");
          }
        }
      } else if (opzioni.legenda) {
        opzioni.legenda.textContent = !opzioni.mia ? ""
          : typeof opzioni.mia === "function" ? "Tocca una pedina della squadra per vedere dove può andare."
            : "Tocca la tua pedina per vedere dove puoi andare.";
      }

      let s = `<svg viewBox="0 0 ${largo * LATO} ${alto * LATO}" class="svg-mappa" role="img" aria-label="Mappa del combattimento">`;
      if (vista.immagine) {
        s += `<image href="${vista.immagine}" x="0" y="0" width="${largo * LATO}" height="${alto * LATO}" preserveAspectRatio="xMidYMid slice"/>`;
      } else {
        s += `<rect width="${largo * LATO}" height="${alto * LATO}" fill="${t.base}"/>`;
      }
      for (let y = 0; y < alto; y++) for (let x = 0; x < largo; x++) {
        const c = griglia[y][x], px = x * LATO, py = y * LATO;
        if (!vista.immagine) {
          if (c === "#") s += `<rect x="${px}" y="${py}" width="${LATO}" height="${LATO}" fill="${t.blocco}"/>`;
          else if (c === "~") s += `<rect x="${px}" y="${py}" width="${LATO}" height="${LATO}" fill="${t.acqua}"/>`;
          else if (c === ",") s += `<rect x="${px}" y="${py}" width="${LATO}" height="${LATO}" fill="${t.difficile}"/>` +
            `<circle cx="${px + 3}" cy="${py + 4}" r="0.8" fill="${t.ostacolo}"/><circle cx="${px + 7}" cy="${py + 7}" r="0.8" fill="${t.ostacolo}"/>`;
          else if (c === "T") s += `<circle cx="${px + 5}" cy="${py + 5}" r="4" fill="${t.ostacolo}"/>`;
        }
        if (raggiunti.has(chiave(x, y)) && !(x === vista.pedine[scelta].x && y === vista.pedine[scelta].y)) {
          s += `<rect x="${px + 0.5}" y="${py + 0.5}" width="${LATO - 1}" height="${LATO - 1}" rx="1.5" class="raggiungibile" data-x="${x}" data-y="${y}"/>`;
        }
      }
      // La griglia: linee sottili, un quadretto ogni metro e mezzo.
      for (let x = 0; x <= largo; x++) s += `<line x1="${x * LATO}" y1="0" x2="${x * LATO}" y2="${alto * LATO}" class="linea-griglia"/>`;
      for (let y = 0; y <= alto; y++) s += `<line x1="0" y1="${y * LATO}" x2="${largo * LATO}" y2="${y * LATO}" class="linea-griglia"/>`;
      // Le gittate: un quadrato tratteggiato attorno alla pedina (con le diagonali che
      // contano un passo, la "circonferenza" sulla griglia e' un quadrato).
      if (scelta && vista.pedine[scelta]) {
        const p = vista.pedine[scelta];
        for (const q of anelli) {
          s += `<rect x="${(p.x - q) * LATO}" y="${(p.y - q) * LATO}" width="${(2 * q + 1) * LATO}" height="${(2 * q + 1) * LATO}" class="gittata${q === 1 ? " mischia" : ""}"/>`;
        }
      }
      // Le pedine.
      for (const [chi, p] of posizioni) {
        const cx = p.x * LATO + 5, cy = p.y * LATO + 5;
        const classi = ["pedina", chi.startsWith("pg:") ? "pg" : "nemico"];
        if (sconfitti.has(chi)) classi.push("sconfitto");
        if (isMine(chi)) classi.push("mia");
        if (chi === scelta) classi.push("scelta");
        if (bersagli.has(chi)) classi.push("a-tiro");
        if ((vista.di_turno || []).includes(chi)) classi.push("di-turno");
        const nome = nomeDi(chi);
        s += `<g class="${classi.join(" ")}" data-chi="${chi.replace(/"/g, "")}"><circle cx="${cx}" cy="${cy}" r="4.2"/>` +
          `<text x="${cx}" y="${cy + 1.4}" text-anchor="middle">${escapa(iniziali(nome))}</text>`;
        if (opzioni.nomi) s += `<text x="${cx}" y="${cy + 8.6}" text-anchor="middle" class="nome-pedina">${escapa(nome)}</text>`;
        s += "</g>";
      }
      s += "</svg>";
      contenitore.innerHTML = s;
    }

    const escapa = (testo) => String(testo).replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));

    // I tocchi: sulla pedina la scelgono, su un quadretto la spostano.
    contenitore.addEventListener("click", (e) => {
      if (!vista || (!opzioni.mia && !opzioni.master)) return;
      const svg = contenitore.querySelector("svg");
      const pedina = e.target.closest(".pedina");
      if (pedina) {
        const chi = pedina.dataset.chi;
        if (opzioni.master || isMine(chi)) {
          scelta = scelta === chi ? null : chi;
          disegna();
          return;
        }
      }
      if (!scelta) return;
      // Da coordinate dello schermo a quadretto.
      const punto = svg.createSVGPoint();
      punto.x = e.clientX;
      punto.y = e.clientY;
      const q = punto.matrixTransform(svg.getScreenCTM().inverse());
      const x = Math.floor(q.x / LATO), y = Math.floor(q.y / LATO);
      const casella = e.target.closest(".raggiungibile");
      if (opzioni.master ? !BLOCCANO.has(vista.griglia[y]?.[x]) : casella) {
        const chi = scelta;
        scelta = null;
        opzioni.sposta(chi, x, y);
      } else {
        scelta = null;
      }
      disegna();
    });

    return {
      aggiorna(nuovoStato) {
        stato = nuovoStato;
        vista = nuovoStato.mappa;
        if (scelta && (!vista || !vista.pedine[scelta])) scelta = null;
        disegna();
      },
    };
  }

  return { crea, raggiungibili, gittate };
})();
