// The scene on the phone: what the TV shows, in the pocket.
//
// Three pieces, all built on what the TV already has:
// - the STRIP on top of the sheet: the picture of the place (painted, or the
//   drawn background), its title, and the "Tocca a voi!" card in your turn;
// - three TABS under it: Racconto, Scheda, Inventario. The page is the same
//   as before; a tab only hides the parts that belong to the other two;
// - the SMALL TV: in the Racconto tab, with the phone turned sideways (or with
//   the button), the scene goes 16:9 on the whole screen with the dialogue box
//   at the bottom, paged like on the TV (makeDialogueBox, static/dialogue_box.js).
//
// It needs sfondi.js (mostraSfondo) and dialogue_box.js loaded before it.

const PhoneScreen = (() => {
  const TABS = ["battaglia", "racconto", "scheda", "inventario"];
  const STORE = "locanda-scheda-telefono";
  let game, strip, stripBackground, stripTitle, turnCard, tabsBar;
  let tv, tvBackground, tvTitle, tvBox;
  let box = null;
  let forced = false;
  let wasFight = false;  // the small TV opened with the button, not by turning the phone
  const sideways = window.matchMedia("(orientation: landscape) and (max-height: 600px)");

  function attach(voice) {
    game = document.getElementById("gioco");
    strip = document.getElementById("striscia-scena");
    stripBackground = document.getElementById("sfondo-striscia");
    stripTitle = document.getElementById("titolo-striscia");
    turnCard = document.getElementById("tocca-a-voi");
    tabsBar = document.getElementById("schede-telefono");
    tv = document.getElementById("piccola-tv");
    tvBackground = document.getElementById("sfondo-piccola-tv");
    tvTitle = document.getElementById("titolo-piccola-tv");
    box = makeDialogueBox({ pageChars: 160 });
    tvBox = document.getElementById("riquadro-telefono");
    box.attach(tvBox, voice);

    for (const button of tabsBar.querySelectorAll("button[data-tab]")) {
      button.addEventListener("click", () => choose(button.dataset.tab));
    }
    // A tap on the strip: the story, as on a small TV.
    strip.addEventListener("click", () => { choose("racconto"); openTv(); });
    document.getElementById("apri-piccola-tv").addEventListener("click", openTv);
    document.getElementById("esci-piccola-tv").addEventListener("click", (e) => { e.stopPropagation(); closeTv(); });
    sideways.addEventListener("change", refreshTv);
    document.addEventListener("fullscreenchange", () => { if (!document.fullscreenElement && forced) closeTv(); });
    choose(localStorage.getItem(STORE) || "scheda");
  }

  function choose(tab) {
    if (!TABS.includes(tab)) tab = "scheda";
    game.dataset.tab = tab;
    if (tab !== "battaglia") localStorage.setItem(STORE, tab);
    for (const button of tabsBar.querySelectorAll("button[data-tab]")) {
      button.setAttribute("aria-pressed", button.dataset.tab === tab);
    }
    // In the Racconto tab the story is open, not folded.
    if (tab === "racconto") document.getElementById("sezione-racconto").open = true;
    refreshTv();
  }

  // The small TV is on in the Racconto tab with the phone sideways, or when asked.
  function refreshTv() {
    const on = game && !strip.hidden && (forced || (game.dataset.tab === "racconto" && sideways.matches));
    tv.hidden = !on;
    document.body.classList.toggle("con-piccola-tv", on);
  }

  async function openTv() {
    forced = true;
    refreshTv();
    // Full screen and sideways, where the browser lets us (Android Chrome does;
    // the iPhone does not: there the screen says to turn the phone).
    try {
      if (!document.fullscreenElement && tv.requestFullscreen) await tv.requestFullscreen();
      if (screen.orientation && screen.orientation.lock) await screen.orientation.lock("landscape");
    } catch (error) {
      // Not allowed here: the small TV works the same in the page.
    }
  }

  function closeTv() {
    forced = false;
    if (document.fullscreenElement) document.exitFullscreen().catch(() => {});
    if (screen.orientation && screen.orientation.unlock) {
      try { screen.orientation.unlock(); } catch (error) { /* nothing to unlock */ }
    }
    refreshTv();
  }

  // The state: the place and its picture, only during the game.
  function update(stato) {
    const playing = Boolean(stato.iniziata);
    strip.hidden = !playing;
    tabsBar.hidden = !playing;
    if (!playing) {
      delete game.dataset.tab;
      forced = false;
      refreshTv();
      return;
    }
    // The fight (7/12): a fourth tab, Battaglia, that opens by itself when the map
    // appears and goes away with it. It is not remembered for the next evening.
    const fight = Boolean(stato.mappa && !stato.mappa.nascosta);
    document.getElementById("tab-battaglia").hidden = !fight;
    tabsBar.classList.toggle("con-battaglia", fight);
    if (fight && !wasFight) choose("battaglia");
    if (!fight && game.dataset.tab === "battaglia") choose("scheda");
    wasFight = fight;
    if (!game.dataset.tab) choose(localStorage.getItem(STORE) || "scheda");
    box.update(stato);
    // The shot on screen (app/shots.py), else the picture of the place.
    const shots = stato.shots || {};
    const shot = stato.scene_shot && shots[stato.scene_shot] !== undefined
      ? `/api/stanze/${stato.codice}/inquadrature/${stato.scene_shot}?v=${shots[stato.scene_shot]}` : null;
    const picture = shot || stato.scene_picture || null;
    const tint = shot ? null : stato.scene_tint;
    mostraSfondo(stripBackground, stato.ambiente, stato.momento, stato.scena, picture, tint);
    mostraSfondo(tvBackground, stato.ambiente, stato.momento, stato.scena, picture, tint);
    stripTitle.textContent = stato.scena || "";
    tvTitle.textContent = stato.scena || "";
    const last = [...(stato.diario || [])].reverse().find((v) => v.tipo === "master" || v.tipo === "azione");
    if (last) show(last);
    refreshTv();
  }

  // A new line of the story: in the dialogue box of the small TV.
  function show(voce) {
    if (!box) return;
    if (voce.tipo === "master") box.showStory(voce.testo, { cues: [] });
    else if (voce.tipo === "azione") box.showAction(voce.autore, voce.testo);
    tvBox.hidden = box.empty;
  }

  // "Tocca a voi!": the card on the strip and a pulse on the phone, once per turn.
  let wasMyTurn = false;
  function setTurn(mine) {
    turnCard.hidden = !mine;
    strip.classList.toggle("di-turno", mine);
    if (mine && !wasMyTurn && navigator.vibrate) navigator.vibrate([120, 80, 120]);
    wasMyTurn = mine;
  }

  return { attach, update, show, setTurn, choose };
})();
