# SPDX-License-Identifier: AGPL-3.0-or-later
"""04 CAM-R04c e CAM-R04d: prima richiesta singola, poi le aggregate a distanza di N giorni (decisione di Fabio
Pietrosanti del 2/12/2026). Nessun invio: gli slot si scrivono a mano come in test_m4."""
from datetime import date, timedelta

import pytest

from aco.campagne import servizi as S
from aco.pratiche.models import Pratica, SlotInvio
from test_categorie import _importa_esempi
from test_m4 import ORA, _campagna, base  # noqa: F401 (fixture)


def _slot(b, c, ente, giorno):
    """Una pratica della campagna c verso l'ente, con lo slot di invio del giorno indicato (invio già avvenuto)."""
    p = Pratica.objects.create(codice=f"ACO-2027-{ente.codice_ipa.upper()}{c.id}", ente=ente, richiedente=b.r, casella=b.cas,
                               campagna=c, template_versione=c.template_versione, tipo_accesso="generalizzato",
                               oggetto="x", variabili={}, pec_destinatario=ente.pec_istituzionale,
                               motivo_instradamento="x", creata_il=ORA)
    SlotInvio.objects.create(ente=ente, giorno=giorno, pratica=p, pec_norm=ente.pec_istituzionale, prenotato_il=ORA)


def test_limiti_si_no_validati(base):
    lim = S.limiti_istanza()
    assert lim["richiesta_singola"] is False and lim["prima_richiesta_singola"] is False
    assert _campagna(base, codice="singola-1", limiti={"richiesta_singola": True}).limiti["richiesta_singola"] is True
    with pytest.raises(S.CampagnaNonAmmessa, match="true o false"):
        _campagna(base, codice="singola-2", limiti={"richiesta_singola": 1})
    with pytest.raises(S.CampagnaNonAmmessa, match="CAM-R04d"):
        _campagna(base, codice="singola-3", limiti={"richiesta_singola": True, "prima_richiesta_singola": True})


def test_richiesta_singola_un_tipo_e_un_cig(base):
    _importa_esempi()  # con la categoria i documenti espliciti della riga sono gli unici tipi (17 CAT-R11)
    c = _campagna(base, categoria="ict-d-contratti-ict-cloud",
                  limiti={"richiesta_singola": True, "giorni_fra_richieste_per_ente": 30})
    rap = S.carica_righe(c, [
        {"codice_ipa": "c_000", "documenti": ["Contratto con il capitolato"], "cig": "A000000001"},
        {"codice_ipa": "c_001", "documenti": ["Contratto", "Offerta economica"], "cig": "A000000002"},
        {"codice_ipa": "c_002", "documenti": ["Contratto"], "cig": "A000000003,A000000004"},
        {"codice_ipa": "c_003", "documenti": ["Listini della convenzione"]}])
    assert set(rap["enti"]) == {"c_000", "c_003"}
    motivi = {s["codice_ipa"]: s["motivo"] for s in rap["scartate"]}
    assert motivi["c_001"] == ("variabili_non_valide: richiesta singola: 2 tipi di documento e 1 CIG, "
                               "ammessi 1 tipo e al massimo 1 CIG")
    assert "2 CIG" in motivi["c_002"]


def test_aggregata_solo_dopo_la_singola_e_trenta_giorni(base):
    singola = _campagna(base, codice="ict-d-singola", limiti={"richiesta_singola": True, "giorni_fra_richieste_per_ente": 30})
    agg = _campagna(base, codice="ict-d-g1", limiti={"prima_richiesta_singola": True, "giorni_fra_richieste_per_ente": 30})
    S.carica_righe(agg, [{"codice_ipa": e.codice_ipa, "documenti": ["Contratto", "Offerta"],
                          "cig": [f"B{i:09d}" for i in range(10)]} for e in base.enti[:3]])
    oggi = date(2027, 3, 2)
    _slot(base, singola, base.enti[0], oggi)                     # singola inviata oggi
    _slot(base, singola, base.enti[1], oggi - timedelta(days=40))  # singola inviata 40 giorni fa
    cal = S.calendario(agg, oggi=oggi)
    assert cal["slittati"]["c_002"] == "in attesa della richiesta singola (CAM-R04d)" and "c_002" not in cal["date"]
    assert cal["date"]["c_000"] >= (oggi + timedelta(days=30)).isoformat()  # 30 giorni dall'invio della singola
    assert cal["date"]["c_001"] == "2027-03-02"
    # una richiesta di un'altra campagna (non singola) non sblocca l'aggregata
    altra = _campagna(base, codice="altra")
    _slot(base, altra, base.enti[2], oggi - timedelta(days=60))
    assert "c_002" not in S.calendario(agg, oggi=oggi)["date"]


def test_senza_il_limite_nessuna_attesa(base):
    c = _campagna(base, codice="normale")
    S.carica_righe(c, [{"codice_ipa": "c_000", "documenti": ["Contratto"], "cig": "A000000001"}])
    assert S.calendario(c, oggi=date(2027, 3, 2))["date"]["c_000"] == "2027-03-02"
