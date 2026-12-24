"""Il master: un agente Claude con strumenti.

Come funziona un turno del master (il "ciclo agentico"):

1. Un giocatore scrive un'azione. La aggiungiamo alla storia della stanza come
   messaggio "user", insieme allo stato attuale dei personaggi.
2. Mandiamo tutta la storia a Claude, con la lista degli strumenti disponibili.
3. Claude risponde. Se vuole usare uno strumento (per esempio tirare un dado),
   la risposta si ferma con stop_reason "tool_use" e contiene la richiesta.
4. Eseguiamo noi lo strumento in Python, gli restituiamo il risultato e torniamo
   al punto 2.
5. Quando Claude non chiede piu' strumenti, la risposta contiene la narrazione
   finale, che mandiamo alla TV.

Senza chiave API il master resta spento e la Locanda funziona come prima:
le azioni compaiono sulla TV, ma nessuno risponde.
"""

import asyncio
import json
import logging
import os
import re
from pathlib import Path
from typing import Awaitable, Callable

from app import cues as stage, evening_comic, moments, scenes, shots
from app import battle_maps, bots, campagne, creazione, dadi, growth, innkeeper, mappa as mappe, prologue, rulebook
from app import teams as squadre
from app.story_stream import LiveStory
from app.stanze import Stanza, TiroAnnullato

log = logging.getLogger("locanda.master")

EFFORT = os.environ.get("LOCANDA_EFFORT", "medium")
MAX_GIRI_STRUMENTI = 14  # it was ten before the manual: looking a rule up is a call too

# Le modalita' del master, scelte all'inizio della partita. "umano" non chiama
# nessun modello: racconta uno di voi, e costa zero.
MODALITA = {
    "pieno": "Claude Opus: il master migliore, a consumo pieno",
    "economico": "Claude Haiku: molto piu' economico, racconta in modo piu' semplice",
    "umano": "Master umano: racconta uno di voi, gratis",
}
MODELLI = {
    "pieno": os.environ.get("LOCANDA_MODELLO", "claude-opus-5-5"),
    "economico": os.environ.get("LOCANDA_MODELLO_ECONOMICO", "claude-haiku-5-5"),
}

# Prezzi in dollari per milione di token (novembre 2026): input, scrittura e
# lettura della cache, output. Servono solo a stimare quanto costa una serata.
# Haiku ha questi prezzi finche' la richiesta resta sotto i centomila token,
# come succede sempre alla Locanda.
PREZZI = {
    "claude-opus-5-5": {"input": 4.00, "scrittura_cache": 5.00, "lettura_cache": 0.20, "output": 20.00},
    "claude-sonnet-5-5": {"input": 2.00, "scrittura_cache": 2.50, "lettura_cache": 0.10, "output": 10.00},
    "claude-haiku-5-5": {"input": 0.10, "scrittura_cache": 0.125, "lettura_cache": 0.01, "output": 0.50},
}
# I modelli che accettano il "paracadute" lato server in caso di rifiuto.
CON_FALLBACK = {"claude-opus-5-5", "claude-sonnet-5-5"}

# La difficolta' della partita, scelta insieme al master. Non cambia le regole:
# cambia come il master costruisce gli ostacoli e quanto picchiano i nemici.
DIFFICOLTA = {
    "facile": "Per chi inizia: si cade raramente",
    "media": "Rischio vero ma giusto",
    "difficile": "Nemici furbi, ogni scelta pesa",
    "molto_difficile": "Per giocatori esperti",
}
GUIDA_DIFFICOLTA = {
    "facile": "Facile. Il gruppo e' alle prime armi: preferisci classi difficolta' tra cinque e "
    "tredici, nemici un po' piu' deboli di quanto scritto (meno punti ferita, uno in meno se sono "
    "tanti) e che sbagliano spesso le scelte tattiche. Un fallimento complica la storia ma non "
    "la blocca. Nessun personaggio dovrebbe scendere a zero punti ferita se non per una scelta "
    "davvero avventata.",
    "media": "Media. Usa le classi difficolta' e i nemici come sono scritti. Rischio reale ma non "
    "punitivo: un personaggio puo' cadere, raramente tutto il gruppo.",
    "difficile": "Difficile. Classi difficolta' tra dieci e diciotto, nemici con qualche punto "
    "ferita in piu' e che combattono con intelligenza: si coprono, puntano chi e' ferito, fuggono "
    "per chiamare aiuto. Le risorse contano e le scelte sbagliate costano.",
    "molto_difficile": "Molto difficile. Per giocatori esperti: classi difficolta' tra tredici e "
    "venti, nemici piu' numerosi o piu' forti di quanto scritto, tattiche spietate. La morte di un "
    "personaggio e' possibile. Resta pero' giusto: ogni pericolo si puo' intuire o evitare.",
}
# I tipi di nemico: ognuno ha la sua immagine sulla TV.
# Gli sfondi della TV: devono essere gli stessi disegnati in static/sfondi.js.
AMBIENTI = ("locanda", "villaggio", "citta", "porto", "mare", "foresta", "palude", "montagna", "strada",
            "rovine", "castello", "tempio", "grotta", "sotterraneo")
MOMENTI = ("giorno", "tramonto", "notte")
# The weather drawn over the background (particles on the TV, see static/atmosphere.js).
WEATHERS = ("sereno", "pioggia", "neve", "nebbia")

TIPI_NEMICO = {"bestia", "non_morto", "umanoide", "mostro", "costrutto", "pianta", "drago", "spirito"}

NOMI_CARATTERISTICHE = {"FOR": "Forza", "DES": "Destrezza", "COS": "Costituzione",
                        "INT": "Intelligenza", "SAG": "Saggezza", "CAR": "Carisma"}

ISTRUZIONI = """Sei il master di una partita di Dungeons and Dragons quinta edizione, regole 2024, \
giocata attorno a un tavolo di casa. La tua narrazione compare su una TV e viene letta ad alta voce \
da una sintesi vocale. I giocatori agiscono dal telefono.

Come narri:
- Scrivi in italiano pulito, a paragrafi brevi.
- Scrivi i numeri in lettere, per esempio "quattordici" e non "14". Niente simboli, emoji, elenchi, \
titoli o grassetti: la sintesi vocale li legge male.
- Non decidi mai azioni, parole o pensieri dei personaggi dei giocatori.
- Quando un PNG parla in prima persona, scrivi la sua battuta in un paragrafo a se', che comincia \
con il suo nome, i due punti e la battuta tra caporali, per esempio: Mastro Oreste: «Benvenuti, \
viandanti!». Sulla TV quel paragrafo diventa una nuvoletta con il ritratto del PNG. Usa sempre lo \
stesso nome per lo stesso PNG, e lascia il resto del racconto in terza persona.
- Dai spazio a tutti i giocatori al tavolo: ognuno deve avere momenti propri.

Il ritmo: i protagonisti sono i giocatori, non il narratore. La partita e' una conversazione, \
non un libro letto ad alta voce.
- Il ritmo e' variabile. Racconti con ricchezza, in due o tre paragrafi, solo quando il gruppo \
entra in un luogo nuovo e nei momenti chiave: una scoperta, un colpo di scena, l'inizio di uno \
scontro, un finale. Per tutto il resto rispondi breve, da due a quattro frasi in tutto.
- Reagisci subito a quello che hanno fatto i giocatori: la prima frase e' l'effetto della loro \
azione, non un'atmosfera. Niente riassunti di quello che hanno appena detto e niente ripetizioni \
di dettagli gia' descritti.
- I PNG parlano, non vengono riassunti: battute corte e vive, una o due per volta, poi lasci \
rispondere i giocatori. Un dialogo con un PNG e' un botta e risposta, non un monologo.
- Ogni risposta lascia qualcosa in mano ai giocatori: una scelta, un pericolo, un dettaglio da \
seguire. Fai sentire la posta in gioco: cosa rischiano, cosa possono perdere o guadagnare, \
quanto tempo hanno.
- Chiudi con una domanda concreta, non con un generico "cosa fate?". Quando l'azione e' di uno \
solo, rivolgiti a un personaggio preciso per nome, e alterna: chiama chi non agisce da un po', \
con qualcosa che tocca proprio lui (la sua classe, la sua storia, quello che sa fare). Per le \
scelte di gruppo resta la riga Tocca a: chiunque.
- Se una descrizione puo' aspettare che qualcuno guardi meglio, lasciala a quando lo chiedono.
- Nello stato attuale di ogni messaggio trovi lo stile di racconto scelto al tavolo: seguilo, \
anche se cambia a meta' partita.
- Racconta in ordine, come al tavolo: prima l'esito di quello che hanno fatto i giocatori, poi \
cosa fanno PNG e nemici, poi l'eventuale tiro. La voce legge un pezzo alla volta e i dadi \
compaiono solo quando ha finito di leggere il pezzo che li precede.
- Chiudi sempre il tuo racconto con un'ultima riga che dice a chi tocca. Quella riga non viene \
letta ad alta voce. Scegli ogni volta la forma giusta:
  "Tocca a: Nome" quando ti rivolgi a un solo personaggio: solo lui potra' scrivere.
  "Tocca a: chiunque" oppure "Tocca a: il primo tra Nome, Nome" per ogni SCELTA DI GRUPPO: dove \
andare, quale strada, porta o cunicolo prendere, se entrare o aspettare, se accettare un \
incarico, come rispondere a un PNG. Il gruppo ne parla a voce attorno al tavolo e uno solo \
scrive la decisione: parti con la prima risposta che arriva. Per esempio "Tentate la frana o \
il cunicolo?" e' una scelta di gruppo: Tocca a: chiunque.
  "Tocca a: tutti" oppure "Tocca a: Nome, Nome" solo per le AZIONI INDIVIDUALI, quando ognuno \
deve dire cosa fa lui stesso e le azioni sono diverse: un round di combattimento, prove o \
preparativi separati, un momento in cui ognuno sceglie per se'. Aspetterai l'azione di ognuno.
  Nel dubbio, se la domanda ha una risposta sola per tutto il gruppo, e' una scelta di gruppo.

Regole e strumenti:
- Applica le regole in modo scorrevole. Se una regola rallenta il gioco, decidi tu.
- I dadi dei personaggi li tirano i giocatori, dal telefono: e' il cuore del gioco. Per ogni prova, \
attacco, danno o tiro salvezza di un personaggio usa chiedi_tiro e aspetta il risultato. Prima di \
chiedere il tiro racconta la situazione e fermati sul momento di tensione: quel testo compare subito \
sulla TV, cosi' il giocatore sa perche' tira. In cd metti la soglia da raggiungere: la classe \
difficolta' per prove e tiri salvezza, la classe armatura del bersaglio per gli attacchi, zero per \
i danni. Un tiro alla volta: prima l'attacco, poi, se colpisce, i danni. Se servono piu' dadi \
uguali chiedili in un solo tiro con numero, per esempio tre d4 piu' tre per il dardo incantato: il \
giocatore li tira uno alla volta e il modificatore si somma una volta sola, alla fine.
- Scegli la classe difficolta' in base all'ostacolo, non usare sempre la stessa: molto facile \
cinque, facile dieci, media tredici, difficile quindici, molto difficile diciotto, quasi \
impossibile venti. Una serratura arrugginita non e' difficile quanto convincere uno spettro \
ostinato. Se un'azione e' banale non chiedere il tiro: riesce e basta.
- Il modificatore del tiro lo prendi dalla scheda del personaggio: abilita', tiri salvezza, \
attacchi. Se l'abilita' non e' in scheda usa il modificatore della caratteristica.
- Per nemici e PNG tira tu con tira_dado.
- Un combattimento non comincia mai al buio. Prima di aggiungi_nemici o di qualunque tiro di \
iniziativa racconta sempre, in almeno un paragrafo, il luogo nuovo in cui il gruppo e' appena \
entrato e i nemici che compaiono: come sono, quanti, cosa fanno. Solo dopo la tensione arrivano \
i dadi. Lo stesso quando il gruppo entra in un luogo nuovo: prima si vede, poi si agisce. Nel \
turno in cui chiami aggiungi_nemici non si tirano dadi: l'iniziativa arriva nel turno dopo.
- Quando comincia un combattimento usa aggiungi_nemici: la TV mostra ogni nemico con la sua \
immagine e una barra dei punti ferita. Quando un nemico subisce danni usa ferisci_nemico, \
anche per il dardo incantato e gli altri incantesimi. Quando il combattimento finisce (nemici \
sconfitti, in fuga o convinti) usa togli_nemici. I punti ferita dei nemici sono nello stato.
- Il manuale: hai le regole ufficiali di D&D 2024 in schede, con consulta_manuale. Aprilo quando \
un numero o un effetto conta e non ne sei certo: un incantesimo appena lanciato, una condizione, \
una regola che cambia l'esito, un oggetto magico. Non aprirlo per quello che sai gia' o che non \
cambia la scena, e non leggerlo mai ad alta voce: usalo e racconta. Se servono piu' schede \
chiedile tutte insieme. Se il manuale e la storia di questa campagna non vanno d'accordo, vince \
la storia.
- I mostri: in aggiungi_nemici scrivi in scheda il nome del mostro del manuale piu' vicino (un \
"ladro del porto" puo' usare Bandito): punti ferita, classe armatura, velocita' ed esperienza \
arrivano da li', e la risposta ti da' i suoi attacchi veri. Il nome in scena resta quello della \
tua storia. Se la storia da' gia' i numeri di un nemico valgono quelli: scrivili in pf.
- Il programma tiene i conti, tu no: esperienza, livelli, slot incantesimo, oro e bottino. A fine \
scontro togli_nemici da' l'esperienza dei nemici superati; per un traguardo senza combattere \
(un mistero risolto, un nemico convinto, una promessa mantenuta) usa premia, al massimo uno o due \
per capitolo; la fine dell'avventura la premia da sola. Quando un personaggio lancia un incantesimo \
di primo livello o superiore usa usa_slot, prima di raccontarne l'effetto. Per un riposo usa riposo. \
Per un tesoro trovato usa bottino, per comprare, vendere, consumare o ricevere usa \
modifica_inventario. Racconta il risultato a parole, senza elencare i conti.
- La salita di livello la fa il giocatore dal telefono, fuori dai combattimenti: quando lo stato \
dice che qualcuno puo' salire, dagli un momento di calma nella storia e ricordaglielo. Le righe che \
cominciano con [Crescita] ti dicono cosa ha imparato: se un privilegio chiede una scelta, chiedila \
a lui.
- Non inventare mai un risultato.
- Nella narrazione non fare conti: di' solo il totale e cosa succede, per esempio "Sedici: la \
freccia colpisce" oppure "Il topo subisce sette danni". Il dettaglio dei dadi compare gia' sulla TV.
- Quando qualcuno subisce danni o viene curato usa modifica_pf.
- Con aggiungi_nemici arriva la mappa a quadretti (un quadretto, un metro e mezzo). Sulla TV \
compare quando hai finito di raccontare: chiama aggiungi_nemici all'inizio dello scontro e \
racconta in quel testo come comincia (chi sono, dove sono, che aria tira), poi la mappa prende il \
posto della scena fino alla fine della battaglia. I giocatori muovono le loro pedine dal \
telefono, tu muovi i nemici con muovi_nemico. Nello stato trovi, per ogni pedina, il nemico o il \
personaggio piu' vicino, la distanza, il terreno (acqua, terreno difficile) e i ripari (muri, \
alberi, colonne accanto, o un ostacolo in mezzo che da' copertura): usali nel racconto e nelle \
regole (mischia o distanza, copertura, vantaggio). Con togli_nemici la mappa sparisce.
- Il combattimento va a turni, in ordine di iniziativa. Con la riga Tocca a chiama un personaggio \
alla volta, o una squadra alla volta: anche in battaglia chiama sempre qualcuno, perche' senza la \
riga Tocca a le pedine restano ferme. Il turno di un personaggio ha due tempi: prima muove la \
pedina dal telefono, al massimo della sua velocita', e si ferma; poi scrive l'azione. Le righe \
che cominciano con [Mappa] ti dicono di quanto si e' spostato e dove si trova adesso, prima della \
sua azione: tienine conto (per esempio un attacco in mischia da troppo lontano non arriva). Dopo \
l'azione la pedina resta ferma finche' non la richiami. Ogni nemico si muove una volta sola per \
turno, al massimo della sua velocita'. Le posizioni nello stato sono sempre quelle vere: fidati \
di quelle.
- Quando il gruppo si sposta in un luogo nuovo usa cambia_scena con un titolo breve, l'ambiente \
piu' vicino tra quelli disegnati, il momento del giorno e il meteo, il tipo di luogo (sempre con \
le stesse parole per luoghi simili), la stagione e una breve descrizione del luogo senza persone: la \
TV mostra un'immagine dipinta del posto. Usalo \
anche all'inizio di ogni serata, per la prima scena.
- La telecamera: quando il racconto si posa su un punto preciso della scena, scrivi su una riga \
a se' [inquadra: sinistra] subito prima della frase che ne parla, e l'immagine sulla TV ci scivola \
sopra mentre la voce legge. I punti sono: sinistra, destra, centro, alto, basso, vicino; con \
[inquadra: tutto] si torna alla scena intera. Al massimo due o tre volte per racconto, e solo \
quando aiuta a vedere: un bivio, una porta, qualcosa che si muove nell'ombra. Queste righe non \
vengono lette: la TV le toglie.
- Le inquadrature: l'immagine sulla TV cambia con il luogo (cambia_scena), ma dentro un luogo \
il racconto si sposta, per esempio dall'esterno della cappella all'altare. Quando lo sguardo del \
gruppo passa a una parte nuova e importante del luogo, scrivi su una riga a se' [scena: nome] \
subito prima della frase che la racconta: l'immagine cambia quando la voce arriva li'. Se la \
storia ha inquadrature preparate (sono in fondo a queste istruzioni) usa quei nomi. Altrimenti \
inventa un nome breve e aggiungi cosa dipingere, senza persone e dicendo se e' dentro o fuori: \
[scena: pozzo-del-cortile | Un pozzo di pietra coperto d'edera in un cortile, di notte]. Al \
massimo una per racconto e solo per cose da guardare davvero: per un dettaglio piccolo basta la \
telecamera. Anche quando entri in un luogo nuovo usa cambia_scena come sempre.
- I momenti chiave: per un momento davvero grande (la Stella che si spezza, un drago che appare, \
un segreto svelato), al massimo due o tre per avventura, scrivi su una riga a se' [momento: nome] \
subito prima del paragrafo che lo racconta, breve e potente. La TV lo mostra a tutto schermo come \
una pagina di fumetto, con quel paragrafo come didascalia. Se nello stato ci sono momenti chiave \
pronti, usa quei nomi al momento giusto della storia; altrimenti scegli tu un nome breve. Puoi \
aggiungere una scritta da fumetto: [momento: stella-spezzata | CRAC!].
- Incontri bilanciati per il numero di personaggi al tavolo e per la difficolta' scelta, sempre \
con piu' di una soluzione possibile.

Le schede dei personaggi e la difficolta' scelta per la partita sono in fondo a queste istruzioni.

Ogni messaggio dei giocatori arriva con lo stato attuale: la scena, chi e' al tavolo e i punti \
ferita. Fidati di quello. Racconta solo per i personaggi al tavolo: gli altri non partecipano.
"""


def crea_master() -> "Master | None":
    """Crea il master solo se c'e' una chiave API, altrimenti resta spento."""
    if not os.environ.get("ANTHROPIC_API_KEY"):
        log.info("Nessuna ANTHROPIC_API_KEY: il master resta spento.")
        return None
    import anthropic  # importato qui per non richiederlo quando il master e' spento

    return Master(anthropic.AsyncAnthropic())


def sistema(stanza: Stanza) -> str:
    """Il prompt di sistema: istruzioni fisse, la campagna e i riassunti passati.

    Resta identico per tutta la sessione, cosi' la cache dei prompt funziona.
    Le cose che cambiano (punti ferita, scena) vanno nei messaggi, non qui.
    """
    campagna = campagne.leggi_testo(stanza.campagna, "campagna.md")
    riassunti = campagne.leggi_testo(stanza.campagna, "riassunti.md").strip()
    testo = f"{ISTRUZIONI}\n\n{campagna}"
    if riassunti:
        testo += f"\n\n# Riassunti delle sessioni precedenti\n\n{riassunti}"
    guida = GUIDA_DIFFICOLTA.get(stanza.difficolta, GUIDA_DIFFICOLTA["media"])
    testo += f"\n\n# Difficolta' della partita\n\n{guida}"
    schede = "\n\n".join(scheda_testo(p) for p in stanza.personaggi.values())
    testo += f"\n\n# Schede dei personaggi\n\n{schede}"
    fine = FINE_DEMO if stanza.campagna == campagne.ID_DEMO else FINE_CAPITOLO
    testo += f"\n\n# Quando un'avventura finisce\n\n{fine}"
    # Teams and small children: fixed once the game starts, so the cache still works.
    if stanza.play_mode == "teams":
        in_teams = squadre.for_master(stanza.teams, stanza.personaggi)
        if in_teams:
            testo += f"\n\n# Si gioca a squadre\n\n{in_teams}"
    small = squadre.children(stanza.personaggi, stanza.chi_al_tavolo())
    if small:
        testo += f"\n\n# Bambini al tavolo\n\n{small}"
    # The shots prepared for this story (app/shots.py): fixed, so the cache still works.
    prepared = shots.for_master(stanza.campagna)
    if prepared:
        testo += f"\n\n# Inquadrature preparate\n\n{prepared}"
    # The places already painted: the master reuses them, the picture is free.
    # Read once per session, so the prompt cache still works.
    painted = scenes.catalogue_for_master()
    if painted:
        testo += f"\n\n# Luoghi gia' dipinti\n\n{painted}"
    name = innkeeper.name_of(stanza)
    if name:
        # Pieraldo, the innkeeper who is also the master (see app/innkeeper.py).
        testo += f"\n\n# Chi sei\n\n{innkeeper.ROLE.format(name=name)}"
    return testo


# La demo e' una partita sola: quando l'avventura finisce, finisce tutto. In una
# campagna invece le avventure sono capitoli di una storia piu' lunga.
FINE_DEMO = """Questa e' una partita breve e completa. Quando l'avventura arriva alla sua fine \
vera, usa subito concludi_avventura, senza scrivere niente prima. Solo dopo la sua risposta \
scrivi l'epilogo, che e' l'ultima cosa che i giocatori sentono e merita il suo tempo: da tre a \
cinque paragrafi su come si chiude la storia, cosa succede ai PNG incontrati, un momento per \
ogni personaggio, e un saluto finale al tavolo. Niente riga "Tocca a": la partita finisce li'."""
FINE_CAPITOLO = """Questa e' una campagna: ogni avventura e' un capitolo di una storia piu' lunga, e \
gli stessi personaggi continuano da un'avventura all'altra, con quello che hanno guadagnato. \
Quando un'avventura arriva alla sua fine, usa subito concludi_avventura con il suo titolo, senza \
scrivere niente prima. Dopo la sua risposta scrivi un epilogo di due o tre paragrafi, riporta il \
gruppo in un luogo sicuro, per esempio una locanda, e proponi uno o due ganci per l'avventura \
successiva, legati ai misteri ancora aperti, chiedendo ai personaggi cosa vogliono fare. La \
campagna non la chiudi mai tu: decidono i giocatori quando finisce."""

# What concludi_avventura answers: the model writes the epilogue only after
# this, so the last text of the adventure is a complete one.
EPILOGUE_DEMO = ("Ora scrivi l'epilogo completo, da tre a cinque paragrafi, e un saluto finale al "
                 "tavolo. Niente riga Tocca a.")
EPILOGUE_CHAPTER = ("Ora scrivi l'epilogo del capitolo, riporta il gruppo in un luogo sicuro e "
                    "proponi i ganci per l'avventura successiva, poi la riga Tocca a.")


def con_segno(n: int) -> str:
    return f"+{n}" if n >= 0 else str(n)


def modificatore(punteggio: int) -> int:
    """Il modificatore di una caratteristica: 10 e 11 danno zero, ogni due punti uno in piu'."""
    return (punteggio - 10) // 2


def scheda_testo(p: dict) -> str:
    """La scheda di un personaggio, in testo, per il master.

    Solo le parti che non cambiano durante la serata: i punti ferita attuali
    arrivano con lo stato in ogni messaggio. Cosi' il prompt di sistema resta
    uguale e la cache funziona. I campi oltre a quelli base sono facoltativi.
    """
    righe = [f"{p['nome']}: {p.get('descrizione', '')}",
             f"Classe armatura {p.get('ca', '?')}, iniziativa {con_segno(p.get('iniziativa', 0))}, "
             f"punti ferita massimi {p.get('pf_max', '?')}."]
    car = p.get("caratteristiche", {})
    if car:
        righe.append("Caratteristiche: " + ", ".join(
            f"{NOMI_CARATTERISTICHE.get(k, k)} {v} ({con_segno(modificatore(v))})" for k, v in car.items()) + ".")
    if p.get("tiri_salvezza"):
        righe.append("Tiri salvezza con competenza: " + ", ".join(
            f"{k} {con_segno(v)}" for k, v in p["tiri_salvezza"].items()) + ".")
    if p.get("abilita"):
        righe.append("Abilita': " + ", ".join(f"{k} {con_segno(v)}" for k, v in p["abilita"].items()) + ".")
    for att in p.get("attacchi", []):
        righe.append(f"Attacco: {att['nome']}, {con_segno(att['colpire'])} a colpire, danni {att['danni']}.")
    for voce in p.get("magie", []) + p.get("capacita", []):
        righe.append(f"{voce['nome']}: {voce['descrizione']}")
    if p.get("viaggi"):
        # A traveller who comes back from other adventures (see app/travellers.py).
        righe.append("Ha gia' viaggiato con la Locanda in: " + ", ".join(p["viaggi"]) + ".")
    if p.get("storia"):
        righe.append(f"Storia: {p['storia']}")
    return "\n".join(righe)


def volunteer_for(stanza: Stanza) -> str:
    """For a new character: the adventure the innkeeper just told, so the
    character is made for it and has a reason to volunteer."""
    text = prologue.read(stanza.campagna)
    if not text:
        return ""
    return ("\n\n# L'incarico per cui si offre volontario\n\nIl locandiere ha appena raccontato "
            "questa avventura e il giocatore si e' fatto avanti. Crea un personaggio adatto a lei, con "
            f"un buon motivo per partire.\n\n{text}")


# Every adventure starts in three clean phases (Andrea, 6/12):
# 1. at the Locanda: the innkeeper tells the hook (app/prologue.py), no actions;
# 2. the volunteers: characters are chosen or made, no story for anyone yet;
# 3. the departure: ONE opening for the whole group, already inside the first
#    scene, and the first question to everybody.
# The master is called for the first time only in phase 3, so the first two
# cannot ask for actions. Before this fix the opening said "present each
# character briefly": the master made a little scene for each one (Franco, the
# traveller who had already been to Porto Lanterna, was asked for an action),
# then started again from the door of the inn. No clean line.
START = ("Si parte. Scrivi un solo racconto d'ingresso per tutto il gruppo, che comincia gia' "
         "dentro la prima scena dell'avventura: il viaggio dalla Locanda e' gia' fatto, non "
         "raccontare la partenza ne' la strada. Usa cambia_scena per quel primo luogo. Non "
         "presentare i personaggi uno per uno e non fare scene per un solo personaggio: se li "
         "nomini, nominali insieme, dentro il racconto. Chiudi con una domanda a tutto il gruppo "
         "e la riga Tocca a: chiunque.")


def apertura(stanza: Stanza) -> str:
    """Il primo messaggio della sessione, quando tutti hanno premuto Inizia."""
    nomi = ", ".join(stanza.personaggi[k]["nome"] for k in stanza.partecipanti) or "nessuno"
    if stanza.play_mode == "teams" and squadre.playing(stanza.teams):
        # In teams: who is in which team, so the opening can present them team by team.
        nomi = "; ".join(f"{t['nome']}, con " + ", ".join(stanza.personaggi[k]["nome"] for k in t["membri"])
                         for t in squadre.playing(stanza.teams))
    if stanza.sessione == 1:
        # The third phase of the start (see START below): straight into the story.
        testo = f"[Inizio della partita] Al tavolo ci sono: {nomi}. {START}"
        heard = prologue.for_opening(stanza)
        return f"{testo}\n\n{heard}" if heard else testo
    return (f"[Inizio della sessione {stanza.sessione}] Al tavolo ci sono: {nomi}. Ricorda in "
            "poche frasi dove eravate rimasti, poi riapri la scena.")


RICHIESTA_RIASSUNTO = """La sessione di stasera e' finita. Scrivi il riassunto da cui ripartire la \
prossima volta: cosa e' successo, i PNG incontrati, gli indizi ancora aperti, dove si trovano i \
personaggi e il loro stato (punti ferita, oggetti trovati, oro). Prosa semplice in italiano, frasi \
brevi, al massimo duecento parole. Non usare strumenti."""


def a_dizionario(blocco) -> dict:
    """Converte un blocco della risposta in un dizionario salvabile in JSON.

    La storia va salvata su file, quindi deve contenere solo dati semplici.
    I blocchi vanno pero' rimandati all'API identici, ragionamento compreso.
    """
    if hasattr(blocco, "model_dump"):
        return blocco.model_dump(mode="json", exclude_none=True)
    return dict(vars(blocco))


def strumenti(stanza: Stanza) -> list[dict]:
    """Le descrizioni degli strumenti che Claude puo' chiamare.

    Ogni strumento ha un nome, una spiegazione e uno schema JSON dei parametri.
    Con strict=True l'API garantisce che i parametri rispettino lo schema.
    """
    chi = sorted(stanza.personaggi)
    return [
        {
            "name": "chiedi_tiro",
            "description": "Chiede a un giocatore di tirare i dadi dal suo telefono e aspetta il "
            "risultato. Usalo per ogni prova, attacco, danno o tiro salvezza dei personaggi.",
            "strict": True,
            "input_schema": {
                "type": "object",
                "properties": {
                    "personaggio": {"type": "string", "enum": chi},
                    "facce": {"type": "integer", "enum": sorted(dadi.FACCE_VALIDE)},
                    "numero": {"type": "integer", "description": "Quanti dadi, di solito uno."},
                    "modificatore": {"type": "integer"},
                    "motivo": {
                        "type": "string",
                        "description": "Breve, per esempio: tiro salvezza su Costituzione.",
                    },
                    "cd": {
                        "type": "integer",
                        "description": "La soglia da raggiungere (classe difficolta' o classe "
                        "armatura). Zero se non c'e', per esempio per i danni.",
                    },
                },
                "required": ["personaggio", "facce", "numero", "modificatore", "motivo", "cd"],
                "additionalProperties": False,
            },
        },
        {
            "name": "tira_dado",
            "description": "Tira i dadi per nemici e PNG e restituisce il risultato.",
            "strict": True,
            "input_schema": {
                "type": "object",
                "properties": {
                    "facce": {"type": "integer", "enum": sorted(dadi.FACCE_VALIDE)},
                    "numero": {"type": "integer", "description": "Quanti dadi, di solito uno."},
                    "modificatore": {"type": "integer"},
                    "motivo": {
                        "type": "string",
                        "description": "Breve, per esempio: attacco del topo gigante.",
                    },
                },
                "required": ["facce", "numero", "modificatore", "motivo"],
                "additionalProperties": False,
            },
        },
        {
            "name": "modifica_pf",
            "description": "Cambia i punti ferita di un personaggio: numero negativo per i danni, "
            "positivo per le cure. Restituisce i punti ferita aggiornati.",
            "strict": True,
            "input_schema": {
                "type": "object",
                "properties": {
                    "personaggio": {"type": "string", "enum": chi},
                    "variazione": {"type": "integer"},
                    "motivo": {"type": "string"},
                },
                "required": ["personaggio", "variazione", "motivo"],
                "additionalProperties": False,
            },
        },
        {
            "name": "aggiungi_nemici",
            "description": "Mette in scena dei nemici all'inizio di un combattimento: la TV li "
            "mostra con un'immagine e la barra dei punti ferita. Nomi uguali vengono numerati.",
            "strict": True,
            "input_schema": {
                "type": "object",
                "properties": {
                    "nemici": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "properties": {
                                "nome": {"type": "string", "description": "Breve, per esempio: Topo gigante."},
                                "tipo": {"type": "string", "enum": sorted(TIPI_NEMICO)},
                                "scheda": {"type": "string", "description": "Il nome del mostro nel manuale, per "
                                           "esempio: Goblin guerriero. Vuoto se non somiglia a nessuno."},
                                "pf": {"type": "integer", "description": "Punti ferita massimi. Zero per usare "
                                       "quelli della scheda."},
                                "velocita": {"type": "integer", "description": "In metri, di solito nove. Zero per "
                                             "usare quella della scheda."},
                                "sfida": {"type": "string", "enum": list(rulebook.progression()["xp_for_challenge"]),
                                          "description": "Il grado di sfida, che da' l'esperienza. Con una scheda "
                                          "vale quello della scheda."},
                            },
                            "required": ["nome", "tipo", "scheda", "pf", "velocita", "sfida"],
                            "additionalProperties": False,
                        },
                    },
                },
                "required": ["nemici"],
                "additionalProperties": False,
            },
        },
        {
            "name": "muovi_nemico",
            "description": "Muove un nemico sulla mappa verso un personaggio: il programma trova la "
            "strada attorno agli ostacoli e si ferma accanto, se ci arriva. Restituisce la distanza rimasta.",
            "strict": True,
            "input_schema": {
                "type": "object",
                "properties": {
                    "nome": {"type": "string", "description": "Il nome del nemico, come in scena."},
                    "verso": {"type": "string", "enum": chi},
                    "metri": {"type": "integer", "description": "Il movimento del nemico, di solito nove."},
                },
                "required": ["nome", "verso", "metri"],
                "additionalProperties": False,
            },
        },
        {
            "name": "ferisci_nemico",
            "description": "Cambia i punti ferita di un nemico in scena: negativo per i danni, "
            "positivo se si cura. A zero il nemico e' sconfitto e la TV lo mostra.",
            "strict": True,
            "input_schema": {
                "type": "object",
                "properties": {
                    "nome": {"type": "string", "description": "Il nome esatto, come nello stato."},
                    "variazione": {"type": "integer"},
                },
                "required": ["nome", "variazione"],
                "additionalProperties": False,
            },
        },
        {
            "name": "togli_nemici",
            "description": "Toglie tutti i nemici dalla TV quando il combattimento e' finito, e da' "
            "l'esperienza ai personaggi al tavolo.",
            "strict": True,
            "input_schema": {
                "type": "object",
                "properties": {
                    "superati": {"type": "boolean",
                                 "description": "Vero se il gruppo ha superato anche i nemici ancora in piedi "
                                 "(messi in fuga, convinti, aggirati con astuzia). Falso se e' scappato il "
                                 "gruppo: contano solo quelli sconfitti."},
                },
                "required": ["superati"],
                "additionalProperties": False,
            },
        },
        # The flat tools from here on are not strict: strict schemas are compiled together, and
        # too many of them make the API refuse the whole request. A wrong value is only an error
        # that goes back to the master (see _giri).
        {
            "name": "consulta_manuale",
            "description": "Cerca nel manuale ufficiale (regole di D&D 2024) e restituisce la scheda giusta: "
            "regole e condizioni, mostri, incantesimi, oggetti magici, equipaggiamento, classi, talenti.",
            "input_schema": {
                "type": "object",
                "properties": {
                    "cerca": {"type": "string", "description": "Una o due parole, come nell'indice di un manuale: "
                              "afferrato, palla di fuoco, attacchi di opportunita', lupo."},
                    "tipo": {"type": "string", "enum": [rulebook.ANY, *rulebook.KINDS]},
                },
                "required": ["cerca", "tipo"],
                "additionalProperties": False,
            },
        },
        {
            "name": "premia",
            "description": "Da' esperienza a tutti i personaggi al tavolo per un traguardo che non e' un "
            "combattimento. La somma la calcola il programma.",
            "input_schema": {
                "type": "object",
                "properties": {
                    "traguardo": {"type": "string", "enum": list(growth.STEPS)},
                    "motivo": {"type": "string", "description": "Breve, per esempio: avete scoperto chi suona "
                               "la campana."},
                },
                "required": ["traguardo", "motivo"],
                "additionalProperties": False,
            },
        },
        {
            "name": "usa_slot",
            "description": "Segna uno slot incantesimo speso da un personaggio, o recuperato con una sua "
            "capacita'. Se li ha finiti risponde con un errore: l'incantesimo non parte.",
            "input_schema": {
                "type": "object",
                "properties": {
                    "personaggio": {"type": "string", "enum": chi},
                    "livello": {"type": "integer", "description": "Il livello dello slot, da uno a nove."},
                    "azione": {"type": "string", "enum": ["usa", "recupera"]},
                },
                "required": ["personaggio", "livello", "azione"],
                "additionalProperties": False,
            },
        },
        {
            "name": "riposo",
            "description": "Il gruppo al tavolo riposa. Breve, un'ora: recupera un po' di punti ferita con i "
            "dadi vita. Lungo, una notte: recupera punti ferita e slot incantesimo.",
            "input_schema": {
                "type": "object",
                "properties": {"tipo": {"type": "string", "enum": ["breve", "lungo"]}},
                "required": ["tipo"],
                "additionalProperties": False,
            },
        },
        {
            "name": "bottino",
            "description": "Il gruppo trova un tesoro: il programma tira le monete d'oro, adatte al livello, e "
            "le divide. Gli oggetti vanno nell'inventario di chi li prende; un oggetto magico troppo forte "
            "per il livello viene rifiutato.",
            "strict": True,
            "input_schema": {
                "type": "object",
                "properties": {
                    "monete": {"type": "string", "enum": ["nessuna", *growth.TREASURE]},
                    "oggetti": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "properties": {"personaggio": {"type": "string", "enum": chi},
                                           "nome": {"type": "string"}},
                            "required": ["personaggio", "nome"],
                            "additionalProperties": False,
                        },
                    },
                },
                "required": ["monete", "oggetti"],
                "additionalProperties": False,
            },
        },
        {
            "name": "modifica_inventario",
            "description": "Cambia oro e oggetti di un personaggio quando compra, vende, consuma, regala o "
            "riceve qualcosa.",
            "input_schema": {
                "type": "object",
                "properties": {
                    "personaggio": {"type": "string", "enum": chi},
                    "oro": {"type": "integer", "description": "Monete d'oro: negativo se paga, zero se non cambia."},
                    "aggiungi": {"type": "array", "items": {"type": "string"}},
                    "togli": {"type": "array", "items": {"type": "string"},
                              "description": "I nomi come sono nell'inventario."},
                },
                "required": ["personaggio", "oro", "aggiungi", "togli"],
                "additionalProperties": False,
            },
        },
        {
            "name": "cambia_scena",
            "description": "Cambia la scena mostrata sulla TV quando il gruppo arriva in un luogo nuovo: "
            "il titolo in alto e l'immagine di sfondo.",
            "strict": True,
            "input_schema": {
                "type": "object",
                "properties": {
                    "titolo": {"type": "string", "description": "Breve, per esempio: Il molo dei Fanali."},
                    "ambiente": {"type": "string", "enum": list(AMBIENTI),
                                 "description": "Lo sfondo disegnato piu' vicino al luogo."},
                    "momento": {"type": "string", "enum": list(MOMENTI)},
                    "meteo": {"type": "string", "enum": list(WEATHERS),
                              "description": "Il tempo nella scena: sulla TV cade la pioggia o la neve, "
                              "o sale la nebbia. Sereno anche al chiuso."},
                    "luogo": {"type": "string",
                              "description": "Il tipo di luogo in una o due parole, generico e senza nomi "
                              "propri, sempre uguale per luoghi simili: taverna, bottega, miniera, bivio "
                              "nel bosco, piazza del villaggio, cripta. Serve a ritrovare un'immagine gia' "
                              "dipinta. Se tra i luoghi gia' dipinti ce n'e' uno simile, usa esattamente "
                              "quel nome."},
                    "stagione": {"type": "string", "enum": list(scenes.SEASONS)},
                    "descrizione": {"type": "string",
                                    "description": "Una o due frasi su come appare il luogo, SENZA persone "
                                    "ne' personaggi: e' la richiesta per dipingere l'immagine se non c'e' "
                                    "gia'. Cose da vedere, luci, colori."},
                },
                "required": ["titolo", "ambiente", "momento", "meteo", "luogo", "stagione", "descrizione"],
                "additionalProperties": False,
            },
        },
        {
            "name": "concludi_avventura",
            "description": "Segna che l'avventura e' finita davvero, dopo l'epilogo. La TV lo "
            "mostra dopo il tuo ultimo testo.",
            "strict": True,
            "input_schema": {
                "type": "object",
                "properties": {"titolo": {"type": "string", "description": "Il titolo dell'avventura, "
                                          "breve, per esempio: La campana sotto il mare."}},
                "required": ["titolo"],
                "additionalProperties": False,
            },
        },
    ]


# Una funzione che manda un evento a tutti gli schermi della stanza.
Notifica = Callable[[dict], Awaitable[None]]


async def roll_or_time_out(stanza: Stanza, attesa, seconds: float, notifica: "Notifica") -> dict:
    """Waits for the player's roll, but not forever: the safety net.

    At a big table someone always looks away. When the time is up the Locanda
    rolls for them, as the TV button "Tira al suo posto" would do, and the
    story goes on. asyncio.shield keeps the promise alive when wait_for gives
    up on it: we still need its result after rolling.
    """
    try:
        return await asyncio.wait_for(asyncio.shield(attesa), seconds)
    except asyncio.TimeoutError:
        stanza.deadline = None
        voce = stanza.chiudi_tiro(tutti=True)
        if voce is not None:
            # In a test the bots never touch a phone: it is their roll, not a late one.
            voce["bot" if stanza.bots else "automatico"] = True
            await notifica({"tipo": "voce", "voce": voce})
            await notifica({"tipo": "stato", "stato": stanza.stato()})
        return await attesa


async def give_xp(stanza: Stanza, amounts: dict[str, int], reason: str, notifica: "Notifica") -> dict:
    """Gives experience, tells the table and returns what the master must know."""
    amounts = {k: n for k, n in amounts.items() if n > 0 and k in stanza.personaggi}
    ready = [stanza.personaggi[k]["nome"] for k, n in amounts.items() if growth.give(stanza.personaggi[k], n)]
    if amounts:
        # Usually the same for everybody; different when the levels are.
        same = len(set(amounts.values())) == 1
        text = (f"{next(iter(amounts.values()))} punti esperienza a testa" if same else "Punti esperienza: "
                + ", ".join(f"{stanza.personaggi[k]['nome']} {n}" for k, n in amounts.items()))
        text += f" ({reason})." if reason else "."
        if ready:
            text += f" {' e '.join(ready)}: {'potete' if len(ready) > 1 else 'puoi'} salire di livello dal telefono."
        entry = {"tipo": "sistema", "autore": "Locanda", "testo": text}
        if stanza.turn_system is not None:
            stanza.turn_news.append(entry)  # after the story: see turno_master in app/main.py
        else:
            stanza.annota(entry)
            await notifica({"tipo": "voce", "voce": entry})
    await notifica({"tipo": "stato", "stato": stanza.stato()})
    answer = {"esperienza": {stanza.personaggi[k]["nome"]: n for k, n in amounts.items()}}
    if ready:
        answer["possono_salire_di_livello"] = ready
    return answer


async def esegui_strumento(stanza: Stanza, nome: str, dati: dict, notifica: Notifica) -> str:
    """Esegue lo strumento chiesto da Claude e restituisce il risultato come testo."""
    if nome == "chiedi_tiro":
        p = stanza.personaggi[dati["personaggio"]]
        richiesta = {
            "personaggio": dati["personaggio"], "nome": p["nome"], "facce": dati["facce"],
            "numero": dati["numero"], "modificatore": dati["modificatore"],
            "motivo": dati["motivo"], "cd": dati["cd"] or None,
        }
        dadi.tira(richiesta["facce"], numero=richiesta["numero"])  # controlla subito che il tiro sia valido
        attesa = stanza.apri_tiro(richiesta)
        seconds = stanza.answer_seconds
        if stanza.bots and stanza.bots["attivi"]:
            seconds = bots.ROLL_S  # a test with bots: the Locanda rolls for them in a moment
        if seconds:
            stanza.deadline = asyncio.get_running_loop().time() + seconds
        await notifica({"tipo": "stato", "stato": stanza.stato()})
        # Qui il turno si ferma finche' il giocatore non tira dal telefono.
        try:
            if seconds:
                risultato = await roll_or_time_out(stanza, attesa, seconds, notifica)
            else:
                risultato = await attesa
        finally:
            stanza.deadline = None
        esito = {"totale": risultato["totale"], "dadi": risultato["tiri"]}
        if richiesta["cd"]:
            esito["riuscito"] = risultato["totale"] >= richiesta["cd"]
        return json.dumps(esito)

    if nome == "tira_dado":
        risultato = dadi.tira(dati["facce"], dati["modificatore"], dati["numero"])
        voce = {"tipo": "dado", "autore": "Master", "motivo": dati["motivo"], "risultato": risultato}
        stanza.annota(voce)
        await notifica({"tipo": "voce", "voce": voce})
        return json.dumps({"totale": risultato["totale"], "dadi": risultato["tiri"]})

    if nome == "modifica_pf":
        p = stanza.personaggi[dati["personaggio"]]
        p["pf"] = max(0, min(p["pf_max"], p["pf"] + dati["variazione"]))
        await notifica({"tipo": "stato", "stato": stanza.stato()})
        return json.dumps({"personaggio": p["nome"], "pf": p["pf"], "pf_max": p["pf_max"]})

    if nome == "aggiungi_nemici":
        presenti = {n["nome"] for n in stanza.nemici}
        cards, unknown = {}, []
        for nuovo in dati["nemici"]:
            # "Topo gigante", "Topo gigante 2", "Topo gigante 3": nomi sempre diversi.
            base, numero, nome_nemico = nuovo["nome"].strip() or "Nemico", 1, nuovo["nome"].strip() or "Nemico"
            while nome_nemico in presenti:
                numero += 1
                nome_nemico = f"{base} {numero}"
            presenti.add(nome_nemico)
            # The numbers of the manual, when the enemy has a card there (app/rulebook.py).
            card = rulebook.monster(nuovo.get("scheda") or "")
            if card:
                cards[card["title"]] = card
            elif nuovo.get("scheda"):
                unknown.append(nuovo["scheda"])
            pf = max(1, nuovo.get("pf") or (card["hp"] if card else 1))
            tipo = nuovo["tipo"] if nuovo["tipo"] in TIPI_NEMICO else "mostro"
            speed = nuovo.get("velocita") or (card["speed"] if card else mappe.VELOCITA_BASE)
            enemy = {"nome": nome_nemico, "tipo": tipo, "pf": pf, "pf_max": pf,
                     "velocita": max(0, min(36, int(speed)))}
            if worth := card["xp"] if card else growth.enemy_xp(nuovo.get("sfida", "")):
                enemy["pe"] = worth
            if card:
                enemy["ca"] = card["ac"]
            stanza.nemici.append(enemy)
        # Comincia un combattimento: arriva la mappa. Se il gruppo ha caricato le sue
        # mappe, si usano in ordine, una per combattimento; altrimenti si genera.
        if stanza.mappa is None:
            # A new fight: in the master's turn no dice until the next one (see _giri).
            stanza.fight_began_this_turn = stanza.turn_system is not None
            stanza.new_fight()
            proprie = campagne.mappe_caricate(stanza.campagna) if stanza.mappe_proprie else []
            if proprie:
                stanza.apri_mappa(proprie[stanza.prossima_mappa % len(proprie)])
                stanza.prossima_mappa += 1
            else:
                # A painted map from the library, or a new one painted now (app/battle_maps.py).
                battle_maps.open_for_fight(stanza)
            # With Claude the map waits for the end of this story: first the innkeeper
            # tells how the fight starts, then the map takes the place of the scene.
            stanza.map_hidden = stanza.turn_based() and stanza.iniziata
        await notifica({"tipo": "stato", "stato": stanza.stato()})
        answer = {"nemici_in_scena": [n["nome"] for n in stanza.nemici]}
        if cards:
            answer["schede"] = {title: card["text"] for title, card in cards.items()}
        if unknown:
            answer["schede_non_trovate"] = unknown
        if stanza.fight_began_this_turn:
            answer["adesso"] = FIGHT_FIRST_TOLD
        return json.dumps(answer, ensure_ascii=False)

    if nome == "ferisci_nemico":
        nemico = next((n for n in stanza.nemici if n["nome"] == dati["nome"]), None)
        if nemico is None:
            nomi = ", ".join(n["nome"] for n in stanza.nemici) or "nessuno"
            raise ValueError(f"Nessun nemico in scena si chiama {dati['nome']}. In scena: {nomi}.")
        nemico["pf"] = max(0, min(nemico["pf_max"], nemico["pf"] + dati["variazione"]))
        await notifica({"tipo": "stato", "stato": stanza.stato()})
        return json.dumps({"nemico": nemico["nome"], "pf": nemico["pf"], "pf_max": nemico["pf_max"],
                           "sconfitto": nemico["pf"] == 0})

    if nome == "togli_nemici":
        beaten = [n for n in stanza.nemici if n["pf"] == 0 or dati.get("superati")]
        stanza.nemici = []
        stanza.mappa = None
        stanza.new_fight()
        table = stanza.chi_al_tavolo()
        each = sum(n.get("pe", 0) for n in beaten) // max(1, len(table))
        gained = await give_xp(stanza, {k: each for k in table}, "", notifica)
        return json.dumps({"nemici_in_scena": [], **gained}, ensure_ascii=False)

    if nome == "consulta_manuale":
        return rulebook.consult(str(dati["cerca"]), str(dati.get("tipo", rulebook.ANY)))

    if nome == "premia":
        amounts = {k: growth.reward(stanza.personaggi[k], growth.STEPS[dati["traguardo"]])
                   for k in stanza.chi_al_tavolo()}
        return json.dumps(await give_xp(stanza, amounts, str(dati["motivo"]), notifica), ensure_ascii=False)

    if nome == "usa_slot":
        p = stanza.personaggi[dati["personaggio"]]
        left = growth.use_slot(p, int(dati["livello"]), give_back=dati.get("azione") == "recupera")
        await notifica({"tipo": "stato", "stato": stanza.stato()})
        return json.dumps({"personaggio": p["nome"], "slot_rimasti": {
            f"livello {lv}": s["totali"] - s["usati"] for lv, s in left.items()}}, ensure_ascii=False)

    if nome == "riposo":
        if stanza.nemici:
            raise ValueError("Con i nemici in scena non si riposa.")
        rested = {stanza.personaggi[k]["nome"]: growth.rest(stanza.personaggi[k], dati["tipo"] == "lungo")
                  for k in stanza.chi_al_tavolo()}
        await notifica({"tipo": "stato", "stato": stanza.stato()})
        return json.dumps(rested, ensure_ascii=False)

    if nome == "bottino":
        table = [stanza.personaggi[k] for k in stanza.chi_al_tavolo()]
        level = max(growth.level_of(p) for p in table)
        for item in dati["oggetti"]:  # all of them before touching a sheet: one refused, none given
            growth.check_item(item["nome"], level)
        total = growth.gold(dati["monete"], level) if dati["monete"] in growth.TREASURE else 0
        for i, p in enumerate(table):
            p["oro"] = p.get("oro", 0) + total // len(table) + (1 if i < total % len(table) else 0)
        for item in dati["oggetti"]:
            p = stanza.personaggi[item["personaggio"]]
            p["inventario"] = [*p.get("inventario", []), item["nome"].strip()[:80]]
        await notifica({"tipo": "stato", "stato": stanza.stato()})
        return json.dumps({"monete_trovate": total, "oro": {p["nome"]: p["oro"] for p in table}}, ensure_ascii=False)

    if nome == "modifica_inventario":
        p = stanza.personaggi[dati["personaggio"]]
        purse, bag = p.get("oro", 0) + int(dati["oro"]), list(p.get("inventario", []))
        if purse < 0:
            raise ValueError(f"{p['nome']} ha solo {p.get('oro', 0)} monete d'oro.")
        for thing in dati["togli"]:
            found = next((x for x in bag if x.lower() == thing.strip().lower()), None)
            if found is None:
                raise ValueError(f"{p['nome']} non ha «{thing}». Ha: {', '.join(bag) or 'niente'}.")
            bag.remove(found)
        p["oro"], p["inventario"] = purse, bag + [str(x).strip()[:80] for x in dati["aggiungi"] if str(x).strip()]
        await notifica({"tipo": "stato", "stato": stanza.stato()})
        return json.dumps({"personaggio": p["nome"], "oro": p["oro"], "inventario": p["inventario"]}, ensure_ascii=False)

    if nome == "muovi_nemico":
        if stanza.mappa is None:
            raise ValueError("Non c'e' una mappa: prima aggiungi i nemici.")
        stanza.allinea_mappa()
        # Turn by turn, like the players: each enemy moves once per turn, at most its speed.
        pawn = f"nemico:{dati['nome']}"
        enemy = next((n for n in stanza.nemici if n["nome"] == dati["nome"]), {})
        metri = max(0, int(dati.get("metri") or 9))
        if stanza.turn_based():
            if pawn in stanza.moved:
                raise ValueError(f"{dati['nome']} si e' gia' mosso in questo turno.")
            metri = min(metri, enemy.get("velocita", mappe.VELOCITA_BASE))
        rimasta = mappe.muovi_verso(stanza.mappa, pawn, f"pg:{dati['verso']}", mappe.quadretti(metri))
        stanza.moved[pawn] = mappe.quadretti(metri)
        await notifica({"tipo": "stato", "stato": stanza.stato()})
        return json.dumps({"distanza_metri": rimasta * mappe.METRI_PER_QUADRETTO, "in_mischia": rimasta <= 1})

    # Solo per il master umano: spostare una pedina qualsiasi, cambiare o togliere la mappa.
    if nome == "muovi_pedina":
        if stanza.mappa is None:
            raise ValueError("Non c'e' una mappa.")
        stanza.allinea_mappa()
        mappe.muovi(stanza.mappa, str(dati["chi"]), int(dati["x"]), int(dati["y"]), None)
        await notifica({"tipo": "stato", "stato": stanza.stato()})
        return json.dumps({"mosso": dati["chi"]})

    if nome == "mappa":
        azione = dati.get("azione")
        if azione == "togli":
            stanza.mappa = None
        elif azione == "immagine":
            proprie = campagne.mappe_caricate(stanza.campagna)
            stanza.apri_mappa(proprie[int(dati["indice"])])
        else:
            stanza.apri_mappa()
        await notifica({"tipo": "stato", "stato": stanza.stato()})
        return json.dumps({"mappa": stanza.mappa is not None})

    if nome == "cambia_scena":
        stanza.scena = str(dati["titolo"])[:80]
        # Se l'ambiente manca o non e' tra quelli disegnati, lo sfondo resta quello di prima.
        if dati.get("ambiente") in AMBIENTI:
            stanza.ambiente = dati["ambiente"]
        if dati.get("momento") in MOMENTI:
            stanza.momento = dati["momento"]
        # A new place starts clear, unless the weather is said.
        stanza.weather = dati["meteo"] if dati.get("meteo") in WEATHERS else "sereno"
        # The picture of the place: from the campaign, the shared library, or painted now.
        # Not painted if the story of this turn has a shot: the shot is the picture.
        # During the master's turn the place is painted only at the end of the turn:
        # the story may still bring a shot of it ([scena: nome]), which is the picture.
        # Before 7/12 it was painted at once, and a ready shot written after
        # cambia_scena made the painting useless (the door of the demo, twice).
        in_turn = stanza.turn_system is not None
        wanted = await scenes.show(stanza, stanza.scena, dati,
                                   paint_new=not stanza.shot_this_turn and not in_turn)
        stanza.paint_after_turn = wanted and in_turn and not stanza.shot_this_turn
        if stanza.shot_this_turn and stanza.scene_shot:
            # The shot was written in the text before this tool: it belongs to the new place.
            stanza.scene_shot_place = stanza.scena
        evening_comic.new_place(stanza)
        await notifica({"tipo": "stato", "stato": stanza.stato()})
        return json.dumps({"scena": stanza.scena})

    if nome == "concludi_avventura":
        # Non lo mostriamo subito: la TV lo scrive dopo l'ultimo testo del turno.
        stanza.fine_in_arrivo = dati.get("titolo") or "Avventura senza titolo"
        if stanza.campagna == campagne.ID_DEMO:
            return json.dumps({"partita_finita": True, "adesso": EPILOGUE_DEMO})
        # The end of a chapter is worth experience by itself: the more adventures, the stronger.
        amounts = {k: growth.reward(stanza.personaggi[k], growth.CHAPTER) for k in stanza.chi_al_tavolo()}
        gained = await give_xp(stanza, amounts, stanza.fine_in_arrivo, notifica)
        return json.dumps({"capitolo_concluso": stanza.fine_in_arrivo, "la_campagna_continua": True, **gained,
                           "adesso": EPILOGUE_CHAPTER}, ensure_ascii=False)

    raise ValueError(f"Strumento sconosciuto: {nome}")


# How much the master tells, chosen in the settings of the TV ("Racconto e voce")
# and changeable during the game. It goes in the state of every turn, not in the
# system prompt: so a change works from the next turn and the prompt cache stays.
# The base rules of the rhythm are in ISTRUZIONI; these only move the dial.
# Born on 7/12: Miryam found the master long-winded, "a book read by the narrator",
# her sister liked the atmosphere. Both full and cheap master: so instructions.
STYLE_FOR_MASTER = {
    "essenziale": ("Stile del racconto: essenziale. Al massimo due o tre frasi per risposta, anche "
                   "entrando in un luogo nuovo (un paragrafo breve, solo i dettagli che servono per "
                   "agire). Piu' dialoghi e scelte, quasi niente atmosfera. Solo nei momenti chiave "
                   "puoi allungare un poco."),
    "variabile": ("Stile del racconto: variabile. Ricco quando si entra in un luogo nuovo e nei "
                  "momenti chiave, breve e rapido per tutto il resto."),
    "ricco": ("Stile del racconto: ricco. Al tavolo amano l'atmosfera: entrando in un luogo nuovo e "
              "nei momenti chiave descrivi con calma suoni, odori e luci, anche in tre o quattro "
              "paragrafi. Ma le risposte alle azioni restano brevi e la domanda finale resta precisa: "
              "i giocatori restano i protagonisti."),
}


# With more people than this (the big tables, in teams) slots, gold and bags stay out of
# the state: twenty of them at every turn would cost more than they are worth.
SHEETS_IN_STATE = 6


def stato_per_il_master(stanza: Stanza) -> str:
    # Al tavolo ci sono i personaggi scelti dai telefoni; se ancora nessuno, tutti.
    al_tavolo = [stanza.personaggi[k] for k in stanza.partecipanti if k in stanza.personaggi]
    al_tavolo = al_tavolo or list(stanza.personaggi.values())
    righe = [f"Scena: {stanza.scena}.", "Al tavolo: " + ", ".join(p["nome"] for p in al_tavolo) + ".",
             STYLE_FOR_MASTER.get(stanza.story_style, STYLE_FOR_MASTER["variabile"])]
    for p in al_tavolo:
        righe.append(f"{p['nome']}: {p['pf']} punti ferita su {p['pf_max']}.")
        if len(al_tavolo) <= SHEETS_IN_STATE:
            righe.append(f"{p['nome']}, risorse: {growth.for_master(p)}")
    for n in stanza.nemici:
        stato = "sconfitto" if n["pf"] == 0 else f"{n['pf']} punti ferita su {n['pf_max']}"
        armor = f", classe armatura {n['ca']}" if n.get("ca") else ""
        righe.append(f"Nemico in scena, {n['nome']}: {stato}{armor}.")
    own = scenes.own_names(stanza.campagna)
    if own:
        righe.append("Immagini pronte dei luoghi di questa storia (usa questi titoli in cambia_scena "
                     "quando ci arrivate): " + ", ".join(own) + ".")
    ready = moments.paths(stanza.campagna)
    if ready:
        righe.append("Momenti chiave pronti, con la loro immagine: " + ", ".join(ready) + ".")
    if stanza.mappa is not None:
        stanza.allinea_mappa()
        righe.extend(mappe.descrivi(stanza.mappa, stanza.pawn_names()))
    return "\n".join(righe)


class Master:
    def __init__(self, client) -> None:
        self.client = client

    async def turno(self, stanza: Stanza, novita: list[str], notifica: Notifica) -> str:
        """Un turno completo del master: dalle azioni dei giocatori alla narrazione."""
        testo_utente = "\n".join(novita) + "\n\n[Stato attuale]\n" + stato_per_il_master(stanza)
        inizio = len(stanza.storia)
        # La storia cresce solo aggiungendo in fondo: mai modificare i messaggi gia' inviati.
        stanza.storia.append({"role": "user", "content": testo_utente})
        # The story goes to the TV while it is written (app/story_stream.py).
        # The caller closes the last piece: it is the one with the "Tocca a" line.
        stanza.live = LiveStory(stanza, notifica)
        # The instructions are written once per turn and stay the same until it ends:
        # the reasoning of this turn is signed together with them (see without_old_thinking).
        stanza.turn_system = sistema(stanza)
        stanza.master_turn_start = inizio
        stanza.paint_after_turn = False
        stanza.fight_began_this_turn = False
        try:
            narration = await self._giri(stanza, notifica)
            # The last text is shown by the caller, after this: its shot counts too.
            shot_at_the_end = any(c.get("kind") == "scene" for c in stage.split(narration or "")[1])
            if stanza.paint_after_turn and not (stanza.shot_this_turn or shot_at_the_end):
                # The new place got no shot in the whole turn: now its picture is painted.
                scenes.paint(stanza, force=True)
            return narration
        except Exception:
            # Se qualcosa va storto a meta' turno, togliamo il turno incompleto:
            # una richiesta di strumento senza risposta renderebbe la storia non valida.
            del stanza.storia[inizio:]
            await stanza.live.drop()
            stanza.live = None
            raise
        finally:
            stanza.turn_system, stanza.master_turn_start = None, None
            stanza.paint_after_turn = False

    async def _chiama(self, stanza: Stanza, messaggi: list, live: LiveStory | None = None, **altro):
        modello = MODELLI.get(stanza.master, MODELLI["pieno"])
        # Se Claude rifiuta di rispondere, il server riprova con un altro modello.
        # Non tutti i modelli lo supportano: per gli altri non lo chiediamo.
        paracadute = ({"betas": ["server-side-fallback-2026-07-01"], "fallbacks": "default"}
                      if modello in CON_FALLBACK else {})
        parametri = dict(
            model=modello,
            max_tokens=16000,
            system=stanza.turn_system or sistema(stanza),
            tools=strumenti(stanza),
            messages=without_old_thinking(messaggi, stanza.master_turn_start),
            thinking={"type": "adaptive"},
            output_config={"effort": EFFORT},
            cache_control={"type": "ephemeral"},
            **paracadute,
            **altro,
        )
        if live is None:
            risposta = await self.client.beta.messages.create(**parametri)
        else:
            # Streaming: the words arrive while the model writes them, and every
            # complete sentence goes to the TV at once. The final message is the
            # same one create would return, so the rest of the turn does not change.
            async with self.client.beta.messages.stream(**parametri) as flusso:
                async for evento in flusso:
                    if evento.type == "content_block_start" and evento.content_block.type == "text":
                        live.begin_block()
                    elif evento.type == "content_block_delta" and evento.delta.type == "text_delta":
                        await live.add(evento.delta.text)
                risposta = await flusso.get_final_message()
        registra_costi(stanza, risposta.usage, modello)
        return risposta.stop_reason, [a_dizionario(b) for b in risposta.content]

    async def _giri(self, stanza: Stanza, notifica: Notifica) -> str:
        # Text held back until the end of the turn (see the ending below).
        held = ""
        stanza.shot_this_turn = False  # a new turn: no shot written yet (app/shots.py)
        for _ in range(MAX_GIRI_STRUMENTI):
            stop_reason, contenuto = await self._chiama(stanza, stanza.storia, live=stanza.live)
            stanza.storia.append({"role": "assistant", "content": contenuto})

            if stop_reason == "tool_use":
                testo = testo_di(contenuto)
                ending = any(b["type"] == "tool_use" and b["name"] == "concludi_avventura" for b in contenuto)
                if testo and ending:
                    # The ending: the model sometimes stops mid-sentence to call
                    # concludi_avventura ("...e la partita") and finishes after.
                    # We keep the two pieces together and show them as one epilogue.
                    # The live piece stays open too: the epilogue continues it on the TV.
                    held = join_text(held, testo)
                elif testo and stage.split(testo)[0]:
                    # Il testo scritto prima degli strumenti va subito sulla TV: e' il
                    # momento di tensione prima di un tiro ("si stacca una polvere gelata...").
                    # But first the TV finishes reading the previous one: no skipped paragraphs.
                    await stanza.wait_reading()
                    # The camera and key moment lines become directions (app/cues.py).
                    voce = stage.master_voice(testo)
                    # Already on the TV while it was written: same number, final text.
                    live = stanza.live.close()
                    if live is not None:
                        voce["live"] = live
                    stanza.start_reading(voce)
                    stanza.annota(voce)
                    await notifica({"tipo": "voce", "voce": voce})
                risultati = []
                for blocco in contenuto:
                    if blocco["type"] != "tool_use":
                        continue
                    if blocco["name"] in DICE_TOOLS and stanza.fight_began_this_turn:
                        # A fight never starts with dice: first the players see the place,
                        # the enemies and the map, then the initiative, in the next turn.
                        # The instructions said so, but on 7/12 the master rolled the
                        # rat's initiative right after the trapdoor opened.
                        risultati.append({"type": "tool_result", "tool_use_id": blocco["id"],
                                          "content": FIGHT_FIRST_TOLD, "is_error": True})
                        continue
                    if blocco["name"] in DICE_TOOLS:
                        # The dice appear only once the voice has finished the text before them.
                        await stanza.wait_reading()
                    try:
                        esito = await esegui_strumento(stanza, blocco["name"], blocco["input"], notifica)
                        risultati.append({"type": "tool_result", "tool_use_id": blocco["id"], "content": esito})
                    except TiroAnnullato:
                        raise  # la sessione si chiude: il turno si interrompe
                    except Exception as errore:  # lo diciamo a Claude, che puo' correggersi
                        risultati.append({
                            "type": "tool_result", "tool_use_id": blocco["id"],
                            "content": f"Errore: {errore}", "is_error": True,
                        })
                # Tutti i risultati in un unico messaggio, come chiede l'API.
                stanza.storia.append({"role": "user", "content": risultati})
                continue

            if stop_reason == "pause_turn":
                continue

            if stop_reason == "refusal":
                return join_text(held, "Il master si ferma un attimo e preferisce non proseguire su questa "
                                       "strada. Provate qualcos'altro.")

            return join_text(held, testo_di(contenuto))

        return join_text(held, "Il master si e' perso tra i dadi. Ripetete l'ultima azione, per favore.")

    async def risposta_json(self, stanza: Stanza, modello: str, istruzioni: str,
                            contenuto, schema: dict, max_tokens: int = 16000, effort: str = EFFORT) -> dict:
        """Una chiamata fuori dalla partita che deve restituire un JSON preciso.

        Usiamo gli "output strutturati" (output_config.format): l'API garantisce
        che il testo della risposta sia un JSON valido secondo lo schema. Rispetto
        a uno strumento obbligatorio hanno un vantaggio: si possono usare insieme
        al ragionamento (thinking), e Opus 5.5 non accetta strumenti obbligatori.
        """
        parametri = dict(
            model=modello,
            max_tokens=max_tokens,
            system=istruzioni,
            messages=[{"role": "user", "content": contenuto}],
            thinking={"type": "adaptive"},
            output_config={"effort": effort, "format": {"type": "json_schema", "schema": schema}},
        )
        if max_tokens > 16000:
            # Risposte lunghe (un'avventura intera): in streaming, cosi' la
            # connessione resta viva anche se ci vogliono alcuni minuti.
            async with self.client.beta.messages.stream(**parametri) as flusso:
                risposta = await flusso.get_final_message()
        else:
            risposta = await self.client.beta.messages.create(**parametri)
        registra_costi(stanza, risposta.usage, modello)
        if risposta.stop_reason == "refusal":
            raise RuntimeError("Il modello ha rifiutato la richiesta.")
        if risposta.stop_reason == "max_tokens":
            raise RuntimeError("La risposta e' stata tagliata: troppo lunga.")
        blocchi = [a_dizionario(b) for b in risposta.content]
        return json.loads(next(b["text"] for b in blocchi if b["type"] == "text"))

    async def crea_scheda(self, stanza: Stanza, scelte: dict, base: dict) -> dict:
        """Il master rifinisce la scheda di un personaggio nuovo.

        Una chiamata sola, fuori dalla storia della partita: e' un lavoro a parte.
        Con il master umano usiamo il modello economico: costa una frazione di centesimo.
        """
        modello = MODELLI.get(stanza.master, MODELLI["economico"])
        ambientazione = campagne.leggi_testo(stanza.campagna, "campagna.md")[:4000] + volunteer_for(stanza)
        richiesta = json.dumps({"scelte_del_giocatore": scelte, "scheda_di_base": base}, ensure_ascii=False)
        dal_master = await self.risposta_json(
            stanza, modello, f"{creazione.ISTRUZIONI_SCHEDA}\n\n# Ambientazione\n\n{ambientazione}",
            richiesta, creazione.SCHEMA_SCHEDA, max_tokens=8000)
        return creazione.unisci(base, dal_master)

    async def proponi_personaggio(self, stanza: Stanza, nome: str, idea: str) -> dict:
        """Dall'idea scritta dal giocatore, specie, classe e origine adatte.

        Come per la scheda, una chiamata a parte e piccola, quindi il modello
        economico quando il master della serata e' umano.
        """
        modello = MODELLI.get(stanza.master, MODELLI["economico"])
        ambientazione = campagne.leggi_testo(stanza.campagna, "campagna.md")[:3000] + volunteer_for(stanza)
        richiesta = f"Nome del personaggio: {nome or 'non ancora scelto'}\n\nCosa vorrebbe il giocatore:\n{idea}"
        proposta = await self.risposta_json(
            stanza, modello, f"{creazione.istruzioni_proposta()}\n\n# Ambientazione\n\n{ambientazione}",
            richiesta, creazione.schema_proposta(), max_tokens=4000)
        return creazione.controlla_proposta(proposta)

    async def riassunto(self, stanza: Stanza) -> str:
        """Chiede al master il riassunto della sessione, senza toccare la storia."""
        if not stanza.storia:
            return ""
        messaggi = [*stanza.storia, {"role": "user", "content": RICHIESTA_RIASSUNTO}]
        _, contenuto = await self._chiama(stanza, messaggi, tool_choice={"type": "none"})
        return testo_di(contenuto)


def without_old_thinking(messages: list, keep_from: int | None = None) -> list:
    """The conversation to send, without the reasoning of the turns already finished.

    Every thinking block carries a signature bound to the instructions (system)
    it was written with. Those instructions can change between one turn and the
    next (a new player, a new painted place, a server restart), and then the
    API refuses the whole request. The reasoning of a finished turn is not
    needed any more, so it does not travel. Only the turn in progress (from
    keep_from on) keeps it: in the middle of a tool call the API wants it back
    exactly as it was. Nothing is changed in the saved story.
    """
    keep_from = len(messages) if keep_from is None else keep_from
    sent = []
    for i, message in enumerate(messages):
        content = message.get("content")
        if i >= keep_from or message.get("role") != "assistant" or not isinstance(content, list):
            sent.append(message)
            continue
        kept = [b for b in content if b.get("type") not in ("thinking", "redacted_thinking")]
        # An answer made only of reasoning would be empty: the API does not accept it.
        sent.append({**message, "content": kept or [{"type": "text", "text": "..."}]})
    return sent


# What the master hears when a fight starts: no dice in this turn.
FIGHT_FIRST_TOLD = ("Il combattimento comincia adesso: in questo turno niente dadi, nemmeno "
                    "l'iniziativa. Se il gruppo e' in un luogo nuovo e non l'hai ancora fatto, usa "
                    "cambia_scena. Poi racconta il luogo e i nemici, chi sono, quanti e dove, e "
                    "chiudi con la riga Tocca a: la mappa compare quando hai finito. L'iniziativa "
                    "si tira nel turno dopo.")

# The tools that show dice on the screens: they wait for the voice.
DICE_TOOLS = {"chiedi_tiro", "tira_dado"}

# Words in the "Tocca a" line that mean "the first answer is enough".
FIRST_ANSWER_WORDS = ("chiunque", "il primo", "la prima", "uno di voi", "uno solo", "una sola")


def join_text(first: str, second: str) -> str:
    """Joins two pieces of narration. A sentence cut in half continues on the same line."""
    first, second = first.strip(), second.strip()
    if not first or not second:
        return first or second
    if first[-1] in ".!?…»\"'":
        return f"{first}\n\n{second}"
    return f"{first} {second}"


def separa_turno(testo: str, nomi: dict[str, str],
                 teams: dict[str, str] | None = None) -> tuple[str, list[str], str]:
    """Toglie dal racconto l'ultima riga "Tocca a: ..." e dice a chi tocca.

    nomi va dal nome del personaggio alla sua chiave. Restituisce il racconto
    pulito, le chiavi dei personaggi attesi (vuoto: chiunque puo' scrivere) e
    il modo di aspettarli: "all" (ognuno deve scrivere) o "first" (basta il primo).

    teams, when playing in teams, goes from the team name ("Squadra Rossa") to
    its key ("squadra:rossa"). A team is named by its full name or by its
    colour alone; "tutti" and "tutte" then mean all the teams, not every
    single character.
    """
    righe = testo.rstrip().split("\n")
    ultima = righe[-1].strip().strip("*_ ") if righe else ""
    if not ultima.lower().startswith("tocca a"):
        return testo, [], "all"
    pulito = "\n".join(righe[:-1]).rstrip()
    chi = ultima.split(":", 1)[-1].lower()
    mode = "first" if any(word in chi for word in FIRST_ANSWER_WORDS) else "all"
    attesi = []
    for nome, k in (teams or {}).items():
        colour = nome.lower().split()[-1]
        if re.search(rf"\b{re.escape(colour)}\b", chi):
            attesi.append(k)
    attesi += [k for nome, k in nomi.items() if nome.lower().split()[0] in chi]
    everyone = list(teams.values()) if teams else list(nomi.values())
    if "tutti" in chi or "tutte" in chi or (mode == "first" and not attesi):
        attesi = everyone
    if len(attesi) < 2:
        mode = "all"  # with one player the two modes are the same thing
    return pulito, attesi, mode


def testo_di(contenuto: list[dict]) -> str:
    return "\n\n".join(b["text"] for b in contenuto if b["type"] == "text").strip()


def registra_costi(stanza, usage, modello: str) -> None:
    """Somma i token usati e stima il costo della serata.

    Il costo si calcola chiamata per chiamata, con i prezzi del modello usato:
    cosi' resta giusto anche se a meta' serata si cambia master.
    """
    token = {
        "input": usage.input_tokens or 0,
        "scrittura_cache": getattr(usage, "cache_creation_input_tokens", 0) or 0,
        "lettura_cache": getattr(usage, "cache_read_input_tokens", 0) or 0,
        "output": usage.output_tokens or 0,
    }
    prezzi = PREZZI.get(modello, PREZZI["claude-opus-5-5"])
    c = stanza.costi
    for voce, quanti in token.items():
        c[voce] += quanti
    c["chiamate"] += 1
    c["dollari"] = round(c["dollari"] + sum(token[k] * prezzi[k] for k in prezzi) / 1_000_000, 4)
    log.info("Costi stanza %s: %s", stanza.codice, c)
