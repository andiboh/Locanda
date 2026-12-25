# Locanda

La Locanda dei Viandanti: una webapp per giocare di ruolo attorno a un tavolo,
con la storia sulla TV, la scheda sul telefono e, presto, un master Claude.

## Come funziona

- Sulla TV si sceglie tra **Nuova campagna** e **Continua una campagna**. Sotto c'e'
  il pulsante della **demo**, "La Campana di Valfonda": una partita di mezz'ora,
  da uno a cinque giocatori con personaggi gia' pronti, per vedere come funziona la
  Locanda. Le campagne si possono fissare in cima all'elenco con la puntina. La campagna si apre in una **stanza**, che
  mostra un codice di quattro lettere.
- Prima di tutto la TV **racconta la storia** che i viandanti stanno per vivere, letta
  ad alta voce; solo dopo i telefoni aprono la **galleria dei personaggi**, ognuno con
  ritratto, nome e una sua frase.
- Si può giocare **a squadre**, fino a venti persone: sulla TV si dice quante sono, il
  programma forma fino a cinque squadre di al massimo quattro persone, e ogni squadra usa
  un solo telefono. Il master estrae a caso il capogruppo, che scrive per tutti, e a volte
  chiede direttamente a un singolo. Se nessuno risponde entro il tempo scelto, il master
  va avanti, e un tiro non fatto lo tira la Locanda.
- In combattimento la mappa va **a turni**: ci si muove solo nel proprio turno, al
  massimo della propria velocità, e dopo l'azione si resta fermi fino al turno dopo.
- Ogni giocatore entra dal telefono con quel codice, o inquadrando il QR, e sceglie il
  suo personaggio, oppure **lo crea da zero** in due modi: passo passo (classe, specie,
  origine e due righe su com'e'), oppure **a parole**, raccontando che personaggio vorrebbe:
  il master propone classe, specie e origine, e il giocatore accetta o cambia. La Locanda
  fa i conti con le regole e il master scrive la scheda completa, con magie,
  equipaggiamento e storia. Una campagna nuova puo' partire senza personaggi. La TV chiede in quanti giocate; quando tutti hanno premuto **Inizia**
  sul telefono, il master apre la storia. Racconta solo per i personaggi al tavolo e
  calibra i nemici sul loro numero.
- I dadi li tirano i giocatori: quando serve una prova, un attacco, un danno o un tiro
  salvezza, il master si ferma e sul telefono compare una finestra con il dado e la soglia
  da raggiungere: si preme "Tira!", il dado rotola un attimo e appare il risultato,
  insieme sulla TV. I dadi dei nemici li tira il master.
- Nei combattimenti la TV mostra i nemici in scena, ognuno con un'immagine del suo tipo
  (bestia, non morto, costrutto e cosi' via) e una barra dei punti ferita che scende.
- La scheda sul telefono mostra i bonus da aggiungere al dado: caratteristiche, abilita',
  tiri salvezza, attacchi, e poi magie e capacita'. Il master legge le stesse schede.
- Oltre alle ambientazioni pronte, una campagna puo' essere **su misura** (si danno
  pochi spunti e il master scrive l'avventura) o **importata** (si carica il PDF o il
  testo di un'avventura trovata, e il master la adatta alla Locanda). Serve Claude.
- Si puo' anche portare **la vostra campagna**, quella che giocate gia' con un master
  umano: gli appunti del master (PDF o testo), il racconto di cosa e' successo finora e le
  schede dei personaggi (PDF o foto). Claude legge tutto una volta e prepara la storia che
  riparte da dove eravate, i riassunti delle serate passate e le schede, con il loro
  livello. Poi si gioca anche con il master umano e il suo schermo.
- Dal telefono si scrive l'azione; tutto compare sulla TV in tempo reale.
- Chi gioca a distanza segue il racconto anche dal telefono, nel riquadro **Il racconto**,
  e puo' farselo leggere ad alta voce dal telefono stesso.
- La TV puo' anche **leggere ad alta voce** il racconto del master, e il testo scorre
  insieme alla voce. Tre modi, scelti sulla TV e ricordati da ogni campagna: senza voce,
  voce gratis (quella del browser: su Windows le migliori sono in Edge) e voce Google
  (a consumo, gratis fino a un milione di caratteri al mese).
- Il master e' Claude: legge le azioni, tira i dadi, aggiorna i punti ferita e racconta
  la scena sulla TV. Senza chiave API il master resta spento e il resto funziona lo stesso.
- All'inizio si sceglie **chi fa il master**: Claude pieno (il migliore), Claude economico
  (un modello piu' piccolo, molto meno caro) oppure un master umano, gratis, con i dadi
  liberi sul telefono. E si sceglie la **difficolta'**: facile, media, difficile o molto
  difficile; la TV la puo' cambiare finche' la sessione non comincia. Alla chiusura della sessione la TV mostra quanto e' costata la
  serata, e la campagna la annota in `costi.md`.
- Con il master umano la TV mostra un secondo QR: chi fa il master lo inquadra e apre lo
  **schermo del master**. Li' legge la storia con i suoi segreti, scrive il racconto che
  compare sulla TV, chiede i tiri ai giocatori (bonus presi dalle schede, soglia a scelta),
  mette in scena i nemici, toglie e ridà punti ferita, tira di nascosto. Funziona senza
  chiave API: non costa niente.
- La partita si salva da sola dopo ogni azione. A fine serata, "Chiudi la sessione" sulla
  TV fa scrivere al master il riassunto, da cui riparte la sessione successiva.
- In una campagna le avventure sono **capitoli**: quando una finisce, il master scrive
  l'epilogo, riporta il gruppo al sicuro e propone i ganci per la prossima; i personaggi
  continuano con quello che hanno guadagnato. Solo la demo finisce con l'avventura.

## Avvio in locale

Serve Python 3.11 o successivo.

```bash
python -m venv .venv
source .venv/bin/activate        # su Windows: .venv\Scripts\activate
pip install -r requirements.txt
uvicorn app.main:app --host 0.0.0.0 --port 8000
```

Per accendere il master, copia `.env.example` come `.env` e inserisci la tua chiave API
di Anthropic. Il file `.env` resta solo sul tuo computer: non va mai su GitHub.
Se la Locanda e' raggiungibile da internet, aggiungi `LOCANDA_PAROLA_DORDINE`: ogni
pagina chiedera' la parola d'ordine, e dal codice QR i telefoni entreranno senza
scriverla. Con un proxy https davanti, avvia uvicorn con `--proxy-headers`.
Per la voce Google aggiungi nello stesso file `GOOGLE_TTS_API_KEY`, una chiave di un
progetto Google Cloud con l'API Text-to-Speech attiva. Senza, restano la voce gratis e
la scelta senza voce.
Per i ritratti a fumetto aggiungi `GEMINI_API_KEY`, una chiave di Google AI Studio: dalle
impostazioni della partita sulla TV si crea il ritratto di ogni personaggio, anche da una
foto, e si salva nella cartella `ritratti` della campagna. Senza chiave la TV disegna da
sola un volto per ognuno.
Con la stessa chiave la pagina `http://localhost:8000/pixel` crea ritratti in pixel art per
un videogioco: PNG piccoli e trasparenti, a 24 colori, separati dalle campagne.
La pagina `http://localhost:8000/viandante` è la **fabbrica del viandante**: personaggi, nemici
e ambienti a strati per un altro gioco, ritagliati e archiviati con etichette, con un limite di
spesa mensile. Si scarica tutto in uno ZIP con il suo catalogo.
La stessa chiave apre la **Bottega dei Volti** (`http://localhost:8000/bottega`, oppure
`lanciatori/bottega-dei-volti.bat`): si apre una sessione con un limite di spesa comune e il
suo QR porta telefoni e tablet a farsi il ritratto, da una foto, da un disegno o da zero. Il
QR apre solo quella sessione, anche quando la Locanda ha la parola d'ordine. Ognuno dice il
suo nome e ha la sua galleria da scorrere con il dito, che ritrova dallo stesso dispositivo anche nelle sessioni dopo; sul
tablet di tutti si passa da una persona all'altra con "Cambia persona". Di ogni ritratto si
salva la cartolina con nome e descrizione, o il ritratto da solo.
Una **bottega personale** (`http://localhost:8000/personali`) è la stessa cosa per una persona
sola: parola segreta sua, limite di spesa al mese, aspetto da personalizzare e una memoria dei
gusti che lei può leggere, correggere e cancellare. Può avere un indirizzo internet tutto suo:
nel tunnel di Cloudflare si aggiunge un secondo nome pubblico verso `http://localhost:8000`, poi
si scrive lo stesso nome in `/personali`. Da quell'indirizzo il resto della Locanda non esiste.
La pagina `/gestione` raccoglie tutte queste porte: è quella da tenere sul telefono. Da
`/personali` una bottega si può anche eliminare, scrivendo il nome per conferma.
Tutto sta in `campagne/_personali/NOME`: per spostarla su un altro computer si copia la cartella.

Bottega dei Volti e botteghe personali possono anche vivere **su un server loro**, senza la
Locanda: `uvicorn app.shops:app --host 0.0.0.0 --port 8080 --proxy-headers`. Senza
`LOCANDA_PAROLA_DORDINE` questo server non parte, e `LOCANDA_CAMPAGNE` deve indicare un disco
che resta dopo un riavvio. Mai tenerlo acceso insieme alla Locanda sulla stessa cartella dei dati.

La cartella `online/` contiene la versione **senza PC**: le stesse pagine, con il programma su
Cloudflare Workers e dati e ritratti su Supabase. Per prepararla:

1. in un progetto Supabase si esegue `online/database/migrations/` nell'editor SQL, si aggiunge
   `botteghe` agli schemi esposti e si pubblica la funzione `online/functions/draw`, con "Verify JWT" spento;
2. si salvano su Cloudflare le impostazioni elencate in `online/.dev.vars.example`, e si mette
   Cloudflare Access davanti alle pagine di gestione (l'elenco è `MANAGEMENT` in `online/src/worker.py`);
3. si pubblica da GitHub: scheda Actions, "Pubblica le botteghe", Run workflow.

Due strumenti si usano dal PC, con le stesse impostazioni in `online/.dev.vars` (mai su Git):

```
python online/tools/backup.py                  una copia di dati e ritratti in campagne/_copie-botteghe
python online/tools/backup.py --restore FILE   la rimette, solo in un archivio vuoto
python online/tools/move_in.py NOME            porta online la bottega di campagne/_personali/NOME
```

La chiave di Gemini serve anche al pulsante **Parla** del telefono quando il browser non sa
ascoltare da solo: il telefono registra e Gemini scrive. Con `LOCANDA_ASCOLTO=google`
ascolta Gemini per tutti; il modello si cambia con `LOCANDA_MODELLO_ASCOLTO`. Il
microfono funziona solo da un indirizzo https (il tunnel), non da `http://192.168...`.
Con la stessa chiave compare anche la **voce Gemini**, che recita: il narratore ha la sua
voce (Fenrir, cambiabile con `LOCANDA_VOCE_MASTER`) e ogni personaggio riceve la sua la
prima volta che parla. Il modello si cambia con `LOCANDA_MODELLO_VOCE` (di base
`gemini-3.8-flash-tts`). Google concede 100 richieste al giorno per modello: la Locanda
ne usa circa due per risposta del master e, quando un modello le ha finite, passa da sola
ai modelli di riserva (`LOCANDA_MODELLI_VOCE_RISERVA`, separati da virgole), poi alla voce
Google e infine a quella del browser.

Poi:

- sul portatile o sulla TV apri `http://localhost:8000` e scegli o crea una campagna;
- quanto hanno speso il master, i ritratti e l'ascolto in una stanza si vede su `http://localhost:8000/api/stanze/CODICE/costi`;
- sul telefono, collegato allo stesso Wi-Fi, inquadra il codice QR che compare sulla TV.
  In alternativa apri `http://INDIRIZZO-DEL-PORTATILE:8000` e scrivi il codice: la TV
  mostra anche l'indirizzo. A mano si trova con `ipconfig` su Windows o
  `ipconfig getifaddr en0` su Mac.

## Un indirizzo fisso su internet

Senza configurazione, i lanciatori con `-Tunnel` usano un tunnel provvisorio di
Cloudflare: gratis e senza account, ma con un indirizzo `trycloudflare.com` nuovo a
ogni avvio. Per un indirizzo che non cambia serve un dominio su Cloudflare e un tunnel
con nome:

1. sul pannello di Cloudflare, **Networking → Tunnels → Create Tunnel**; il comando
   proposto contiene il token (la stringa che inizia con `eyJ`);
2. nel tunnel, una rotta **Published application** dal sottodominio scelto a
   `http://localhost:8000`;
3. nel `.env`, `LOCANDA_TUNNEL_TOKEN` (il token) e `LOCANDA_INDIRIZZO_PUBBLICO`
   (per esempio `https://locanda.example.com`).

Da lì il lanciatore accende quel tunnel, aspetta che sia collegato e apre l'indirizzo
fisso; anche i codici QR della TV portano lì, in https.

## Provare con i bot, temi stagionali, eventi

- **Prove con i bot.** Dalla pagina iniziale, "Provate un'avventura con i bot": il master
  gioca da solo con giocatori finti, su una copia dell'avventura, a squadre o con un
  telefono a testa, anche con bambini piccoli. La TV mostra il turno e il conto; alla fine
  il costo resta nella tabella delle prove. Serve la chiave API.
- **Temi stagionali.** A dicembre la Locanda ha da sola il tema di Natale, e dal primo
  gennaio torna quella di sempre. Un tema scelto sulla TV resta. Per vedere una stagione
  in un altro giorno: `LOCANDA_OGGI=2026-12-25` nel `.env`.
- **Eventi speciali.** Un file JSON in `campagne/eventi/` (privato) o `esempi/eventi/`
  descrive una partita pronta: pagina di benvenuto con i nomi, tema, nome del master e
  impostazioni. Si apre da `/evento/ID`. L'esempio: `/evento/natale-alla-locanda`.
- **Lanciatori.** In `lanciatori/`: `avvia-locanda.bat` accende tutto e apre la pagina
  iniziale; `locanda-su-internet.bat` fa lo stesso con il tunnel di Cloudflare;
  `evento-di-prova.bat` accende anche il tunnel e apre l'evento di esempio a
  tutto schermo. Per un evento vostro si copia il `.bat` e si cambia il nome dopo
  `evento/`. Sul desktop si crea un collegamento al `.bat` e gli si dà l'icona
  `lanciatori/icone/locanda-neve.ico` (tasto destro, Proprietà, Cambia icona).

## Test

```bash
pip install -r requirements-dev.txt
pytest
LOCANDA_ONLINE=1 pytest tests/test_online.py   # le botteghe online, con un Supabase locale: serve Docker
```

## Struttura

```
app/
  main.py        server FastAPI: pagine, API e canale WebSocket
  shops.py       il server con solo le due botteghe, senza la Locanda
  web.py         cio' che i due server hanno in comune: parola d'ordine, file, immagini, QR
  stanze.py      stanze, stato del gioco e invio dei messaggi agli schermi
  dadi.py        tiro dei dadi, usato anche come strumento del master
  master.py      il master: agente Claude con strumenti e ciclo agentico
  campagne.py    creazione, salvataggio e riassunti delle campagne
  rete.py        l'indirizzo del portatile nella rete di casa, per il codice QR
  bots.py        i giocatori bot per provare un'avventura e il suo conto
  seasons.py     i temi stagionali
  events.py      gli eventi speciali
  personal_shop.py, personal_routes.py   le botteghe personali, con la memoria dei gusti
  face_shop.py, face_people.py, face_routes.py   la Bottega dei Volti: ritratti per tutti, e il muro di ognuno
  face_ideas.py, personal_ideas.py, portrait_words.py   domande, stili e testi, in comune con online/
  static/        pagine HTML, stile e JavaScript (home, TV, telefono)
online/          le botteghe su Cloudflare e Supabase, senza il PC
esempi/
  ambientazioni/     il catalogo: ogni cartella e' un'ambientazione che si sceglie in
                     Nuova campagna (ambientazione.json, campagna.md, riassunti.md e,
                     se ha personaggi suoi, personaggi.json)
  demo/              l'avventura dimostrativa con cinque personaggi pronti
  eventi/            un evento speciale di esempio
lanciatori/      i .bat per avviare tutto con un doppio clic, e la loro icona
campagne/        le tue campagne e i salvataggi (solo sul tuo computer, esclusa da Git)
docs/
  architettura.md  com'e' fatta la Locanda: architettura e scelte principali
tests/           test automatici
```

## Le ambientazioni

In Nuova campagna si sceglie dove si gioca: il Guado delle Lucciole (mistero
tranquillo), le Miniere di Ferrobruno (sotterranei), la Citta' delle Maschere
(indagine) o il Bosco dei Sussurri (fiaba leggera). Ognuna ha la prima avventura
pronta e qualche gancio per le successive. Per aggiungerne una basta una cartella
nuova in `esempi/ambientazioni/` con gli stessi file: se non ha `personaggi.json`,
usa i cinque personaggi pronti della demo.

## Le campagne

Ogni campagna e' una cartella dentro `campagne/`:

- `campagna.md`: ambientazione, mistero, personaggi e prossima scena. Il master lo legge
  all'inizio di ogni sessione: modificalo pure a mano.
- `personaggi.json`: le schede iniziali dei personaggi.
- `riassunti.md`: i riassunti delle sessioni passate, aggiunti dal master a fine serata.
- `salvataggio.json`: lo stato della partita, scritto in automatico.
- `costi.md`: quanto e' costato il master, una riga per serata.

La cartella `campagne/` non va su GitHub: resta solo sul computer che fa da server.
Contiene anche `fissate.json`, l'elenco delle campagne fissate in cima, e la cartella
`demo/`, che viene ricopiata da `esempi/demo` ogni volta che la demo riparte.

## Le regole

Quest'opera include materiale tratto dal System Reference Document 5.2.1 ("SRD 5.2.1") di Wizards of the Coast LLC, disponibile all'indirizzo https://www.dndbeyond.com/srd. Il SRD 5.2.1 è concesso in licenza ai sensi della licenza di attribuzione 4.0 Internazionale di Creative Commons, disponibile all'indirizzo https://creativecommons.org/licenses/by/4.0/legalcode.

Il testo è diviso in schede nella cartella `app/srd/`, che il master consulta durante il gioco.
