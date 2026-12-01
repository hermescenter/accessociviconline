# SPDX-License-Identifier: AGPL-3.0-or-later
"""Sbustamento di un messaggio PEC (02 § 7): funzione pura, bytes -> Busta (PEC-R02).

Nessun accesso a rete o database. MIME con ``email`` (stdlib), XML con ``xml.etree``
(11 § 2); il DOCTYPE è rifiutato, quindi niente entità esterne.
"""
import email
import hashlib
import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from datetime import datetime
from email import policy
from email.utils import getaddresses

# X-Ricevuta -> tipo (01 ricevuta_pec.tipo usa gli stessi valori)
RICEVUTE = ("accettazione", "non-accettazione", "presa-in-carico", "avvenuta-consegna",
            "errore-consegna", "preavviso-errore-consegna", "rilevazione-virus")
NOMI_DATICERT = ("daticert.xml", "certdata.xml")  # PEC-R31: entrambi
INTESTAZIONI = ("X-Ricevuta", "X-Trasporto", "X-Riferimento-Message-ID", "X-TipoRicevuta",
                "X-VerificaSicurezza", "Message-ID", "From", "To", "Subject", "Date",
                "In-Reply-To", "References")
CODICE_PRATICA = re.compile(r"\bACO-\d{4}-[0-9A-HJKMNP-TV-Z]{6}\b")


@dataclass
class Busta:
    tipo: str  # uno di RICEVUTE, oppure posta-certificata, errore, posta-ordinaria
    intestazioni: dict = field(default_factory=dict)
    daticert: dict = field(default_factory=dict)
    daticert_bytes: bytes | None = None
    postacert: bytes | None = None
    allegati: list = field(default_factory=list)  # [{nome, tipo_mime, sha256}]
    problemi: list = field(default_factory=list)
    firmato: bytes | None = None  # contenuto firmato (CRLF), per firma.py
    firma: bytes | None = None    # smime.p7s DER

    @property
    def e_ricevuta(self) -> bool:
        return self.tipo in RICEVUTE

    @property
    def riferimento(self) -> str | None:
        """Message-ID del nostro messaggio (PEC-R50 chiavi 1-2), normalizzato."""
        return normalizza_msgid(self.intestazioni.get("X-Riferimento-Message-ID")
                                or self.daticert.get("msgid"))


def normalizza_msgid(v: str | None) -> str | None:
    """PEC-R35: con parentesi angolari, dominio minuscolo."""
    if not v:
        return None
    v = v.strip().strip("<>").strip()
    if not v:
        return None
    sx, _, dx = v.rpartition("@")
    return f"<{sx}@{dx.lower()}>" if sx else f"<{v}>"


def _testo(el, percorso):
    x = el.find(percorso)
    return x.text.strip() if x is not None and x.text else None


def leggi_daticert(dati: bytes) -> tuple[dict, list]:
    """XPath di PEC-R33. Restituisce (campi, problemi)."""
    problemi = []
    if b"<!DOCTYPE" in dati.upper() or b"<!ENTITY" in dati.upper():
        return {}, ["daticert_illeggibile"]
    try:
        radice = ET.fromstring(dati)
    except ET.ParseError:
        try:  # codifica dichiarata sbagliata (es. ISO-8859-1 dichiarata UTF-8)
            testo = dati.decode("latin-1")
            testo = re.sub(r"^<\?xml[^>]*\?>", "", testo.lstrip())
            radice = ET.fromstring(testo)
            problemi.append("xml_recuperato")
        except ET.ParseError:
            return {}, ["daticert_illeggibile"]
    d = {"tipo": radice.get("tipo"), "errore": radice.get("errore"),
         "mittente": _testo(radice, "intestazione/mittente"),
         "destinatari": [{"indirizzo": (x.text or "").strip(), "tipo": x.get("tipo")}
                         for x in radice.findall("intestazione/destinatari")],
         "oggetto": _testo(radice, "intestazione/oggetto"),
         "gestore": _testo(radice, "dati/gestore-emittente"),
         "id_pec": _testo(radice, "dati/identificativo"),
         "msgid": _testo(radice, "dati/msgid"),
         "consegnato_a": _testo(radice, "dati/consegna"),
         "errore_esteso": _testo(radice, "dati/errore-esteso")}
    r = radice.find("dati/ricevuta")
    d["tipo_ricevuta"] = r.get("tipo") if r is not None else None
    giorno, ora = _testo(radice, "dati/data/giorno"), _testo(radice, "dati/data/ora")
    zona = (radice.find("dati/data").get("zona") if radice.find("dati/data") is not None else None) or "+0000"
    if giorno and ora:
        try:  # PEC-R34: fuso dichiarato, non quello del server
            d["data_certificata"] = datetime.strptime(f"{giorno} {ora} {zona}", "%d/%m/%Y %H:%M:%S %z").isoformat()
        except ValueError:
            problemi.append("data_illeggibile")
    else:
        problemi.append("data_mancante")
    return d, problemi


def _parti_firmate(dati: bytes, boundary: str) -> tuple[bytes | None, bytes | None]:
    """Primo corpo di multipart/signed così com'è sul filo (RFC 1847), con CRLF."""
    norm = dati.replace(b"\r\n", b"\n")
    delim = b"\n--" + boundary.encode()
    inizio = norm.find(delim)
    if inizio < 0:
        return None, None
    inizio += len(delim)
    inizio = norm.index(b"\n", inizio) + 1
    fine = norm.find(delim, inizio)
    if fine < 0:
        return None, None
    return norm[inizio:fine].replace(b"\n", b"\r\n"), None


def _decodifica(parte) -> bytes:
    import base64
    import quopri

    grezzo = parte.as_bytes(policy=policy.SMTP).split(b"\r\n\r\n", 1)[-1]
    if (parte.get("Content-Transfer-Encoding") or "").lower() == "base64":
        return base64.b64decode(b"".join(grezzo.split()))
    return quopri.decodestring(grezzo)


def sbusta(dati: bytes) -> Busta:
    msg = email.message_from_bytes(dati, policy=policy.default)
    intest = {}
    for h in INTESTAZIONI:
        v = msg.get(h)
        if v is not None:
            intest[h] = str(v).strip()
    b = Busta(tipo="posta-ordinaria", intestazioni=intest)

    contenuto = msg
    if msg.get_content_type() == "multipart/signed":
        b.firmato, _ = _parti_firmate(dati, msg.get_param("boundary") or "")
        parti = msg.get_payload()
        contenuto = parti[0] if parti else msg
        for p in parti[1:]:
            if p.get_content_type() in ("application/pkcs7-signature", "application/x-pkcs7-signature"):
                b.firma = p.get_payload(decode=True)
        if b.firmato is None:
            b.problemi.append("firma_illeggibile")
    else:
        b.problemi.append("firma_assente")

    for parte in contenuto.walk() if contenuto.is_multipart() else [contenuto]:
        if parte is contenuto and contenuto.is_multipart():
            continue
        nome = (parte.get_filename() or "").lower()
        ctype = parte.get_content_type()
        if nome in NOMI_DATICERT and b.daticert_bytes is None:
            b.daticert_bytes = parte.get_payload(decode=True)
        elif ctype == "message/rfc822" and b.postacert is None and nome in ("postacert.eml", ""):
            if (parte.get("Content-Transfer-Encoding") or "").lower() in ("base64", "quoted-printable"):
                b.postacert = _decodifica(parte)  # non conforme a RFC 2046, ma capita
            else:
                interno = parte.get_payload()
                m = interno[0] if isinstance(interno, list) else interno
                b.postacert = m.as_bytes(policy=policy.SMTP)
        elif parte.get_content_disposition() == "attachment":
            corpo = parte.get_payload(decode=True) or b""
            b.allegati.append({"nome": parte.get_filename(), "tipo_mime": ctype,
                               "sha256": hashlib.sha256(corpo).hexdigest()})

    if b.daticert_bytes is not None:
        b.daticert, problemi = leggi_daticert(b.daticert_bytes)
        b.problemi += problemi

    # PEC-R31: tipo dall'intestazione; l'XML vince in caso di disaccordo
    x_ric = (intest.get("X-Ricevuta") or "").lower()
    x_tra = (intest.get("X-Trasporto") or "").lower()
    if x_ric:
        b.tipo = x_ric
    elif x_tra == "posta-certificata":
        b.tipo = "posta-certificata"
    elif x_tra == "errore":
        b.tipo = "errore"
    xml_tipo = (b.daticert.get("tipo") or "").lower()
    if xml_tipo:
        if not x_ric and not x_tra:
            b.problemi.append("intestazione_mancante")
            b.tipo = xml_tipo
        elif xml_tipo != b.tipo:
            b.problemi.append("incoerenza_tipo")
            b.tipo = xml_tipo
    if b.tipo not in RICEVUTE + ("posta-certificata", "errore", "posta-ordinaria"):
        b.problemi.append("tipo_sconosciuto")
        b.tipo = "posta-ordinaria"
    if b.e_ricevuta and b.daticert_bytes is None:
        b.problemi.append("daticert_mancante")
    return b


def mittente(b: Busta) -> str | None:
    """Mittente reale: per le buste di trasporto il From del postacert.eml."""
    if b.postacert:
        m = email.message_from_bytes(b.postacert, policy=policy.default)
        indirizzi = getaddresses([str(m.get("From", ""))])
        if indirizzi and indirizzi[0][1]:
            return indirizzi[0][1].lower()
    if b.daticert.get("mittente"):
        return b.daticert["mittente"].lower()
    indirizzi = getaddresses([b.intestazioni.get("From", "")])
    return indirizzi[0][1].lower() if indirizzi and indirizzi[0][1] else None


def chiavi_risposta(b: Busta) -> dict:
    """Chiavi 3-4 di PEC-R50 lette nel postacert.eml (o nel messaggio stesso)."""
    sorgente = email.message_from_bytes(b.postacert, policy=policy.default) if b.postacert else None
    intest = {k: str(sorgente.get(k, "")) for k in ("In-Reply-To", "References", "Subject")} if sorgente else \
        {k: b.intestazioni.get(k, "") for k in ("In-Reply-To", "References", "Subject")}
    rif = [normalizza_msgid(x) for x in re.findall(r"<[^>]+>", intest["In-Reply-To"] + " " + intest["References"])]
    testo = intest["Subject"]
    if sorgente is not None:
        corpo = sorgente.get_body(preferencelist=("plain",))
        if corpo is not None:
            try:
                testo += "\n" + corpo.get_content()
            except (LookupError, UnicodeDecodeError):
                pass
    return {"riferimenti": list(dict.fromkeys(r for r in rif if r)), "codici": sorted(set(CODICE_PRATICA.findall(testo))),
            "oggetto": intest["Subject"]}
