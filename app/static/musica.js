// La musica di sottofondo, suonata dal browser con la Web Audio API.
//
// Niente file musicali, quindi niente licenze e niente peso: il browser ha un
// piccolo sintetizzatore. Un tappeto di accordi lenti, qualche nota pizzicata
// presa a caso da una scala e un riverbero fanno un sottofondo che non si
// ripete mai uguale. L'atmosfera ("umore") cambia con la scena: la locanda, il
// viaggio, il mistero, la battaglia. Quando il narratore parla, la musica si
// abbassa da sola.

const Musica = (() => {
  // Ogni umore: la nota di partenza (numero MIDI), la scala, gli accordi del
  // tappeto (gradi della scala), quanto dura un battito e con che probabilita'
  // suona una nota della melodia.
  const UMORI = {
    locanda:   { radice: 50, scala: [0, 2, 4, 5, 7, 9, 11, 12, 14, 16], accordi: [[0, 2, 4], [3, 5, 7], [4, 6, 8], [0, 2, 4]], battito: 0.5, note: 0.55, timbro: "liuto" },
    viaggio:   { radice: 48, scala: [0, 2, 4, 7, 9, 12, 14, 16, 19], accordi: [[0, 2, 4], [3, 5, 7], [1, 3, 5], [0, 2, 4]], battito: 0.7, note: 0.4, timbro: "flauto" },
    mistero:   { radice: 45, scala: [0, 2, 3, 5, 7, 8, 12, 14, 15], accordi: [[0, 2, 4], [5, 7, 2], [3, 5, 7], [4, 6, 1]], battito: 1.1, note: 0.3, timbro: "campana" },
    battaglia: { radice: 45, scala: [0, 3, 5, 7, 10, 12, 15], accordi: [[0, 1, 3], [4, 6, 1], [2, 4, 6], [0, 1, 3]], battito: 0.32, note: 0.45, timbro: "liuto", tamburo: true },
  };
  const VOLUMI = [0, 0.35, 0.7];  // spenta, bassa, media
  const NOMI_VOLUME = ["spenta", "bassa", "media"];

  let ctx = null, uscita = null, effetti = null;
  let livello = 0, umore = "locanda", lenta = false;
  let prossimoBattito = 0, battito = 0, nota = 4, timer = null, tappeto = [];

  const frequenza = (midi) => 440 * Math.pow(2, (midi - 69) / 12);
  const grado = (u, g) => u.radice + u.scala[((g % u.scala.length) + u.scala.length) % u.scala.length] +
    12 * Math.floor(g / u.scala.length);

  // Un riverbero finto: rumore che si spegne piano, usato come "risposta" di una sala.
  function riverbero() {
    const durata = 3, campioni = ctx.sampleRate * durata;
    const impulso = ctx.createBuffer(2, campioni, ctx.sampleRate);
    for (let canale = 0; canale < 2; canale++) {
      const dati = impulso.getChannelData(canale);
      for (let i = 0; i < campioni; i++) dati[i] = (Math.random() * 2 - 1) * Math.pow(1 - i / campioni, 2.5);
    }
    const r = ctx.createConvolver();
    r.buffer = impulso;
    return r;
  }

  function prepara() {
    if (ctx) return;
    ctx = new (window.AudioContext || window.webkitAudioContext)();
    uscita = ctx.createGain();
    uscita.gain.value = 0;
    uscita.connect(ctx.destination);
    // Il segnale va dritto all'uscita e, in parte, nel riverbero.
    effetti = ctx.createGain();
    const asciutto = ctx.createGain(), bagnato = ctx.createGain();
    asciutto.gain.value = 0.7;
    bagnato.gain.value = 0.5;
    const r = riverbero();
    effetti.connect(asciutto).connect(uscita);
    effetti.connect(r).connect(bagnato).connect(uscita);
  }

  // Il tappeto: tre note tenute, filtrate, che entrano ed escono lentamente.
  function suonaAccordo(u, gradi, quando, durata) {
    for (const vecchio of tappeto) {
      vecchio.gain.cancelScheduledValues(quando);
      vecchio.gain.setTargetAtTime(0, quando, 0.8);
    }
    tappeto = [];
    const filtro = ctx.createBiquadFilter();
    filtro.type = "lowpass";
    filtro.frequency.value = lenta ? 500 : 800;
    filtro.connect(effetti);
    for (const g of gradi) {
      for (const stonatura of [-4, 4]) {
        const osc = ctx.createOscillator(), vol = ctx.createGain();
        osc.type = "triangle";
        osc.frequency.value = frequenza(grado(u, g) - 12);
        osc.detune.value = stonatura;  // due oscillatori appena stonati: il suono "respira"
        vol.gain.value = 0;
        vol.gain.setTargetAtTime(0.05, quando, 1.2);
        osc.connect(vol).connect(filtro);
        osc.start(quando);
        osc.stop(quando + durata + 6);
        tappeto.push(vol);
      }
    }
  }

  // Una nota della melodia: attacco rapido e coda che si spegne, come una corda.
  function suonaNota(u, midi, quando) {
    const osc = ctx.createOscillator(), vol = ctx.createGain();
    const timbri = { liuto: ["triangle", 1.2], flauto: ["sine", 1.6], campana: ["sine", 3] };
    const [forma, coda] = timbri[u.timbro];
    osc.type = forma;
    osc.frequency.value = frequenza(midi);
    vol.gain.setValueAtTime(0, quando);
    vol.gain.linearRampToValueAtTime(0.12 + Math.random() * 0.06, quando + (u.timbro === "flauto" ? 0.08 : 0.01));
    vol.gain.exponentialRampToValueAtTime(0.0001, quando + coda);
    osc.connect(vol).connect(effetti);
    osc.start(quando);
    osc.stop(quando + coda + 0.1);
    // La campana ha un armonico in piu', un'ottava e una quinta sopra.
    if (u.timbro === "campana") {
      const arm = ctx.createOscillator(), v2 = ctx.createGain();
      arm.frequency.value = frequenza(midi + 19);
      v2.gain.setValueAtTime(0.03, quando);
      v2.gain.exponentialRampToValueAtTime(0.0001, quando + 1.5);
      arm.connect(v2).connect(effetti);
      arm.start(quando);
      arm.stop(quando + 1.6);
    }
  }

  // Un colpo di tamburo: un'onda che scende di tono molto in fretta.
  function suonaTamburo(quando, forte) {
    const osc = ctx.createOscillator(), vol = ctx.createGain();
    osc.frequency.setValueAtTime(forte ? 110 : 90, quando);
    osc.frequency.exponentialRampToValueAtTime(40, quando + 0.25);
    vol.gain.setValueAtTime(forte ? 0.35 : 0.18, quando);
    vol.gain.exponentialRampToValueAtTime(0.0001, quando + 0.3);
    osc.connect(vol).connect(uscita);
    osc.start(quando);
    osc.stop(quando + 0.35);
  }

  // Il direttore d'orchestra: ogni decimo di secondo programma i battiti dei
  // prossimi istanti. Programmare un po' in anticipo rende il ritmo regolare
  // anche se il browser e' occupato.
  function dirigi() {
    const u = UMORI[umore];
    const durataBattito = u.battito * (lenta ? 1.4 : 1);
    while (prossimoBattito < ctx.currentTime + 0.3) {
      const quando = prossimoBattito;
      if (battito % 8 === 0) {
        suonaAccordo(u, u.accordi[(battito / 8) % u.accordi.length], quando, durataBattito * 8);
      }
      if (Math.random() < u.note) {
        // La melodia cammina sulla scala: piccoli passi, ogni tanto un salto.
        nota += Math.random() < 0.8 ? Math.round(Math.random() * 4 - 2) : Math.round(Math.random() * 8 - 4);
        nota = Math.max(0, Math.min(nota, u.scala.length * 2 - 1));
        suonaNota(u, grado(u, nota) + 12, quando + (Math.random() < 0.2 ? durataBattito / 2 : 0));
      }
      if (u.tamburo) suonaTamburo(quando, battito % 4 === 0);
      prossimoBattito += durataBattito;
      battito++;
    }
    // Quando il narratore parla, la musica scende a un terzo.
    const parla = (window.speechSynthesis && speechSynthesis.speaking) ||
      (window.audioNarratore && !window.audioNarratore.paused && !window.audioNarratore.ended);
    uscita.gain.setTargetAtTime(VOLUMI[livello] * (parla ? 0.35 : 1), ctx.currentTime, 0.4);
  }

  function aggiornaPulsanti() {
    document.querySelectorAll("[data-musica]").forEach((b) => {
      b.textContent = `Musica ${NOMI_VOLUME[livello]}`;
      b.setAttribute("aria-pressed", livello > 0);
    });
  }

  // Accende, abbassa o spegne. Il browser permette di suonare solo dopo un
  // tocco o un clic: per questo si parte sempre da un pulsante.
  function impostaLivello(nuovo) {
    livello = nuovo;
    try { localStorage.setItem("locanda-musica", String(livello)); } catch (e) { /* niente memoria: pazienza */ }
    aggiornaPulsanti();
    if (livello === 0) {
      if (ctx) {
        uscita.gain.setTargetAtTime(0, ctx.currentTime, 0.3);
        clearInterval(timer);
        timer = null;
        setTimeout(() => { if (livello === 0 && ctx) ctx.suspend(); }, 1500);
      }
      return;
    }
    prepara();
    ctx.resume();
    if (!timer) {
      prossimoBattito = ctx.currentTime + 0.1;
      battito = 0;
      timer = setInterval(dirigi, 100);
    }
  }

  // Ogni pulsante con data-musica passa da spenta a bassa a media e ricomincia.
  function collegaPulsanti() {
    document.querySelectorAll("[data-musica]").forEach((b) => {
      b.addEventListener("click", () => impostaLivello((livello + 1) % VOLUMI.length));
    });
    aggiornaPulsanti();
    // Se l'ultima volta era accesa, riparte al primo tocco sulla pagina.
    let ricordato = 0;
    try { ricordato = Number(localStorage.getItem("locanda-musica")) || 0; } catch (e) { /* nessuna memoria */ }
    if (ricordato > 0 && ricordato < VOLUMI.length) {
      const riparti = (e) => {
        if (e.target.closest && e.target.closest("[data-musica]")) return;
        if (livello === 0) impostaLivello(ricordato);
      };
      document.addEventListener("pointerdown", riparti, { once: true });
      document.addEventListener("keydown", riparti, { once: true });
    }
  }

  // L'umore dalla scena: i nemici in campo vincono su tutto, poi conta il luogo.
  const DA_AMBIENTE = {
    locanda: "locanda", villaggio: "locanda", citta: "locanda", porto: "locanda",
    foresta: "viaggio", strada: "viaggio", montagna: "viaggio", mare: "viaggio",
    palude: "mistero", rovine: "mistero", castello: "mistero", tempio: "mistero", grotta: "mistero", sotterraneo: "mistero",
  };
  function seguiScena(ambiente, momento, inBattaglia) {
    umore = inBattaglia ? "battaglia" : (DA_AMBIENTE[ambiente] || "locanda");
    lenta = momento === "notte" && !inBattaglia;
  }

  return { collegaPulsanti, seguiScena, impostaLivello, UMORI };
})();
