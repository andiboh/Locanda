"""Avventure scritte dal master: su misura dagli spunti, o importate.

Due modi di avere un'avventura che non e' nel catalogo:

- **Su misura**: i giocatori danno qualche spunto ("un villaggio di pescatori, una
  nave fantasma, pochi combattimenti") e il master scrive una campagna intera.
- **Importata**: si incolla il testo di un'avventura trovata, o si carica il suo
  PDF, e il master la riscrive nel formato della Locanda.

In entrambi i casi il risultato e' un campagna.md come quelli del catalogo:
ambientazione, indicazioni per il master, la prima avventura divisa in scene con
le classi difficolta' e le statistiche dei nemici, i ganci, la prima scena. Il
formato lo impara da un esempio vero del catalogo, passato nelle istruzioni.
"""

from app import campagne

# I limiti dell'API: un PDF fino a trentadue megabyte e seicento pagine. Restiamo
# un po' sotto, per lasciare spazio al resto della richiesta.
MAX_PDF_BYTE = 24 * 1024 * 1024
MAX_TESTO = 400_000

SCHEMA_CAMPAGNA = {
    "type": "object",
    "properties": {
        "titolo": {"type": "string"},
        "descrizione": {"type": "string"},
        "per_chi": {"type": "string"},
        "campagna": {"type": "string"},
    },
    "required": ["titolo", "descrizione", "per_chi", "campagna"],
    "additionalProperties": False,
}

ISTRUZIONI_COMUNI = """Sei il master della Locanda dei Viandanti, una webapp per giocare a Dungeons \
and Dragons quinta edizione, regole 2024, in italiano, attorno a una TV. Devi preparare il file \
campagna.md di una campagna nuova: e' il documento che il master leggera' a ogni turno di gioco.

Rispondi in JSON con:
- titolo: il nome dell'ambientazione, breve;
- descrizione: una frase che la presenta;
- per_chi: una frase su che tipo di gioco offre (esplorazione, mistero, combattimenti, toni);
- campagna: il testo completo di campagna.md, in Markdown, con le stesse sezioni dell'esempio \
qui sotto: Ambientazione (con luoghi e personaggi non giocanti importanti), Indicazioni per il \
master, La prima avventura (divisa in scene numerate, con classi difficolta' delle prove, \
statistiche dei nemici e almeno due modi di risolvere il finale), Ganci per le avventure \
successive, Prossima scena.

Regole di scrittura:
- Italiano pulito. Nei testi i numeri in parole ("classe difficolta' dodici"), i dadi come 1d8+2.
- Nemici con classe armatura, punti ferita, bonus a colpire e danni, calibrati sul primo livello.
- La prima avventura deve stare in una o due serate. Le scene devono lasciare scelte vere.
- Non scrivere le schede dei personaggi giocanti: sono in un file a parte.
{personaggi}

# Esempio di campagna.md, per il formato

{esempio}"""

PERSONAGGI_NUOVI = """- I personaggi li creano i giocatori. Nelle Indicazioni per il master scrivi come \
intrecciare con l'ambientazione la storia di personaggi che ancora non conosci."""
PERSONAGGI_PRONTI = """- I personaggi sono quelli pronti della Locanda: {nomi}. Nelle Indicazioni per \
il master suggerisci come legarli all'ambientazione."""

RICHIESTA_SU_MISURA = """Scrivi una campagna nuova, originale, partendo da questi spunti dei giocatori. \
Rispetta tutto quello che chiedono; dove non dicono nulla, scegli tu, in modo coerente.

Spunti dei giocatori:
{spunti}"""

RICHIESTA_IMPORTA = """Qui sopra c'e' un'avventura trovata dai giocatori. Riscrivila nel formato della \
Locanda, senza perdere nulla di importante: trama, luoghi, personaggi non giocanti, segreti, \
scene, prove, nemici e tesori. Se l'avventura e' per un altro livello o un'altra edizione, \
adattala al primo livello e alle regole 2024. Se e' in un'altra lingua, traducila in italiano. \
Se e' lunga, tieni la prima parte come prima avventura e metti il resto nei ganci, abbastanza \
dettagliato da poterlo giocare dopo.{note}"""


PERSONAGGI_PROPRI = """- I personaggi sono quelli della campagna dei giocatori, con il loro livello: le \
schede sono in un file a parte. Nelle Indicazioni per il master ricorda chi sono, per nome, e i \
fili della loro storia che la campagna ha lasciato aperti."""


def istruzioni(personaggi: str) -> str:
    """personaggi: "pronti" (quelli della Locanda), "nuovi" (li creano i giocatori)
    o "propri" (quelli di una campagna gia' in corso)."""
    esempio = (campagne.CARTELLA_AMBIENTAZIONI / "miniere-di-ferrobruno" / "campagna.md").read_text(encoding="utf-8")
    if personaggi == "pronti":
        nomi = ", ".join(p["nome"] for p in campagne.personaggi_demo().values())
        testo = PERSONAGGI_PRONTI.format(nomi=nomi)
    elif personaggi == "propri":
        testo = PERSONAGGI_PROPRI
    else:
        testo = PERSONAGGI_NUOVI
    return ISTRUZIONI_COMUNI.format(personaggi=testo, esempio=esempio)


def contenuto_su_misura(spunti: str) -> str:
    spunti = spunti.strip()
    if len(spunti) < 3:
        raise ValueError("Scrivete almeno qualche spunto per il master")
    return RICHIESTA_SU_MISURA.format(spunti=spunti[:4000])


def blocchi_materiale(testo: str = "", pdf_base64: str = "", etichetta: str = "avventura") -> list:
    """Il PDF come documento e il testo tra due etichette, pronti per il master."""
    blocchi = []
    if pdf_base64:
        # La lunghezza in base64 e' circa quattro terzi di quella vera.
        if len(pdf_base64) * 3 // 4 > MAX_PDF_BYTE:
            raise ValueError("Il PDF e' troppo grande: al massimo ventiquattro megabyte")
        blocchi.append({"type": "document",
                        "source": {"type": "base64", "media_type": "application/pdf", "data": pdf_base64}})
    if testo.strip():
        if len(testo) > MAX_TESTO:
            raise ValueError("Il testo e' troppo lungo: provate a caricarne solo una parte")
        blocchi.append({"type": "text", "text": f"<{etichetta}>\n{testo.strip()}\n</{etichetta}>"})
    return blocchi


def contenuto_importato(testo: str = "", pdf_base64: str = "", note: str = "") -> list:
    """Il messaggio per il master: il PDF come documento, o il testo, poi la richiesta."""
    blocchi = blocchi_materiale(testo, pdf_base64)
    if not blocchi:
        raise ValueError("Incollate il testo dell'avventura o caricate il suo PDF")
    note = note.strip()
    extra = f"\n\nNote dei giocatori: {note[:2000]}" if note else ""
    blocchi.append({"type": "text", "text": RICHIESTA_IMPORTA.format(note=extra)})
    return blocchi


# Una campagna gia' in corso, magari da mesi, con un master umano --------------
#
# Si porta tutto quello che c'e': gli appunti o il modulo del master, il racconto
# di cosa e' successo finora e le schede dei personaggi. Il master Claude ne fa
# tre cose: il campagna.md (che riparte da dove eravate), i riassunti delle
# serate passate e le schede nel formato della Locanda.

SCHEMA_CAMPAGNA_IN_CORSO = {
    **SCHEMA_CAMPAGNA,
    "properties": {**SCHEMA_CAMPAGNA["properties"], "riassunti": {"type": "string"}},
    "required": [*SCHEMA_CAMPAGNA["required"], "riassunti"],
}

RICHIESTA_IN_CORSO = """Qui sopra c'e' il materiale di una campagna che i giocatori stanno gia' \
giocando, con un loro master: i suoi appunti o il modulo che usa, e il racconto di cosa e' successo \
finora. Da adesso la giocheranno alla Locanda. Scrivi:

- campagna: il campagna.md, che non ricomincia da capo. Ambientazione, luoghi e personaggi non \
giocanti come sono nel materiale, con i segreti che i giocatori non conoscono ancora. Al posto della \
"prima avventura" metti la parte di storia che stanno vivendo adesso, divisa in scene, da dove si \
sono fermati. Calibra prove e nemici sul livello dei personaggi, non sul primo. In Prossima scena, \
il punto esatto in cui riprendere.
- riassunti: in Markdown, cosa e' successo finora, una sezione per serata o per capitolo, con \
titoli come "## Sessione uno". Solo quello che i giocatori sanno: niente segreti.
Non inventare quello che non c'e': dove il materiale tace, lascia spazio al master.{note}"""


def contenuto_in_corso(testo: str = "", pdf_base64: str = "", finora: str = "", note: str = "") -> list:
    blocchi = blocchi_materiale(testo, pdf_base64, "materiale_del_master")
    if finora.strip():
        blocchi.append({"type": "text", "text": f"<finora>\n{finora.strip()[:MAX_TESTO]}\n</finora>"})
    if not blocchi:
        raise ValueError("Caricate gli appunti del master o raccontate cosa e' successo finora")
    note = note.strip()
    extra = f"\n\nNote dei giocatori: {note[:2000]}" if note else ""
    blocchi.append({"type": "text", "text": RICHIESTA_IN_CORSO.format(note=extra)})
    return blocchi


# Le schede si caricano come PDF o foto: per il master sono documenti e immagini.
TIPI_SCHEDA = {"application/pdf": "document", "image/jpeg": "image", "image/png": "image",
               "image/webp": "image", "image/gif": "image"}
MAX_SCHEDE = 8
MAX_SCHEDE_BYTE = 20 * 1024 * 1024


def contenuto_schede(schede: list[dict]) -> list:
    """Il messaggio per trascrivere le schede: ogni file come documento o immagine."""
    if len(schede) > MAX_SCHEDE:
        raise ValueError("Al massimo otto file di schede")
    if sum(len(s["dati"]) * 3 // 4 for s in schede) > MAX_SCHEDE_BYTE:
        raise ValueError("Le schede sono troppo grandi: al massimo venti megabyte in tutto")
    blocchi = []
    for scheda in schede:
        tipo = TIPI_SCHEDA.get(scheda["tipo"])
        if tipo is None:
            raise ValueError(f"Non so leggere {scheda['nome']}: caricate PDF o foto (JPEG, PNG)")
        blocchi.append({"type": tipo, "source": {"type": "base64", "media_type": scheda["tipo"],
                                                 "data": scheda["dati"]}})
    blocchi.append({"type": "text", "text": "Trascrivi queste schede, un personaggio per ognuna."})
    return blocchi
