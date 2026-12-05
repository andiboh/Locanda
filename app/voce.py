"""La voce a consumo: il racconto del master letto da Google Text-to-Speech.

La voce gratis la fa il browser della TV, senza passare dal server. Quella a
consumo invece si chiede a Google, che restituisce un file audio MP3. La chiave
di Google sta nel file .env, come quella di Claude, e non arriva mai al browser:
la TV chiede l'audio al nostro server, il server lo chiede a Google.

Google regala ogni mese un milione di caratteri con le voci Chirp 3 HD e
Neural2: per una serata con due giocatori ne servono circa centomila.
"""

import base64
import os
import re

import httpx

INDIRIZZO_GOOGLE = "https://texttospeech.googleapis.com/v1/text:synthesize"
# La voce si cambia dal file .env. Le voci Chirp 3 HD hanno nomi di stelle e
# di lune: Charon e Puck sono maschili, Kore e Leda femminili.
VOCE_PREDEFINITA = "it-IT-Chirp3-HD-Charon"
# Google accetta al massimo cinquemila byte per richiesta. Restiamo ben sotto,
# cosi' il primo pezzo arriva in fretta e la voce parte quasi subito.
LUNGHEZZA_PEZZO = 900
# The most Google accepts in one request, with some margin.
MASSIMO_BYTE = 4500


class VoceNonDisponibile(Exception):
    """Google non ha risposto come doveva: la TV ripiega sulla voce gratis."""


def chiave() -> str | None:
    return os.environ.get("GOOGLE_TTS_API_KEY") or None


def disponibile() -> bool:
    return chiave() is not None


def pezzi(testo: str) -> list[str]:
    """Divide il racconto in pezzi di frasi intere, ognuno sotto LUNGHEZZA_PEZZO.

    La TV chiede un pezzo alla volta: mentre suona il primo, scarica il secondo.
    Il server e la TV devono dividere allo stesso modo, quindi lo fa solo il server
    e la TV chiede "il pezzo numero tre di questo racconto".
    """
    frasi = re.findall(r"[^.!?…]+[.!?…]+[\"»”']?\s*|[^.!?…]+$", testo) or [testo]
    risultato: list[str] = []
    for frase in frasi:
        frase = frase.strip()
        if not frase:
            continue
        # Una frase lunghissima, senza punti, si spezza alle virgole o agli spazi.
        while len(frase) > LUNGHEZZA_PEZZO:
            taglio = frase.rfind(",", 0, LUNGHEZZA_PEZZO)
            if taglio < LUNGHEZZA_PEZZO // 2:
                taglio = frase.rfind(" ", 0, LUNGHEZZA_PEZZO)
            if taglio <= 0:
                taglio = LUNGHEZZA_PEZZO
            risultato.append(frase[: taglio + 1].strip())
            frase = frase[taglio + 1:].strip()
        if risultato and len(risultato[-1]) + len(frase) + 1 <= LUNGHEZZA_PEZZO:
            risultato[-1] += " " + frase
        elif frase:
            risultato.append(frase)
    return risultato


async def sintetizza(testo: str) -> bytes:
    """Chiede a Google l'audio MP3 di un pezzo di testo."""
    corpo = {
        "input": {"text": testo},
        "voice": {"languageCode": "it-IT", "name": os.environ.get("GOOGLE_TTS_VOCE", VOCE_PREDEFINITA)},
        "audioConfig": {"audioEncoding": "MP3"},
    }
    try:
        async with httpx.AsyncClient(timeout=30) as client:
            risposta = await client.post(INDIRIZZO_GOOGLE, json=corpo,
                                         headers={"X-Goog-Api-Key": chiave() or ""})
    except httpx.HTTPError as errore:
        raise VoceNonDisponibile(f"Google non risponde: {errore}") from errore
    if risposta.status_code != 200:
        # Il messaggio di Google dice cosa non va: chiave sbagliata, voce che
        # non esiste, servizio non attivato nel progetto.
        raise VoceNonDisponibile(f"Google ha risposto {risposta.status_code}: {risposta.text[:300]}")
    return base64.b64decode(risposta.json()["audioContent"])
