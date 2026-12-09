# SPDX-License-Identifier: AGPL-3.0-or-later
"""«aco demo crea | elimina» (spec 16 § 9): istanza dimostrativa in una cartella dati separata, mai quella vera.

La cartella si prepara **prima** di caricare Django (config.toml con ``demo = true`` e tutti i job spenti,
segreti.env), poi ``aco.demo.motore`` costruisce l'istanza passando dal codice reale. Una cartella demo si
riconosce dal file ``DEMO.json``: ``elimina`` e ``--sostituisci`` toccano solo cartelle con quel file.
"""
import argparse
import json
import os
import secrets
import shutil
import sys
import time
from pathlib import Path

PREDEFINITA = Path.home() / ".local" / "share" / "accessociviconline-demo"
MARCA = "DEMO.json"
PORTA = 8766  # diversa dalla 8765 dell'istanza vera, per tenerle aperte insieme


def aggiungi_parser(sub):
    d = sub.add_parser("demo", help="istanza dimostrativa con dati realistici e nessuna PEC reale (16 § 9)")
    ds = d.add_subparsers(dest="azione", required=True)
    c = ds.add_parser("crea", help="crea l'istanza demo (riproducibile: stesso seme, stessa demo)")
    c.add_argument("--dati", dest="demo_dati", help=f"cartella della demo (predefinita {PREDEFINITA})")
    c.add_argument("--scala", choices=("piccola", "media", "grande"), default="media",
                   help="piccola ≈ 35 enti (CI, 2 minuti), media ≈ 280 enti e 4.500 PEC e ricevute (15 minuti), grande ≈ 900 enti")
    c.add_argument("--seme", type=int, default=None, help="seme della casualità (predefinito fisso)")
    c.add_argument("--sostituisci", action="store_true", help="ricrea una demo già presente nella cartella")
    c.add_argument("--ocr", action="store_true",
                   help="usa l'OCR se installato (risultati diversi fra macchine con e senza tesseract)")
    c.add_argument("--giorni", type=int, default=None, help=argparse.SUPPRESS)  # solo sviluppo: simulazione più corta
    e = ds.add_parser("elimina", help="cancella la cartella della demo (solo se contiene DEMO.json)")
    e.add_argument("--dati", dest="demo_dati")


def cartella(args) -> Path:
    v = getattr(args, "demo_dati", None) or getattr(args, "dati", None)
    return Path(v).expanduser().resolve() if v else PREDEFINITA


def _vera() -> Path:
    from aco.core.config import PREDEFINITA as VERA

    return VERA.resolve()


def _e_demo(d: Path) -> bool:
    return (d / MARCA).exists()


def prepara(args) -> Path | None:
    """Prima di Django: controlli di sicurezza e cartella pronta. None per «elimina» (non serve Django)."""
    d = cartella(args)
    if d == _vera():
        raise SystemExit(f"{d} è la cartella dati vera di Accesso Civico Online: la demo va in un'altra cartella")
    if args.azione == "elimina":
        if not d.exists():
            print(f"Nessuna demo in {d}")
            return None
        if not _e_demo(d):
            raise SystemExit(f"{d} non contiene {MARCA}: non è una cartella demo, non la cancello")
        shutil.rmtree(d)
        print(f"Demo eliminata: {d}")
        return None
    if d.exists() and any(d.iterdir()):
        if not _e_demo(d):
            raise SystemExit(f"{d} non è vuota e non contiene {MARCA}: scegli un'altra cartella con --dati")
        if not args.sostituisci:
            raise SystemExit(f"In {d} c'è già una demo: --sostituisci per ricrearla, «aco demo elimina» per cancellarla")
        shutil.rmtree(d)
    d.mkdir(mode=0o700, parents=True, exist_ok=True)
    righe = ["# Istanza DEMO di Accesso Civico Online (aco demo crea): dati inventati, nessuna PEC reale.",
             "# Non usare questa cartella per richieste vere (spec 16 § 9).", 'modalita = "locale"', "demo = true",
             f"porta = {PORTA}", "mcp_abilitato = true", "",
             "# Con demo = true tutti i job periodici sono spenti (aco.lavori.tasks.attivo): la demo resta com'è stata",
             "# creata, senza invii, letture o scadenze calcolate con l'ora vera.", ""]
    (d / "config.toml").write_text("\n".join(righe), encoding="utf-8")
    fd = os.open(d / "segreti.env", os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write(f"ACO_SECRET_KEY={secrets.token_urlsafe(50)}\n")
    (d / MARCA).write_text(json.dumps({"formato": "aco.demo/1", "stato": "in_creazione"}), encoding="utf-8")
    os.environ["ACO_DATI"] = str(d)
    return d


def esegui(args) -> int:
    from django.conf import settings

    from aco.cli import comandi
    from aco.demo.motore import SEME, Motore

    d = Path(settings.DATI)
    if not settings.CONF.demo:
        raise SystemExit("la configurazione caricata non è quella di una demo")
    comandi.init()
    inizio = time.monotonic()
    m = Motore(d, scala=args.scala, seme=args.seme if args.seme is not None else SEME, ocr=args.ocr, giorni=args.giorni)
    r = m.esegui()
    r["durata_s"] = round(time.monotonic() - inizio, 1)
    (d / MARCA).write_text(json.dumps(r, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
    (d / "LEGGIMI-DEMO.md").write_text(leggimi(d, r), encoding="utf-8")
    from aco.demo import copertura

    mancano = copertura.mancanti(r["copertura"])
    print(f"\nDemo pronta in {d} ({r['durata_s']} s): {r['conteggi']['pratiche']} pratiche, "
          f"{r['conteggi']['pec_totali']} PEC e ricevute, {r['conteggi']['eventi']} eventi.")
    print(f"Copertura della specifica: {sum(r['copertura'].values())}/{len(r['copertura'])} voci"
          + (f"; mancano: {', '.join(mancano)}" if mancano else ""))
    print(f"Avvio: aco serve --dati {d}   poi http://127.0.0.1:{PORTA}/  (utente {r['credenziali']['utente'][0]}, "
          f"password {r['credenziali']['utente'][1]})")
    if r["connessioni_bloccate"]:
        print(f"ATTENZIONE: connessioni non locali bloccate durante la creazione: {r['connessioni_bloccate']}",
              file=sys.stderr)
        return 1
    return 0


def leggimi(d: Path, r: dict) -> str:
    c = r["credenziali"]
    return f"""# Istanza DEMO di Accesso Civico Online

Creata con `aco demo crea --scala {r['scala']}` (seme {r['seme']}), tempo simulato dal {r['inizio'][:10]} al
{r['fine'][:10]}. **Dati inventati, nessuna PEC reale**: enti e CIG sono reali (IndicePA e campagne
dell'osservatorio analisi-spesa-ict), le risposte degli enti e i documenti sono inventati e marcati «DEMO».

- Avvio: `aco serve --dati {d}` e poi http://127.0.0.1:{PORTA}/
- Utente: `{c['utente'][0]}` / `{c['utente'][1]}`
- Amministratore: `{c['amministratore'][0]}` / `{c['amministratore'][1]}`
- Token API (solo /api/v1): `{c['token_api']}`
- Token MCP: `{c['token_mcp']}`
- Segreto del webhook di esempio: `{c['webhook_segreto']}`

Visita guidata: https://hermescenter.github.io/accessociviconline/demo.html

## Pratiche di esempio per ogni caso

Pagina della pratica: http://127.0.0.1:{PORTA}/io/pratiche/CODICE/

{chr(10).join(f"- {nome}: {', '.join(codici)}" for nome, codici in r.get("vetrina", dict()).items())}
Numeri e copertura della specifica: `DEMO.json` in questa cartella. Per cancellare: `aco demo elimina --dati {d}`.
"""
