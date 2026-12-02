# SPDX-License-Identifier: AGPL-3.0-or-later
"""#14: CLI per richiedenti e caselle, classificazione manuale (T13/T14/T22), ZIP della pratica. Nessun invio."""
import hashlib
import io
import json
import zipfile
from datetime import date

import pytest

from aco.cli.principale import main
from aco.core.models import Evento
from aco.pratiche import transizioni as tr
from aco.pratiche.models import CasellaPec, DocumentoRichiedente, Richiedente, Scadenza
from aco.risposte import interpreta
from test_m4 import DINIEGO, _in_attesa, _risposta, base  # noqa: F401 (fixture)
from test_web import _entra

CONTROINTERESSATI = ("In riferimento alla Sua istanza si comunica che, essendo stati individuati soggetti "
                     "controinteressati, è stata data loro comunicazione ai sensi dell'art. 5 c. 5.")


def test_richiedente_e_casella_da_cli(base, monkeypatch, capsys, tmp_path):
    assert main(["richiedente", "crea", "--denominazione", "Anna Bianchi", "--codice-fiscale", "nonvalido",
                 "--residenza", "Via X 1"]) == 1
    assert "codice fiscale non valido" in capsys.readouterr().out
    assert main(["richiedente", "crea", "--denominazione", "Anna Bianchi", "--codice-fiscale",
                 "bncnna85m41f205x", "--residenza", "Via X 1, Milano", "--luogo", "Milano"]) == 0
    r = Richiedente.objects.get(codice_fiscale="BNCNNA85M41F205X")
    assert r.dati_personali == {"residenza": "Via X 1, Milano", "luogo": "Milano"}
    doc = tmp_path / "ci.pdf"
    doc.write_bytes(b"%PDF-1.4 finto")
    assert main(["richiedente", "documento", str(r.id), str(doc), "--scade-il", "2031-05-01"]) == 0
    d = DocumentoRichiedente.objects.get(richiedente=r)
    assert d.blob.privato and d.scade_il == date(2031, 5, 1)
    # password mai da argomento: da variabile d'ambiente (o stdin, o getpass)
    monkeypatch.setenv("ACO_PEC_PASSWORD", "segreta")
    assert main(["casella", "aggiungi", "anna@pec.esempio.it", "--richiedente", r.codice_fiscale,
                 "--smtp-host", "smtps.esempio.it", "--imap-host", "imaps.esempio.it"]) == 0
    c = CasellaPec.objects.get(indirizzo="anna@pec.esempio.it")
    assert (c.richiedente_id, c.utente, c.password, c.smtp_porta) == (r.id, "anna@pec.esempio.it", "segreta", 465)
    monkeypatch.delenv("ACO_PEC_PASSWORD")
    assert main(["casella", "modifica", str(c.id), "--max-per-giorno", "20", "--smtp-tls", "starttls",
                 "--smtp-porta", "587"]) == 0
    c.refresh_from_db()
    assert (c.max_per_giorno, c.smtp_tls, c.smtp_porta, c.password) == (20, "starttls", 587, "segreta")
    assert main(["casella", "dismetti", c.indirizzo]) == 0
    c.refresh_from_db()
    assert c.stato == "dismessa"
    capsys.readouterr()
    assert main(["richiedente", "elenco"]) == 0
    out = capsys.readouterr().out
    assert "Anna Bianchi" in out and "Mario Rossi" in out and "segreta" not in out


def test_classificazione_manuale_da_cli_con_sospensione_e_ripresa(base, capsys):
    from aco.pratiche import termini
    from test_m4 import ORA

    p = _in_attesa(base)
    termini.alla_consegna(p, ORA)  # G0 e S1, come alla ricevuta di consegna
    m = _risposta(p, CONTROINTERESSATI)
    interpreta.interpreta(m)
    s1 = Scadenza.objects.get(pratica=p, tipo="risposta_ente", stato="aperta").scade_il
    assert main(["risposte", "conferma", str(m.id), "--tipo", "controinteressati", "--nota", "art. 5 c. 5",
                 "--sospensione-inizio", "2027-03-05"]) == 0
    p.refresh_from_db()
    assert p.stato == "sospesa_controinteressati"
    ev = Evento.objects.filter(pratica_id=p.id, tipo="pratica.stato_cambiato").order_by("-id").first()
    assert ev.dati["sospensione_inizio"] == "2027-03-05" and ev.dati["transizione"] == "T13"
    stimata = Scadenza.objects.get(pratica=p, tipo="risposta_ente", stato="aperta")
    assert stimata.stima and stimata.scade_il > s1
    assert main(["pratica", "riprendi-termine", p.codice, "--fine", "2027-03-09"]) == 0  # T14
    p.refresh_from_db()
    vera = Scadenza.objects.get(pratica=p, tipo="risposta_ente", stato="aperta")
    assert p.stato == "in_attesa_risposta" and not vera.stima and vera.giorni_sospensione == 4
    assert main(["pratica", "garante", p.codice]) == 1  # T22 solo da riesame_inviato
    assert "solo da riesame_inviato" in capsys.readouterr().out


def test_garante_proroga_s2_di_dieci_giorni(base):
    from aco.pratiche import manuali, termini

    p = _in_attesa(base)
    tr.transita(p, "riesame_da_decidere", "silenzio", esito_parziale="silenzio")
    tr.transita(p, "riesame_inviato", "prova")
    s2 = termini._crea(p, "riesame_rpct", date(2027, 4, 1), 20, regola="prova")
    n = manuali.garante_sentito(p, date(2027, 4, 10), attore="utente:cli")
    s2.refresh_from_db()
    assert s2.stato == "sostituita" and n.giorni == 30 and n.scade_il >= date(2027, 5, 1)
    assert Evento.objects.filter(pratica_id=p.id, tipo="pratica.garante_sentito").count() == 1
    with pytest.raises(tr.TransizioneNonAmmessa):
        manuali.garante_sentito(p, attore="utente:cli")  # una volta sola
    p.refresh_from_db()
    assert p.stato == "riesame_inviato"


def _apri(dati: bytes) -> dict[str, bytes]:
    with zipfile.ZipFile(io.BytesIO(dati)) as z:
        return {n.split("/", 1)[1]: z.read(n) for n in z.namelist()}


def test_zip_della_pratica_cli_e_web(base, settings, capsys):
    p = _in_attesa(base)
    m = _risposta(p, DINIEGO)
    assert main(["pratica", "zip", p.codice]) == 0
    out = settings.DATI / "esportazioni" / f"{p.codice}.zip"
    assert capsys.readouterr().out.strip() == str(out)
    f = _apri(out.read_bytes())
    eml = f"messaggi/{m.id:06d}-entrata-risposta_ente.eml"
    assert eml in f and "eventi.jsonl" in f
    from aco.core import archivio

    assert f[eml] == archivio.leggi(m.eml_blob_id)  # byte per byte
    manifest = json.loads(f["manifest.json"])
    assert {x["nome"]: x["sha256"] for x in manifest["file"]} == {
        n: hashlib.sha256(b).hexdigest() for n, b in f.items() if n != "manifest.json"}
    righe = [json.loads(x) for x in f["eventi.jsonl"].decode().splitlines()]
    assert righe[0]["tipo"] == "pratica.creata" and all(len(x["hash"]) == 64 for x in righe)
    c = _entra(base.u)
    r = c.get(f"/io/pratiche/{p.codice}/zip/")
    assert r.status_code == 200 and r["Cache-Control"] == "no-store" and r["Content-Type"] == "application/zip"
    assert eml in _apri(r.content)
    assert Evento.objects.filter(pratica_id=p.id, tipo="pratica.esportata").count() == 2


def test_web_classificazione_con_motivi_e_azioni_manuali(base):
    c = _entra(base.u)
    p = _in_attesa(base)
    m = _risposta(p, CONTROINTERESSATI)
    interpreta.interpreta(m)
    r = c.post(f"/io/revisioni/{m.id}/", {"tipo": "controinteressati", "sintesi": "controinteressati",
                                          "sospensione_inizio": "2027-03-05"})
    assert r.status_code == 302
    p.refresh_from_db()
    assert p.stato == "sospesa_controinteressati"
    pagina = c.get(f"/io/pratiche/{p.codice}/").content.decode()
    assert "Riprendi il termine" in pagina and "zip/" in pagina
    assert c.post(f"/io/pratiche/{p.codice}/azione/riprendi-termine/", {"data": "2027-03-08"}).status_code == 302
    p.refresh_from_db()
    assert p.stato == "in_attesa_risposta"
    assert c.post(f"/io/pratiche/{p.codice}/azione/sconosciuta/", {}).status_code == 302
    # diniego con motivi scelti nel modulo
    m2 = _risposta(p, DINIEGO)
    interpreta.interpreta(m2)
    r = c.post(f"/io/revisioni/{m2.id}/", {"tipo": "diniego", "motivi_diniego": ["richiesta_generica"]})
    assert r.status_code == 302
    p.refresh_from_db()
    assert (p.stato, p.esito_parziale) == ("riesame_da_decidere", "diniego_irragionevolezza")
