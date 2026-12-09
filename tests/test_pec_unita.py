# SPDX-License-Identifier: AGPL-3.0-or-later
"""Unità senza rete (16 TST-R10, R30): sbusta sul corpus (02 PEC-R70, criterio 1), firme ignorate (D-32, 02 § 8),
classificazione delle risposte SMTP (PEC-R18b), finestra (PEC-R20)."""
import json
from datetime import datetime, timedelta
from pathlib import Path

import pytest
import importlib.util

from aco.pec import trasporto
from aco.pec.finestra import ESCLUSIONI, ROMA, in_finestra, prossima_apertura
from aco.pec.sbusta import chiavi_risposta, mittente, normalizza_msgid, sbusta
from pec_finti import Ca, ricevuta

CORPUS = Path(__file__).parent / "dati/pec/campioni"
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
    assert not any(p.startswith("firma") for p in b.problemi)  # D-32: la firma non è un problema né un dato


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


def test_firme_ignorate_ricevuta_riconosciuta_dai_metadati():
    """D-32 (9/12/2026): nessuna verifica S/MIME; firmata, alterata, da CA sconosciuta o senza firma, la ricevuta si
    riconosce allo stesso modo dai metadati della busta (X-Ricevuta, daticert.xml)."""
    assert importlib.util.find_spec("aco.pec.firma") is None
    ca = Ca()
    dati = ricevuta("accettazione", msgid="<m@x.it>", mittente="a@x.it", destinatario="b@y.it", firmatario=ca.emetti("G"))
    alterato = dati.replace(b"Ricevuta di accettazione", b"Ricevuta di accettaziona")
    senza = ricevuta("accettazione", msgid="<m@x.it>", mittente="a@x.it", destinatario="b@y.it", firmatario=None)
    for d in (dati, alterato, senza):
        b = sbusta(d)
        assert (b.tipo, b.riferimento, b.problemi) == ("accettazione", "<m@x.it>", [])
        assert not hasattr(b, "firma") and not hasattr(b, "firmato")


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
    """Finestra di campagna 9-12 (limite ``finestra_oraria``, 04 CAM-R05) con tutte le esclusioni opzionali accese."""
    assert in_finestra(quando.replace(tzinfo=ROMA), (9, 12), ESCLUSIONI) is atteso


@pytest.mark.parametrize("quando,atteso", [
    (datetime(2027, 3, 2, 3, 17), True),     # martedì notte: default 24 ore (D-27)
    (datetime(2027, 3, 2, 23, 59), True),
    (datetime(2027, 3, 2, 0, 0), True),
    (datetime(2027, 3, 6, 3, 0), False),     # sabato
    (datetime(2027, 6, 1, 22, 0), False),    # prefestivo
    (datetime(2027, 8, 10, 2, 0), False),    # 5-25 agosto
])
def test_in_finestra_24_ore(quando, atteso):
    assert in_finestra(quando.replace(tzinfo=ROMA), esclusioni=ESCLUSIONI) is atteso


@pytest.mark.parametrize("quando", [
    datetime(2027, 3, 6, 3, 0),      # sabato
    datetime(2027, 3, 7, 23, 59),    # domenica
    datetime(2027, 6, 1, 22, 0),     # prefestivo
    datetime(2027, 6, 2, 10, 0),     # festivo
    datetime(2027, 8, 10, 2, 0),     # 5-25 agosto
    datetime(2029, 12, 24, 9, 0),    # vigilia di Natale, lunedì
])
def test_default_7_giorni_su_7(quando):
    """04 LIM-08 (D-29, 3/12/2026): di default si invia tutti i giorni, 24 ore; le esclusioni sono opzioni."""
    from aco.pec.finestra import giorno_utile
    assert in_finestra(quando.replace(tzinfo=ROMA)) is True
    assert giorno_utile(quando.date(), ()) is True


@pytest.mark.parametrize("esclusione,giorno,atteso", [
    ("weekend", datetime(2027, 3, 6), False), ("weekend", datetime(2027, 6, 2), True),
    ("festivi", datetime(2027, 6, 2), False), ("festivi", datetime(2027, 3, 6), True),
    ("prefestivi", datetime(2027, 6, 1), False), ("prefestivi", datetime(2027, 6, 2), True),
    ("agosto", datetime(2027, 8, 10), False), ("agosto", datetime(2027, 8, 26), True),
])
def test_esclusioni_una_per_volta(esclusione, giorno, atteso):
    from aco.pec.finestra import giorno_utile
    assert giorno_utile(giorno.date(), {esclusione}) is atteso


def test_esclusioni_dalla_configurazione(settings, monkeypatch):
    from aco.pec.finestra import esclusioni_istanza, giorno_utile
    assert esclusioni_istanza() == frozenset()
    monkeypatch.setattr(settings.CONF, "invio_escludi_weekend", True)
    assert esclusioni_istanza() == {"weekend"}
    assert giorno_utile(datetime(2027, 3, 6).date()) is False


def test_prossima_apertura():
    # 4xx alle 11:50 di martedì, nuovo tentativo alle 12:35 -> mercoledì alle 9 (esempio di PEC-R20, finestra 9-12)
    f = (9, 12)
    assert prossima_apertura(datetime(2027, 3, 2, 12, 35, tzinfo=ROMA), f) == datetime(2027, 3, 3, 9, 0, tzinfo=ROMA)
    # 7 giorni su 7 (D-29): venerdì dopo le 12 -> sabato alle 9; con l'esclusione del fine settimana -> lunedì
    assert prossima_apertura(datetime(2027, 3, 5, 13, 0, tzinfo=ROMA), f) == datetime(2027, 3, 6, 9, 0, tzinfo=ROMA)
    assert prossima_apertura(datetime(2027, 3, 5, 13, 0, tzinfo=ROMA), f, ESCLUSIONI) == datetime(2027, 3, 8, 9, 0, tzinfo=ROMA)
    # 24 ore: sabato -> subito di default; con le esclusioni lunedì a mezzanotte
    assert prossima_apertura(datetime(2027, 3, 6, 10, 0, tzinfo=ROMA)) == datetime(2027, 3, 6, 10, 0, tzinfo=ROMA)
    assert prossima_apertura(datetime(2027, 3, 6, 10, 0, tzinfo=ROMA), None, ESCLUSIONI) == datetime(2027, 3, 8, 0, 0, tzinfo=ROMA)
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


def _giornata(tetto, rng, dalle=0, giri_saltati=()):
    """Simula una giornata di giri ogni 5 minuti con quota_giro(tetto=...): istanti (minuti) degli invii."""
    from aco.pec.finestra import quota_giro
    ora = datetime(2027, 3, 6, dalle, 0, tzinfo=ROMA)  # un sabato: 7 giorni su 7 (D-29)
    fatti, istanti = 0, []
    while ora.day == 6:
        minuto = ora.hour * 60 + ora.minute
        if minuto not in giri_saltati:
            q = quota_giro(tetto - fatti, ora, rng=rng, tetto=tetto)
            fatti += q
            istanti += [minuto] * q
        ora += timedelta(minutes=5)
    return istanti


@pytest.mark.parametrize("tetto", [50, 63, 150, 200, 500])
def test_ritmo_costante_della_taratura(tetto):
    """SCH-R02.6 (D-29): al valore corrente della taratura gli invii sono a ritmo costante nelle 24 ore (50 al giorno =
    in media uno ogni 28,8 minuti), mai più di ceil(1,2 x tetto/288) per giro, e il giorno resta «provato» (≥ 80 %)."""
    import math
    import random as _r

    istanti = _giornata(tetto, _r.Random(tetto))
    assert len(istanti) >= 0.8 * tetto and len(istanti) <= tetto       # PEC-R05d: giorno provato
    per_giro = max(istanti.count(m) for m in set(istanti))
    assert per_giro <= math.ceil(1.2 * tetto / 288)                    # nessuna raffica
    per_ora = [sum(1 for m in istanti if m // 60 == h) for h in range(24)]
    atteso = tetto / 24
    assert max(per_ora) <= atteso + 3 * math.sqrt(atteso) + 1          # uniforme ora per ora
    meta = sum(1 for m in istanti if m < 720)
    assert abs(meta - len(istanti) / 2) <= 3 * math.sqrt(len(istanti)) # metà giornata, metà invii


def test_ritmo_costante_senza_recupero():
    """Avvio alle 18 o un'ora di pausa: niente raffica per recuperare il residuo (SCH-R02.6)."""
    import math
    import random as _r

    tardi = _giornata(150, _r.Random(1), dalle=18)
    assert len(tardi) <= 1.2 * 150 * 6 / 24 + 3 * math.sqrt(150 * 6 / 24)  # 6 ore su 24: al più un quarto + 20 %
    pausa = _giornata(150, _r.Random(2), giri_saltati=set(range(600, 660, 5)))
    dopo = [m for m in pausa if 660 <= m < 720]
    assert len(dopo) <= 1.2 * 150 / 24 + 3 * math.sqrt(150 / 24) + 1
