# SPDX-License-Identifier: AGPL-3.0-or-later
"""Firma autografa in immagine (spec 14): foto ripulita con Pillow (FIR-R03..R06),
generatore «a penna» con font OFL inclusi (FIR-R26..R29), conferma e revoca (FIR-R23/R24).

Solo Pillow (dipendenza di fpdf2): niente modelli di rimozione dello sfondo (FIR-R05).
"""
import io
import random
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageFont, ImageOps

CARTELLA_FONT = Path(__file__).parent / "font"
# FIR-R28: font OFL inclusi nel pacchetto, licenza accanto; il primo è il predefinito
FONT = {
    "mrs-saint-delafield": "MrsSaintDelafield-Regular.ttf",
    "allura": "Allura-Regular.ttf",
    "alex-brush": "AlexBrush-Regular.ttf",
    "sacramento": "Sacramento-Regular.ttf",
}
COLORI = {"blu": (0x1A, 0x2B, 0x8C), "nero": (0x11, 0x11, 0x11)}
LARGHEZZA = 600  # px, circa 300 dpi a 5 cm (FIR-R04)
MAX_BYTE = 10 * 1024 * 1024
AVVERTENZA_GENERATA = (
    "Questa firma è prodotta dal computer: non è una firma autografa in senso stretto. La tua istanza "
    "resta valida se la invii dal tuo domicilio digitale iscritto negli elenchi pubblici (INAD o INI-PEC; "
    "una PEC qualsiasi non basta) o se alleghi la copia del tuo documento d'identità (art. 65 CAD).")


class FirmaNonValida(ValueError):
    pass


@dataclass
class Risultato:
    png: bytes
    soglia: int
    avvisi: list = field(default_factory=list)


def otsu(istogramma: list[int]) -> int:
    """Soglia di Otsu su un istogramma a 256 livelli (FIR-R04 punto 2)."""
    totale = sum(istogramma)
    somma = sum(i * n for i, n in enumerate(istogramma))
    s_b = w_b = 0
    migliore, soglia = -1.0, 127
    for t, n in enumerate(istogramma):
        w_b += n
        if w_b == 0:
            continue
        w_f = totale - w_b
        if w_f == 0:
            break
        s_b += t * n
        m_b, m_f = s_b / w_b, (somma - s_b) / w_f
        tra = w_b * w_f * (m_b - m_f) ** 2
        if tra > migliore:
            migliore, soglia = tra, t
    return soglia


def _png(img: Image.Image) -> bytes:
    out = io.BytesIO()
    img.save(out, format="PNG", optimize=True)  # PNG nuovo: nessun metadato della foto (FIR-R03)
    return out.getvalue()


def _controlli(alfa: Image.Image) -> list[str]:
    """FIR-R06: avvisi, non blocchi."""
    w, h = alfa.size
    inchiostro = 1 - alfa.histogram()[0] / (w * h)
    avvisi = []
    if not 0.005 <= inchiostro <= 0.40:
        avvisi.append(f"inchiostro al {inchiostro:.1%}: la foto non sembra una firma, riprova")
    if not 1.5 <= w / h <= 12:
        avvisi.append(f"proporzioni {w / h:.1f}: la foto non sembra una firma, riprova")
    return avvisi


def _colora(alfa: Image.Image, colore: str) -> Image.Image:
    img = Image.new("RGBA", alfa.size, COLORI[colore] + (0,))
    img.putalpha(alfa)
    return img


def _ritaglia(alfa: Image.Image) -> Image.Image:
    box = alfa.getbbox()
    if box is None:
        raise FirmaNonValida("nessun tratto riconosciuto: foglio bianco, penna scura, luce uniforme")
    w, h = box[2] - box[0], box[3] - box[1]
    m = max(2, int(max(w, h) * 0.05))
    return alfa.crop((max(0, box[0] - m), max(0, box[1] - m), min(alfa.width, box[2] + m),
                      min(alfa.height, box[3] + m)))


def da_foto(dati: bytes, colore: str = "blu", correzione: int = 0) -> Risultato:
    """FIR-R03/R04: orientamento EXIF, scala di grigi, Otsu, alfa = inchiostro, ritaglio, 600 px."""
    if len(dati) > MAX_BYTE:
        raise FirmaNonValida("file oltre 10 MB")
    if dati[4:12] in (b"ftypheic", b"ftypheix", b"ftypmif1"):
        raise FirmaNonValida("foto HEIC: esporta la foto in JPEG e riprova")
    try:
        img = Image.open(io.BytesIO(dati))
        img.load()
    except Exception as e:  # noqa: BLE001 - Pillow solleva tipi diversi per i formati
        raise FirmaNonValida(f"immagine non leggibile: {e}") from e
    if min(img.size) < 300 and max(img.size) < 600:
        raise FirmaNonValida("immagine troppo piccola (lato minimo 300 px)")
    img = ImageOps.exif_transpose(img)
    if img.mode in ("RGBA", "LA", "P"):  # firma disegnata già trasparente (FIR-R31): sfondo bianco
        fondo = Image.new("RGBA", img.size, (255, 255, 255, 255))
        img = Image.alpha_composite(fondo, img.convert("RGBA"))
    grigio = img.convert("L")
    soglia = max(1, min(254, otsu(grigio.histogram()) + correzione))
    alfa = grigio.point(lambda v: 255 if v < soglia else 0)
    alfa = _ritaglia(alfa)
    alfa = alfa.resize((LARGHEZZA, max(1, round(alfa.height * LARGHEZZA / alfa.width))), Image.LANCZOS)
    return Risultato(_png(_colora(alfa, colore)), soglia, _controlli(alfa))


def genera(testo: str, font: str = "mrs-saint-delafield", seme: int | None = None,
           colore: str = "blu") -> tuple[Risultato, int]:
    """FIR-R29: resa a 4x, lettere non allineate, tremolio, pressione, opacità variabile; seme salvato."""
    if font not in FONT:
        raise FirmaNonValida(f"font sconosciuto: {font}")
    seme = random.randrange(1, 2**31) if seme is None else seme
    rng = random.Random(seme)
    k = 4
    f = ImageFont.truetype(str(CARTELLA_FONT / FONT[font]), 64 * k)
    larg = int(f.getlength(testo)) + 120 * k
    alfa = Image.new("L", (larg, 160 * k), 0)
    d = ImageDraw.Draw(alfa)
    x, base = 60 * k, 30 * k
    for ch in testo:  # passo 2: scarto verticale ±2 % e piccola rotazione per lettera
        if ch.strip():
            lettera = Image.new("L", (int(f.getlength(ch)) + 40 * k, 150 * k), 0)
            ImageDraw.Draw(lettera).text((20 * k, 10 * k), ch, font=f, fill=255)
            lettera = lettera.rotate(rng.uniform(-3, 3), resample=Image.BICUBIC)
            alfa.paste(255, (x - 20 * k, base + int(rng.uniform(-0.02, 0.02) * 150 * k)), lettera)
        x += int(f.getlength(ch))
    alfa = alfa.rotate(rng.uniform(-4, 2), resample=Image.BICUBIC, expand=True)  # passo 1
    alfa = _ritaglia(alfa)
    alfa = alfa.resize((LARGHEZZA, max(1, round(alfa.height * LARGHEZZA / alfa.width))), Image.LANCZOS)
    w, h = alfa.size
    griglia = []  # passo 3: deformazione MESH 8x4 con spostamenti ±1 px
    for i in range(8):
        for j in range(4):
            box = (i * w // 8, j * h // 4, (i + 1) * w // 8, (j + 1) * h // 4)
            q = [c + rng.uniform(-1, 1) for c in (box[0], box[1], box[0], box[3], box[2], box[3], box[2], box[1])]
            griglia.append((box, q))
    alfa = alfa.transform(alfa.size, Image.MESH, griglia, resample=Image.BICUBIC)
    banda = Image.new("L", alfa.size, 0)  # passo 4: pressione maggiore in una banda casuale
    x0 = rng.randrange(0, max(1, w // 2))
    ImageDraw.Draw(banda).rectangle((x0, 0, x0 + w // 3, h), fill=255)
    alfa = ImageChops.lighter(alfa, ImageChops.multiply(alfa.filter(ImageFilter.MaxFilter(3)), banda))
    alfa = alfa.filter(ImageFilter.GaussianBlur(0.6))
    gradiente = Image.linear_gradient("L").rotate(90, expand=True).resize(alfa.size)  # passo 5
    lo, hi = int(255 * rng.uniform(0.84, 0.92)), 255
    gradiente = gradiente.point(lambda v: lo + (hi - lo) * v // 255)
    alfa = ImageChops.multiply(alfa, gradiente)
    return Risultato(_png(_colora(alfa, colore)), 0, _controlli(alfa.point(lambda v: 255 if v > 40 else 0))), seme


# ---------------------------------------------------------------- conservazione (FIR-R09, R23, R24)

def conferma(richiedente, risultato: Risultato, *, origine: str, colore: str = "blu", font: str | None = None,
             seme: int | None = None):
    """Salva la firma confermata come blob privato e revoca la precedente (cancellandone il file)."""
    from django.db import transaction

    from aco.core import archivio, eventi
    from aco.pratiche.models import FirmaAutografa

    ora = datetime.now(timezone.utc)
    with transaction.atomic():
        revoca(richiedente, motivo="sostituita")
        blob = archivio.salva(risultato.png, tipo_mime="image/png", nome_origine="firma.png", privato=True,
                              contiene_dati_personali=True)
        f = FirmaAutografa.objects.create(richiedente=richiedente, blob=blob, sha256_png=blob.sha256, colore=colore,
                                          soglia=risultato.soglia, origine=origine, font=font, seme=seme,
                                          creata_il=ora, confermata_il=ora)
        eventi.scrivi("firma.confermata", dati={"firma_id": f.id, "origine": origine, "sha256_png": blob.sha256})
    return f


def revoca(richiedente, motivo: str = "revocata") -> int:
    from aco.core import archivio, eventi
    from aco.pratiche.models import FirmaAutografa

    n = 0
    for f in FirmaAutografa.objects.filter(richiedente=richiedente, revocata_il__isnull=True):
        sha = f.blob_id
        f.revocata_il, f.blob = datetime.now(timezone.utc), None
        f.save(update_fields=["revocata_il", "blob"])
        if sha and not FirmaAutografa.objects.filter(blob_id=sha).exists():
            archivio.cancella(sha, motivo=f"firma {motivo}")
        eventi.scrivi("firma.revocata", dati={"firma_id": f.id, "motivo": motivo, "sha256_png": f.sha256_png})
        n += 1
    return n


def attiva(richiedente):
    from aco.pratiche.models import FirmaAutografa

    return FirmaAutografa.objects.filter(richiedente=richiedente, revocata_il__isnull=True,
                                         blob__isnull=False).first()
