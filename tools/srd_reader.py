"""Reads the official SRD PDF into a flat list of blocks, in reading order.

The PDF is laid out in two columns, with tables that sit next to text they do
not belong to: reading the page from top to bottom mixes everything up. But the
file is "tagged": inside it there is a tree that says "this is a heading", "this
is a stat block", "this is a table row", in the order a person would read them.
So we never look at the positions on the page. We follow the tree.

Every node of the tree points to pieces of text by number (page, mcid). Two
passes, then: the text of every piece, and the tree that puts them in order.

Needs pdfplumber, only on the computer that builds the manual:
    pip install pdfplumber
"""

import re
from multiprocessing import Pool

import pdfplumber
import pdfplumber.page as plumber_page
from pdfminer.pdfdocument import PDFDocument
from pdfminer.pdfpage import PDFPage
from pdfminer.pdfparser import PDFParser
from pdfminer.pdftypes import PDFObjRef, resolve1

SOFT_HYPHEN = "\xad"


def _decoded(value) -> str:
    value = resolve1(value)
    if isinstance(value, str):
        return value
    return value.decode("utf-16") if value[:2] in (b"\xfe\xff", b"\xff\xfe") else value.decode("latin-1")


class _NestedTags(plumber_page.PDFPageAggregatorWithMarkedContent):
    """pdfplumber forgets the piece of text it is in after a tag nested inside it.

    Every hyphen at the end of a line is such a nested tag, so half of the lines
    after a hyphen were lost ("un'area associata aha competenza"). A stack
    remembers where we were. A nested tag also says what its characters really
    mean ("ActualText"): nothing for a hyphen that is only there for the line
    break, a space for a tab. We write it in the tag of the characters.
    """

    def begin_tag(self, tag, props=None):
        stack = self.__dict__.setdefault("tag_stack", [])
        stack.append((self.cur_mcid, self.cur_tag))
        props = props if isinstance(props, dict) else {}
        if "MCID" in props:
            self.cur_mcid = props["MCID"]
        if "ActualText" in props:
            self.spans = self.__dict__.get("spans", 0) + 1
            self.cur_tag = f"{self.spans}={_decoded(props['ActualText'])}"
        elif "MCID" in props:
            self.cur_tag = None

    def end_tag(self):
        stack = self.__dict__.setdefault("tag_stack", [])
        self.cur_mcid, self.cur_tag = stack.pop() if stack else (None, None)


plumber_page.PDFPageAggregatorWithMarkedContent = _NestedTags


def _page_texts(job: tuple) -> dict:
    path, numbers = job
    texts: dict = {}
    with pdfplumber.open(path, pages=numbers) as pdf:
        for page in pdf.pages:
            last: dict = {}
            for c in page.chars:
                mcid = c.get("mcid")
                if mcid is None:
                    continue
                key = (page.page_number, mcid)
                before = last.get(mcid)
                last[mcid] = c
                text = c["text"]
                if c["tag"]:
                    # What the PDF says to read here, once, whatever the characters are.
                    text = "" if before and before["tag"] == c["tag"] else c["tag"].partition("=")[2]
                elif before and not before["tag"] and abs(c["top"] - before["top"]) < 4 and c["x0"] - before["x1"] > 3:
                    text = " " + text  # an empty stretch of the line
                texts[key] = texts.get(key, "") + text
            page.close()
    return texts


def _tree(path: str) -> list:
    with open(path, "rb") as f:
        document = PDFDocument(PDFParser(f))
        pages = {p.pageid: n for n, p in enumerate(PDFPage.create_pages(document), 1)}
        root = resolve1(document.catalog["StructTreeRoot"])

        def convert(node, page):
            node = resolve1(node)
            if isinstance(node, int):
                return (page, node)
            if not isinstance(node, dict):
                return None
            if isinstance(node.get("Pg"), PDFObjRef):
                page = pages.get(node["Pg"].objid, page)
            kind = getattr(node.get("Type"), "name", "")
            if kind == "MCR":
                return (page, resolve1(node["MCID"]))
            if kind == "OBJR":
                return None
            children = resolve1(node.get("K", []))
            children = children if isinstance(children, list) else [node["K"]]
            actual = node.get("ActualText")
            return {"tag": getattr(node.get("S"), "name", ""),
                    "actual": None if actual is None else _decoded(actual),
                    "children": [c for c in (convert(k, page) for k in children) if c]}

        kids = resolve1(root["K"])
        return [convert(k, None) for k in (kids if isinstance(kids, list) else [kids])]


def clean(text: str) -> str:
    return re.sub(r"\s+", " ", text.replace(SOFT_HYPHEN, "")).strip()


def read_blocks(path: str) -> list[dict]:
    """[{"style": "SRD_Heading_1", "text": ..., "page": ...} or {"style": "TABLE", "rows": [[...]]}]"""
    with pdfplumber.open(path) as pdf:
        total = len(pdf.pages)
    jobs = [(path, list(range(n, min(n + 10, total + 1)))) for n in range(1, total + 1, 10)]
    texts: dict = {}
    with Pool() as pool:
        tree = pool.apply_async(_tree, (path,))
        for part in pool.imap_unordered(_page_texts, jobs):
            texts.update(part)
        nodes = tree.get()

    def text_of(node) -> str:
        if isinstance(node, tuple):
            return texts.get(node, "")
        if node["actual"] is not None:
            return node["actual"]
        return "".join(text_of(c) for c in node["children"])

    def page_of(node):
        if isinstance(node, tuple):
            return node[0]
        return next((p for p in map(page_of, node["children"]) if p), None)

    def holds_table(node) -> bool:
        return isinstance(node, dict) and (node["tag"] == "Table" or any(map(holds_table, node["children"])))

    blocks: list[dict] = []

    def rows_of(node) -> list:
        if isinstance(node, tuple):
            return []
        if node["tag"] == "TR":
            return [[" ".join(filter(None, (clean(text_of(p)) for p in cell["children"])))
                     for cell in node["children"] if isinstance(cell, dict)]]
        return [row for c in node["children"] for row in rows_of(c)]

    def paragraphs(node) -> list[str]:
        if isinstance(node, tuple):
            return []
        if node["tag"].startswith("SRD_") and not holds_table(node):
            return [t for t in [clean(text_of(node))] if t]
        return [p for c in node["children"] for p in paragraphs(c)]

    def walk(node) -> None:
        if isinstance(node, tuple) or node["tag"] == "TOC":
            return
        if node["tag"] == "Table":
            rows = rows_of(node)
            if max(map(len, rows), default=0) <= 1:
                # A box beside the text ("Giocare su una griglia") is a table of one cell.
                first, *rest = paragraphs(node)
                blocks.append({"style": "SIDEBAR", "text": first, "lines": rest, "page": page_of(node)})
            else:
                blocks.append({"style": "TABLE", "rows": rows, "page": page_of(node)})
            return
        if node["tag"] == "LI" or node["tag"].startswith("SRD_"):
            inside = [c for c in node["children"] if holds_table(c)]
            text = clean("".join(text_of(c) for c in node["children"] if not holds_table(c)))
            if text:
                blocks.append({"style": node["tag"].removeprefix("SRD_"), "text": text, "page": page_of(node)})
            for c in inside:
                walk(c)
            return
        for c in node["children"]:
            walk(c)

    for node in nodes:
        walk(node)
    return blocks
