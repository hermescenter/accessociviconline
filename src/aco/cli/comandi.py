# SPDX-License-Identifier: AGPL-3.0-or-later
"""Implementazione dei sottocomandi di «aco» (richiede Django già configurato)."""
import os
import secrets
import shutil
import sqlite3
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path

from django.conf import settings
from django.core.management import call_command

from aco import __version__ as VERSIONE
from aco.core.config import NOME_SEGRETI, crea_segreti

CONFIG_ESEMPIO = """\
# Configurazione di Accesso Civico Online (spec 12 § 6).
# Nessun segreto qui: solo i NOMI delle variabili (es. api_key_env).
modalita = "locale"

[lavori]
# Job periodici huey; false per spegnerli (anche con ACO_LAVORI_DISATTIVATI=nome1,nome2)
indicepa_settimanale = true
pec_invia = true      # ogni minuto: code di invio delle caselle (02 § 5)
pec_leggi = true      # ogni 2 minuti: lettura IMAP e ricevute (02 § 6)
pec_anomalie = true   # ogni 15 minuti: A-24H, invii interrotti (02 § 10)
"""

SEGRETI_ESEMPIO = """\
# Segreti (spec 12 LOC-R40): righe CHIAVE=valore; le variabili d'ambiente ACO_* hanno la precedenza.
"""


def _dati() -> Path:
    return Path(settings.DATI)


def migrazioni_pendenti() -> int:
    from django.db import connection
    from django.db.migrations.executor import MigrationExecutor

    esecutore = MigrationExecutor(connection)
    return len(esecutore.migration_plan(esecutore.loader.graph.leaf_nodes()))


def migra() -> None:
    """Applica le migrazioni; se il database esiste e ce ne sono, prima la copia (LOC-R51)."""
    db = _dati() / "dati.db"
    if db.exists() and db.stat().st_size and migrazioni_pendenti():
        copia = db.with_name(f"dati.db.{VERSIONE}.bak")
        if copia.exists():
            copia = db.with_name(f"dati.db.{VERSIONE}.{datetime.now():%Y%m%dT%H%M%S%f}.bak")
        copia_sqlite(db, copia)
        print(f"Copia del database prima delle migrazioni: {copia}")
    call_command("migrate", interactive=False, verbosity=0)


def init() -> int:
    dati = _dati()
    for sotto in ("", "archivio", "archivio/blobs", "archivio/blobs/sha256", "log"):
        (dati / sotto).mkdir(mode=0o700, parents=True, exist_ok=True)
        if os.name == "posix":
            os.chmod(dati / sotto, 0o700)  # mkdir è filtrato dall'umask e dalle ACL
    if not (dati / "config.toml").exists():
        fd = os.open(dati / "config.toml", os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(CONFIG_ESEMPIO)
    segreti = dati / NOME_SEGRETI
    if not segreti.exists():
        crea_segreti(dati)
        # Chiave Django generata qui (LOC-R40): mai un valore fisso
        with open(segreti, "w", encoding="utf-8") as f:
            f.write(SEGRETI_ESEMPIO + f"ACO_SECRET_KEY={secrets.token_urlsafe(50)}\n")
    migra()
    print(f"Cartella dati pronta: {dati}")
    return 0


def applicazione_asgi():
    """Django, più MCP su HTTP (``/mcp/pub``, ``/mcp`` con token) se abilitato e con l'extra ``[mcp]`` (13 MCP-R05,
    R07): nello stesso processo e nella stessa app ASGI."""
    from django.conf import settings
    from django.core.asgi import get_asgi_application

    app = get_asgi_application()
    if not settings.CONF.mcp_abilitato:
        return app
    try:
        from aco.mcp_http import Applicazione
    except ImportError as e:
        print(f"MCP su HTTP non disponibile: manca l'SDK (pip install 'accessociviconline[mcp]'): {e}")
        return app
    return Applicazione(app)


@contextmanager
def blocco_serve():
    """Un solo «serve» per cartella dati (CA-LOC-21)."""
    percorso = _dati() / "serve.lock"
    f = open(percorso, "a+")
    if os.name == "nt":  # fcntl non esiste su Windows
        import msvcrt

        blocca = lambda: msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)  # noqa: E731
        sblocca = lambda: msvcrt.locking(f.fileno(), msvcrt.LK_UNLCK, 1)  # noqa: E731
    else:
        import fcntl

        blocca = lambda: fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)  # noqa: E731
        sblocca = lambda: fcntl.flock(f, fcntl.LOCK_UN)  # noqa: E731
    try:
        f.seek(0)
        blocca()
    except OSError:  # BlockingIOError su POSIX, PermissionError su Windows
        f.close()
        raise SystemExit(f"Un altro «aco serve» usa già la cartella {_dati()}") from None
    try:
        f.seek(0)
        f.truncate()
        f.write(str(os.getpid()))
        f.flush()
        yield
    finally:
        f.seek(0)
        sblocca()
        f.close()


def avvia_consumer(worker: int = 2):
    """Consumer huey in thread nello stesso processo; start() non installa segnali."""
    from huey.contrib.djhuey import HUEY

    consumer = HUEY.create_consumer(workers=worker, worker_type="thread", periodic=True)
    consumer.start()
    return consumer


def apri_porta(host: str, porta: int):
    """Apre e tiene il socket di ascolto, poi passato a uvicorn (#11: nessuna finestra fra controllo e avvio).

    Restituisce (socket, None) oppure (None, messaggio d'errore in italiano).
    """
    import errno
    import socket

    try:
        return socket.create_server((host, porta)), None
    except OSError as e:
        motivo = e.strerror or str(e)
        if e.errno in (errno.EADDRINUSE, 10048) or getattr(e, "winerror", None) == 10048:
            return None, (f"Impossibile ascoltare su {host}:{porta} ({motivo}): la porta è già in uso, "
                          f"forse da un altro «aco serve». Chiudilo o scegli un'altra porta con «aco serve --porta N».")
        if e.errno in (errno.EACCES, 10013) or getattr(e, "winerror", None) == 10013:
            return None, (f"Impossibile ascoltare su {host}:{porta} ({motivo}): permesso negato; le porte sotto "
                          f"1024 richiedono privilegi. Scegli una porta più alta con «aco serve --porta N».")
        if e.errno in (errno.EADDRNOTAVAIL, 10049) or getattr(e, "winerror", None) == 10049:
            return None, (f"Impossibile ascoltare su {host}:{porta} ({motivo}): l'indirizzo {host} non appartiene "
                          f"a questa macchina. Controlla «--host» (in locale 127.0.0.1).")
        return None, f"Impossibile ascoltare su {host}:{porta} ({motivo})."


def porta_libera(host: str, porta: int) -> str | None:
    """None se host:porta si può aprire, altrimenti il messaggio d'errore."""
    sock, messaggio = apri_porta(host, porta)
    if sock is not None:
        sock.close()
    return messaggio


def serve(host: str, porta: int, worker: int, coda: bool = True) -> int:
    import sys

    import uvicorn

    sock, messaggio = apri_porta(host, porta)
    if sock is None:
        print(messaggio, file=sys.stderr)
        return 2
    with sock, blocco_serve():
        migra()  # LOC-R51: copia del database prima delle migrazioni
        consumer = avvia_consumer(worker) if coda else None
        try:
            # Il socket già aperto passa a uvicorn: nessun altro può prendere la porta nel frattempo
            config = uvicorn.Config(applicazione_asgi(), host=host, port=porta, log_level="info")
            uvicorn.Server(config).run(sockets=[sock])
        finally:
            if consumer is not None:
                consumer.stop(graceful=True)
    return 0


def enti_aggiorna(da_file: str | None = None, forza: bool = False) -> int:
    # Il comando vive nel modulo enti (06 ENT-R01)
    argomenti = [str(Path(da_file).expanduser().resolve())] if da_file else []
    call_command("importa_indicepa", *argomenti, forza=forza)
    return 0


def ambito(args) -> int:
    """18 AMB-R03/R06: «aco ambito aggiorna [--da-file F | --istantanea] [--forza]» e «aco ambito mostra <cf>»."""
    import json

    from aco.enti import ambito as A
    from aco.enti.indicepa import ErroreImport

    if args.azione == "mostra":
        a = A.per_ente(args.codice_fiscale)
        if a is None:
            print(f"nessun record di ambito per {A.cf11(args.codice_fiscale)}")
            return 1
        print(json.dumps(A.documento(a), ensure_ascii=False, indent=1))
        return 0
    try:
        sorgente = str(Path(args.da_file).expanduser().resolve()) if args.da_file else None
        imp = A.importa(sorgente, istantanea=args.istantanea, forza=args.forza)
    except ErroreImport as e:
        print(f"errore: {e}")
        return 1
    print(f"import {imp.id}: {imp.esito}, {imp.righe} enti, sha256 {imp.sha256}{' — ' + imp.nota if imp.nota else ''}")
    return 0


def archivio_verifica() -> int:
    """Codice di uscita 1 se qualche blob manca o è alterato (CA-11)."""
    from aco.core import archivio

    esito = archivio.verifica()
    print(f"Blob verificati: {esito['blob']}, errori: {esito['errori']}")
    for sha in esito["sha_errati"]:
        print(f"  ALTERATO O MANCANTE: {sha}")
    return 1 if esito["errori"] else 0


def copia_sqlite(origine: Path, destinazione: Path) -> None:
    """Copia coerente con l'API di backup online di SQLite, anche a programma acceso."""
    # mode=ro: non crea un database vuoto se l'origine è sparita
    src = sqlite3.connect(f"{Path(origine).resolve().as_uri()}?mode=ro", uri=True)
    os.close(os.open(destinazione, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600))  # mai leggibile da altri
    dst = sqlite3.connect(destinazione)
    try:
        src.backup(dst)
    finally:
        dst.close()
        src.close()
    os.chmod(destinazione, 0o600)


def backup(destinazione: str | None = None) -> Path:
    dati = _dati()
    radice = Path(destinazione).expanduser().resolve() if destinazione else dati / "backup"
    cartella = radice / f"aco-backup-{datetime.now():%Y%m%dT%H%M%S%f}"
    cartella.mkdir(mode=0o700, parents=True)
    arch = dati / "archivio"
    if arch.exists():
        # Prima l'archivio, poi i database: ogni riga di blob copiata ha già il suo file.
        # Archivio append-only: i blob non cambiano; tmp contiene scritture a metà.
        shutil.copytree(arch, cartella / "archivio", dirs_exist_ok=True,
                        ignore=shutil.ignore_patterns("tmp"))
    for nome in ("dati.db", "coda.db"):
        if (dati / nome).exists():
            copia_sqlite(dati / nome, cartella / nome)
    for nome in ("config.toml", "segreti.env"):
        if (dati / nome).exists():
            shutil.copy2(dati / nome, cartella / nome)
            os.chmod(cartella / nome, 0o600)
    print(f"Backup in {cartella}")
    print("Attenzione: contiene password PEC e file privati, proteggilo come la cartella dati (LOC-R63).")
    return cartella


def stato() -> int:
    dati = _dati()
    print(f"Cartella dati: {dati}")
    for nome in ("dati.db", "coda.db", "config.toml", "segreti.env"):
        p = dati / nome
        print(f"  {nome}: {'presente' if p.exists() else 'assente'}")
    from django.db import connection

    nome = str(connection.settings_dict["NAME"])
    in_memoria = nome.startswith("file:") or nome == ":memory:"
    if in_memoria or Path(nome).exists():  # altrimenti la connessione creerebbe un dati.db vuoto
        print(f"Migrazioni da applicare: {migrazioni_pendenti()}")
    blobs = dati / "archivio" / "blobs" / "sha256"
    n = sum(1 for p in blobs.rglob("*") if p.is_file()) if blobs.exists() else 0
    print(f"Blob in archivio: {n}")
    from aco.lavori.tasks import lavori_attivi

    print(f"Job periodici attivi: {', '.join(lavori_attivi()) or 'nessuno'}")
    return 0


def _casella(rif):
    from aco.pratiche.models import CasellaPec

    q = CasellaPec.objects.filter(id=int(rif)) if str(rif).isdigit() else CasellaPec.objects.filter(indirizzo__iexact=rif)
    c = q.first()
    if c is None:
        raise SystemExit(f"Casella non trovata: {rif}")
    return c


def pec(args) -> int:
    """aco pec ... (02 PEC-R07, § 5, § 6, § 10)."""
    import json

    from aco.pec import anomalie, caselle, invio, ricezione
    from aco.pratiche.models import CasellaPec

    stampa = lambda x: print(json.dumps(x, ensure_ascii=False, indent=2, default=str))  # noqa: E731
    if args.azione == "caselle":
        for c in CasellaPec.objects.order_by("id"):
            pausa = f", in pausa fino a {c.pausa_fino_a:%d/%m %H:%M}" if c.pausa_fino_a else ""
            tar = f", taratura {(c.taratura or {}).get('stato')}" if c.taratura else ""
            print(f"{c.id}\t{c.indirizzo}\t{c.ruolo}\t{c.stato}"
                  f"{' (' + c.motivo_sospensione + ')' if c.motivo_sospensione else ''}"
                  f"\tlimiti {c.max_per_minuto or '-'}/min {c.max_per_ora or '-'}/ora {c.max_per_giorno}/giorno{pausa}{tar}")
        return 0
    if args.azione == "taratura":
        from aco.pec import taratura

        tutte = [_casella(args.casella)] if args.casella else list(CasellaPec.objects.exclude(stato="dismessa")
                                                                    .exclude(ruolo="ricezione").order_by("id"))
        for c in tutte:
            if args.avvia:
                massimi = {f"max_per_{k}": v for k in ("minuto", "ora", "giorno")
                           if (v := getattr(args, f"massimo_{k}")) is not None}
                taratura.avvia(c, massimi=massimi, passo=args.passo, attore="utente:cli")
            elif args.ferma:
                taratura.ferma(c)
            elif args.controlla:
                taratura.controlla(c)
        stampa([taratura.riepilogo(CasellaPec.objects.get(id=c.id)) for c in tutte])
        return 0
    if args.azione == "prova-casella":
        esito = caselle.prova(_casella(args.casella))
        stampa(esito)
        return 0 if esito["ok"] else 1
    if args.azione == "riprendi":
        c = _casella(args.casella)
        caselle.cambia_stato(c, "attiva", None, attore="utente:cli", dettaglio="riprendi da CLI")
        print(f"{c.indirizzo}: attiva")
        return 0
    if args.azione == "anomalie":
        stampa(anomalie.controlla())
        return 0
    if args.azione == "invia":
        stampa({args.casella: invio.invia_casella(_casella(args.casella))} if args.casella else invio.invia_tutte())
        return 0
    stampa({args.casella: ricezione.leggi_casella(_casella(args.casella))} if args.casella else ricezione.leggi_tutte())
    return 0


def verifica_audit() -> int:
    """07 SEC-R16: ricalcola la catena dell'audit; codice 1 se alterata."""
    from aco.api import audit

    errori = audit.verifica()
    if errori:
        print(f"audit NON valido: righe {errori[:20]}")
        return 1
    print(f"audit integro, ultimo hash {audit.ultimo_hash()}")
    return 0


def conservazione() -> dict:
    """07 PRIV-R11 e SEC-R15: job notturno idempotente."""
    from datetime import date

    from django.db import transaction

    from aco.api import audit, frequenza
    from aco.api.middleware import pulisci_idempotenza
    from aco.core import eventi

    esito = {"audit_ip": audit.conservazione(), "contatori": frequenza.pulisci(),
             "idempotenza": pulisci_idempotenza(), "audit_errori": audit.verifica()}
    if esito["audit_errori"]:
        import logging

        logging.getLogger("aco.audit").error("catena dell'audit non valida: %s", esito["audit_errori"][:20])
    ancora = _dati() / "stato" / f"audit-{date.today().isoformat()}.txt"
    if not ancora.exists():
        ancora.parent.mkdir(parents=True, exist_ok=True)
        h = audit.ultimo_hash()
        ancora.write_text(h + "\n", encoding="utf-8")
        with transaction.atomic():
            # SEC-R15: nel log pubblico (/api/v1/pub/registro): solo hash e data, nessun dato personale
            eventi.scrivi("audit.ancora", dati={"hash": h, "data": date.today().isoformat()}, pubblico=True)
    return esito
