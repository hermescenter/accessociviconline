# SPDX-License-Identifier: AGPL-3.0-or-later
"""Test del comando «aco» e dei job periodici."""
import sqlite3

import pytest
from _ambiente import modo_ok
from django.conf import settings

from aco.cli import comandi
from aco.cli.principale import main
from aco.lavori import tasks


@pytest.fixture
def dati(tmp_path, settings):
    settings.DATI = tmp_path / "dati"
    return settings.DATI


@pytest.mark.django_db
def test_init_crea_cartella(dati, capsys):
    assert main(["init"]) == 0
    assert (dati / "config.toml").exists()
    assert modo_ok(dati / "segreti.env", 0o600)
    assert (dati / "archivio" / "blobs" / "sha256").is_dir()
    assert main(["init"]) == 0  # idempotente


@pytest.mark.django_db
def test_stato(dati, capsys):
    main(["init"])
    assert main(["stato"]) == 0
    out = capsys.readouterr().out
    assert "Migrazioni da applicare: 0" in out
    assert "indicepa_settimanale" in out


def test_backup_coerente(dati, tmp_path):
    dati.mkdir(parents=True)
    con = sqlite3.connect(dati / "dati.db")
    con.execute("PRAGMA journal_mode=WAL")
    con.execute("create table t(x)")
    con.execute("insert into t values (42)")
    con.commit()  # connessione lasciata aperta: backup "a caldo"
    blob = dati / "archivio" / "blobs" / "sha256" / "ab" / "abcd"
    blob.parent.mkdir(parents=True)
    blob.write_bytes(b"x")
    out = comandi.backup(str(tmp_path / "bk"))
    con.close()
    copia = sqlite3.connect(out / "dati.db")
    assert copia.execute("select x from t").fetchone() == (42,)
    assert modo_ok(out / "dati.db", 0o600)
    assert (out / "archivio" / "blobs" / "sha256" / "ab" / "abcd").read_bytes() == b"x"


def test_secondo_serve_rifiutato(dati):
    dati.mkdir(parents=True)
    with comandi.blocco_serve():
        with pytest.raises(SystemExit, match="Un altro"):
            with comandi.blocco_serve():
                pass


def test_enti_aggiorna_chiama_import(monkeypatch):
    chiamati = []
    monkeypatch.setattr(comandi, "call_command", lambda *a, **k: chiamati.append(a))
    assert main(["enti", "aggiorna"]) == 0
    assert chiamati == [("importa_indicepa",)]


def test_lavori_disattivabili(dati, monkeypatch):
    dati.mkdir(parents=True)
    chiamati = []
    monkeypatch.setattr(tasks, "call_command", lambda *a, **k: chiamati.append(a))
    assert tasks.lavori_attivi() == list(tasks.LAVORI)
    monkeypatch.setenv("ACO_LAVORI_DISATTIVATI", "indicepa_settimanale")
    assert tasks.esegui_indicepa() is False
    monkeypatch.delenv("ACO_LAVORI_DISATTIVATI")
    (dati / "config.toml").write_text("[lavori]\nindicepa_settimanale = false\n")
    assert tasks.lavori_attivi() == ["pec_invia", "pec_leggi", "pec_anomalie", "scadenze", "pec_minimizza", "pec_taratura",
                                    "campagne_giro", "campagne_controlli", "risposte_interpreta", "risposte_descrivi",
                                    "webhook_consegna", "conservazione"]
    monkeypatch.setenv("ACO_LAVORI_DISATTIVATI", "pec_invia")
    assert tasks.esegui_pec("pec_invia") is None
    (dati / "config.toml").write_text("")
    assert tasks.esegui_indicepa() is True and chiamati == [("importa_indicepa",)]


def test_job_registrato_in_huey():
    from huey.contrib.djhuey import HUEY

    nomi = [t.__name__ for t in HUEY._registry._periodic_tasks]
    # una sola registrazione (prima ce n era una seconda in enti/tasks.py che ignorava lo spegnimento)
    assert sum("indicepa" in n for n in nomi) == 1


def test_consumer_in_thread(dati):
    dati.mkdir(parents=True)
    c = comandi.avvia_consumer(1)
    c.stop(graceful=True)


def test_inoltro_django(capsys):
    assert main(["version"]) == 0
    assert capsys.readouterr().out.startswith("5.")
    assert settings.configured


def test_enti_aggiorna_da_file(monkeypatch, tmp_path):
    chiamati = []
    monkeypatch.setattr(comandi, "call_command", lambda *a, **k: chiamati.append((a, k)))
    f = tmp_path / "ipa.csv"
    assert main(["enti", "aggiorna", "--da-file", str(f), "--forza"]) == 0
    assert chiamati == [(("importa_indicepa", str(f.resolve())), {"forza": True})]


def test_backup_destinazione_predefinita_e_codice_uscita(dati):
    dati.mkdir(parents=True)
    sqlite3.connect(dati / "dati.db").close()
    assert main(["backup"]) == 0
    copie = list((dati / "backup").glob("aco-backup-*"))
    assert len(copie) == 1 and (copie[0] / "dati.db").exists()


@pytest.mark.django_db
def test_archivio_verifica_cli(dati, capsys):
    from aco.core import archivio

    dati.mkdir(parents=True)
    blob = archivio.salva(b"contenuto")
    assert main(["archivio", "verifica"]) == 0
    p = archivio.percorso(blob.sha256)
    p.chmod(0o600)
    p.write_bytes(b"alterato")
    assert main(["archivio", "verifica"]) == 1
    assert blob.sha256 in capsys.readouterr().out


def test_comandi_importabile_senza_fcntl(monkeypatch):
    """Windows: fcntl non esiste, il modulo deve importarsi lo stesso."""
    import importlib
    import sys

    monkeypatch.setitem(sys.modules, "fcntl", None)
    importlib.reload(comandi)
    importlib.reload(comandi)  # torna allo stato normale con fcntl reale dopo il test
    monkeypatch.undo()
    importlib.reload(comandi)


def test_due_backup_nello_stesso_secondo_e_tmp_escluso(dati, tmp_path):
    dati.mkdir(parents=True)
    sqlite3.connect(dati / "dati.db").close()
    (dati / "archivio" / "tmp").mkdir(parents=True)
    (dati / "archivio" / "tmp" / "parziale").write_bytes(b"a meta")
    a = comandi.backup(str(tmp_path / "bk"))
    b = comandi.backup(str(tmp_path / "bk"))
    assert a != b
    assert not (a / "archivio" / "tmp").exists()
    assert sqlite3.connect(a / "dati.db").execute("PRAGMA integrity_check").fetchone() == ("ok",)


def test_copia_sqlite_non_crea_origine(dati):
    dati.mkdir(parents=True)
    with pytest.raises(sqlite3.OperationalError):
        comandi.copia_sqlite(dati / "sparito.db", dati / "copia.db")
    assert not (dati / "sparito.db").exists()


def test_stato_non_crea_dati_db(dati, monkeypatch, capsys):
    from django.db import connection

    dati.mkdir(parents=True)
    monkeypatch.setitem(connection.settings_dict, "NAME", str(dati / "dati.db"))
    chiamate = []
    monkeypatch.setattr(comandi, "migrazioni_pendenti", lambda: chiamate.append(1) or 0)
    assert comandi.stato() == 0
    assert chiamate == [] and not (dati / "dati.db").exists()


def test_backup_prima_delle_migrazioni(dati, monkeypatch):
    from aco import __version__

    dati.mkdir(parents=True)
    con = sqlite3.connect(dati / "dati.db")
    con.execute("create table t(x)")
    con.commit()
    con.close()
    monkeypatch.setattr(comandi, "migrazioni_pendenti", lambda: 3)
    monkeypatch.setattr(comandi, "call_command", lambda *a, **k: None)
    comandi.migra()
    copia = dati / f"dati.db.{__version__}.bak"
    assert copia.exists() and modo_ok(copia, 0o600)
    monkeypatch.setattr(comandi, "migrazioni_pendenti", lambda: 0)
    copia.unlink()
    comandi.migra()
    assert not copia.exists()


@pytest.mark.django_db
def test_init_genera_secret_key(dati):
    main(["init"])
    testo = (dati / "segreti.env").read_text()
    assert "ACO_SECRET_KEY=" in testo and len(testo.split("ACO_SECRET_KEY=")[1].strip()) > 40
    assert modo_ok(dati / "config.toml", 0o600)
    assert modo_ok(dati, 0o700)


def test_serve_usa_host_e_porta_della_configurazione(monkeypatch):
    usati = []
    monkeypatch.setattr(comandi, "serve", lambda h, p, w, c: usati.append((h, p)) or 0)
    monkeypatch.setattr(settings.CONF, "porta", 3000)
    assert main(["serve"]) == 0
    assert main(["serve", "--porta", "9000"]) == 0
    assert usati == [("127.0.0.1", 3000), ("127.0.0.1", 9000)]


def test_opzione_dati(monkeypatch):
    import os

    monkeypatch.setattr(comandi, "stato", lambda: 0)
    monkeypatch.setenv("ACO_DATI", os.environ["ACO_DATI"])
    assert main(["--dati", "~/altrove", "stato"]) == 0
    assert os.environ["ACO_DATI"] == os.path.expanduser("~/altrove")


def test_huey_in_ora_locale():
    assert settings.HUEY["utc"] is False


def test_toml_malformato_avvisa(dati, caplog):
    dati.mkdir(parents=True)
    (dati / "config.toml").write_text("[lavori\n")
    assert tasks.attivo("indicepa_settimanale") is True
    assert "non è TOML valido" in caplog.text


def test_serve_porta_occupata(capsys):
    """#11: con la porta occupata «serve» esce con un messaggio chiaro, senza avviare nulla."""
    import socket

    from aco.cli import comandi

    with socket.create_server(("127.0.0.1", 0)) as occupata:
        porta = occupata.getsockname()[1]
        assert comandi.porta_libera("127.0.0.1", porta)
        assert comandi.serve("127.0.0.1", porta, 1, coda=False) == 2
    assert "--porta" in capsys.readouterr().err
    assert comandi.porta_libera("127.0.0.1", porta) is None


def test_serve_porta_occupata_messaggio_specifico(capsys):
    """Revisione #11: «già in uso» solo per EADDRINUSE; host non locale ha un messaggio diverso."""
    import socket

    from aco.cli import comandi

    with socket.create_server(("127.0.0.1", 0)) as occupata:
        porta = occupata.getsockname()[1]
        assert comandi.serve("127.0.0.1", porta, 1, coda=False) == 2
    assert "già in uso" in capsys.readouterr().err
    msg = comandi.porta_libera("192.0.2.1", 0)  # TEST-NET-1: non assegnato a questa macchina
    assert msg and "già in uso" not in msg and "--host" in msg
