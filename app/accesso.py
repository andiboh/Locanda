"""La parola d'ordine della Locanda, per quando il server e' su internet.

A casa, sul Wi-Fi, la Locanda e' aperta: chi e' nella stessa rete e' al tavolo.
Su internet invece chiunque potrebbe aprire la pagina, creare campagne e far
lavorare il master con i vostri crediti. Per questo, se nel file .env (o nelle
impostazioni del servizio in cloud) c'e' LOCANDA_PAROLA_DORDINE, ogni pagina
chiede prima la parola d'ordine.

Come funziona:

1. Chi conosce la parola d'ordine la scrive una volta nella pagina /accesso.
2. Il server risponde con un **cookie**: un piccolo dato che il browser conserva
   e rimanda da solo a ogni richiesta successiva. Nel cookie non c'e' la parola
   d'ordine, ma un **gettone** ricavato da essa con HMAC (vedi sotto).
3. A ogni richiesta il server controlla il gettone. Senza, rimanda alla pagina
   di accesso.

Il codice QR sulla TV contiene il gettone: inquadrandolo, il telefono entra
senza scrivere nulla. Chi vede la TV e' al tavolo, quindi va bene cosi'.
"""

import hashlib
import hmac
import os

NOME_COOKIE = "locanda_accesso"
# Le pagine e i file che si vedono anche senza parola d'ordine: la pagina di
# accesso stessa, e i file statici (stili, caratteri) che le servono.
# The Bottega dei Volti (app/face_shop.py) is open too, but each session has a
# long random code in its address, which opens that session and nothing else.
# Creating and closing sessions is under /bottega and /api/botteghe: not free.
# The personal shops (app/personal_routes.py) are open as well, because each one
# asks for its own password; managing them is under /personali: not free.
# The solo game (app/solo_routes.py) works like the Bottega: a code in the address opens
# one evening; opening evenings is under /solo and /api/solo-serate: not free.
LIBERI = ("/accesso", "/api/accesso", "/static/", "/bottega/", "/api/bottega/", "/di/", "/api/di/",
          "/solo/", "/api/solo/")


def parola() -> str | None:
    return os.environ.get("LOCANDA_PAROLA_DORDINE") or None


def attivo() -> bool:
    return parola() is not None


def gettone() -> str:
    """Il gettone di accesso: un'impronta della parola d'ordine.

    HMAC mescola la parola d'ordine con una chiave segreta in un modo che non si
    puo' invertire: dal gettone non si risale alla parola. Cambiando la parola
    d'ordine cambia il gettone, e tutti i vecchi accessi smettono di valere.
    """
    segreto = os.environ.get("LOCANDA_SEGRETO", "locanda-dei-viandanti")
    return hmac.new(segreto.encode(), (parola() or "").encode(), hashlib.sha256).hexdigest()[:32]


def parola_giusta(tentativo: str) -> bool:
    # compare_digest impiega lo stesso tempo che la parola sia giusta o sbagliata:
    # cosi' non si puo' indovinarla misurando quanto ci mette il server a rispondere.
    return attivo() and hmac.compare_digest(tentativo.encode(), parola().encode())


def gettone_valido(valore: str | None) -> bool:
    return not attivo() or (valore is not None and hmac.compare_digest(valore, gettone()))


def libero(percorso: str) -> bool:
    return any(percorso == p or percorso.startswith(p) for p in LIBERI if p.endswith("/")) or percorso in LIBERI
