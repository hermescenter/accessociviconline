# SPDX-License-Identifier: AGPL-3.0-or-later
"""MCP su HTTP nella stessa app ASGI di Django (13 MCP-R07, R11, R12, R26): colla, nessuno strumento qui.

- ``/mcp/pub``: profilo pubblico, senza token;
- ``/mcp``: profilo privato con ``Authorization: Bearer`` e gli **stessi token** dell'API (07 API-R16..R21),
  verificati dall'SDK (``TokenVerifier`` + ``AuthSettings``, ambito ``mcp`` richiesto, MCP-R13);
- Streamable HTTP senza stato (ogni richiesta porta il token) e risposte JSON; niente SSE (MCP-R08);
- prima dell'SDK: token in query → revoca e 400 (API-R19), IP bloccato → 429, limiti di frequenza con gli
  stessi contatori dell'API (MCP-R26); un 401 conta come tentativo fallito (API-R21).
"""
import contextlib
import json
from types import SimpleNamespace

from asgiref.sync import sync_to_async
from django.conf import settings
from mcp.server.auth.provider import AccessToken, TokenVerifier
from mcp.server.auth.settings import AuthSettings
from mcp.server.transport_security import TransportSecuritySettings

from aco import mcp as M
from aco.api import audit, frequenza as F
from aco.api import token as tok

PUB, PRIV = "/mcp/pub", "/mcp"


class Verificatore(TokenVerifier):
    """La stessa ``token.verifica`` delle API (hash, scadenza, revoca, confronto in tempo costante)."""

    async def verify_token(self, token: str) -> AccessToken | None:
        t = await sync_to_async(tok.verifica, thread_sensitive=True)(token)
        if t is None:
            return None
        return AccessToken(token=t.prefisso, client_id=str(t.id), scopes=list(t.ambiti or []),
                           expires_at=int(t.scade_il.timestamp()) if t.scade_il else None,
                           claims={"utente_id": t.utente_id, "prefisso": t.prefisso})


def _base() -> str:
    c = settings.CONF
    return (c.url_pubblico or f"http://{c.host}:{c.porta}").rstrip("/")


def _sicurezza() -> TransportSecuritySettings | None:
    """MCP-R09: controllo di Host e Origin contro il DNS rebinding. In locale vale il default dell'SDK."""
    nomi = [h.strip() for h in settings.CONF.allowed_hosts.split(",") if h.strip()]
    if settings.CONF.url_pubblico:
        from urllib.parse import urlsplit

        nomi.append(urlsplit(settings.CONF.url_pubblico).netloc)
    if not nomi:
        return None
    locali = ["127.0.0.1:*", "localhost:*", "[::1]:*"]
    return TransportSecuritySettings(
        enable_dns_rebinding_protection=True,
        allowed_hosts=[*nomi, *[f"{n}:*" for n in nomi], *locali],
        allowed_origins=[*[f"https://{n}" for n in nomi], *[f"http://{h}" for h in locali]])


def _richiesta(scope) -> SimpleNamespace:
    """Quanto basta a ``frequenza.ip_client`` (API-R29)."""
    h = {k.decode("latin-1").lower(): v.decode("latin-1") for k, v in scope.get("headers", [])}
    meta = {"REMOTE_ADDR": (scope.get("client") or ("", 0))[0]}
    if "x-forwarded-for" in h:
        meta["HTTP_X_FORWARDED_FOR"] = h["x-forwarded-for"]
    return SimpleNamespace(META=meta, headers=h)


async def _json(send, stato: int, corpo: dict, extra: list | None = None):
    dati = json.dumps(corpo).encode()
    await send({"type": "http.response.start", "status": stato,
                "headers": [(b"content-type", b"application/json"), (b"content-length", str(len(dati)).encode()),
                            *(extra or [])]})
    await send({"type": "http.response.body", "body": dati})


def _controlli(scope) -> tuple[int, dict, list] | None:
    """Stesse regole del middleware dell'API (07 API-R11, R19, R21, R29). None = si prosegue."""
    from urllib.parse import parse_qs

    r = _richiesta(scope)
    ip = F.ip_client(r)
    query = parse_qs(scope.get("query_string", b"").decode("latin-1"))
    for k in ("token", "access_token", "api_key"):
        for v in query.get(k, []):
            if v.startswith("aco_"):
                tok.revoca_se_esposto(v)
                F.fallimento(ip)
                audit.scrivi(f"mcp.http {scope['path']}", canale="mcp", ip=ip, attore="token:in_query", esito="400")
                return 400, {"detail": "token nella query string: revocato (API-R19)"}, []
    auth = r.headers.get("authorization", "")
    bearer = auth[7:].strip() if auth.lower().startswith("bearer ") else None
    pubblico = scope["path"].startswith(PUB)
    if bearer and (s := F.bloccato(ip)):
        return 429, {"detail": "troppe richieste (troppi tentativi falliti)"}, [(b"retry-after", str(s).encode())]
    if pubblico or not bearer:
        attesa = F.conta("ip:" + F.gruppo(ip), settings.CONF.limite_pubblico_minuto)
    else:
        import hashlib

        attesa = F.conta("token:" + hashlib.sha256(bearer.encode()).hexdigest()[:24], settings.CONF.limite_token_minuto)
    if attesa:
        return 429, {"detail": "troppe richieste (limite al minuto)"}, [(b"retry-after", str(attesa).encode())]
    return None


def _dopo(scope, stato: int):
    """Un 401 con un token è un tentativo fallito (API-R21); 401 e 403 finiscono nell'audit (SEC-R12)."""
    r = _richiesta(scope)
    if stato in (401, 403) and r.headers.get("authorization"):
        ip = F.ip_client(r)
        if stato == 401:
            F.fallimento(ip)
        audit.scrivi(f"mcp.http {scope['path']}", canale="mcp", ip=ip, attore="token:non_valido"
                     if stato == 401 else "token:senza_ambito_mcp", esito=str(stato))


class Applicazione:
    """Django per tutto, tranne ``/mcp`` e ``/mcp/pub`` che vanno all'SDK. Gestisce il lifespan dei due
    gestori di sessione dell'SDK (Django non lo supporta)."""

    def __init__(self, django_app):
        self.django = django_app
        sicurezza = _sicurezza()
        self.pub = M.crea_server(None)
        self.priv = M.crea_server(
            da_token=True, token_verifier=Verificatore(),
            auth=AuthSettings(issuer_url=_base(), resource_server_url=None, required_scopes=["mcp"]))
        comuni = dict(stateless_http=True, json_response=True, transport_security=sicurezza)
        self.app_pub = self.pub.streamable_http_app(streamable_http_path=PUB, **comuni)
        self.app_priv = self.priv.streamable_http_app(streamable_http_path=PRIV, **comuni)

    @contextlib.asynccontextmanager
    async def avvia(self):
        async with contextlib.AsyncExitStack() as pila:
            await pila.enter_async_context(self.pub.session_manager.run())
            await pila.enter_async_context(self.priv.session_manager.run())
            yield

    async def _lifespan(self, receive, send):
        pila = None
        while True:
            m = await receive()
            if m["type"] == "lifespan.startup":
                pila = self.avvia()
                await pila.__aenter__()
                await send({"type": "lifespan.startup.complete"})
            elif m["type"] == "lifespan.shutdown":
                if pila is not None:
                    await pila.__aexit__(None, None, None)
                await send({"type": "lifespan.shutdown.complete"})
                return

    async def __call__(self, scope, receive, send):
        if scope["type"] == "lifespan":
            return await self._lifespan(receive, send)
        path = scope.get("path", "")
        if scope["type"] != "http" or not (path == PRIV or path.startswith(PRIV + "/")):
            return await self.django(scope, receive, send)
        rifiuto = await sync_to_async(_controlli, thread_sensitive=True)(scope)
        if rifiuto is not None:
            return await _json(send, *rifiuto)
        stato = {}

        async def invia(m):
            if m["type"] == "http.response.start":
                stato["s"] = m["status"]
            await send(m)

        app = self.app_pub if path == PUB or path.startswith(PUB + "/") else self.app_priv
        try:
            await app(scope, receive, invia)
        finally:
            if stato.get("s") in (401, 403):
                await sync_to_async(_dopo, thread_sensitive=True)(scope, stato["s"])

