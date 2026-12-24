// The drawing function as it is, inside the runtime of Supabase, with the addresses of
// the internet sent to this computer (see tests/supabase_local.py).
const real = globalThis.fetch;
globalThis.fetch = (address, options) =>
  real(String(address)
    .replace("https://generativelanguage.googleapis.com", "http://127.0.0.1:54804")
    .replace("https://project.test/rest/v1", "http://127.0.0.1:54801")
    .replace("https://project.test/storage/v1", "http://127.0.0.1:54802"), options);
await import("../draw/index.ts");
