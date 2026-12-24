"""Le stanze della Locanda.

Una stanza e' una campagna aperta in questo momento. Ha un codice di quattro
lettere, la lista degli schermi collegati (la TV e i telefoni) e lo stato del
gioco. Lo stato viene salvato nella cartella della campagna, quindi se il
server si spegne la partita riprende da dove era rimasta.
"""

import asyncio
import logging
import random
import secrets
from dataclasses import dataclass, field

from app import ranges
from app import bots as bot_players, campagne, evening_comic, growth, gemini_voice, moments, scenes, shots, dadi, innkeeper, mappa as mappe, portraits, prologue, seasons, teams as squadre, voce as voce_google

# Lettere senza ambiguita' (niente I, O, L, che si confondono con 1 e 0).
ALFABETO_CODICI = "ABCDEFGHJKMNPQRSTUVWXYZ"
MAX_DIARIO = 200

# I temi grafici disponibili: chiave usata nel CSS e nome mostrato sulla TV.
TEMI = {
    "locanda": "La Locanda",
    "pergamena": "Pergamena",
    "luna": "Notte di luna",
    "bosco": "Bosco fatato",
    "marea": "Marea",
    "bordo": "Diario di bordo",
    "natale": "Natale",
}

# Chi legge ad alta voce il racconto del master sulla TV: nessuno (si legge e
# basta), la voce del browser (gratis) o quella di Google (a consumo, solo se
# nel file .env c'e' la sua chiave). Ogni campagna ricorda la sua scelta.
# The Gemini voice (app/gemini_voice.py) acts the story: a voice for the
# narrator and one for each character. It needs GEMINI_API_KEY.
VOCI = {
    "nessuna": "senza voce",
    "gratis": "voce gratis",
    "a_consumo": "voce Google",
    "gemini": "voce Gemini",
}
# The voices that cost: never in a game without AI.
PAID_VOICES = ("a_consumo", "gemini")

# How the TV shows the story, chosen in the game settings or with the "Vista"
# button in the corner, also during the game. The names are what the TV shows.
# How much the master tells (see STYLE_FOR_MASTER in app/master.py): the base is
# "variabile", rich only in new places and key moments, short for the rest.
STORY_STYLES = {
    "essenziale": "essenziale",
    "variabile": "variabile",
    "ricco": "ricco",
}

STORY_VIEWS = {
    "box": "riquadro",
    "cinema": "cinema",
    "diary": "diario",
}


def voci_disponibili() -> dict:
    ready = {"a_consumo": voce_google.disponibile(), "gemini": gemini_voice.available()}
    return {k: v for k, v in VOCI.items() if ready.get(k, True)}


log = logging.getLogger("locanda.stanze")

# Reading pace. While the TV reads a master text aloud, the dice wait. If the
# TV never says it has finished (tab closed, voice stuck), we stop waiting
# after a time estimated from the text: a few seconds for the voice to start,
# plus about ten characters per second, never more than two and a half minutes.
READING_START_S = 8.0
READING_CHARS_PER_S = 10.0
READING_MAX_S = 150.0


def reading_time(text: str) -> float:
    """How long the TV may take to read a text aloud, at most."""
    return min(READING_MAX_S, READING_START_S + len(text) / READING_CHARS_PER_S)


def _finished_event() -> asyncio.Event:
    event = asyncio.Event()
    event.set()  # at the start nothing is being read
    return event


class TiroAnnullato(Exception):
    """Il tiro chiesto dal master non serve piu' (per esempio: sessione chiusa)."""


def storia_coerente(storia: list) -> list:
    """Taglia la storia all'ultima risposta completa del master.

    La partita si salva anche a meta' di un turno (quando arriva un'azione mentre
    il master aspetta un dado). Se il server si spegne in quel momento, la storia
    salvata finisce con una richiesta di strumento senza risposta, che l'API
    rifiuterebbe. Ripartiamo dall'ultimo punto sicuro.
    """
    for i in range(len(storia) - 1, -1, -1):
        messaggio = storia[i]
        contenuto = messaggio["content"]
        usa_strumenti = isinstance(contenuto, list) and any(b.get("type") == "tool_use" for b in contenuto)
        if messaggio["role"] == "assistant" and not usa_strumenti:
            return storia[: i + 1]
    return []


def costi_vuoti() -> dict:
    # "dollari" is only the master (Claude). The other services have their own
    # lines, so the bill says who spent what: portraits and listening by Google
    # Gemini, the characters read by the Google voice.
    return {"input": 0, "scrittura_cache": 0, "lettura_cache": 0, "output": 0, "chiamate": 0, "dollari": 0.0,
            "caratteri_voce": 0, "ritratti": 0, "dollari_ritratti": 0.0, "ascolti": 0, "dollari_ascolto": 0.0,
            "scene": 0, "dollari_scene": 0.0, "dollari_voce": 0.0, "richieste_voce": 0}


@dataclass
class Stanza:
    codice: str
    campagna: str
    nome_campagna: str
    personaggi: dict
    sessione: int = 1
    diario: list = field(default_factory=list)
    scena: str = "La Locanda dei Viandanti"
    # L'immagine di sfondo sulla TV: un ambiente disegnato e il momento del giorno.
    ambiente: str = "locanda"
    momento: str = "notte"
    # Weather over the scene: the TV draws rain, snow or fog on top of the background.
    weather: str = "sereno"
    tema: str = "locanda"
    # Whether the theme was chosen on the TV. If not, the room follows the
    # season (see app/seasons.py): Christmas in December, the Locanda after.
    theme_chosen: bool = False
    # The master's name set by a special event (see app/events.py). Empty: the
    # default, Pieraldo the innkeeper when Claude is the master (app/innkeeper.py).
    master_name: str = ""
    voce: str = "gratis"
    # The Gemini voice of every character who has spoken: {"Mastro Oreste": "Algenib"}.
    # Chosen the first time they speak, kept for the whole campaign.
    npc_voices: dict = field(default_factory=dict)
    # I dadi: "virtuali" (li tira la Locanda) o "fisici" (dadi veri sul tavolo:
    # il giocatore scrive il numero uscito e la Locanda aggiunge i bonus).
    dadi: str = "virtuali"
    # How the TV shows the story: "box" (the scene on the whole screen and a
    # dialogue box at the bottom, like a role playing video game), "cinema"
    # (black bands and subtitles) or "diary" (the comic diary, as before).
    story_view: str = "box"
    # How much the master tells: "essenziale", "variabile" (the base) or "ricco".
    # Saved with the campaign, changeable during the game like the view.
    story_style: str = "variabile"
    # The picture of the place, painted by Google (see app/scenes.py): what is
    # shown ({"source", "file"}, or None for the drawn background), the tags of
    # the scene, its description, whether pictures may be painted, and whether
    # one is being painted now (not saved: a restart stops it).
    scene_image: dict | None = None
    scene_tags: dict | None = None
    scene_description: str = ""
    # The title of the scene the picture belongs to: a new title is a new
    # place, and gets a picture of its own even if its tags are the same.
    scene_title: str = ""
    # The shot on screen now ([scena: nome] in the story, app/shots.py) and
    # the place it belongs to: a new place puts the place's picture back.
    scene_shot: str | None = None
    scene_shot_place: str = ""
    # This master turn has a shot: cambia_scena does not paint the place (not saved).
    shot_this_turn: bool = False
    scene_ai: bool = True
    scene_pending: bool = False
    # A new place arrived while another picture was being painted: when that
    # one is done, this one is painted too (not saved).
    scene_queued: bool = False
    # The log of the evening for its comic page (app/evening_comic.py).
    scene_log: list = field(default_factory=list)
    connessioni: set = field(default_factory=set)
    # Quale personaggio usa ogni telefono collegato adesso, e chi ha premuto
    # "Inizia" in questa sessione (anche se ora ha il telefono spento).
    telefoni: dict = field(default_factory=dict)
    partecipanti: list = field(default_factory=list)
    # I personaggi creati dai telefoni in questa serata: solo questi si possono
    # ancora rifare. Non si salva.
    appena_creati: set = field(default_factory=set)
    # L'inizio della sessione: in quanti si gioca (lo sceglie la TV) e se il
    # master ha gia' aperto la storia. E se l'avventura e' arrivata alla fine.
    giocatori_attesi: int | None = None
    # Chi fa il master: "pieno", "economico" o "umano" (vedi app/master.py).
    master: str = "pieno"
    # Playing with AI or without (chosen at the door of the Locanda, see
    # set_ai): without AI nothing is paid for, the master is a person and the
    # voice is the browser's. ai_stash keeps the master and the voice chosen
    # for the games with AI, so the save still has them. Not saved: every
    # opening says again how this evening is played.
    ai: bool = True
    ai_stash: dict = field(default_factory=dict)
    # Il master ha chiamato concludi_avventura (qui c'e' il titolo): la fine si
    # mostra solo dopo il suo ultimo testo, non a meta' turno.
    fine_in_arrivo: str | None = None
    # Nelle campagne le avventure sono capitoli: qui quelle gia' concluse.
    avventure: list = field(default_factory=list)
    # I nemici in scena, mostrati sulla TV: nome, tipo, punti ferita.
    nemici: list = field(default_factory=list)
    # La mappa a quadretti del combattimento (vedi app/mappa.py), o None se non c'e'.
    # mappe_proprie: "si'" se il gruppo ha caricato le sue mappe e vuole usarle;
    # prossima_mappa: quale immagine usare al prossimo combattimento.
    mappa: dict | None = None
    mappe_proprie: bool = False
    prossima_mappa: int = 0
    # Quanto e' dura la partita: "facile", "media", "difficile", "molto_difficile".
    difficolta: str = "media"
    iniziata: bool = False
    conclusa: bool = False
    # The story told before the characters (see app/prologue.py): whether that
    # moment is over, and whether the story was really told or skipped.
    # prologue_writing: the master is writing it right now (not saved).
    prologue_done: bool = False
    prologue_told: bool = False
    prologue_writing: bool = False
    # Il tiro che il master ha chiesto a un giocatore, e la "promessa" che il
    # turno del master sta aspettando. Non si salvano: sono a meta' di un turno.
    tiro_atteso: dict | None = None
    attesa_tiro: asyncio.Future | None = None
    # Per il master: la conversazione con Claude, le novita' non ancora
    # raccontate, il turno in corso e i costi accumulati.
    storia: list = field(default_factory=list)
    # The master's instructions for the turn in progress, and where that turn starts
    # in storia. Not saved: they only live while the master is writing.
    turn_system: str | None = None
    master_turn_start: int | None = None
    # Lines for the diary that wait for the end of the master's turn (the experience
    # just gained): said before, they would give away what is still being told.
    turn_news: list = field(default_factory=list)
    # A new place of this turn waits for the end of the turn to be painted (see cambia_scena).
    paint_after_turn: bool = False
    # A fight began in this turn of the master: no dice until the next turn.
    fight_began_this_turn: bool = False
    novita: list = field(default_factory=list)
    master_al_lavoro: bool = False
    # Il turno dei giocatori: a chi ha chiesto il master (chiavi dei personaggi)
    # e chi di loro ha gia' scritto. Vuoto: chiunque puo' scrivere. Non si salva.
    attesi: list = field(default_factory=list)
    hanno_scritto: list = field(default_factory=list)
    # How the master waits for those players: "all" (everyone must write) or
    # "first" (the first answer is enough). Not saved.
    turn_mode: str = "all"
    # The TV screens connected now (not phones, not the human master's screen).
    tv_screens: set = field(default_factory=set)
    # Playing in teams (see app/teams.py): "single" (a phone each, up to five)
    # or "teams" (up to twenty people, one phone per team). people: how many
    # are playing, said on the TV; teams: who is in which team.
    play_mode: str = "single"
    people: int | None = None
    teams: list = field(default_factory=list)
    # The names written on the TV for the draw, one list per group that stays
    # together (saved, so a new draw starts from the same names).
    lineup: list = field(default_factory=list)
    # Which team every team phone belongs to (not saved, like telefoni).
    team_phones: dict = field(default_factory=dict)
    # How long the master waits for an answer or a roll before going on, in
    # seconds (0: forever). deadline: when the current wait ends, on the event
    # loop clock; turn_serial grows at every new turn, so an old timer knows
    # it is too late. Not saved.
    answer_seconds: int = 0
    deadline: float | None = None
    turn_serial: int = 0
    # Turn-based map: how many squares every pawn has already used in this
    # turn ("pg:ilda": 3, "nemico:Lupo": 6). A new turn starts from zero. Not saved.
    moved: dict = field(default_factory=dict)
    # A character's turn on the map has two moments (Andrea, 7/12): first the
    # pawn moves and stops ("Fermo qui"), then the action. halted: pawns that
    # stopped; acted: pawns whose turn is over (they wrote the action). The
    # movement comes back only when the master calls that pawn again after its
    # action, not at every message of the master. turn_start: where each pawn
    # was when its turn began, to tell the master how far it went; reported:
    # pawns whose move the master already knows. Not saved.
    halted: set = field(default_factory=set)
    acted: set = field(default_factory=set)
    turn_start: dict = field(default_factory=dict)
    reported: set = field(default_factory=set)
    # The map of a new fight waits for the innkeeper to finish telling how the
    # fight starts (and Gemini paints it meanwhile, app/battle_maps.py). Not saved.
    map_hidden: bool = False
    # The painted maps this room has used already (app/battle_maps.py). Not saved.
    used_maps: list = field(default_factory=list)
    # The master text the TV is reading aloud: its number, an event set when
    # the reading is over, and the moment we stop waiting anyway. Not saved.
    reading_id: int = 0
    reading_done: asyncio.Event = field(default_factory=_finished_event)
    reading_deadline: float = 0.0
    # The story written live (see app/story_stream.py): the number of the last
    # piece sent to the TV while being written, the piece itself (the voice
    # may read it before it is complete) and the LiveStory of the turn in
    # progress, if any. Not saved.
    story_serial: int = 0
    live_text: str = ""
    live: object = None
    turno_master: asyncio.Lock = field(default_factory=asyncio.Lock)
    costi: dict = field(default_factory=costi_vuoti)
    # A test with bot players (see app/bots.py): how it is going and its bill.
    # None in a real game. Not saved: after a restart the test is simply over.
    bots: dict | None = None
    # La chiave dello schermo del master umano: sta nel suo codice QR, e senza
    # non si vedono i segreti della storia. Nuova a ogni apertura, non si salva.
    chiave_master: str = field(default_factory=lambda: secrets.token_urlsafe(9))

    @classmethod
    def da_campagna(cls, codice: str, id_campagna: str) -> "Stanza":
        """Apre una campagna: parte dal salvataggio, se c'e', altrimenti dalle schede."""
        s = campagne.leggi_salvataggio(id_campagna)
        stanza = cls(
            codice=codice,
            campagna=id_campagna,
            nome_campagna=s.get("nome", id_campagna),
            personaggi=s.get("personaggi") or campagne.leggi_personaggi(id_campagna),
            sessione=s.get("sessione", 1),
            diario=s.get("diario", []),
            scena=s.get("scena", "La Locanda dei Viandanti"),
            ambiente=s.get("ambiente", "locanda"),
            mappa=s.get("mappa"),
            mappe_proprie=s.get("mappe_proprie", False),
            prossima_mappa=s.get("prossima_mappa", 0),
            momento=s.get("momento", "notte"),
            weather=s.get("weather", "sereno"),
            tema=s.get("tema", "locanda"),
            # Old saves have no theme_chosen: a theme other than the old
            # default ("locanda") was surely chosen by hand.
            theme_chosen=s.get("theme_chosen", s.get("tema", "locanda") != "locanda"),
            master_name=s.get("master_name", ""),
            voce=s.get("voce", "gratis"),
            npc_voices={str(k): str(v) for k, v in s["npc_voices"].items() if v in gemini_voice.CATALOGUE}
            if isinstance(s.get("npc_voices"), dict) else {},
            dadi=s.get("dadi", "virtuali"),
            story_view=s.get("story_view", "box") if s.get("story_view") in STORY_VIEWS else "box",
            story_style=s.get("story_style") if s.get("story_style") in STORY_STYLES else "variabile",
            scene_image=s.get("scene_image") if isinstance(s.get("scene_image"), dict) else None,
            scene_tags=s.get("scene_tags") if isinstance(s.get("scene_tags"), dict) else None,
            scene_description=str(s.get("scene_description", "")),
            scene_title=str(s.get("scene_title", "")),
            scene_shot=str(s["scene_shot"]) if s.get("scene_shot") else None,
            scene_shot_place=str(s.get("scene_shot_place", "")),
            scene_ai=bool(s.get("scene_ai", True)),
            scene_log=s.get("scene_log") if isinstance(s.get("scene_log"), list) else [],
            storia=storia_coerente(s.get("storia", [])),
            novita=s.get("novita", []),
            partecipanti=s.get("partecipanti", []),
            giocatori_attesi=s.get("giocatori_attesi"),
            master=s.get("master", "pieno"),
            difficolta=s.get("difficolta", "media"),
            iniziata=s.get("iniziata", False),
            conclusa=s.get("conclusa", False),
            prologue_done=s.get("prologue_done", False),
            prologue_told=s.get("prologue_told", False),
            avventure=s.get("avventure", []),
            nemici=s.get("nemici", []),
            play_mode=s.get("play_mode", "single"),
            people=s.get("people"),
            teams=s.get("teams", []),
            lineup=s.get("lineup", []),
            answer_seconds=s.get("answer_seconds", 0),
            costi={**costi_vuoti(), **s.get("costi", {})},
        )
        if not stanza.theme_chosen or stanza.tema not in TEMI:
            stanza.tema = seasons.default_theme()
            stanza.theme_chosen = False
        if stanza.voce not in voci_disponibili():
            stanza.voce = "gratis"
        return stanza

    def ricarica(self) -> None:
        """Rilegge la partita dalla cartella, tenendo codice e schermi collegati.

        Serve a ricominciare la demo da capo senza cambiare codice: la TV e i
        telefoni restano collegati e ricevono subito lo stato nuovo.
        """
        nuova = Stanza.da_campagna(self.codice, self.campagna)
        for campo in ("nome_campagna", "personaggi", "sessione", "diario", "scena", "ambiente", "momento", "weather",
                      "mappa", "mappe_proprie", "prossima_mappa", "tema", "theme_chosen", "master_name", "voce", "npc_voices", "dadi",
                      "story_view", "story_style", "scene_image", "scene_tags", "scene_description", "scene_title", "scene_shot", "scene_shot_place", "scene_ai", "scene_log", "storia", "novita", "partecipanti", "giocatori_attesi", "master", "difficolta", "iniziata",
                      "conclusa", "prologue_done", "prologue_told", "avventure", "nemici", "costi",
                      "play_mode", "people", "teams", "lineup", "answer_seconds"):
            setattr(self, campo, getattr(nuova, campo))
        if not self.ai:
            # The save has the choices for the games with AI: without AI they go aside again.
            self.ai = True
            self.set_ai(False)

    def siede(self, personaggio: str) -> bool:
        """Segna che un personaggio gioca (ha premuto Inizia). True se e' nuovo."""
        if personaggio in self.partecipanti:
            return False
        self.partecipanti.append(personaggio)
        return True

    # I tiri chiesti ai giocatori ------------------------------------------

    def apri_tiro(self, richiesta: dict) -> asyncio.Future:
        """Il master chiede un tiro: restituisce una promessa da aspettare.

        Un asyncio.Future e' un valore che arrivera' piu' tardi. Il turno del
        master lo aspetta con await; quando il giocatore preme il pulsante,
        chiudi_tiro() ci mette dentro il risultato e il turno riparte.
        """
        self.annulla_tiro()
        self.tiro_atteso = richiesta
        self.attesa_tiro = asyncio.get_running_loop().create_future()
        return self.attesa_tiro

    def chiudi_tiro(self, tutti: bool = False, valore: int | None = None) -> dict | None:
        """Tira un dado del tiro richiesto; all'ultimo dado sveglia il master.

        Se il master chiede piu' dadi (per esempio tre d4 per il dardo
        incantato), il giocatore li tira uno alla volta: ogni tocco aggiunge un
        dado a tiri_fatti. Solo quando ci sono tutti si somma il modificatore e
        il turno del master riparte. Con tutti=True (la TV che tira al posto di
        un telefono spento) si tirano insieme quelli che mancano.

        Restituisce la voce del diario a tiro finito, None se mancano dadi.
        """
        richiesta, attesa = self.tiro_atteso, self.attesa_tiro
        if richiesta is None or attesa is None or attesa.done():
            return None
        fatti = richiesta.setdefault("tiri_fatti", [])
        mancano = richiesta["numero"] - len(fatti)
        if valore is not None and not tutti:
            # Un dado vero: il numero lo ha scritto il giocatore, gia' controllato.
            fatti.append(valore)
        else:
            fatti.extend(dadi.tira(richiesta["facce"], numero=mancano if tutti else 1)["tiri"])
        if len(fatti) < richiesta["numero"]:
            return None
        risultato = {
            "facce": richiesta["facce"], "numero": richiesta["numero"], "tiri": fatti,
            "tiro": sum(fatti), "modificatore": richiesta["modificatore"],
            "totale": sum(fatti) + richiesta["modificatore"],
        }
        voce = {"tipo": "dado", "autore": richiesta["nome"], "motivo": richiesta["motivo"],
                "risultato": risultato, "cd": richiesta["cd"]}
        self.annota(voce)
        self.tiro_atteso = self.attesa_tiro = None
        attesa.set_result(risultato)
        return voce

    def annulla_tiro(self) -> None:
        if self.attesa_tiro is not None and not self.attesa_tiro.done():
            self.attesa_tiro.set_exception(TiroAnnullato())
        self.tiro_atteso = self.attesa_tiro = None
        # The session is closing: nobody needs to wait for the voice anymore.
        self.reading_done.set()

    # Reading pace -----------------------------------------------------------

    def start_reading(self, entry: dict) -> None:
        """A master text is about to reach the TV: from now on, dice wait for it.

        Only if someone will actually read it aloud: voice on and a TV
        connected. The entry gets a reading_id that the TV sends back with
        "letto" when its narrator has finished.
        """
        if self.voce == "nessuna" or not self.tv_screens:
            return
        self.reading_id += 1
        entry["reading_id"] = self.reading_id
        self.reading_done.clear()
        self.reading_deadline = asyncio.get_running_loop().time() + reading_time(entry.get("testo", ""))

    def finish_reading(self, reading_id) -> None:
        """The TV says it finished reading. Old or unknown numbers are ignored."""
        if reading_id == self.reading_id:
            self.reading_done.set()

    async def wait_reading(self) -> None:
        """Waits until the TV has finished reading the last master text, if any."""
        if self.reading_done.is_set():
            return
        left = self.reading_deadline - asyncio.get_running_loop().time()
        try:
            await asyncio.wait_for(self.reading_done.wait(), max(0.0, left))
        except asyncio.TimeoutError:
            log.info("Stanza %s: the TV did not confirm the reading, moving on.", self.codice)
            self.reading_done.set()

    def salva(self) -> None:
        campagne.scrivi_salvataggio(self.campagna, {
            "nome": self.nome_campagna,
            "sessione": self.sessione,
            "scena": self.scena,
            "ambiente": self.ambiente,
            "momento": self.momento,
            "weather": self.weather,
            "tema": self.tema,
            "theme_chosen": self.theme_chosen,
            "master_name": self.master_name,
            "voce": self.ai_stash.get("voce", self.voce) if not self.ai and self.voce == "gratis" else self.voce,
            "npc_voices": self.npc_voices,
            "dadi": self.dadi,
            "story_view": self.story_view,
            "story_style": self.story_style,
            "scene_image": self.scene_image,
            "scene_tags": self.scene_tags,
            "scene_description": self.scene_description,
            "scene_title": self.scene_title,
            "scene_shot": self.scene_shot,
            "scene_shot_place": self.scene_shot_place,
            "scene_ai": self.scene_ai,
            "scene_log": self.scene_log,
            "personaggi": self.personaggi,
            "diario": self.diario,
            "storia": self.storia,
            "novita": self.novita,
            "partecipanti": self.partecipanti,
            "giocatori_attesi": self.giocatori_attesi,
            "master": self.master if self.ai else self.ai_stash.get("master", self.master),
            "difficolta": self.difficolta,
            "iniziata": self.iniziata,
            "conclusa": self.conclusa,
            "prologue_done": self.prologue_done,
            "prologue_told": self.prologue_told,
            "avventure": self.avventure,
            "nemici": self.nemici,
            "play_mode": self.play_mode,
            "people": self.people,
            "teams": self.teams,
            "lineup": self.lineup,
            "answer_seconds": self.answer_seconds,
            "mappa": self.mappa,
            "mappe_proprie": self.mappe_proprie,
            "prossima_mappa": self.prossima_mappa,
            "costi": self.costi,
        })

    def set_ai(self, on: bool) -> None:
        """Plays this evening with AI or without.

        Without AI the master is a person and the voice is the browser's (the
        Google voice is paid by the character). What was chosen for the games
        with AI is kept aside and comes back when AI comes back, and the save
        keeps it in the meantime: switching AI off for one evening does not
        change the campaign.
        """
        if on == self.ai:
            return
        if on:
            self.master = self.ai_stash.get("master", self.master)
            if self.voce == "gratis":
                self.voce = self.ai_stash.get("voce", self.voce)
            if self.voce not in voci_disponibili():
                self.voce = "gratis"
            self.ai_stash = {}
        else:
            self.ai_stash = {"master": self.master, "voce": self.voce}
            self.master = "umano"
            if self.voce in PAID_VOICES:
                self.voce = "gratis"
        self.ai = on

    def voices(self) -> dict:
        """The voices this room may use: without AI never the paid one."""
        return {k: v for k, v in voci_disponibili().items() if self.ai or k not in PAID_VOICES}

    def scene_picture(self) -> str | None:
        path = scenes.file_of(self.campagna, self.scene_image)
        return f"/api/stanze/{self.codice}/scena?v={path.stem}" if path else None

    def stato(self) -> dict:
        """Quello che ogni schermo deve sapere per disegnarsi da zero."""
        return {
            "codice": self.codice,
            "campagna": self.nome_campagna,
            "sessione": self.sessione,
            "scena": self.scena,
            "ambiente": self.ambiente,
            "momento": self.momento,
            "weather": self.weather,
            "personaggi": self.personaggi,
            # Level, experience, slots: worked out from the sheets (app/growth.py).
            "crescita": {k: growth.view(p) for k, p in self.personaggi.items()},
            "al_tavolo": self.partecipanti,
            "giocatori_attesi": self.giocatori_attesi,
            "master": self.master,
            "difficolta": self.difficolta,
            "iniziata": self.iniziata,
            "conclusa": self.conclusa,
            # The story phase: before choosing the characters the TV tells the
            # story, and the phones wait. Only if there is a story to tell.
            "story_phase": self.story_phase(),
            # First how many are playing, then the innkeeper tells the story;
            # after it (prologue_heard) the TV asks who volunteers.
            "count_chosen": prologue.count_chosen(self),
            "prologue_heard": self.prologue_done and self.prologue_told,
            "prologue": prologue.read(self.campagna) if prologue.still_to_tell(self) else None,
            "prologue_writing": self.prologue_writing,
            "avventure": self.avventure,
            "nemici": self.nemici,
            "mappa": self.vista_mappa(),
            "tiro_atteso": self.tiro_atteso,
            "diario": self.diario,
            "master_al_lavoro": self.master_al_lavoro,
            "attesi": self.attesi,
            "hanno_scritto": self.hanno_scritto,
            "turn_mode": self.turn_mode,
            "play_mode": self.play_mode,
            "people": self.people,
            "teams": self.teams,
            "lineup": self.lineup,
            "answer_seconds": self.answer_seconds,
            # Seconds left to answer or roll, or None: the screens count down by themselves.
            "countdown": self.countdown(),
            "tema": self.tema,
            "temi": TEMI,
            # Pieraldo by default when Claude is the master (see app/innkeeper.py).
            "master_name": innkeeper.name_of(self),
            "voce": self.voce,
            "dadi": self.dadi,
            "story_view": self.story_view,
            "story_views": STORY_VIEWS,
            "story_style": self.story_style,
            "story_styles": STORY_STYLES,
            # The picture of the place: an address that changes with the file.
            "scene_picture": self.scene_picture(),
            "scene_ai": self.scene_ai,
            "scene_ai_possible": self.ai and scenes.can_generate(),
            "scene_pending": self.scene_pending,
            "scene_variants": scenes.variants(self.scene_tags) if self.scene_tags else 0,
            # The shots ready for this story, and the one on screen (app/shots.py).
            "shots": shots.versions(self.campagna),
            "scene_shot": self.scene_shot if self.scene_shot_place == self.scena else None,
            # The demo ends with the innkeeper's goodbye on the TV.
            "is_demo": self.campagna == campagne.ID_DEMO,
            # Sunset or night laid over a daylight picture (app/scenes.py, tint).
            "scene_tint": scenes.tint(self.scene_image, self.scene_tags),
            "voci": self.voices(),
            # The cast of the Gemini voice: the narrator, the catalogue, who has which voice.
            "npc_voices": self.npc_voices,
            "voice_cast": {"narrator": gemini_voice.narrator_voice(), "catalogue": gemini_voice.CATALOGUE,
                           "male": list(gemini_voice.MALE_VOICES), "female": list(gemini_voice.FEMALE_VOICES)},
            "bots": bot_players.public(self.bots, self.costi),
            # The names that have a portrait image; the others are drawn by the TV.
            "portraits": portraits.versions(self.campagna),
            # The key moments that have an image ready (app/moments.py).
            "moments": moments.versions(self.campagna),
            "portraits_can_generate": self.ai and portraits.api_key() is not None,
            # Played with AI or without (chosen at the door): the screens hide what costs.
            "ai": self.ai,
        }

    def countdown(self) -> int | None:
        if self.deadline is None:
            return None
        return max(0, round(self.deadline - asyncio.get_running_loop().time()))

    def new_turn(self, attesi: list | None = None, mode: str = "all") -> None:
        """Whose turn it is now. Every new turn makes the old timers useless."""
        self.attesi, self.hanno_scritto, self.turn_mode = list(attesi or []), [], mode
        self.deadline = None
        self.turn_serial += 1
        # The enemies move once for every answer of the master, as before.
        self.moved = {k: v for k, v in self.moved.items() if not k.startswith("nemico:")}
        # A character gets its movement back when its own turn starts again:
        # called by the master after its last action (or for the first time).
        for key in self.pawns_of(self.attesi):
            pawn = f"pg:{key}"
            if pawn in self.acted or pawn not in self.turn_start:
                self.moved.pop(pawn, None)
                self.acted.discard(pawn)
                self.halted.discard(pawn)
                self.reported.discard(pawn)
                self.turn_start[pawn] = self._position(pawn)

    # The turn-based map -----------------------------------------------------
    # With Claude as master, a pawn moves only in its turn, at most its speed
    # in a turn, and stays still after its action until the next turn. With
    # the human master the pawns move freely: he keeps the turns himself.

    def turn_based(self) -> bool:
        return self.master != "umano"

    def my_turn(self, key: str) -> bool:
        """Whether a character may act (and move) now: asked by the master, and not done yet."""
        team = squadre.team_of(self.teams, key) if self.play_mode == "teams" else None
        mine = {key} | ({squadre.actor(team)} if team else set())
        if mine & set(self.hanno_scritto):
            return False
        return not self.attesi or bool(mine & set(self.attesi))

    def pawns_of(self, keys: list) -> list[str]:
        """The characters behind some turn keys: a team stands for all its members."""
        found = []
        for key in keys:
            if str(key).startswith("squadra:"):
                team = squadre.find(self.teams, str(key).split(":", 1)[1])
                found += list(team["membri"]) if team else []
            elif key in self.personaggi:
                found.append(key)
        return found

    def _position(self, pawn: str) -> tuple[int, int] | None:
        if self.mappa is None or pawn not in self.mappa["pedine"]:
            return None
        p = self.mappa["pedine"][pawn]
        return p["x"], p["y"]

    def movement_left(self, key: str) -> int:
        """How many squares a character may still walk now. Without turns: a whole move."""
        speed = mappe.velocita(self.personaggi[key])
        if not self.turn_based():
            return speed
        # Nobody called (the master is thinking, or nobody's turn): every pawn stays still.
        if not self.attesi or not self.my_turn(key):
            return 0
        pawn = f"pg:{key}"
        if pawn in self.halted or pawn in self.acted:
            return 0
        return max(0, speed - self.moved.get(pawn, 0))

    def move_character(self, key: str, x: int, y: int) -> None:
        """A player moves their pawn: checked against the turn and the movement left."""
        left = self.movement_left(key)
        if left <= 0:
            raise ValueError("Non e' il tuo turno per muoverti.")
        pawn = f"pg:{key}"
        self.turn_start.setdefault(pawn, self._position(pawn))
        cost = mappe.muovi(self.mappa, pawn, x, y, left)
        if self.turn_based():
            self.moved[pawn] = self.moved.get(pawn, 0) + cost

    def movement_report(self, key: str) -> str | None:
        """For the master, once per turn: how far a pawn went and what is around it now."""
        pawn = f"pg:{key}"
        if self.mappa is None or not self.turn_based() or pawn in self.reported:
            return None
        if not self.moved.get(pawn):
            return None
        self.reported.add(pawn)
        nome = self.personaggi[key]["nome"]
        metri = self.moved[pawn] * mappe.METRI_PER_QUADRETTO
        return f"[Mappa] {nome} si e' spostato di {metri:g} metri. " + " ".join(
            mappe.surroundings(self.mappa, pawn, self.pawn_names()))

    def halt(self, key: str) -> str | None:
        """ "Fermo qui": the pawn stays where it is for this turn. Returns the line for the master."""
        if self.mappa is None or not self.turn_based():
            return None
        pawns = [key] if key in self.personaggi else self.pawns_of([key])
        for k in pawns:
            self.halted.add(f"pg:{k}")
        lines = [line for k in pawns if (line := self.movement_report(k))]
        return "\n".join(lines) or None

    def close_turn(self, key: str) -> list[str]:
        """An action was written: the pawns of that turn stop until they are called again.

        Returns what the master must know about their moves, before the action."""
        if self.mappa is None or not self.turn_based():
            return []
        pawns = [key] if key in self.personaggi else self.pawns_of([key])
        lines = [line for k in pawns if (line := self.movement_report(k))]
        for k in pawns:
            self.acted.add(f"pg:{k}")
        return lines

    def pawn_names(self) -> dict:
        nomi = {f"pg:{k}": p["nome"] for k, p in self.personaggi.items()}
        return nomi | {f"nemico:{n['nome']}": n["nome"] for n in self.nemici}

    def in_words(self, key: str) -> str:
        """Who the master is waiting for, in words: a character or a team."""
        return squadre.who(self.teams, self.personaggi, key)

    def story_phase(self) -> bool:
        """True while the TV tells the story and the characters must wait."""
        if not prologue.still_to_tell(self):
            return False
        return self.prologue_writing or bool(prologue.read(self.campagna))

    def chi_al_tavolo(self) -> list[str]:
        return [k for k in self.partecipanti if k in self.personaggi] or list(self.personaggi)

    def new_fight(self) -> None:
        """A fight starts or ends: nobody has moved, stopped or acted on the map yet."""
        self.moved, self.turn_start = {}, {}
        self.halted, self.acted, self.reported = set(), set(), set()
        self.map_hidden = False

    def apri_mappa(self, immagine: str | None = None) -> None:
        """Una mappa nuova per il combattimento: generata dall'ambiente, o un'immagine del gruppo."""
        self.mappa = mappe.nuova(self.ambiente, f"{self.scena}|{len(self.diario)}", immagine)
        self.allinea_mappa()

    def allinea_mappa(self) -> None:
        if self.mappa is not None:
            mappe.allinea(self.mappa, self.personaggi, self.chi_al_tavolo(), self.nemici)

    def vista_mappa(self) -> dict | None:
        """La mappa per gli schermi: griglia, pedine, e quanti quadretti fa ogni personaggio."""
        if self.mappa is None:
            return None
        self.allinea_mappa()
        immagine = self.mappa.get("immagine")
        dipinta = self.mappa.get("dipinta")
        return {
            "griglia": self.mappa["griglia"],
            "ambiente": self.mappa.get("ambiente", self.ambiente),
            "immagine": (f"/api/mappe-dipinte/{dipinta}" if dipinta else
                         f"/api/stanze/{self.codice}/mappe/{immagine}" if immagine else None),
            "pedine": self.mappa["pedine"],
            "velocita": {k: mappe.velocita(p) for k, p in self.personaggi.items()},
            # Turn-based: the squares each character may still walk now (zero:
            # not their turn, or movement used up) and whose turn it is.
            "a_turni": self.turn_based(),
            "rimasti": {k: self.movement_left(k) for k in self.chi_al_tavolo() if k in self.personaggi},
            "di_turno": [f"pg:{k}" for k in self.chi_al_tavolo() if self.turn_based() and self.attesi
                         and self.my_turn(k)],
            # The battle cards of every character, with the ranges of the 2024 rules (app/ranges.py).
            "azioni": {k: ranges.actions_for(self.personaggi[k]) for k in self.chi_al_tavolo()
                       if k in self.personaggi},
            # Who pressed "Fermo qui" or already acted: the phone shows the pawn as stopped.
            "fermi": sorted(self.halted | self.acted),
            # The innkeeper is still telling how the fight starts: the screens wait.
            "nascosta": self.map_hidden,
        }

    def annota(self, voce: dict) -> None:
        if self.iniziata:
            evening_comic.note(self, voce)
        # A key moment without its image: Gemini paints it (app/moments.py).
        if voce.get("tipo") == "master" and voce.get("cues"):
            moments.paint_missing(self, voce["testo"], voce["cues"], complete=True)
            shots.on_story(self, voce["testo"], voce["cues"], complete=True)
        self.diario.append(voce)
        del self.diario[:-MAX_DIARIO]

    async def trasmetti(self, messaggio: dict) -> None:
        """Manda un messaggio a tutti gli schermi collegati alla stanza."""
        for ws in list(self.connessioni):
            try:
                await ws.send_json(messaggio)
            except Exception:
                # Lo schermo si e' scollegato nel frattempo: lo togliamo.
                self.connessioni.discard(ws)


class Locanda:
    """L'elenco di tutte le stanze aperte."""

    def __init__(self) -> None:
        self.stanze: dict[str, Stanza] = {}

    def apri(self, id_campagna: str) -> Stanza:
        """Apre la stanza di una campagna. Se e' gia' aperta, restituisce quella."""
        for stanza in self.stanze.values():
            if stanza.campagna == id_campagna:
                return stanza
        while True:
            codice = "".join(random.choices(ALFABETO_CODICI, k=4))
            if codice not in self.stanze:
                break
        stanza = Stanza.da_campagna(codice, id_campagna)
        self.stanze[codice] = stanza
        return stanza

    def trova(self, codice: str) -> Stanza | None:
        return self.stanze.get(codice.upper())
