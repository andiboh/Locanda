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
  return `${voce.autore} tira ${dadi}${motivo}${conto}${soglia}.`;
}

// Temi grafici. Il tema della stanza arriva dal server; lo ricordiamo anche
// nel browser, cosi' la pagina iniziale si apre con l'ultimo tema usato.
function applicaTema(nome) {
  if (!nome) return;
  document.documentElement.dataset.tema = nome;
  try { localStorage.setItem("locanda-tema", nome); } catch (e) { /* non importa */ }
}

function applicaTemaSalvato() {
  try { applicaTema(localStorage.getItem("locanda-tema")); } catch (e) { /* non importa */ }
}

applicaTemaSalvato();
