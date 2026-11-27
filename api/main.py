import os
import httpx
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, Response, StreamingResponse

UPSTREAM_BASE = os.getenv("UPSTREAM_BASE", "https://api.utim.dev/v1")

app = FastAPI()
app.add_middleware(
    CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"]
)

client = httpx.AsyncClient(timeout=httpx.Timeout(300.0, connect=15.0))


def get_auth(request: Request) -> str:
    # Key typed in Janitor wins; env var is only a fallback
    a = request.headers.get("authorization")
    if a:
        return a
    k = os.getenv("API_KEY")
    return f"Bearer {k}" if k else ""


@app.get("/")
async def root():
    return {"status": "proxy running"}


@app.get("/v1/models")
async def models(request: Request):
    try:
        r = await client.get(
            f"{UPSTREAM_BASE}/models", headers={"Authorization": get_auth(request)}
        )
        return Response(
            r.content,
            status_code=r.status_code,
            media_type=r.headers.get("content-type", "application/json"),
        )
    except Exception as e:
        return JSONResponse({"error": f"Could not reach upstream: {e}"}, status_code=502)


@app.post("/v1/chat/completions")
@app.post("/chat/completions")
async def chat(request: Request):
    try:
        body = await request.json()
    except Exception:
        return JSONResponse({"error": "Invalid JSON"}, status_code=400)

    # Optional: strip fields the provider rejects, e.g. STRIP_FIELDS="top_k,repetition_penalty"
    for f in filter(None, (x.strip() for x in os.getenv("STRIP_FIELDS", "").split(","))):
        body.pop(f, None)

    # Optional: extra system prompt on top of Janitor's
    extra = os.getenv("EXTRA_RULES")
    if extra and isinstance(body.get("messages"), list):
        body["messages"] = [{"role": "system", "content": extra}] + body["messages"]

    url = f"{UPSTREAM_BASE}/chat/completions"
    headers = {"Content-Type": "application/json", "Authorization": get_auth(request)}

    try:
        if body.get("stream"):
            req = client.build_request("POST", url, json=body, headers=headers)
            r = await client.send(req, stream=True)

            if r.status_code >= 400:
                content = await r.aread()
                await r.aclose()
                return Response(
                    content,
                    status_code=r.status_code,
                    media_type=r.headers.get("content-type", "application/json"),
                )

            async def gen():
                try:
                    async for chunk in r.aiter_bytes():
                        yield chunk
                finally:
                    await r.aclose()

            return StreamingResponse(
                gen(),
                media_type=r.headers.get("content-type", "text/event-stream"),
                headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
            )

        r = await client.post(url, json=body, headers=headers)
        return Response(
            r.content,
            status_code=r.status_code,
            media_type=r.headers.get("content-type", "application/json"),
        )
    except Exception as e:
        return JSONResponse(
            {"error": f"Proxy could not reach upstream: {e}"}, status_code=502
        )
