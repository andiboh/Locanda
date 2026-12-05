// The microphone on the phone: tap, speak, and the words appear in the action box.
//
// Two ways to listen, chosen by itself:
//  - "browser": the phone's own speech recognition (Chrome on Android, Safari
//    on iPhone). Free, fast, and the words appear while you speak.
//  - "google": the phone records a few seconds of audio and the server asks
//    Gemini to write them down (app/listening.py). For the browsers that cannot
//    listen by themselves (Firefox, the browsers inside the QR apps, an iPhone
//    with Siri turned off), or for every phone if the house chose so in .env.
//
// The words are never sent by themselves: they go in the box, where the player
// (or a parent, for the little ones) can read them, fix them, and press Invia.
//
// Both ways need a secure page (https): on http://192.168.x.x the browser does
// not even let us ask for the microphone. The tunnel address is https.

/* exported createMicrophone */
function createMicrophone({ button, field, note, roomCode }) {
  const Recognition = window.SpeechRecognition || window.webkitSpeechRecognition;
  const MAX_SECONDS = 30;
  let server = { ascolto_google: false, ascolto_sempre_google: false };
  let mode = null;          // "browser", "google" or null (cannot listen here)
  let state = "idle";       // "idle", "listening", "writing" (waiting for Google)
  let recognition = null;
  let recorder = null;
  let stream = null;
  let timer = null;
  let startedAt = 0;
  let before = "";          // what was in the box before speaking: new words go after it

  fetch(`/api/stanze/${roomCode}`).then((r) => r.json()).then((d) => { server = d; chooseMode(); })
    .catch(() => chooseMode());
  chooseMode();

  function canRecord() {
    return !!(navigator.mediaDevices && navigator.mediaDevices.getUserMedia && window.MediaRecorder);
  }

  function chooseMode() {
    if (server.ascolto_sempre_google && canRecord()) mode = "google";
    else if (Recognition) mode = "browser";
    else if (server.ascolto_google && canRecord()) mode = "google";
    else mode = null;
  }

  function say(text, isError = false) {
    note.textContent = text;
    note.hidden = !text;
    note.classList.toggle("errore-microfono", isError);
  }

  function show() {
    button.classList.toggle("ascolta", state === "listening");
    button.setAttribute("aria-pressed", state === "listening" ? "true" : "false");
    const label = button.querySelector(".etichetta-microfono");
    label.textContent = state === "listening" ? "Ho finito" : state === "writing" ? "Scrivo…" : "Parla";
    button.disabled = state === "writing" || field.disabled;
  }

  function joined(words) {
    words = words.trim();
    if (!words) return before;
    return before ? `${before} ${words}` : words.charAt(0).toUpperCase() + words.slice(1);
  }

  // --- The browser listens --------------------------------------------------
  function startBrowser() {
    recognition = new Recognition();
    recognition.lang = "it-IT";
    recognition.interimResults = true;   // the words appear while you speak
    recognition.continuous = false;      // it stops by itself after a pause; tap again to add more
    recognition.maxAlternatives = 1;
    recognition.onresult = (event) => {
      let words = "";
      for (const result of event.results) words += result[0].transcript;
      field.value = joined(words);
    };
    recognition.onerror = (event) => {
      recognition = null;
      if ((event.error === "service-not-allowed" || event.error === "network" || event.error === "language-not-supported")
          && server.ascolto_google && canRecord()) {
        // The browser has the button but cannot listen (on iPhone: Siri turned off).
        // From now on this phone records and Google writes.
        mode = "google";
        state = "idle";
        startGoogle();
        return;
      }
      state = "idle";
      show();
      say(errorText(event.error), event.error !== "no-speech" && event.error !== "aborted");
    };
    recognition.onend = () => {
      if (state !== "listening" || recognition === null) return;
      recognition = null;
      finish();
    };
    try {
      recognition.start();
    } catch (error) {
      recognition = null;
      say("Il microfono non parte: riprova tra un attimo.", true);
      return;
    }
    state = "listening";
    say("Ti ascolto: parla vicino al telefono.");
    show();
  }

  function errorText(code) {
    return {
      "no-speech": "Non ho sentito niente: riprova, vicino al telefono.",
      "audio-capture": "Il telefono non trova il microfono.",
      "not-allowed": "Il microfono non ha il permesso: consentilo per questo sito nelle impostazioni del browser, poi riprova.",
      "service-not-allowed": "Questo telefono non lascia ascoltare il browser (su iPhone serve Siri attiva). Usa il microfono della tastiera.",
      "network": "Per ascoltare serve internet: controlla la connessione.",
      "aborted": "",
    }[code] || "Non sono riuscito ad ascoltare: riprova o scrivi l'azione.";
  }

  // --- The phone records, Google writes -------------------------------------
  async function startGoogle() {
    try {
      stream = await navigator.mediaDevices.getUserMedia({ audio: true });
    } catch (error) {
      state = "idle";
      show();
      say(error && error.name === "NotAllowedError"
        ? "Il microfono non ha il permesso: consentilo per questo sito nelle impostazioni del browser, poi riprova."
        : "Il telefono non trova il microfono.", true);
      return;
    }
    const chunks = [];
    recorder = new MediaRecorder(stream);
    recorder.ondataavailable = (event) => { if (event.data.size) chunks.push(event.data); };
    recorder.onstop = () => {
      stream.getTracks().forEach((track) => track.stop());
      const seconds = (Date.now() - startedAt) / 1000;
      send(new Blob(chunks, { type: recorder.mimeType || "audio/webm" }), seconds);
      recorder = null;
    };
    recorder.start();
    startedAt = Date.now();
    state = "listening";
    show();
    clearInterval(timer);
    timer = setInterval(() => {
      const left = MAX_SECONDS - Math.floor((Date.now() - startedAt) / 1000);
      if (left <= 0) stop();
      else say(`Ti ascolto: parla, poi tocca "Ho finito" (ancora ${left} secondi).`);
    }, 250);
  }

  async function send(blob, seconds) {
    clearInterval(timer);
    if (seconds < 0.6 || !blob.size) {
      state = "idle";
      show();
      say("Troppo corto: tocca Parla, di' la tua azione, poi tocca Ho finito.", true);
      return;
    }
    state = "writing";
    show();
    say("Sto scrivendo quello che hai detto…");
    try {
      const answer = await fetch(`/api/stanze/${roomCode}/ascolta?secondi=${seconds.toFixed(1)}`, {
        method: "POST", headers: { "Content-Type": blob.type }, body: blob,
      });
      const data = await answer.json().catch(() => ({}));
      if (!answer.ok) throw new Error(data.detail || "Non sono riuscito ad ascoltare.");
      field.value = joined(data.testo || "");
      state = "idle";
      show();
      say(data.testo ? "Controlla il testo e premi Invia." : "Non ho capito: riprova, vicino al telefono.", !data.testo);
    } catch (error) {
      state = "idle";
      show();
      say(`${error.message} Puoi sempre scrivere l'azione.`, true);
    }
  }

  // --- Common -----------------------------------------------------------------
  function start() {
    say("");
    if (!window.isSecureContext) {
      say("Il microfono funziona solo con l'indirizzo sicuro, quello che inizia con https (il tunnel). " +
          "Su questo indirizzo usa il microfono della tastiera.", true);
      return;
    }
    chooseMode();
    if (mode === null) {
      say("Questo browser non sa ascoltare. Apri la pagina con Chrome (Android) o Safari (iPhone), " +
          "oppure usa il microfono della tastiera.", true);
      return;
    }
    before = field.value.trim();
    if (mode === "browser") startBrowser();
    else startGoogle();
  }

  function finish() {
    state = "idle";
    show();
    say(field.value.trim() ? "Controlla il testo e premi Invia." : "Non ho sentito niente: riprova, vicino al telefono.",
      !field.value.trim());
  }

  function stop() {
    clearInterval(timer);
    if (recognition) {
      recognition.stop();   // onend then shows the result
    } else if (recorder && recorder.state === "recording") {
      recorder.stop();      // onstop then sends the audio
    }
  }

  button.addEventListener("click", () => {
    if (state === "idle") start();
    else if (state === "listening") stop();
  });

  return {
    // Called when the box is enabled or disabled (not this player's turn).
    refresh() {
      if (field.disabled && state === "listening") stop();
      show();
    },
    // Called when the action is sent: stop listening and clear the note.
    sent() {
      if (state === "listening") {
        if (recognition) { recognition.onend = null; recognition.abort(); recognition = null; }
        if (recorder) { recorder.onstop = () => stream.getTracks().forEach((t) => t.stop()); recorder.stop(); recorder = null; }
        clearInterval(timer);
        state = "idle";
      }
      say("");
      show();
    },
  };
}
