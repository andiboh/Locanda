"""The archive of the shops on Supabase: rows, functions of the database and images.

Everything travels as web requests, with two keys: the publishable one only says
which project it is, the token says who is asking. The token carries the role
"botteghe_app" (database/migrations), so whatever happens in this program, the other
apps of the same Supabase project stay closed.
"""

import json
from urllib.parse import quote, urlencode

from workers import fetch

SCHEMA = BUCKET = "botteghe"
PAGE = 1000


class ArchiveError(Exception):
    """Supabase refused or did not answer. `code` is the one of Postgres, when there is one."""

    def __init__(self, message: str, code: str = ""):
        super().__init__(message)
        self.code = code


class Archive:
    def __init__(self, env):
        self.url = env.SUPABASE_URL.rstrip("/")
        self.headers = {"apikey": env.SUPABASE_PUBLISHABLE_KEY, "Authorization": f"Bearer {env.BOTTEGHE_KEY}"}

    async def _send(self, method: str, path: str, body=None, headers: dict | None = None):
        options = {"method": method, "headers": {**self.headers, **(headers or {})}}
        if body is not None:
            options["headers"]["Content-Type"] = "application/json"
            options["body"] = json.dumps(body)
        where = path.split("?")[0]
        try:
            answer = await fetch(self.url + path, **options)
        except Exception as error:  # JavaScript has its own errors, all different
            raise ArchiveError(f"{method} {where}: {error}") from error
        text = await answer.text()
        if not answer.ok:
            try:
                code = json.loads(text).get("code") or ""
            except (ValueError, AttributeError):
                code = ""
            raise ArchiveError(f"{method} {where}: {answer.status} {text[:300]}", code)
        return json.loads(text) if text else None

    # Rows. The filters are those of Supabase: rows("tastes", place="eq.anna").

    async def _table(self, method: str, table: str, filters: dict, body=None) -> list[dict]:
        return await self._send(method, f"/rest/v1/{table}?{urlencode(filters)}", body, {
            "Accept-Profile": SCHEMA, "Content-Profile": SCHEMA, "Prefer": "return=representation"})

    async def rows(self, table: str, **filters) -> list[dict]:
        found = page = await self._table("GET", table, filters)
        # Supabase never gives more than a thousand rows in one answer.
        while len(page) == PAGE and "limit" not in filters:
            page = await self._table("GET", table, {**filters, "offset": len(found)})
            found = found + page
        return found

    async def insert(self, table: str, row: dict) -> dict:
        return (await self._table("POST", table, {}, row))[0]

    async def change(self, table: str, changes: dict, **filters) -> list[dict]:
        """The rows changed: an empty list means that nothing matched."""
        return await self._table("PATCH", table, filters, changes)

    async def delete(self, table: str, **filters) -> list[dict]:
        if not filters:
            raise ValueError("A filter is missing: this would empty the table.")
        return await self._table("DELETE", table, filters)

    async def call(self, function: str, **arguments):
        """One of the functions of the database, for what must happen in one step."""
        return await self._send("POST", f"/rest/v1/rpc/{function}", arguments, {
            "Accept-Profile": SCHEMA, "Content-Profile": SCHEMA})

    # Images

    async def image(self, path: str):
        """The answer of Supabase as it is: the image passes by without being read."""
        return await fetch(f"{self.url}/storage/v1/object/authenticated/{BUCKET}/{quote(path)}", headers=self.headers)

    async def delete_images(self, paths: list[str]) -> None:
        paths = [path for path in paths if path]
        for start in range(0, len(paths), 100):
            await self._send("DELETE", f"/storage/v1/object/{BUCKET}", {"prefixes": paths[start:start + 100]})
