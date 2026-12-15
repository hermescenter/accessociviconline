# SPDX-License-Identifier: AGPL-3.0-or-later
"""Istanza demo (16 § 9, DEMO-R01..R12): creazione «piccola» dal comando vero in un processo a parte, copertura di
ogni stato, transizione, tipo di messaggio e di ricevuta, interpretazione ed esito; nessuna connessione fuori dalla
macchina; fascia DEMO e noindex; cartelle protette."""
import json
import os
import socket
import subprocess
import sys
from pathlib import Path

import pytest

RADICE = Path(__file__).resolve().parent.parent


def _aco(*argomenti, dati: Path, timeout=1800):
    env = {**os.environ, "PYTHONPATH": str(RADICE / "src")}
    env.pop("ACO_DATI", None)
    return subprocess.run([sys.executable, "-m", "aco.cli.principale", "demo", *argomenti, "--dati", str(dati)],
                          capture_output=True, text=True, env=env, timeout=timeout, cwd=RADICE)


# La creazione completa (2-3 minuti) gira su Linux, anche in CI; altrove con ACO_TEST_DEMO=1 (16 CA-TST-06)
pesante = pytest.mark.skipif(sys.platform != "linux" and not os.environ.get("ACO_TEST_DEMO"),
                             reason="creazione della demo: su Linux o con ACO_TEST_DEMO=1")


@pytest.fixture(scope="module")
def demo(tmp_path_factory):
    d = tmp_path_factory.mktemp("demo") / "istanza"
    r = _aco("crea", "--scala", "piccola", dati=d)
    assert r.returncode == 0, r.stdout[-3000:] + r.stderr[-3000:]
    return d, json.loads((d / "DEMO.json").read_text(encoding="utf-8"))


@pesante
def test_copertura_completa(demo):
    """DEMO-R05: ogni voce della specifica compare almeno una volta (le lacune note sono in NON_PRODOTTI)."""
    from aco.demo import copertura

    _, r = demo
    assert copertura.mancanti(r["copertura"]) == []
    assert all(r["copertura"][f"stato:{s}"] for s in ("bozza", "difensore_civico", "potere_sostitutivo", "annullata"))
    assert r["conteggi"]["pratiche_per_stato"] and r["conteggi"]["pec_totali"] > 300


@pesante
def test_nessuna_connessione_esterna(demo):
    """DEMO-R09: durante la creazione nessun tentativo verso indirizzi non locali; le caselle restano su .invalid."""
    d, r = demo
    assert r["connessioni_bloccate"] == []
    import sqlite3

    con = sqlite3.connect(d / "dati.db")
    host = {h for (h,) in con.execute("select smtp_host from casella_pec union select imap_host from casella_pec")}
    assert host and all(h.endswith(".demo.invalid") for h in host)
    config = (d / "config.toml").read_text(encoding="utf-8")
    assert "demo = true" in config


@pesante
def test_dati_reali_e_marcati(demo):
    """DEMO-R04/R06/R07: enti e CIG reali, richiedente fittizio, documenti e risposte marcati come dimostrativi."""
    import sqlite3

    d, r = demo
    con = sqlite3.connect(d / "dati.db")
    assert con.execute("select count(*) from ente").fetchone()[0] > 500  # campione di IndicePA
    rich = dict(con.execute("select tipo, denominazione from richiedente"))
    assert "Associazione Hermes" in rich["persona_giuridica"] and "DEMO" in rich["persona_giuridica"]
    cig = con.execute("select variabili from pratica where campagna_id is not null limit 50").fetchall()
    assert any(json.loads(v).get("cig") for (v,) in cig)
    assert r["fonti"]["file"]["enti.tsv"]["sha256"]
    assert r["risposte_inventate"] > 20 and r["chiamate_llm_finto"]["interpreta"] > 0


def test_cartelle_protette(tmp_path):
    """DEMO-R02: mai la cartella vera, mai una cartella che non è una demo."""
    altra = tmp_path / "non-demo"
    altra.mkdir()
    (altra / "dati.db").write_bytes(b"")
    assert _aco("elimina", dati=altra).returncode != 0 and altra.exists()
    assert _aco("crea", dati=altra).returncode != 0
    from aco.core.config import PREDEFINITA

    assert _aco("crea", dati=PREDEFINITA).returncode != 0


def test_rete_solo_locale():
    from aco.demo import ambiente

    with ambiente.rete_solo_locale() as r:
        with pytest.raises(ambiente.ConnessioneVietata):
            socket.create_connection(("192.0.2.1", 25), timeout=1)
        with pytest.raises(ambiente.ConnessioneVietata):
            socket.getaddrinfo("example.org", 443)
        s = socket.socket()
        s.bind(("127.0.0.1", 0))
        s.listen()
        socket.create_connection(s.getsockname(), timeout=1).close()
        s.close()
    assert r.tentativi == ["192.0.2.1", "example.org"]


@pytest.mark.django_db
def test_fascia_demo_e_noindex(client, settings):
    settings.MIDDLEWARE = [*settings.MIDDLEWARE[:1], "aco.web.demo.FasciaDemo", *settings.MIDDLEWARE[1:]]
    r = client.get("/accesso/")
    html = r.content.decode()
    assert 'id="fascia-demo"' in html and "DEMO — dati inventati, nessuna PEC reale" in html
    assert "X-Robots-Tag" not in r  # la porta della piattaforma (DEMO-R14); in locale la pagina resta noindex
    assert '<meta name="robots" content="noindex, nofollow">' in html
    r = client.get("/io/pratiche/")
    assert r["X-Robots-Tag"] == "noindex, nofollow"


def test_trasporto_solo_locale_in_demo(settings, monkeypatch):
    from aco.pec import trasporto

    monkeypatch.setattr(settings.CONF, "demo", True)
    with pytest.raises(OSError):
        trasporto.controlla_demo("smtp.gestore.it")
    trasporto.controlla_demo("127.0.0.1")
    monkeypatch.setattr(settings.CONF, "demo", False)
    trasporto.controlla_demo("smtp.gestore.it")


def test_lavori_spenti_in_demo(settings, monkeypatch):
    from aco.lavori import tasks

    monkeypatch.setattr(settings.CONF, "demo", True)
    assert tasks.lavori_attivi() == []


def test_orologio_simulato():
    from datetime import date, datetime, timezone

    from aco.demo import ambiente
    from aco.pec import invio
    from aco.pratiche import termini

    o = ambiente.Orologio(datetime(2026, 7, 6, 7, 0, tzinfo=timezone.utc))
    with o.attivo():
        assert invio.datetime.now(timezone.utc) == datetime(2026, 7, 6, 7, 0, tzinfo=timezone.utc)
        assert isinstance(datetime(2026, 1, 1), invio.datetime)  # isinstance resta vero
        assert termini.giorno(datetime(2026, 7, 6, 23, 30, tzinfo=timezone.utc)) == date(2026, 7, 7)
        with pytest.raises(ValueError):
            o.imposta(datetime(2026, 7, 1, tzinfo=timezone.utc))
    assert invio.datetime is datetime


# ---------------------------------------------------------------- istantanea pubblica (08 DL-R06..R09, #24)

def _istantanea(*argomenti, dati: Path):
    env = {**os.environ, "PYTHONPATH": str(RADICE / "src")}
    env.pop("ACO_DATI", None)
    return subprocess.run([sys.executable, "-m", "aco.cli.principale", "--dati", str(dati), "istantanea", *argomenti],
                          capture_output=True, text=True, env=env, timeout=600, cwd=RADICE)


@pytest.fixture(scope="module")
def istantanea(demo, tmp_path_factory):
    d, _ = demo
    out = tmp_path_factory.mktemp("istantanea") / "pubblica"
    r = _istantanea("esporta", "--out", str(out), dati=d)
    assert r.returncode == 0, r.stdout[-3000:] + r.stderr[-3000:]
    return d, out


@pesante
def test_istantanea_solo_campagne_pubbliche(istantanea):
    """DL-R06/R07: solo le campagne pubbliche uscite dalla bozza, con pratiche, log, documenti oscurati e manifest."""
    import csv
    import hashlib
    import sqlite3

    d, out = istantanea
    con = sqlite3.connect(d / "dati.db")
    pubbliche = {c for (c,) in con.execute("select codice from campagna where pubblica=1 "
                                           "and stato not in ('bozza','prova_a_secco')")}
    assert pubbliche and {p.name for p in (out / "campagne").iterdir()} == pubbliche
    for c in pubbliche:
        righe = list(csv.DictReader((out / "campagne" / c / "pratiche.csv").open(encoding="utf-8")))
        n = con.execute("select count(*) from pratica p join campagna c on c.id=p.campagna_id where c.codice=?",
                        (c,)).fetchone()[0]
        assert len(righe) == n and "richiedente" not in righe[0]
    m = json.loads((out / "manifest.json").read_text(encoding="utf-8"))
    assert m["formato"] == "aco.istantanea-pubblica/1" and m["conteggi"]["documenti"] > 0
    for f in m["file"]:
        assert hashlib.sha256((out / f["percorso"]).read_bytes()).hexdigest() == f["sha256"]
    # mai un blob riservato: documenti d'identità, firme, PDF delle richieste, PEC, originali non oscurati
    riservati = {b for (b,) in con.execute(
        "select blob_sha256 from documento_richiedente union select blob_sha256 from firma_autografa "
        "union select pdf_blob from pratica union select eml_blob from messaggio_pec "
        "union select blob_sha256 from documento_ricevuto where blob_oscurato is not blob_sha256") if b}
    assert not {p.name for p in out.rglob("documenti/*")} & riservati


@pesante
@pytest.mark.parametrize("perdita", ["codice_fiscale", "pratica_privata", "campagna_privata", "documento", "file",
                                     "chiave"])
def test_istantanea_controllo_bloccante(istantanea, tmp_path, perdita):
    """DL-R08: ogni tipo di perdita blocca la pubblicazione, senza riportare la stringa riservata."""
    import shutil
    import sqlite3

    d, out = istantanea
    copia = tmp_path / "copia"
    shutil.copytree(out, copia)
    con = sqlite3.connect(d / "dati.db")
    c = next((copia / "campagne").iterdir())
    if perdita == "codice_fiscale":
        segreto = con.execute("select codice_fiscale from richiedente").fetchone()[0]
        (c / "log.jsonl").open("a", encoding="utf-8").write(json.dumps({"nota": segreto.lower()}) + "\n")
    elif perdita == "pratica_privata":
        segreto = con.execute("select p.codice from pratica p join campagna c on c.id=p.campagna_id "
                              "where c.pubblica=0").fetchone()[0]
        (c / "pratiche.jsonl").open("a", encoding="utf-8").write(json.dumps({"codice": segreto}) + "\n")
    elif perdita == "campagna_privata":
        segreto = con.execute("select codice from campagna where pubblica=0").fetchone()[0]
        (copia / "registro.jsonl").open("a", encoding="utf-8").write(json.dumps({"campagna": segreto}) + "\n")
    elif perdita == "documento":
        b = b"carta d'identita"
        import hashlib

        segreto = hashlib.sha256(b).hexdigest()
        (c / "documenti" / segreto).write_bytes(b)
    elif perdita == "file":
        segreto = "dati.db"
        shutil.copy(d / "dati.db", copia / "dati.db")
    else:
        segreto = "-----BEGIN PRIVATE KEY-----"
        (copia / "LEGGIMI.md").open("a", encoding="utf-8").write(segreto + "\n")
    r = _istantanea("controlla", str(copia), dati=d)
    assert r.returncode == 1, r.stdout + r.stderr
    assert "NON pubblicabile" in r.stderr
    if perdita in ("codice_fiscale", "pratica_privata"):
        assert segreto not in r.stderr and segreto.lower() not in r.stderr


@pesante
def test_istantanea_cartella_non_vuota(istantanea):
    d, out = istantanea
    r = _istantanea("esporta", "--out", str(out), dati=d)
    assert r.returncode == 1 and "non è vuota" in r.stderr
