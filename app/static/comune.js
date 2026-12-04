// Funzioni condivise dalla vista TV e dalla vista telefono.

// Il codice della stanza e' l'ultima parte dell'indirizzo: /tv/ABCD -> ABCD
function codiceDallIndirizzo() {
  const parti = window.location.pathname.split("/").filter(Boolean);
  return (parti[parti.length - 1] || "").toUpperCase();
}

// Apre il canale in tempo reale con il server e si ricollega da solo
// se la connessione cade (per esempio se il telefono va in standby).
function apriCanale(codice, parametri, gestisciMessaggio) {
  const indicatore = document.getElementById("connessione");
  const protocollo = window.location.protocol === "https:" ? "wss" : "ws";
  const query = new URLSearchParams(parametri).toString();
  const indirizzo = `${protocollo}://${window.location.host}/ws/${codice}${query ? "?" + query : ""}`;
  let canale = null;

  function connetti() {
    canale = new WebSocket(indirizzo);
    canale.onopen = () => {
      indicatore.textContent = "collegato";
      indicatore.classList.remove("assente");
    };
    canale.onmessage = (evento) => gestisciMessaggio(JSON.parse(evento.data));
    canale.onclose = (evento) => {
      indicatore.textContent = "scollegato";
      indicatore.classList.add("assente");
      if (evento.code === 4404) {
        indicatore.textContent = "stanza non trovata";
        return; // inutile riprovare
      }
      setTimeout(connetti, 2000);
    };
  }

  connetti();
  return {
    invia(messaggio) {
      if (canale && canale.readyState === WebSocket.OPEN) {
        canale.send(JSON.stringify(messaggio));
        return true;
      }
      return false;
    },
  };
}

// Testo leggibile per un tiro di dado.
function testoDado(voce) {
  const r = voce.risultato;
  const motivo = voce.motivo ? ` (${voce.motivo})` : "";
  const mod = r.modificatore ? ` ${r.modificatore > 0 ? "+" : "-"} ${Math.abs(r.modificatore)}` : "";
  const numero = r.numero || 1;
  const dadi = numero > 1 ? `${numero}d${r.facce}` : `un d${r.facce}`;
  const parti = numero > 1 ? `${r.tiri.join(" + ")}` : `${r.tiro}`;
  const conto = mod || numero > 1 ? `: ${parti}${mod} = ${r.totale}` : ` e ottiene ${r.totale}`;
  const soglia = voce.cd ? ` (serviva ${voce.cd})` : "";
  // Nobody rolled in time: the Locanda rolled for them (the safety net of the teams).
  const auto = voce.automatico ? " Tempo scaduto: ha tirato la Locanda." : voce.bot ? " (tiro di un bot)" : "";
  return `${voce.autore} tira ${dadi}${motivo}${conto}${soglia}.${auto}`;
}

// Temi grafici. Il tema appartiene alla stanza e arriva solo dal server: il
// browser non ricorda niente. Fuori da una stanza (pagina iniziale, fine
// sessione) resta il tema di base, la Locanda.
function applicaTema(nome) {
  if (!nome) return;
  document.documentElement.dataset.tema = nome;
}

// Pulizia: le versioni precedenti salvavano l'ultimo tema nel browser.
try { localStorage.removeItem("locanda-tema"); } catch (e) { /* non importa */ }

// A random number generator with a seed: the same seed gives the same numbers.
// Backgrounds and drawn faces use it, so the same scene or name is always drawn
// the same way, on the TV and on the phones.
function generatore(seme) {
  let s = 0;
  for (const c of String(seme)) s = (s * 31 + c.charCodeAt(0)) >>> 0;
  return () => {
    s = (s + 0x6d2b79f5) >>> 0;
    let t = s;
    t = Math.imul(t ^ (t >>> 15), t | 1);
    t ^= t + Math.imul(t ^ (t >>> 7), t | 61);
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}
