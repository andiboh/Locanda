"""Splits the SRD 5.2.1 (the free D&D rules, 2024 edition) into cards for the master.

    python tools/build_rulebook.py path/to/IT_SRD_CC_v5.2.1.pdf

Writes app/srd/: one JSON file per kind of card, plus classes.json, the level
tables that app/growth.py uses to do the sums. The PDF itself is not kept in
the repository; it is free at https://www.dndbeyond.com/srd.

One card is one thing the master may need at the table: a spell, a monster, a
condition, a class feature. Small cards are the point: the master asks for
"afferrato" and reads ten lines, not a chapter.
"""

import json
import re
import sys
from pathlib import Path

from srd_reader import read_blocks

OUT = Path(__file__).resolve().parent.parent / "app" / "srd"

ATTRIBUTION = (
    'Quest\'opera include materiale tratto dal System Reference Document 5.2.1 ("SRD 5.2.1") di Wizards of '
    "the Coast LLC, disponibile all'indirizzo https://www.dndbeyond.com/srd. Il SRD 5.2.1 è concesso in "
    "licenza ai sensi della licenza di attribuzione 4.0 Internazionale di Creative Commons, disponibile "
    "all'indirizzo https://creativecommons.org/licenses/by/4.0/legalcode.")

CLASSES = ("Barbaro", "Bardo", "Chierico", "Druido", "Guerriero", "Ladro", "Mago", "Monaco", "Paladino",
           "Ranger", "Stregone", "Warlock")

# The Italian PDF calls one spell with two names: this is how its own card is titled.
SPELL_NAMES = {"Saltare": "Salto"}

# Full-page tables: in the tree they come after the text of the chapter, so they
# would end up on the last card before them. Table title -> title of its card.
LOOSE_TABLES = {
    "Abilità": "Competenza nelle abilità", "Lignaggi elfici": "Elfo", "Retaggi immondi": "Tiefling",
    "Equipaggiamento di partenza a livelli superiori": "Iniziare a livelli superiori",
    "Leve dell'apparatus del granchio": "Apparatus del granchio", "Terreno di viaggio": "Passo di viaggio",
    "Armi": "Tabella delle armi", "Armature": "Tabella delle armature",
    "Equipaggiamento d'avventura": "Tabella dell'equipaggiamento d'avventura",
    "Veicoli aerei e imbarcazioni": "Veicoli aerei e imbarcazioni",
}


def is_heading(block: dict, *levels: str) -> bool:
    return any(block["style"] in (f"Heading_{n}", f"Heading_{n}_noTOC") for n in levels)


def tidy_rows(rows: list) -> list:
    """Without the header repeated at the top of a new column of the page."""
    return [r for i, r in enumerate(rows) if any(r) and (i == 0 or r != rows[0])]


def lines_of(block: dict) -> list[str]:
    if block["style"] == "TABLE":
        rows = tidy_rows(block["rows"])
        if rows and rows[0][0] == "" and "MOD" in rows[0]:  # the ability scores of a stat block
            return [", ".join(f"{r[i]} ({r[i + 1]}, salvezza {r[i + 2]})" for r in rows[1:] for i in (0, 4, 8))]
        return [" | ".join(c for c in r if c) for r in rows]
    if block["style"] == "LI":
        return [re.sub(r"^•\s*", "- ", re.sub(r"^(\d+):\s*", r"\1. ", block["text"]))]
    if is_heading(block, "1", "2", "3") or block["style"] == "Stat_Block_Heading":
        return ["", f"## {block['text']}"]
    if block["style"] == "Table_Title":
        return ["", block["text"] + ":"]
    return [block["text"]]


def text_of(blocks: list) -> str:
    return "\n".join(line for b in blocks for line in lines_of(b)).strip()


def split(blocks: list, starts) -> list[tuple[dict | None, list]]:
    """Cuts a list of blocks where starts(i) says so: [(heading, what follows)]."""
    parts: list = [(None, [])]
    for i, b in enumerate(blocks):
        if starts(i):
            parts.append((b, []))
        else:
            parts[-1][1].append(b)
    return parts


class Book:
    def __init__(self, blocks: list) -> None:
        self.cards: dict[str, list] = {}
        self.loose: dict[str, dict] = {}
        kept, i = [], 0
        while i < len(blocks):
            b = blocks[i]
            title = b.get("text", "")
            if b["style"] == "Table_Title" and (title in LOOSE_TABLES or re.match(r"Privilegi de(l|llo) ", title)):
                self.loose[title] = blocks[i + 1]
                i += 2
                continue
            if b["style"] == "SIDEBAR":
                self.add("rules", title, "Riquadro", "\n".join(b["lines"]), b["page"])
                i += 1
                continue
            kept.append(b)
            i += 1
        self.blocks = kept

    def chapter(self, start: str, end: str | None = None) -> list:
        """The blocks between two titles (chapter titles or first-level headings)."""
        def find(title, after=0):
            # Chapters first: "Oggetti magici" is a chapter, and also a paragraph of the equipment.
            for styles in (("Chapter_Title",), ("Heading_1", "Heading_1_noTOC")):
                for i in range(after, len(self.blocks)):
                    if self.blocks[i]["style"] in styles and self.blocks[i]["text"] == title:
                        return i
            raise SystemExit(f"Titolo non trovato nel PDF: {title}")
        first = find(start)
        return self.blocks[first + 1:find(end, first + 1) if end else None]

    def add(self, file: str, title: str, section: str, text: str, page: int, **more) -> None:
        if title and text:
            self.cards.setdefault(file, []).append(
                {"title": title, "section": section, "page": page, **more, "text": text})

    # The chapters of rules: a card for every section and subsection.
    def rules(self, chapter: str, blocks: list, by_item: bool = False) -> None:
        def starts(i):
            b = blocks[i]
            if is_heading(b, "1", "2"):
                return True
            # Named things with a line that describes them: traps, poisons, curses.
            return is_heading(b, "3") and (by_item or (i + 1 < len(blocks)
                                                       and blocks[i + 1]["style"] == "Core_Metadata"))
        parent = ""
        for head, body in split(blocks, starts):
            if head is None:
                self.add("rules", chapter, "", text_of(body), body[0]["page"] if body else 0)
                continue
            if is_heading(head, "1"):
                parent = head["text"]
            section = chapter if is_heading(head, "1") else f"{chapter}, {parent}"
            self.add("rules", head["text"], section, text_of(body), head["page"])

    def spells(self, blocks: list) -> None:
        def starts(i):
            return is_heading(blocks[i], "3") and blocks[i + 1]["style"] == "Core_Metadata"
        for head, body in split(blocks, starts):
            if head is None:
                continue
            kind = body[0]["text"]
            level = re.search(r"di (\d)º livello", kind)
            classes = re.search(r"\(([^)]*)\)", kind)
            self.add("spells", head["text"], kind, text_of(body), head["page"],
                     level=int(level.group(1)) if level else 0,
                     classes=[c.strip() for c in classes.group(1).split(",")] if classes else [])

    def magic_items(self, blocks: list) -> None:
        def starts(i):
            return is_heading(blocks[i], "3") and blocks[i + 1]["style"] == "Core_Metadata"
        for head, body in split(blocks, starts):
            if head is not None:
                self.add("magic_items", head["text"], body[0]["text"], text_of(body[1:]), head["page"])

    def monsters(self, blocks: list, animals: bool = False) -> None:
        group = "Animali" if animals else ""
        for head, body in split(blocks, lambda i: is_heading(blocks[i], "1")
                                or blocks[i]["style"] == "Stat_Block_Title_ToC"):
            if head is None:
                continue
            if is_heading(head, "1"):
                group = head["text"]
                continue
            data = {b["text"].split(" ")[0]: b["text"] for b in body if b["style"] == "Stat_Block_Data"}
            rating = re.match(r"GS (\S+) \((?:PE|PX) ([\d.]+)", data["GS"])
            if not rating:
                raise SystemExit(f"Grado di sfida illeggibile: {head['text']}: {data['GS']}")
            self.add("monsters", head["text"], body[0]["text"], text_of(body[1:]), head["page"], group=group,
                     ac=int(re.match(r"CA (\d+)", data["CA"]).group(1)),
                     hp=int(re.match(r"PF (\d+)", data["PF"]).group(1)),
                     speed=float(re.match(r"Velocità ([\d,]+)", data["Velocità"]).group(1).replace(",", ".")),
                     cr=rating.group(1), xp=int(rating.group(2).replace(".", "")))

    def equipment(self, blocks: list) -> None:
        parent = ""
        for head, body in split(blocks, lambda i: is_heading(blocks[i], "1", "2", "3")):
            if head is None:
                continue
            if is_heading(head, "1"):
                parent = head["text"]
            title, _, price = head["text"].partition(" (")
            text = text_of(body)
            if price:
                text = f"Costo: {price.rstrip(')')}\n{text}"
            self.add("equipment", title, parent, text, head["page"])
        for table, kind in (("Armi", "Arma"), ("Armature", "Armatura")):
            rows = tidy_rows(self.loose[table]["rows"])
            for row in rows[1:]:
                if len([c for c in row if c]) == 1:
                    kind_now = row[0]
                    continue
                self.add("equipment", row[0], kind_now,
                         "\n".join(f"{h}: {v}" for h, v in zip(rows[0][1:], row[1:]) if v != "—"),
                         self.loose[table]["page"])

    def feats(self, blocks: list) -> None:
        for head, body in split(blocks, lambda i: is_heading(blocks[i], "3")):
            if head is not None:
                self.add("feats", head["text"], body[0]["text"], text_of(body), head["page"])

    def origins(self, blocks: list) -> None:
        parent = ""
        for head, body in split(blocks, lambda i: is_heading(blocks[i], "1", "3")):
            if head is None:
                continue
            if is_heading(head, "1"):
                parent = head["text"]
            self.add("origins", head["text"], parent, text_of(body), head["page"])

    def classes(self) -> dict:
        """The cards of the classes, and the tables of the levels for the sums."""
        tables: dict = {}
        for n, name in enumerate(CLASSES):
            blocks = (self.chapter(name, CLASSES[n + 1]) if n + 1 < len(CLASSES)
                      else self.chapter(name, "Origini dei personaggi"))
            level_table = next(self.loose[t] for t in self.loose
                               if t.startswith("Privilegi") and t.split(" ")[-1] == name.lower())
            header, rows = self.level_table(level_table["rows"])
            traits = dict(r[:2] for r in next(b for b in blocks if b["style"] == "TABLE")["rows"])
            hit_die = int(re.match(r"D(\d+)", traits["Dado Vita"]).group(1))
            levels = [self.level(header, r) for r in rows]
            if [lv["level"] for lv in levels] != list(range(1, 21)):
                raise SystemExit(f"Tabella dei livelli incompleta: {name}")
            tables[name.lower()] = entry = {"name": name, "hit_die": hit_die, "levels": levels, "features": [],
                                            "subclass": "", "spells": {}}
            subclass = ""
            spell_level = 0

            def starts(i, blocks=blocks):
                return is_heading(blocks[i], "2", "3")
            for head, body in split(blocks, starts):
                if head is None:
                    self.add("classes", name, "Classe", text_of(body) + f"\n\nPrivilegi per livello:\n"
                             + "\n".join(" | ".join(r) for r in [header, *rows]), body[0]["page"])
                    continue
                title = head["text"]
                if title.startswith("Sottoclasse de"):
                    subclass = entry["subclass"] = title.partition(": ")[2]
                    self.add("classes", subclass, f"Sottoclasse: {name}", text_of(body), head["page"])
                elif title.startswith("Lista degli incantesimi"):
                    for b in body:
                        if b["style"] == "Table_Title":
                            found = re.search(r"(\d)º livello", b["text"])
                            spell_level = int(found.group(1)) if found else 0
                        elif b["style"] == "TABLE":
                            entry["spells"].setdefault(str(spell_level), []).extend(
                                SPELL_NAMES.get(r[0], r[0]) for r in tidy_rows(b["rows"])[1:])
                    self.add("classes", f"Incantesimi da {name.lower()}", f"Lista, {name}", "\n".join(
                        ("Trucchetti" if lv == "0" else f"Livello {lv}") + ": " + ", ".join(names)
                        for lv, names in entry["spells"].items()), head["page"])
                elif found := re.match(r"Livello (\d+): (.+)", title):
                    level, feature = int(found.group(1)), found.group(2)
                    feature = feature[0].upper() + feature[1:]
                    entry["features"].append({"level": level, "name": feature, "subclass": bool(subclass)})
                    self.add("classes", feature, f"{name}, {subclass + ', ' if subclass else ''}livello {level}",
                             text_of(body), head["page"], level=level, of=name.lower())
                elif body and title not in ("Come personaggio di 1º livello", "Come personaggio multiclasse"):
                    self.add("classes", title, name, text_of(body), head["page"])
        return tables

    @staticmethod
    def level_table(rows: list) -> tuple[list, list]:
        first, spells = rows[0], rows[0][-1].startswith("—Slot")
        header = first
        if spells:
            # The header has two rows, and the second lacks the cells that span both.
            slots = [f"Slot di livello {n}" for n in rows[1] if n.isdigit()]
            header = ["Livello", "Bonus di competenza", "Privilegi di classe",
                      *(h or "Trucchetti" for h in first[3:-1]), *slots]
        body = [r for r in rows if r[0].isdigit()]
        for r in body:
            if len(r) != len(header):
                raise SystemExit(f"Riga con {len(r)} colonne, attese {len(header)}: {r}")
        return header, body

    @staticmethod
    def level(header: list, row: list) -> dict:
        cells = dict(zip(header, row))
        number = lambda v: int(v) if v and v.isdigit() else 0  # noqa: E731
        slots = {h.rsplit(" ", 1)[1]: number(v) for h, v in cells.items()
                 if h.startswith("Slot di livello ") and number(v)}
        if "Livello di slot" in cells:  # the warlock: few slots, all of the same level
            slots = {cells["Livello di slot"]: number(cells["Slot incantesimo"])}
        known = {"Livello", "Bonus di competenza", "Privilegi di classe", "Trucchetti", "Incantesimi preparati",
                 "Slot incantesimo", "Livello di slot"}
        return {"level": int(cells["Livello"]), "proficiency": int(cells["Bonus di competenza"]),
                "cantrips": number(cells.get("Trucchetti")), "prepared": number(cells.get("Incantesimi preparati")),
                "slots": slots,
                "extra": {h: v for h, v in cells.items()
                          if h not in known and not h.startswith("Slot di livello ") and v != "—"}}

    def place_loose_tables(self) -> None:
        every = [c for cards in self.cards.values() for c in cards]
        for title, table in self.loose.items():
            if title not in LOOSE_TABLES:
                continue  # the level tables are already on the card of their class
            text = f"{title}:\n{text_of([table])}"
            target = next((c for c in every if c["title"] == LOOSE_TABLES[title]), None)
            if target:
                target["text"] += "\n\n" + text
            else:
                self.add("equipment", LOOSE_TABLES[title], "Equipaggiamento", text, table["page"])


def number(text: str) -> int:
    return int(text.replace(".", ""))


def sums(book: Book) -> dict:
    """The tables the program uses for experience, taken from the text and not typed by hand."""
    def table(title):
        at = next(i for i, b in enumerate(book.blocks) if b.get("text") == title and b["style"] == "Table_Title")
        return [r for r in book.blocks[at + 1]["rows"]]
    advancement = [r for r in table("Avanzamento dei personaggi") if r[0].isdigit()]
    budget = [r for r in table("Budget di PE per personaggio") if r[0].isdigit()]
    by_rating = {}
    for r in table("Punti esperienza per grado di sfida")[1:]:
        # Two columns side by side. Zero is worth "0 o 10": ten, the creature was a danger.
        for rating, xp in ((r[0], r[1]), (r[-2], r[-1])):
            by_rating[rating] = number(xp.split(" o ")[-1])
    return {"xp_for_challenge": by_rating, "xp_for_level": [number(r[1]) for r in advancement],
            "xp_budget": {r[0]: dict(zip(("facile", "media", "difficile"), map(number, r[1:]))) for r in budget}}


def build(pdf: str) -> None:
    book = Book(read_blocks(pdf))
    book.rules("Come si gioca", book.chapter("Come si gioca", "Creazione del personaggio"))
    book.rules("Creazione del personaggio", book.chapter("Creazione del personaggio", "Classi"))
    classes = book.classes()
    book.origins(book.chapter("Origini dei personaggi", "Talenti"))
    book.feats(book.chapter("Talenti", "Equipaggiamento"))
    book.equipment(book.chapter("Equipaggiamento", "Ottenere incantesimi"))
    book.rules("Incantesimi", [{"style": "Heading_1", "text": "Ottenere incantesimi", "page": 118},
                               *book.chapter("Ottenere incantesimi", "Descrizioni degli incantesimi")])
    book.spells(book.chapter("Descrizioni degli incantesimi", "Glossario delle regole"))
    book.rules("Glossario", book.chapter("Glossario delle regole", "Strumenti di gioco"), by_item=True)
    book.rules("Strumenti di gioco", book.chapter("Strumenti di gioco", "Oggetti magici"))
    book.rules("Oggetti magici", book.chapter("Oggetti magici", "Oggetti magici A–Z"))
    book.magic_items(book.chapter("Oggetti magici A–Z", "Mostri"))
    book.rules("Mostri", book.chapter("Mostri", "Mostri A–Z"))
    book.monsters(book.chapter("Mostri A–Z", "Animali"))
    book.monsters(book.chapter("Animali"), animals=True)
    book.place_loose_tables()
    totals = sums(book)
    for card in book.cards["monsters"]:
        # One misprint in the PDF (the archmage, 8.000 instead of 8.400): the table is right.
        if card["xp"]:
            card["xp"] = totals["xp_for_challenge"][card["cr"]]

    OUT.mkdir(parents=True, exist_ok=True)
    for file, cards in book.cards.items():
        # One card per line: a change in one card is one line in git.
        body = ",\n".join(json.dumps(c, ensure_ascii=False) for c in cards)
        (OUT / f"{file}.json").write_text(f"[\n{body}\n]\n", encoding="utf-8")
        print(f"{file}: {len(cards)} schede, {sum(len(c['text']) for c in cards):,} caratteri")
    progress = {**totals, "classes": classes}
    (OUT / "progression.json").write_text(json.dumps(progress, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    (OUT / "LICENZA.md").write_text(
        f"# Le regole in questa cartella\n\n{ATTRIBUTION}\n\nIl testo è stato diviso in schede da "
        "`tools/build_rulebook.py`, senza riscriverlo.\n", encoding="utf-8")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit(__doc__)
    build(sys.argv[1])
