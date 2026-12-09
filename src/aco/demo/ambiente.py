# SPDX-License-Identifier: AGPL-3.0-or-later
"""Ambiente della creazione della demo: orologio simulato, casualità con seme fisso, rete solo locale.

- ``Orologio``: sostituisce ``datetime``/``date`` nei moduli ``aco.*`` già importati e ``django.utils.timezone.now``
  con classi che rispondono l'ora simulata (stesso schema di freezegun: una metaclasse tiene veri gli ``isinstance``).
  Le funzioni che accettano ``ora=`` la ricevono comunque esplicitamente dal motore della demo.
- ``casuale_fisso``: ``secrets`` dei moduli che generano codici di pratica e Message-ID usa un ``random.Random`` con
  seme fisso, così la stessa demo ha gli stessi codici (DEMO-R03).
- ``rete_solo_locale``: ogni connessione o risoluzione di nomi verso indirizzi diversi da 127.0.0.1/::1/localhost
  solleva ``ConnessioneVietata`` e resta registrata in ``tentativi`` (DEMO-R09); i test lo verificano.
"""
from __future__ import annotations

import contextlib
import datetime as _dt
import random
import socket
import sys
from types import SimpleNamespace

_DATETIME = _dt.datetime
_DATE = _dt.date


class _MetaDatetime(type):
    def __instancecheck__(cls, obj):
        return isinstance(obj, _DATETIME)


class _MetaDate(type):
    def __instancecheck__(cls, obj):
        return isinstance(obj, _DATE)


class Orologio:
    """Ora simulata (UTC, con fuso). ``imposta`` la sposta; ``attivo()`` installa le sostituzioni."""

    def __init__(self, inizio: _dt.datetime):
        if inizio.tzinfo is None:
            raise ValueError("ora simulata senza fuso")
        self.ora = inizio
        self._fatti: list[tuple[object, str, object]] = []

    def imposta(self, ora: _dt.datetime) -> None:
        if ora < self.ora:
            raise ValueError(f"l'orologio della demo non torna indietro ({ora} < {self.ora})")
        self.ora = ora

    def _classi(self):
        orologio = self

        class FintoDatetime(_DATETIME, metaclass=_MetaDatetime):
            @classmethod
            def now(cls, tz=None):
                return orologio.ora.astimezone(tz) if tz else orologio.ora.astimezone().replace(tzinfo=None)

            @classmethod
            def utcnow(cls):
                return orologio.ora.astimezone(_dt.timezone.utc).replace(tzinfo=None)

            @classmethod
            def today(cls):
                return cls.now()

        class FintaDate(_DATE, metaclass=_MetaDate):
            @classmethod
            def today(cls):
                from zoneinfo import ZoneInfo

                return orologio.ora.astimezone(ZoneInfo("Europe/Rome")).date()

        return FintoDatetime, FintaDate

    def _metti(self, obj, nome, valore):
        self._fatti.append((obj, nome, getattr(obj, nome)))
        setattr(obj, nome, valore)

    @contextlib.contextmanager
    def attivo(self):
        from django.utils import timezone as dj_tz

        fdt, fd = self._classi()
        for nome, mod in list(sys.modules.items()):
            if not (nome == "aco" or nome.startswith("aco.")) or nome.startswith("aco.demo") or mod is None:
                continue
            if getattr(mod, "datetime", None) is _DATETIME:
                self._metti(mod, "datetime", fdt)
            if getattr(mod, "date", None) is _DATE:
                self._metti(mod, "date", fd)
        self._metti(dj_tz, "now", lambda: self.ora)
        try:
            yield self
        finally:
            while self._fatti:
                obj, nome, prima = self._fatti.pop()
                setattr(obj, nome, prima)


class _SegretiFissi:
    """Le funzioni di ``secrets`` usate da ACO, da un generatore con seme (solo nella demo)."""

    def __init__(self, rng: random.Random):
        self.rng = rng

    def choice(self, seq):
        return self.rng.choice(seq)

    def token_hex(self, n=32):
        return self.rng.randbytes(n).hex()

    def token_bytes(self, n=32):
        return self.rng.randbytes(n)

    def token_urlsafe(self, n=32):
        import base64

        return base64.urlsafe_b64encode(self.rng.randbytes(n)).rstrip(b"=").decode()


@contextlib.contextmanager
def casuale_fisso(seme: int):
    from aco.pec import invio
    from aco.pratiche import servizi

    finto = _SegretiFissi(random.Random(seme))
    prima = [(m, m.secrets) for m in (invio, servizi)]
    for m, _ in prima:
        m.secrets = finto
    try:
        yield finto
    finally:
        for m, s in prima:
            m.secrets = s


# ---------------------------------------------------------------- rete

LOCALI = {"127.0.0.1", "::1", "localhost"}


class ConnessioneVietata(OSError):
    """DEMO-R09: la creazione della demo non esce dalla macchina."""


def _host(indirizzo) -> str:
    if isinstance(indirizzo, tuple):
        return str(indirizzo[0])
    return str(indirizzo)


@contextlib.contextmanager
def rete_solo_locale():
    """Blocca connessioni e risoluzioni di nomi non locali; ``tentativi`` elenca quelli bloccati."""
    tentativi: list[str] = []
    connetti, connetti_ex = socket.socket.connect, socket.socket.connect_ex
    risolvi, crea = socket.getaddrinfo, socket.create_connection

    def _controlla(host):
        if _host(host) not in LOCALI:
            tentativi.append(_host(host))
            raise ConnessioneVietata(f"demo: connessione verso {_host(host)} bloccata (DEMO-R09)")

    def c(self, indirizzo):
        if self.family in (socket.AF_INET, socket.AF_INET6):
            _controlla(indirizzo)
        return connetti(self, indirizzo)

    def cx(self, indirizzo):
        if self.family in (socket.AF_INET, socket.AF_INET6):
            _controlla(indirizzo)
        return connetti_ex(self, indirizzo)

    def g(host, *a, **k):
        if host is not None:
            _controlla(host.decode() if isinstance(host, bytes) else host)
        return risolvi(host, *a, **k)

    def cc(indirizzo, *a, **k):
        _controlla(indirizzo)
        return crea(indirizzo, *a, **k)

    socket.socket.connect, socket.socket.connect_ex = c, cx
    socket.getaddrinfo, socket.create_connection = g, cc
    try:
        yield SimpleNamespace(tentativi=tentativi)
    finally:
        socket.socket.connect, socket.socket.connect_ex = connetti, connetti_ex
        socket.getaddrinfo, socket.create_connection = risolvi, crea
