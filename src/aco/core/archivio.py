# SPDX-License-Identifier: AGPL-3.0-or-later
"""Archivio content-addressed sha256 (01 § 3, ARC-R01..R04). Nessuna cifratura."""
import hashlib
import os
import re
import tempfile
from datetime import datetime, timezone
from pathlib import Path

from django.conf import settings
from django.db import transaction

from aco.core.models import Blob


def radice() -> Path:
    return Path(settings.DATI) / "archivio"


_SHA = re.compile(r"[0-9a-f]{64}")


def percorso(sha: str) -> Path:
    """archivio/blobs/sha256/<h[0:2]>/<h[2:4]>/<h>; rifiuta tutto ciò che non è uno sha256."""
    if not isinstance(sha, str) or not _SHA.fullmatch(sha):
        raise ValueError(f"sha256 non valido: {sha!r}")
    return radice() / "blobs" / "sha256" / sha[:2] / sha[2:4] / sha


def _fsync_cartella(cartella: Path) -> None:
    """Rende durevole la voce di cartella appena creata (ARC-R02). Non esiste su Windows."""
    if os.name != "posix":
        return
    fd = os.open(cartella, os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def _pubblica(tmp: str, finale: Path) -> None:
    """Hardlink atomico; dove i link non esistono (FAT/exFAT, alcuni SMB) os.replace.

    Lo sha è lo stesso, quindi sovrascrivere un file uguale scritto in parallelo è innocuo.
    """
    try:
        os.link(tmp, finale)
    except FileExistsError:
        pass  # stesso contenuto già scritto da un altro processo
    except OSError:
        if not finale.exists():
            os.replace(tmp, finale)


def salva(contenuto: bytes, *, tipo_mime: str = "application/octet-stream",
          nome_origine: str | None = None, privato: bool = False,
          contiene_dati_personali: bool = False) -> Blob:
    """Salva il contenuto una volta sola: prima il file (atomico), poi la riga (ARC-R02)."""
    sha = hashlib.sha256(contenuto).hexdigest()
    finale = percorso(sha)
    if not finale.exists():
        tmp_dir = radice() / "tmp"
        tmp_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
        os.chmod(radice(), 0o700)  # mkdir è filtrato dall'umask
        finale.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=tmp_dir)
        try:
            with os.fdopen(fd, "wb") as f:
                f.write(contenuto)
                f.flush()
                os.fsync(f.fileno())
            os.chmod(tmp, 0o600 if privato else 0o644)
            _pubblica(tmp, finale)
            _fsync_cartella(finale.parent)
        finally:
            if os.path.exists(tmp):
                os.unlink(tmp)
    # INSERT OR IGNORE
    blob, nuovo = Blob.objects.get_or_create(sha256=sha, defaults={
        "byte": len(contenuto), "tipo_mime": tipo_mime, "nome_origine": nome_origine,
        "privato": privato, "contiene_dati_personali": contiene_dati_personali,
        "creato_il": datetime.now(timezone.utc),
    })
    # «privato vince»: un contenuto già pubblico salvato di nuovo come privato si restringe
    if not nuovo and ((privato and not blob.privato) or (contiene_dati_personali and not blob.contiene_dati_personali)):
        blob.privato = blob.privato or privato
        blob.contiene_dati_personali = blob.contiene_dati_personali or contiene_dati_personali
        blob.save(update_fields=["privato", "contiene_dati_personali"])
    if (privato or blob.privato) and os.name == "posix":
        os.chmod(finale, 0o600)
    return blob


def cancella(sha: str, motivo: str) -> bool:
    """Eccezione esplicita all'append-only (14 FIR-R23, 02 PEC-R23b): toglie il file,
    la riga resta con ``cancellato_il`` (sha256, dimensione e tipo restano come prova)."""
    from aco.core import eventi

    blob = Blob.objects.get(sha256=sha)
    if blob.cancellato_il is not None:
        return False
    # il file si toglie solo a transazione confermata: un rollback non lascia righe senza file
    transaction.on_commit(lambda: percorso(sha).unlink(missing_ok=True))
    blob.cancellato_il = datetime.now(timezone.utc)
    blob.save(update_fields=["cancellato_il"])
    eventi.scrivi("archivio.cancellato", dati={"sha256": sha, "motivo": motivo, "byte": blob.byte})
    return True


def leggi(sha: str) -> bytes:
    return percorso(sha).read_bytes()


def _sha_file(p: Path) -> str:
    with open(p, "rb") as f:  # a blocchi: niente blob interi in memoria
        return hashlib.file_digest(f, "sha256").hexdigest()


def verifica() -> dict:
    """Ricalcola lo sha256 di ogni blob non cancellato e controlla il file (ARC-R04)."""
    totale, errori = 0, []
    for blob in Blob.objects.filter(cancellato_il__isnull=True).iterator():
        totale += 1
        p = percorso(blob.sha256)
        if not p.exists() or _sha_file(p) != blob.sha256:
            errori.append(blob.sha256)
    return {"blob": totale, "errori": len(errori), "sha_errati": errori}
