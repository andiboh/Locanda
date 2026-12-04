"""La creazione di un personaggio da zero, dal telefono.

Il giocatore sceglie poche cose: nome, specie, classe, origine (il "background")
e, se vuole, due righe su com'e' il suo personaggio. Da qui nasce una scheda di
primo livello, con le regole 2024 di D&D quinta edizione.

La scheda si costruisce in due tempi:

1. scheda_di_base() fa i conti con regole semplici e sempre uguali: punteggi
   standard (15, 14, 13, 12, 10, 8) messi dove servono alla classe, bonus
   dell'origine, punti ferita, classe armatura, abilita', un attacco o due.
   Funziona sempre, anche senza chiave API, e nei test.
2. Se c'e' Claude, il master parte da quella base e la rifinisce: magie e
   capacita' descritte bene, equipaggiamento, e la storia del giocatore. Vedi
   Master.crea_scheda in app/master.py.

I dati qui sotto sono riassunti a parole nostre, solo quello che serve a una
scheda di primo livello.
"""

from app.campagne import da_nome_a_id

ORDINE = ["FOR", "DES", "COS", "INT", "SAG", "CAR"]
NOMI = {"FOR": "Forza", "DES": "Destrezza", "COS": "Costituzione",
        "INT": "Intelligenza", "SAG": "Saggezza", "CAR": "Carisma"}
PUNTEGGI_STANDARD = [15, 14, 13, 12, 10, 8]
COMPETENZA = 2  # il bonus di competenza al primo livello

ABILITA = {
    "Acrobazia": "DES", "Addestrare animali": "SAG", "Arcano": "INT", "Atletica": "FOR",
    "Furtività": "DES", "Indagare": "INT", "Inganno": "CAR", "Intimidire": "CAR",
    "Intrattenere": "CAR", "Intuizione": "SAG", "Medicina": "SAG", "Natura": "INT",
    "Percezione": "SAG", "Persuasione": "CAR", "Rapidità di mano": "DES", "Religione": "INT",
    "Sopravvivenza": "SAG", "Storia": "INT",
}

SPECIE = {
    "umano": {"nome": "Umano", "frase": "Versatile e ambizioso: un'abilità e un talento in più.",
              "tratti": [("Intraprendente", "Dopo ogni riposo lungo ottiene Ispirazione eroica, per ritentare un tiro."),
                         ("Abile", "Competenza in un'abilità in più.")]},
    "elfo": {"nome": "Elfo", "frase": "Antico e aggraziato, vede al buio e non dorme: medita.",
             "tratti": [("Scurovisione", "Vede al buio come in penombra, fino a diciotto metri."),
                        ("Retaggio fatato", "Vantaggio contro gli effetti che affascinano."),
                        ("Sensi acuti", "Competenza in Percezione."),
                        ("Trance", "Gli bastano quattro ore di meditazione al posto del sonno.")]},
    "nano": {"nome": "Nano", "frase": "Robusto e testardo, resiste al veleno e conosce la pietra.",
             "tratti": [("Scurovisione", "Vede al buio come in penombra, fino a trentasei metri."),
                        ("Resilienza nanica", "Resistenza ai danni da veleno e vantaggio contro l'avvelenamento."),
                        ("Robustezza nanica", "Un punto ferita in più per livello."),
                        ("Conoscenza della pietra", "Percepisce le cavità e i passaggi nella roccia vicina.")]},
    "halfling": {"nome": "Halfling", "frase": "Piccolo, coraggioso e fortunato: un 1 sul dado si ritira.",
                 "tratti": [("Fortunato", "Quando tira un 1 sul d20, ritira il dado."),
                            ("Coraggioso", "Vantaggio contro la paura."),
                            ("Agilità halfling", "Passa attraverso lo spazio delle creature più grandi."),
                            ("Furtività naturale", "Può nascondersi dietro una creatura più grande.")]},
    "gnomo": {"nome": "Gnomo", "frase": "Curioso e ingegnoso, la sua mente resiste alla magia.",
              "tratti": [("Scurovisione", "Vede al buio come in penombra, fino a diciotto metri."),
                         ("Astuzia gnomesca", "Vantaggio nei tiri salvezza su Intelligenza, Saggezza e Carisma.")]},
    "dragonide": {"nome": "Dragonide", "frase": "Discende dai draghi: soffia fuoco, o gelo, o fulmini.",
                  "tratti": [("Soffio", "Un cono di energia del suo drago: 1d10 danni, tiro salvezza su Destrezza per dimezzarli. Due volte al giorno."),
                             ("Resistenza draconica", "Resistenza al tipo di danno del suo soffio."),
                             ("Scurovisione", "Vede al buio come in penombra, fino a diciotto metri.")]},
    "tiefling": {"nome": "Tiefling", "frase": "Ha sangue infernale: corna, coda e un po' di magia.",
                 "tratti": [("Scurovisione", "Vede al buio come in penombra, fino a diciotto metri."),
                            ("Retaggio infernale", "Resistenza al fuoco e il trucchetto Taumaturgia.")]},
    "orco": {"nome": "Orco", "frase": "Forte e tenace: quando cade, si rialza ancora una volta.",
             "tratti": [("Scurovisione", "Vede al buio come in penombra, fino a trentasei metri."),
                        ("Scatto adrenalinico", "Può scattare come azione bonus e ottenere qualche punto ferita temporaneo."),
                        ("Tenacia implacabile", "Una volta al giorno, quando scende a zero punti ferita, resta in piedi con uno.")]},
    "goliath": {"nome": "Goliath", "frase": "Gigante tra gli umani, porta la forza dei suoi antenati.",
                "tratti": [("Antenati giganti", "Una volta per colpo, qualche volta al giorno, aggiunge 1d10 danni da fuoco."),
                           ("Forma possente", "Conta come una taglia più grande per sollevare e trasportare.")]},
    "aasimar": {"nome": "Aasimar", "frase": "Toccato dal cielo: guarisce con le mani e porta la luce.",
                "tratti": [("Resistenza celestiale", "Resistenza ai danni necrotici e radiosi."),
                           ("Mani guaritrici", "Una volta al giorno, toccando qualcuno, gli ridà 1d4 punti ferita."),
                           ("Portatore di luce", "Conosce il trucchetto Luce."),
                           ("Scurovisione", "Vede al buio come in penombra, fino a diciotto metri.")]},
}

# Per ogni classe: una frase per sceglierla, il dado vita, in che ordine
# mettere i punteggi, i tiri salvezza, come si calcola la classe armatura,
# le armi, le abilita' preferite, e le magie se e' un incantatore.
CLASSI = {
    "barbaro": {
        "nome": "Barbaro", "frase": "Combatte in prima linea, con una furia che lo rende quasi invincibile.",
        "dado_vita": 12, "ordine": ["FOR", "COS", "DES", "SAG", "CAR", "INT"], "salvezza": ["FOR", "COS"],
        "armatura": ("Senza armatura", "senza_armatura_cos"), "scudo": False,
        "armi": [("Ascia bipenne", "FOR", "1d12", "taglienti"), ("Giavellotto, anche lanciato", "FOR", "1d6", "perforanti")],
        "abilita": ["Atletica", "Percezione", "Sopravvivenza", "Intimidire"], "quante_abilita": 2,
        "inventario": ["Ascia bipenne", "Quattro asce", "Zaino da esploratore"], "oro": 15,
        "capacita": [("Ira", "Due volte al giorno entra in ira: più due ai danni in mischia e resistenza ai danni contundenti, perforanti e taglienti."),
                     ("Difesa senza armatura", "Senza armatura la classe armatura è dieci più Destrezza più Costituzione."),
                     ("Maestria nelle armi", "Usa al meglio due armi a scelta.")],
    },
    "bardo": {
        "nome": "Bardo", "frase": "Musicista e incantatore: ispira i compagni e incanta i nemici.",
        "dado_vita": 8, "ordine": ["CAR", "DES", "COS", "SAG", "INT", "FOR"], "salvezza": ["DES", "CAR"],
        "armatura": ("Armatura di cuoio", "leggera_11"), "scudo": False,
        "armi": [("Pugnale, anche lanciato", "DES", "1d4", "perforanti")],
        "abilita": ["Persuasione", "Intrattenere", "Intuizione", "Inganno"], "quante_abilita": 3,
        "inventario": ["Armatura di cuoio", "Due pugnali", "Uno strumento musicale", "Zaino da intrattenitore"], "oro": 19,
        "incantatore": "CAR", "spazi": 2,
        "magie": [("Beffa crudele", "Trucchetto. Un insulto magico: 1d6 danni psichici e svantaggio al prossimo attacco del bersaglio."),
                  ("Luce", "Trucchetto. Un oggetto brilla come una torcia per un'ora."),
                  ("Parola guaritrice", "Primo livello, azione bonus. Un alleato a distanza recupera 2d4 punti ferita più il Carisma."),
                  ("Charme su persone", "Primo livello. Una persona ti considera un amico per un'ora."),
                  ("Sussurri dissonanti", "Primo livello. 3d6 danni psichici e il bersaglio fugge."),
                  ("Risata incontenibile", "Primo livello. Il bersaglio cade a terra dal ridere e non può agire.")],
        "capacita": [("Ispirazione bardica", "Come azione bonus dà a un alleato un d6 da aggiungere a un tiro. Tante volte al giorno quanto il suo Carisma.")],
    },
    "chierico": {
        "nome": "Chierico", "frase": "Servo di una divinità: guarisce, protegge e scaccia il male.",
        "dado_vita": 8, "ordine": ["SAG", "COS", "FOR", "DES", "CAR", "INT"], "salvezza": ["SAG", "CAR"],
        "armatura": ("Giaco di maglia", "media_13"), "scudo": True,
        "armi": [("Mazza", "FOR", "1d6", "contundenti")],
        "abilita": ["Intuizione", "Religione", "Medicina", "Persuasione"], "quante_abilita": 2,
        "inventario": ["Giaco di maglia", "Scudo", "Mazza", "Simbolo sacro", "Zaino da sacerdote"], "oro": 7,
        "incantatore": "SAG", "spazi": 2,
        "magie": [("Fiamma sacra", "Trucchetto. Una luce divina colpisce un nemico: 1d8 danni radiosi, tiro salvezza su Destrezza."),
                  ("Guida", "Trucchetto. Un alleato aggiunge 1d4 a una prova di abilità."),
                  ("Taumaturgia", "Trucchetto. Piccoli prodigi: voce tonante, fiamme che tremano, porte che sbattono."),
                  ("Cura ferite", "Primo livello. Toccando qualcuno gli ridà 2d8 punti ferita più la Saggezza."),
                  ("Benedizione", "Primo livello. Tre alleati aggiungono 1d4 ai tiri per colpire e ai tiri salvezza."),
                  ("Dardo tracciante", "Primo livello. 4d6 danni radiosi, e il prossimo attacco contro il bersaglio ha vantaggio.")],
        "capacita": [("Ordine divino, Protettore", "Sa usare le armature pesanti e le armi da guerra.")],
    },
    "druido": {
        "nome": "Druido", "frase": "Custode della natura: parla con gli animali e comanda le piante.",
        "dado_vita": 8, "ordine": ["SAG", "COS", "DES", "INT", "CAR", "FOR"], "salvezza": ["INT", "SAG"],
        "armatura": ("Armatura di cuoio", "leggera_11"), "scudo": True,
        "armi": [("Bastone ferrato", "FOR", "1d6", "contundenti")],
        "abilita": ["Natura", "Percezione", "Addestrare animali", "Sopravvivenza"], "quante_abilita": 2,
        "inventario": ["Armatura di cuoio", "Scudo di legno", "Falcetto", "Bastone ferrato", "Focus druidico", "Zaino da esploratore"], "oro": 9,
        "incantatore": "SAG", "spazi": 2,
        "magie": [("Guida", "Trucchetto. Un alleato aggiunge 1d4 a una prova di abilità."),
                  ("Produrre fiamma", "Trucchetto. Una fiamma in mano che fa luce o si lancia: 1d8 danni da fuoco."),
                  ("Cura ferite", "Primo livello. Toccando qualcuno gli ridà 2d8 punti ferita più la Saggezza."),
                  ("Intralciare", "Primo livello. Piante e rovi trattengono le creature in un'area."),
                  ("Bacche benefiche", "Primo livello. Dieci bacche, ognuna ridà un punto ferita e sfama per un giorno."),
                  ("Parlare con gli animali", "Primo livello, anche come rituale. Parla con le bestie per dieci minuti.")],
        "capacita": [("Druidico", "Conosce la lingua segreta dei druidi."),
                     ("Ordine primordiale, Custode", "Sa usare le armature medie e le armi da guerra.")],
    },
    "guerriero": {
        "nome": "Guerriero", "frase": "Maestro delle armi e delle armature: il muro del gruppo.",
        "dado_vita": 10, "ordine": ["FOR", "COS", "DES", "SAG", "INT", "CAR"], "salvezza": ["FOR", "COS"],
        "armatura": ("Cotta di maglia", "pesante_16"), "scudo": True,
        "armi": [("Spada lunga", "FOR", "1d8", "taglienti", 2), ("Giavellotto, anche lanciato", "FOR", "1d6", "perforanti")],
        "abilita": ["Atletica", "Percezione", "Intimidire", "Sopravvivenza"], "quante_abilita": 2,
        "inventario": ["Cotta di maglia", "Scudo", "Spada lunga", "Otto giavellotti", "Zaino da esploratore"], "oro": 4,
        "capacita": [("Stile di combattimento, Duellare", "Più due ai danni con un'arma in una mano sola."),
                     ("Recuperare energie", "Come azione bonus recupera 1d10 più uno punti ferita. Due volte, si ricarica col riposo."),
                     ("Maestria nelle armi", "Usa al meglio tre armi a scelta.")],
    },
    "ladro": {
        "nome": "Ladro", "frase": "Furtivo e preciso: serrature, trappole e colpi alle spalle.",
        "dado_vita": 8, "ordine": ["DES", "COS", "INT", "SAG", "CAR", "FOR"], "salvezza": ["DES", "INT"],
        "armatura": ("Armatura di cuoio", "leggera_11"), "scudo": False,
        "armi": [("Spada corta", "DES", "1d6", "perforanti"), ("Arco corto", "DES", "1d6", "perforanti, fino a 24 metri")],
        "abilita": ["Furtività", "Rapidità di mano", "Percezione", "Acrobazia", "Indagare"], "quante_abilita": 4,
        "inventario": ["Armatura di cuoio", "Spada corta", "Arco corto con venti frecce", "Due pugnali", "Arnesi da scasso", "Zaino da scassinatore"], "oro": 8,
        "capacita": [("Attacco furtivo", "Una volta per turno, 1d6 danni in più se ha vantaggio o un alleato vicino al bersaglio."),
                     ("Maestria", "Raddoppia la competenza in due abilità."),
                     ("Gergo ladresco", "Conosce il linguaggio segreto dei ladri.")],
    },
    "mago": {
        "nome": "Mago", "frase": "Studioso della magia: il libro degli incantesimi è il suo tesoro.",
        "dado_vita": 6, "ordine": ["INT", "DES", "COS", "SAG", "CAR", "FOR"], "salvezza": ["INT", "SAG"],
        "armatura": ("Senza armatura", "nessuna"), "scudo": False,
        "armi": [("Pugnale, anche lanciato", "DES", "1d4", "perforanti")],
        "abilita": ["Arcano", "Indagare", "Storia", "Intuizione"], "quante_abilita": 2,
        "inventario": ["Due pugnali", "Bastone, usato come focus arcano", "Libro degli incantesimi", "Zaino da studioso"], "oro": 5,
        "incantatore": "INT", "spazi": 2,
        "magie": [("Dardo di fuoco", "Trucchetto. Un dardo di fuoco a distanza: 1d10 danni."),
                  ("Mano magica", "Trucchetto. Una mano spettrale sposta piccoli oggetti a distanza."),
                  ("Luce", "Trucchetto. Un oggetto brilla come una torcia per un'ora."),
                  ("Dardo incantato", "Primo livello. Tre dardi che non sbagliano mai, ognuno 1d4 più uno danni."),
                  ("Scudo", "Primo livello. Come reazione, più cinque alla classe armatura fino al suo prossimo turno."),
                  ("Armatura magica", "Primo livello. Per otto ore la classe armatura diventa tredici più la Destrezza."),
                  ("Sonno", "Primo livello. Fa addormentare le creature vicine a un punto scelto."),
                  ("Individuazione del magico", "Primo livello, anche come rituale. Percepisce la magia vicina."),
                  ("Mani brucianti", "Primo livello. Un ventaglio di fiamme: 3d6 danni da fuoco, tiro salvezza su Destrezza.")],
        "capacita": [("Recupero arcano", "Una volta al giorno, dopo un riposo breve, recupera uno spazio incantesimo."),
                     ("Adepto dei rituali", "Lancia come rituale gli incantesimi rituali del suo libro.")],
    },
    "monaco": {
        "nome": "Monaco", "frase": "Combatte a mani nude, veloce come il vento.",
        "dado_vita": 8, "ordine": ["DES", "SAG", "COS", "FOR", "INT", "CAR"], "salvezza": ["FOR", "DES"],
        "armatura": ("Senza armatura", "senza_armatura_sag"), "scudo": False,
        "armi": [("Colpo senz'armi", "DES", "1d6", "contundenti"), ("Lancia", "DES", "1d6", "perforanti")],
        "abilita": ["Acrobazia", "Furtività", "Intuizione", "Atletica"], "quante_abilita": 2,
        "inventario": ["Lancia", "Cinque pugnali", "Zaino da esploratore"], "oro": 11,
        "capacita": [("Arti marziali", "Dopo un attacco, come azione bonus colpisce ancora a mani nude."),
                     ("Difesa senza armatura", "Senza armatura la classe armatura è dieci più Destrezza più Saggezza.")],
    },
    "paladino": {
        "nome": "Paladino", "frase": "Cavaliere di un giuramento sacro: spada, scudo e luce divina.",
        "dado_vita": 10, "ordine": ["FOR", "CAR", "COS", "SAG", "DES", "INT"], "salvezza": ["SAG", "CAR"],
        "armatura": ("Cotta di maglia", "pesante_16"), "scudo": True,
        "armi": [("Spada lunga", "FOR", "1d8", "taglienti"), ("Giavellotto, anche lanciato", "FOR", "1d6", "perforanti")],
        "abilita": ["Atletica", "Persuasione", "Intuizione", "Religione"], "quante_abilita": 2,
        "inventario": ["Cotta di maglia", "Scudo", "Spada lunga", "Sei giavellotti", "Simbolo sacro", "Zaino da sacerdote"], "oro": 9,
        "incantatore": "CAR", "spazi": 2,
        "magie": [("Benedizione", "Primo livello. Tre alleati aggiungono 1d4 ai tiri per colpire e ai tiri salvezza."),
                  ("Punizione divina", "Primo livello, dopo aver colpito. 2d8 danni radiosi in più.")],
        "capacita": [("Imposizione delle mani", "Una riserva di cinque punti ferita al giorno da donare toccando."),
                     ("Maestria nelle armi", "Usa al meglio due armi a scelta.")],
    },
    "ranger": {
        "nome": "Ranger", "frase": "Esploratore e cacciatore: arco, natura e un po' di magia.",
        "dado_vita": 10, "ordine": ["DES", "SAG", "COS", "FOR", "INT", "CAR"], "salvezza": ["FOR", "DES"],
        "armatura": ("Armatura di cuoio borchiato", "leggera_12"), "scudo": False,
        "armi": [("Arco lungo", "DES", "1d8", "perforanti, fino a 45 metri"), ("Scimitarra", "DES", "1d6", "taglienti")],
        "abilita": ["Furtività", "Percezione", "Sopravvivenza", "Natura"], "quante_abilita": 3,
        "inventario": ["Armatura di cuoio borchiato", "Arco lungo con venti frecce", "Scimitarra", "Spada corta", "Focus druidico", "Zaino da esploratore"], "oro": 7,
        "incantatore": "SAG", "spazi": 2,
        "magie": [("Marchio del cacciatore", "Primo livello. Marca un nemico: 1d6 danni in più a ogni colpo contro di lui."),
                  ("Cura ferite", "Primo livello. Toccando qualcuno gli ridà 2d8 punti ferita più la Saggezza.")],
        "capacita": [("Nemico prescelto", "Lancia Marchio del cacciatore due volte al giorno senza spazio incantesimo."),
                     ("Maestria nelle armi", "Usa al meglio due armi a scelta.")],
    },
    "stregone": {
        "nome": "Stregone", "frase": "La magia ce l'ha nel sangue, e a volte esplode.",
        "dado_vita": 6, "ordine": ["CAR", "COS", "DES", "SAG", "INT", "FOR"], "salvezza": ["COS", "CAR"],
        "armatura": ("Senza armatura", "nessuna"), "scudo": False,
        "armi": [("Pugnale, anche lanciato", "DES", "1d4", "perforanti")],
        "abilita": ["Arcano", "Persuasione", "Intimidire", "Intuizione"], "quante_abilita": 2,
        "inventario": ["Due pugnali", "Focus arcano, un cristallo", "Zaino da esploratore"], "oro": 28,
        "incantatore": "CAR", "spazi": 2,
        "magie": [("Dardo di fuoco", "Trucchetto. Un dardo di fuoco a distanza: 1d10 danni."),
                  ("Raggio di gelo", "Trucchetto. Un raggio gelido: 1d8 danni e il bersaglio rallenta."),
                  ("Luce", "Trucchetto. Un oggetto brilla come una torcia per un'ora."),
                  ("Mano magica", "Trucchetto. Una mano spettrale sposta piccoli oggetti a distanza."),
                  ("Dardo incantato", "Primo livello. Tre dardi che non sbagliano mai, ognuno 1d4 più uno danni."),
                  ("Scudo", "Primo livello. Come reazione, più cinque alla classe armatura fino al suo prossimo turno.")],
        "capacita": [("Stregoneria innata", "Una volta al giorno, per un minuto, i suoi incantesimi sono più difficili da evitare e attacca con vantaggio con la magia.")],
    },
    "warlock": {
        "nome": "Warlock", "frase": "Ha stretto un patto con una creatura potente, in cambio di magia.",
        "dado_vita": 8, "ordine": ["CAR", "COS", "DES", "SAG", "INT", "FOR"], "salvezza": ["SAG", "CAR"],
        "armatura": ("Armatura di cuoio", "leggera_11"), "scudo": False,
        "armi": [("Pugnale, anche lanciato", "DES", "1d4", "perforanti")],
        "abilita": ["Arcano", "Inganno", "Intimidire", "Indagare"], "quante_abilita": 2,
        "inventario": ["Armatura di cuoio", "Due pugnali", "Focus arcano, un amuleto", "Libro di conoscenze occulte", "Zaino da studioso"], "oro": 15,
        "incantatore": "CAR", "spazi": 1,
        "magie": [("Deflagrazione occulta", "Trucchetto. Un raggio di energia crepitante: 1d10 danni da forza."),
                  ("Prestidigitazione", "Trucchetto. Piccoli effetti magici innocui: scintille, odori, pulire, scaldare."),
                  ("Anatema", "Primo livello. Maledice un bersaglio: 1d6 danni necrotici in più a ogni colpo."),
                  ("Charme su persone", "Primo livello. Una persona ti considera un amico per un'ora.")],
        "capacita": [("Magia del patto", "Il suo spazio incantesimo torna dopo un riposo breve, non solo lungo."),
                     ("Supplica occulta", "Un dono del patrono, da scegliere con il master.")],
    },
}

# L'origine (in inglese "background"): da dove viene il personaggio. Nelle
# regole 2024 da' piu' due e piu' uno a due caratteristiche tra tre, due
# abilita' e un talento.
ORIGINI = {
    "accolito": {"nome": "Accolito", "frase": "Cresciuto in un tempio.", "caratteristiche": ["SAG", "INT", "CAR"],
                 "abilita": ["Intuizione", "Religione"], "talento": ("Iniziato alla magia", "Conosce due trucchetti e un incantesimo da chierico."),
                 "inventario": ["Simbolo sacro", "Libro di preghiere"]},
    "artigiano": {"nome": "Artigiano", "frase": "Sa costruire e riparare.", "caratteristiche": ["FOR", "DES", "INT"],
                  "abilita": ["Indagare", "Persuasione"], "talento": ("Artigiano", "Costruisce oggetti in fretta e compra con lo sconto."),
                  "inventario": ["Attrezzi da artigiano"]},
    "criminale": {"nome": "Criminale", "frase": "Ha vissuto fuori dalla legge.", "caratteristiche": ["DES", "COS", "INT"],
                  "abilita": ["Furtività", "Rapidità di mano"], "talento": ("Allerta", "Più due all'iniziativa; può scambiarla con un compagno."),
                  "inventario": ["Arnesi da scasso", "Piede di porco"]},
    "eremita": {"nome": "Eremita", "frase": "Ha vissuto a lungo da solo.", "caratteristiche": ["COS", "SAG", "CAR"],
                "abilita": ["Medicina", "Religione"], "talento": ("Guaritore", "Con una borsa da guaritore cura gli altri durante un riposo breve."),
                "inventario": ["Borsa da erborista"]},
    "guida": {"nome": "Guida", "frase": "Conosce i sentieri delle terre selvagge.", "caratteristiche": ["DES", "COS", "SAG"],
              "abilita": ["Furtività", "Sopravvivenza"], "talento": ("Iniziato alla magia", "Conosce due trucchetti e un incantesimo da druido."),
              "inventario": ["Attrezzi da cartografo", "Tenda"]},
    "intrattenitore": {"nome": "Intrattenitore", "frase": "Ha vissuto sui palchi e nelle piazze.", "caratteristiche": ["FOR", "DES", "CAR"],
                       "abilita": ["Acrobazia", "Intrattenere"], "talento": ("Musicista", "Dopo un riposo dà Ispirazione eroica a qualche alleato."),
                       "inventario": ["Strumento musicale", "Costume"]},
    "nobile": {"nome": "Nobile", "frase": "Viene da una famiglia potente.", "caratteristiche": ["FOR", "INT", "CAR"],
               "abilita": ["Storia", "Persuasione"], "talento": ("Abile", "Competenza in tre abilità in più."),
               "inventario": ["Abiti eleganti", "Anello con sigillo"]},
    "sapiente": {"nome": "Sapiente", "frase": "Ha passato la vita sui libri.", "caratteristiche": ["COS", "INT", "SAG"],
                 "abilita": ["Arcano", "Storia"], "talento": ("Iniziato alla magia", "Conosce due trucchetti e un incantesimo da mago."),
                 "inventario": ["Libro di storia", "Pergamene"]},
    "soldato": {"nome": "Soldato", "frase": "Ha combattuto in un esercito.", "caratteristiche": ["FOR", "DES", "COS"],
                "abilita": ["Atletica", "Intimidire"], "talento": ("Attaccante selvaggio", "Una volta per turno tira due volte i danni e tiene il migliore."),
                "inventario": ["Insegna del reggimento", "Dadi da gioco"]},
    "viandante": {"nome": "Viandante", "frase": "È cresciuto per strada, sempre in viaggio.", "caratteristiche": ["DES", "SAG", "CAR"],
                  "abilita": ["Intuizione", "Furtività"], "talento": ("Fortunato", "Qualche volta al giorno si dà vantaggio su un tiro."),
                  "inventario": ["Arnesi da scasso", "Mappa della città"]},
}


def mod(punteggio: int) -> int:
    return (punteggio - 10) // 2


def catalogo() -> dict:
    """Le scelte per il telefono: solo nome e frase di ogni opzione."""
    breve = lambda d: {k: {"nome": v["nome"], "frase": v["frase"]} for k, v in d.items()}
    return {"specie": breve(SPECIE), "classi": breve(CLASSI), "origini": breve(ORIGINI)}


def controlla_scelte(scelte: dict) -> None:
    if not scelte.get("nome", "").strip():
        raise ValueError("Scegli un nome per il personaggio")
    for campo, elenco in (("specie", SPECIE), ("classe", CLASSI), ("origine", ORIGINI)):
        if scelte.get(campo) not in elenco:
            raise ValueError(f"Scelta non valida: {campo}")


def scheda_di_base(scelte: dict) -> dict:
    """Una scheda di primo livello completa, fatta solo con i conti delle regole."""
    controlla_scelte(scelte)
    specie, classe, origine = SPECIE[scelte["specie"]], CLASSI[scelte["classe"]], ORIGINI[scelte["origine"]]

    # Punteggi standard dove servono alla classe, poi piu' due e piu' uno
    # dell'origine sulle due caratteristiche piu' utili alla classe.
    car = dict(zip(classe["ordine"], PUNTEGGI_STANDARD))
    utili = sorted(origine["caratteristiche"], key=classe["ordine"].index)
    car[utili[0]] += 2
    car[utili[1]] += 1
    car = {k: car[k] for k in ORDINE}
    m = {k: mod(v) for k, v in car.items()}

    # Classe armatura.
    nome_armatura, tipo = classe["armatura"]
    ca = {
        "nessuna": 10 + m["DES"],
        "senza_armatura_cos": 10 + m["DES"] + m["COS"],
        "senza_armatura_sag": 10 + m["DES"] + m["SAG"],
        "leggera_11": 11 + m["DES"],
        "leggera_12": 12 + m["DES"],
        "media_13": 13 + min(m["DES"], 2),
        "pesante_16": 16,
    }[tipo] + (2 if classe["scudo"] else 0)

    pf = classe["dado_vita"] + m["COS"] + (1 if scelte["specie"] == "nano" else 0)
    iniziativa = m["DES"] + (COMPETENZA if origine["talento"][0] == "Allerta" else 0)

    # Abilita': le due dell'origine, poi quelle preferite dalla classe.
    scelte_abilita = list(origine["abilita"])
    if scelte["specie"] == "elfo" and "Percezione" not in scelte_abilita:
        scelte_abilita.append("Percezione")
    da_classe = [a for a in classe["abilita"] + list(ABILITA) if a not in scelte_abilita]
    quante = classe["quante_abilita"] + (1 if scelte["specie"] == "umano" else 0)
    scelte_abilita += da_classe[:quante]
    abilita = {a: m[ABILITA[a]] + COMPETENZA for a in scelte_abilita}

    attacchi = []
    for arma in classe["armi"]:
        nome, c, dado, tipo_danno = arma[:4]
        extra = arma[4] if len(arma) > 4 else 0
        bonus = m[c] + extra
        danni = f"{dado}{con_segno(bonus) if bonus else ''} {tipo_danno}"
        attacchi.append({"nome": nome, "colpire": m[c] + COMPETENZA, "danni": danni})

    magie = [{"nome": n, "descrizione": d} for n, d in classe.get("magie", [])]
    if classe.get("incantatore"):
        c = classe["incantatore"]
        cd, colpire = 8 + COMPETENZA + m[c], COMPETENZA + m[c]
        # I trucchetti d'attacco diventano anche attacchi, con il bonus giusto.
        for nome, dado, tipo_danno in (("Dardo di fuoco", "1d10", "fuoco, fino a 36 metri"),
                                       ("Deflagrazione occulta", "1d10", "forza, fino a 36 metri"),
                                       ("Raggio di gelo", "1d8", "freddo, fino a 18 metri")):
            if any(x["nome"] == nome for x in magie):
                attacchi.append({"nome": nome, "colpire": colpire, "danni": f"{dado} {tipo_danno}"})
        spazi = classe["spazi"]
        magie.append({"nome": "Spazi incantesimo",
                      "descrizione": f"{'Due incantesimi' if spazi == 2 else 'Un incantesimo'} di primo livello al giorno. "
                                     f"Classe difficoltà degli incantesimi {cd}, attacco con incantesimo {con_segno(colpire)}."})

    capacita = [{"nome": n, "descrizione": d} for n, d in specie["tratti"] + classe["capacita"]]
    capacita.append({"nome": origine["talento"][0], "descrizione": origine["talento"][1]})

    descrizione = f"{specie['nome']}, {classe['nome'].lower()} di primo livello, origine {origine['nome']}"
    scheda = {
        "nome": scelte["nome"].strip()[:40],
        "descrizione": descrizione,
        "pf_max": pf, "pf": pf, "ca": ca, "iniziativa": iniziativa,
        "caratteristiche": car,
        "oro": classe["oro"],
        "inventario": classe["inventario"] + origine["inventario"],
        "tiri_salvezza": {NOMI[k]: m[k] + COMPETENZA for k in classe["salvezza"]},
        "abilita": abilita,
        "attacchi": attacchi,
        "magie": magie,
        "capacita": capacita,
    }
    if scelte.get("giocatore", "").strip():
        scheda["giocatore"] = scelte["giocatore"].strip()[:40]
    if scelte.get("storia", "").strip():
        scheda["storia"] = scelte["storia"].strip()[:600]
    return scheda


def con_segno(n: int) -> str:
    return f"+{n}" if n >= 0 else str(n)


def chiave_libera(nome: str, esistenti) -> str:
    """'Lùna' -> 'luna'; se c'e' gia', 'luna-2', 'luna-3'..."""
    base = da_nome_a_id(nome) or "personaggio"
    chiave, n = base, 2
    while chiave in esistenti:
        chiave, n = f"{base}-{n}", n + 1
    return chiave


# La rifinitura del master --------------------------------------------------

def _elenco(proprieta: dict) -> dict:
    return {"type": "array", "items": {"type": "object", "properties": proprieta,
                                       "required": list(proprieta), "additionalProperties": False}}


# Lo schema della scheda che il master scrive. Con gli "output strutturati"
# l'API garantisce che la risposta sia un JSON che lo rispetta. Gli oggetti con
# chiavi libere (abilita' e tiri salvezza) qui sono elenchi di coppie nome e
# bonus: lo schema vuole sapere in anticipo i nomi di tutte le chiavi.
NOME_DESCRIZIONE = {"nome": {"type": "string"}, "descrizione": {"type": "string"}}
NOME_BONUS = {"nome": {"type": "string"}, "bonus": {"type": "integer"}}
SCHEMA_SCHEDA = {
        "type": "object",
        "properties": {
            "descrizione": {"type": "string"},
            "frase": {"type": "string"},
            "storia": {"type": "string"},
            "pf_max": {"type": "integer"},
            "ca": {"type": "integer"},
            "iniziativa": {"type": "integer"},
            "caratteristiche": {"type": "object", "properties": {k: {"type": "integer"} for k in ORDINE},
                                "required": ORDINE, "additionalProperties": False},
            "oro": {"type": "integer"},
            "inventario": {"type": "array", "items": {"type": "string"}},
            "tiri_salvezza": _elenco(NOME_BONUS),
            "abilita": _elenco(NOME_BONUS),
            "attacchi": _elenco({"nome": {"type": "string"}, "colpire": {"type": "integer"},
                                 "danni": {"type": "string"}}),
            "magie": _elenco(NOME_DESCRIZIONE),
            "capacita": _elenco(NOME_DESCRIZIONE),
        },
        "required": ["descrizione", "frase", "storia", "pf_max", "ca", "iniziativa", "caratteristiche", "oro",
                     "inventario", "tiri_salvezza", "abilita", "attacchi", "magie", "capacita"],
        "additionalProperties": False,
}

ISTRUZIONI_SCHEDA = """Sei il master di una partita di Dungeons and Dragons quinta edizione, regole \
2024, in italiano. Un giocatore ha appena creato il suo personaggio di primo livello dal telefono. \
Ricevi le sue scelte e una scheda di base gia' calcolata con le regole. Rifiniscila e rispondi \
con la scheda finale, nel formato JSON richiesto.

- Tieni i numeri della base (punteggi, punti ferita, classe armatura, bonus) a meno di un errore \
evidente di regole. Se correggi qualcosa, ricalcola tutto quello che ne dipende.
- Magie e capacita': nomi italiani, descrizioni di una o due frasi, concrete, con dadi e numeri, \
come nella base. Se la classe sceglie gli incantesimi, scegline di adatti al personaggio e alla \
sua storia. Tieni la voce "Spazi incantesimo" se c'e'.
- Inventario e oro coerenti con classe e origine.
- descrizione: una riga, nella forma "Specie, classe di primo livello, origine Nome".
- frase: una battuta breve, in prima persona, che il personaggio direbbe di se', per la galleria \
dei personaggi. Al massimo quindici parole, senza virgolette.
- storia: tre o quattro frasi in terza persona che sviluppano quello che ha scritto il giocatore, \
senza contraddirlo. Se non ha scritto nulla, inventa una storia breve adatta all'ambientazione, \
con un gancio che il master possa usare in gioco.
- Scrivi in italiano pulito, senza abbreviazioni. I dadi si scrivono come 1d6 o 2d8+3."""


# I limiti dei numeri: per un personaggio nuovo quelli del primo livello, per uno
# importato da una campagna in corso quelli di qualsiasi livello.
LIMITI_PRIMO_LIVELLO = {"pf_max": (1, 30), "ca": (8, 22), "iniziativa": (-5, 10), "oro": (0, 500),
                        "caratteristica": (3, 20), "bonus": (-5, 15)}
LIMITI_QUALSIASI = {"pf_max": (1, 400), "ca": (5, 30), "iniziativa": (-5, 20), "oro": (0, 1_000_000),
                    "caratteristica": (1, 30), "bonus": (-5, 25)}


def unisci(base: dict, dal_master: dict, limiti: dict = LIMITI_PRIMO_LIVELLO) -> dict:
    """La scheda finale: quella del master, ma solo dove ha senso.

    Ci fidiamo del master per i testi e le scelte, ma controlliamo i numeri:
    se un valore e' fuori misura teniamo quello della base.
    """
    scheda = dict(base)

    def numero(campo, minimo, massimo):
        valore = dal_master.get(campo)
        if isinstance(valore, int) and minimo <= valore <= massimo:
            scheda[campo] = valore

    for campo in ("pf_max", "ca", "iniziativa", "oro"):
        numero(campo, *limiti[campo])
    scheda["pf"] = scheda["pf_max"]
    car = dal_master.get("caratteristiche") or {}
    minimo, massimo = limiti["caratteristica"]
    if all(isinstance(car.get(k), int) and minimo <= car[k] <= massimo for k in ORDINE):
        scheda["caratteristiche"] = {k: car[k] for k in ORDINE}
    for campo, lunghezza in (("descrizione", 200), ("storia", 1200), ("frase", 160)):
        testo = (dal_master.get(campo) or "").strip().strip("«»\"")
        if testo:
            scheda[campo] = testo[:lunghezza]
    if dal_master.get("inventario"):
        scheda["inventario"] = [str(x)[:80] for x in dal_master["inventario"][:20]]
    for campo in ("tiri_salvezza", "abilita"):
        coppie = dal_master.get(campo) or []
        if coppie:
            minimo, massimo = limiti["bonus"]
            scheda[campo] = {c["nome"][:40]: c["bonus"] for c in coppie[:30] if minimo <= c["bonus"] <= massimo}
    if dal_master.get("attacchi"):
        scheda["attacchi"] = [{"nome": a["nome"][:60], "colpire": a["colpire"], "danni": a["danni"][:80]}
                              for a in dal_master["attacchi"][:8]]
    for campo in ("magie", "capacita"):
        if dal_master.get(campo):
            scheda[campo] = [{"nome": v["nome"][:60], "descrizione": v["descrizione"][:400]}
                             for v in dal_master[campo][:20]]
    return scheda


# Il primo modo di creare un personaggio: il giocatore lo racconta a parole e il
# master propone specie, classe e origine che gli somigliano. Il giocatore poi
# accetta o cambia: la proposta e' un punto di partenza, non una decisione.

def schema_proposta() -> dict:
    """Lo schema della risposta del master.

    Con "enum" il master puo' scegliere solo tra le chiavi che la Locanda conosce:
    una classe inventata, o scritta in un altro modo, non puo' arrivare.
    """
    return {
        "type": "object",
        "properties": {
            "specie": {"type": "string", "enum": list(SPECIE)},
            "classe": {"type": "string", "enum": list(CLASSI)},
            "origine": {"type": "string", "enum": list(ORIGINI)},
            "spiegazione": {"type": "string"},
            "consiglio": {"type": "string"},
        },
        "required": ["specie", "classe", "origine", "spiegazione", "consiglio"],
        "additionalProperties": False,
    }


def istruzioni_proposta() -> str:
    elenco = lambda d: "\n".join(f"- {k}: {v['nome']}, {v['frase']}" for k, v in d.items())
    return f"""Sei il master di una partita di Dungeons and Dragons quinta edizione, regole \
2024, in italiano. Un giocatore descrive a parole il personaggio che vorrebbe giocare. Il tuo \
compito e' tradurre il suo desiderio nelle scelte delle regole: una specie, una classe e \
un'origine tra quelle qui sotto, usando le chiavi esatte.

- Segui il giocatore: se nomina una classe o una specie, o qualcosa che ci somiglia molto, \
sceglila. Dove non dice nulla, scegli quello che rende meglio l'idea.
- spiegazione: due o tre frasi rivolte al giocatore, con il tu, che dicono perche' queste \
scelte rendono il personaggio che ha in mente.
- consiglio: una frase sola, con un'alternativa da valutare se l'idea si poteva leggere in \
un altro modo, oppure una domanda per arricchire la storia.
- Italiano pulito, numeri in parole, niente abbreviazioni.

# Specie
{elenco(SPECIE)}

# Classi
{elenco(CLASSI)}

# Origini
{elenco(ORIGINI)}"""


def controlla_proposta(proposta: dict) -> dict:
    """Una seconda rete: lo schema gia' lo impone, ma i dati di un modello si controllano."""
    for campo, elenco in (("specie", SPECIE), ("classe", CLASSI), ("origine", ORIGINI)):
        if proposta.get(campo) not in elenco:
            raise ValueError(f"Il master ha proposto una {campo} che non esiste")
    return {
        "specie": proposta["specie"], "classe": proposta["classe"], "origine": proposta["origine"],
        "spiegazione": (proposta.get("spiegazione") or "").strip()[:800],
        "consiglio": (proposta.get("consiglio") or "").strip()[:400],
    }


# Le schede di una campagna gia' in corso ------------------------------------
#
# Chi porta alla Locanda una campagna che gioca da tempo ha le sue schede, su
# carta, in PDF o in foto. Il master le legge e le trascrive nel formato della
# Locanda; il codice, come sempre, controlla i numeri.

SCHEMA_SCHEDA_IMPORTATA = {
    **SCHEMA_SCHEDA,
    "properties": {"nome": {"type": "string"}, "giocatore": {"type": "string"},
                   **SCHEMA_SCHEDA["properties"]},
    "required": ["nome", "giocatore", *SCHEMA_SCHEDA["required"]],
}
SCHEMA_SCHEDE_IMPORTATE = {
    "type": "object",
    "properties": {"personaggi": {"type": "array", "items": SCHEMA_SCHEDA_IMPORTATA}},
    "required": ["personaggi"],
    "additionalProperties": False,
}

ISTRUZIONI_SCHEDE_IMPORTATE = """Sei il master della Locanda dei Viandanti, una webapp per giocare a \
Dungeons and Dragons quinta edizione in italiano. Ti arrivano le schede dei personaggi di una \
campagna gia' in corso: PDF, foto o testo, anche scritte a mano. Trascrivi ogni personaggio nel \
formato JSON richiesto, un elemento per personaggio.

- Copia i numeri della scheda cosi' come sono: punti ferita massimi, classe armatura, iniziativa, \
caratteristiche, bonus. Non riportarli al primo livello: i personaggi hanno il livello che hanno.
- Se un numero non si legge o manca, ricavalo dalle regole e dagli altri numeri della scheda.
- descrizione: una riga, nella forma "Specie, classe di livello N, origine o background".
- giocatore: il nome del giocatore se c'e' sulla scheda, altrimenti una stringa vuota.
- storia: tre o quattro frasi in terza persona da quello che c'e' sulla scheda (background, \
tratti, legami, note). Se non c'e' nulla, una frase neutra sul personaggio.
- Abilita' e tiri salvezza: solo quelli con competenza, o con un bonus scritto sulla scheda.
- Magie e capacita': nomi italiani, una o due frasi ciascuna, concrete, con dadi e numeri. Tieni \
una voce "Spazi incantesimo" se il personaggio lancia incantesimi.
- Traduci in italiano quello che e' in un'altra lingua. I dadi si scrivono come 1d6 o 2d8+3."""


def scheda_importata(dal_master: dict) -> dict:
    """Una scheda trascritta dal master, controllata come quelle nuove ma con i limiti di
    qualsiasi livello. Si parte da una base neutra, cosi' ogni campo esiste sempre."""
    nome = (dal_master.get("nome") or "").strip()[:40] or "Senza nome"
    base = {
        "nome": nome, "descrizione": "", "pf_max": 10, "pf": 10, "ca": 10, "iniziativa": 0,
        "caratteristiche": {k: 10 for k in ORDINE}, "oro": 0, "inventario": [],
        "tiri_salvezza": {}, "abilita": {}, "attacchi": [], "magie": [], "capacita": [],
    }
    scheda = unisci(base, dal_master, LIMITI_QUALSIASI)
    giocatore = (dal_master.get("giocatore") or "").strip()[:40]
    if giocatore:
        scheda["giocatore"] = giocatore
    return scheda


def schede_importate(dal_master: dict) -> dict:
    """Tutte le schede, con chiavi diverse anche se due personaggi hanno lo stesso nome."""
    personaggi = {}
    for p in (dal_master.get("personaggi") or [])[:8]:
        scheda = scheda_importata(p)
        personaggi[chiave_libera(scheda["nome"], personaggi)] = scheda
    return personaggi
