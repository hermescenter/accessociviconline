# SPDX-License-Identifier: AGPL-3.0-or-later
"""Unità senza rete (16 TST-R10, R30): sbusta sul corpus (02 PEC-R70, criterio 1), firma
(PEC-R71, criterio 5), classificazione delle risposte SMTP (PEC-R18b), finestra (PEC-R20)."""
import json
from datetime import datetime, timedelta
from pathlib import Path

import pytest
from cryptography import x509

from aco.pec import firma, trasporto
from aco.pec.finestra import ROMA, in_finestra, prossima_apertura
from aco.pec.sbusta import chiavi_risposta, mittente, normalizza_msgid, sbusta
from pec_finti import Ca, ricevuta

CORPUS = Path(__file__).parent / "dati/pec/campioni"
CA_CORPUS = x509.load_pem_x509_certificates((CORPUS.parent / "ca-finta.pem").read_bytes())
CAMPIONI = sorted(p.stem for p in CORPUS.glob("*.eml"))


def test_corpus_completo():
    """Una riga per ogni tipo di 02 § 7.2 più i casi limite di § 7.3."""
    tipi = {json.loads((CORPUS / f"{n}.json").read_text())["tipo"] for n in CAMPIONI}
    assert tipi >= {"accettazione", "non-accettazione", "presa-in-carico", "avvenuta-consegna", "errore-consegna",
                    "preavviso-errore-consegna", "rilevazione-virus", "posta-certificata", "errore"}


@pytest.mark.parametrize("nome", CAMPIONI)
def test_sbusta_corpus(nome):
    b = sbusta((CORPUS / f"{nome}.eml").read_bytes())
    atteso = json.loads((CORPUS / f"{nome}.json").read_text(encoding="utf-8"))
    assert b.tipo == atteso["tipo"]
    assert b.riferimento == atteso["riferimento"]
    assert b.problemi == atteso["problemi"]
    assert {k: b.daticert.get(k) for k in atteso["daticert"]} == atteso["daticert"]
    esito = firma.verifica(b.firmato, b.firma, CA_CORPUS)["esito"]
    assert esito == ("assente" if nome == "non-firmata" else "valida")


def test_data_estiva_con_fuso_dichiarato():
    b = sbusta((CORPUS / "avvenuta-consegna-estiva.eml").read_bytes())
    assert datetime.fromisoformat(b.daticert["data_certificata"]).utcoffset().total_seconds() == 7200


def test_risposta_ente_chiavi():
    b = sbusta((CORPUS / "busta-trasporto.eml").read_bytes())
    k = chiavi_risposta(b)
    assert k["riferimenti"] == ["<aco-2027-7k3q9m.1700000000.42@pec.esempio.it>"]
    assert k["codici"] == ["ACO-2027-7K3Q9M"]
    assert mittente(b) == "protocollo@pec.comune.esempio.it"
    b = sbusta((CORPUS / "oggetto-rfc2047.eml").read_bytes())
    assert "perché" in chiavi_risposta(b)["oggetto"]


def test_firma_alterata_e_ca_sconosciuta():
    ca = Ca()
    dati = ricevuta("accettazione", msgid="<m@x.it>", mittente="a@x.it", destinatario="b@y.it", firmatario=ca.emetti("G"))
    b = sbusta(dati)
    assert firma.verifica(b.firmato, b.firma, [ca.cert])["esito"] == "valida"
    assert firma.verifica(b.firmato, b.firma, [Ca().cert])["esito"] == "non_verificata"  # catena_non_valida
    alterato = sbusta(dati.replace(b"Ricevuta di accettazione", b"Ricevuta di accettaziona"))
    assert firma.verifica(alterato.firmato, alterato.firma, [ca.cert])["esito"] == "non_valida"
    assert firma.verifica(None, None, [ca.cert])["esito"] == "assente"


def test_xml_con_entita_rifiutato():
    xml = b'<?xml version="1.0"?><!DOCTYPE x [<!ENTITY e SYSTEM "file:///etc/passwd">]><postacert tipo="accettazione"/>'
    b = sbusta(ricevuta("accettazione", msgid="<m@x>", mittente="a@x", destinatario="b@y", xml=xml))
    assert "daticert_illeggibile" in b.problemi


@pytest.mark.parametrize("v,atteso", [("m@X.IT", "<m@x.it>"), ("<m@X.it>", "<m@x.it>"), (" <M@x> ", "<M@x>"), ("", None)])
def test_normalizza_msgid(v, atteso):
    assert normalizza_msgid(v) == atteso


@pytest.mark.parametrize("codice,testo,tipo", [
    (421, "4.7.0 Too many messages, try again later", "limite"),
    (450, "Rate limit exceeded", "limite"),
    (550, "5.7.1 Daily quota exceeded", "limite"),
    (451, "4.3.2 System not accepting network messages", "temporaneo"),
    (550, "5.1.1 User unknown", "definitivo"),
    (535, "5.7.8 Authentication credentials invalid", "credenziali"),
    (None, "connessione chiusa", "rete"),
    (250, "OK", "ok"),
])
def test_classifica_smtp(codice, testo, tipo):
    assert trasporto.classifica(codice, testo).tipo == tipo


@pytest.mark.parametrize("quando,atteso", [
    (datetime(2027, 3, 2, 10, 30), True),    # martedì
    (datetime(2027, 3, 2, 12, 0), False),    # chiusura
    (datetime(2027, 3, 2, 8, 59), False),
    (datetime(2027, 3, 6, 10, 0), False),    # sabato
    (datetime(2027, 4, 24, 10, 0), False),   # sabato prima del 25 aprile
    (datetime(2027, 6, 1, 10, 0), False),    # prefestivo (2 giugno)
    (datetime(2027, 8, 10, 10, 0), False),   # 5-25 agosto
    (datetime(2027, 8, 26, 10, 0), True),
])
def test_in_finestra_9_12(quando, atteso):
    """Finestra di campagna 9-12 (limite ``finestra_oraria``, 04 CAM-R05)."""
    assert in_finestra(quando.replace(tzinfo=ROMA), (9, 12)) is atteso


@pytest.mark.parametrize("quando,atteso", [
    (datetime(2027, 3, 2, 3, 17), True),     # martedì notte: default 24 ore (D-27)
    (datetime(2027, 3, 2, 23, 59), True),
    (datetime(2027, 3, 2, 0, 0), True),
    (datetime(2027, 3, 6, 3, 0), False),     # sabato
    (datetime(2027, 6, 1, 22, 0), False),    # prefestivo
    (datetime(2027, 8, 10, 2, 0), False),    # 5-25 agosto
])
def test_in_finestra_24_ore(quando, atteso):
    assert in_finestra(quando.replace(tzinfo=ROMA)) is atteso


def test_prossima_apertura():
    # 4xx alle 11:50 di martedì, nuovo tentativo alle 12:35 -> mercoledì alle 9 (esempio di PEC-R20, finestra 9-12)
    f = (9, 12)
    assert prossima_apertura(datetime(2027, 3, 2, 12, 35, tzinfo=ROMA), f) == datetime(2027, 3, 3, 9, 0, tzinfo=ROMA)
    assert prossima_apertura(datetime(2027, 3, 5, 13, 0, tzinfo=ROMA), f) == datetime(2027, 3, 8, 9, 0, tzinfo=ROMA)
    # 24 ore: venerdì sera dopo le 24 -> lunedì a mezzanotte
    assert prossima_apertura(datetime(2027, 3, 6, 10, 0, tzinfo=ROMA)) == datetime(2027, 3, 8, 0, 0, tzinfo=ROMA)
    assert prossima_apertura(datetime(2027, 3, 2, 18, 0, tzinfo=ROMA)) == datetime(2027, 3, 2, 18, 0, tzinfo=ROMA)


def test_finestra_non_valida():
    from aco.pec.finestra import normalizza
    for f in ((12, 9), (-1, 5), (0, 25), (5, 5)):
        with pytest.raises(ValueError):
            normalizza(f)


def test_quota_giro_uniforme_con_variazione():
    """SCH-R02.5 (D-27): 150 invii in 24 ore, un giro ogni 5 minuti: totale esatto, ritmo uniforme, istanti non
    regolari."""
    import random as _r

    from aco.pec.finestra import giri_rimanenti, quota_giro
    rng = _r.Random(7)
    ora = datetime(2027, 3, 2, 0, 0, tzinfo=ROMA)
    assert giri_rimanenti(ora) == 288
    residuo, per_ora = 150, [0] * 24
    while ora.day == 2:
        q = quota_giro(residuo, ora, rng=rng)
        residuo -= q
        per_ora[ora.hour] += q
        ora += timedelta(minutes=5)
    assert residuo == 0
    assert max(per_ora) <= 12 and sum(1 for x in per_ora if x) >= 20  # nessuna raffica, quasi ogni ora qualcosa
    assert quota_giro(10, datetime(2027, 3, 2, 11, 58, tzinfo=ROMA), (9, 12), rng=rng) == 10  # ultimo giro: il resto
