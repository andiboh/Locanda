"""The archive of the online shops, seen from the PC of who runs them.

backup.py and move_in.py use it. Same key and same addresses as the Worker
(online/src/archive.py), read from online/.dev.vars, which stays out of Git.
"""

import os
from pathlib import Path
from urllib.parse import quote

import httpx
from dotenv import dotenv_values

ONLINE = Path(__file__).resolve().parent.parent
CAMPAIGNS = Path(os.environ.get("LOCANDA_CAMPAGNE", ONLINE.parent / "campagne"))
BUCKET = "botteghe"
PAGE = 1000   # Supabase never gives more rows than this in one answer
TYPES = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".webp": "image/webp"}


class Desk:
    def __init__(self, settings: dict | None = None):
        settings = settings or dotenv_values(ONLINE / ".dev.vars")
        missing = [name for name in ("SUPABASE_URL", "SUPABASE_PUBLISHABLE_KEY", "BOTTEGHE_KEY") if not settings.get(name)]
        if missing:
            raise SystemExit(f"In online/.dev.vars manca: {', '.join(missing)}.")
        self.url = settings["SUPABASE_URL"].rstrip("/")
        self.headers = {"apikey": settings["SUPABASE_PUBLISHABLE_KEY"], "Authorization": f"Bearer {settings['BOTTEGHE_KEY']}"}

    def send(self, method: str, path: str, headers: dict | None = None, **options) -> httpx.Response:
        answer = httpx.request(method, self.url + path, headers={
            **self.headers, "Accept-Profile": "botteghe", "Content-Profile": "botteghe", **(headers or {})}, timeout=60, **options)
        if not answer.is_success:
            raise RuntimeError(f"{method} {path.split('?')[0]}: {answer.status_code} {answer.text[:300]}")
        return answer

    def rows(self, table: str, order: str, **filters) -> list[dict]:
        """Every row, one page after the other: the order must leave no ties."""
        found = []
        while True:
            page = self.send("GET", f"/rest/v1/{table}", params={
                **filters, "order": order, "limit": PAGE, "offset": len(found)}).json()
            found += page
            if len(page) < PAGE:
                return found

    def insert(self, table: str, rows: list[dict]) -> None:
        for start in range(0, len(rows), PAGE):
            self.send("POST", f"/rest/v1/{table}", json=rows[start:start + PAGE], headers={"Prefer": "return=minimal"})

    def call(self, function: str, **arguments):
        answer = self.send("POST", f"/rest/v1/rpc/{function}", json=arguments)
        return answer.json() if answer.content else None

    def download(self, file: str) -> bytes:
        return self.send("GET", f"/storage/v1/object/authenticated/{BUCKET}/{quote(file)}").content

    def upload(self, file: str, image: bytes) -> None:
        self.send("POST", f"/storage/v1/object/{BUCKET}/{quote(file)}", content=image,
                  headers={"Content-Type": TYPES[Path(file).suffix], "x-upsert": "true"})

    def delete_images(self, files: list[str]) -> None:
        for start in range(0, len(files), 100):
            self.send("DELETE", f"/storage/v1/object/{BUCKET}", json={"prefixes": files[start:start + 100]})
