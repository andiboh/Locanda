// Il narratore: legge ad alta voce il racconto del master sulla TV.
//
// Ha tre modi, scelti sulla TV:
// - "nessuna": si legge e basta.
// - "gratis": la sintesi vocale del browser (speechSynthesis). Funziona senza
//   internet e senza chiavi, e la voce dipende dal sistema: su Windows, Edge ha
//   le voci italiane piu' naturali, Chrome ha "Google italiano".
// - "a_consumo": la voce di Google, chiesta pezzo per pezzo al nostro server,
//   che ha la chiave. Se Google non risponde, si ripiega sulla voce gratis.
// - "gemini": the Gemini voice (app/gemini_voice.py). Google gives only 100
//   requests a day per model, so a story is asked in two pieces: the first
//   paragraph alone (the voice starts at once), then, once the master has
//   finished writing, all the rest in one request while the first is read.
//   The server gives the narrator's voice to the story and each character's
//   own voice to their lines ("Nome: «...»"), and says where each part ends
//   in the audio (X-Segni), so the lit words follow the voice.
//
// Tre accorgimenti:
// 1. Il testo si divide in frasi. Chrome interrompe le letture lunghe dopo
//    una quindicina di secondi, mentre una coda di frasi brevi va liscia.
// 2. Il browser non lascia parlare una pagina finche' qualcuno non l'ha toccata
//    almeno una volta. Se non e' ancora successo, il racconto resta in sospeso
//    e parte al primo tocco.
// 3. Il narratore dice quanta parte del racconto ha letto (da zero a uno), cosi'
//    lo scorrimento della TV segue la voce invece di indovinare.
// 4. Reading pace: leggi(testo, whenDone) calls whenDone once the text is
//    over, whatever happened (read to the end, replaced, silenced, voice
//    off or blocked). The TV uses it to tell the server "letto", and only
//    then the dice appear. It is called exactly once, never more.
// 5. The live story (app/story_stream.py): the master's text arrives a few
//    sentences at a time while it is written. inizia(testo) starts reading
//    the first ones, aggiorna(testo) gives the longer text, finisci(testo,
//    whenDone) says it is complete. The voice reads a queue of pieces made of
//    whole sentences: when it reaches the end of what has arrived it waits
//    for more, and whenDone comes only after the last piece of a complete
//    text. A finished text read with leggi is just a story that is complete
//    from the start, so both go through the same queue.

const narratore = (() => {
  const sintesi = window.speechSynthesis;
  let modo = "nessuna";
  let codiceStanza = null;
  let audio = null;       // il pezzo di voce Google che sta suonando
  // Un solo lettore audio per tutta la serata, "sbloccato" al primo tocco:
  // alcuni browser lasciano suonare solo l'elemento audio nato da un gesto.
  const lettore = typeof Audio !== "undefined" ? new Audio() : null;
  let sbloccato = false;
  const SILENZIO = "data:audio/wav;base64,UklGRiQAAABXQVZFZm10IBAAAAABAAEAQB8AAEAfAAABAAgAZGF0YQAAAAA=";
  let voceScelta = null;
  let inSospeso = null;   // il testo da leggere al primo tocco
  let whenDone = null;    // what to call when the current text is over
  // The story being read: its text so far, whether more will come (final),
  // how far the queue has gone (queued) and how far the voice really is
  // (read), both in characters. A new story replaces the old one: every
  // callback checks "s === story" and the old ones fall silent.
  let story = null;

  // Many voices of the browser (Chrome's "Google italiano", which is on the
  // internet) never say which word they are on: no boundary events. Then we
  // estimate it from the clock, at this many characters a second (an Italian
  // voice at rate 0.95), never past the end of the sentence. Before the 5/12
  // fix the box knew only where each sentence started, and on the TV the
  // first few words were lit and the rest stayed dim until the next sentence.
  const CARATTERI_AL_SECONDO = 14;

  // Short sentences are read together with the next one; with Google, after
  // the first piece (one sentence, to start at once) a piece can grow to
  // this many characters: fewer requests, no gaps.
  const MINIMO = 40;
  const MASSIMO_GOOGLE = 600;
  // Gemini: the rest of a story in one request, up to this many characters
  // (two or three minutes of voice); a longer story takes one more.
  const MASSIMO_GEMINI = 4000;

  // The current text is over: say it once and forget the callback.
  function readingOver() {
    const callback = whenDone;
    whenDone = null;
    if (callback) callback();
  }

  // La voce italiana migliore tra quelle installate: prima le "naturali"
  // (Edge, Windows 11), poi quella di Google, poi una qualsiasi in italiano.
  function scegliVoce() {
    if (!sintesi) return;
    const italiane = sintesi.getVoices().filter((v) => v.lang.toLowerCase().startsWith("it"));
    voceScelta = italiane.find((v) => /natural|neural|online/i.test(v.name))
      || italiane.find((v) => /google/i.test(v.name))
      || italiane[0]
      || null;
  }
  if (sintesi) {
    scegliVoce();
    // Le voci arrivano un attimo dopo l'apertura della pagina.
    sintesi.addEventListener("voiceschanged", scegliVoce);
  }

  function puoParlare() {
    // In console si vede perche' la voce non parte (F12, scheda Console).
    if (navigator.userActivation && !navigator.userActivation.hasBeenActive) {
      console.info("Voce in attesa: la pagina non e' ancora stata toccata.");
    }
    // Dove il browser non sa dirlo, proviamo comunque.
    return !navigator.userActivation || navigator.userActivation.hasBeenActive;
  }

  function mostraAvviso(visibile) {
    // Sulla TV c'e' un avviso "tocca per attivare la voce"; sul telefono no.
    const avviso = document.getElementById("attiva-voce");
    if (avviso) avviso.hidden = !visibile;
  }

  // The next piece of the queue: whole sentences from where the queue is.
  // The server only sends whole sentences, so the end of what has arrived is
  // the end of a sentence too. Returns null when there is nothing to read yet.
  function prossimoPezzo(s, massimo) {
    const resto = s.text.slice(s.queued);
    if (!resto.trim()) return null;
    if (s.gemini) return pezzoGemini(s, resto);
    const confini = [];
    const fine = /[.!?…]+["»”')]*\s+|\n+/g;
    let m;
    while ((m = fine.exec(resto)) !== null) confini.push(m.index + m[0].length);
    confini.push(resto.length);
    let taglio = confini.find((c) => c >= MINIMO);
    // A short last sentence waits for the next one, unless nothing else will come.
    if (taglio === undefined) {
      if (!s.final) return null;
      taglio = resto.length;
    }
    for (const c of confini) if (c > taglio && c <= massimo) taglio = c;
    return prendi(s, resto, taglio);
  }

  function prendi(s, resto, taglio) {
    const pezzo = { inizio: s.queued, lunghezza: taglio, testo: resto.slice(0, taglio).trim() };
    s.queued += taglio;
    return pezzo;
  }

  // The last place in "resto" where a piece may end, at most "massimo"
  // characters in: the end of a paragraph if there is one, else of a sentence.
  function ultimoTaglio(resto, massimo) {
    let taglio = 0;
    const dopoParagrafo = /\n+/g;
    let m;
    while ((m = dopoParagrafo.exec(resto)) !== null) {
      const c = m.index + m[0].length;
      if (c > massimo) break;
      if (resto.slice(0, m.index).trim()) taglio = c;
    }
    if (taglio) return taglio;
    const dopoFrase = /[.!?…]+["»”')]*\s+/g;
    while ((m = dopoFrase.exec(resto)) !== null && m.index + m[0].length <= massimo) taglio = m.index + m[0].length;
    return taglio;
  }

  // Gemini: two pieces per story. The first paragraph, as soon as it is
  // written (a very long one is cut at a sentence); then, only when the
  // story is complete, all the rest (cut only if longer than MASSIMO_GEMINI).
  function pezzoGemini(s, resto) {
    if (s.queued === 0) {
      const primaLettera = Math.max(resto.search(/\S/), 0);
      const aCapo = resto.indexOf("\n", primaLettera);
      let taglio = aCapo >= 0 ? aCapo : (s.final ? resto.length : 0);
      // A very long first paragraph (or one still growing past the limit): cut at a sentence.
      if (taglio > MASSIMO_GOOGLE || (!taglio && resto.length > MASSIMO_GOOGLE)) {
        taglio = ultimoTaglio(resto, MASSIMO_GOOGLE) || taglio;
      }
      if (!taglio) return null;  // the first paragraph is still being written
      return prendi(s, resto, taglio);
    }
    if (!s.final) return null;
    const taglio = resto.length <= MASSIMO_GEMINI ? resto.length
      : ultimoTaglio(resto, MASSIMO_GEMINI) || resto.length;
    return prendi(s, resto, taglio);
  }

  // Reads the queue, one piece after the other, until it is empty. When more
  // text arrives (aggiorna) it starts again from where it stopped.
  async function leggiCoda(s) {
    if (s.busy) return;
    s.busy = true;
    try {
      while (s === story && !s.muto) {
        const pezzo = s.prossimo || prossimoPezzo(s, s.google && s.queued > 0 ? MASSIMO_GOOGLE : 0);
        s.prossimo = null;
        if (!pezzo) break;
        if (s.google) {
          try {
            await suonaGoogle(s, pezzo);
          } catch (errore) {
            if (s !== story) return;
            // Il browser non lascia suonare: aspettiamo un tocco invece di tacere.
            if (errore && errore.name === "NotAllowedError") {
              console.warn("Il browser ha bloccato l'audio: tocca la pagina per sentire la voce.");
              inSospeso = s.text;
              mostraAvviso(true);
              story = null;
              readingOver();  // waiting for a touch must not stop the game
              return;
            }
            // Google non risponde, o la chiave non va: da qui in poi la voce gratis.
            console.warn("Voce a consumo non disponibile, uso quella del browser.", errore);
            s.google = false;
            s.prossimo = null;
            await parlaColBrowser(s, pezzo);
          }
        } else {
          await parlaColBrowser(s, pezzo);
        }
        if (s !== story) return;
        s.read = pezzo.inizio + pezzo.lunghezza;
      }
      if (s !== story) return;
      if (s.muto || (s.final && !s.prossimo && !s.text.slice(s.queued).trim())) {
        s.read = s.text.length;
        s.done = true;
        readingOver();
      }
    } finally {
      s.busy = false;
    }
  }

  // The free voice: one utterance per sentence (Chrome stops long ones after
  // about fifteen seconds). Resolves when the last one ends, or at once if
  // the voice is stuck: then the story counts as read, so the dice go on.
  function parlaColBrowser(s, pezzo) {
    return new Promise((fatto) => {
      if (!sintesi) { s.muto = true; fatto(); return; }
      const frasi = pezzo.testo.match(/[^.!?…]+[.!?…]+["»”']?\s*|[^.!?…]+$/g) || [pezzo.testo];
      let offset = pezzo.inizio;
      frasi.forEach((frase, i) => {
        const inizio = offset;
        offset += frase.length;
        const u = new SpeechSynthesisUtterance(frase.trim());
        u.lang = "it-IT";
        if (voceScelta) u.voice = voceScelta;
        u.rate = 0.95;
        // Where the voice is: in the leading spaces, charIndex counts from the trimmed sentence.
        const parte = inizio + (frase.length - frase.trimStart().length);
        u.onstart = () => {
          if (s !== story) return;
          s.read = Math.max(s.read, inizio);
          s.frase = { inizio: parte, fine: inizio + frase.trimEnd().length, da: performance.now(), parole: false };
        };
        // Dentro la frase: il browser segnala ogni parola pronunciata (se la voce lo sa fare).
        u.onboundary = (e) => {
          if (s !== story) return;
          if (s.frase) s.frase.parole = true;
          s.read = Math.max(s.read, parte + e.charIndex);
        };
        u.onend = () => {
          if (s === story) { s.read = Math.max(s.read, inizio + frase.length); s.frase = null; }
          if (i === frasi.length - 1) fatto();
        };
        u.onerror = (e) => {
          // "interrupted" and "canceled" mean a new story or silence: not a stuck voice.
          if (e.error !== "interrupted" && e.error !== "canceled") s.muto = true;
          fatto();
        };
        sintesi.speak(u);
      });
    });
  }

  // La voce di Google: chiediamo al server l'audio di un pezzo. Se Google non
  // risponde entro venti secondi, si passa alla voce del browser.
  // Gemini takes longer for the long rest of a story: up to two minutes.
  async function scarica(testo) {
    const risposta = await fetch(`/api/stanze/${codiceStanza}/voce`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ testo, pezzo: 0 }),
      signal: AbortSignal.timeout(modo === "gemini" ? 130000 : 20000),
    });
    if (!risposta.ok) throw new Error(`voce: ${risposta.status}`);
    // "120:4.5,380:16.2": the part that ends at character 120 ends at second 4.5.
    const segni = (risposta.headers.get("X-Segni") || "").split(",").filter(Boolean)
      .map((x) => x.split(":").map(Number)).filter(([c, t]) => c >= 0 && t >= 0);
    return { url: URL.createObjectURL(await risposta.blob()), segni };
  }

  // How many characters of the piece have been heard after "tempo" seconds:
  // exact at the end of each part, at an even pace inside it.
  function caratteriAl(segni, tempo, durata, lunghezza) {
    if (!segni.length) return lunghezza * tempo / durata;
    let c0 = 0, t0 = 0;
    for (const [c, t] of segni) {
      if (tempo <= t) return c0 + (c - c0) * (tempo - t0) / Math.max(t - t0, 0.001);
      c0 = c; t0 = t;
    }
    return lunghezza;
  }

  // While a piece plays, the next one downloads: no silence between them.
  function preparaProssimo(s) {
    if (!s.google || s.prossimo || s.muto) return;
    const dopo = prossimoPezzo(s, MASSIMO_GOOGLE);
    if (!dopo) return;
    dopo.audio = scarica(dopo.testo);
    dopo.audio.catch(() => {});  // the error is handled when it is its turn
    s.prossimo = dopo;
  }

  async function suonaGoogle(s, pezzo) {
    const { url, segni } = await (pezzo.audio || scarica(pezzo.testo));
    if (s !== story) { URL.revokeObjectURL(url); return; }
    // The marks count from the first letter the server got (the piece is trimmed).
    const spazi = s.text.slice(pezzo.inizio).search(/\S/);
    const inizioTesto = pezzo.inizio + Math.max(spazi, 0);
    preparaProssimo(s);
    audio = lettore || new Audio();
    audio.src = url;
    window.audioNarratore = audio;  // la musica lo guarda per abbassarsi
    audio.ontimeupdate = () => {
      if (s === story && audio && audio.duration) {
        const letti = segni.length
          ? inizioTesto + caratteriAl(segni, audio.currentTime, audio.duration, pezzo.testo.length)
          : pezzo.inizio + pezzo.lunghezza * audio.currentTime / audio.duration;
        s.read = Math.min(pezzo.inizio + pezzo.lunghezza, letti);
      }
    };
    const finito = new Promise((fatto, errore) => { audio.onended = fatto; audio.onerror = errore; });
    try {
      await audio.play();
      await finito;
    } finally {
      URL.revokeObjectURL(url);
    }
  }

  // A new story, complete (leggi) or still being written (inizia).
  function comincia(testo, completo, fatto) {
    // A new text: the old one is over, whatever happens next.
    readingOver();
    if (modo === "nessuna") { story = null; if (fatto) fatto(); return; }
    if (!puoParlare()) {
      story = null;
      inSospeso = testo;
      mostraAvviso(true);
      // Nobody can hear it yet: the game must not stop waiting for a touch.
      if (fatto) fatto();
      return;
    }
    // Un racconto nuovo prende il posto di quello vecchio.
    fermaTutto();
    whenDone = fatto;
    story = {
      text: testo, final: completo, queued: 0, read: 0, busy: false, prossimo: null,
      google: modo === "a_consumo" || modo === "gemini", gemini: modo === "gemini", done: false, muto: false,
    };
    leggiCoda(story);
  }

  function leggi(testo, fatto = null) {
    comincia(testo, true, fatto);
  }

  function inizia(testo) {
    comincia(testo, false, null);
  }

  // More of the live story. Nothing to do if it is not the one we are reading.
  function aggiorna(testo) {
    if (story && !story.final) {
      story.text = testo;
      preparaProssimo(story);
      leggiCoda(story);
    } else if (!story && inSospeso !== null) {
      inSospeso = testo;  // still waiting for a touch: it will read the longer text
    }
  }

  // The live story is complete: the last pieces, then whenDone.
  function finisci(testo, fatto = null) {
    if (story && !story.final) {
      story.text = testo;
      story.final = true;
      whenDone = fatto;
      if (story.done || story.muto) readingOver();
      else { preparaProssimo(story); leggiCoda(story); }
      return;
    }
    if (!story && inSospeso !== null) inSospeso = testo;
    // Voice off, blocked, or someone asked to hear another story: nothing to wait for.
    if (fatto) fatto();
  }

  function fermaTutto() {
    if (sintesi) sintesi.cancel();
    if (audio) { audio.pause(); audio.onended = audio.onerror = audio.ontimeupdate = null; audio = null; }
  }

  function zitto() {
    readingOver();
    story = null;
    inSospeso = null;
    fermaTutto();
    mostraAvviso(false);
  }

  // Al primo tocco sulla pagina parte il racconto rimasto in sospeso.
  document.addEventListener("pointerdown", () => {
    if (lettore && !sbloccato && !audio) {
      sbloccato = true;
      lettore.src = SILENZIO;
      lettore.play().catch(() => { sbloccato = false; });
    }
    mostraAvviso(false);
    if (inSospeso && modo !== "nessuna") {
      const testo = inSospeso;
      inSospeso = null;
      // Il tocco deve "contare" prima di parlare: aspettiamo un attimo.
      setTimeout(() => leggi(testo), 0);
    }
  });

  return {
    // Il modo arriva dallo stato della stanza: cambiandolo, la voce in corso tace.
    imposta(nuovoModo, codice) {
      codiceStanza = codice;
      if (nuovoModo === modo) return;
      modo = nuovoModo;
      zitto();
    },
    get modo() { return modo; },
    // La voce sta leggendo questo racconto? Allora lo scorrimento la segue.
    staLeggendo(testo) { return modo !== "nessuna" && story !== null && !story.muto && testo === story.text; },
    // Is the voice still busy with a story? (The end of the adventure waits for it.)
    get occupato() { return modo !== "nessuna" && story !== null && !story.muto && !story.done; },
    // How much of the story has been heard, from zero to one.
    get avanzamento() {
      if (!story) return 0;
      if (story.done) return 1;
      let letto = story.read;
      const f = story.frase;
      // A voice without boundary events: the clock says how far into the sentence it is.
      if (f && !f.parole) {
        const stima = f.inizio + (performance.now() - f.da) / 1000 * CARATTERI_AL_SECONDO;
        letto = Math.max(letto, Math.min(f.fine, stima));
      }
      return Math.min(1, letto / Math.max(1, story.text.length));
    },
    leggi,
    inizia,
    aggiorna,
    finisci,
    zitto,
  };
})();
