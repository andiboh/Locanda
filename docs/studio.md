# Documento di studio: La Locanda dei Viandanti

Questo documento raccoglie, passo dopo passo, cosa abbiamo costruito, perche' e come.
E' pensato per essere riletto con calma o importato in un'altra sessione di studio.
Le basi di Python sono date per scontate; web, JavaScript, server, Git e API sono
spiegati da zero.

---

## Parte zero: le decisioni del briefing (26 novembre 2026)

**Il problema.** La campagna di D&D si giocava in chat sul telefono. A Miryam pesa
leggere tanto testo su uno schermo piccolo e manca qualcosa da guardare.

**L'idea.** Una webapp con due viste:

- la **vista storia** sulla TV (browser della smart TV, o il portatile col cavo HDMI
  come riserva): immagine della scena, testo grande, voce del master;
- la **vista comandi** sul telefono di ogni giocatore: scheda, inventario, dado,
  campo per scrivere o dettare l'azione.

**Il master** sara' Claude, chiamato tramite l'API di Anthropic, con degli
*strumenti* (tirare dadi, cambiare i punti ferita, cambiare scena). Costo a consumo
accettato se resta sui pochi euro a sessione; useremo la cache dei prompt e
misureremo i costi reali.

**Scelte tecniche.**

| Decisione | Scelta | Perche' |
|---|---|---|
| Linguaggio del server | Python con FastAPI | Andrea conosce Python; FastAPI e' moderno e gestisce bene il tempo reale |
| Tempo reale | WebSocket | la TV deve aggiornarsi da sola appena qualcuno agisce |
| Frontend | HTML e JavaScript semplice, senza framework | codice leggibile, niente passaggi di compilazione |
| Stanze | codice di quattro lettere | facile da dire ad alta voce e da scrivere sul telefono |
| Salvataggio | per ora in memoria, poi file o SQLite | prima facciamo funzionare il flusso, poi la persistenza |
| Hosting | portatile sul Wi-Fi di casa | gratis e semplice; in futuro Cloudflare e Supabase per giocare a distanza |
| Voce | sintesi vocale del browser, poi un modulo intercambiabile a pagamento | si parte gratis |

**Il nome.** "La Locanda dei Viandanti", in breve "Locanda". Volutamente slegato dalla
campagna attuale (Porto Lanterna), cosi' resta valido per campagne future e nuovi
giocatori. Le partite sono le "stanze" della Locanda.

---

## Passo uno: lo scheletro

**Obiettivo.** Verificare che TV e telefoni si parlino in tempo reale, prima di
aggiungere il master. Dal telefono scrivi un'azione o tiri il dado, e compare sulla TV.

### Concetto: client e server

Un **server** e' un programma che resta acceso e aspetta richieste. Un **client** e'
chi fa le richieste: qui sono i browser della TV e dei telefoni. Il nostro server
gira sul portatile; TV e telefoni lo raggiungono tramite il Wi-Fi di casa usando
l'indirizzo del portatile, per esempio `http://192.168.1.20:8000`. Il numero finale,
la **porta**, distingue i vari programmi in ascolto sulla stessa macchina.

### Concetto: HTTP contro WebSocket

**HTTP** funziona come una lettera: il browser chiede una pagina, il server risponde,
fine. Va benissimo per caricare le pagine e per azioni puntuali come "crea una stanza".

Il problema: la TV non sa *quando* Luna ha agito. Con solo HTTP dovrebbe chiedere al
server ogni secondo "ci sono novita'?", che e' uno spreco.

Un **WebSocket** e' come una telefonata che resta aperta: dopo il collegamento, server
e browser possono mandarsi messaggi in qualsiasi momento, in entrambe le direzioni.
Quando Luna invia un'azione, il server la riceve sul canale del telefono e la
*trasmette* subito su tutti i canali aperti della stanza, TV compresa.

### Il protocollo dei messaggi

I messaggi viaggiano come JSON, che in Python corrisponde a dizionari e liste.

Dal telefono al server:

```json
{"tipo": "azione", "testo": "Lancio un dardo di fuoco contro la porta."}
{"tipo": "dado", "facce": 20}
```

Dal server agli schermi:

```json
{"tipo": "stato", "stato": {"codice": "ABCD", "scena": "...", "personaggi": {...}, "diario": [...]}}
{"tipo": "voce", "voce": {"tipo": "azione", "autore": "Luna", "testo": "..."}}
```

Il messaggio `stato` arriva una volta sola, appena ci si collega: contiene tutto
quello che serve per disegnare lo schermo da zero. Per questo chi si collega in
ritardo, o il telefono che torna dallo standby, vede comunque il diario completo.
Poi arrivano solo le novita', una `voce` alla volta.

### Come e' fatto il codice

**`app/main.py`, il server.** Con FastAPI ogni indirizzo e' una funzione Python
decorata:

```python
@app.post("/api/stanze")
def crea_stanza():
    stanza = locanda.nuova_stanza()
    return {"codice": stanza.codice}
```

Il decoratore `@app.post(...)` dice: "quando arriva una richiesta POST a questo
indirizzo, chiama questa funzione". Il dizionario restituito diventa JSON da solo.
GET serve per *leggere*, POST per *creare o fare qualcosa*.

Il canale WebSocket e' una funzione `async` con un ciclo infinito:

```python
await ws.accept()
stanza.connessioni.add(ws)
await ws.send_json({"tipo": "stato", "stato": stanza.stato()})
while True:
    messaggio = await ws.receive_json()   # aspetta il prossimo messaggio
    ...
    await stanza.trasmetti({"tipo": "voce", "voce": voce})
```

**Concetto: `async` e `await`.** Il server deve tenere aperte piu' telefonate
contemporaneamente. Mentre aspetta un messaggio da Luna (`await ws.receive_json()`),
non deve restare bloccato: deve poter servire anche Franco e la TV. `await` vuol dire
"qui aspetto, nel frattempo lavora pure su altro". Una funzione che contiene `await`
va dichiarata `async def`. E' lo stesso meccanismo che userai negli agenti che fanno
piu' chiamate in parallelo.

**`app/stanze.py`, lo stato.** `Stanza` e' una dataclass con codice, personaggi,
diario e l'insieme delle connessioni aperte. `Locanda` tiene il dizionario di tutte
le stanze. Il codice usa lettere senza ambiguita' (niente I, O, L).

**`app/dadi.py`, il dado.** Una funzione pura che restituisce tiro, modificatore e
totale. Accetta un generatore casuale opzionale, cosi' nei test possiamo renderla
prevedibile.

**Collegamento con l'agentic AI.** `dadi.tira` e' scritta apposta per diventare uno
**strumento** del master. Nell'API di Anthropic uno strumento e' una funzione
descritta con nome, spiegazione e parametri in JSON Schema: Claude decide *quando*
chiamarla e con *quali* argomenti, il nostro codice la esegue e gli restituisce il
risultato. Il dado e' l'esempio perfetto: il modello non deve inventare i numeri,
li chiede a una funzione affidabile.

**`app/static/`, il frontend.** Tre pagine HTML (home, TV, telefono), un foglio di
stile e un file JavaScript condiviso.

### Concetto: HTML, CSS e JavaScript

- **HTML** descrive *cosa* c'e' nella pagina: titoli, pulsanti, campi.
- **CSS** descrive *come appare*: colori, dimensioni, disposizione.
- **JavaScript** descrive *cosa succede*: quando premi un pulsante, quando arriva
  un messaggio.

Il JavaScript lavora sul **DOM**, cioe' la pagina vista come un albero di oggetti.
Le operazioni ricorrenti nel nostro codice:

```js
document.getElementById("testo")            // trova un elemento per id
elemento.textContent = "ciao"               // cambia il testo
elemento.addEventListener("click", () => {}) // reagisci a un evento
document.createElement("p")                 // crea un nuovo elemento
contenitore.append(elemento)                // aggiungilo alla pagina
```

`() => { ... }` e' una funzione anonima, come una `lambda` di Python ma su piu' righe.
I template string con gli accenti gravi, `` `d${facce}` ``, sono l'equivalente delle
f-string.

Per sicurezza il testo dei giocatori viene sempre inserito con `textContent` e mai
con `innerHTML`: cosi' se qualcuno scrive del codice HTML nel campo azione, viene
mostrato come testo e non eseguito.

**`comune.js`** contiene `apriCanale`, che apre il WebSocket e, se la connessione
cade, riprova da solo dopo due secondi. Sul telefono succede spesso: basta che lo
schermo si spenga.

### I test

`tests/test_stanze.py` usa il `TestClient` di FastAPI, che simula browser e
WebSocket senza avviare davvero il server. Il test piu' importante apre due canali,
una TV e il telefono di Luna, e verifica che l'azione del telefono arrivi alla TV.
Si lanciano con `pytest`.

### Git: ramo e pull request

Il lavoro e' su un **ramo** chiamato `scheletro`, separato dal ramo principale
`main`. Un ramo e' una linea di lavoro parallela: puoi sperimentare senza toccare la
versione buona. Quando il lavoro e' pronto si apre una **pull request**, cioe' una
richiesta di unire il ramo a `main`. Su GitHub si vedono tutte le modifiche file per
file, si possono commentare e, se va bene, si fa il **merge**.

### Errori incontrati e come li abbiamo risolti

1. **Il repository non si poteva creare dalla sessione.** La sessione cloud di
   Claude puo' lavorare solo sui repository gia' collegati, per sicurezza. Soluzione:
   Andrea lo crea su GitHub e lo collega al progetto. Lezione: i permessi degli
   agenti sono limitati di proposito, ed e' una buona pratica.
2. **Sulla TV il nome dell'autore andava a capo, separato dall'azione.** La voce
   del diario aveva la classe CSS `azione`, ma la stessa classe era usata anche per
   il modulo del telefono, con `display: grid`. Le due regole si sono sovrapposte.
   Soluzione: rinominare la classe del modulo in `modulo-azione`. Lezione: in CSS i
   nomi delle classi sono globali, conviene sceglierli specifici.
3. **Le sezioni nascoste del telefono rischiavano di comparire.** L'attributo HTML
   `hidden` nasconde un elemento, ma una regola CSS come `display: grid` lo batte.
   Soluzione: una regola generale `[hidden] { display: none !important; }`.

### Come provarlo

Le istruzioni sono nel README: si crea un ambiente virtuale, si installano le
dipendenze e si avvia `uvicorn`. Il parametro `--host 0.0.0.0` dice al server di
accettare collegamenti anche da altri dispositivi della rete, non solo dal portatile
stesso: senza, il telefono non lo raggiungerebbe.

### Prossimo passo

Il master: Claude con gli strumenti `tira_dado` e `modifica_pf`, che riceve le azioni
dei giocatori e risponde con la narrazione sulla TV. Servira' la chiave API di
Anthropic, da inserire come variabile d'ambiente e mai nel codice o in chat.
