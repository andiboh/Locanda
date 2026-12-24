// Growing a level from the phone: what arrives by itself, then the choices.
//
// The server knows the rules (app/growth.py): it says what the new level brings
// and how many things to choose, and checks the answer again. Here we only show
// it and count, so the button lights up when the choices are complete.
const LevelUp = (() => {
  const SCORES = { FOR: "Forza", DES: "Destrezza", COS: "Costituzione", INT: "Intelligenza", SAG: "Saggezza", CAR: "Carisma" };

  function el(tag, text, className) {
    const e = document.createElement(tag);
    if (text) e.textContent = text;
    if (className) e.className = className;
    return e;
  }

  function create({ codice, dialog }) {
    let url = "", offer = null, picked = null;

    async function ask(options) {
      const answer = await fetch(url, options);
      const data = await answer.json().catch(() => ({}));
      // A wrong choice comes back as a sentence; anything else is a fault of ours.
      if (!answer.ok) throw new Error(typeof data.detail === "string" ? data.detail : "Non ha funzionato, riprova.");
      return data;
    }

    async function open(key) {
      url = `/api/stanze/${codice}/livello/${encodeURIComponent(key)}`;
      picked = { punteggi: {}, trucchetti: new Set(), incantesimi: new Set() };
      try {
        offer = await ask();
        draw();
      } catch (error) {
        dialog.replaceChildren(el("p", error.message), closeButton("Chiudi"));
      }
      if (!dialog.open) dialog.showModal();
      dialog.scrollTop = 0;
    }

    function closeButton(text) {
      const button = el("button", text, "secondario");
      button.type = "button";
      button.addEventListener("click", () => dialog.close());
      return button;
    }

    const wanted = (field) => Math.min(offer[field].quanti, offer[field].scelte.length);
    const points = () => Object.values(picked.punteggi).reduce((a, b) => a + b, 0);

    function draw() {
      const title = el("h1", `Livello ${offer.livello}`);
      title.id = "titolo-livello";
      const parts = [title];
      if (offer.sottoclasse) parts.push(el("p", `Da oggi segui una strada tutta tua: ${offer.sottoclasse}.`));
      if (offer.privilegi.length) {
        parts.push(el("h2", "Impari"));
        for (const f of offer.privilegi) {
          const box = el("details", "", "voce-livello");
          box.append(el("summary", f.nome), el("p", f.descrizione, "tenue piccolo"));
          parts.push(box);
        }
      }
      if (offer.punteggi) parts.push(...scores());
      parts.push(...spells("trucchetti", "un trucchetto", "trucchetti"));
      parts.push(...spells("incantesimi", "un incantesimo", "incantesimi"));

      const error = el("p", "", "errore-livello");
      error.setAttribute("role", "alert");
      const confirm = el("button", "Conferma");
      confirm.type = "button";
      confirm.addEventListener("click", async () => {
        confirm.disabled = true;
        try {
          await ask({
            method: "POST", headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ punteggi: picked.punteggi, trucchetti: [...picked.trucchetti],
                                   incantesimi: [...picked.incantesimi] }),
          });
          dialog.close();
        } catch (problem) {
          error.textContent = problem.message;
          confirm.disabled = false;
        }
      });
      const buttons = el("div", "", "pulsanti");
      buttons.append(confirm, closeButton("Più tardi"));
      parts.push(error, buttons);
      dialog.replaceChildren(...parts);
      check();
    }

    // The button waits for all the choices; every group says how many are left.
    function check() {
      const complete = (!offer.punteggi || points() === 2)
        && ["trucchetti", "incantesimi"].every((f) => picked[f].size === wanted(f));
      dialog.querySelector(".pulsanti button").disabled = !complete;
      dialog.querySelectorAll("[data-conta]").forEach((e) => {
        const field = e.dataset.conta;
        const [done, all] = field === "punteggi" ? [points(), 2] : [picked[field].size, wanted(field)];
        e.textContent = `${done} su ${all}`;
      });
    }

    function heading(text, field) {
      const h = el("h2", `${text} `);
      const count = el("span", "", "conta-livello");
      count.dataset.conta = field;
      h.append(count);
      return h;
    }

    // Two points: both on one score, or one each on two. Touching goes 0, 1, 2 and back.
    function scores() {
      const grid = el("div", "", "punteggi-livello");
      for (const [key, name] of Object.entries(SCORES)) {
        const button = el("button", "", "secondario");
        button.type = "button";
        const now = offer.caratteristiche[key];
        const show = () => {
          const more = picked.punteggi[key] || 0;
          button.replaceChildren(el("strong", String(now + more)), el("span", name), el("small", more ? `+${more}` : ""));
          button.setAttribute("aria-pressed", String(more > 0));
        };
        button.addEventListener("click", () => {
          const more = picked.punteggi[key] || 0;
          if (points() < 2 && now + more < 20) picked.punteggi[key] = more + 1;
          else delete picked.punteggi[key];
          show();
          check();
        });
        show();
        grid.append(button);
      }
      return [heading("Aumenta le caratteristiche", "punteggi"),
              el("p", "2 punti: tutti e due sulla stessa, o uno ciascuno su due diverse. Tocca per aggiungere.", "tenue piccolo"), grid];
    }

    function spells(field, one, many) {
      const all = wanted(field);
      if (!all) return [];
      const list = el("div", "", "scelte-livello");
      for (const s of offer[field].scelte) {
        const label = el("label");
        const box = el("input");
        box.type = "checkbox";
        box.addEventListener("change", () => {
          if (box.checked && picked[field].size >= all) box.checked = false;  // one too many: leave one first
          else if (box.checked) picked[field].add(s.nome);
          else picked[field].delete(s.nome);
          check();
        });
        const words = el("span");
        words.append(el("strong", s.nome), el("small", s.descrizione));
        label.append(box, words);
        list.append(label);
      }
      return [heading(`Scegli ${all === 1 ? one : `${all} ${many}`}`, field), list];
    }

    return { open };
  }

  return { create };
})();
