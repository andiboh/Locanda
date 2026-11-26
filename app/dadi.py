"""Tiro dei dadi.

Questa funzione diventera' uno degli strumenti del master: quando Claude
vorra' tirare un dado, chiamera' proprio lei.
"""

import random

FACCE_VALIDE = {4, 6, 8, 10, 12, 20, 100}


def tira(facce: int = 20, modificatore: int = 0, rng: random.Random | None = None) -> dict:
    """Tira un dado e restituisce tiro, modificatore e totale."""
    if facce not in FACCE_VALIDE:
        raise ValueError(f"Dado non valido: d{facce}")
    rng = rng or random
    tiro = rng.randint(1, facce)
    return {
        "facce": facce,
        "tiro": tiro,
        "modificatore": modificatore,
        "totale": tiro + modificatore,
    }
