# Com'è fatta la Locanda

La Locanda dei Viandanti è una webapp per giocare di ruolo attorno a un tavolo. La
storia scorre sulla TV, ogni giocatore ha la sua scheda sul telefono, e il master può
essere Claude oppure una persona. Questo documento descrive l'architettura e le scelte
principali, con il motivo di ciascuna. Per installare e avviare il progetto si veda il
[README](../README.md).

## In breve

| Parte | Scelta | Perché |
|---|---|---|
| Server | Python con FastAPI | asincrono, leggibile, adatto al tempo reale |
| Tempo reale | un canale WebSocket per stanza | TV e telefoni si aggiornano appena qualcuno agisce |
| Interfaccia | HTML, CSS e JavaScript semplici, senza framework | nessun passaggio di compilazione, codice leggibile |
| Master | agente Claude con strumenti e ciclo agentico scritto a mano | ogni passaggio è visibile e aggiorna subito gli schermi |
| Dati | file nella cartella della campagna | facili da leggere, correggere a mano e copiare |
| Grafica, musica, mappe | generate dal programma | gratis, leggere, senza licenze da gestire |
| Hosting | un portatile di casa, con un tunnel e una parola d'ordine | nessun costo fisso |

## Gli schermi

- **La TV** (o il portatile collegato alla TV) mostra la scena, il racconto, i tiri, i
  nemici e la mappa. Da qui si crea o si sceglie una campagna e si apre una stanza.
- **Il telefono** di ogni giocatore mostra la scheda del personaggio, il campo per
  scrivere l'azione, la finestra del dado, la pedina sulla mappa e, per chi gioca a
  distanza, il racconto.
- **Lo schermo del master umano**, su telefono o tablet, mostra la storia con i suoi
  segreti e i comandi per guidare la partita.

Ogni partita vive in una **stanza** identificata da un codice di quattro lettere, scelte
tra quelle che non si confondono a voce. Ai telefoni basta inquadrare il codice QR
mostrato dalla TV.

## Con AI o senza AI

La prima cosa che chiede la pagina iniziale è come si gioca: **con AI** o **senza AI**.
Con AI si arriva al menu completo, dove lavorano i servizi a consumo: il master Claude
(pieno, economico o ibrido), la creazione del personaggio raccontata a parole, le
avventure su misura e importate, la preparazione della storia per il master umano, la
presentazione scritta dal master, il fumetto della serata rifinito dal modello, i bot,
e i servizi Google (ritratti, scene dipinte, ascolto, voce a consumo). Senza AI il menu è
più piccolo e **nessuna funzione chiama un servizio a pagamento**: si parte solo dalle
ambientazioni pronte, il master è una persona (con il suo schermo), i personaggi si
creano passo passo dalla classe, i ritratti sono i volti disegnati dalla Locanda o
un'immagine caricata, le scene sono gli sfondi disegnati, il microfono usa solo il
riconoscimento del browser e la voce è quella del browser.

La scelta resta nell'indirizzo (`/?ai=si`, `/?ai=no`): tornando dalla TV, o aprendo la
pagina da un lanciatore, si ritrova lo stesso menu. Ogni apertura di una stanza la
porta al server (`ai` nella richiesta), e la stanza la tiene in `Stanza.ai`.

Il punto importante è che il controllo vive **nel server**, non solo nella pagina. Il
menu nasconde i pulsanti, ma ogni strada che costa controlla la stanza:

- `claude_for(stanza)` restituisce Claude solo se c'è la chiave **e** la stanza gioca
  con AI; `master_di` ne dipende, quindi senza AI il master Claude non parte mai;
- ritratti generati, ascolto con Gemini, voce Google e preparazione rispondono con un
  errore chiaro; la scena dipinta non parte (`scenes.paint`);
- lo stato mandato agli schermi (`ai`, `voci`, `scene_ai_possible`,
  `portraits_can_generate`, `master_disponibile`) dice alla TV e ai telefoni cosa
  mostrare.

Una serata senza AI non cambia la campagna: `set_ai(False)` mette da parte il master e
la voce scelti per le partite con AI (`ai_stash`), il salvataggio continua a scrivere
quelli, e con AI tornano da soli. Così la stessa campagna si può giocare una sera con
Claude e una sera tra amici, gratis.

## Pieraldo, il locandiere che fa da master

La cornice di ogni partita è la Locanda stessa. I giocatori sono viandanti seduti nella
sala; il locandiere, **Pieraldo** (un giovane merlo mago, la mascotte della Locanda), è
anche il master. Ogni nuova avventura si apre sempre allo stesso modo:

1. la TV chiede in quanti si gioca (o quante persone, a squadre);
2. Pieraldo si alza dal bancone, chiede silenzio, cerca volontari e racconta l'incarico;
3. poi chiede chi si fa avanti: dal telefono ognuno sceglie un personaggio pronto, ne crea
   uno nuovo su misura per quella storia, oppure porta un **viandante** che ha già
   viaggiato in un'altra avventura della Locanda.

Il nome è "Pieraldo" quando il master è Claude; si cambia con `LOCANDA_MASTER_NOME` nel
`.env` o con `master_nome` in un evento speciale. Con il master umano il nome resta vuoto,
perché il master è una persona vera al tavolo. Nelle istruzioni del master Claude c'è la
sua identità: il locandiere che ha mandato in viaggio i volontari e ora li guida.

Pieraldo ha **due ritratti**: `master-locandiere` (grembiule e boccale), mostrato mentre
racconta la storia prima dei personaggi, e `master` (il narratore con il libro aperto),
mostrato durante il gioco. Quelli di base stanno in `esempi/pieraldo/`; si sostituiscono
per tutte le campagne in `campagne/_locanda/ritratti/` (fuori da Git) o per una sola nella
sua cartella `ritratti/`. Vince il più vicino. Il trattino basso tiene la cartella comune
al riparo dai nomi delle campagne, che non cominciano mai con un trattino basso.

Un viandante che torna è una **copia** della sua scheda: l'altra avventura non cambia.
Arriva riposato (punti ferita pieni), senza il nome di chi lo giocava là, con il suo
ritratto se c'era, e con l'elenco delle avventure già vissute (`viaggi`), che il master
legge nella scheda. La creazione di un personaggio nuovo riceve anche la storia appena
raccontata, così il master lo costruisce adatto all'incarico.

## Prima la storia, poi i personaggi

Ogni avventura comincia raccontando ai viandanti la storia che stanno per vivere, e solo
dopo si scelgono o si creano i personaggi: così ognuno sa in che racconto entra (fiaba,
mistero, sotterraneo) prima di decidere chi essere. La presentazione è un file della
campagna, `presentazione.md`: per le ambientazioni pronte è scritta a mano, per le altre la
scrive il master una volta sola, quando la TV apre la stanza, e resta salvata.

Durante la presentazione la TV la mostra come una didascalia a fumetto e la legge ad alta
voce; i telefoni aspettano. Finita la voce, oppure con il pulsante Avanti, i telefoni
aprono la **galleria dei personaggi**: ritratto, nome, una frase del personaggio e una
riga di descrizione. Il master, all'inizio della partita, sa che la storia è già stata
raccontata e non la ripete.

L'inizio di ogni avventura ha quindi **tre fasi nette**: alla Locanda il locandiere
racconta il gancio, senza chiedere azioni né tiri; poi i volontari scelgono o creano i
personaggi, e nessuno riceve una scena tutta sua; infine si parte, con un solo racconto
d'ingresso per tutto il gruppo che comincia già dentro il primo luogo dell'avventura (il
viaggio dalla Locanda è dato per fatto) e una prima domanda rivolta a tutti. Il master
viene chiamato per la prima volta solo nella terza fase, quindi le prime due non possono
trasformarsi in gioco per errore.

## A squadre, fino a venti persone

Con molte persone a tavola (un pranzo di famiglia) non tutti hanno un telefono, e venti
voci insieme coprirebbero il master. Per questo esiste il gioco a squadre (`app/teams.py`):

- sulla TV si sceglie "a squadre" e si dice quante persone giocano, da tre a venti;
- il programma forma le squadre: **al massimo quattro persone per squadra**, il minor
  numero di squadre possibile e mai più di cinque. Tredici persone diventano quattro
  squadre, una da quattro e tre da tre;
- in alternativa la TV **sorteggia** le squadre: si scrivono i nomi, una riga per ogni
  gruppo che deve restare unito (un bambino con i genitori). `teams.draw` mette prima i
  gruppi più grandi, ognuno nella squadra con più posti liberi (scelta a caso tra quelle
  pari), e apre una squadra in più se i gruppi non entrano; i nomi estratti restano nella
  squadra (`persone`) e compaiono come pulsanti sul suo telefono;
- ogni squadra ha un telefono. Le persone se lo passano per aggiungersi, con il proprio
  nome, il personaggio e l'indicazione se si tratta di un bambino piccolo;
- quando la squadra è pronta, il master estrae a caso il **capogruppo**, che tiene il
  telefono e scrive per tutti;
- il master si rivolge alle squadre per nome ("Tocca a: Squadra Rossa", "tutte le
  squadre", "la prima squadra che risponde"), e a volte chiede direttamente a un singolo
  personaggio, che risponde dal telefono della sua squadra.

Il telefono di una squadra mostra una scheda alla volta, con un pulsante per ogni membro;
quando il master chiede un tiro o una risposta a un membro, il telefono passa da solo
alla sua scheda.

Le istruzioni del master ricevono l'elenco delle squadre e, se ci sono, dei bambini
piccoli: con loro niente scene spaventose, domande semplici e momenti tutti per loro.
Squadre e bambini sono fissati all'inizio della partita, quindi il prompt di sistema
resta uguale per tutta la serata e la cache continua a funzionare.

**La rete di sicurezza.** Si può fissare un tempo per rispondere (uno, due o tre minuti;
due di base nel gioco a squadre). Il conto alla rovescia parte quando la TV ha finito di
leggere il racconto, e si vede sulla TV e sui telefoni. Se una squadra non risponde in
tempo, il master va avanti e decide qualcosa di prudente per lei; se un tiro non viene
fatto in tempo, lo tira la Locanda. Ogni turno ha un numero progressivo: un timer
rimasto indietro, scaduto quando il turno è già cambiato, se ne accorge e non fa niente.

## Provare un'avventura con i bot

Prima di una serata importante (un pranzo con quindici persone) servono tre risposte:
se l'avventura arriva fino in fondo, come la racconta il master e quanto costa. Provarla
con quindici persone vere non si può, quindi la Locanda riempie il tavolo di **bot**
(`app/bots.py`):

- l'avventura scelta (una campagna, la demo o un'ambientazione pronta) viene **copiata**
  (`campagne.crea_prova`): la prova gioca sempre sulla copia, quella vera resta
  intatta, e la stessa prova si può ripetere quante volte si vuole. La copia ha un file
  `prova.json` che la tiene fuori dall'elenco delle campagne;
- si sceglie il tavolo: un telefono a testa (da uno a cinque) o a squadre (da tre a
  venti), con qualche bambino piccolo se si vuole provare anche quello. Se l'avventura
  ha meno personaggi che persone, quelli mancanti nascono sul momento con le regole di
  `creazione.py`, senza chiamare nessun modello;
- il master è quello vero, pieno o economico, con i suoi strumenti e lo stile di
  racconto scelto per la prova (essenziale, variabile, ricco), che finisce nel conto:
  così si confrontano anche gli stili, a parità di avventura;
- quando tocca ai bot, **una sola chiamata** al modello economico scrive le azioni di
  tutti quelli attesi, con un output strutturato: la risposta è un JSON con una voce per
  ogni chiave attesa, e le chiavi possibili sono un `enum` nello schema. Chi manca riceve
  un'azione di riserva, così la prova non si blocca mai;
- le azioni dei bot seguono la **stessa strada** di quelle dei telefoni
  (`messaggio_dal_telefono`, `message_from_team`): stessi controlli sul turno, stesse
  squadre, stesso capogruppo. Si prova il programma vero, non una sua imitazione;
- i dadi che il master chiede li tira la Locanda dopo un paio di secondi, riusando la
  rete di sicurezza del gioco a squadre;
- la prova si ferma da sola dopo il numero di turni scelto, quando l'avventura finisce,
  dopo tre errori di fila del master, oppure con "Ferma i bot" sulla TV.

Alla fine la Locanda scrive **il conto**: turni del master, costo del master, costo per
turno e ogni dieci turni, e a parte il costo dei bot, che in una serata vera non ci sono.
Le prove si accumulano in `campagne/prove.json` e la pagina iniziale le mostra in una
tabella, così si confrontano tavoli diversi (sei, nove, quindici persone). Durante la
prova la TV mostra in alto il turno e il conto parziale.

## Temi stagionali

Un tema può diventare predefinito solo per un periodo dell'anno (`app/seasons.py`). Il
primo è Natale: dal primo al trentuno dicembre la pagina iniziale ha il tema natalizio,
il villaggio sotto la neve e un saluto, e ogni stanza che non ha mai scelto un tema usa
quello di Natale. Dal primo gennaio tutto torna alla Locanda di sempre, senza toccare
niente.

La regola che lo rende possibile: una stanza ricorda **se** il suo tema è stato scelto
sulla TV (`theme_chosen`). Se sì, lo tiene tutto l'anno; se no, il tema si ricalcola a
ogni apertura dalla data di oggi. Un tema scelto a mano vince sempre su una stagione. I
salvataggi più vecchi non hanno questa informazione: un tema diverso da quello di base
vuol dire che era stato scelto.

Una stagione è una riga in `SEASONS`: un tema, i giorni di inizio e fine (anche a
cavallo di capodanno), lo sfondo, il meteo e il saluto della pagina iniziale. La
variabile `LOCANDA_OGGI` fa finta che oggi sia un altro giorno: serve a vedere una
stagione prima che arrivi, e nei test a non dipendere dalla data vera.

## Eventi speciali e lanciatori

Un **evento** è una partita preparata per un'occasione (`app/events.py`): la storia
scritta e salvata, i personaggi pronti, e nel giorno della festa niente da scegliere.
È un piccolo file JSON con:

- la pagina iniziale dell'evento, `/evento/ID`: titolo, benvenuto, i nomi delle persone
  al tavolo, sfondo, meteo e tema dell'occasione, e un solo grande pulsante;
- le impostazioni della partita, applicate all'apertura finché la partita non è
  cominciata: master, gioco a squadre o no, difficoltà, voce, tempo per rispondere;
- il nome del master ("Pieraldo"), che compare sulla TV e nelle istruzioni del master.
- se si gioca con AI o senza (`"ai": false`): un evento senza AI si apre sempre così,
  qualunque cosa sia stata scelta alla porta, e la sua pagina non propone i bot.

Gli eventi veri, con nomi veri, stanno in `campagne/eventi/`, fuori da Git come ogni
campagna; gli esempi in `esempi/eventi/`. La partita di un evento è una campagna
normale; se non esiste ancora e l'evento indica `crea_da`, nasce da quell'ambientazione:
così l'esempio funziona subito.

Il **lanciatore** è in `lanciatori/`: un file `.bat`, l'unico che Windows apre con un
doppio clic, chiama uno script PowerShell che accende il server, se chiesto accende il
tunnel di Cloudflare (quello fisso se il `.env` ha il token, altrimenti uno provvisorio
di cui legge l'indirizzo https dal registro), poi apre il browser sulla
pagina dell'evento, anche a tutto schermo. Due lanciatori aprono direttamente un menu:
`gioca-con-ai.bat` e `gioca-senza-ai.bat`. Un `.bat` non ha un'icona sua: l'icona
(`lanciatori/icone/locanda-neve.ico`, una locanda sotto la neve) si mette sul
collegamento al `.bat` che si crea sul desktop.

## Il server e il tempo reale

Le pagine e le azioni puntuali (creare una stanza, caricare un'avventura, chiedere
l'audio della voce) passano da normali richieste HTTP. Tutto il resto viaggia su un
**WebSocket**, un canale che resta aperto e permette al server di inviare messaggi agli
schermi appena qualcosa cambia.

Il protocollo è fatto di messaggi JSON con un campo `tipo`. Appena uno schermo si
collega riceve un messaggio `stato` con tutto quello che serve per disegnarsi da zero;
poi riceve solo le novità. Così un telefono che torna dallo standby, o una TV che si
ricarica, ritrova subito la partita completa.

Lo stato di gioco vive nella stanza (`app/stanze.py`): personaggi, diario, scena, nemici,
mappa, turni. Il server è l'unica fonte di verità: gli schermi mostrano, il server
decide.

Chi si collega dice chi è, e da questo dipende cosa può fare: il telefono di un
personaggio, il telefono di una squadra, lo schermo del master umano, un telefono che
sta ancora scegliendo (solo in ascolto) oppure la TV. Solo la TV cambia le impostazioni
della partita.

## Il master Claude

Il master è un **agente**: un modello linguistico con a disposizione degli strumenti e un
ciclo che li esegue (`app/master.py`).

1. Arriva l'azione dei giocatori.
2. Il server manda a Claude le istruzioni, la campagna, la storia della serata e
   l'elenco degli strumenti.
3. Claude risponde con un racconto oppure chiede uno strumento: tirare un dado, chiedere
   un tiro a un giocatore, togliere punti ferita, cambiare scena, mettere in campo o
   muovere un nemico, chiudere l'avventura.
4. Il server esegue lo strumento in Python, aggiorna subito gli schermi e rimanda il
   risultato a Claude, finché il turno non è concluso.

Il ciclo è scritto a mano, invece di affidarlo all'automatismo della libreria, perché ogni
strumento eseguito deve comparire subito sulla TV. Un tetto al numero di giri evita che un
turno confuso continui all'infinito.

Alcuni principi guidano il disegno:

- **Il modello decide, il codice calcola.** Dadi, somme, soglie, punti ferita, distanze e
  percorsi sulla mappa sono calcolati dal programma. Al modello resta il racconto e la
  scelta di cosa fare.
- **L'essere umano dentro il ciclo.** Quando serve un tiro di un giocatore, lo strumento
  apre un'attesa (un `asyncio.Future`) e il turno del master si sospende finché il
  telefono non manda il dado. Il server intanto continua a servire tutti gli altri.
- **Il testo prima del tiro.** Quello che Claude scrive prima di chiedere uno strumento
  compare subito sulla TV, così il giocatore sa perché sta tirando e quale soglia deve
  superare.
- **I turni.** Il master chiude ogni racconto con una riga che dice a chi tocca e come
  aspettare: un solo personaggio (gli altri non possono scrivere), tutti (il master
  riparte quando hanno scritto tutti) oppure il primo che risponde (utile per una
  domanda o una decisione veloce). Il server tiene il conto di chi ha già scritto; se
  l'indicazione manca, nessuno resta bloccato.
- **Il ritmo del racconto.** Con la voce attiva, ogni racconto mandato alla TV ha un
  numero di lettura. Prima di mostrare un dado, del master o di un giocatore, e prima del
  racconto successivo, il server aspetta che la TV dica di aver finito di leggere quel
  numero. Se la conferma non arriva, smette di aspettare dopo un tempo stimato dalla
  lunghezza del testo. Senza voce, o senza TV collegata, non aspetta niente.
- **Il racconto in diretta.** Le chiamate del turno usano lo streaming dell'API: il testo
  arriva a pezzi mentre il modello lo scrive. Ogni volta che una frase è completa, il
  server manda alla TV tutto quello che è pronto (`app/story_stream.py`), e la voce
  comincia a leggere la prima frase mentre il modello scrive ancora le successive. Solo
  frasi intere, mai la riga "Tocca a", e un pezzo nuovo aspetta che la TV abbia finito
  di leggere il precedente. Quando il pezzo è completo arriva il solito evento del
  racconto, con lo stesso numero: la TV tiene il testo che ha già e prende la versione
  finale. Se il turno si rompe a metà, la TV toglie il pezzo incompleto.
- **Le scelte di gruppo.** Una decisione che ha una sola risposta per tutto il gruppo
  (dove andare, quale strada prendere) si chiude con "Tocca a: chiunque": il gruppo ne
  parla al tavolo e il master riparte con la prima risposta. "Tocca a: tutti" resta per
  le azioni individuali, come un round di combattimento.
- **Il ritmo variabile.** Una partita è una conversazione, non un libro letto ad alta
  voce. Le istruzioni chiedono un racconto ricco solo entrando in un luogo nuovo e nei
  momenti chiave, e per il resto risposte brevi: la prima frase è l'effetto dell'azione
  dei giocatori, i PNG parlano a battute corte invece di essere riassunti, ogni risposta
  lascia una scelta o una posta in gioco, e la domanda finale è rivolta a un personaggio
  preciso, a rotazione, invece di un generico "cosa fate?". Lo **stile del racconto**
  (`story_style`: essenziale, variabile, ricco; variabile di base) sposta solo la
  manopola: si sceglie nella scheda Racconto e voce, si cambia anche a partita iniziata e
  si salva con la campagna. Viaggia nello stato in fondo a ogni messaggio, non nel prompt
  di sistema: così vale dal turno dopo e la cache dei prompt non si rompe. Con il master
  umano la scelta non compare.
- **La fine dell'avventura.** Il master chiama lo strumento di chiusura prima di scrivere
  l'epilogo, e la risposta dello strumento gli chiede un epilogo completo. Se il modello
  spezza comunque una frase attorno allo strumento, il server ricuce i due pezzi in un
  solo racconto. Alla fine della demo nessuno è più atteso.
- **Un combattimento non comincia con i dadi.** Nel turno in cui il master chiama
  `aggiungi_nemici` il codice rifiuta ogni tiro, con un errore che il master legge:
  prima racconta il luogo e i nemici (e cambia scena se serve), la mappa compare alla
  fine del racconto, e l'iniziativa si tira nel turno dopo. Le istruzioni da sole non
  bastavano.
- **La demo sopravvive a un riavvio.** Le stanze vivono in memoria, ma la partita è su
  disco: se il server si riavvia a metà serata, "Riprendi la demo" riparte dal
  salvataggio; solo "Ricomincia" la ricopia da zero.
- **La storia si aggiunge solo in fondo.** I messaggi già inviati non si modificano mai,
  lo stato che cambia viaggia in fondo a ogni messaggio e il prompt di sistema resta
  identico per tutta la serata. Così la cache dei prompt funziona e i costi restano bassi.
- **Il ragionamento vecchio non viaggia.** Ogni blocco di ragionamento del modello è
  firmato insieme al prompt di sistema con cui è nato. Il prompt può comunque cambiare
  tra un turno e l'altro (un giocatore che si siede, un luogo appena dipinto, un riavvio
  del server), e allora l'API rifiuterebbe tutta la storia. Per questo il prompt si
  scrive una volta per turno e resta fermo fino alla fine del turno, e i turni già finiti
  partono senza ragionamento: solo il turno in corso lo rimanda identico, come chiede
  l'API nel mezzo di una chiamata a uno strumento. La storia salvata resta intera.
- **La serata si chiude sempre.** Se il master non riesce a scrivere il riassunto, il
  codice ne scrive uno di ripiego (gli ultimi racconti e i punti ferita) e la sessione
  si chiude lo stesso.
- **Un turno interrotto non corrompe la partita.** Se un turno si rompe a metà, viene
  tolto per intero; al riavvio, la storia salvata viene tagliata all'ultima risposta
  completa del master.

### Tre modi di fare il master

All'inizio della partita si sceglie chi racconta:

- **pieno**: il modello più capace;
- **economico**: un modello più piccolo, molto meno caro;
- **umano**: nessun modello, costo zero.

Il master è uno solo nel codice: la stanza sceglie il modello, e una funzione restituisce
il master Claude oppure niente quando racconta una persona. Il costo si calcola chiamata
per chiamata con i prezzi del modello usato, si mostra a fine serata e si annota nella
cartella della campagna.

### Il master umano

Lo schermo del master umano invia al server **gli stessi strumenti** che usa Claude, con
gli stessi dati, e il server li esegue con la stessa funzione. TV e telefoni non sanno, e
non hanno bisogno di sapere, chi c'è dietro. Ogni correzione a uno strumento vale per
entrambi.

La storia per il master umano è preparata in anticipo (`app/preparazione.py`): scene con i
brani da leggere ai giocatori, pronti da mandare sulla TV con un tocco, note riservate e
nemici già pronti. Il master umano non deve scrivere durante la partita. Lo schermo è
protetto da una chiave generata a caso a ogni apertura della stanza, che viaggia solo
nel QR del master e mai nello stato condiviso.

### Chiamate a parte

Alcuni lavori sono chiamate separate dalla partita, per non sporcare la storia della
serata e non rompere la cache:

- **creazione dei personaggi** dal telefono (`app/creazione.py`), passo passo o a parole;
- **avventure su misura e importate** (`app/su_misura.py`), anche da PDF;
- **campagne già in corso** portate da un altro tavolo, con appunti, racconto e foto
  delle schede.

Queste chiamate usano gli **output strutturati**: uno schema JSON garantisce il formato
della risposta. I numeri delle schede vengono poi ricontrollati dal codice rispetto alle
regole e ai limiti del livello. Per insegnare il formato di una campagna, le istruzioni
includono una campagna vera del catalogo come esempio. Le risposte lunghe usano lo
streaming per tenere viva la connessione, e i lavori indipendenti partono in parallelo.

## Il manuale e la crescita dei personaggi

### Le regole ufficiali, in schede

Il master consulta il **System Reference Document 5.2.1** in italiano, la parte delle regole
di D&D 2024 pubblicata con licenza CC-BY-4.0 (attribuzione in `app/srd/LICENZA.md`).
`tools/build_rulebook.py` lo divide una volta sola in 1.885 schede: regole, classi, origini,
talenti, equipaggiamento, incantesimi, oggetti magici, mostri. Ogni scheda ha titolo, sezione,
pagina e testo originale, e quando servono i numeri già separati (classe armatura, punti
ferita, grado di sfida). Il PDF non sta nel repository: serve solo per rifare le schede.

La lettura segue la struttura con cui il PDF è marcato (titoli, paragrafi, tabelle) e non la
posizione delle parole sulla pagina, che con due colonne e tabelle a tutta pagina non basta.

`app/rulebook.py` cerca per parole, con la radice (lupo, lupi) e una tolleranza agli errori di
battitura. Non usa embedding: chi cerca conosce il nome di quello che cerca, l'archivio è
piccolo e sta in memoria, e una ricerca costa pochi millesimi di secondo e nessuna chiamata.
Il master ci arriva con lo strumento `consulta_manuale`; nelle istruzioni è scritto quando
aprirlo e quando no, perché ogni consultazione è un giro in più.

### I conti li fa il programma

`app/growth.py` contiene esperienza, livelli, slot incantesimo, riposi e tesori.

- **Nemici.** Il master indica la scheda del mostro più vicino: punti ferita, classe armatura,
  velocità ed esperienza arrivano dal manuale. A fine scontro l'esperienza si divide tra chi è
  al tavolo.
- **Traguardi.** Un mistero risolto vale 1/20, 1/10 o 1/5 della strada verso il livello
  successivo; la fine di un capitolo 1/3. Il master sceglie la misura, non la cifra. Sono
  regole della Locanda, come le tabelle delle monete: l'SRD non ne ha.
- **Salita di livello.** Compare sul telefono quando l'esperienza basta e non si combatte. Il
  server manda le scelte possibili (caratteristiche, trucchetti, incantesimi) e le ricontrolla
  quando tornano. La scheda cambia per **differenze**, non si ricalcola da zero: un'arma +1 o un
  dono del master restano. Il master lo viene a sapere con una riga `[Crescita]`.
- **Slot, riposi, bottino, inventario.** Ogni spesa passa da uno strumento che può rifiutare:
  slot finiti, monete che non ci sono, oggetti magici troppo rari per il livello.

Le schede nate prima di questa funzione non hanno campi nuovi: classe e livello si leggono
dalla descrizione, e la scheda si riscrive solo quando qualcosa cambia davvero.

## I dati

Ogni campagna è una cartella dentro `campagne/`, che resta sul computer che fa da server
e non va su Git:

- `campagna.md`: ambientazione, trama, personaggi non giocanti e prossima scena, scritta
  in modo che il master la legga a ogni sessione e una persona la possa correggere;
- `personaggi.json`: le schede;
- `riassunti.md`: un riassunto per serata, da cui riparte la sessione successiva;
- `salvataggio.json`: lo stato della partita, scritto dopo ogni azione;
- `master.json`: la preparazione per il master umano, quando c'è;
- `costi.md`: il costo di ogni serata, una colonna per servizio (master, ritratti, ascolto, voce).

Le ambientazioni pronte stanno in `esempi/ambientazioni/`, una cartella ciascuna con gli
stessi file. Aggiungerne una non richiede codice: **i dati descrivono, il codice legge**.

Tema grafico, voce e difficoltà appartengono alla campagna, non al browser: ogni
schermo li riceve dalla stanza, e c'è una sola fonte di verità.

### La mappa a turni

Con il master Claude il combattimento va a turni, e il turno di un personaggio ha due
tempi: prima la pedina si muove dal telefono, al massimo della sua velocità, e si ferma
("Fermo qui"); poi il giocatore scrive l'azione. Al master arriva, prima dell'azione, una
riga `[Mappa]` con lo spostamento e la nuova posizione: quanti metri, il terreno, i ripari,
il nemico più vicino. Il movimento torna intero solo quando il master richiama quella
pedina dopo la sua azione, non a ogni suo messaggio; mentre il master pensa, o se non
chiama nessuno, tutte le pedine restano ferme. Ogni nemico si muove una volta per
risposta del master, al massimo della sua velocità. Il server tiene il conto e ricontrolla
sempre; il telefono colora solo i quadretti ancora raggiungibili. Con il master umano le
pedine restano libere, perché i turni li tiene lui.

Lo stato che il master legge descrive ogni pedina: l'avversario più vicino e la distanza,
il terreno su cui sta (acqua bassa, terreno difficile), un riparo accanto, e se tra lei e
l'avversario c'è un ostacolo che dà copertura (una linea dritta da centro a centro che
attraversa un muro, un albero o una colonna).

Una mappa nuova non compare subito: aspetta che la TV abbia finito di leggere il racconto
con cui il master apre lo scontro, poi prende il posto della scena, che resta dietro,
scura e sfocata, fino alla fine della battaglia.

### La pagina di battaglia sul telefono

Durante uno scontro il telefono apre da solo una quarta scheda, **Battaglia**: in alto la
mappa con "Fermo qui", sotto i nemici in piedi con la loro distanza (il più vicino è già
scelto) e una carta per ogni attacco e magia del personaggio. La carta è verde quando
arriva al nemico scelto, rossa con "avvicinati di tot metri" quando non arriva (e dice se
il movimento rimasto basta), neutra per le magie su un compagno o su di sé. Il testo è in
parole semplici ("Corpo a corpo: devi essere accanto al nemico. Mira buona. Danni: da 4 a
11") al posto di "+5, 1d8+3". Toccando una carta l'azione si scrive da sola nel riquadro.

Le gittate stanno in `app/ranges.py`: tutte le armi del manuale del 2024 e le magie più
usate fino al quinto livello, in metri (un quadretto, un metro e mezzo), con i nomi
italiani, le varianti più comuni e i nomi inglesi. Vince il nome più lungo contenuto nel
nome sulla scheda ("Arco lungo +1" è un arco lungo, "Dardo di fuoco" non è un dardo). Una
gittata scritta sulla scheda ("fino a 45 metri") ha la precedenza. Quello che la tabella
non conosce compare comunque, senza colore. Le carte arrivano nello stato della mappa
(`azioni`), le distanze le calcola il telefono con la stessa regola delle diagonali.

### Mappe dipinte e riusate

`app/battle_maps.py`. La griglia del combattimento resta quella generata dal programma,
perché lì stanno le regole del movimento. Per l'aspetto, il programma disegna la griglia
come uno schizzo a blocchi di colore (un PNG scritto a mano, senza librerie) e lo manda a
Gemini con il luogo della storia, chiedendo la stessa pianta dipinta dall'alto, ogni
elemento nel suo quadretto. Lo schizzo è 16:9 con la griglia al centro a tutta altezza:
la TV mostra l'immagine con `slice`, che taglia le due strisce laterali, così quadretti e
pittura coincidono.

Ogni mappa dipinta finisce in una libreria condivisa, `campagne/_locanda/mappe/`, con la
sua griglia. Uno scontro cerca prima una mappa dello stesso luogo, poi dipinge una mappa
nuova se Gemini è disponibile e il tetto della serata non è raggiunto
(`LOCANDA_TETTO_MAPPE`, tre di base), altrimenti riusa una mappa dello stesso tipo di
ambiente non ancora usata nella stanza, altrimenti mostra la griglia disegnata. Il costo
di una mappa si spende una volta e si recupera nelle avventure successive.

## Grafica, suono e mappe

Tutto il materiale audiovisivo è generato dal programma, senza file esterni né servizi a
pagamento.

- **Sfondi delle scene** (`app/static/sfondi.js`): paesaggi in SVG costruiti a strati,
  per quattordici ambienti e tre momenti del giorno. Un generatore pseudocasuale con il
  titolo della scena come seme rende ogni scena diversa dalle altre ma sempre uguale a se
  stessa.
- **Musica** (`app/static/musica.js`): composta nel browser con la Web Audio API, con
  quattro umori che seguono la scena. Le note sono programmate in anticipo
  sull'orologio audio, così il ritmo resta preciso, e il volume scende quando parla il
  narratore.
- **La TV viva** (`app/static/atmosphere.js` e `app/static/dice.js`): lo sfondo si
  avvicina lentamente come una telecamera su un quadro fermo; sopra lo sfondo una tela
  disegna neve, pioggia, nebbia, braci vicino al fuoco, lucciole nel bosco di notte o
  polvere nelle rovine, secondo il luogo, l'ora e il meteo che il master sceglie con
  `cambia_scena`. A ogni cambio di luogo il titolo della scena compare al centro per
  qualche secondo, e mentre la voce legge le parole non ancora lette restano più tenui.
  Quando qualcuno tira, al centro della TV compare un dado della forma giusta che
  rotola e si ferma sul risultato, con un suono sintetizzato. Il server ha già tirato:
  la TV mette in scena solo il risultato. Chi ha chiesto al sistema di ridurre le
  animazioni le vede ferme.
- **Il fumetto** (`app/static/comic.js` e `app/portraits.py`): sulla TV il racconto segue
  le convenzioni dei fumetti. La narrazione del master sta in una didascalia rettangolare
  accanto al suo ritratto; le battute dei personaggi non giocanti stanno in nuvolette con
  il ritratto di chi parla; le azioni dei giocatori in nuvolette a destra, con il ritratto
  del personaggio. Il master scrive ogni battuta in un paragrafo che comincia con il nome e
  i due punti, e la TV lo riconosce con un'espressione regolare: nessuno strumento in più,
  nessun costo in più. I ritratti sono immagini nella cartella `ritratti/` della campagna,
  con il nome del personaggio, preparate una volta e riusate; lo stato della stanza dice
  quali esistono, con la data dell'ultima modifica, così un ritratto rifatto si vede
  subito. Per chi non ha un'immagine la TV disegna in SVG un volto a fumetto, sempre
  uguale per lo stesso nome. Mentre la voce legge, il ritratto di chi sta parlando si
  illumina.
  I ritratti si possono creare dalle impostazioni della partita con un modello di
  immagini di Google (Gemini), partendo da una descrizione e, se si vuole, da una foto a
  cui somigliare. Costano pochi centesimi l'uno, per questo si creano solo a mano, prima
  della serata, e mai durante il gioco. Come per la voce, la chiave resta sul server.
  Ogni immagine creata per un nome è una **versione** (`ritratti/bozze/<nome>/<istante>`),
  e nessuna viene sovrascritta: la TV le mostra tutte in una striscia sotto l'anteprima
  grande, e "Tieni questo" copia quella scelta al posto del ritratto e la manda a tutti
  gli schermi. Si cancella una versione solo con un gesto esplicito, confermato due volte.
  Lo stile della casa è fisso: le istruzioni a Google finiscono con regole che la
  descrizione non può scavalcare (fumetto medievale, sfondo pergamena in tinta unita uguale
  per tutti e uguale ai volti disegnati, nessuna cornice nell'immagine). La cornice a
  cartolina la disegna l'app in CSS, identica per ogni ritratto. In alternativa si usa un'immagine propria, gratis e così
  com'è, anche dal telefono di ogni giocatore; un'immagine propria si può anche far
  ridisegnare da Google nello stile della Locanda, tenendo il personaggio.
- **Tre viste del racconto** (`app/static/dialogue_box.js`): di base la scena occupa tutto
  lo schermo e il racconto sta in un **riquadro di dialogo** in basso, come nei giochi di
  ruolo per console: il ritratto di chi parla, il suo nome su una targhetta e il testo. Un
  racconto lungo non scorre: è diviso in pagine di una o due frasi, senza mai mescolare
  due persone nella stessa pagina. Ogni pagina ricorda dove comincia nel testo, così con la
  voce accesa il riquadro gira pagina quando la voce ci arriva; senza voce ogni pagina
  resta il tempo di leggerla, e un tocco la gira a mano. Il racconto in streaming allunga
  le pagine senza farle ripartire. La vista **cinema** è lo stesso riquadro con un altro
  foglio di stile (bande nere, sottotitoli, ritratto tondo), e la vista **diario** è il
  fumetto di prima. Il diario si costruisce sempre: cambiare vista cambia solo una classe
  CSS, è istantaneo e non perde niente. La scelta (`story_view`) sta nelle impostazioni
  della partita e nel pulsante "Vista" in basso, vale anche a partita iniziata ed è
  salvata con la campagna.
- **Telecamera e momenti chiave** (`app/cues.py`, `app/moments.py`, `app/static/camera.js`): il
  master scrive nel racconto delle **indicazioni di regia**, ognuna su una riga a sé:
  `[inquadra: sinistra]` (oppure destra, centro, alto, basso, vicino, tutto) e
  `[momento: stella-spezzata | CRAC!]`. Il server le toglie dal testo, sia nel racconto in
  streaming sia in quello finale, e ricorda **dove** erano, come posizione in caratteri nel
  testo pulito. La TV le esegue quando il riquadro di dialogo arriva in quel punto: con la
  voce accesa quando la voce lo legge, senza voce quando la pagina compare. La telecamera
  sposta e ingrandisce lo sfondo con una transizione lenta, come su un quadro fermo; un
  cambio di scena la riporta all'inquadratura intera. Un momento chiave apre una pagina a
  tutto schermo, come una tavola di fumetto, con il paragrafo seguente come didascalia e una
  scritta grande facoltativa; si chiude quando quel paragrafo è stato letto, o con un
  tocco. Se nella cartella `momenti/` della campagna c'è un'immagine con quel nome la
  pagina la mostra. Altrimenti, con le scene dipinte accese, l'immagine del momento si chiede
  a Gemini appena il suo paragrafo è completo nel racconto in streaming, e si salva in
  `momenti/` (lo stesso momento non costa mai due volte); finché non arriva la pagina usa la
  scena stessa, molto vicina, e poi l'immagine compare in dissolvenza. I momenti pronti sono
  nello stato della stanza e nello stato che riceve il master. Le indicazioni stanno nel
  testo e non sono strumenti perché uno strumento si esegue solo dopo che il modello ha
  finito di scrivere: la telecamera arriverebbe in ritardo sulla voce. Così invece non
  c'è nessuna chiamata in più, e funzionano anche per il master umano.
- **Apertura con Pieraldo grande** (`app/static/tv.html`, `app/static/dialogue_box.js`): la
  storia raccontata prima dei personaggi è una presentazione. A sinistra il ritratto di
  Pieraldo locandiere a cartolina, grande quanto mezza TV; a destra il nome dell'avventura,
  e sotto il prologo in una pagina di pergamena. La pagina usa lo stesso motore del
  riquadro di dialogo: `makeDialogueBox(options)` è una piccola fabbrica che crea un
  riquadro indipendente, e l'apertura ne ha uno suo con pagine più lunghe (300 caratteri).
  Le pagine seguono la voce, o il tempo di lettura senza voce, e un tocco le gira. Su
  schermi quasi quadrati il ritratto va sopra il testo.
- **Scene dipinte e libreria comune** (`app/scenes.py`): quando il master cambia luogo con
  `cambia_scena`, oltre al titolo e all'ambiente disegnato dà alcune **etichette fisse**: il
  tipo di luogo in parole generiche ("taverna", "miniera"), il momento del giorno, il meteo,
  la stagione, e una breve descrizione del posto senza persone. Il codice cerca
  un'immagine in quest'ordine: le immagini proprie della campagna (`campagne/<id>/scene/`,
  col nome del titolo o del tipo di luogo: è lì che un evento come il pranzo di Natale tiene
  le sue), poi la **libreria comune** `campagne/_locanda/scene/`, condivisa da tutte le
  storie, con un indice JSON delle etichette. Il tipo di luogo deve coincidere, la
  stagione pure se entrambe la dicono. L'**ora** non moltiplica le immagini: al chiuso non
  conta, all'aperto le immagini nuove si dipingono di giorno e la TV le scurisce per il
  tramonto e la notte con un velo di colore in CSS (`data-tinta`), mentre una vera
  immagine notturna, se c'è, vince di notte. Momento, meteo e ambiente danno punti. Il
  master riceve nelle istruzioni il **catalogo dei luoghi già dipinti** (tipo di luogo e
  una riga di descrizione, i più usati prima) e sceglie lui di riusarne uno: il codice
  confronta parole esatte, quindi è il master a dover dire "cripta" e non "sotterraneo".
- **Inquadrature** (`app/shots.py`): l'immagine cambia anche dentro un luogo, alla frase
  giusta. Il master scrive su una riga a sé `[scena: navata-altare]`, come per la
  telecamera, e la TV passa a quell'immagine quando la voce ci arriva; con un luogo nuovo
  torna l'immagine del luogo. Una storia scritta può avere un `inquadrature.json`: un id e
  l'elenco delle inquadrature, ognuna con nome, quando arriva e una descrizione completa
  scritta conoscendo tutta l'avventura (dentro o fuori, cosa si vede, la luce). Il master
  vede nomi e momenti nelle istruzioni. Le immagini si dipingono in sottofondo, una alla
  volta e senza mostrarle, mentre il locandiere racconta e si scelgono i personaggi, e si
  salvano in `campagne/_locanda/inquadrature/<id della storia>/`: ogni copia della storia
  (una partita nuova, la demo ricominciata, le prove con i bot) le ritrova senza
  ripagarle. Un'inquadratura che il master inventa porta con sé cosa dipingere
  (`[scena: pozzo | Un pozzo coperto d'edera]`), e Gemini riceve anche il luogo e il
  paragrafo in cui cade; la pittura parte appena la riga arriva nel racconto in streaming,
  prima che la voce la raggiunga. Le inquadrature inventate hanno un tetto per serata
  (`LOCANDA_TETTO_INQUADRATURE`, dieci); se un'immagine non è pronta il racconto non
  aspetta mai: resta quella del luogo. Durante il turno del master un luogo nuovo si
  dipinge solo alla fine del turno, e solo se il turno non ha portato un'inquadratura:
  il master può chiamare `cambia_scena` prima e scrivere `[scena: ...]` dopo, e allora
  l'inquadratura è l'immagine del luogo nuovo, sulla TV e nel fumetto della serata. Lo
  stesso `inquadrature.json` può elencare anche i **momenti chiave** della storia
  (`"momenti"`, con nome, quando e descrizione): si preparano in sottofondo dopo le
  inquadrature, nella sottocartella `momenti/` della stessa raccolta, e il master li
  trova nelle istruzioni con l'invito a non dimenticarli. A parità vince
  l'immagine vista meno di recente, così le varianti dello stesso luogo si alternano.
  L'abbinamento è codice, quindi gratis. Un **titolo nuovo è un luogo nuovo**: anche con le
  stesse etichette (due corridoi di notte) la scena non tiene l'immagine di prima, ne prende
  un'altra dalla libreria o ne fa dipingere una, e intanto lascia quella vecchia; solo
  senza Gemini la vecchia resta. Se il gruppo cambia luogo mentre Google sta ancora
  dipingendo, il luogo nuovo si mette in coda e viene dipinto subito dopo. Se non c'è niente, l'immagine si chiede a Google
  Gemini in 16:9 (stessa chiave dei ritratti, modello a parte con `LOCANDA_MODELLO_SCENE`)
  **in sottofondo**: il gioco non aspetta, la TV tiene lo sfondo SVG disegnato e fa
  dissolvere l'immagine quando arriva. Se Google non risponde o il credito è finito, resta
  il disegno. Ogni immagine nuova entra nella libreria, quindi crearne una diventa sempre più
  raro. Dalle impostazioni della partita le scene dipinte si spengono, e un pulsante chiede
  un'altra variante del luogo. Durante il gioco con il riquadro di dialogo la scena non ha
  velo sopra, codice della stanza e pulsanti si fanno piccoli e trasparenti, e un tocco
  sull'immagine nasconde tutto per guardarla ("guarda la scena"). Il costo ha una voce sua nel conto ("scene", in `costi.md` e
  sulla TV a fine serata). Le immagini mostrano solo luoghi, mai personaggi: così la stessa
  taverna serve a ogni storia.
- **Fumetto della serata** (`app/evening_comic.py`, `app/static/fumetto.html`): durante il
  gioco la stanza tiene un piccolo **registro della serata** (`scene_log`), separato dal
  diario che viene accorciato e svuotato: una voce per ogni luogo nuovo, con l'immagine
  mostrata, la prima frase del master, le battute dei personaggi e qualche azione dei
  giocatori, e una voce per ogni momento chiave. Alla chiusura della sessione il registro
  diventa una pagina di vignette. Con Claude una chiamata breve al modello economico sceglie
  da quattro a dieci vignette, dà un titolo alla serata e scrive le didascalie; il codice
  controlla la risposta (solo vignette esistenti, solo battute dette davvero). Senza modello,
  o se la chiamata fallisce, la pagina la fa il codice gratis. Si salva in
  `campagne/<id>/fumetti/sessione-N.json` e si apre su `/fumetto/<campagna>/<sessione>`;
  la TV mostra un QR per i telefoni, che hanno anche un pulsante, e la pagina si salva come
  PDF dalla stampa del browser. Riusa le immagini che ci sono già (scene, momenti, ritratti),
  quindi non costa nessuna immagine nuova.
- **La scena sul telefono** (`app/static/phone_screen.js`): durante il gioco in cima alla
  scheda c'è una striscia con l'immagine del luogo (la stessa della TV, dipinta o disegnata)
  e il suo titolo; nel turno del telefono compare il cartellino "Tocca a voi!" e il telefono
  vibra una volta. Sotto, tre schede: Racconto, Scheda, Inventario. La pagina resta quella di
  prima: ogni parte dichiara a quali schede appartiene (`data-schede`), e una regola CSS
  nasconde le altre. Nella scheda Racconto, con il telefono in orizzontale, o toccando la
  striscia, si apre la **piccola TV**: la scena in 16:9 a tutto schermo con il riquadro di
  dialogo in basso, a pagine come sulla TV (un'altra istanza di `makeDialogueBox`). Dove il
  browser lo permette va anche a schermo intero e si blocca in orizzontale; sull'iPhone, che
  non lo permette, un avviso chiede di girare il telefono.
- **Mappa a quadretti** (`app/mappa.py` e `app/static/mappa.js`): griglie generate per
  ambiente, con stanze e corridoi, automi cellulari per le grotte, alberi e acqua sparsi
  all'aperto, e un sentiero garantito tra gruppo e nemici. Il movimento possibile si
  calcola con una visita della griglia che tiene conto del terreno difficile. Il telefono
  lo calcola per rispondere subito, il server lo ricalcola sempre prima di accettare la
  mossa. Claude non vede la mappa: riceve distanze, terreno e ripari a parole e muove i
  nemici indicando verso chi e di quanto. Le mappe dipinte da Gemini sono descritte sopra.

### Il laboratorio pixel

La pagina `/pixel` (`app/pixel_lab.py`) crea ritratti in pixel art per un videogioco in
Godot. Riusa la chiave di Gemini e la chiamata dei ritratti (`portraits.request_image`),
ma ha stile, regole e cartelle propri (`campagne/_pixel/`, fuori da Git) e non tocca le
partite. Un modello di immagini dipinge qualcosa che *somiglia* alla pixel art, quindi il
lavoro ha due passi:

- **generazione**: il personaggio su sfondo magenta pieno. L'originale grande si conserva
  sempre: rifare la riduzione a un'altra misura (64, 96, 128) non costa niente;
- **riduzione**: ogni pixel finale prende il colore più frequente nel suo quadrato
  dell'originale. Una media inventerebbe sfumature nuove, un punto solo potrebbe cadere
  sul confine tra due quadretti. I pixel sono opachi o trasparenti, senza vie di mezzo, e
  i punti del contorno sporcati dal magenta non votano.

La palette, al massimo 24 colori senza dithering, si calcola sull'originale del volto base.
Le altre espressioni si generano partendo da quell'immagine e usano la sua palette; ogni
versione ricorda da quale base viene. Pillow si carica solo qui: se manca, la Locanda parte
lo stesso.

### La fabbrica del viandante

La pagina `/viandante` (`app/viandante/`) prepara le immagini di un altro gioco, "Le avventure
del viandante": personaggi e nemici a figura intera, ambienti a strati. È un progetto a parte
che per ora abita qui: tutto ciò che prende dalla Locanda passa da un file solo (`bridge.py`), e
un test controlla che resti così.

- **Tutto nasce da un'immagine scelta.** Un modello di immagini non ricorda il personaggio da una
  richiesta all'altra. Si dipinge prima la figura a riposo, una persona dice "è lui", e ogni posa
  si chiede allegando quell'immagine. Gli strati di un ambiente nascono allo stesso modo dal
  quadro completo.
- **Una posa si ridisegna, non si ritocca** (`sheet.py`). Con l'immagine scelta allegata così
  com'è, il modello la ritoccava e la figura restava in piedi. Ora arriva come scheda del
  personaggio, in un formato diverso dalla risposta, e serve solo a dire chi è. Il gesto si
  descrive con ciò che tocca terra, dove vanno busto, testa, mani e oggetti, e quanto è alta la
  figura rispetto a quando è in piedi. Dalla pagina si può dettare un gesto proprio, che vale da
  lì in poi per quella posa.
- **Lo stile è un dato, non codice.** Parole più un'immagine modello, che viaggia con ogni
  richiesta. Cambiarlo crea uno stile nuovo, e ogni immagine ricorda con quale è stata fatta.
- **La trasparenza si ricava.** I modelli dipingono un colore pieno, non il vuoto: magenta, o
  verde se il soggetto è viola o rosa. Dove il pennello ha mescolato figura e sfondo (contorni,
  nebbia, bagliori) si calcola quanto c'è dell'uno e dell'altro, e lo sfondo si toglie anche dal
  colore. Solo Pillow, in un thread, per non fermare il server.
- **Misure decise dal gioco.** Le pose di una figura restano sulla stessa scala, con il punto dei
  piedi; gli strati sono 2134×1200 e combaciano. La qualità scende finché il file pesa poco.
- **Un archivio per programmi.** `catalogue.json` si riscrive a ogni modifica e si spiega da solo:
  che cosa mostra ogni immagine, etichette, stile, misure, file. È pensato per un agente che un
  giorno cercherà immagini da riusare. `/api/viandante/pacchetto` ne fa uno ZIP.
- **Niente si perde.** Gli originali restano intatti e le versioni si mettono da parte, non si
  cancellano: rifare il ritaglio non costa niente, rifare l'immagine sì.
- **Limite di spesa mensile**, con l'accantonamento preventivo già usato nella Bottega.
- **Si inventa rispondendo a domande** (`questions.py`). Una domanda alla volta con una proposta già
  scritta: si accetta, se ne chiede un'altra o si risponde a parole proprie. Le domande pronte
  (`static/questions.json`) compaiono subito; intanto il modello economico di Claude ne prepara
  altre coerenti con le risposte, e alla fine compone la descrizione. Senza Claude restano le
  domande pronte e la descrizione è l'unione delle risposte.
- **Al massimo tre azioni in vista.** La pagina mostra solo quelle che hanno senso per l'immagine
  sullo schermo; il resto sta sotto "Altro". Una posa rifatta entra in uso da sola, perché tornare
  alla precedente costa un tocco; l'immagine di partenza la sceglie sempre una persona.

### La Bottega dei Volti

La pagina `/bottega` (`app/face_shop.py`) fa ritratti nello stile della Locanda per chi non
sta giocando: un ospite parte da una foto, da un disegno o da zero, risponde a tre domande
toccando una scelta, e il ritratto finisce sul suo muro.

- **Claude suggerisce, il programma garantisce.** La prima domanda viene da una lista, subito.
  Le scelte delle altre due e la descrizione per Gemini le scrive il modello economico, in
  JSON con schema. Se manca, tarda più di dodici secondi o rifiuta, subentrano liste pronte.
- **Varietà estratta a sorte.** Colori, particolari, età e aspetto li sorteggia il codice:
  un modello lasciato solo tende a ripetere gli stessi personaggi.
- **Un limite per tutti.** Il costo di ogni ritratto si mette da parte prima di chiamare
  Google e torna indietro solo se non è stato disegnato niente. Così dieci telefoni insieme
  non superano il limite. La stima ha un margine del 20% e conta un dollaro come un euro.
- **Lavoro in sottofondo.** La richiesta risponde subito e il telefono guarda il muro: se lo
  schermo si spegne, il ritratto non si perde.
- **Un codice, una porta.** L'indirizzo contiene un codice casuale di 64 bit che apre quella
  sessione e nient'altro; creare e chiudere sessioni resta dietro la parola d'ordine.
- **Foto mai su disco**: rimpicciolite nel browser, restano in memoria fino al ritratto.
- **Un nome, un muro** (`app/face_people.py`). Niente account: il server dà a ogni dispositivo
  un codice casuale in un cookie `HttpOnly`, e dietro il codice tiene le persone che hanno detto
  il loro nome lì. Un telefono ne ha una, il tablet di tutti ne ha molte e una è quella attuale.
  Il ritratto porta l'identificativo della persona, non il nome: il nome si cambia e il muro
  resta. Ognuno riceve solo i suoi ritratti, chi gestisce la bottega vede quelli della sessione.
- **Limite noto:** lo stesso nome su due dispositivi sono due persone, e cancellando i cookie si
  perde il collegamento con il muro (i ritratti restano sul server).
- **Bozze.** Ogni ritratto è in galleria o tra le bozze (`draft`), e si sposta quando si vuole.
  Rifacendo un personaggio, il server ricorda quale versione sostituisce (`replaces`) e la mette
  tra le bozze solo quando la nuova è pronta: se il disegno fallisce, la vecchia resta al suo posto.
- **Uno stile suo** (`static/galleria.css`): una galleria d'arte, indipendente dal tema della
  Locanda. Il foglio ridefinisce le stesse variabili CSS su `body.galleria` e vale solo dove quella
  classe c'è. I ritratti sono quadri affiancati che si scorrono con il dito (`scroll-snap`, senza
  librerie). I caratteri, con licenza OFL, stanno in `static/caratteri/` e non vengono da Google.
- **Icona per la schermata Home** (`apple-touch-icon`). Su iOS dalla 17.2 l'app salvata nella
  Home riceve una copia dei cookie, e nient'altro: è per questo che ritrova la galleria.
- **La cartolina si disegna nel browser** (`static/bottega-cartolina.js`): un canvas legge colori
  e caratteri dalla cartolina sulla pagina e ne fa un JPEG largo 1200 punti. L'immagine si prepara
  prima del tocco, perché il foglio di condivisione si apre solo subito dopo un gesto.

### Le botteghe personali

Una bottega personale (`app/personal_shop.py`, pagina `/di/NOME`) appartiene a una persona sola,
che può cambiarne l'aspetto e a cui la bottega impara i gusti. Si creano da `/personali`.

- **Un file SQLite per bottega.** Scelte, ritratti, giudizi, gusti e spese stanno in tabelle:
  si interrogano con SQL e si spostano copiando una cartella. I dati restano fuori da Git.
- **Si ricorda il contesto, non solo la risposta.** Di ogni domanda si salvano anche le proposte
  scartate: una scelta dice qualcosa solo rispetto alle alternative.
- **Il gusto è testo leggibile.** Ogni tre giudizi il modello economico rilegge gli ultimi
  ritratti e riscrive da capo poche frasi. La persona le corregge; quelle smentite tornano al
  modello come vietate, e il programma scarta comunque le copie identiche.
- **Una proposta fuori dai gusti.** Una scelta su tre va apposta altrove, e lo stile lasciato
  alla bottega ogni tanto è a sorpresa: senza, il sistema confermerebbe solo sé stesso.
- **Consenso e cancellazione.** Niente si registra prima della pagina di benvenuto. "Dimentica
  tutto" cancella anche i byte dal file (`secure_delete`), e un lavoro partito prima della
  cancellazione non può riscrivere ciò che è stato tolto.
- **Eliminazione con conferma scritta.** Il nome si riscrive a mano e lo controlla il server. La
  cartella si sposta in un passo solo e poi si cancella: se un file è in uso non si perde niente,
  e un ritratto ancora in lavorazione non la ricrea.
- **Bottega o atelier.** Lo stesso posto può essere un atelier di moda: cambiano parole, aspetto
  di partenza e idee (capi, tessuti, sartoria). Cambiando tipo a una bottega già aperta si
  tocca solo ciò che la persona non ha personalizzato.
- **Limite mensile**, con lo stesso accantonamento preventivo della Bottega dei Volti.

### Le botteghe senza la Locanda

Le due botteghe hanno un secondo punto di ingresso, `app/shops.py`: un server senza campagne,
stanze e WebSocket, pensato per restare online mentre la Locanda gira sul computer di casa.

- **Un codice solo, due server.** Le rotte sono router FastAPI (`face_routes.py`,
  `personal_routes.py`) che ricevono dall'esterno ciò che serve loro; parola d'ordine e file
  statici stanno in `web.py`. Una correzione arriva a entrambi.
- **Chiuso per impostazione.** Senza parola d'ordine il server non parte: in casa la Locanda
  aperta è una scelta, su internet esporrebbe le chiavi a pagamento.
- **Un processo solo per cartella dei dati.** Le scritture sono ordinate dentro un singolo
  ciclo di eventi: due server sugli stessi file potrebbero sovrascriversi.

### Le botteghe online, senza computer

`online/` è la versione che non dipende da nessun computer: programma su Cloudflare Workers,
dati e immagini su Supabase. Pagine e indirizzi sono gli stessi, l'archivio è diverso.

- **Parole e regole in comune, archivi separati.** Domande, stili e richieste ai modelli stanno
  in moduli senza file né rete (`face_ideas.py`, `personal_ideas.py`, `portrait_words.py`);
  `online/prepare.py` li copia, con le pagine, prima di pubblicare. Le rotte invece sono
  riscritte: una legge un disco, l'altra fa richieste web.
- **I ritratti li disegna una funzione dentro Supabase** (`online/functions/draw`). Dopo la
  risposta un Worker ha 30 secondi, Google può impiegare un minuto. Il Worker decide, la
  funzione aspetta, salva l'immagine e chiude il ritratto. Un ritratto rimasto a metà viene
  dichiarato perso dopo quattro minuti.
- **Ciò che deve accadere in un passo solo è una funzione SQL.** Su Cloudflare non c'è un unico
  processo che mette in fila le scritture: limite di spesa, coda e tentativi di parola
  segreta si controllano nel database, su una riga bloccata.
- **Una chiave che apre solo le botteghe.** Worker e funzione usano il ruolo `botteghe_app`,
  limitato allo schema `botteghe` e al suo contenitore di immagini. La chiave completa del
  progetto non viene mai usata, così un difetto qui non raggiunge altri programmi.
- **La gestione è dietro Cloudflare Access**, e il Worker ricontrolla la firma del gettone. Senza
  configurazione resta chiusa. Ospiti e proprietari entrano con codice e parola segreta.
- **Le immagini passano senza essere lette.** La rotta decide chi può vedere un file e ne scrive il
  nome in un'intestazione; il file va da Supabase al browser come flusso. Il piano gratuito
  concede 10 millisecondi di calcolo a richiesta.
- **Prove con un Supabase vero, in locale** (`tests/test_online.py`): database, API, archivio e
  funzioni girano in Docker; Google, Claude e Access sono finti.
- **La copia di sicurezza sta sul PC** (`online/tools/backup.py`): il piano gratuito di Supabase non
  ne fa, e il repository è pubblico, quindi niente copie su GitHub. Un file JSON al giorno, gli ultimi
  30, e ogni ritratto scaricato una volta sola. Un ritratto cancellato sparisce anche da qui, quando
  nessuna copia lo nomina più. Il ripristino scrive solo in un archivio vuoto.
- **Il trasloco legge e basta** (`online/tools/move_in.py`): la bottega sul PC resta com'era. Alla fine
  conta le righe arrivate; se qualcosa va storto toglie il posto online e si riprova. La parola segreta
  va scritta di nuovo, perché i due archivi la conservano in forme diverse.

## La voce

Il racconto può essere letto ad alta voce in quattro modi, scelti per campagna: senza
voce, con la sintesi vocale del browser (gratis), con Google Text-to-Speech (Chirp 3 HD,
a consumo, con una soglia gratuita mensile ampia) o con la voce di Gemini (a consumo,
recitata).

- Il narratore (`static/narratore.js`) legge una coda di pezzi fatti di frasi intere.
  Un racconto completo e un racconto ancora in arrivo passano dalla stessa coda: quando
  la voce arriva in fondo a quello che c'è, aspetta il resto, e avvisa di aver finito
  solo dopo l'ultimo pezzo di un racconto completo.
- La voce del browser legge una frase alla volta, per evitare le interruzioni sulle
  letture lunghe, e il testo sulla TV scorre seguendo le parole pronunciate.
- Per la voce Google la TV chiede l'audio al server della Locanda, mai a Google
  direttamente: la chiave resta sul server. Il server accetta solo pezzi che stanno
  davvero dentro un racconto recente del master in quella stanza, dentro quello che sta
  scrivendo o dentro la storia iniziale. Il primo pezzo è una frase sola, per partire
  subito; i successivi sono più lunghi, e la TV scarica il prossimo mentre suona il
  precedente.
- Mentre il master pensa, Pieraldo sfoglia il suo libro accanto alla scritta; mentre
  aspetta i giocatori lo sfoglia più lentamente.
- I browser permettono il suono solo dopo un gesto della persona. La TV prepara un unico
  lettore audio al primo tocco e lo riusa per tutta la serata; se il suono viene bloccato,
  mostra un avviso invece di restare muta.
- Lo scorrimento automatico si ferma appena qualcuno scorre a mano. Quando le righe sotto
  il racconto cambiano altezza, l'ultimo racconto viene inquadrato di nuovo, perché la sua
  fine non resti nascosta.
- Il narratore avvisa una sola volta quando un racconto è finito, comunque sia andata
  (letto fino in fondo, sostituito, voce spenta o bloccata). La TV lo inoltra al server,
  che regola su questo il momento dei dadi.

Se il servizio esterno non risponde, la TV passa da sola alla voce del browser.

### La voce di Gemini: un narratore e un cast

Chirp 3 HD legge bene ma senza recitare. I modelli vocali di Gemini (`app/gemini_voice.py`,
di base `gemini-3.8-flash-tts`, stessa `GEMINI_API_KEY` di ritratti e ascolto) ricevono,
accanto al testo, un'indicazione su *come* dirlo (lo stile, nel campo `speechMetadata`
della richiesta: scritto dentro il testo verrebbe letto ad alta voce).

- **Chi parla lo decide il server.** Un paragrafo nella forma del fumetto,
  `Nome: «battuta»`, è una battuta di quel personaggio e si legge senza il nome davanti; il
  resto è del narratore. Se il pezzo comincia a metà di una battuta lunga, il server
  ritrova il paragrafo intero nel racconto del master.
- **Poche richieste.** Sul primo livello a pagamento Google concede a ogni modello vocale
  solo 100 richieste al giorno (si azzerano alle 9 italiane), indipendentemente dal
  credito: con una richiesta per paragrafo bastavano due partite. Per questo la TV chiede
  ogni racconto in due pezzi: il primo paragrafo da solo, così la voce parte subito, e,
  appena il master ha finito di scrivere, tutto il resto in una richiesta, scaricato mentre
  il primo paragrafo viene letto (oltre 4000 caratteri si apre un pezzo in più). Sul server
  il resto diventa un dialogo: Gemini legge fino a due voci per richiesta, quindi il
  narratore e un personaggio stanno insieme; una terza voce apre un'altra richiesta, le
  richieste partono insieme e l'audio viene unito in un solo WAV. Un racconto tipico costa
  così due richieste invece di sei o sette. L'intestazione `X-Segni` dice dove finisce ogni
  parte dell'audio (in caratteri e secondi), e la TV accende le parole seguendo quei punti.
- **Ripiego tra modelli.** Quando un modello risponde 429, il server lo mette da parte
  (fino alle 9 del mattino se sono finite le richieste del giorno, per un minuto se è il
  limite al minuto) e prova il successivo della catena: `LOCANDA_MODELLO_VOCE`, poi
  `LOCANDA_MODELLI_VOCE_RISERVA` (di base tutti e cinque i modelli vocali: 3.8 Flash, 3.8
  Flash-Lite, 2.5 Flash, poi i più cari 3.1 Flash preview e 2.5 Pro), ognuno con le sue 100
  richieste, circa 500 al giorno in tutto. Anche un modello che rifiuta la richiesta passa la mano. Finiti
  tutti, legge la voce di Google (una sola voce per tutti); senza nemmeno quella, la TV usa
  la voce del browser.
- **Due formati di richiesta.** Solo i modelli dalla 3.8 in poi accettano lo stile nel campo
  `speechMetadata` e un `part` per ogni battuta con il nome di chi parla. I modelli più
  vecchi (3.1 preview, 2.5) non conoscono quel campo e rifiutano la richiesta: per loro lo
  stile va scritto prima del testo e il dialogo come righe `Voce: parole`.
- **Il narratore** ha sempre la stessa voce (Fenrir, `LOCANDA_VOCE_MASTER`) e uno stile da
  locandiere che racconta davanti al fuoco.
- **I personaggi** ricevono una voce da un catalogo di dieci (cinque maschili, cinque
  femminili) la prima volta che parlano, e la tengono per tutta la campagna
  (`npc_voices` nel salvataggio). La scelta guarda prima le parole del nome (una strega,
  una guardia, uno spettro), poi il genere stimato dal nome, poi la voce meno usata, così
  i primi personaggi di una serata suonano tutti diversi. Dalle impostazioni si cambia a
  mano.
- **Formato.** Gemini restituisce WAV (24 kHz, 16 bit, mono); i modelli più vecchi PCM
  grezzo, a cui il server aggiunge l'intestazione WAV.
- **Costo.** Google conta 25 token audio al secondo: con il prezzo di dicembre 2026 circa
  1,3 centesimi di dollaro al minuto di voce, il doppio dal 2027. Il costo va nella sua
  colonna di `costi.md` e nel conto di fine serata.

## Le impostazioni della partita

Le impostazioni stanno in un pop-up diviso in tre schede, così nessuna lista è lunga:
**Partita** (master, difficoltà, dadi, tempo per rispondere), **Racconto e voce** (vista,
stile del racconto, voce, cast delle voci Gemini) e **Immagini** (scene dipinte, ritratti). Ogni scheda ha la
stessa altezza e scorre al suo interno, quindi il pop-up non salta cambiando scheda; si
riapre sull'ultima scheda usata. Il pop-up sta fuori dalla sala d'attesa: prima di
cominciare si apre dal pulsante sotto il QR, durante la partita dall'ingranaggio
nell'angolo. A partita iniziata master e difficoltà restano visibili ma bloccati.

## Il microfono sul telefono

Accanto a "Invia" c'è il pulsante **Parla**: si tocca, si dice l'azione, si tocca "Ho
finito". Le parole compaiono nella casella dell'azione e non partono da sole: chi gioca
(o il genitore, per i più piccoli) le legge, le corregge se serve e preme Invia. È la
stessa strada dell'azione scritta, quindi turni, squadre e tempo massimo valgono uguali.

- **Due modi di ascoltare**, scelti da soli (`static/microphone.js`). Di solito ascolta
  il browser del telefono con il suo riconoscimento vocale (Chrome su Android, Safari su
  iPhone): gratis, e le parole appaiono mentre si parla. Dove il browser non sa farlo
  (Firefox, i browser dentro le app che leggono i QR, un iPhone con Siri spenta, che
  risponde `service-not-allowed`), il telefono registra fino a trenta secondi di audio e
  lo manda al server, che lo fa trascrivere a Gemini (`app/listening.py`) con la stessa
  chiave dei ritratti. Con `LOCANDA_ASCOLTO=google` nel `.env` si usa Gemini per tutti,
  per esempio se capisce meglio le voci dei bambini.
- **Serve un indirizzo sicuro.** Il browser concede il microfono solo alle pagine https
  (o a `localhost`). Il tunnel è https; l'indirizzo di casa `http://192.168...` no: lì il
  pulsante spiega di usare il microfono della tastiera.
- **Il server accetta poco.** Solo tipi audio che Google legge (WebM, MP4/M4A, OGG,
  WAV...), al massimo due megabyte, e solo per una stanza aperta. La risposta è il testo
  e basta: il server non lo inoltra al master, lo fa il telefono con Invia.
- Una trascrizione costa una frazione di centesimo (Google conta 32 token al secondo di
  audio) e finisce nel conto della serata in una riga sua.

## Sicurezza

La Locanda nasce per la rete di casa, ma è pensata per poter uscire su internet.

- **Parola d'ordine** (`app/accesso.py`): se è impostata, un middleware la richiede per
  ogni pagina e ogni API. Dopo l'accesso il browser conserva un cookie con un gettone
  ricavato dalla parola con HMAC, non la parola stessa, con le opzioni `httponly`,
  `samesite` e, online, `secure`. Cambiare la parola chiude fuori tutti. Il canale
  WebSocket, che non passa dal middleware, controlla il cookie da solo all'apertura.
- **Difese contro i tentativi**: un'attesa a ogni parola sbagliata, confronto a tempo
  costante e ritorno dopo l'accesso solo verso pagine dello stesso sito.
- **Il QR apre la porta**: contiene il gettone, così i telefoni al tavolo entrano senza
  scrivere niente.
- **La bottega ha una porta sua**: il QR della Bottega dei Volti contiene il codice di una
  sessione, non il gettone, e apre solo quella.
- **Le botteghe personali hanno una chiave a testa**: parola segreta conservata con scrypt,
  cookie casuale che scade cambiando la parola, blocco dopo dieci errori. Dall'indirizzo
  internet di una bottega un middleware ASGI lascia passare solo quella bottega, WebSocket compresi.
- **Chiavi solo sul server**: le chiavi di Anthropic e di Google stanno nel file `.env`,
  escluso da Git, e non arrivano mai al browser.
- **Il server non si fida del client**: controlla le mosse sulla mappa, le dimensioni dei
  file caricati, i nomi delle campagne e dei file richiesti (contro l'uscita dalla
  cartella con `..`), e le azioni di chi non è di turno.
- **Testo sempre come testo**: i contenuti scritti da persone o dal modello si inseriscono
  nelle pagine come testo, mai come HTML.

## Distribuzione

Oggi il server è un portatile di casa. Per giocare a distanza, un tunnel Cloudflare lo
rende raggiungibile da internet in https, e la parola d'ordine tiene fuori chi non è al
tavolo.

Il tunnel ha due forme. Quella **provvisoria** non chiede account né configurazione, ma
dà un indirizzo `trycloudflare.com` nuovo a ogni avvio. Quella **fissa** è un tunnel con
nome, legato a un dominio registrato su Cloudflare: la Locanda vive su un sottodominio
(`locanda.<dominio>`), così lo stesso dominio può ospitare altre applicazioni su altri
sottodomini. Il tunnel è gestito dal pannello di Cloudflare: la rotta dal sottodominio a
`http://localhost:8000` sta lì, e sul portatile basta il token, nel `.env` come le altre
chiavi. Il lanciatore lo passa a `cloudflared` in una variabile d'ambiente
(`TUNNEL_TOKEN`) e non sulla riga di comando, dove sarebbe visibile nell'elenco dei
processi; poi aspetta nel registro la riga che conferma la connessione, perché a tunnel
spento l'indirizzo risponde comunque, con la pagina d'errore di Cloudflare. Il tunnel non
è installato come servizio di Windows: si accende e si spegne con la Locanda.

L'app non ha bisogno di sapere quale indirizzo usa: i codici QR si costruiscono
dall'indirizzo con cui la TV ha aperto la pagina (con `--proxy-headers`, uvicorn si fida
dello schema https riportato dal tunnel). Se la TV apre l'indirizzo fisso, anche i
telefoni arrivano lì, in https, e il microfono funziona.

Il risultato non ha costi fissi oltre al dominio, circa undici dollari l'anno per un
`.com` al prezzo di costo: si pagano a consumo solo il master Claude e i servizi di
Google.

## Test

I test automatici (`tests/`, con pytest) coprono stanze, campagne, master, schermo del
master umano, mappa e rete. Le chiamate a Claude e a Google sono sostituite da versioni
finte, così i test non costano niente e sono ripetibili. Alcuni test controllano la
coerenza tra Python e JavaScript, per esempio che ogni ambiente previsto dal server sia
davvero disegnato nel browser, e che ogni mappa generata permetta di raggiungere i
nemici.

Un client finto verifica la logica del programma, non che l'API vera accetti la
richiesta: per questo le chiamate reali si provano anche a mano, e i parametri si
verificano sulla documentazione aggiornata.

## Costi misurati

Il conto di ogni stanza tiene separati i servizi: `dollari` è solo il master Claude;
`dollari_ritratti` e `ritratti` sono le immagini di Gemini; `dollari_ascolto` e `ascolti`
le azioni trascritte da Gemini; `caratteri_voce` quanto ha letto la voce di Google. A fine
serata la TV li mostra in righe distinte e `costi.md` ha una colonna per ciascuno, più il
totale. Le righe scritte prima di questa divisione hanno solo il totale, che poteva
includere i ritratti.

Una demo di mezz'ora con il master pieno è costata circa trenta centesimi di dollaro, in
ventidue chiamate. La maggior parte dei token in ingresso viene letta dalla cache, che
costa un ventesimo del prezzo normale; il costo principale è il testo scritto dal
modello, ragionamento compreso. Una serata di due o tre ore si stima tra uno e due
dollari, e il master economico la riduce a pochi centesimi.

## Struttura del codice

```
app/
  main.py          server FastAPI: pagine, API e canale WebSocket
  shops.py         server FastAPI con solo le botteghe, da tenere online senza la Locanda
  web.py           la parte comune ai due server: parola d'ordine, file statici, immagini, QR
  stanze.py        stanze, stato di gioco, turni e invio dei messaggi agli schermi
  master.py        il master Claude: istruzioni, strumenti, ciclo agentico, costi
  story_stream.py  il racconto in diretta: le frasi complete vanno alla TV mentre il master scrive
  preparazione.py  la storia preparata per il master umano
  creazione.py     creazione dei personaggi
  su_misura.py     avventure su misura, importate e campagne già in corso
  campagne.py      cartelle delle campagne, salvataggi e riassunti
  mappa.py         generazione delle mappe e movimento sulla griglia
  battle_maps.py   mappe dipinte da Gemini e loro libreria
  ranges.py        gittate del manuale 2024 e carte della pagina di battaglia
  portraits.py     i ritratti dei personaggi: cartella della campagna e creazione con Gemini
  pixel_lab.py     il laboratorio pixel: ritratti in pixel art per un videogioco, separato dal gioco
  viandante/       la fabbrica di immagini delle avventure del viandante, un modulo a parte
  face_shop.py     la Bottega dei Volti: ritratti per gli ospiti, con sessioni e limite di spesa
  face_people.py   chi usa la Bottega dei Volti: persone, dispositivi e nomi
  face_routes.py   le pagine e le API della Bottega dei Volti
  personal_shop.py la bottega personale: archivio, gusti, aspetto, ritratti
  personal_routes.py  le sue pagine e API, e il filtro sul suo indirizzo internet
  face_ideas.py, personal_ideas.py, portrait_words.py  domande, stili e testi delle botteghe, in comune con online/
  listening.py     l'azione detta al microfono, trascritta da Gemini quando il browser non sa farlo
  prologue.py      la storia raccontata prima dei personaggi
  innkeeper.py     Pieraldo, il locandiere che fa da master: nome e identità
  travellers.py    i viandanti che tornano da un'altra avventura
  teams.py         il gioco a squadre: formazione, capogruppo, istruzioni per il master
  bots.py          i giocatori bot per provare un'avventura, e il conto della prova
  seasons.py       i temi stagionali (Natale a dicembre)
  events.py        gli eventi speciali: pagina propria e impostazioni pronte
  gemini_voice.py  la voce di Gemini: narratore, cast dei personaggi, costo
  rulebook.py      il manuale: ricerca nelle schede delle regole
  growth.py        esperienza, livelli, slot, riposi, tesori
  srd/             le schede del System Reference Document 5.2.1 (CC-BY-4.0)
  dadi.py          tiro dei dadi
  voce.py          voce Google Text-to-Speech
  accesso.py       parola d'ordine
  rete.py          indirizzo del server nella rete di casa, per il QR
  static/          pagine (home, TV, telefono, master, accesso), stile e script
esempi/
  ambientazioni/   il catalogo delle ambientazioni pronte
  demo/            l'avventura dimostrativa
  eventi/          un evento di esempio
  pieraldo/        i due ritratti di base di Pieraldo, locandiere e master
tools/             lo script che divide il manuale in schede (serve pdfplumber)
lanciatori/        i file .bat e PowerShell che avviano tutto, e l'icona
tests/             test automatici
```
