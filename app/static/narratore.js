// Il narratore: legge ad alta voce il racconto del master sulla TV.
//
// Ha tre modi, scelti sulla TV:
// - "nessuna": si legge e basta.
// - "gratis": la sintesi vocale del browser (speechSynthesis). Funziona senza
//   internet e senza chiavi, e la voce dipende dal sistema: su Windows, Edge ha
//   le voci italiane piu' naturali, Chrome ha "Google italiano".
// - "a_consumo": la voce di Google, chiesta pezzo per pezzo al nostro server,
//   che ha la chiave. Se Google non risponde, si ripiega sulla voce gratis.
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
  let inSospeso = null;   // { testo } da leggere al primo tocco
  let avanzamento = 0;    // quanto del racconto in corso e' stato letto
  let testoInCorso = null; // il racconto che la voce sta leggendo
  let generazione = 0;    // cresce a ogni nuovo racconto: le vecchie frasi tacciono
  let whenDone = null;    // what to call when the current text is over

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

  // Divide il testo in frasi, unendo quelle cortissime alla successiva.
  function frasi(testo) {
    const pezzi = testo.match(/[^.!?…]+[.!?…]+["»”']?\s*|[^.!?…]+$/g) || [testo];
    const risultato = [];
    for (const pezzo of pezzi) {
      const ultimo = risultato[risultato.length - 1];
      if (ultimo !== undefined && ultimo.length < 40) risultato[risultato.length - 1] = ultimo + pezzo;
      else risultato.push(pezzo);
    }
    return risultato.map((f) => f.trim()).filter(Boolean);
  }

  function puoParlare() {
    // In console si vede perche' la voce non parte (F12, scheda Console).
    if (navigator.userActivation && !navigator.userActivation.hasBeenActive) {
      console.info("Voce in attesa: la pagina non e' ancora stata toccata.");
    }
    // Dove il browser non sa dirlo, proviamo comunque.
    return !navigator.userActivation || navigator.userActivation.hasBeenActive;
  }

  function leggi(testo, fatto = null) {
    // A new text: the old one is over, whatever happens next.
    readingOver();
    if (modo === "nessuna") { if (fatto) fatto(); return; }
    if (!puoParlare()) {
      inSospeso = testo;
      // Sulla TV c'e' un avviso "tocca per attivare la voce"; sul telefono no.
      const avviso = document.getElementById("attiva-voce");
      if (avviso) avviso.hidden = false;
      // Nobody can hear it yet: the game must not stop waiting for a touch.
      if (fatto) fatto();
      return;
    }
    // Un racconto nuovo prende il posto di quello vecchio.
    fermaTutto();
    whenDone = fatto;
    const mia = ++generazione;
    avanzamento = 0;
    testoInCorso = testo;
    if (modo === "a_consumo") leggiConGoogle(testo, mia);
    else leggiColBrowser(testo, mia);
  }

  function leggiColBrowser(testo, mia) {
    if (!sintesi) { testoInCorso = null; readingOver(); return; }
    const elenco = frasi(testo);
    const totale = elenco.reduce((somma, f) => somma + f.length, 0) || 1;
    let letti = 0;
    elenco.forEach((frase, i) => {
      const inizio = letti;
      letti += frase.length;
      const u = new SpeechSynthesisUtterance(frase);
      u.lang = "it-IT";
      if (voceScelta) u.voice = voceScelta;
      u.rate = 0.95;
      u.onstart = () => {
        if (mia !== generazione) return;
        avanzamento = inizio / totale;
      };
      // Dentro la frase: il browser segnala ogni parola pronunciata.
      u.onboundary = (e) => {
        if (mia === generazione) avanzamento = (inizio + e.charIndex) / totale;
      };
      u.onend = () => {
        if (mia !== generazione) return;
        avanzamento = (inizio + frase.length) / totale;
        if (i === elenco.length - 1) readingOver();  // the last sentence: done
      };
      // Se la voce si blocca (per esempio nessuna voce installata), lo
      // scorrimento torna a seguire il "lettore immaginario" a tempo.
      u.onerror = (e) => {
        if (mia === generazione && e.error !== "interrupted" && e.error !== "canceled") {
          testoInCorso = null;
          readingOver();  // the voice is stuck: do not keep the dice waiting
        }
      };
      sintesi.speak(u);
    });
  }

  // La voce di Google: chiediamo i pezzi uno alla volta e, mentre uno suona,
  // scarichiamo il successivo, cosi' tra un pezzo e l'altro non c'e' silenzio.
  async function leggiConGoogle(testo, mia) {
    const scarica = async (pezzo) => {
      // Se Google non risponde entro venti secondi, si passa alla voce del browser.
      const risposta = await fetch(`/api/stanze/${codiceStanza}/voce`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ testo, pezzo }),
        signal: AbortSignal.timeout(20000),
      });
      if (!risposta.ok) throw new Error(`voce: ${risposta.status}`);
      const lunghezze = (risposta.headers.get("X-Pezzi") || "").split(",").map(Number);
      return { lunghezze, url: URL.createObjectURL(await risposta.blob()) };
    };
    try {
      let prossimo = scarica(0);
      let lunghezze = null;
      let letti = 0;
      for (let pezzo = 0; lunghezze === null || pezzo < lunghezze.length; pezzo++) {
        const { lunghezze: l, url } = await prossimo;
        if (mia !== generazione) return URL.revokeObjectURL(url);
        lunghezze = l;
        const totale = lunghezze.reduce((a, b) => a + b, 0) || 1;
        if (pezzo + 1 < lunghezze.length) prossimo = scarica(pezzo + 1);
        audio = lettore || new Audio();
        audio.src = url;
        window.audioNarratore = audio;  // la musica lo guarda per abbassarsi
        const inizio = letti;
        audio.ontimeupdate = () => {
          if (mia === generazione && audio.duration) {
            avanzamento = (inizio + lunghezze[pezzo] * audio.currentTime / audio.duration) / totale;
          }
        };
        const finito = new Promise((fatto, errore) => { audio.onended = fatto; audio.onerror = errore; });
        await audio.play();
        await finito;
        URL.revokeObjectURL(url);
        letti += lunghezze[pezzo];
      }
      if (mia === generazione) { avanzamento = 1; readingOver(); }
    } catch (errore) {
      // Il browser non lascia suonare: aspettiamo un tocco invece di tacere.
      if (errore && errore.name === "NotAllowedError") {
        console.warn("Il browser ha bloccato l'audio: tocca la pagina per sentire la voce.");
        if (mia === generazione) {
          inSospeso = testo;
          const avviso = document.getElementById("attiva-voce");
          if (avviso) avviso.hidden = false;
          readingOver();  // waiting for a touch must not stop the game
        }
        return;
      }
      // Google non risponde, o la chiave non va: leggiamo con la voce gratis.
      console.warn("Voce a consumo non disponibile, uso quella del browser.", errore);
      if (mia === generazione) leggiColBrowser(testo, mia);
    }
  }

  function fermaTutto() {
    if (sintesi) sintesi.cancel();
    if (audio) { audio.pause(); audio.onended = audio.onerror = audio.ontimeupdate = null; audio = null; }
  }

  function zitto() {
    readingOver();
    generazione++;
    inSospeso = null;
    testoInCorso = null;
    fermaTutto();
    const avviso = document.getElementById("attiva-voce");
    if (avviso) avviso.hidden = true;
  }

  // Al primo tocco sulla pagina parte il racconto rimasto in sospeso.
  document.addEventListener("pointerdown", () => {
    if (lettore && !sbloccato && !audio) {
      sbloccato = true;
      lettore.src = SILENZIO;
      lettore.play().catch(() => { sbloccato = false; });
    }
    const avviso = document.getElementById("attiva-voce");
    if (avviso) avviso.hidden = true;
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
    staLeggendo(testo) { return modo !== "nessuna" && testo === testoInCorso; },
    get avanzamento() { return avanzamento; },
    leggi,
    zitto,
  };
})();
