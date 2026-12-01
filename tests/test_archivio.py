# SPDX-License-Identifier: AGPL-3.0-or-later
"""Archivio content-addressed (ARC-R01..R04)."""
import hashlib
import shutil
import stat
from pathlib import Path

import pytest
from django.db import IntegrityError

from aco.core import archivio
from aco.core.models import Blob

pytestmark = pytest.mark.django_db

_BASE = Path(__file__).resolve().parent.parent / ".lavoro" / "test-archivio"


@pytest.fixture(autouse=True)
def dati_puliti(settings, request):
    """Cartella archivio nuova per ogni test (mai /tmp)."""
    cartella = _BASE / request.node.name
    shutil.rmtree(cartella, ignore_errors=True)
    settings.DATI = cartella
    yield
    shutil.rmtree(cartella, ignore_errors=True)


def test_salva_percorso_e_dedup():
    dati = b"ricevuta di consegna"
    sha = hashlib.sha256(dati).hexdigest()
    b1 = archivio.salva(dati, tipo_mime="message/rfc822", nome_origine="r.eml")
    b2 = archivio.salva(dati)
    assert b1.sha256 == b2.sha256 == sha
    p = archivio.percorso(sha)
    assert p.parts[-3:] == (sha[:2], sha[2:4], sha) and p.parts[-4] == "sha256"
    assert archivio.leggi(sha) == dati
    assert Blob.objects.count() == 1
    assert not any((archivio.radice() / "tmp").iterdir())


def test_privato_0600():
    b = archivio.salva(b"documento identita " + bytes(8), privato=True)
    assert stat.S_IMODE(archivio.percorso(b.sha256).stat().st_mode) == 0o600


def test_verifica_rileva_alterazione():
    b = archivio.salva(b"contenuto da alterare")
    assert archivio.verifica()["errori"] == 0
    p = archivio.percorso(b.sha256)
    p.chmod(0o644)
    p.write_bytes(b"alterato")
    assert archivio.verifica()["sha_errati"] == [b.sha256]


def test_check_sha_non_valido():
    from django.utils import timezone
    with pytest.raises(IntegrityError):
        Blob.objects.create(sha256="XYZ", byte=1, tipo_mime="x", creato_il=timezone.now())


def test_percorso_rifiuta_sha_non_valido():
    for cattivo in ("../../segreti.env", "ab" * 31 + "/x", "A" * 64, ""):
        with pytest.raises(ValueError):
            archivio.leggi(cattivo)


def test_privato_vince_su_blob_gia_pubblico():
    b = archivio.salva(b"prima pubblico")
    assert stat.S_IMODE(archivio.percorso(b.sha256).stat().st_mode) == 0o644
    archivio.salva(b"prima pubblico", privato=True, contiene_dati_personali=True)
    b.refresh_from_db()
    assert b.privato and b.contiene_dati_personali
    assert stat.S_IMODE(archivio.percorso(b.sha256).stat().st_mode) == 0o600
    archivio.salva(b"prima pubblico")  # un salvataggio pubblico non riapre i permessi
    assert stat.S_IMODE(archivio.percorso(b.sha256).stat().st_mode) == 0o600


def test_salva_senza_hardlink(monkeypatch):
    """FAT/exFAT/SMB: os.link fallisce, si ripiega su os.replace."""
    def niente_link(*a):
        raise PermissionError("link non supportati")

    monkeypatch.setattr(archivio.os, "link", niente_link)
    b = archivio.salva(b"su chiavetta")
    assert archivio.leggi(b.sha256) == b"su chiavetta"
    assert not any((archivio.radice() / "tmp").iterdir())
