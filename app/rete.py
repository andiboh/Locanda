"""L'indirizzo del server nella rete di casa, per il codice QR.

Sul portatile si apre la Locanda con http://localhost:8000, ma "localhost"
significa "questo stesso computer": sul telefono porterebbe al telefono, non al
portatile. Il codice QR deve contenere l'indirizzo del portatile nella rete
Wi-Fi di casa, per esempio http://192.168.1.20:8000.
"""

import socket

NOMI_LOCALI = {"localhost", "127.0.0.1", "::1"}


def indirizzo_locale() -> str | None:
    """L'indirizzo IP del computer nella rete di casa, o None se non si trova.

    Il trucco: si "collega" un socket UDP verso un indirizzo esterno. Con UDP non
    parte nessun pacchetto, ma il sistema operativo sceglie la scheda di rete
    che userebbe, e da li' leggiamo il nostro indirizzo.
    """
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("10.255.255.255", 1))
            ip = s.getsockname()[0]
    except OSError:
        return None
    return None if ip.startswith("127.") else ip


def indirizzo_per_telefono(host: str, porta: int | None, percorso: str, schema: str = "http") -> str:
    """L'indirizzo da mettere nel QR, partendo da come la TV ha aperto la pagina.

    Se la TV usa gia' l'indirizzo di rete (per esempio la smart TV), va bene
    quello. Se usa localhost (il portatile collegato alla TV), lo sostituiamo
    con l'indirizzo del portatile nella rete di casa.
    """
    if host in NOMI_LOCALI:
        host = indirizzo_locale() or host
    porta_testo = f":{porta}" if porta and porta not in (80, 443) else ""
    # Online la pagina arriva in https: il QR deve usare lo stesso schema.
    return f"{schema}://{host}{porta_testo}{percorso}"
