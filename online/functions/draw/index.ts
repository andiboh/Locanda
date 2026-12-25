// The painter: the only part of the shops that lives inside Supabase.
//
// Google can take a minute to draw, and a Worker of Cloudflare has thirty seconds after
// its answer. This function can wait for 150: it takes a finished prompt from the Worker,
// answers at once, asks Google, puts the image in the bucket and closes the portrait in
// the database. It decides nothing: limits, questions and rights are in online/src.
//
// It is written in TypeScript because Supabase runs nothing else. Its settings:
//   GEMINI_API_KEY             the key of Google
//   DRAW_SECRET                the same word as in the Worker: only the Worker may call it
//   BOTTEGHE_KEY               the token of the role botteghe_app
//   BOTTEGHE_PUBLISHABLE_KEY   the publishable key of the project
// Supabase also gives every function the full key of the project: it is not used here,
// on purpose. "Verify JWT" must be off: the door is DRAW_SECRET.

const GOOGLE = "https://generativelanguage.googleapis.com/v1/models";
const ENDINGS = ["finish_portrait", "finish_guest_portrait"];
const EXTENSIONS: Record<string, string> = { "image/png": ".png", "image/jpeg": ".jpg", "image/webp": ".webp" };
// Supabase stops a function after 150 seconds: the last twenty are for saving.
const SECONDS_TO_DRAW = 130;

type Work = {
  finish: string;                     // the function of the database that closes the portrait
  ending: Record<string, unknown>;    // what it must be told, beside the result
  file: string;                       // where the image goes in the bucket, without extension
  model: string;
  prompt: string;
  image: { mime_type: string; data: string } | null;
};

// A problem to show on the wall, in Italian. `billed`: Google may have drawn, and charged.
class DrawingError extends Error {
  constructor(message: string, public billed = false) {
    super(message);
  }
}

const setting = (name: string) => Deno.env.get(name) ?? "";
const home = () => setting("SUPABASE_URL").replace(/\/$/, "");
const keys = () => ({ apikey: setting("BOTTEGHE_PUBLISHABLE_KEY"), Authorization: `Bearer ${setting("BOTTEGHE_KEY")}` });

async function sameWord(given: string, right: string): Promise<boolean> {
  // Two digests are compared to the end, so the time taken says nothing about the word.
  const digest = async (text: string) => new Uint8Array(await crypto.subtle.digest("SHA-256", new TextEncoder().encode(text)));
  const [a, b] = [await digest(given), await digest(right)];
  return right !== "" && a.reduce((difference, byte, i) => difference | (byte ^ b[i]), 0) === 0;
}

async function askGoogle(work: Work, until: number): Promise<{ data: string; type: string }> {
  const parts: unknown[] = [{ text: work.prompt }];
  if (work.image) parts.push({ inline_data: work.image });
  // How to ask for a square changes from model to model: a refused option is left out,
  // the prompt already asks for it. Too many requests or a busy Google: one more try.
  let options: Record<string, unknown> = { imageConfig: { aspectRatio: "1:1" } };
  for (let busy = 0; ; ) {
    let answer: Response;
    try {
      answer = await fetch(`${GOOGLE}/${encodeURIComponent(work.model)}:generateContent`, {
        method: "POST",
        headers: { "x-goog-api-key": setting("GEMINI_API_KEY"), "content-type": "application/json" },
        body: JSON.stringify({ contents: [{ parts }], generationConfig: { responseModalities: ["TEXT", "IMAGE"], ...options } }),
        signal: AbortSignal.timeout(Math.max(1, until - Date.now())),
      });
      if (answer.ok) {
        const image = finalImage(await answer.json());
        if (image) return image;
        throw new DrawingError("Google non ha restituito un'immagine: prova a cambiare la descrizione o la foto.");
      }
    } catch (error) {
      if (error instanceof DrawingError) throw error;
      // The line dropped after the request had left: better to count one portrait too
      // many than to pass the limit.
      console.error("Google", error);
      throw new DrawingError("Google non risponde: riprova tra poco.", true);
    }
    const text = (await answer.text()).slice(0, 500);
    if (answer.status === 400 && options.imageConfig && /image_?config|aspect_?ratio/i.test(text)) {
      options = {};
    } else if ([429, 503].includes(answer.status) && busy < 2 && until - Date.now() > 60_000) {
      busy += 1;
      await new Promise((done) => setTimeout(done, 5_000 * busy));
    } else {
      console.error("Google", answer.status, text);
      throw new DrawingError(`Google ha risposto ${answer.status}: riprova tra poco.`);
    }
  }
}

// deno-lint-ignore no-explicit-any
function finalImage(payload: any): { data: string; type: string } | null {
  for (const candidate of payload.candidates ?? []) {
    for (const part of candidate.content?.parts ?? []) {
      const image = part.inlineData ?? part.inline_data;
      // "thought": a draft the model made while thinking, not the final image.
      if (image?.data && !part.thought) return { data: image.data, type: image.mimeType ?? image.mime_type ?? "image/png" };
    }
  }
  return null;
}

async function supabase(method: string, path: string, body: BodyInit, type: string): Promise<Response> {
  const answer = await fetch(home() + path, {
    method, body, headers: { ...keys(), "content-type": type, "Content-Profile": "botteghe", "Accept-Profile": "botteghe" },
  });
  if (!answer.ok) throw new Error(`${method} ${path}: ${answer.status} ${(await answer.text()).slice(0, 300)}`);
  return answer;
}

// True if the portrait was still expected.
async function close(work: Work, state: string, file: string, error = "", refund = false): Promise<boolean> {
  const answer = await supabase("POST", `/rest/v1/rpc/${work.finish}`,
    JSON.stringify({ ...work.ending, new_state: state, file, error, refund }), "application/json");
  return await answer.json();
}

async function draw(work: Work): Promise<void> {
  let billed = false;
  try {
    const { data, type } = await askGoogle(work, Date.now() + SECONDS_TO_DRAW * 1000);
    billed = true;
    const file = work.file + (EXTENSIONS[type] ?? ".png");
    const bytes = Uint8Array.from(atob(data), (letter) => letter.charCodeAt(0));
    await supabase("POST", `/storage/v1/object/botteghe/${file}`, bytes, EXTENSIONS[type] ? type : "image/png");
    if (!await close(work, "ready", file)) {
      // Removed while it was being drawn: paid for, but not wanted.
      await supabase("DELETE", "/storage/v1/object/botteghe", JSON.stringify({ prefixes: [file] }), "application/json");
    }
  } catch (error) {
    console.error("Portrait not made", work.file, error);
    const known = error instanceof DrawingError;
    // If this fails too the portrait stays waiting, and the Worker gives it up after a while.
    await close(work, "failed", "", known ? error.message : "Qualcosa è andato storto: riprova.", known ? !error.billed : !billed)
      .catch((problem) => console.error("Not even closed", problem));
  }
}

Deno.serve(async (request) => {
  if (request.method !== "POST" || !await sameWord(request.headers.get("x-draw-secret") ?? "", setting("DRAW_SECRET"))) {
    return new Response("Forbidden", { status: 403 });
  }
  const work: Work = await request.json();
  if (!ENDINGS.includes(work.finish) || !/^(places|sessions)\/[a-z0-9-]+\/\d+$/.test(work.file)) {
    return new Response("Bad request", { status: 400 });
  }
  // The answer leaves now; Supabase keeps the function alive until the drawing is done.
  // @ts-ignore: EdgeRuntime exists only inside Supabase.
  EdgeRuntime.waitUntil(draw(work));
  return new Response(null, { status: 202 });
});
