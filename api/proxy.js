export const config = { runtime: "edge" }; // edge = streaming works, no short timeout

const UPSTREAM_BASE = "https://api.utim.dev/v1";

const CORS = {
  "Access-Control-Allow-Origin": "*",
  "Access-Control-Allow-Methods": "GET, POST, OPTIONS",
  "Access-Control-Allow-Headers": "*",
};

function withCors(r) {
  const headers = new Headers(r.headers);
  for (const [k, v] of Object.entries(CORS)) headers.set(k, v);
  headers.delete("content-encoding");
  headers.delete("content-length");
  return new Response(r.body, { status: r.status, headers });
}

export default async function handler(request) {
  if (request.method === "OPTIONS") {
    return new Response(null, { headers: CORS });
  }

  // Key typed in Janitor wins; env var is only a fallback
  const auth =
    request.headers.get("authorization") ||
    (process.env.UTIM_API_KEY ? `Bearer ${process.env.UTIM_API_KEY}` : "");

  try {
    // GET = /models check
    if (request.method === "GET") {
      const r = await fetch(`${UPSTREAM_BASE}/models`, {
        headers: { Authorization: auth },
      });
      return withCors(r);
    }

    let body;
    try {
      body = await request.json();
    } catch {
      return Response.json({ error: "Invalid JSON" }, { status: 400, headers: CORS });
    }

    // Optional: strip fields UTIM rejects (env var STRIP_FIELDS="top_k,repetition_penalty")
    if (process.env.STRIP_FIELDS) {
      for (const f of process.env.STRIP_FIELDS.split(",")) delete body[f.trim()];
    }

    // Optional: extra system prompt on top of Janitor's (env var EXTRA_RULES)
    if (process.env.EXTRA_RULES && Array.isArray(body.messages)) {
      body.messages = [{ role: "system", content: process.env.EXTRA_RULES }, ...body.messages];
    }

    const upstream = await fetch(`${UPSTREAM_BASE}/chat/completions`, {
      method: "POST",
      headers: { "Content-Type": "application/json", Authorization: auth },
      body: JSON.stringify(body), // everything Janitor sent, as-is
    });

    return withCors(upstream);
  } catch (e) {
    // Shows the real reason in Janitor instead of a blank 502
    return Response.json(
      { error: `Proxy could not reach upstream: ${e.message}` },
      { status: 502, headers: CORS }
    );
  }
}
