import asyncio
from contextlib import asynccontextmanager

import httpx
from fastapi import FastAPI, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import JSONResponse, StreamingResponse
from websockets.asyncio.client import connect
from websockets.exceptions import WebSocketException

HOP_HEADERS = {
    b"connection", b"keep-alive", b"proxy-authenticate", b"proxy-authorization",
    b"proxy-connection", b"te", b"trailer", b"transfer-encoding", b"upgrade",
}


def gateway(app: FastAPI, port: int) -> FastAPI:
    origin = f"http://127.0.0.1:{port}"
    original_lifespan = app.router.lifespan_context

    @asynccontextmanager
    async def lifespan(application):
        async with httpx.AsyncClient(base_url=origin, trust_env=False, timeout=45) as client:
            application.state.original_ui = client
            async with original_lifespan(application):
                yield

    app.router.lifespan_context = lifespan

    @app.api_route("/{path:path}", methods=["GET", "HEAD"], include_in_schema=False)
    async def original_ui(request: Request, path: str):
        # Every API path, including unknown endpoints, stays on the Python side.
        segments = path.split("/")
        if (segments[0].casefold() == "api" or path.startswith("/") or "\\" in path
                or "." in segments or ".." in segments):
            return JSONResponse({"error": "Not found"}, status_code=404)

        # Preserve encoded segments and query parameters without interpreting them as a URL.
        raw_path = request.scope.get("raw_path") or request.url.path.encode()
        url = httpx.URL(origin).copy_with(raw_path=raw_path + (
            b"?" + request.scope["query_string"] if request.scope.get("query_string") else b""
        ))
        headers = [(key, value) for key, value in request.headers.raw
                   if key.lower() not in HOP_HEADERS | {b"host", b"cookie", b"content-length"}]
        client = request.app.state.original_ui
        upstream = None
        try:
            # The request is built directly to avoid applying HTTPX's shared cookie jar.
            upstream = await client.send(httpx.Request(request.method, url, headers=headers), stream=True)
        except (httpx.RequestError, httpx.InvalidURL):
            return JSONResponse({"error": f"Original Roomie frontend is unavailable at {origin}"}, status_code=502)

        async def body():
            try:
                async for chunk in upstream.aiter_raw():
                    yield chunk
            finally:
                await upstream.aclose()

        response = StreamingResponse(body(), status_code=upstream.status_code)
        # Only Python creates browser sessions. The original page components use the REST contract.
        response.raw_headers = [(key.lower(), value) for key, value in upstream.headers.raw
                                if key.lower() not in HOP_HEADERS | {b"set-cookie"}]
        return response

    @app.websocket("/_next/hmr")
    @app.websocket("/_next/webpack-hmr")
    async def hot_reload(socket: WebSocket):
        # Original Next dev waits for this fixed, local channel before client hydration.
        query = socket.url.query
        endpoint = f"ws://127.0.0.1:{port}{socket.url.path}" + ("?" + query if query else "")
        try:
            async with connect(endpoint, origin=origin, proxy=None, open_timeout=8) as remote:
                await socket.accept()

                async def to_next():
                    while True:
                        event = await socket.receive()
                        if event["type"] == "websocket.disconnect":
                            return
                        await remote.send(event["text"] if event.get("text") is not None else event["bytes"])

                async def to_browser():
                    async for message in remote:
                        if isinstance(message, str):
                            await socket.send_text(message)
                        else:
                            await socket.send_bytes(message)

                tasks = [asyncio.create_task(to_next()), asyncio.create_task(to_browser())]
                try:
                    await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
                finally:
                    for task in tasks:
                        task.cancel()
                    await asyncio.gather(*tasks, return_exceptions=True)
        except (OSError, TimeoutError, WebSocketException, WebSocketDisconnect):
            try:
                await socket.close(code=1013)
            except RuntimeError:
                pass

    return app
