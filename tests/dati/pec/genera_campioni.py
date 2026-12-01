# SPDX-License-Identifier: AGPL-3.0-or-later
"""Rigenera il corpus PEC sintetico (02 PEC-R70, 16 § 5): ``python tests/dati/pec/genera_campioni.py``.

Ogni campione è un .eml firmato con la CA finta ``ca-finta.pem`` (la chiave non si salva:
rigenerando cambiano firme e sha256) e un .json con il risultato atteso di ``sbusta``.
Indirizzi e nomi sono inventati (dominio .example / esempio.it).
"""
import json
import sys
from datetime import datetime
from pathlib import Path

QUI = Path(__file__).resolve().parent
sys.path.insert(0, str(QUI.parents[1]))
sys.path.insert(0, str(QUI.parents[2] / "src"))

from pec_finti import Ca, busta_trasporto, daticert, ricevuta  # noqa: E402

from aco.pec.sbusta import sbusta  # noqa: E402

MITT, DEST = "ricerca@pec.esempio.it", "protocollo@pec.comune.esempio.it"
MSGID = "<aco-2027-7k3q9m.1700000000.42@pec.esempio.it>"
OGG = "Istanza di accesso civico generalizzato [ACO-2027-7K3Q9M]"


def campioni(firm):
    d = dict(msgid=MSGID, mittente=MITT, destinatario=DEST, oggetto=OGG, firmatario=firm)
    yield "accettazione", ricevuta("accettazione", **d)
    yield "non-accettazione", ricevuta("non-accettazione", errore="altro", errore_esteso="virus rilevato", **d)
    yield "presa-in-carico", ricevuta("presa-in-carico", **d)
    yield "avvenuta-consegna", ricevuta("avvenuta-consegna", consegna=DEST, originale=b"Subject: x\r\n\r\ncorpo\r\n", **d)
    yield "avvenuta-consegna-estiva", ricevuta("avvenuta-consegna", consegna=DEST, zona="+0200",
                                               data=datetime(2027, 7, 6, 10, 14, 2), **d)
    yield "errore-consegna", ricevuta("errore-consegna", consegna=DEST, errore="no-dest",
                                      errore_esteso="5.1.1 - casella inesistente", **d)
    yield "preavviso-errore-consegna", ricevuta("preavviso-errore-consegna", consegna=DEST, errore="altro", **d)
    yield "rilevazione-virus", ricevuta("rilevazione-virus", errore="virus", **d)
    yield "certdata-xml", ricevuta("accettazione", nome_xml="certdata.xml", **d)
    yield "daticert-mancante", ricevuta("accettazione", senza_daticert=True, **d)
    yield "senza-intestazione", ricevuta("accettazione", intestazione=False, **d)
    xml_latin1 = daticert("accettazione", mittente=MITT, destinatario=DEST, oggetto="Città", msgid=MSGID,
                          identificativo="opec.latin1@pec.gestore.example", data=datetime(2027, 3, 2, 10, 0)
                          ).replace("Città".encode(), "Città".encode("latin-1"))
    yield "xml-latin1", ricevuta("accettazione", xml=xml_latin1, **d)
    yield "non-firmata", ricevuta("accettazione", **{**d, "firmatario": None})
    yield "busta-trasporto", busta_trasporto(da=DEST, a=MITT, oggetto=f"Re: {OGG}", testo="Si trasmettono i documenti.",
                                             in_reply_to=MSGID, firmatario=firm)
    yield "busta-anomalia", busta_trasporto(da="ufficio@comune.esempio.it", a=MITT, oggetto="Risposta da posta ordinaria",
                                            testo="Messaggio non PEC", trasporto="errore", firmatario=firm)
    yield "oggetto-rfc2047", busta_trasporto(da=DEST, a=MITT, oggetto="Risposta all'istanza: perché è così",
                                             testo="ACO-2027-7K3Q9M", firmatario=firm)


def atteso(b) -> dict:
    return {"tipo": b.tipo, "riferimento": b.riferimento, "problemi": b.problemi,
            "daticert": {k: b.daticert.get(k) for k in ("tipo", "errore", "id_pec", "msgid", "consegnato_a",
                                                         "data_certificata", "errore_esteso")},
            "postacert": b.postacert is not None, "firmato": b.firma is not None}


if __name__ == "__main__":
    ca = Ca("CA finta del corpus PEC")
    firm = ca.emetti("Gestore PEC finto - firma ricevute")
    (QUI / "ca-finta.pem").write_bytes(ca.pem())
    out = QUI / "campioni"
    for nome, dati in campioni(firm):
        (out / f"{nome}.eml").write_bytes(dati)
        (out / f"{nome}.json").write_text(json.dumps(atteso(sbusta(dati)), indent=1, ensure_ascii=False) + "\n",
                                          encoding="utf-8")
        print(nome)
