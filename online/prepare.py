"""Copies into online/ what the shops share with the Locanda: to run before every deploy
(.github/workflows/publish-shops.yml does it). The copies stay out of Git.

- src/app/: the questions, the styles and the prompts;
- public/static/ and public/pages/: the files of the pages, given by Cloudflare itself.
"""

import shutil
from pathlib import Path

HERE = Path(__file__).resolve().parent
APP = HERE.parent / "app"

MODULES = ("face_ideas.py", "personal_ideas.py", "portrait_words.py", "seasons.py")
PAGES = ("bottega.html", "bottega-ritratto.html", "gestione.html", "personale.html", "personali.html")
STATIC = ("bottega-cartolina.js", "bottega.css", "comune.js", "galleria.css", "personale.css", "personale.js", "style.css",
          "icone", "caratteri")


def fresh(folder: Path) -> Path:
    shutil.rmtree(folder, ignore_errors=True)
    folder.mkdir(parents=True)
    return folder


def main() -> None:
    package = fresh(HERE / "src" / "app")
    (package / "__init__.py").touch()
    for name in MODULES:
        shutil.copy(APP / name, package)
    pages = fresh(HERE / "public" / "pages")
    for name in PAGES:
        shutil.copy(APP / "static" / name, pages)
    static = fresh(HERE / "public" / "static")
    for name in STATIC:
        source = APP / "static" / name
        if source.is_dir():
            shutil.copytree(source, static / name)
        else:
            shutil.copy(source, static)


if __name__ == "__main__":
    main()
