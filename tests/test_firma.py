# SPDX-License-Identifier: AGPL-3.0-or-later
"""Spec 14: foto ripulita (FIR-R03..R06), generatore «a penna» (FIR-R26..R29), conferma e revoca."""
import io

import pytest
from PIL import Image, ImageDraw

from aco import firme
from aco.core import archivio
from aco.core.models import Blob, Evento


def _foto(exif=True) -> bytes:
    img = Image.new("RGB", (1600, 800), (235, 232, 225))  # carta non proprio bianca
    d = ImageDraw.Draw(img)
    d.line([(200, 500), (500, 300), (800, 520), (1100, 280), (1400, 480)], fill=(20, 20, 60), width=14)
    out = io.BytesIO()
    e = Image.Exif()
    if exif:
        e[0x010F] = "TelefonoDiProva"  # Make
        e[0x0112] = 1
    img.save(out, format="JPEG", exif=e.tobytes())
    return out.getvalue()


def test_otsu_separa_due_mode():
    isto = [0] * 256
    isto[30], isto[220] = 100, 900
    assert 30 <= firme.otsu(isto) < 220


def test_foto_ripulita_senza_metadati():
    r = firme.da_foto(_foto(), "blu")
    img = Image.open(io.BytesIO(r.png))
    assert img.mode == "RGBA" and img.width == firme.LARGHEZZA
    assert b"TelefonoDiProva" not in r.png and not img.getexif()
    assert img.getpixel((0, 0))[3] == 0  # sfondo trasparente
    assert img.getchannel("A").getextrema()[1] == 255
    assert r.avvisi == []


def test_foto_non_valida():
    with pytest.raises(firme.FirmaNonValida):
        firme.da_foto(b"non sono un'immagine")
    with pytest.raises(firme.FirmaNonValida, match="HEIC"):
        firme.da_foto(b"\0\0\0\x18ftypheic" + bytes(100))
    bianca = io.BytesIO()
    Image.new("RGB", (800, 400), "white").save(bianca, format="PNG")
    with pytest.raises(firme.FirmaNonValida, match="nessun tratto"):
        firme.da_foto(bianca.getvalue())


@pytest.mark.parametrize("font", sorted(firme.FONT))
def test_generata_riproducibile_con_accenti(font):
    """FIR-R28: copertura di àèéìòóù e apostrofo; FIR-R29: stesso seme, stessa immagine."""
    r1, s1 = firme.genera("Niccolò D'Àlessandro", font, seme=42)
    r2, s2 = firme.genera("Niccolò D'Àlessandro", font, seme=42)
    r3, _ = firme.genera("Niccolò D'Àlessandro", font, seme=43)
    assert s1 == s2 == 42 and r1.png == r2.png != r3.png
    img = Image.open(io.BytesIO(r1.png))
    assert img.mode == "RGBA" and img.width == firme.LARGHEZZA


def test_font_con_licenza_accanto():
    for nome in firme.FONT.values():
        assert (firme.CARTELLA_FONT / nome).exists()
    assert len(list(firme.CARTELLA_FONT.glob("OFL-*.txt"))) >= len(firme.FONT)


@pytest.mark.django_db
def test_conferma_e_revoca_cancellano_il_file(django_capture_on_commit_callbacks):
    from datetime import datetime, timezone

    from aco.core.models import Utente
    from aco.pratiche.models import FirmaAutografa, Richiedente

    ora = datetime(2027, 1, 1, tzinfo=timezone.utc)
    u = Utente.objects.create(email="f@esempio.it", nome_visibile="F", creato_il=ora)
    r = Richiedente.objects.create(utente=u, tipo="persona_fisica", denominazione="Anna Bianchi",
                                   codice_fiscale="BNCNNA80A41H501X", creato_il=ora)
    f1 = firme.conferma(r, firme.da_foto(_foto()), origine="foto")
    p1 = archivio.percorso(f1.blob_id)
    assert p1.exists() and Blob.objects.get(sha256=f1.blob_id).privato
    ris, seme = firme.genera(r.denominazione, seme=7)
    with django_capture_on_commit_callbacks(execute=True):  # il file si toglie dopo il commit
        f2 = firme.conferma(r, ris, origine="generata", font="mrs-saint-delafield", seme=seme)
    f1.refresh_from_db()
    assert f1.revocata_il and f1.blob_id is None and f1.sha256_png and not p1.exists()  # FIR-R23
    assert Blob.objects.get(sha256=f1.sha256_png).cancellato_il is not None
    assert firme.attiva(r) == f2 and (f2.origine, f2.seme) == ("generata", 7)
    assert firme.revoca(r) == 1 and firme.attiva(r) is None
    assert FirmaAutografa.objects.filter(revocata_il__isnull=True).count() == 0
    # eventi privati, senza dati personali
    for ev in Evento.objects.filter(tipo__startswith="firma."):
        assert not ev.pubblico and "Anna" not in str(ev.dati)


@pytest.mark.django_db
def test_conferma_fallita_non_cancella_la_firma_precedente(monkeypatch):
    """Il file della firma revocata si toglie solo a transazione confermata (on_commit)."""
    from datetime import datetime, timezone

    from django.db import transaction

    from aco.core.models import Utente
    from aco.pratiche.models import Richiedente

    ora = datetime(2027, 1, 1, tzinfo=timezone.utc)
    u = Utente.objects.create(email="g@esempio.it", nome_visibile="G", creato_il=ora)
    r = Richiedente.objects.create(utente=u, tipo="persona_fisica", denominazione="Anna Verdi",
                                   codice_fiscale="VRDNNA80A41H501X", creato_il=ora)
    f1 = firme.conferma(r, firme.da_foto(_foto()), origine="foto")
    p1 = archivio.percorso(f1.blob_id)
    ris, _ = firme.genera(r.denominazione, seme=3)

    def rotto(*a, **k):
        raise OSError("disco pieno")

    monkeypatch.setattr(archivio, "salva", rotto)
    with transaction.atomic():
        with pytest.raises(OSError):
            with transaction.atomic():
                firme.conferma(r, ris, origine="generata", font="mrs-saint-delafield", seme=3)
    assert p1.exists() and firme.attiva(r) == f1
