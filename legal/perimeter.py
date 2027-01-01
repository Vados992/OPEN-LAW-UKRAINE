"""Bound local app traffic. The optional TLS gateway enforces edge limits as well."""

from collections import OrderedDict
import os, time
from fastapi.responses import JSONResponse


class Budget:
    def __init__(self):
        self.items = OrderedDict()

    def allow(self, key, limit, now):
        start, count = self.items.pop(key, (now, 0))
        if now - start >= 60:
            start, count = now, 0
        self.items[key] = (start, count + 1)
        if len(self.items) > 8192:
            self.items.popitem(last=False)
        return count < limit


budget = Budget()


def deny(code):
    headers = {"Cache-Control": "no-store"}
    if code == 429:
        headers["Retry-After"] = "60"
    return JSONResponse(
        {"detail": "Запит відхилено"}, status_code=code, headers=headers
    )


async def precheck(req):
    host = req.headers.get("host", "").lower()
    name = host.split(":")[0]
    public = os.getenv("OLU_PUBLIC_HOST", "").lower()
    if not name or (
        name not in ("127.0.0.1", "localhost", public)
        and not (name == "testserver" and not os.getenv("OLU_DB_ROLE"))
    ):
        return deny(400)
    if req.headers.get("sec-fetch-site") == "cross-site" and req.method not in (
        "GET",
        "HEAD",
    ):
        return deny(403)
    origin = req.headers.get("origin")
    if origin and req.method not in ("GET", "HEAD"):
        allowed = {"https://" + host}
        if name in ("127.0.0.1", "localhost"):
            allowed.add("http://" + host)
        if origin.lower() not in allowed:
            return deny(403)
    path = req.url.path.rstrip("/")
    if path != "/health":
        ip = req.client.host if req.client else "unknown"
        now = time.monotonic()
        if not budget.allow((ip, "all"), 600, now):
            return deny(429)
        if req.method not in ("GET", "HEAD"):
            group, limit = ("write", 100)
            if path == "/api/staff/session":
                group, limit = "login", 15
            elif path in ("/api/ask", "/v1/questions"):
                group, limit = "model", 30
            if not budget.allow((ip, group), limit, now):
                return deny(429)
    if len(req.scope["query_string"]) > 4096:
        return deny(414)
    if req.method not in ("GET", "HEAD"):
        length = req.headers.get("content-length", "0")
        if (
            not length.isascii()
            or not length.isdigit()
            or len(length) > 8
            or int(length) > 32768
        ):
            return deny(413)
        if "transfer-encoding" in req.headers:
            return deny(411)
        if (
            int(length) > 0
            and req.headers.get("content-type", "").split(";")[0].lower()
            != "application/json"
        ):
            return deny(415)
