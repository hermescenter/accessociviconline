# SPDX-License-Identifier: AGPL-3.0-or-later
"""Test dell'import IndicePA (spec 06 § 2)."""
from pathlib import Path

import pytest
from django.core.management import call_command

from django.conf import settings
from aco.enti.indicepa import importa
from aco.enti.models import Ente, EnteStorico

FILE = Path(__file__).parent / "dati" / "indicepa_enti.csv"
pytestmark = pytest.mark.django_db


def _scrivi(tmp, righe):
    p = settings.DATI.parent / "test-enti" / tmp
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text("\n".join(righe) + "\n", encoding="utf-8")
    return str(p)


def test_import_base_e_pec():
    imp = importa(str(FILE))
    assert imp.esito == "ok" and imp.righe == 4
    from aco.core import archivio

    assert archivio.percorso(imp.sha256).exists()
    assert archivio.Blob.objects.filter(sha256=imp.sha256).exists()
    e = Ente.objects.get(codice_ipa="c_x001")
    assert e.pec_istituzionale == "protocollo@pec.esempio.it" and e.instradabile and e.ente_locale_o_regione
    # Mail1 non PEC: non instradabile (ENT-R05b)
    assert not Ente.objects.get(codice_ipa="c_x002").instradabile
    assert not Ente.objects.get(codice_ipa="asl_x04").ente_locale_o_regione


def test_idempotente():
    importa(str(FILE))
    assert importa(str(FILE)).esito == "invariato"
    assert importa(str(FILE), forza=True).esito == "ok"
    assert EnteStorico.objects.count() == 0 and Ente.objects.count() == 4


def _soglia(permille):
    from aco.core.models import ParametroIstanza

    ParametroIstanza.objects.filter(nome="ipa_max_spariti").update(valore=permille)


def test_storico_e_cessazione():
    _soglia(500)
    importa(str(FILE))
    righe = FILE.read_text().splitlines()
    righe[1] = righe[1].replace("protocollo@pec.esempio.it", "nuova@pec.esempio.it")
    imp = importa(_scrivi("mod.csv", righe[:4]))  # asl_x04 sparito
    assert imp.esito == "ok"
    s = EnteStorico.objects.get(campo="pec_istituzionale")
    assert (s.valore_prima, s.valore_dopo) == ("protocollo@pec.esempio.it", "nuova@pec.esempio.it")
    asl = Ente.objects.get(codice_ipa="asl_x04")
    assert asl.cessato_il is not None and not asl.instradabile
    importa(str(FILE))  # ricompare: riattivato
    assert Ente.objects.get(codice_ipa="asl_x04").cessato_il is None


def test_guardia_file_troncato():
    importa(str(FILE))
    righe = FILE.read_text().splitlines()
    imp = importa(_scrivi("tronco.csv", righe[:3]))  # 50 %
    assert imp.esito == "annullato"
    assert not Ente.objects.filter(cessato_il__isnull=False).exists()


def test_comando():
    call_command("importa_indicepa", str(FILE))
    assert Ente.objects.count() == 4


def test_csv_illeggibile_esito_errore():
    """Un CSV a una colonna non resta «in_corso»: esito errore con nota."""
    from aco.enti.indicepa import ErroreImport
    from aco.enti.models import ImportFonte

    with pytest.raises(ErroreImport):
        importa(_scrivi("uno.csv", ["x"]))
    imp = ImportFonte.objects.get()
    assert imp.esito == "errore" and "Codice_IPA" in imp.nota
    importa(str(FILE))  # il fallimento non blocca l'import successivo


def test_codice_duplicato_nel_csv():
    righe = FILE.read_text().splitlines()
    imp = importa(_scrivi("dup.csv", righe + [righe[1].replace("Comune di Esempio", "Doppione")]))
    assert imp.esito == "ok" and "ripetuto" in imp.nota
    assert Ente.objects.get(codice_ipa="c_x001").denominazione == "Comune di Esempio"


def test_codice_gia_presente_come_ente_manuale():
    Ente.objects.create(codice_ipa="c_x001", denominazione="inserito a mano", fonte="manuale")
    imp = importa(str(FILE))
    assert imp.esito == "ok" and Ente.objects.count() == 4
    e = Ente.objects.get(codice_ipa="c_x001")
    assert e.fonte == "indicepa" and e.denominazione == "Comune di Esempio"
    assert EnteStorico.objects.filter(ente=e, campo="fonte").exists()


def test_errore_esito_qualsiasi_eccezione(monkeypatch):
    from aco.enti import indicepa
    from aco.enti.models import ImportFonte

    def rotto(*a):
        raise RuntimeError("guasto")

    monkeypatch.setattr(indicepa, "_applica", rotto)
    with pytest.raises(RuntimeError):
        importa(str(FILE))
    assert ImportFonte.objects.get().esito == "errore"


def test_errore_di_rete_registrato(monkeypatch):
    import httpx

    from aco.enti import indicepa
    from aco.enti.models import ImportFonte

    def trasporto(req):
        return httpx.Response(503)

    vero = httpx.Client
    monkeypatch.setattr(indicepa.httpx, "Client", lambda **k: vero(transport=httpx.MockTransport(trasporto),
                                                                    headers=k["headers"]))
    with pytest.raises(indicepa.ErroreImport):
        importa("https://esempio.invalid/ipa.csv")
    imp = ImportFonte.objects.get()
    assert imp.esito == "errore" and "503" in imp.nota


def test_pagina_html_rifiutata(monkeypatch):
    import httpx

    from aco.enti import indicepa

    vero = httpx.Client
    risposta = lambda req: httpx.Response(200, html="<html>manutenzione</html>")  # noqa: E731
    monkeypatch.setattr(indicepa.httpx, "Client",
                        lambda **k: vero(transport=httpx.MockTransport(risposta)))
    with pytest.raises(indicepa.ErroreImport, match="HTML"):
        importa("https://esempio.invalid/ipa.csv")
    assert not Ente.objects.exists()


def test_user_agent_con_url_del_progetto():
    from aco.enti.indicepa import USER_AGENT

    assert "github.com/hermescenter/accessociviconline" in USER_AGENT


def test_import_concorrente_rifiutato():
    from aco.enti.indicepa import ErroreImport
    from aco.enti.models import ImportFonte

    ImportFonte.objects.create(fonte="indicepa", url="altro")  # in_corso, recente
    with pytest.raises(ErroreImport, match="in corso"):
        importa(str(FILE))
    assert not Ente.objects.exists()


def test_annullato_avvisa_amministratore(caplog):
    importa(str(FILE))
    righe = FILE.read_text().splitlines()
    imp = importa(_scrivi("tronco2.csv", righe[:3]))
    assert imp.esito == "annullato" and "AVVISO AMMINISTRATORE" in caplog.text


def test_schema_ente_come_spec_01():
    from django.db import connection

    with connection.cursor() as c:
        # PRAGMA invece di get_table_description: l'introspezione di Django (5.2) spezza male
        # il CHECK finale «IN (0, 1)» quando c'è una colonna con COLLATE
        colonne = {r[1] for r in c.execute("PRAGMA table_xinfo(ente)").fetchall()}
        indici = {r[1] for r in c.execute("PRAGMA index_list(ente)").fetchall()}
    assert {"codice_fiscale", "categoria_ipa", "comune_istat", "pec_istituzionale", "dominio_pec",
            "url_amministrazione_trasparente", "cessato_il", "aggiornato_da_ipa_il"} <= colonne
    assert "attivo" not in colonne  # decisione di Fabio 1/12/2026: solo cessato_il
    assert {"ix_ente_dominio_pec", "ix_ente_regione"} <= set(indici)
    e = Ente.objects.create(codice_ipa="c_y", denominazione="Y", pec_istituzionale="Prot@PEC.Esempio.IT")
    e.refresh_from_db()
    assert e.dominio_pec == "pec.esempio.it"
    assert Ente.objects.filter(pec_istituzionale="prot@pec.esempio.it").exists()  # COLLATE NOCASE


def test_tracciato_amministrazioni_txt():
    """Il file «amministrazioni.txt» (TSV, cod_amm…) del portale IndicePA si riconosce da solo (verificato il 2/12/2026)."""
    from aco.enti.indicepa import leggi_righe

    tsv = ("﻿cod_amm\tdes_amm\tComune\tProvincia\tRegione\tsito_istituzionale\ttipologia_istat\tcf\t"
           "mail1\ttipo_mail1\n"
           "c_h501\tRoma Capitale\tRoma\tRM\tLazio\twww.comune.roma.it\tComuni\t02438750586\t"
           "protocollo@pec.comune.roma.it\tPec\n"
           "x_1\tAltro\tRoma\tRM\tLazio\t\tAltro\t1\tinfo@x.it\tAltro\n")
    righe, dup = leggi_righe(tsv.encode())
    assert dup == 0 and righe[0]["codice_ipa"] == "c_h501" and righe[0]["codice_fiscale"] == "02438750586"
    assert righe[0]["pec_istituzionale"] == "protocollo@pec.comune.roma.it" and righe[1]["pec_istituzionale"] == ""
    # «Comuni» da solo non è una categoria del file reale: categoria e ente locale restano come sono
    assert "categoria_ipa" not in righe[0] and "ente_locale_o_regione" not in righe[0]
    assert "comune_istat" not in righe[0]


def test_categoria_da_tipologia_in_parole():
    """#13: categoria IPA dal nome (tipologia_istat) e, se ambiguo, dalla tipologia (tipologia_amm)."""
    from aco.enti.indicepa import leggi_righe

    tsv = ("cod_amm\tdes_amm\tRegione\ttipologia_istat\ttipologia_amm\tmail1\ttipo_mail1\n"
           "c_1\tComune\tLazio\tComuni e loro Consorzi e Associazioni\tPubbliche Amministrazioni\t\t\n"
           "g_1\tGestore\tLazio\tGestori di Pubblici Servizi\tGestori di Pubblici Servizi\t\t\n"
           "s_1\tSocieta\tLazio\tGestori di Pubblici Servizi\tSocieta' in Conto Economico Consolidato\t\t\n"
           "e_1\tPrevidenza\tLazio\tEnti Pubblici Produttori di Servizi Assistenziali, Ricreativi e Culturali "
           "\tPubbliche Amministrazioni\t\t\n"
           "k_1\tCamera\tLazio\tCamere di Commercio, Industria, Artigianato e Agricoltura e loro Unioni "
           "Regionali\tPubbliche Amministrazioni\t\t\n")
    r = {x["codice_ipa"]: x for x in leggi_righe(tsv.encode())[0]}
    assert [r[c]["categoria_ipa"] for c in ("c_1", "g_1", "s_1", "e_1", "k_1")] == ["L6", "L37", "S01G", "C7", "L35"]
    assert r["c_1"]["ente_locale_o_regione"] is True and r["k_1"]["ente_locale_o_regione"] is False


def test_amministrazioni_txt_non_cancella_istat_e_categoria():
    """Dal CSV al TSV: codice ISTAT e categoria restano, niente storico; ente locale dalla tipologia in parole."""
    from aco.enti.categorie_ipa import NOMI

    importa(str(FILE))
    prima = {e.codice_ipa: (e.comune_istat, e.categoria_ipa, e.ente_locale_o_regione) for e in Ente.objects.all()}
    righe = ["﻿cod_amm\tdes_amm\tComune\tProvincia\tRegione\tsito_istituzionale\ttipologia_istat\tcf\tmail1\ttipo_mail1"]
    for e in Ente.objects.filter(fonte="indicepa", cessato_il__isnull=True):
        tip = NOMI.get(e.categoria_ipa, "Altro")  # categoria in parole come nel file reale (#13)
        righe.append("\t".join([e.codice_ipa, e.denominazione, "", e.provincia or "", e.regione or "",
                                e.sito_url or "", tip, e.codice_fiscale or "", e.pec_istituzionale or "",
                                "Pec" if e.pec_istituzionale else ""]))
    imp = importa(_scrivi("amministrazioni.txt", righe))
    assert imp.esito == "ok"
    dopo = {e.codice_ipa: (e.comune_istat, e.categoria_ipa, e.ente_locale_o_regione) for e in Ente.objects.all()}
    assert dopo == prima
    assert not EnteStorico.objects.filter(campo__in=["comune_istat", "categoria_ipa"]).exists()


def test_amministrazioni_txt_con_acoipacampi_spiega(monkeypatch):
    from aco.enti.indicepa import ErroreImport, leggi_righe

    monkeypatch.setenv("ACO_IPA_CAMPI", '{"regione": "Regione"}')
    with pytest.raises(ErroreImport, match="ACO_IPA_CAMPI"):
        leggi_righe(b"cod_amm\tdes_amm\nc_1\tX\n")
