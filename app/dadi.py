"""Tiro dei dadi.

La usano sia il master, per i nemici, sia i giocatori, quando il master chiede
loro un tiro e loro premono il pulsante sul telefono.
"""

import random

FACCE_VALIDE = {4, 6, 8, 10, 12, 20, 100}


MAX_DADI = 10


def tira(facce: int = 20, modificatore: int = 0, numero: int = 1,
         rng: random.Random | None = None) -> dict:
    """Tira uno o piu' dadi uguali (per esempio 3d4) e somma il modificatore."""
    if facce not in FACCE_VALIDE:
        raise ValueError(f"Dado non valido: d{facce}")
    if not 1 <= numero <= MAX_DADI:
        raise ValueError(f"Numero di dadi non valido: {numero}")
    rng = rng or random
    tiri = [rng.randint(1, facce) for _ in range(numero)]
    return {
        "facce": facce,
        "numero": numero,
        "tiri": tiri,
        "tiro": sum(tiri),
        "modificatore": modificatore,
        "totale": sum(tiri) + modificatore,
    }
