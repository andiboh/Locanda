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

Il master, nel passo due.

---

## Passo due: il master, un agente con strumenti

**Obiettivo.** Quando un giocatore scrive un'azione, Claude la legge, tira i dadi
che servono, aggiorna punti ferita e scena, e racconta cosa succede sulla TV.
Tutto costruito e testato **senza chiave API**: le risposte di Claude nei test
sono simulate.

### Concetto: cos'e' un'API e cos'e' una chiave API

Un'**API** e' una porta d'ingresso pensata per i programmi invece che per le
persone. Il nostro server manda a Anthropic una richiesta HTTP con dentro la
conversazione, e riceve indietro la risposta di Claude in JSON.

La **chiave API** e' la password che dice ad Anthropic "questa richiesta la paga
Andrea". Per questo non va mai scritta nel codice, ne' su GitHub, ne' in chat:
chi la trova puo' usarla a tue spese. Va in un file `.env` sul portatile, che il
`.gitignore` esclude da Git, e il server la legge all'avvio con `python-dotenv`.
Il file `.env.example` nel repository mostra il formato senza la chiave vera.

### Concetto: il ciclo agentico

Un modello linguistico da solo produce solo testo. Diventa un **agente** quando
gli diamo degli **strumenti** e un ciclo che li esegue. E' il cuore di quello che
studierai nel master in agentic AI, e qui lo vedi in piccolo, in `app/master.py`:

```text
azione del giocatore
   -> mandiamo a Claude: istruzioni + storia + strumenti disponibili
   <- Claude risponde con stop_reason "tool_use": "voglio tira_dado(luna, d20, +4)"
   -> eseguiamo noi tira_dado in Python e gli mandiamo il risultato
   <- Claude risponde con stop_reason "end_turn": la narrazione finale
narrazione sulla TV
```

Punti chiave:

- **Claude non esegue niente da solo.** Chiede di usare uno strumento; lo esegue
  il nostro codice. Questo ci da' il controllo: i dadi sono veri dadi casuali, i
  punti ferita non scendono sotto zero, eccetera.
- **Ogni strumento e' descritto con uno schema JSON** (nome, descrizione,
  parametri). La descrizione e' importante quanto il codice: e' cio' che Claude
  legge per decidere quando usarlo. Con `strict: True` l'API garantisce che i
  parametri rispettino lo schema, per esempio che `facce` sia uno tra 4, 6, 8,
  10, 12, 20 e 100.
- **Ogni richiesta di strumento ha un id**, e il risultato deve riportare lo
  stesso id (`tool_use_id`). Se Claude chiede due strumenti insieme, i due
  risultati vanno rimandati **in un unico messaggio**.
- **Se uno strumento fallisce** non blocchiamo tutto: restituiamo l'errore a
  Claude con `is_error: True`, e Claude puo' correggersi.
- **Un tetto ai giri** (`MAX_GIRI_STRUMENTI = 10`) evita che un agente confuso
  giri all'infinito spendendo soldi.

Abbiamo scritto il ciclo a mano invece di usare il "tool runner" dell'SDK, che lo
fa in automatico, per due motivi: si vede ogni passaggio, il che e' utile per
studiare, e ad ogni strumento eseguito dobbiamo aggiornare subito la TV.

### Concetto: la storia della conversazione

L'API non ricorda nulla tra una chiamata e l'altra: ogni volta le mandiamo
**tutta** la conversazione (`stanza.storia`). Due regole che abbiamo seguito:

1. **Si aggiunge solo in fondo.** I messaggi gia' inviati non si modificano mai.
   Con i modelli recenti il ragionamento interno di Claude e' legato alla storia
   esatta, e la cache funziona solo se l'inizio della storia resta identico.
2. **Se un turno si rompe a meta'** (per esempio cade la rete dopo che Claude ha
   chiesto un dado), togliamo l'intero turno incompleto: una richiesta di
   strumento senza risposta renderebbe la storia non valida. Le azioni dei
   giocatori tornano in coda e vengono riproposte al turno dopo.

Lo stato che cambia (punti ferita, scena) non va nel prompt di sistema ma in
fondo a ogni messaggio del giocatore, sotto `[Stato attuale]`. Cosi' il prompt di
sistema resta sempre uguale.

### Concetto: la cache dei prompt e i costi

Ogni chiamata si paga a **token** (pezzetti di parola): quelli in ingresso
(istruzioni, campagna, storia) e quelli in uscita (la risposta). Siccome
rimandiamo ogni volta tutta la storia, l'ingresso cresce a ogni turno.

La **cache dei prompt** risolve gran parte del problema: con
`cache_control={"type": "ephemeral"}` Anthropic ricorda per qualche minuto
l'inizio della conversazione, e i token gia' visti costano un ventesimo. Funziona
solo se quell'inizio e' identico byte per byte: per questo prompt di sistema e
strumenti non cambiano mai durante la partita.

Per misurare i costi reali, ogni risposta riporta i token usati
(`response.usage`); `registra_costi` li somma per stanza e stima i dollari.
Si leggono su `/api/stanze/CODICE/costi`. Alla prima sessione vera guarderemo
quei numeri per capire se restiamo nei pochi euro a sessione decisi nel briefing.

### Le altre impostazioni della chiamata

- `model="claude-opus-5-5"`: il modello. Si puo' cambiare dal `.env` con
  `LOCANDA_MODELLO`, per esempio per provare un modello piu' economico.
- `thinking={"type": "adaptive"}`: Claude decide da solo quanto ragionare prima
  di rispondere.
- `output_config={"effort": "medium"}`: quanto impegno mettere. Piu' alto vuol
  dire risposte piu' curate ma piu' lente e care. Si cambia con `LOCANDA_EFFORT`.
- `fallbacks="default"`: se il modello rifiuta una richiesta per motivi di
  sicurezza, l'API riprova da sola con un modello di riserva. In un gioco con
  combattimenti e' una rete di sicurezza utile.

### Concetto: compiti in sottofondo con asyncio

Claude puo' metterci diversi secondi. Se il server aspettasse dentro il canale
del giocatore, quel telefono resterebbe bloccato. Per questo il turno del master
parte con `asyncio.create_task`, cioe' "fallo in sottofondo". Un
`asyncio.Lock` per stanza garantisce che il master faccia un turno alla volta:
se Franco e Luna agiscono mentre sta pensando, il turno successivo racconta
entrambe le azioni insieme. Intanto la TV mostra "Il master sta pensando...".

### I test con un finto Claude

`tests/test_master.py` sostituisce il client di Anthropic con `FintoClient`, che
restituisce risposte preparate. E' una tecnica comune, chiamata **mock**: si
verifica la nostra logica (il ciclo, gli id, l'aggiornamento della TV, il
ripristino dopo un errore) senza rete e senza spendere. `tests/conftest.py`
spegne il master vero in tutti i test, anche se nel `.env` c'e' una chiave.

### Errori incontrati e come li abbiamo risolti

4. **Un test restava appeso per sempre.** Aspettava il messaggio "il master ha
   finito" *dopo* la narrazione, ma il server lo manda *prima*. Il test
   aspettava un messaggio che non sarebbe piu' arrivato. Lezione: nei sistemi a
   messaggi l'ordine conta, e un'attesa senza limite di tempo nasconde l'errore;
   la funzione `ricevi_fino_a` ora si arrende dopo venti messaggi.
5. **Pytest scambiava una funzione per un test.** Una funzione di aiuto si
   chiamava `testo(...)`, e pytest raccoglie come test tutto cio' che inizia con
   "test". Rinominata in `blocco_testo`.
Una precauzione presa nei test del master, anche se non era la causa del test
appeso: il `TestClient` e' usato come `with TestClient(...)`. Cosi' tutte le
connessioni WebSocket del test condividono un solo ciclo di eventi, che e' anche
quello in cui gira il turno del master in sottofondo, come succede nel server vero.

### Prossimo passo

La messa in funzione sul portatile, nel passo tre.

---

## Passo tre: la Locanda sul portatile (26 novembre 2026)

**Obiettivo.** Far girare la Locanda sul portatile Windows di Andrea, con il
master vero, e misurare il costo della prima chiamata.

### Concetto: ZIP contro clone

Da GitHub si puo' scaricare il progetto in due modi.

- **ZIP**: una fotografia dei file in quel momento. Non sa da dove viene, quindi
  non si puo' aggiornare: per avere le novita' bisognerebbe riscaricare tutto.
- **`git clone`**: una copia collegata al repository, con tutta la sua storia.
  Ricorda da dove viene (il "remote" chiamato `origin`) e si aggiorna con un comando.

```text
git clone https://github.com/andiboh/Locanda.git
```

La copia di Andrea sta in `C:\Locanda`.

### Concetto: come si aggiorna la copia locale

Il flusso di lavoro e' questo:

1. Claude lavora su un ramo e apre una pull request su GitHub.
2. Andrea la legge e fa il merge: ora `main` su GitHub e' piu' avanti.
3. Sul portatile, Andrea ferma il server (Ctrl e C) e scrive `git pull`, che
   scarica le novita' di `main` e le applica ai file.
4. Se sono cambiate le librerie, `pip install -r requirements.txt`.
5. Riaccende il server.

Il file `.env` non viene mai toccato da `git pull`, perche' Git lo ignora.

### Concetto: l'ambiente virtuale

Ogni progetto Python vuole le sue versioni delle librerie. Se tutto finisse
nello stesso Python del computer, aggiornare una libreria per un progetto
potrebbe rompere un altro progetto. Un **ambiente virtuale** e' una cartella
(qui `.venv`) con un Python e delle librerie solo per questo progetto.

```text
python -m venv .venv          crea l'ambiente (una volta sola)
.venv\Scripts\activate        lo attiva (ogni volta che apri il terminale)
```

Quando e' attivo, la riga del terminale inizia con `(.venv)` e `pip install`
installa li' dentro.

**`requirements.txt`** e' la lista delle librerie con le versioni esatte.
`pip install -r requirements.txt` ricrea lo stesso identico ambiente su qualsiasi
computer. E' il principio della **riproducibilita'**, lo stesso dei corsi di big
data: tutti partono dallo stesso ambiente, e sparisce il "sul mio computer
funziona".

### Concetto: il file .env

Il file `.env` contiene le impostazioni segrete o personali, come la chiave API,
nel formato `NOME=valore`. Il server lo legge all'avvio con `load_dotenv()`, e i
valori diventano variabili d'ambiente, lette da Python con `os.environ`.
Nel repository c'e' solo `.env.example`, un modello senza valori veri.

### Concetto: host, porta e firewall

`uvicorn app.main:app --host 0.0.0.0 --port 8000` accende il server.

- `localhost` vuol dire "questo stesso computer": `http://localhost:8000` funziona
  solo dal portatile.
- `--host 0.0.0.0` dice al server di accettare collegamenti anche dagli altri
  dispositivi della rete di casa, come il telefono.
- Per questo Windows chiede il permesso al **firewall**: va concesso sulle reti
  private, cioe' il Wi-Fi di casa.

### Verificare un sistema un pezzo alla volta

Prima di giocare abbiamo controllato, nell'ordine: che il server partisse, che la
pagina si aprisse, che l'API rispondesse con `"master": true` (cioe' che la
chiave fosse stata letta), e solo alla fine la prima azione. Se qualcosa si rompe,
si sa subito in quale pezzo.

### Il primo dato sui costi

La prima chiamata vera al master e' costata **0,0297 dollari**, circa tre
centesimi, letti su `/api/stanze/CODICE/costi`. La prima chiamata e' la piu' cara
in proporzione, perche' la cache e' ancora vuota. Il costo di una serata intera
lo misureremo alla prima sessione con Miryam.

### Errori incontrati e come li abbiamo risolti

7. **Il progetto era stato scaricato come ZIP**, quindi non si poteva aggiornare.
   Soluzione: `git clone`, e ricreare il `.env` nella nuova cartella.
8. **PowerShell rifiutava di attivare l'ambiente virtuale** con un errore sugli
   script disabilitati. Windows di base non esegue script. Soluzione, una volta
   sola: `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned`, che permette gli
   script creati sul computer e chiede la firma a quelli scaricati da internet,
   solo per il proprio utente.
9. **Sulla TV un racconto lungo veniva tagliato in alto.** Il diario era allineato
   in basso con il contenuto in eccesso nascosto, quindi l'inizio del testo
   spariva. Soluzione: il diario ora scorre, mostra l'inizio dell'ultimo racconto
   e, se serve, scorre piano verso il basso. Nel CSS a griglia, la riga del diario
   e' `minmax(0, 1fr)`: senza lo zero, una riga puo' allargarsi oltre lo schermo
   per far stare il contenuto.

---

## Passo quattro: i temi grafici

**Obiettivo.** Lasciare a Miryam la scelta dello stile: cinque temi (La Locanda,
Pergamena, Notte di luna, Bosco fatato, Marea), scelti dalla TV con il pulsante
"Tema" in basso a destra e applicati a tutta la stanza, telefoni compresi.

### Concetto: le variabili CSS

Nel foglio di stile i colori non sono scritti ovunque, ma raccolti in
**variabili** (`--sfondo`, `--testo`, `--accento` e cosi' via) e usati con
`var(--accento)`. Un tema e' semplicemente un blocco che ridefinisce le stesse
variabili:

```css
[data-tema="luna"] {
  --sfondo: #10142a;
  --accento: #c9d4ff;
}
```

Per cambiare tema basta mettere `data-tema="luna"` sull'elemento `html`, e tutta
la pagina cambia colore. Lo stesso attributo messo su un pulsante colora solo quel
pulsante: e' cosi' che ogni pulsante del menu mostra un'anteprima del suo tema.

Aggiungere un tema nuovo vuol dire: un blocco di variabili in `style.css` e una
riga nel dizionario `TEMI` in `app/stanze.py`.

### Il tema come stato della stanza

Il tema non e' una preferenza del singolo browser ma fa parte dello stato della
stanza, come la scena:

1. la TV manda `{"tipo": "tema", "tema": "luna"}` sul suo WebSocket;
2. il server controlla che il tema esista, lo salva nella stanza e lo trasmette a
   tutti gli schermi;
3. TV e telefoni applicano il tema; chi si collega dopo lo riceve nello stato.

Solo la TV puo' cambiarlo: un messaggio di tema da un telefono viene ignorato.
Ogni browser ricorda l'ultimo tema usato nel `localStorage`, una piccola memoria
del browser, cosi' anche la pagina iniziale si apre con quei colori.

### Prossimo passo

Campagne e salvataggi, nel passo cinque.

---

## Passo cinque: campagne, salvataggi e fine sessione

**Obiettivo.** Una partita non deve sparire se il portatile si spegne, e una
campagna deve poter continuare per molte serate. Dalla pagina iniziale si
continua una campagna o se ne crea una nuova; tutto si salva da solo; a fine
serata il master scrive il riassunto.

### Concetto: separare il codice dai dati

Il repository contiene il **codice** e una **campagna di esempio**
(`esempi/campagna-esempio`, con personaggi inventati). Le campagne vere e i loro
salvataggi stanno in `campagne/`, che e' nel `.gitignore`: restano solo sul
computer che fa da server. Cosi' il repository si puo' mostrare a chiunque senza
dati personali, e ogni persona che lo scarica ha le sue campagne.

Creare una campagna nuova vuol dire copiare la cartella di esempio
(`shutil.copytree`) con il nome scelto.

### Concetto: la persistenza

Finora lo stato viveva in variabili Python, cioe' nella memoria del processo:
spento il server, sparito tutto. **Persistere** vuol dire scriverlo su disco.
Qui usiamo il formato piu' semplice, un file JSON per campagna
(`salvataggio.json`), scritto dopo ogni azione e ogni turno del master. Alla
riapertura, `Stanza.da_campagna` ricostruisce la stanza dal file.

Due dettagli importanti:

- **Scrittura atomica.** Si scrive prima su `salvataggio.tmp` e poi lo si rinomina
  sopra quello vecchio. La rinomina e' un'operazione istantanea: se il computer si
  spegne a meta' scrittura, resta il salvataggio precedente intatto, mai un file
  rotto a meta'.
- **Solo dati semplici.** JSON sa salvare dizionari, liste, testi e numeri, non
  oggetti Python. Le risposte dell'SDK di Anthropic sono oggetti, quindi le
  convertiamo subito in dizionari con `model_dump()` (funzione `a_dizionario`).
  I blocchi devono restare identici, ragionamento compreso, perche' vanno
  rimandati all'API cosi' come sono arrivati.

Quando il progetto andra' online, il file JSON diventera' un database (per
esempio Supabase), ma l'idea resta la stessa: leggere lo stato all'apertura,
scriverlo a ogni cambiamento.

### Concetto: non fidarsi dei nomi che arrivano da fuori

Il nome della campagna lo scrive l'utente e diventa il nome di una cartella. Se
qualcuno scrivesse `../../Windows`, un programma ingenuo potrebbe scrivere fuori
dalla cartella prevista (si chiama *path traversal*). `da_nome_a_id` trasforma
ogni nome in lettere minuscole, cifre e trattini ("Porto Lanterna!" diventa
`porto-lanterna`), e `cartella()` rifiuta qualsiasi id che non abbia gia' quella
forma. Regola generale: tutto cio' che arriva dal browser va controllato.

### Concetto: la memoria di un agente e i riassunti

La conversazione con il master cresce a ogni turno, e la rimandiamo intera a ogni
chiamata: dopo molte serate diventerebbe lunghissima e cara. E' il problema della
**gestione del contesto**, centrale in ogni agente che lavora a lungo.

La soluzione scelta e' la stessa di un master umano con il suo quaderno: a fine
serata "Chiudi la sessione" chiede al master un riassunto, che si aggiunge a
`riassunti.md`. Poi la conversazione riparte da zero, e la sessione dopo il master
trova nel prompt di sistema l'ambientazione piu' tutti i riassunti. Si perde il
dettaglio parola per parola, si tiene cio' che conta, e il costo per turno torna
basso.

Per il riassunto mandiamo la storia piu' una richiesta finale, con
`tool_choice={"type": "none"}`: cosi' il master scrive soltanto, senza tirare dadi
o cambiare scena. La richiesta non entra nella storia salvata.

Il pulsante sulla TV chiede due tocchi ("Sicuri? Premete di nuovo") per non
chiudere la sessione per sbaglio. Non usiamo le finestre di conferma del browser,
che su una smart TV sono scomode.

### Una sola stanza per campagna

Se si sceglie "continua" su una campagna gia' aperta, il server restituisce la
stanza esistente con lo stesso codice, invece di aprirne una seconda che
scriverebbe sullo stesso salvataggio.

### Errori incontrati e come li abbiamo risolti

10. **Un test del tema si bloccava dopo aver aggiunto il salvataggio.** Il test
    usava il `TestClient` senza `with`, quindi la TV e il telefono giravano in due
    cicli di eventi diversi, e il messaggio mandato dal ciclo della TV al
    WebSocket del telefono, con ogni probabilita', non arrivava. Prima funzionava per caso. Soluzione:
    anche questi test usano `with TestClient(...)`, con un solo ciclo di eventi
    come nel server vero. E' la stessa precauzione presa nei test del master, che
    qui si e' rivelata necessaria.

### Prossimo passo

La prima sessione vera con Miryam, misurando i costi di una serata. Poi voce e
immagini, e piu' avanti la creazione dei personaggi guidata dal master.

## Passo sei: una pagina iniziale chiara e una demo da giocare

La prima prova sul portatile ha mostrato un problema di chiarezza: al primo avvio
la pagina iniziale mostrava solo un campo "Nome della campagna" e, se si premeva
"Inizia" senza scrivere nulla, un messaggio di errore rosso. Sembrava una pagina a
meta'. Ne abbiamo approfittato per aggiungere una demo.

### Concetto: progettare per la prima volta

Chi sviluppa vede sempre la propria app "piena": dati di prova, campagne gia'
create. Chi la apre per la prima volta la vede vuota. E' lo **stato vuoto**, ed e'
il momento in cui si decide se l'app si capisce o no. Abbiamo valutato due strade:

1. due pulsanti grandi, "Nuova campagna" e "Continua una campagna", che aprono
   ciascuno il suo pannello;
2. il campo per la campagna nuova a sinistra e l'elenco di quelle in corso a destra.

Con la seconda, al primo avvio la colonna di destra e' vuota: il problema resta.
Abbiamo scelto la prima, e l'elenco "Continua" non e' mai vuoto, perche' in cima
c'e' sempre la demo. In piu', i due pulsanti sono il punto di partenza naturale per
la futura creazione dei personaggi dentro l'app, che entrera' nel percorso "Nuova
campagna".

Altri due accorgimenti piccoli ma importanti:

- **Prevenire invece di segnalare.** Il pulsante "Crea" resta spento finche' il
  nome e' vuoto. Un errore che non puo' succedere e' meglio di un messaggio che lo
  spiega.
- **aria-expanded e aria-pressed.** Sono attributi che dicono ai lettori di schermo
  se un pulsante ha aperto un pannello o se una puntina e' attiva. Li usiamo anche
  nel CSS per lo stile, cosi' l'aspetto e lo stato non possono andare fuori sincrono.

### La demo: dati, non codice

La demo, "La Campana di Valfonda", e' una cartella in `esempi/demo` con gli stessi
tre file di ogni campagna. Il server non ha bisogno di sapere niente della sua
storia: legge `campagna.md` e lo passa al master. Anche il ritmo e' scritto li', in
italiano, come indicazioni per il master: durata di mezz'ora, circa dieci risposte,
nemici calibrati sul numero di giocatori, epilogo finale. E' un'idea centrale
quando si costruiscono agenti: **molte regole di comportamento si scrivono nel
prompt, non nel codice**. Per cambiare la demo basta modificare un file di testo.

Due regole sono invece nel codice, perche' riguardano lo stato:

- la demo si riprepara pulita ogni volta che si apre a server appena acceso: si
  cancella la cartella `campagne/demo` e si ricopia l'esempio;
- "Da capo" la riprepara anche a partita in corso, con lo stesso codice di stanza:
  il metodo `Stanza.ricarica()` sostituisce i dati della partita ma tiene gli
  schermi collegati, che ricevono subito lo stato nuovo. Prima di farlo aspetta
  che il master finisca il turno in corso (`async with stanza.turno_master`),
  altrimenti la sua risposta finirebbe nella partita nuova.

### Concetto: chi e' al tavolo

Con cinque personaggi e magari due giocatori, il master deve sapere chi gioca
davvero. La stanza tiene due informazioni diverse:

- `telefoni`: quale personaggio usa ogni telefono collegato **adesso**. Serve al
  telefono per mostrare "Gia' al tavolo" accanto ai personaggi presi;
- `partecipanti`: chi si e' seduto al tavolo **in questa partita**, anche se ora ha
  il telefono spento. Viene salvato, e finisce nello stato che il master riceve a
  ogni turno ("Al tavolo: Ilda, Pim").

La distinzione conta: se un telefono si scarica per un minuto, il personaggio non
deve sparire dalla storia. Un personaggio "occupato" resta comunque selezionabile,
perche' potrebbe essere proprio il tuo telefono che ha ricaricato la pagina.

Nota sulla cache dei prompt: chi e' al tavolo cambia durante la partita, quindi
non va nel prompt di sistema (che deve restare identico per sfruttare la cache) ma
nel messaggio di ogni turno, insieme ai punti ferita.

### Concetto: dati che non stanno in un solo posto

Le campagne fissate in cima sono scritte in un file a parte, `campagne/fissate.json`,
e non dentro il salvataggio di ogni campagna. Il motivo: il salvataggio viene
riscritto da intero dalla stanza aperta a ogni azione. Se la puntina fosse li'
dentro, una stanza aperta prima di fissare la campagna la cancellerebbe al primo
salvataggio. Tenere ogni informazione in un solo posto, scritto da un solo
proprietario, evita questo tipo di conflitto.

### Prossimo passo

Provare la demo con piu' telefoni e misurarne il costo. Tra le cose segnate per
dopo: un codice QR sulla TV per entrare dal telefono senza scrivere il codice.

## Passo sette: il codice QR e la fine della serata

Dopo la prima prova della demo, due richieste di Andrea: entrare dal telefono senza
scrivere niente, e tornare alla pagina iniziale quando la sessione si chiude.

### Concetto: localhost non e' un indirizzo da condividere

`localhost` (o `127.0.0.1`) vuol dire "questo stesso computer". Sul portatile porta
al server della Locanda; sul telefono porterebbe al telefono stesso, dove non c'e'
nessun server. Per questo un QR con `http://localhost:8000` non funzionerebbe.

Il QR deve contenere l'indirizzo del portatile nella **rete locale**, quello
assegnato dal router di casa, di solito della forma `192.168.qualcosa`. Il modulo
`app/rete.py` lo trova con un trucco classico: apre un socket UDP verso un
indirizzo esterno e chiede al sistema operativo quale indirizzo userebbe come
mittente. Con UDP "collegarsi" non manda nessun pacchetto: serve solo a far
scegliere al sistema la scheda di rete giusta.

La regola completa:

- se la TV ha aperto la pagina con `localhost` (il portatile collegato alla TV con
  il cavo), il QR usa l'indirizzo di rete del portatile;
- se la TV ha gia' aperto la pagina con l'indirizzo di rete (la smart TV con il suo
  browser), il QR usa quello stesso indirizzo, che di sicuro funziona.

La TV mostra anche l'indirizzo scritto per esteso, per chi non riesce a inquadrare.

### Concetto: generare il QR in casa

Esistono servizi web che trasformano un testo in un'immagine QR, ma la Locanda deve
funzionare anche senza internet, con il solo Wi-Fi di casa. Il QR lo genera il
server con la libreria Python `segno`, piccola e senza altre dipendenze, in formato
**SVG**. L'SVG e' un'immagine descritta come testo (rettangoli e linee), quindi
resta nitida a qualsiasi dimensione, sia nell'angolo in alto sia al centro dello
schermo. Il QR resta sempre nero su bianco con qualunque tema, perche' le fotocamere
leggono meglio il contrasto pieno.

### Concetto: un messaggio per ogni evento

Prima, alla chiusura della sessione, il server mandava solo il nuovo stato, e la TV
si ridisegnava restando sulla stessa pagina. Ora, dopo lo stato, il server manda un
messaggio apposito, `sessione_chiusa`. TV e telefoni mostrano un saluto per cinque
secondi e poi tornano alla pagina iniziale.

Perche' un messaggio nuovo invece di dedurlo dallo stato ("se il numero di sessione
e' cambiato, torna alla home")? Perche' lo stato descrive **com'e'** la partita, il
messaggio dice **cosa e' appena successo**. Dedurre gli eventi confrontando gli
stati e' fragile: una TV che si ricollega a meta' riceverebbe uno stato "nuovo" e
potrebbe credere che la sessione sia appena finita.

### Prossimo passo

La prova in solitario della demo sul portatile, con il telefono vero che inquadra
il QR.

## Passo otto: il turno di gioco

La prima prova vera della demo, fatta da Andrea in solitario, ha mostrato che il
gioco funzionava ma non coinvolgeva: si sceglieva il personaggio e poi non si
sapeva cosa fare, e i dadi li tirava tutti il master, anche quelli dei giocatori.
In un gioco di ruolo il tiro del dado e' il momento di massima tensione: toglierlo
ai giocatori toglie il cuore del gioco. Questo passo cambia il ritmo della partita.

### L'inizio: una sala d'attesa

Prima la storia partiva solo quando qualcuno scriveva un'azione. Ora c'e' una
**sala d'attesa** (in inglese *lobby*, la parola che si usa nei videogiochi):

1. la TV chiede in quanti giocate, da uno a cinque;
2. ognuno sceglie il personaggio dal telefono, guarda la scheda e preme "Inizia";
3. quando il numero di giocatori pronti raggiunge quello scelto, il server segna la
   sessione come iniziata e chiede al master di aprire la storia, senza aspettare
   nessuna azione. Se qualcuno manca, la TV offre "Iniziate senza aspettare gli altri".

Il primo messaggio al master e' preparato dal codice ("[Inizio della partita] Al
tavolo ci sono: Ilda, Pim..."), cosi' il master sa chi presentare. Dalla seconda
sessione in poi gli chiede invece di ricordare dove eravate rimasti.

### Concetto: un agente che aspetta un essere umano

Il master e' un agente che usa strumenti (lo abbiamo visto al passo due). Finora
ogni strumento era istantaneo: tirare un dado in Python richiede un microsecondo.
Il nuovo strumento `chiedi_tiro` e' diverso: il suo risultato lo produce una
persona, quando ha voglia di premere un pulsante. Questo schema ha un nome nel mondo
degli agenti: **human in the loop**, l'essere umano dentro il ciclo.

Come si "aspetta" un essere umano in un server che deve restare libero per tutti gli
altri? Con un **asyncio.Future**: un contenitore vuoto che verra' riempito piu'
tardi.

- Lo strumento crea il Future e lo salva nella stanza (`apri_tiro`), manda a tutti
  gli schermi la richiesta di tiro, poi scrive `risultato = await attesa`. Da quel
  momento il turno del master e' sospeso, ma il server continua a servire gli
  altri messaggi: e' la magia di `async`.
- Quando il telefono giusto manda `{"tipo": "dado"}`, il server tira i dadi e mette
  il risultato nel Future (`chiudi_tiro`). L'`await` si sblocca e il turno del
  master riprende esattamente da dove si era fermato, consegnando il risultato a
  Claude come risposta dello strumento.

Due accorgimenti nascono da questa attesa:

- **Non restare bloccati per sempre.** Se si chiude la sessione mentre il master
  aspetta un dado, il turno terrebbe occupato il "lucchetto" della stanza e la
  chiusura non partirebbe mai. Per questo `chiudi_sessione` chiama prima
  `annulla_tiro()`, che riempie il Future con un'eccezione (`TiroAnnullato`): il
  turno si interrompe pulito. E se il telefono di chi deve tirare si e' spento, la
  TV ha il pulsante "Tira al suo posto".
- **Salvare a meta' turno.** Mentre il master aspetta, i giocatori possono scrivere
  azioni, e ogni azione salva la partita. Il salvataggio puo' quindi contenere una
  richiesta di strumento senza risposta, che l'API rifiuterebbe. Se il server si
  spegne proprio in quel momento, alla riaccensione `storia_coerente()` taglia la
  storia all'ultima risposta completa del master.

### Il testo prima del tiro

Quando Claude chiede uno strumento, la sua risposta puo' contenere anche del testo
prima della richiesta: "Dal soffitto si stacca una polvere bianca e gelata...".
Prima mostravamo solo il testo finale del turno. Ora quel testo va subito sulla TV,
cosi' il giocatore sa perche' sta tirando e quanto deve sperare. La soglia (la
**classe difficolta'**, o la classe armatura del nemico per un attacco) arriva come
parametro `cd` dello strumento e compare sul telefono: "Serve almeno dodici".

### Regole nel prompt, conti nel codice

Abbiamo chiesto al master, nelle istruzioni, di non fare conti nella narrazione:
"Sedici: la freccia colpisce", non "tiri quindici piu' uno uguale sedici". Il conto
completo lo mostra gia' la riga del dado sulla TV, scritta dal codice. E' una
divisione di compiti utile con gli agenti: il codice si occupa di quello che deve
essere esatto (somme, soglie, punti ferita), il modello di quello che deve essere
bello da ascoltare.

### La fine dell'avventura

Il master ha un nuovo strumento, `concludi_avventura`, da usare dopo l'epilogo.
Imposta `conclusa` nella stanza: la TV mostra "Avventura conclusa", il pulsante per
chiudere la sessione si illumina, e alla chiusura il saluto finale e l'elenco delle
campagne lo dicono chiaramente. Senza questo segnale il codice non avrebbe modo di
sapere che la storia e' finita: lo sa solo il master, e lo strumento e' il modo in
cui un agente comunica una decisione al programma che lo ospita.

### Lo scorrimento della TV

Ogni messaggio di stato faceva ridisegnare da zero il diario della TV, e con la sala
d'attesa e i tiri gli stati arrivano spesso: la pagina saltava. Ora la TV ricorda
una "firma" delle ultime voci (il loro testo in JSON) e ridisegna solo se e'
cambiata. Le righe brevi, come azioni e dadi, scorrono in fondo senza animazione.

### Prossimo passo

La scelta del master all'inizio della partita (umano e gratis, economico, pieno) e
il costo registrato a ogni chiusura di sessione.

## Passo nove: chi fa il master, e quanto costa

### Il primo dato vero: la demo

Andrea ha giocato la demo intera da solo, con il master pieno (Claude Opus 5.5),
prima dei dadi interattivi. Il contatore della stanza ha dato:

| Voce | Token | Prezzo per milione | Costo |
|---|---|---|---|
| Input non in cache | 68 | 4 dollari | circa zero |
| Scrittura in cache | 18.549 | 5 dollari | 0,093 dollari |
| Lettura dalla cache | 168.639 | 0,20 dollari | 0,034 dollari |
| Output (testo e ragionamento) | 8.343 | 20 dollari | 0,167 dollari |
| **Totale, 22 chiamate** | | | **0,29 dollari** |

Tre lezioni da questa tabella:

- **La cache funziona.** A ogni chiamata il master riceve di nuovo istruzioni,
  campagna e storia. Senza cache quei 168.000 token sarebbero costati 0,67 dollari;
  letti dalla cache ne sono costati 0,03. E' il motivo per cui il prompt di sistema
  deve restare identico per tutta la sessione.
- **L'output pesa di piu'.** Ogni token scritto costa cinque volte un token letto.
  Il ragionamento del modello (il "thinking") conta come output, anche se non lo
  vediamo.
- **L'ordine di grandezza.** Mezz'ora costa circa trenta centesimi: una serata di
  due o tre ore dovrebbe stare intorno a uno o due dollari.

### Tre modi di fare il master

All'inizio della demo o di una campagna nuova, e nella sala d'attesa prima di
cominciare, si sceglie:

- **pieno**: Claude Opus 5.5, il modello migliore;
- **economico**: Claude Haiku 5.5, un modello piu' piccolo. Costa circa quaranta
  volte meno (0,10 dollari per milione di token in ingresso contro 4), e la stessa
  demo costerebbe circa un centesimo. Racconta in modo piu' semplice: e' una
  scelta di compromesso, da provare;
- **umano**: nessun modello. Racconta uno di voi a voce, e la Locanda resta il
  tavolo: codice, schede, diario sulla TV, e i dadi liberi sul telefono, dal d4 al
  d20. Costo zero.

Nel codice, il master e' uno solo, ma ogni stanza ha il campo `master` e la
chiamata all'API sceglie il modello in base a quello. La funzione `master_di(stanza)`
restituisce il master Claude oppure `None` quando racconta un umano: tutto il
resto del server chiede a lei, invece di controllare la chiave API in dieci posti.

Due dettagli che dipendono dal modello:

- **I prezzi.** Il costo si calcola chiamata per chiamata con la tabella `PREZZI`
  del modello usato, cosi' resta giusto anche se si cambia master tra una sessione e
  l'altra.
- **Il paracadute.** Opus accetta i `fallbacks` lato server (se rifiuta di
  rispondere, il server riprova con un altro modello). Haiku non li supporta, quindi
  per lui non li chiediamo: un parametro non supportato farebbe fallire la richiesta.

### Il costo per serata

Alla chiusura della sessione la Locanda aggiunge una riga a `costi.md` nella cartella
della campagna (data, sessione, tipo di master, chiamate, dollari), mostra il costo
nel saluto sulla TV e azzera il contatore. `costi.md` resta sul computer, come i
salvataggi: e' un dato vostro. Per il portfolio basta la tabella qui sopra, che
aggiorneremo con le prime serate vere.

### Prossimo passo

La prima serata vera con Miryam, misurando il costo con i dadi interattivi, che
aggiungono una chiamata a ogni tiro. Prima pero' e' arrivato il passo dieci, nato
proprio dalla prova della demo.

## Passo dieci: la scheda, i tiri e la difficolta'

Questo passo nasce da una partita di prova. Giocare e' il miglior test: i test
automatici controllano che il codice faccia quello che abbiamo deciso, ma solo
giocando si scopre se abbiamo deciso la cosa giusta. Sono emersi cinque problemi.

### Uno: la pagina che salta (il riflusso)

Sul telefono, dopo "Tira!", la pagina tornava in alto. La causa e' un fenomeno che
si chiama **riflusso** (in inglese *reflow*): quando un elemento compare o sparisce,
il browser ricalcola la posizione di tutto quello che viene dopo. Il riquadro del
tiro stava in cima alla pagina e, quando compariva, la pagina ci scorreva sopra con
`scrollIntoView`. Dopo il tiro il riquadro spariva, tutto il contenuto saliva, e il
giocatore si ritrovava davanti il nome del personaggio invece del punto dove stava
scrivendo.

La soluzione e' togliere il tiro dal flusso della pagina. Ora e' una **finestra
sovrapposta** (in inglese *overlay* o *modal*): un elemento con `position: fixed`,
che sta sopra la pagina e non occupa spazio dentro di lei. Quando compare o sparisce,
sotto non si muove niente. Il test nel browser lo verifica davvero: misura
`window.scrollY` prima e dopo il tiro, e deve restare uguale.

### Due: il dado che rotola, e chi decide quando

La finestra ha quattro momenti: chiusa, richiesta (il master chiede un tiro), il
dado che rotola, il risultato. Un insieme di stati con regole precise per passare
dall'uno all'altro si chiama **macchina a stati**. Scriverla cosi' risolve i casi
scomodi senza inventarsi eccezioni. Per esempio: se il master chiede subito un altro
tiro (i danni dopo l'attacco) mentre il giocatore sta ancora guardando il risultato,
la richiesta nuova aspetta che lui prema OK.

La scelta piu' interessante e' **quando** mandare il tiro al server. Se il telefono
lo mandasse subito e poi facesse girare il dado per un secondo e mezzo, la TV
mostrerebbe il risultato prima del telefono, rovinando la sorpresa. Quindi il
telefono anima il dado e solo alla fine manda il messaggio: TV e telefono mostrano
il numero insieme. Il numero vero lo tira sempre il server: l'animazione e' solo
teatro, nessuno puo' truccare il dado dal telefono.

### Tre: la soglia sempre a dodici

Nella demo il master economico chiedeva quasi sempre dodici. Il motivo: nel testo
dell'avventura l'unico numero scritto era la classe difficolta' dodici della
trappola, e un modello piccolo tende a riusare l'unico esempio che ha. E' un
comportamento tipico dei modelli linguistici: **gli esempi pesano piu' delle
istruzioni**. La correzione ha due parti:

- nelle istruzioni del master una scala esplicita: molto facile cinque, facile
  dieci, media tredici, difficile quindici, molto difficile diciotto, quasi
  impossibile venti, con un esempio di confronto;
- nell'avventura, una classe difficolta' diversa per ogni ostacolo, cosi' gli
  esempi stessi mostrano la varieta'.

### Quattro: la difficolta' della partita

Una nuova scelta, accanto al master: facile, media, difficile, molto difficile. Non
cambia il codice delle regole: cambia il testo che diamo al master, che costruisce
ostacoli e nemici di conseguenza. E' un esempio di come, con un agente, una
funzione si possa realizzare scrivendo istruzioni invece di codice.

La difficolta' sta nel prompt di sistema, non nei messaggi. Ricordate la cache dei
prompt (passo cinque): il prompt di sistema deve restare identico per tutta la
sessione. La difficolta' si puo' cambiare solo prima di cominciare, proprio come il
master, quindi non rompe la cache.

### Cinque: la scheda completa, per il giocatore e per il master

La scheda ora ha campi facoltativi: `tiri_salvezza`, `abilita`, `attacchi`, `magie`
e `capacita`. **Facoltativi** e' la parola importante: le schede vecchie non li
hanno, e la pagina deve funzionare lo stesso. Nel JavaScript si scrive
`p.attacchi || []`: se il campo manca, si usa una lista vuota e la sezione resta
nascosta. Lo stesso in Python con `p.get("attacchi", [])`. C'e' un test apposta con
una scheda che ha solo i campi base.

I riquadri delle caratteristiche mostrano grande il **modificatore**, cioe' il
numero che si aggiunge al dado, calcolato dal punteggio: punteggio meno dieci,
diviso due, arrotondato per difetto. Sedici da' piu' tre, otto da' meno uno.
Attenzione all'arrotondamento dei negativi: in Python `//` e in JavaScript
`Math.floor` arrotondano entrambi verso il basso, quindi sette da' meno due, come
vuole il regolamento. Una divisione che tronca verso lo zero darebbe meno uno,
sbagliato.

Le stesse schede vanno anche al master, nel prompt di sistema, cosi' i bonus che
chiede sono quelli che il giocatore vede sul telefono. Una sola fonte di verita':
il file `personaggi.json`. Dal prompt restano fuori i punti ferita attuali, che
cambiano durante la serata: quelli arrivano con lo stato in ogni messaggio, e il
prompt di sistema resta stabile per la cache.

### Piccole cose

- "Invia" era largo meta' riquadro perche' stava in una griglia a due colonne
  pensata per due pulsanti. Con un pulsante solo, una colonna.
- La demo ha un pulsante tutto suo sulla pagina iniziale: non e' una campagna da
  continuare, e chi arriva per la prima volta deve trovarla subito.


## Passo undici: tre correzioni dalla demo difficile

### Il tema e le due fonti di verita'

Il tema grafico vive in due posti: nella stanza sul server (lo vedono tutti gli
schermi) e nella memoria del browser, `localStorage`, che serve solo ad aprire la
pagina iniziale con l'ultimo tema usato. Il bug: la demo, quando riparte, ricopia i
suoi file e quindi riparte con il tema di partenza. La pagina iniziale era in "Notte
di luna" (memoria del browser), la stanza no (server): la TV, appena entrata nella
stanza, ha cambiato colore.

Quando lo stesso dato vive in due posti si parla di **due fonti di verita'**, ed e'
una fonte classica di bug: prima o poi le due copie non coincidono. La regola che
abbiamo scelto: la fonte vera e' la stanza. La memoria del browser serve solo come
punto di partenza: quando si crea una partita nuova, o si ricomincia la demo, la
pagina iniziale manda al server il tema che sta usando, e da li' in poi decide la
stanza. Anche la schermata del telefono in cui si sceglie il personaggio ora chiede
il tema alla stanza, invece di usare quello dell'ultima volta.

### Piu' dadi, uno alla volta

Il dardo incantato sono tre dardi da un d4 piu' uno ciascuno: in totale tre d4 piu'
tre. Il master lo chiedeva correttamente come un solo tiro di tre dadi, ma il
telefono li tirava tutti con un tocco, e il giocatore non capiva da dove venisse il
conto.

Ora il server tiene nel tiro richiesto una lista `tiri_fatti`. Ogni tocco aggiunge
un dado; finche' ne mancano, il tiro resta aperto e lo stato mostra i progressi
sulla TV e sul telefono ("Dado 2 di 3, finora: 4"). All'ultimo dado si somma il
modificatore, una volta sola, e solo allora il turno del master riparte. Il
bottone "Tira al suo posto" della TV tira insieme tutti i dadi che mancano.

E' un piccolo esempio di **stato intermedio**: invece di un'operazione unica
(richiesta, risultato) ce n'e' una in piu' passaggi, e lo stato deve poter
raccontare a che punto siamo. Il master non se ne accorge: per lui il tiro e' ancora
una sola attesa che si chiude con un totale.

### "Avventura conclusa" troppo presto

Il master puo' chiamare lo strumento `concludi_avventura` a meta' della risposta e
scrivere l'epilogo subito dopo. Prima la TV mostrava "Avventura conclusa" appena
arrivava la chiamata, quindi prima dell'epilogo: sembrava che la storia si fosse
interrotta. Ora lo strumento segna solo che la fine e' in arrivo (`fine_in_arrivo`);
la stanza diventa conclusa quando il turno finisce, dopo l'ultimo testo del master.
Il test controlla proprio l'ordine dei messaggi: prima i testi, poi la fine.

E' un caso tipico degli agenti: **le azioni dell'agente non arrivano sempre
nell'ordine in cui le vorremmo mostrare**. Conviene separare il momento in cui
l'agente decide qualcosa dal momento in cui l'interfaccia lo fa vedere.

## Passo dodici: il tema appartiene alla stanza, e il testo si legge con calma

### Una sola fonte di verita', davvero

Nel passo undici avevamo tenuto due posti per il tema: la stanza sul server e la
memoria del browser, e avevamo provato a farli andare d'accordo. Giocando e' emerso
che non bastava: la pagina iniziale e la scelta del personaggio mostravano ancora
l'ultimo tema usato, anche in una partita con un altro tema. La correzione giusta
non e' sincronizzare meglio le due copie, ma **eliminarne una**. Ora il browser non
ricorda piu' niente: il tema e' solo della stanza. Fuori da una stanza (pagina
iniziale, fine della serata) c'e' sempre il tema di base. Ogni campagna salva il
suo tema e lo ritrova quando si riapre; una partita nuova, demo compresa, parte dal
tema di base.

La schermata in cui il telefono sceglie il personaggio ora apre anche lei il
canale WebSocket con la stanza, solo per ascoltare il tema: se la TV lo cambia
mentre qualcuno sta ancora scegliendo, cambia subito anche li'.

E' una lezione generale: quando un dato ha due copie, prima di scrivere codice per
tenerle allineate conviene chiedersi se la seconda copia serve davvero.

### La cache del browser

Un sospetto emerso dai test: alcuni telefoni mostravano comportamenti del codice
vecchio. I browser tengono una copia delle pagine (la **cache**) e, se il server
non dice niente, possono riusarla a lungo senza chiedere se e' cambiata. Ora ogni
risposta del server porta l'intestazione `Cache-Control: no-cache`. Il nome inganna:
non vuol dire "non salvare", ma "prima di riusare la copia, chiedi al server". Se il
file non e' cambiato il server risponde `304 Not Modified`, senza rimandarlo: costa
pochissimo. L'intestazione la aggiunge un **middleware**, una funzione che FastAPI
esegue attorno a ogni richiesta: e' il posto giusto per le regole che valgono per
tutte le risposte.

### Scorrere al ritmo di chi legge

L'epilogo della demo e' un testo lungo, piu' alto dello schermo della TV. Prima,
dopo cinque secondi, scorreva a velocita' fissa: un pixel ogni quaranta
millisecondi, cioe' due righe al secondo. Troppo veloce per leggere.

Ora lo scorrimento segue un **lettore immaginario** che legge circa due parole e
mezza al secondo, piu' o meno la velocita' di chi legge a voce alta. Dal numero di
parole si calcola quanto dura la lettura; a ogni istante si sa a che punto del testo
e' arrivato il lettore, e la pagina scorre in modo che quel punto resti a un terzo
dello schermo. All'inizio quindi il testo sta fermo (il lettore e' ancora nella
parte visibile) e poi avanza alla sua velocita'. Invece di una velocita' fissa,
legata ai pixel, usiamo una velocita' legata al contenuto: una frase breve e una
lunga scorrono in modo diverso, ma si leggono con lo stesso ritmo.

## Passo tredici: un tema nuovo, il Diario di bordo

Il tema nasce dalle schede di Franco e Luna, preparate come pagina a parte durante
la creazione dei personaggi: un taccuino di bordo macchiato di sale, carta verde
mare, inchiostro scuro, un verde marea per gli accenti e un oro di lanterna per le
cose importanti.

Aggiungere un tema alla Locanda costa poco perche' i temi sono costruiti con le
**variabili CSS** (passo quattro): ogni tema ridefinisce le stesse variabili
(`--sfondo`, `--accento` e cosi' via) sotto il selettore `[data-tema="bordo"]`, e
tutto il resto del foglio di stile le usa senza sapere quale tema e' attivo. Basta
poi aggiungere il nome all'elenco `TEMI` sul server, e il pulsante compare da solo
sulla TV.

Questo tema fa due cose in piu' degli altri:

- **Caratteri propri.** Usa Alegreya e Alegreya SC (maiuscoletto per i titoli),
  scaricati da Google Fonts. Nella regola `font-family` dopo il carattere voluto
  c'e' un elenco di riserva (Palatino, Georgia): se il portatile e' senza internet,
  il browser usa il primo che trova. Alegreya ha i numeri "all'antica", di altezze
  diverse; per punteggi e dadi sono meno leggibili, quindi chiediamo quelli dritti
  con `font-variant-numeric: lining-nums`.
- **Forme proprie.** Le regole che valgono solo dentro `[data-tema="bordo"]` possono
  cambiare anche la forma degli elementi, non solo i colori: i riquadri delle
  caratteristiche diventano le "pietre di marea" delle schede, con
  `border-radius` diversi in alto e in basso.

## Passo quattordici: la sessione che non c'e' stata

Provando la campagna vera, Andrea ha aperto la stanza, ha scelto Franco e ha
chiuso senza giocare. Risultato: la campagna e' passata alla sessione successiva,
come se si fosse giocato. "Chiudi la sessione" non controllava se la sessione fosse
davvero cominciata.

Lo stato aveva gia' l'informazione giusta: `iniziata` diventa vero solo quando il
master apre la storia. Ora, se la sessione non e' iniziata, chiudere vuol dire solo
salvare: niente riassunto, niente costo, il numero della sessione resta lo stesso,
e la TV lo dice ("la prossima volta si riparte dalla sessione due").

Da qui una distinzione utile, discussa con Andrea: la **sessione** e' la serata al
tavolo, l'**avventura** e' un capitolo della storia. Fermarsi a meta' di un dungeon e'
normale: la serata si chiude, il master scrive il riassunto sapendo dove siete, e la
volta dopo si riparte da li'. Per una pausa breve invece non serve chiudere niente:
la partita si salva dopo ogni azione.

## Passo quindici: le avventure sono capitoli

Fino a qui "concludi avventura" chiudeva tutto: andava bene per la demo, una partita
sola, ma non per una campagna, dove gli stessi personaggi vivono una storia dopo
l'altra. Ora la Locanda distingue i due casi.

- **Nella demo** la fine dell'avventura chiude la partita, come prima.
- **In una campagna** chiude un capitolo. Lo strumento `concludi_avventura` ha un
  parametro nuovo, il titolo; la stanza aggiunge l'avventura all'elenco `avventure`
  nel salvataggio, la TV scrive "Fine del capitolo", e la campagna resta aperta. Al
  master lo strumento risponde `la_campagna_continua`, e le sue istruzioni gli dicono
  cosa fare dopo: riportare il gruppo in un luogo sicuro e proporre uno o due ganci
  per l'avventura successiva. La campagna la chiudono i giocatori, non il master.

Vale la pena notare **dove** sta la differenza: non in due strumenti diversi, ma in
un solo strumento con due comportamenti, e in un paragrafo del prompt di sistema che
cambia tra demo e campagna. Con un agente, una parte del comportamento si
programma in Python (cosa succede ai dati) e una parte si scrive in italiano (cosa
deve fare il master dopo). Il risultato che lo strumento restituisce e' il ponte tra
le due: e' scritto per essere letto dal modello.

## Passo sedici: il catalogo delle ambientazioni

Fino a qui ogni campagna nuova partiva dallo stesso esempio, il Guado delle
Lucciole. Ora la cartella `esempi/ambientazioni/` e' un catalogo: ogni sottocartella
e' un'ambientazione, e la pagina iniziale le mostra tutte in Nuova campagna.

### I dati descrivono, il codice legge

Aggiungere un'ambientazione non richiede di toccare il codice: basta una cartella
con un piccolo `ambientazione.json` (nome, descrizione, per chi e' adatta) e il solito
`campagna.md`. La funzione `elenca_ambientazioni()` scorre le cartelle e legge le
schede: il catalogo e' **guidato dai dati**. E' lo stesso principio dei temi (passo
quattro e tredici): il codice sa *come* mostrare un'ambientazione, i file dicono
*quali* ci sono.

Quando si crea la campagna, `shutil.copytree` copia la cartella scelta con un
parametro `ignore` che lascia fuori `ambientazione.json`: serve al catalogo, non alla
partita. Se l'ambientazione non ha personaggi suoi, si copiano i cinque personaggi
pronti della demo: una sola copia delle schede, riusata da tutte.

### Non fidarsi del nome che arriva dal browser

Il browser manda l'id dell'ambientazione scelta, per esempio
`miniere-di-ferrobruno`, e il server lo usa per costruire un percorso su disco. Un
valore come `../demo` potrebbe far uscire dalla cartella del catalogo: e' il classico
attacco detto **path traversal**. La difesa: l'id deve essere uguale alla sua versione
"ripulita" (solo lettere minuscole, numeri e trattini) e deve esistere davvero nel
catalogo. C'e' un test apposta.

### Scrivere un'ambientazione per un agente

Ogni `campagna.md` ha la stessa struttura: ambientazione, PNG, indicazioni per il
master, la prima avventura in quattro scene con classi difficolta' e nemici gia'
calcolati, i ganci per le avventure successive e la scena d'apertura. E' un **prompt**
a tutti gli effetti, letto dal master a ogni sessione: piu' e' concreto (numeri,
nomi, scelte possibili), meno il master deve inventare, e piu' la partita e' coerente.

## Passo diciassette: i nemici sulla TV

Nei combattimenti ora la TV mostra i nemici in scena: un'immagine per tipo, il nome
e una barra dei punti ferita che scende a ogni colpo. Il numero esatto non si vede:
come al tavolo vero, i giocatori capiscono solo se il nemico e' fresco, ferito o
quasi a terra.

### Tre strumenti nuovi per il master

- `aggiungi_nemici`: all'inizio del combattimento, una lista di nemici con nome,
  tipo e punti ferita. Lo schema JSON dice che `tipo` puo' essere solo uno di otto
  valori (bestia, non morto, umanoide, mostro, costrutto, pianta, drago, spirito):
  con `strict` l'API garantisce che il modello non ne inventi altri, e la TV ha
  sempre un'immagine pronta.
- `ferisci_nemico`: cambia i punti ferita di un nemico. Se il nome non esiste, lo
  strumento solleva un errore con l'elenco dei nomi giusti: l'errore torna al
  master, che si corregge da solo al giro dopo. E' un esempio di **errore
  informativo**: scritto per chi lo deve leggere, che qui e' un modello.
- `togli_nemici`: a combattimento finito.

Nomi uguali vengono numerati ("Topo gigante", "Topo gigante 2"), cosi' il master
puo' colpire quello giusto. I nemici entrano anche nello stato che accompagna ogni
messaggio: il master non deve ricordarsi i punti ferita, li rilegge ogni volta.

### Immagini senza file

Le immagini sono **SVG** scritte direttamente nel codice della pagina: piccole forme
geometriche (una zampa, un teschio, un occhio) colorate con `currentColor`, cioe' con
il colore del testo del tema attivo. Niente file da scaricare, niente problemi di
licenza, e cambiano colore da sole con il tema. Le illustrazioni vere restano
un'idea per piu' avanti.

## Passo diciotto: il master parla

Fino a qui il racconto del master si leggeva sulla TV. Ora la TV puo' anche
leggerlo ad alta voce, cosi' chi gioca guarda il tavolo e le schede invece dello
schermo. Ogni campagna sceglie uno di tre modi, e lo ricorda come ricorda il tema.

| Modo | Chi parla | Costo | Cosa serve |
|---|---|---|---|
| senza voce | nessuno, si legge e basta | niente | niente |
| voce gratis | il browser della TV | niente | niente |
| voce Google | Google Text-to-Speech | gratis fino a un milione di caratteri al mese | una chiave nel file .env |

Si sceglie prima di cominciare, accanto a master e difficolta', e si cambia anche a
partita in corso con il pulsante in basso a destra: ogni tocco passa al modo
successivo. Il codice della voce sta in `app/static/narratore.js` (il browser) e
in `app/voce.py` (il server, per Google).

### La voce gratis: la sintesi vocale del browser

Ogni browser moderno sa leggere un testo: si crea una "frase da pronunciare"
(`SpeechSynthesisUtterance`) e la si passa a `speechSynthesis.speak()`. Le voci
sono quelle installate nel sistema: su Windows, Edge ha voci italiane "naturali"
molto buone, Chrome ha "Google italiano". Il narratore sceglie da solo la migliore:
prima quelle con "Natural" o "Online" nel nome, poi quella di Google, poi una
qualsiasi in italiano.

Tre problemi incontrati, e come li abbiamo risolti:

1. **Le letture lunghe si interrompono.** Chrome smette di parlare dopo circa
   quindici secondi di un'unica frase. Soluzione: il testo si divide in frasi e
   si mettono in coda una dopo l'altra. Il browser le legge di fila, senza pause
   strane.
2. **Il browser non lascia parlare una pagina appena aperta.** E' una regola dei
   browser (la *autoplay policy*): una pagina puo' emettere suoni solo dopo che
   qualcuno l'ha toccata almeno una volta. Di solito alla TV qualcuno ha gia'
   premuto il numero dei giocatori, ma se la pagina si ricarica a meta' partita no.
   Il narratore lo controlla con `navigator.userActivation.hasBeenActive`: se non
   puo' parlare, tiene il racconto da parte, mostra "Toccate lo schermo per
   sentire la voce del master" e parte al primo tocco.
3. **Il testo deve scorrere insieme alla voce.** Nel passo dodici lo scorrimento
   seguiva un "lettore immaginario" a due parole e mezza al secondo. Ora, se la
   voce sta leggendo quel racconto, il lettore immaginario diventa la voce vera:
   il browser segnala ogni parola pronunciata (l'evento `boundary`, con la
   posizione del carattere) e il narratore calcola quanta parte del racconto ha
   letto, da zero a uno. Se la voce si blocca, lo scorrimento torna a tempo.

Si legge solo cio' che arriva come novita' (il messaggio `voce` del canale), mai
il diario ridisegnato quando la pagina si ricarica: altrimenti a ogni
ricaricamento il master ripeterebbe tutto da capo.

### La voce a consumo: Google Text-to-Speech

Per una voce piu' calda c'e' un servizio esterno. Abbiamo confrontato tre
servizi a novembre 2026, stimando una serata in circa centomila caratteri:

- **Google** (scelto): voci Chirp 3 HD e Neural2, il primo milione di caratteri
  ogni mese e' gratis. Per due giocatori vuol dire, in pratica, gratis.
- **ElevenLabs**: la voce piu' espressiva, ma circa quattro centesimi ogni mille
  caratteri, quindi qualche dollaro a serata.
- **OpenAI**: buona e guidabile a parole, si paga a token, circa un dollaro e
  mezzo a serata.

Come funziona il giro:

1. Il master scrive il racconto, che finisce nel diario della stanza.
2. La TV chiede al **nostro** server `POST /api/stanze/CODICE/voce` con il testo e
   il numero del pezzo.
3. Il server divide il racconto in pezzi di frasi intere sotto i novecento
   caratteri (Google ne accetta al massimo cinquemila byte per volta, ma pezzi
   piccoli fanno partire la voce prima), chiede a Google l'audio di quel pezzo e
   lo rimanda alla TV come file MP3.
4. Mentre un pezzo suona, la TV scarica il successivo: tra un pezzo e l'altro non
   c'e' silenzio. Questa tecnica si chiama **prefetch**, scaricare in anticipo.

Due scelte di sicurezza, importanti perche' la voce si paga a caratteri:

- **La chiave non esce mai dal server.** Sta nel file `.env` come quella di Claude.
  Se la TV chiamasse Google direttamente, la chiave dovrebbe stare nella pagina, e
  chiunque potrebbe leggerla con "Visualizza sorgente".
- **Il server legge solo racconti veri.** Accetta un testo solo se e' uno degli
  ultimi racconti del master in quella stanza. Senza questo controllo, chiunque
  conosca l'indirizzo potrebbe farsi leggere qualsiasi cosa a nostre spese.

Se Google non risponde (chiave sbagliata, servizio non attivato, niente internet),
la TV ripiega da sola sulla voce gratis e il server scrive l'errore nel terminale.
A fine serata la TV dice quanti caratteri ha letto la voce di Google, per tenere
d'occhio il tetto gratuito.

### Provarlo senza spendere

Nei test la funzione che chiama Google viene sostituita da una finta che restituisce
un MP3 di un secondo (`monkeypatch` di pytest). Nel browser, durante lo sviluppo,
anche la sintesi vocale e' stata sostituita da una finta che "pronuncia" una parola
ogni venti millisecondi: cosi' si e' potuto verificare che il testo scorre insieme
alla voce senza ascoltare nulla.

## Passo diciannove: il personaggio nasce dal telefono

Fino a qui i personaggi arrivavano gia' pronti, scritti a mano in `personaggi.json`.
Ora una campagna nuova puo' partire vuota: ogni giocatore crea il suo dal telefono,
prima che la sessione cominci. Nella pagina iniziale, in "Nuova campagna", c'e' la
scelta "I personaggi?": li create voi, oppure quelli gia' pronti dell'ambientazione.

### Cinque domande, una per schermata

Il percorso e' pensato per chi non conosce le regole: una domanda per schermata,
pulsanti grandi con una frase che spiega ogni scelta, e appena si tocca una scelta
si passa da soli alla domanda dopo.

1. Come si chiama, e come si chiama chi lo gioca.
2. Di che specie e' (elfo, nano, umano e cosi' via).
3. Che cosa sa fare: la classe.
4. Da dove viene: l'origine, che nelle regole in inglese si chiama *background*.
5. Com'e': due righe libere su aspetto e carattere. Si puo' anche lasciare vuoto.

Alla fine il telefono mostra la scheda nata, con la storia, e tre pulsanti: gioco con
questo personaggio, rifalla con le stesse scelte, cambia le scelte.

### Due tempi: prima i conti, poi il master

La scheda si costruisce in due tempi, in `app/creazione.py`:

1. **I conti con le regole** (`scheda_di_base`). Sempre uguali, senza intelligenza
   artificiale: i punteggi standard quindici, quattordici, tredici, dodici, dieci e otto
   messi dove servono alla classe; piu' due e piu' uno dall'origine; punti ferita dal
   dado vita piu' la Costituzione; classe armatura dall'armatura iniziale; abilita',
   attacchi, magie e capacita' da piccole tabelle. Funziona anche senza chiave API.
2. **La rifinitura del master** (`Master.crea_scheda`). Se c'e' Claude, riceve le
   scelte e la scheda di base, e scrive la scheda finale: magie adatte alla storia,
   equipaggiamento, e una storia di tre o quattro frasi che sviluppa quello che ha
   scritto il giocatore.

Perche' due tempi? Perche' i modelli sono bravissimi con le parole e meno affidabili
con i conti. Gli diamo i numeri gia' fatti e gli chiediamo di toccarli solo se c'e' un
errore. Poi la funzione `unisci` controlla quello che torna: un valore fuori misura
(per esempio novantanove punti ferita al primo livello) viene scartato e resta quello
della base. E se Claude non risponde, il personaggio nasce lo stesso, con la base.
E' un principio generale: **il modello propone, il codice controlla**.

### Una risposta in JSON garantito

Per avere la scheda sempre nello stesso formato usiamo gli **output strutturati**:
nella richiesta si passa uno schema JSON (`output_config.format`), e l'API garantisce
che il testo della risposta sia un JSON valido secondo quello schema. Niente "quasi
JSON" da aggiustare a mano.

All'inizio avevamo usato un'altra strada: uno strumento `scrivi_scheda` reso
obbligatorio con `tool_choice`. Rileggendo la documentazione abbiamo scoperto che
Opus 5.5, il modello del master pieno, rifiuta gli strumenti obbligatori con un
errore. Il nostro codice avrebbe ripiegato in silenzio sulla scheda di base, e non ce
ne saremmo accorti: i test usano un client finto che accetta tutto. Lezione: **un
test con un finto prova la nostra logica, non che l'API vera accetti la richiesta**.
Per le cose dell'API bisogna leggere la documentazione aggiornata.

Gli output strutturati hanno anche un vantaggio: si usano insieme al ragionamento
(*thinking*), quindi il master puo' pensare prima di scrivere la scheda.

Un dettaglio: lo schema vuole conoscere in anticipo i nomi di tutte le chiavi. Le
abilita' sono un oggetto con chiavi libere ("Arcano": cinque), quindi nello schema
diventano un elenco di coppie nome e bonus, e il codice le riconverte.

E' una chiamata a parte, fuori dalla storia della partita: non sporca la
conversazione del master e non rompe la cache del prompt della serata. Il costo si
somma a quello della serata. Con il master umano si usa il modello economico.

### Rifare senza moltiplicare

"Rifalla" manda di nuovo le scelte con il campo `sostituisci`: il server toglie la
scheda vecchia e mette quella nuova. Ma solo se e' una scheda appena creata da un
telefono in questa serata (la stanza le ricorda in `appena_creati`) e nessuno ha
ancora premuto Inizia con quel personaggio. Senza questo controllo, un telefono
potrebbe cancellare il personaggio di un altro giocatore.

Anche le chiavi dei personaggi si scelgono con cura: "Brìna" diventa `brina`, e se
esiste gia' diventa `brina-2`. Due giocatori possono dare lo stesso nome senza che
una scheda cancelli l'altra.

## Passo venti: avventure su misura e avventure importate

Oltre al catalogo, in "Nuova campagna" ci sono due ambientazioni che scrive il master:

- **Su misura**: si scrivono due righe di spunti ("un faro sulla scogliera, una nave
  fantasma, pochi combattimenti") e il master inventa una campagna intera.
- **Importata**: si carica il PDF di un'avventura trovata, o se ne incolla il testo, e
  il master la riscrive nel formato della Locanda: tradotta in italiano se serve,
  adattata al primo livello e alle regole 2024, divisa in scene con prove e nemici.

In entrambi i casi il risultato e' un `campagna.md` come quelli del catalogo, e da li'
tutto funziona come sempre. Il codice sta in `app/su_misura.py`.

### Insegnare un formato con un esempio

Come fa il master a sapere com'e' fatto un buon `campagna.md`? Glielo mostriamo: nelle
istruzioni c'e' una campagna vera del catalogo, le Miniere di Ferrobruno, come
esempio del formato. E' una tecnica che si chiama **few-shot**: invece di descrivere
a parole ogni dettaglio (le sezioni, il tono, come si scrivono le classi difficolta'),
si da' un esempio ben fatto. Il modello capisce molto di piu' da un esempio che da un
elenco di regole. L'esempio non e' copiato nel codice: si legge dal file, cosi' se
miglioriamo l'ambientazione migliora anche l'esempio.

### Un PDF dentro la richiesta

Claude legge i PDF direttamente: il file si mette nel messaggio come blocco di tipo
`document`, codificato in **base64** (un modo di scrivere dati binari con sole lettere
e numeri, perche' una richiesta JSON puo' contenere solo testo). Il modello vede sia
il testo sia le immagini delle pagine: anche le tabelle dei mostri e le mappe.

Il percorso del file:

1. Nel browser, `FileReader.readAsDataURL` legge il PDF e lo trasforma in base64.
2. La pagina lo manda al server nel JSON della richiesta.
3. Il server lo mette in un blocco `document` per Claude, e salva l'originale nella
   cartella della campagna (`originale.pdf`), per poterlo riprendere in mano.

Ci sono limiti: l'API accetta richieste fino a trentadue megabyte. Restiamo sotto i
ventiquattro, e lo controlliamo sia nel browser (cosi' l'errore arriva subito) sia nel
server (perche' **il server non si fida mai del browser**: chiunque puo' mandare una
richiesta senza passare dalla nostra pagina).

### Risposte lunghe: lo streaming

Scrivere un'avventura intera richiede qualche minuto e molti token. Per le risposte
lunghe la libreria di Anthropic chiede di usare lo **streaming**: la risposta arriva
a pezzi mentre viene scritta, e la connessione resta viva. Senza, una richiesta di
molti minuti rischierebbe di scadere a meta'. Noi non mostriamo i pezzi: aspettiamo il
messaggio completo con `get_final_message()`. Lo streaming qui serve solo a tenere
viva la connessione.

### Non pagare per niente

Due controlli prima di chiamare il master, perche' ogni chiamata costa:

- il nome della campagna deve essere libero: se esiste gia', l'errore arriva subito,
  prima di spendere per un'avventura che non si potrebbe salvare;
- gli spunti, o il file, devono esserci.

Il costo della scrittura finisce nel conto della prima serata, insieme al resto: a fine
serata la TV dice quanto e' costata, tutto compreso.

## Passo ventuno: la porta con la parola d'ordine

Finche' la Locanda gira sul portatile, nel Wi-Fi di casa, chi la raggiunge e' gia' al
tavolo. Ma il passo successivo e' metterla su internet, e li' chiunque potrebbe aprire
la pagina, creare campagne e far lavorare il master con i nostri crediti. Prima di
uscire di casa serve una porta: la **parola d'ordine**.

Se nel file `.env` (o nelle impostazioni del servizio in cloud) c'e'
`LOCANDA_PAROLA_DORDINE`, ogni pagina la chiede. Se non c'e', tutto resta aperto come
prima: a casa non cambia niente. Il codice sta in `app/accesso.py`.

### Cookie e gettone

Chiedere la parola d'ordine a ogni pagina sarebbe insopportabile. Si fa come tutti i
siti: la si scrive una volta, e il server risponde con un **cookie**, un piccolo dato
che il browser conserva e rimanda da solo a ogni richiesta. Il cookie vale un anno.

Nel cookie pero' non mettiamo la parola d'ordine: mettiamo un **gettone** ricavato da
lei con **HMAC**, una funzione che mescola la parola con una chiave segreta in un modo
che non si puo' invertire. Se qualcuno legge il cookie, non scopre la parola. E se si
cambia la parola d'ordine, cambia il gettone e tutti i vecchi accessi smettono di valere:
e' il modo per "chiudere fuori" tutti in un colpo.

Il cookie ha tre opzioni di sicurezza:

- `httponly`: il JavaScript della pagina non lo puo' leggere, quindi uno script
  malevolo non lo puo' rubare;
- `samesite=lax`: il browser non lo manda quando la richiesta parte da un altro sito;
- `secure`: online, in https, viaggia solo cifrato.

### Il controllo in un punto solo: il middleware

Il controllo non e' scritto in ogni pagina: e' un **middleware**, una funzione che il
server esegue prima di ogni richiesta (lo stesso meccanismo del passo dodici, per la
cache). Se il gettone manca, le pagine rimandano a `/accesso`, le API rispondono
"401, serve la parola d'ordine". Restano libere solo la pagina di accesso e i file
statici che le servono.

Attenzione: i **WebSocket** non passano dai middleware http. Il canale della stanza
controlla il cookie da solo, all'apertura. E' il tipo di buco che si apre se si pensa
"tanto c'e' il middleware": per questo c'e' un test che prova a collegarsi senza cookie.

### Il QR apre la porta

Far scrivere una parola d'ordine sul telefono a ogni serata sarebbe scomodo. Il codice
QR sulla TV contiene anche il gettone (`?chiave=...`): inquadrandolo, il server
trasforma il gettone in cookie e il telefono e' dentro. Chi vede la TV e' al tavolo,
quindi va bene. Il QR ora usa anche lo stesso schema della pagina: `https` online.

### Due difese contro chi prova a indovinare

- Un secondo di attesa a ogni parola sbagliata: provarne migliaia diventa lentissimo.
- Il confronto con `hmac.compare_digest`, che impiega sempre lo stesso tempo: con un
  confronto normale una parola "quasi giusta" farebbe rispondere il server un
  soffio piu' tardi, e misurando quei tempi si potrebbe indovinarla lettera per
  lettera. Si chiama **attacco a tempo** (*timing attack*).

E dopo l'accesso la pagina torna dove si voleva andare, ma solo verso un percorso
dello stesso sito: un indirizzo esterno nel parametro `dopo` viene ignorato. Altrimenti
qualcuno potrebbe mandare un link che, dopo l'accesso, porta su un sito finto.

## Passo ventidue: il racconto anche sul telefono

Finche' si gioca nello stesso salotto, il racconto sta sulla TV e basta. Ma con la
Locanda su internet qualcuno puo' giocare da casa sua, e la TV non la vede. Serviva
che il telefono mostrasse anche lui il racconto.

### Riusare invece di riscrivere

Il telefono riceveva gia' tutto: lo stato della stanza, con le ultime voci del
diario, e ogni voce nuova appena arriva. Mancava solo il disegnarle. Quindi niente
server nuovo: un riquadro a scomparsa, **Il racconto**, con le ultime dieci voci.
E' chiuso all'inizio, perche' chi e' davanti alla TV non ne ha bisogno e il telefono
deve restare comodo per scrivere l'azione.

Per la voce, il telefono usa lo **stesso narratore** della TV (`narratore.js`). Un
modulo scritto bene si porta in un'altra pagina quasi gratis. Quasi: il narratore
dava per scontato che nella pagina ci fosse l'avviso "tocca per attivare la voce",
che esiste solo sulla TV. Sul telefono avrebbe dato errore. La correzione e' un
controllo: se l'elemento non c'e', si va avanti. E' la lezione tipica del riuso:
un modulo nato per una pagina si porta dietro le sue ipotesi su quella pagina.

### Ricordare le scelte di ciascuno

Aprire il riquadro e spuntare "leggi ad alta voce" sono scelte di chi tiene in mano
quel telefono, non della stanza. Per questo si salvano nel **localStorage** del
browser, e non sul server: un piccolo archivio che ogni sito ha nel browser, e che
resta anche ricaricando la pagina. Sempre dentro un `try`, perche' in una finestra
anonima puo' mancare, e la pagina deve funzionare lo stesso.

Un dettaglio: ricaricando la pagina il racconto si ridisegna, ma non si rilegge ad
alta voce. Si legge solo cio' che arriva di nuovo, altrimenti ogni ricarica farebbe
ripartire il master dall'inizio.

## Passo ventitre: due modi di creare un personaggio

Il percorso passo passo (classe, specie, origine) va bene per chi conosce il gioco.
Chi non lo conosce, invece, non sa cosa sia un "warlock", ma sa benissimo cosa
vorrebbe essere: "un vecchio marinaio che parla con il mare e cura le ferite". Per
lui c'e' il secondo modo: lo racconta a parole e il master traduce il desiderio nelle
scelte delle regole.

### La proposta non decide niente

Il master non crea il personaggio: **propone** classe, specie e origine, spiega
perche' e aggiunge un consiglio ("se lo vuoi piu' devoto, un chierico"). Il giocatore
puo' accettare o toccare "Cambia qualcosa": si passa al percorso passo passo con le
scelte del master gia' segnate, e si cambia solo quello che non convince. Il
racconto scritto all'inizio diventa la storia del personaggio, che il master poi
sviluppa nella scheda.

E' un principio che torna spesso quando si costruisce con un modello linguistico:
il modello **suggerisce**, la persona **decide**, il codice **controlla**. Nessuno dei
tre fa il lavoro degli altri.

### Lo schema con "enum"

Il master deve rispondere con chiavi che la Locanda conosce, come "druido", e non
con "Druido", "druida" o una classe inventata. Gli output strutturati lo garantiscono
con **enum**: nello schema JSON, per il campo classe, si elenca l'insieme delle
risposte possibili, e il modello non puo' uscirne. Lo schema si costruisce dal codice
(`list(CLASSI)`), quindi se un giorno si aggiunge una classe, la proposta la conosce
da sola.

Poi, per prudenza, `controlla_proposta` verifica di nuovo le chiavi. Sembra doppio
lavoro, ma e' la regola dei dati che arrivano da fuori: un test lo prova dando al
master finto una specie "drago", e la Locanda risponde con un errore chiaro invece
di creare una scheda rotta.

### Un'altra scelta, chiesta da Andrea

Il percorso passo passo ora parte dalla **classe**, non dalla specie. La classe e' la
scelta che cambia di piu' il modo di giocare, e anche il manuale del 2024 la mette
per prima.

## Passo ventiquattro: lo schermo del master umano

Fin qui il master umano raccontava a voce e basta: la TV restava muta, i nemici non
comparivano, e i dadi li tiravano i giocatori quando lui lo diceva. L'idea di Andrea:
chi fa il master inquadra un suo QR e sul telefono riceve la storia, poi tira i fili
da li'.

### Gli stessi strumenti di Claude

La scelta piu' importante e' anche la piu' semplice. Claude, per mettere un nemico
sulla TV o togliere punti ferita, chiama degli **strumenti** (`aggiungi_nemici`,
`modifica_pf`, ...), e il server li esegue con `esegui_strumento`. Lo schermo del master
umano manda gli stessi nomi con gli stessi dati, e il server li esegue con **la stessa
funzione**. Risultato: la TV e i telefoni non sanno, e non devono sapere, se dietro c'e'
Claude o una persona. E ogni correzione futura a uno strumento vale per tutti e due.

Si chiama separare il **cosa** (aggiungere un nemico) dal **chi** lo chiede. Quando due
parti di un programma fanno la stessa cosa in modi diversi, prima o poi una delle due
resta indietro; quando la fanno con lo stesso codice, non puo' succedere.

Solo due cose sono diverse:
- il racconto, che per Claude e' la risposta al turno, qui arriva come messaggio;
- il tiro chiesto: il turno di Claude si ferma ad aspettarlo (un `Future`, vedi il passo
  sui dadi), mentre il master umano non aspetta niente, quindi nessuno legge il risultato
  del `Future`. Se il tiro viene annullato, Python si lamenterebbe di un errore "mai
  letto": per questo aggiungiamo una piccola funzione che lo legge e lo ignora.

### Una chiave per i segreti

Lo schermo del master mostra cose che i giocatori non devono vedere. Per entrarci
serve una **chiave**, creata a caso a ogni apertura della stanza con il modulo
`secrets` (fatto apposta per i valori da non indovinare, a differenza di `random`).
La chiave sta solo nel QR del master: non viaggia mai nello stato che ricevono TV e
telefoni, e un test lo controlla. Senza chiave, il materiale risponde 403 ("vietato")
e il canale si chiude.

Non e' una cassaforte: chi e' in casa potrebbe chiedere il QR del master al server.
Ma lo scopo non e' difendersi dagli amici, e' evitare gli spoiler per sbaglio. Come
per il QR dei giocatori, vale la regola: chi vede la TV e' al tavolo.

### I tiri suggeriti dalla scheda

Chiedere un tiro deve essere veloce: il master sceglie il personaggio e il menu "Per
cosa" si riempie dalla sua scheda, con prove, abilita', tiri salvezza, attacchi e danni,
ognuno con il suo bonus. Per i danni la formula "1d8+3 taglienti" viene letta con
un'**espressione regolare**, uno schema per riconoscere pezzi di testo:
`(\d+)d(\d+)\s*([+-]\s*\d+)?` vuol dire "un numero, una d, un numero, e forse un piu' o
meno con un altro numero".

### Il Markdown senza librerie

La storia (`campagna.md`) e' in Markdown. Per mostrarla bastano titoli, elenchi,
grassetti e paragrafi, quindi una funzione di poche righe invece di una libreria. Una
regola che non si tradisce: il testo si inserisce con `textContent`, mai con
`innerHTML`. Cosi' anche se nel testo ci fosse del codice HTML, verrebbe mostrato come
testo e non eseguito.

## Passo venticinque: portare la propria campagna

Andrea ha chiesto: se degli amici hanno una campagna vera, giocata da mesi con il loro
master, come la portano alla Locanda? Serve tutto quello che hanno: gli appunti del
master, il racconto di cosa e' successo finora, e le schede dei personaggi, spesso su
carta. Il master Claude legge tutto **una volta**, e da quel momento la campagna si
gioca come le altre, anche con il master umano.

### Tre prodotti da un materiale

Dal materiale escono tre file:
- `campagna.md`, che **non ricomincia da capo**: al posto della "prima avventura" mette
  la parte di storia che stanno vivendo, e la Prossima scena e' il punto esatto dove si
  sono fermati. Prove e nemici sul livello dei personaggi, non sul primo.
- `riassunti.md`, con le serate passate, ma solo quello che i giocatori sanno.
- `personaggi.json`, con le schede trascritte.

Lo schema della risposta per la campagna e' quello delle avventure importate con un
campo in piu', `riassunti`. In Python si scrive `{**SCHEMA_CAMPAGNA, ...}`: l'operatore
`**` copia tutte le chiavi di un dizionario dentro un altro, e quelle scritte dopo
prendono il posto delle prime. Cosi' il nuovo schema eredita il vecchio senza
ricopiarlo.

### Leggere le foto

Le schede arrivano come PDF o come foto. Per Claude un PDF e' un blocco `document` e
una foto un blocco `image`, sempre in base64. Il modello legge anche la scrittura a
mano, e le istruzioni dicono cosa fare se un numero non si legge: ricavarlo dagli altri
numeri e dalle regole.

Il controllo dei numeri e' lo stesso dei personaggi nuovi (`unisci`), con una
differenza: i **limiti**. Un personaggio di primo livello non ha cinquanta punti ferita,
uno di quinto si'. Per questo `unisci` ora riceve i limiti come parametro: quelli del
primo livello per i personaggi nuovi, quelli di qualsiasi livello per le schede
importate. Una funzione, due usi, nessuna copia.

### Due chiamate insieme

La storia e le schede sono due lavori indipendenti: nessuno dei due ha bisogno
dell'altro. Con `asyncio.gather` partono insieme, e si aspetta la piu' lenta invece
della somma delle due. Con due chiamate da un minuto ciascuna, si risparmia un minuto
intero davanti alla pagina che dice "il master sta scrivendo".

### Tenere gli originali

Nella cartella della campagna restano i file caricati: gli appunti, `finora.md`, le
schede (`scheda-1.jpg`, ...). Se la trascrizione ha sbagliato qualcosa, l'originale c'e'
ancora, e si puo' correggere a mano `personaggi.json` guardando la foto.

## Passo ventisei: il messaggio perso del telefono in standby

Nella prima prova vera Andrea ha chiuso la sessione dalla TV, ma il telefono del
giocatore e lo schermo del master non sono tornati alla pagina iniziale. Il server
manda il messaggio "sessione chiusa" a tutti gli schermi collegati, ma un telefono con
lo schermo spento **non e' collegato**: il sistema chiude il WebSocket per risparmiare
batteria, e il messaggio va perso. Quando il telefono si riaccende, il canale si
ricollega da solo e riceve lo stato della stanza, ma il messaggio di chiusura non arriva
piu'.

La regola generale: un messaggio che dice "e' successo qualcosa" si puo' perdere; lo
**stato** invece si rimanda a ogni ricollegamento. Quindi le cose importanti vanno
ricavate anche dallo stato. Qui basta il numero di sessione: il telefono ricorda quello
con cui e' entrato, e se al ricollegamento lo stato ne porta uno piu' alto, la serata e'
finita mentre dormiva. Lo schermo del master fa lo stesso, e ora anche lui torna alla
pagina iniziale.

Per provarlo nel browser automatico abbiamo "spento" il telefono a mano: uno script
sostituisce `WebSocket` con una versione che tiene da parte i canali aperti, cosi' la
prova puo' chiuderli e impedire i ricollegamenti per qualche secondo, come fa un
telefono in standby.
## Passo ventisette: meno cose in vista, e i dadi veri

Dopo le prime prove Andrea ha notato che le pagine si stavano riempiendo. Tre ritocchi.

### Nuova campagna a passi

La pagina iniziale aveva un unico lungo modulo: luogo, dettagli, nome, personaggi,
master, difficolta'. Ora e' un percorso a passi, come la creazione del personaggio: una
domanda per schermata, con Avanti e Indietro. Le ambientazioni pronte stanno in un gruppo
a se', separate dalle avventure che scrive il master. Il passo dei dettagli compare solo
quando serve: e' un elenco di passi calcolato a ogni giro (`passiNuova()`), non fisso.
Toccato il luogo si va avanti da soli, e Invio nel campo del nome porta al passo dopo
invece di creare la campagna a meta'.

### Le impostazioni della partita sotto un pulsante

Sulla TV, prima di cominciare, master, difficolta', voce e dadi erano tutti in vista. Sono
gia' stati scelti creando la partita, quindi ora c'e' un solo pulsante con una riga di
riassunto ("master umano, difficolta' media, voce gratis, dadi virtuali"), che apre il
pannello per cambiarli. Il pulsante della voce in basso compare solo a partita iniziata.

La scritta del QR del master finiva sopra i pulsanti in basso. Il motivo e' un classico
delle griglie CSS: la riga della sala d'attesa ha un'altezza limitata
(`minmax(0, 1fr)`), ma il contenuto in piu' **trabocca** fuori dalla riga, sopra quello
che c'e' sotto. La cura e' dire alla sala d'attesa di restare nella sua riga e, se non ci
sta, di scorrere (`overflow-y: auto`), e poi stringere un po' caratteri e QR perche' ci
stia davvero.

### Dadi virtuali o dadi veri

Molti giocatori amano tirare i dadi veri. Nelle impostazioni ora si sceglie: con i dadi
**veri**, quando il master chiede un tiro, sul telefono compare un campo dove scrivere il
numero uscito; la Locanda aggiunge il bonus e confronta con la soglia, come sempre.

Il server non si fida del numero: per un d20 accetta solo da uno a venti, e solo se nelle
impostazioni ci sono i dadi veri. Altrimenti un telefono potrebbe mandare "venti" a ogni
tiro. E' la stessa regola di sempre: quello che arriva da fuori si controlla.

## Passo ventotto: il master umano con la storia gia' pronta

Con lo schermo del master, la persona che conduce doveva scrivere ogni racconto: le
mani sul telefono invece che sul gioco. L'idea di Andrea: un ibrido. La storia arriva
gia' divisa in pezzi da mandare sulla TV uno alla volta; il master sceglie quale, in
base a cosa decidono i giocatori, e scrive solo quando improvvisa.

### Separare quello che si legge da quello che si sa

Un testo di campagna mescola due cose: quello che i giocatori possono sentire ("la sala
profuma di pane") e quello che solo il master deve sapere ("il fuoco fatuo ha divorato
le lucciole"). Mandare sulla TV un paragrafo intero svelerebbe i segreti. Per questo la
storia per il master umano ha una forma sua, nel file `master.json`:
- **scene**, ognuna con i suoi **brani** da leggere (brevi, senza segreti, anche
  alternativi: cosa succede se la prova riesce o fallisce) e le **note** solo per il
  master;
- **nemici** pronti, con classe armatura, punti ferita e attacco, da mettere in campo
  con un tocco.

E' una **struttura dati** pensata per chi la usa: la stessa storia, organizzata per il
momento della partita invece che per la lettura.

### Chi la scrive

Il Guado delle Lucciole ha il suo `master.json` scritto a mano. Per le altre campagne lo
scrive Claude, una volta sola, quando il master preme "Prepara la storia": legge
`campagna.md` e i riassunti, e risponde con lo schema delle scene. Come sempre il codice
controlla quello che arriva (`preparazione.pulisci`): un tipo di nemico sconosciuto
diventa "mostro", cinquemila punti ferita diventano cinquecento.

I brani gia' mandati restano segnati, cosi' il master vede a che punto e'. Questa memoria
sta nel browser del master (`localStorage`), non sul server: riguarda solo il suo
schermo.

### Due colonne sul tablet

Sul telefono lo schermo del master ha le linguette: una sezione alla volta. Su un tablet o
un portatile, dai novecento pixel in su, una **media query** CSS cambia la disposizione:
la storia a sinistra, sempre visibile e con lo scorrimento suo, e i comandi a destra. Lo
stesso HTML, due impaginazioni: e' il **design responsivo**.

## Passo ventinove: una schermata alla volta

### Il problema

La pagina iniziale mostrava tutto insieme: i tre pulsanti grandi, il pannello aperto
sotto, e in fondo il riquadro per entrare dal telefono. Ogni funzione nuova allungava la
pagina, e chi la apriva per la prima volta non sapeva dove guardare.

### La soluzione: schermate e un pulsante Indietro

Ora la pagina e' fatta di **schermate**, e se ne vede una sola:
- l'inizio ha solo Nuova campagna, Continua e la demo;
- Nuova campagna chiede prima che tipo di avventura: le ambientazioni pronte oppure
  un'avventura vostra (su misura, importata, o la campagna che state gia' giocando);
- poi il luogo, solo del gruppo scelto; i dettagli, se servono; il nome;
- per ultime, sempre, le impostazioni della partita: chi fa il master e la difficolta'.

Ogni schermata ha il suo **Indietro**. Dal primo passo, Indietro riporta all'inizio.

Tecnicamente non ci sono pagine nuove: e' sempre lo stesso HTML, e una funzione
(`mostraSchermata`) accende un pezzo e spegne gli altri con l'attributo `hidden`. E' il
modo piu' semplice di fare una piccola **applicazione a pagina singola**: niente
ricariche, e le scelte fatte restano in memoria mentre si va avanti e indietro.

### Un dettaglio: cambiare idea

Se si sceglie "ambientazioni pronte", si sceglie un luogo, poi si torna indietro e si
passa a "un'avventura vostra", il luogo scelto prima non vale piu'. Il codice lo
dimentica nel momento in cui cambia il gruppo. E' una regola generale delle procedure a
passi: quando cambia una scelta, vanno rimesse in discussione quelle che dipendevano da
lei.

### L'avviso per il master umano

Lo schermo del master umano mostra la storia, i tiri, i personaggi e i nemici insieme:
su un telefono si sta stretti. Quando si sceglie il master umano compare un consiglio:
meglio un tablet o un portatile. E' un **avviso contestuale**: compare solo quando
serve, invece di stare sempre in pagina.

## Passo trenta: le immagini delle scene, disegnate dal programma

### Il problema

Andrea voleva un'immagine di sfondo per ogni scena: il canneto di notte, il porto al
tramonto. Le strade possibili erano tre:
- **generare le immagini con un servizio a pagamento**: belle, ma ogni immagine costa e
  serve un'altra chiave;
- **scaricare immagini da internet**: bisogna controllare la licenza di ognuna, e il
  repository diventerebbe pesante;
- **disegnarle con il codice**: gratis, leggere, senza licenze, sempre disponibili.

Abbiamo scelto la terza.

### Che cos'e' SVG

**SVG** e' un formato di immagine fatto di testo: invece di milioni di puntini colorati
contiene istruzioni come "un cerchio qui, di questo raggio, di questo colore". Il browser
le legge e disegna. Il vantaggio: l'immagine e' nitida a qualsiasi grandezza (perfetta
per una TV), pesa pochissimo, e si puo' costruire con JavaScript come una stringa.

### Come si costruisce un paesaggio

Il file `app/static/sfondi.js` disegna quattordici ambienti (locanda, villaggio, citta',
porto, mare, foresta, palude, montagna, strada, rovine, castello, tempio, grotta,
sotterraneo), ognuno in tre momenti del giorno: giorno, tramonto, notte.

Il trucco e' la **profondita' a strati**, quella dei teatrini di carta: un cielo con una
sfumatura, poi un crinale lontano chiaro, uno medio piu' scuro, e davanti le sagome
quasi nere (alberi, case, canne). Basta questo perche' l'occhio veda distanza.

I colori stanno in una tabella per momento del giorno: la stessa palude cambia
completamente tra il giorno e la notte, senza ridisegnare niente.

### Il caso, ma ripetibile

Se gli alberi fossero sempre nello stesso posto, tutte le foreste sarebbero uguali. Se
fossero casuali a ogni disegno, la scena cambierebbe ogni volta che la TV si ricollega.
La soluzione e' un **generatore pseudocasuale con seme**: una funzione che produce
numeri che sembrano casuali, ma partendo dallo stesso seme produce sempre la stessa
sequenza. Il seme e' il titolo della scena: "Il canneto di notte" e "La palude del
vecchio" sono due paludi diverse, ma ognuna e' sempre uguale a se stessa.

### Un errore istruttivo: gli id duplicati

Nella prima prova tutte le immagini avevano il cielo della notte. Il motivo: dentro un
SVG le sfumature hanno un nome (`id="cielo"`) e le forme le usano per nome. Con due SVG
nella stessa pagina, entrambi con `id="cielo"`, il browser usa sempre il primo. Sulla
TV succede durante la dissolvenza, quando la scena vecchia e quella nuova convivono per
un secondo. La correzione: ogni disegno aggiunge ai suoi id un suffisso casuale. Regola
generale: **un id deve essere unico in tutta la pagina**.

### Chi sceglie lo sfondo

- Il **master Claude**: lo strumento `cambia_scena` ora chiede, oltre al titolo,
  l'ambiente e il momento. Sono un `enum`, un elenco chiuso: Claude non puo' inventare un
  ambiente che non esiste.
- Il **master umano**: accanto al titolo ha due menu a tendina; e ogni scena preparata
  ha il pulsante "Porta qui la scena", che cambia titolo e sfondo con un tocco.
- La **preparazione** (`master.json`) ha ambiente e momento per ogni scena.

Il server controlla comunque: un ambiente sconosciuto viene ignorato e lo sfondo resta
quello di prima. Due test lo verificano, e un terzo controlla che ogni ambiente
dell'elenco Python sia davvero disegnato nel file JavaScript: due elenchi in due
linguaggi diversi rischiano di separarsi, e il test se ne accorge.

### Leggibilita'

Sopra l'immagine c'e' un **velo** del colore del tema, semitrasparente, e il testo del
racconto ha un'ombra morbida. L'immagine si vede, ma non disturba la lettura. Il cambio
di scena e' una **dissolvenza** di un secondo e mezzo con una transizione CSS
sull'opacita'.

## Passo trentuno: la musica suonata dal browser

### Perche' non dei file musicali

Per la musica di sottofondo valgono le stesse ragioni delle immagini: brani veri
vorrebbero dire licenze da controllare e megabyte nel repository. Il browser pero' ha
dentro un piccolo sintetizzatore: la **Web Audio API**. Con quella la musica si
compone mentre suona, e non si ripete mai uguale.

### Il grafo audio

La Web Audio funziona come uno studio di registrazione fatto di cavi. Si creano dei
**nodi** e si collegano tra loro:
- gli **oscillatori** producono un'onda (sinusoidale, triangolare): sono le "corde";
- i **gain** regolano il volume, e possono cambiarlo nel tempo: e' cosi' che una nota
  attacca e poi si spegne;
- i **filtri** tolgono le frequenze alte e ammorbidiscono il suono;
- il **convolver** fa il riverbero: gli diamo come "risposta della sala" un rumore che
  si spegne in tre secondi, generato al momento.

Tutto finisce in un ultimo gain, il volume generale, e poi agli altoparlanti.

### Comporre con regole semplici

`app/static/musica.js` ha quattro **umori**:
- **locanda**: scala maggiore, note pizzicate come un liuto;
- **viaggio**: scala pentatonica, suono di flauto, piu' lento;
- **mistero**: scala minore, note rade come campane;
- **battaglia**: piu' veloce, con un tamburo.

Ogni umore ha una nota di partenza, una scala e quattro accordi. Ogni otto battiti
cambia l'accordo del tappeto (tre note tenute, ognuna fatta da due oscillatori appena
stonati, cosi' il suono "respira"). A ogni battito, con una certa probabilita', suona una
nota della melodia: la melodia fa una **passeggiata casuale** sulla scala, piccoli passi
e ogni tanto un salto. Restando dentro la scala, qualsiasi sequenza suona bene.

L'umore segue la scena: il luogo decide tra locanda, viaggio e mistero, la notte
rallenta tutto, e i nemici in campo fanno partire la battaglia.

### Il tempo: programmare in anticipo

JavaScript non e' preciso al millesimo: se il browser e' occupato, un `setTimeout` puo'
arrivare in ritardo, e il ritmo zoppicherebbe. La Web Audio invece ha un orologio suo,
precisissimo. Il trucco classico e' lo **scheduler con anticipo**: ogni decimo di
secondo una funzione guarda quali battiti cadono nei prossimi trecento millisecondi e
li prenota sull'orologio audio. Anche se la funzione arriva un po' in ritardo, le note
suonano al momento giusto.

### Le regole del browser

I browser non lasciano suonare una pagina da sola: serve un gesto, un tocco o un clic
(**autoplay policy**). Per questo la musica parte sempre da un pulsante, "Musica", sulla
TV e nella pagina iniziale. Ogni tocco passa da spenta a bassa a media. Il browser si
ricorda la scelta (`localStorage`, solo su quel dispositivo) e, se era accesa, la
musica riparte al primo tocco sulla pagina.

### La musica si fa da parte

Quando il narratore legge, la musica scende a un terzo e poi risale. La musica controlla
dieci volte al secondo se la voce del browser sta parlando o se l'audio di Google sta
suonando, e sposta il volume con una curva morbida (`setTargetAtTime`), senza scatti.

### Come l'abbiamo provata senza ascoltarla

Una prova automatica non ha orecchie. Abbiamo inserito un **analizzatore** tra la musica
e l'uscita e misurato, per ogni umore, il picco e il valore medio del segnale: c'e'
suono, non e' mai muto e non arriva mai al massimo, quindi non distorce.

## Passo trentadue: la mappa a quadretti

### Che cosa volevamo

Il fratello di Andrea ha chiesto la mappa dei combattimenti con i quadretti e il raggio
d'azione. Le decisioni prese insieme:
- un quadretto vale un metro e mezzo, come nel manuale;
- ogni giocatore muove la sua pedina dal telefono, il master (Claude o umano) muove i
  nemici;
- toccando la propria pedina si vede dove ci si puo' muovere e fin dove arrivano le armi;
- le mappe le disegna il programma, ma chi crea o importa un'avventura puo' caricare le
  sue.

### La mappa come griglia di caratteri

La mappa e' una lista di stringhe, una per riga, dove ogni carattere e' un quadretto: `.`
si cammina, `,` e `~` sono terreno difficile (erba alta, acqua bassa: costano il doppio),
`#` e `T` bloccano (muri, alberi, colonne). E' una **rappresentazione testuale**: facile
da salvare in JSON, da mandare agli schermi e da leggere in un test.

### Generazione procedurale

`app/mappa.py` costruisce la griglia dall'ambiente della scena, con tecniche diverse:
- **stanze e corridoi** per i sotterranei: si parte da roccia piena, si scavano rettangoli
  e si uniscono;
- un **automa cellulare** per le grotte: si riempie la griglia di muri a caso, poi per
  quattro volte ogni quadretto diventa muro se attorno ne ha almeno cinque. Il rumore
  si "smussa" e prende la forma di una caverna;
- **sparpagliare e macchie** per foreste e paludi: alberi qua e la', chiazze tonde
  d'acqua.

Un problema delle mappe casuali e' che possono essere impossibili: un muro che taglia in
due la stanza. Per questo, alla fine, il generatore scava sempre un **sentiero** da
sinistra a destra, e libera le colonne dove entrano il gruppo e i nemici. Un test prova
tutti i quattordici ambienti con tre semi diversi e controlla che dal gruppo si arrivi
sempre ai nemici.

### Quanto lontano posso andare: una visita della griglia

Per colorare i quadretti raggiungibili serve sapere quanto costa arrivare a ciascuno. Si
usa una **visita in ampiezza** (in inglese breadth-first search): si parte dalla pedina,
si guardano gli otto vicini, poi i vicini dei vicini, accumulando il costo. Con il
terreno difficile la strada con meno passi non e' sempre la piu' economica, quindi un
quadretto si rimette in coda ogni volta che si trova un modo piu' economico di
raggiungerlo. Ci si ferma quando si supera la velocita' (nove metri, cioe' sei
quadretti).

Le diagonali costano un passo, come nelle regole del 2024. Per questo la distanza tra
due quadretti e' la **distanza di Chebyshev**: il massimo tra la differenza orizzontale e
quella verticale. E la "circonferenza" di una gittata sulla griglia e' un quadrato: e'
il bordo tratteggiato che si vede sul telefono.

### Lo stesso algoritmo due volte, e chi ha l'ultima parola

L'algoritmo esiste in Python (sul server) e in JavaScript (in `app/static/mappa.js`). Il
telefono lo usa per colorare subito i quadretti, senza aspettare la rete. Ma il server
**ricontrolla sempre**: un telefono modificato potrebbe mandare "mi sposto in fondo alla
mappa". E' la regola d'oro delle applicazioni in rete: **non fidarsi mai del client**.

### Le gittate dalla scheda

Le schede scrivono le armi a parole: "Arco lungo, 1d8+4 perforanti, fino a 45 metri". Il
telefono cerca i metri nel testo con un'**espressione regolare**. Se non ci sono, usa una
piccola tabella con le gittate del manuale (fionda nove metri, dardo di fuoco
trentasei). I nemici a tiro si illuminano.

### Claude e la mappa

Claude non vede la mappa. Riceve invece, nello stato, frasi come "Sulla mappa, la Rana e'
in mischia con Brina" o "a sei metri da Franco", e ha lo strumento `muovi_nemico`: dice
solo verso chi e di quanti metri, e la strada attorno agli ostacoli la trova il
programma con la stessa visita della griglia. E' una divisione dei compiti tipica:
**il modello decide, il codice calcola**.

### Le mappe caricate

Chi crea un'avventura sua puo' caricare delle immagini: si salvano in `mappe/` dentro la
campagna e si usano in ordine, una per combattimento. Sopra l'immagine si disegnano i
quadretti; il programma non sa dove sono i muri disegnati, quindi lascia camminare
ovunque e si fida del master. Il server consegna solo i file che conosce per nome
(`mappe_caricate`): chiedere `../campagna.md` restituisce "non trovato". E' la difesa
contro il **path traversal**, il trucco di uscire dalla cartella con `..`.

### Una correzione dopo la prova: i temi chiari

Provando sul televisore, Andrea ha notato che il tema "Diario di bordo" perdeva colore:
tutto grigio e spento. Il motivo e' il velo sopra l'immagine. Nei temi scuri il velo e'
scuro e copre per meta' un'immagine scura: tutto torna. Nei temi chiari il velo e'
chiaro, ma l'immagine sotto e' scura: mescolati a meta' danno un **grigio medio**, e il
testo (pensato per uno sfondo chiaro) perde contrasto. La correzione: nei temi chiari il
velo copre quasi tutto, e dell'immagine resta solo un'ombra. Lezione: quando si
sovrappongono colori semitrasparenti, il risultato dipende da tutti e due gli strati, e
va provato con ogni tema.

## La voce che non si sente e il testo che non si lascia scorrere

Durante la prova sul portatile sono emersi due problemi, utili da capire perché capitano in molte app web.

**Primo: la voce di Google veniva generata ma non si sentiva.** Il server chiedeva l'audio a Google (e Google lo contava nei caratteri consumati), ma il browser non lo suonava. Il motivo è la regola dell'autoplay: i browser non lasciano partire un suono finché la persona non ha toccato la pagina, e alcuni sono più severi, perché accettano solo un elemento audio "nato" da un gesto. Prima creavamo un elemento audio nuovo per ogni pezzo di racconto, molti secondi dopo l'ultimo tocco. Ora la pagina crea un solo lettore audio e, al primo tocco, gli fa suonare un istante di silenzio: da quel momento il browser lo considera autorizzato e lo riusiamo per tutta la serata. Se il browser blocca comunque il suono (l'errore si chiama NotAllowedError), il racconto resta in attesa e compare l'avviso "tocca per attivare la voce", invece di tacere.

**Secondo: lo scorrimento automatico combatteva con la mano.** Il diario scorre da solo seguendo la voce, impostando la posizione ogni cinquanta millisecondi. Se l'utente provava a scorrere, il programma lo riportava subito indietro. La soluzione è semplice: appena si usa la rotellina, si tocca lo schermo o si preme un tasto sul diario, lo scorrimento automatico si ferma. Regola generale: un automatismo deve sempre cedere il passo alla persona.

In più, toccando un racconto del master lo si riascolta: comodo anche per verificare che l'audio funzioni.

## Dopo la prima serata: il pop-up delle impostazioni e i turni dei giocatori

La prima partita vera con due giocatori ha mostrato due cose da sistemare.

**Le impostazioni che non si notavano.** Premendo "Impostazioni della partita", le righe comparivano sotto il pulsante, fuori dallo schermo del portatile: sembrava che non succedesse nulla. Ora si apre un pop-up sopra la pagina. In HTML esiste un elemento fatto apposta, dialog: con il comando showModal il browser lo mette in primo piano, scurisce il resto della pagina e lo chiude anche con il tasto Esc. Non serve costruire a mano lo sfondo scuro o il blocco dei clic: ci pensa il browser, ed è anche più accessibile per chi usa un lettore di schermo.

**I turni.** Prima ogni azione scritta da un telefono faceva partire subito il master. Con due giocatori succedeva questo: il master chiedeva "che fate?", Franco rispondeva per primo e il master ripartiva senza aspettare Luna. La soluzione ha tre parti.

1. **Il master dice a chi tocca.** Nelle istruzioni gli chiediamo di chiudere ogni racconto con una riga come "Tocca a: tutti" oppure "Tocca a: Luna". È un piccolo protocollo di testo tra il programma e il modello: costa pochissimo, perché è una riga sola, e il programma la toglie prima di mostrarla e leggerla ad alta voce. Si poteva usare uno strumento apposito, ma avrebbe richiesto una chiamata in più al modello a ogni turno.
2. **Il server tiene il conto.** La stanza ricorda chi è atteso e chi ha già scritto. Un'azione di chi non è atteso viene ignorata, una seconda azione dello stesso giocatore pure. Il master riparte solo quando hanno scritto tutti gli attesi, e riceve le azioni insieme, in un unico turno. Il controllo sta sul server e non solo sul telefono: un telefono rimasto con la pagina vecchia non può aggirarlo.
3. **Gli schermi lo mostrano.** La TV scrive per esempio "Franco, Luna: scrivete le vostre azioni. Hanno scritto uno su due." Sul telefono di chi non è di turno, o di chi ha già scritto, la casella dell'azione si blocca con un avviso.

Se il master dimentica la riga finale, nessuno è bloccato e tutto funziona come prima: è una scelta prudente, perché un errore del modello non deve mai fermare la partita.
