"""La mappa a quadretti per i combattimenti.

Ogni quadretto vale un metro e mezzo, come nel manuale di Dungeons and Dragons. La
mappa e' una griglia di caratteri, una stringa per riga:

    .  pavimento, prato: si cammina
    ,  terreno difficile (erba alta, macerie, fango): costa il doppio
    ~  acqua bassa: terreno difficile
    #  muro, roccia: non si passa
    T  albero, colonna, mobile: non si passa

Il programma la genera da solo partendo dall'ambiente della scena (la stessa
palude, la stessa grotta degli sfondi), oppure usa un'immagine caricata dal
gruppo: in quel caso la griglia e' tutta percorribile, perche' il programma non
sa dove sono i muri disegnati.

Le regole del movimento (quali quadretti si raggiungono, chi blocca chi) stanno
qui e sono le stesse che il telefono usa per colorare i quadretti raggiungibili:
il server pero' ricontrolla sempre.
"""

import random
from collections import deque

LARGHEZZA, ALTEZZA = 20, 12
METRI_PER_QUADRETTO = 1.5
VELOCITA_BASE = 9  # metri: quella di quasi tutti i personaggi

BLOCCANO = set("#T")
DIFFICILI = set(",~")
DIREZIONI = [(dx, dy) for dx in (-1, 0, 1) for dy in (-1, 0, 1) if dx or dy]


# --- Generazione -------------------------------------------------------------

def _vuota(carattere: str = ".") -> list[list[str]]:
    return [[carattere] * LARGHEZZA for _ in range(ALTEZZA)]


def _bordo(g: list[list[str]], carattere: str = "#") -> None:
    for x in range(LARGHEZZA):
        g[0][x] = g[ALTEZZA - 1][x] = carattere
    for y in range(ALTEZZA):
        g[y][0] = g[y][LARGHEZZA - 1] = carattere


def _sparpaglia(g, caso, carattere, densita, solo_su="."):
    for y in range(ALTEZZA):
        for x in range(LARGHEZZA):
            if g[y][x] == solo_su and caso.random() < densita:
                g[y][x] = carattere


def _macchie(g, caso, carattere, quante, raggio):
    """Chiazze tondeggianti: stagni, boschetti, mucchi di macerie."""
    for _ in range(quante):
        cx, cy = caso.randrange(LARGHEZZA), caso.randrange(ALTEZZA)
        r = caso.uniform(raggio * 0.6, raggio)
        for y in range(ALTEZZA):
            for x in range(LARGHEZZA):
                if (x - cx) ** 2 + ((y - cy) * 1.3) ** 2 <= r * r and caso.random() < 0.85:
                    g[y][x] = carattere


def _stanze(g, caso, quante):
    """Per i sotterranei: tutto roccia, poi si scavano stanze unite da corridoi."""
    centri = []
    for _ in range(quante):
        w, h = caso.randint(4, 7), caso.randint(3, 5)
        x, y = caso.randint(1, LARGHEZZA - w - 1), caso.randint(1, ALTEZZA - h - 1)
        for yy in range(y, y + h):
            for xx in range(x, x + w):
                g[yy][xx] = "."
        centri.append((x + w // 2, y + h // 2))
    centri.sort()
    for (x1, y1), (x2, y2) in zip(centri, centri[1:]):
        for x in range(min(x1, x2), max(x1, x2) + 1):
            g[y1][x] = "."
        for y in range(min(y1, y2), max(y1, y2) + 1):
            g[y][x2] = "."


def _grotta(g, caso):
    """Automa cellulare: rumore casuale che, smussato quattro volte, diventa caverna."""
    for y in range(ALTEZZA):
        for x in range(LARGHEZZA):
            g[y][x] = "#" if caso.random() < 0.5 else "."
    for _ in range(4):
        nuova = _vuota()
        for y in range(ALTEZZA):
            for x in range(LARGHEZZA):
                muri = sum(1 for dx, dy in DIREZIONI
                           if not (0 <= x + dx < LARGHEZZA and 0 <= y + dy < ALTEZZA)
                           or g[y + dy][x + dx] == "#")
                nuova[y][x] = "#" if muri >= 5 else "."
        g[:] = nuova
    _bordo(g)


def _case(g, caso, quante):
    for _ in range(quante):
        w, h = caso.randint(3, 5), caso.randint(2, 4)
        x, y = caso.randint(1, LARGHEZZA - w - 1), caso.randint(0, ALTEZZA - h)
        for yy in range(y, y + h):
            for xx in range(x, x + w):
                g[yy][xx] = "#"


def _muri_spezzati(g, caso, quanti):
    for _ in range(quanti):
        x, y = caso.randrange(2, LARGHEZZA - 2), caso.randrange(1, ALTEZZA - 1)
        lungo, orizzontale = caso.randint(2, 5), caso.random() < 0.5
        for i in range(lungo):
            xx, yy = (x + i, y) if orizzontale else (x, y + i)
            if 0 <= xx < LARGHEZZA and 0 <= yy < ALTEZZA and caso.random() < 0.8:
                g[yy][xx] = "#"


def _sentiero(g, caso):
    """Un passaggio da sinistra a destra: i due schieramenti si possono sempre raggiungere."""
    y = ALTEZZA // 2
    for x in range(1, LARGHEZZA - 1):
        if g[y][x] in BLOCCANO:
            g[y][x] = "."
        if caso.random() < 0.3:
            y = max(1, min(ALTEZZA - 2, y + caso.choice((-1, 1))))
            if g[y][x] in BLOCCANO:
                g[y][x] = "."


def _libera_partenze(g):
    """Le colonne di partenza (a sinistra il gruppo, a destra i nemici) hanno posto."""
    for y in range(2, ALTEZZA - 2):
        for x in (1, 2, LARGHEZZA - 3, LARGHEZZA - 2):
            if g[y][x] in BLOCCANO:
                g[y][x] = "."


def genera(ambiente: str, seme: str) -> list[str]:
    """La griglia di una mappa nuova, sempre uguale per lo stesso ambiente e seme."""
    caso = random.Random(f"{ambiente}|{seme}")
    g = _vuota()
    if ambiente == "locanda":
        _bordo(g)
        for _ in range(6):  # i tavoli, due quadretti l'uno
            x, y = caso.randint(3, LARGHEZZA - 5), caso.randint(2, ALTEZZA - 3)
            g[y][x] = g[y][x + 1] = "T"
        for x in range(LARGHEZZA - 6, LARGHEZZA - 1):  # il bancone
            g[2][x] = "T"
    elif ambiente == "tempio":
        _bordo(g)
        for x in range(4, LARGHEZZA - 4, 3):
            g[3][x] = g[ALTEZZA - 4][x] = "T"
    elif ambiente == "sotterraneo":
        g = _vuota("#")
        _stanze(g, caso, 5)
    elif ambiente == "grotta":
        _grotta(g, caso)
        _sparpaglia(g, caso, "~", 0.04)
    elif ambiente in ("foresta", "strada"):
        _sparpaglia(g, caso, "T", 0.16 if ambiente == "foresta" else 0.06)
        _macchie(g, caso, ",", 3, 2.5)
        if ambiente == "strada":
            for x in range(LARGHEZZA):
                for y in (ALTEZZA // 2 - 1, ALTEZZA // 2):
                    g[y][x] = "."
    elif ambiente == "palude":
        _macchie(g, caso, "~", 6, 3)
        _sparpaglia(g, caso, ",", 0.15)
        _sparpaglia(g, caso, "T", 0.05)
    elif ambiente in ("porto", "mare"):
        acqua = 7 if ambiente == "porto" else 12
        for y in range(ALTEZZA):
            for x in range(LARGHEZZA - acqua, LARGHEZZA):
                g[y][x] = "~"
        if ambiente == "porto":  # il molo, che entra nell'acqua
            for x in range(LARGHEZZA - acqua, LARGHEZZA - 1):
                g[ALTEZZA // 2][x] = g[ALTEZZA // 2 + 1][x] = "."
        _sparpaglia(g, caso, "T", 0.06)  # casse, barili, scogli
    elif ambiente in ("villaggio", "citta"):
        _case(g, caso, 5 if ambiente == "villaggio" else 8)
        _sparpaglia(g, caso, "T", 0.03)
    elif ambiente == "montagna":
        _macchie(g, caso, "#", 4, 2.5)
        _sparpaglia(g, caso, ",", 0.18)
    elif ambiente in ("rovine", "castello"):
        if ambiente == "castello":
            _bordo(g)
        _muri_spezzati(g, caso, 7)
        _sparpaglia(g, caso, "T", 0.04)
        _sparpaglia(g, caso, ",", 0.1)
    else:
        _sparpaglia(g, caso, "T", 0.06)
    _sentiero(g, caso)
    _libera_partenze(g)
    return ["".join(riga) for riga in g]


# --- Movimento ---------------------------------------------------------------

def quadretti(metri: float) -> int:
    return int(metri // METRI_PER_QUADRETTO)


def velocita(personaggio: dict) -> int:
    """Quanti quadretti puo' fare in un movimento: dalla scheda, se c'e', altrimenti nove metri."""
    try:
        metri = float(personaggio.get("velocita") or VELOCITA_BASE)
    except (TypeError, ValueError):
        metri = VELOCITA_BASE
    return quadretti(metri)


def distanza(a: tuple[int, int], b: tuple[int, int]) -> int:
    """La distanza in quadretti contando le diagonali come un passo, come nelle regole del 2024."""
    return max(abs(a[0] - b[0]), abs(a[1] - b[1]))


def raggiungibili(griglia: list[str], da: tuple[int, int], massimo: int, occupati: set) -> dict:
    """Ogni quadretto raggiungibile con il suo costo. I quadretti occupati non si attraversano.

    E' una visita in ampiezza che rimette in coda un quadretto ogni volta che trova
    una strada piu' economica per arrivarci: con il terreno difficile, la strada
    piu' corta non e' sempre quella con meno passi.
    """
    costi = {da: 0}
    coda = deque([da])
    while coda:
        x, y = coda.popleft()
        for dx, dy in DIREZIONI:
            nx, ny = x + dx, y + dy
            if not (0 <= nx < LARGHEZZA and 0 <= ny < ALTEZZA):
                continue
            casella = griglia[ny][nx]
            if casella in BLOCCANO or (nx, ny) in occupati:
                continue
            costo = costi[(x, y)] + (2 if casella in DIFFICILI else 1)
            if costo <= massimo and costo < costi.get((nx, ny), massimo + 1):
                costi[(nx, ny)] = costo
                coda.append((nx, ny))
    return costi


def posizioni(mappa: dict) -> dict:
    return {chi: (p["x"], p["y"]) for chi, p in mappa["pedine"].items()}


def occupati_tranne(mappa: dict, chi: str) -> set:
    return {pos for altro, pos in posizioni(mappa).items() if altro != chi}


def libero_vicino(mappa: dict, x: int, y: int, presi: set) -> tuple[int, int]:
    """Il quadretto libero piu' vicino a (x, y): per piazzare le pedine."""
    griglia = mappa["griglia"]
    candidati = [(distanza((x, y), (cx, cy)), abs(cy - y), cx, cy)
                 for cy in range(ALTEZZA) for cx in range(LARGHEZZA)
                 if griglia[cy][cx] not in BLOCCANO and (cx, cy) not in presi]
    _, _, cx, cy = min(candidati)
    return cx, cy


def nuova(ambiente: str, seme: str, immagine: str | None = None) -> dict:
    griglia = ["." * LARGHEZZA] * ALTEZZA if immagine else genera(ambiente, seme)
    return {"griglia": griglia, "ambiente": ambiente, "immagine": immagine, "pedine": {}}


def allinea(mappa: dict, personaggi: dict, al_tavolo: list[str], nemici: list[dict]) -> None:
    """Mette sulla mappa chi manca e toglie chi non c'e' piu'.

    Il gruppo entra da sinistra, i nemici da destra. Le chiavi delle pedine sono
    "pg:<id>" e "nemico:<nome>", cosi' un nemico non si confonde con un personaggio.
    """
    voluti = {f"pg:{k}" for k in al_tavolo if k in personaggi} | {f"nemico:{n['nome']}" for n in nemici}
    for chi in list(mappa["pedine"]):
        if chi not in voluti:
            del mappa["pedine"][chi]
    presi = set(posizioni(mappa).values())
    ordine = sorted(voluti - set(mappa["pedine"]), key=lambda c: (not c.startswith("pg:"), c))
    contatori = {"pg": 0, "nemico": 0}
    for chi in ordine:
        tipo = chi.split(":", 1)[0]
        i = contatori[tipo]
        contatori[tipo] += 1
        x = 1 + i // 6 if tipo == "pg" else LARGHEZZA - 2 - i // 6
        y = ALTEZZA // 2 + ((i % 6 + 1) // 2) * (1 if i % 2 else -1)
        pos = libero_vicino(mappa, x, y, presi)
        presi.add(pos)
        mappa["pedine"][chi] = {"x": pos[0], "y": pos[1]}


def muovi(mappa: dict, chi: str, x: int, y: int, massimo: int | None) -> int:
    """Sposta una pedina. Con massimo controlla la velocita'; senza (il master) basta che sia libero.

    Returns how many squares the move cost (difficult terrain counts double):
    in turn-based combat it is taken from the movement left for this turn.
    """
    if chi not in mappa["pedine"]:
        raise ValueError("Questa pedina non e' sulla mappa.")
    if not (0 <= x < LARGHEZZA and 0 <= y < ALTEZZA):
        raise ValueError("Fuori dalla mappa.")
    occupati = occupati_tranne(mappa, chi)
    if mappa["griglia"][y][x] in BLOCCANO or (x, y) in occupati:
        raise ValueError("Quel quadretto non e' libero.")
    da = posizioni(mappa)[chi]
    costi = raggiungibili(mappa["griglia"], da, massimo if massimo is not None else LARGHEZZA * ALTEZZA * 2,
                          occupati)
    if massimo is not None and (x, y) not in costi:
        raise ValueError("Troppo lontano per un movimento.")
    mappa["pedine"][chi] = {"x": x, "y": y}
    return costi.get((x, y), distanza(da, (x, y)))


def muovi_verso(mappa: dict, chi: str, bersaglio: str, massimo: int) -> int:
    """Il nemico va verso il bersaglio e si ferma accanto. Restituisce la distanza rimasta."""
    pos = posizioni(mappa)
    if chi not in pos or bersaglio not in pos:
        raise ValueError("Pedina sconosciuta sulla mappa.")
    meta = pos[bersaglio]
    costi = raggiungibili(mappa["griglia"], pos[chi], massimo, occupati_tranne(mappa, chi))
    # Tra i quadretti raggiungibili, il piu' vicino al bersaglio; a parita', il piu' economico.
    migliore = min(costi, key=lambda q: (max(distanza(q, meta), 1), costi[q]))
    mappa["pedine"][chi] = {"x": migliore[0], "y": migliore[1]}
    return distanza(migliore, meta)


TERRENI = {",": "nel terreno difficile", "~": "nell'acqua bassa"}


def ostacoli_in_mezzo(griglia: list[str], a: tuple[int, int], b: tuple[int, int]) -> bool:
    """Whether a wall, a tree or a column stands on the straight line between two squares.

    The line goes from centre to centre; we look at it in small steps and note
    every square it crosses, the two ends excluded. Simple, and close enough to
    "can I see you from here" for a game at the table.
    """
    passi = max(abs(b[0] - a[0]), abs(b[1] - a[1])) * 4
    for i in range(1, passi):
        t = i / passi
        x = round(a[0] + (b[0] - a[0]) * t)
        y = round(a[1] + (b[1] - a[1]) * t)
        if (x, y) not in (a, b) and griglia[y][x] in BLOCCANO:
            return True
    return False


def vicino_a_riparo(griglia: list[str], p: tuple[int, int]) -> bool:
    for dx, dy in DIREZIONI:
        x, y = p[0] + dx, p[1] + dy
        if 0 <= x < LARGHEZZA and 0 <= y < ALTEZZA and griglia[y][x] in BLOCCANO:
            return True
    return False


def _quanto(d: int) -> str:
    return "in mischia con" if d <= 1 else f"a {d * METRI_PER_QUADRETTO:g} metri da"


def surroundings(mappa: dict, chi: str, nomi: dict) -> list[str]:
    """What is around a pawn, in words for the master: ground, cover, the nearest opponent."""
    pos = posizioni(mappa)
    if chi not in pos:
        return []
    griglia, qui = mappa["griglia"], pos[chi]
    nome = nomi.get(chi, chi)
    righe = []
    dove = TERRENI.get(griglia[qui[1]][qui[0]])
    riparo = vicino_a_riparo(griglia, qui)
    if dove or riparo:
        parti = [x for x in (dove, "accanto a un riparo (muro, albero, colonna o mobile)" if riparo else None) if x]
        righe.append(f"{nome} ora e' {' e '.join(parti)}.")
    avversari = [c for c in pos if c.split(":", 1)[0] != chi.split(":", 1)[0]]
    if avversari:
        vicino = min(avversari, key=lambda c: distanza(qui, pos[c]))
        d = distanza(qui, pos[vicino])
        frase = f"{nome} e' {_quanto(d)} {nomi.get(vicino, vicino)}"
        if d > 1 and ostacoli_in_mezzo(griglia, qui, pos[vicino]):
            frase += ", con un ostacolo in mezzo (copertura)"
        righe.append(frase + ".")
    return righe


def descrivi(mappa: dict, nomi: dict) -> list[str]:
    """Le distanze in parole per il master Claude: chi e' vicino a chi, il terreno, i ripari."""
    pos = posizioni(mappa)
    righe = []
    # Every pawn, first the enemies then the group: nearest opponent, ground and cover.
    for chi in sorted(pos, key=lambda c: not c.startswith("nemico:")):
        righe.extend(f"Sulla mappa, {r}" for r in surroundings(mappa, chi, nomi))
    return righe
