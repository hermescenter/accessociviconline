# SPDX-License-Identifier: AGPL-3.0-or-later
"""Test della configurazione (spec 12 § 6)."""
import os
from pathlib import Path

import pytest
from _ambiente import modo_ok

from aco.core import config as c


@pytest.fixture
def cartella(monkeypatch):
    for k in list(os.environ):
        if k.startswith("ACO_") and k != "ACO_DATI":
            monkeypatch.delenv(k)
    base = c.Path(__file__).resolve().parent.parent / ".lavoro" / "test-config"
    import shutil

    shutil.rmtree(base, ignore_errors=True)
    return c.prepara_cartella(base)


def test_predefiniti(cartella):
    conf = c.carica(cartella)
    assert conf.porta == 8765 and conf.secret_key is None
    assert modo_ok(cartella, 0o700)


def test_precedenza(cartella, monkeypatch):
    (cartella / "config.toml").write_text('porta = 1000\nhost = "0.0.0.0"\nmodalita = "server"\n')
    f = c.crea_segreti(cartella)
    assert modo_ok(f, 0o600)
    f.write_text("ACO_PORTA=2000\nACO_SECRET_KEY=dal-file\n")
    monkeypatch.setenv("ACO_PORTA", "3000")
    conf = c.carica(cartella)
    assert conf.porta == 3000  # ambiente vince
    assert conf.secret_key.get_secret_value() == "dal-file"  # segreti.env batte toml
    assert conf.host == "0.0.0.0" and conf.modalita == "server"  # dal toml
    assert "dal-file" not in repr(conf)


@pytest.mark.skipif(os.name != "posix", reason="solo POSIX")
def test_permessi_larghi(cartella):
    f = c.crea_segreti(cartella)
    os.chmod(f, 0o644)
    with pytest.raises(c.ErroreConfigurazione, match="chmod 600"):
        c.carica(cartella)


def test_segreto_per_nome(cartella, monkeypatch):
    c.crea_segreti(cartella).write_text("CHIAVE_LLM=abc\n")
    assert c.segreto("CHIAVE_LLM", cartella) == "abc"
    monkeypatch.setenv("CHIAVE_LLM", "env")
    assert c.segreto("CHIAVE_LLM", cartella) == "env"


def test_percorso_dati(monkeypatch):
    monkeypatch.delenv("ACO_DATI", raising=False)
    monkeypatch.setenv("ACCESSOCIVICO_DATI", "/x/y")
    assert c.percorso_dati() == Path("/x/y")
    assert str(c.percorso_dati("/a")) == "/a"


@pytest.mark.django_db
def test_sqlite_pragma():
    from django.db import connection

    with connection.cursor() as cur:
        cur.execute("PRAGMA journal_mode")
        assert cur.fetchone()[0].lower() in ("wal", "memory")
        cur.execute("PRAGMA foreign_keys")
        assert cur.fetchone()[0] == 1
        cur.execute("PRAGMA busy_timeout")
        assert cur.fetchone()[0] >= 1000


def test_modalita_server_senza_chiave_si_ferma(tmp_path):
    """Nessun ripiego silenzioso su una chiave fissa in modalità server."""
    import subprocess
    import sys

    env = {"ACO_DATI": str(tmp_path / "d"), "ACO_MODALITA": "server", "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
           # Windows: senza SYSTEMROOT asyncio/_overlapped non si carica (WinError 10106)
           **{k: os.environ[k] for k in ("SYSTEMROOT", "SYSTEMDRIVE", "WINDIR", "TEMP", "TMP") if k in os.environ},
           "PYTHONPATH": str(Path(__file__).resolve().parent.parent / "src")}
    r = subprocess.run([sys.executable, "-c", "import aco.settings"], env=env, capture_output=True, text=True)
    assert r.returncode != 0 and "ACO_SECRET_KEY mancante" in r.stderr
