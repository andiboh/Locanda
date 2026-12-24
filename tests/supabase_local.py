"""A real Supabase on this computer, for the tests of the online shops (needs Docker).

The same programs that run at Supabase (database, web door, image archive), started
empty in containers, with the migration of online/database applied. The database also
holds a table of "another app": the tests check that the key of the shops cannot touch it.
"""

import base64
import hashlib
import hmac
import json
import subprocess
import time
from pathlib import Path

import httpx

HERE = Path(__file__).resolve().parent
ONLINE = HERE.parent / "online"
DATABASE = "supabase/postgres:17.4.1.074"
WEB_DOOR = "postgrest/postgrest:v13.0.7"
IMAGES = "supabase/storage-api:v1.28.0"
FUNCTIONS = "supabase/edge-runtime:v1.70.0"
NAMES = ("botteghe-test-db", "botteghe-test-rest", "botteghe-test-storage", "botteghe-test-draw")
REST, STORAGE, PAINTER = "http://127.0.0.1:54801", "http://127.0.0.1:54802", "http://127.0.0.1:54803"
GOOGLE_PORT = 54804   # where the tests pretend to be Google
DRAW_SECRET = "a-word-between-the-worker-and-the-painter"
SECRET = "only-for-the-tests-of-this-computer-0123456789"

OTHER_APP = """
create table public.secrets_of_another_app (id int primary key, amount numeric);
alter table public.secrets_of_another_app enable row level security;
grant all on public.secrets_of_another_app to service_role;
insert into public.secrets_of_another_app values (1, 42);
insert into storage.buckets (id, name, public) values ('another', 'another', false);
"""


def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def token(role: str) -> str:
    """What Supabase calls a JWT: who one is, signed. Here with a shared word, to need no library."""
    text = ".".join(_b64(json.dumps(part).encode()) for part in (
        {"alg": "HS256", "typ": "JWT"}, {"role": role, "exp": int(time.time()) + 86400}))
    return f"{text}.{_b64(hmac.new(SECRET.encode(), text.encode(), hashlib.sha256).digest())}"


def docker(*arguments: str, **options) -> str:
    return subprocess.run(["docker", *arguments], check=True, capture_output=True, text=True, **options).stdout


def sql(text: str, user: str = "postgres") -> str:
    """As "postgres", the user of the SQL Editor of Supabase: it is not all-powerful."""
    return docker("exec", "-i", "-e", "PGPASSWORD=postgres", NAMES[0], "psql", "-h", "localhost", "-U", user, "-d", "postgres",
                  "-v", "ON_ERROR_STOP=1", "-qtA", input=text)


def wait_for(ready, seconds: int = 90) -> None:
    end = time.time() + seconds
    while True:
        try:
            if ready():
                return
        except (httpx.HTTPError, subprocess.CalledProcessError):
            pass
        if time.time() > end:
            raise TimeoutError("Supabase did not start: look at 'docker logs'.")
        time.sleep(1)


def stop() -> None:
    subprocess.run(["docker", "rm", "-f", "-v", *NAMES], capture_output=True)
    subprocess.run(["docker", "network", "rm", "botteghe-test"], capture_output=True)


def start() -> None:
    stop()
    docker("network", "create", "botteghe-test")
    common = ("--network", "botteghe-test", "-d")
    docker("run", *common, "--name", NAMES[0], "-e", "POSTGRES_PASSWORD=postgres", DATABASE)
    # Twice: during its first start the database opens for a moment and closes again.
    wait_for(lambda: "ready to accept connections" in subprocess.run(
        ["docker", "logs", NAMES[0]], capture_output=True, text=True).stderr.split("PostgreSQL init process complete")[-1])
    wait_for(lambda: sql("alter role authenticator password 'postgres'; alter role supabase_storage_admin password 'postgres'",
                         "supabase_admin") == "")
    docker("run", *common, "--name", NAMES[2], "-p", "127.0.0.1:54802:5000",
           "-e", f"DATABASE_URL=postgres://supabase_storage_admin:postgres@{NAMES[0]}:5432/postgres",
           "-e", f"ANON_KEY={token('anon')}", "-e", f"SERVICE_KEY={token('service_role')}",
           "-e", f"AUTH_JWT_SECRET={SECRET}", "-e", f"PGRST_JWT_SECRET={SECRET}",
           "-e", "STORAGE_BACKEND=file", "-e", "FILE_STORAGE_BACKEND_PATH=/var/lib/storage", "-e", "TENANT_ID=test",
           "-e", "REGION=local", "-e", "GLOBAL_S3_BUCKET=test", IMAGES)
    wait_for(lambda: httpx.get(f"{STORAGE}/status").is_success)
    sql(OTHER_APP)
    for migration in sorted((ONLINE / "database" / "migrations").glob("*.sql")):
        sql(migration.read_text(encoding="utf-8"))
    docker("run", *common, "--name", NAMES[1], "-p", "127.0.0.1:54801:3000",
           "-e", f"PGRST_DB_URI=postgres://authenticator:postgres@{NAMES[0]}:5432/postgres",
           "-e", "PGRST_DB_SCHEMAS=public,botteghe", "-e", "PGRST_DB_ANON_ROLE=anon", "-e", "PGRST_DB_MAX_ROWS=1000",
           "-e", f"PGRST_JWT_SECRET={SECRET}", WEB_DOOR)
    wait_for(lambda: httpx.get(f"{REST}/").status_code < 500)
    docker("run", "-d", "--network", "host", "--name", NAMES[3],
           "-v", f"{HERE / 'painter' / 'main.ts'}:/work/main/index.ts:ro",
           "-v", f"{HERE / 'painter' / 'index.ts'}:/work/painter/index.ts:ro", "-v", f"{ONLINE / 'functions' / 'draw'}:/work/draw:ro",
           "-e", "SUPABASE_URL=https://project.test", "-e", "GEMINI_API_KEY=google", "-e", f"DRAW_SECRET={DRAW_SECRET}",
           "-e", f"BOTTEGHE_KEY={token('botteghe_app')}", "-e", "BOTTEGHE_PUBLISHABLE_KEY=publishable",
           FUNCTIONS, "start", "--main-service", "/work/main", "-p", "54803")
    wait_for(lambda: httpx.post(PAINTER).status_code == 403)


def address(url: str) -> str:
    """From the one address of a Supabase project to the containers."""
    return (url.replace("https://project.test/rest/v1", REST).replace("https://project.test/storage/v1", STORAGE)
            .replace("https://project.test/functions/v1/draw", PAINTER))
