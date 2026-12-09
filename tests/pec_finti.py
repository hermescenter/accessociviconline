# SPDX-License-Identifier: AGPL-3.0-or-later
"""Gestore PEC finto per i test (16 TST-R20, R21; 02 PEC-R71, R73), senza rete esterna.

- ``Ca``: CA finta (cryptography) che firma certificati TLS e certificati del gestore;
- ``ricevuta`` / ``busta_trasporto``: messaggi PEC realistici (daticert.xml, postacert.eml,
  firma S/MIME detached come quella dei gestori, che il software scarta senza verificarla: D-32);
- ``ServerSmtp``: aiosmtpd con TLS implicito o STARTTLS, AUTH e risposte programmabili;
- ``ServerImap``: server IMAP4rev1 minimo (thread + ssl) con i comandi usati da imap-tools.
"""
import email
import itertools
import re
import socket
import socketserver
import ssl
import threading
from datetime import datetime, timedelta, timezone
from email import policy
from email.message import EmailMessage
from email.utils import format_datetime, make_msgid
from ipaddress import IPv4Address
from pathlib import Path
from xml.sax.saxutils import escape

from aiosmtpd.controller import Controller
from aiosmtpd.smtp import AuthResult
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.serialization import pkcs7
from cryptography.x509.oid import NameOID

ORA_TEST = datetime(2027, 3, 2, 9, 30, tzinfo=timezone.utc)  # martedì 10:30 a Roma, in finestra


# ---------------------------------------------------------------- certificati

def _nome(cn):
    return x509.Name([x509.NameAttribute(NameOID.COUNTRY_NAME, "IT"), x509.NameAttribute(NameOID.COMMON_NAME, cn)])


class Ca:
    def __init__(self, cn="CA finta dei test"):
        self.chiave = ec.generate_private_key(ec.SECP256R1())
        inizio = datetime(2020, 1, 1, tzinfo=timezone.utc)
        self.cert = (x509.CertificateBuilder().subject_name(_nome(cn)).issuer_name(_nome(cn))
                     .public_key(self.chiave.public_key()).serial_number(x509.random_serial_number())
                     .not_valid_before(inizio).not_valid_after(inizio + timedelta(days=36500))
                     .add_extension(x509.BasicConstraints(ca=True, path_length=None), critical=True)
                     .sign(self.chiave, hashes.SHA256()))

    def emetti(self, cn, *, san=None):
        chiave = ec.generate_private_key(ec.SECP256R1())
        inizio = datetime(2020, 1, 1, tzinfo=timezone.utc)
        b = (x509.CertificateBuilder().subject_name(_nome(cn)).issuer_name(self.cert.subject)
             .public_key(chiave.public_key()).serial_number(x509.random_serial_number())
             .not_valid_before(inizio).not_valid_after(inizio + timedelta(days=36500)))
        if san:
            b = b.add_extension(x509.SubjectAlternativeName(san), critical=False)
        return b.sign(self.chiave, hashes.SHA256()), chiave

    def pem(self) -> bytes:
        return self.cert.public_bytes(serialization.Encoding.PEM)

    def contesti_tls(self, cartella: Path):
        """(contesto server, contesto client che si fida solo di questa CA)."""
        cert, chiave = self.emetti("localhost", san=[x509.DNSName("localhost"), x509.IPAddress(IPv4Address("127.0.0.1"))])
        cartella.mkdir(parents=True, exist_ok=True)
        (cartella / "srv.pem").write_bytes(cert.public_bytes(serialization.Encoding.PEM))
        (cartella / "srv.key").write_bytes(chiave.private_bytes(serialization.Encoding.PEM,
                                           serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))
        srv = ssl.create_default_context(ssl.Purpose.CLIENT_AUTH)
        srv.load_cert_chain(cartella / "srv.pem", cartella / "srv.key")
        cli = ssl.create_default_context(cadata=self.pem().decode())
        return srv, cli


# ---------------------------------------------------------------- messaggi PEC

def daticert(tipo, *, mittente, destinatario, oggetto, msgid, identificativo, data, zona="+0100",
             consegna=None, errore="nessuno", errore_esteso=None, tipo_ricevuta="completa",
             gestore="GESTORE FINTO S.p.A.") -> bytes:
    """daticert.xml come quello dei gestori italiani (DM 2/11/2005, struttura di 02 PEC-R33)."""
    mittente, destinatario, oggetto, msgid = map(escape, (mittente, destinatario, oggetto, msgid))
    righe = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        f'<postacert tipo="{tipo}" errore="{errore}">',
        "  <intestazione>",
        f"    <mittente>{mittente}</mittente>",
        f'    <destinatari tipo="certificato">{destinatario}</destinatari>',
        f"    <risposte>{mittente}</risposte>",
        f"    <oggetto>{oggetto}</oggetto>",
        "  </intestazione>",
        "  <dati>",
        f"    <gestore-emittente>{gestore}</gestore-emittente>",
        f'    <data zona="{zona}">',
        f"      <giorno>{data:%d/%m/%Y}</giorno>",
        f"      <ora>{data:%H:%M:%S}</ora>",
        "    </data>",
        f"    <identificativo>{identificativo}</identificativo>",
        f"    <msgid>{msgid}</msgid>",
    ]
    if tipo == "avvenuta-consegna":
        righe.append(f'    <ricevuta tipo="{tipo_ricevuta}" />')
    if consegna:
        righe.append(f"    <consegna>{consegna}</consegna>")
    if errore_esteso:
        righe.append(f"    <errore-esteso>{errore_esteso}</errore-esteso>")
    righe += ["  </dati>", "</postacert>", ""]
    return "\n".join(righe).encode("utf-8")


_contatore = itertools.count(1)
OGGETTI = {"accettazione": "ACCETTAZIONE", "non-accettazione": "AVVISO DI NON ACCETTAZIONE",
           "presa-in-carico": "PRESA IN CARICO", "avvenuta-consegna": "CONSEGNA",
           "errore-consegna": "AVVISO DI MANCATA CONSEGNA",
           "preavviso-errore-consegna": "AVVISO DI MANCATA CONSEGNA PER SUP. TEMPO MASSIMO",
           "rilevazione-virus": "PROBLEMA DI SICUREZZA"}


def _firma(interno: EmailMessage, firmatario) -> bytes:
    cert, chiave = firmatario
    return (pkcs7.PKCS7SignatureBuilder().set_data(interno.as_bytes(policy=policy.SMTP))
            .add_signer(cert, chiave, hashes.SHA256())
            .sign(serialization.Encoding.SMIME, [pkcs7.PKCS7Options.DetachedSignature]))


def _busta(intestazioni: dict, interno: EmailMessage, firmatario) -> bytes:
    testa = "".join(f"{k}: {v}\r\n" for k, v in intestazioni.items()).encode()
    if firmatario is None:
        return testa + interno.as_bytes(policy=policy.SMTP)
    firmato = _firma(interno, firmatario).replace(b"\r\n", b"\n").replace(b"\n", b"\r\n")
    return testa + firmato


def ricevuta(tipo, *, msgid, mittente, destinatario, oggetto="Istanza di accesso civico", data=None,
             zona="+0100", consegna=None, errore="nessuno", errore_esteso=None, firmatario=None,
             nome_xml="daticert.xml", senza_daticert=False, xml=None, identificativo=None,
             originale: bytes | None = None, intestazione=True) -> bytes:
    """Ricevuta PEC firmata dal gestore (struttura di 02 § 7.1)."""
    data = data or datetime(2027, 3, 2, 10, 31, 2)
    identificativo = identificativo or f"opec210.{data:%Y%m%d%H%M%S}.{next(_contatore):05d}.01.1.1@pec.gestore.example"
    interno = EmailMessage(policy=policy.SMTP)
    interno.set_content(f"Ricevuta di {tipo}\nIl messaggio \"{oggetto}\" inviato da \"{mittente}\" "
                        f"il {data:%d/%m/%Y} alle ore {data:%H:%M:%S} ...\nIdentificativo: {identificativo}\n")
    interno.make_mixed()
    if originale is not None:
        interno.add_attachment(email.message_from_bytes(originale, policy=policy.SMTP), filename="postacert.eml")
    if not senza_daticert:
        dc = xml if xml is not None else daticert(tipo, mittente=mittente, destinatario=destinatario, oggetto=oggetto,
                                                  msgid=msgid, identificativo=identificativo, data=data, zona=zona,
                                                  consegna=consegna, errore=errore, errore_esteso=errore_esteso)
        interno.add_attachment(dc, maintype="application", subtype="xml", filename=nome_xml)
    intest = {"From": f'"Per conto di: {mittente}" <posta-certificata@pec.gestore.example>',
              "To": mittente, "Subject": f"{OGGETTI[tipo]}: {oggetto}",
              "Date": format_datetime(data.replace(tzinfo=timezone(timedelta(hours=int(zona[:3]))))),
              "Message-ID": f"<{identificativo}>"}
    if intestazione:
        intest["X-Ricevuta"] = tipo
        intest["X-Riferimento-Message-ID"] = msgid
    if tipo == "avvenuta-consegna":
        intest["X-TipoRicevuta"] = "completa"
    return _busta(intest, interno, firmatario)


def busta_trasporto(*, da, a, oggetto, testo, in_reply_to=None, firmatario=None, data=None,
                    trasporto="posta-certificata", identificativo=None, allegati=()) -> bytes:
    """Busta di trasporto con postacert.eml (per esempio la risposta dell'ente)."""
    data = data or datetime(2027, 3, 10, 11, 0, 0)
    identificativo = identificativo or f"opec299.{data:%Y%m%d%H%M%S}.{next(_contatore):05d}.02.1.1@pec.ente.example"
    orig = EmailMessage(policy=policy.SMTP)
    orig["From"], orig["To"], orig["Subject"] = da, a, oggetto
    orig["Message-ID"] = make_msgid(domain="pec.ente.example")
    orig["Date"] = format_datetime(data.replace(tzinfo=timezone.utc))
    if in_reply_to:
        orig["In-Reply-To"] = in_reply_to
        orig["References"] = in_reply_to
    orig.set_content(testo)
    for nome, mime, contenuto in allegati:
        p, _, s = mime.partition("/")
        orig.add_attachment(contenuto, maintype=p, subtype=s, filename=nome)
    interno = EmailMessage(policy=policy.SMTP)
    interno.set_content(f"Messaggio di posta certificata\nIl giorno {data:%d/%m/%Y} alle ore {data:%H:%M:%S} "
                        f"il messaggio \"{oggetto}\" è stato inviato da \"{da}\"\n")
    interno.make_mixed()
    interno.add_attachment(email.message_from_bytes(orig.as_bytes(policy=policy.SMTP), policy=policy.SMTP),
                           filename="postacert.eml")
    interno.add_attachment(daticert(trasporto, mittente=da, destinatario=a, oggetto=oggetto,
                                    msgid=orig["Message-ID"], identificativo=identificativo, data=data),
                           maintype="application", subtype="xml", filename="daticert.xml")
    intest = {"From": f'"Per conto di: {da}" <posta-certificata@pec.ente.example>', "To": a,
              "Subject": f"POSTA CERTIFICATA: {oggetto}", "Date": format_datetime(data.replace(tzinfo=timezone.utc)),
              "Message-ID": f"<{identificativo}>", "X-Trasporto": trasporto, "Reply-To": da}
    return _busta(intest, interno, firmatario)


# ---------------------------------------------------------------- SMTP finto (aiosmtpd)

class _Gestore:
    def __init__(self, server):
        self.server = server

    async def handle_DATA(self, srv, session, envelope):
        s = self.server
        s.tentativi += 1
        if s.risposte:
            r = s.risposte.pop(0)
            if r:
                return r
        s.ricevuti.append((envelope.mail_from, list(envelope.rcpt_tos), envelope.original_content))
        return "250 2.0.0 OK accettato"


class ServerSmtp:
    """aiosmtpd su 127.0.0.1, porta casuale; ``risposte``: coda di risposte forzate a DATA."""

    def __init__(self, contesto_srv, *, tls="ssl", utente="ricerca@pec.esempio.it", password="segreto-di-prova"):
        self.ricevuti, self.risposte, self.tentativi = [], [], 0
        self.utente, self.password = utente, password
        kw = dict(hostname="127.0.0.1", port=0, authenticator=self._auth, auth_require_tls=True)
        if tls == "ssl":  # TLS implicito: aiosmtpd non lo vede come sessione TLS
            kw.update(ssl_context=contesto_srv, auth_require_tls=False)
        else:
            kw.update(tls_context=contesto_srv, require_starttls=True)
        self.porta = self._porta_libera()
        kw["port"] = self.porta
        self.controller = Controller(_Gestore(self), server_hostname="localhost", **kw)

    @staticmethod
    def _porta_libera():
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            return s.getsockname()[1]

    def _auth(self, server, session, envelope, mechanism, auth_data):
        ok = auth_data.login.decode() == self.utente and auth_data.password.decode() == self.password
        return AuthResult(success=ok, handled=False)

    def avvia(self):
        # con ssl_context il controllo «pronto» di aiosmtpd non riesce a collegarsi: lo si salta
        self.controller.ready_timeout = 5
        try:
            self.controller.start()
        except Exception:  # noqa: BLE001
            pass
        return self

    def ferma(self):
        try:
            self.controller.stop()
        except Exception:  # noqa: BLE001
            pass


# ---------------------------------------------------------------- IMAP finto

class Casella:
    def __init__(self, utente, password, uidvalidity=1700000000):
        self.utente, self.password, self.uidvalidity = utente, password, uidvalidity
        self.messaggi: list[tuple[int, bytes]] = []
        self.prossimo_uid = 1
        self.fetch_rotto_dopo = None  # simula una connessione persa dopo n FETCH

    def aggiungi(self, dati: bytes) -> int:
        uid = self.prossimo_uid
        self.prossimo_uid += 1
        self.messaggi.append((uid, dati))
        return uid


class _Imap(socketserver.StreamRequestHandler):
    def _w(self, riga):
        self.wfile.write(riga if isinstance(riga, bytes) else (riga + "\r\n").encode())

    def handle(self):
        srv = self.server
        cas = srv.casella
        if srv.tls == "ssl":
            self.request = srv.contesto.wrap_socket(self.request, server_side=True)
            self.rfile, self.wfile = self.request.makefile("rb"), self.request.makefile("wb", buffering=0)
        self._w("* OK [CAPABILITY IMAP4rev1 STARTTLS] IMAP finto pronto")
        autenticato, fetch = False, 0
        while True:
            riga = self.rfile.readline()
            if not riga:
                return
            parti = riga.decode().rstrip("\r\n").split(" ", 2)
            tag, cmd, arg = parti[0], parti[1].upper(), (parti[2] if len(parti) > 2 else "")
            if cmd == "CAPABILITY":
                self._w("* CAPABILITY IMAP4rev1 STARTTLS UIDPLUS")
                self._w(f"{tag} OK CAPABILITY completed")
            elif cmd == "STARTTLS":
                self._w(f"{tag} OK Begin TLS")
                self.request = srv.contesto.wrap_socket(self.request, server_side=True)
                self.rfile, self.wfile = self.request.makefile("rb"), self.request.makefile("wb", buffering=0)
            elif cmd == "LOGIN":
                u, p = re.findall(r'"((?:[^"\\]|\\.)*)"', arg) or arg.split(" ", 1)
                if u == cas.utente and p == cas.password:
                    autenticato = True
                    self._w(f"{tag} OK LOGIN completed")
                else:
                    self._w(f"{tag} NO [AUTHENTICATIONFAILED] Invalid credentials")
            elif not autenticato:
                self._w(f"{tag} BAD autenticarsi prima")
            elif cmd in ("SELECT", "EXAMINE"):
                self._w(f"* {len(cas.messaggi)} EXISTS")
                self._w(f"* OK [UIDVALIDITY {cas.uidvalidity}] UIDs valid")
                self._w(f"* OK [UIDNEXT {cas.prossimo_uid}] Predicted next UID")
                self._w(f"{tag} OK [READ-WRITE] SELECT completed")
            elif cmd == "STATUS":
                self._w(f'* STATUS "INBOX" (UIDVALIDITY {cas.uidvalidity} UIDNEXT {cas.prossimo_uid} MESSAGES {len(cas.messaggi)})')
                self._w(f"{tag} OK STATUS completed")
            elif cmd == "LIST":
                self._w('* LIST (\\HasNoChildren) "/" "INBOX"')
                self._w(f"{tag} OK LIST completed")
            elif cmd == "UID":
                sotto, _, resto = arg.partition(" ")
                if sotto.upper() == "SEARCH":
                    m = re.search(r"UID (\d+):\*", resto)
                    da = int(m.group(1)) if m else 1
                    uids = [u for u, _ in cas.messaggi if u >= da]
                    if not uids and cas.messaggi:  # RFC 3501: n:* comprende sempre l'ultimo
                        uids = [cas.messaggi[-1][0]]
                    self._w("* SEARCH" + "".join(f" {u}" for u in uids))
                    self._w(f"{tag} OK SEARCH completed")
                elif sotto.upper() == "FETCH":
                    fetch += 1
                    if cas.fetch_rotto_dopo is not None and fetch > cas.fetch_rotto_dopo:
                        return  # connessione persa
                    uid = int(resto.split(" ", 1)[0])
                    for n, (u, dati) in enumerate(cas.messaggi, 1):
                        if u == uid:
                            self._w(f"* {n} FETCH (UID {u} BODY[] {{{len(dati)}}}".encode() + b"\r\n" + dati + b")\r\n")
                    self._w(f"{tag} OK FETCH completed")
                else:
                    self._w(f"{tag} BAD non supportato")
            elif cmd == "NOOP":
                self._w(f"{tag} OK NOOP")
            elif cmd == "LOGOUT":
                self._w("* BYE arrivederci")
                self._w(f"{tag} OK LOGOUT completed")
                return
            else:
                self._w(f"{tag} BAD comando sconosciuto")


class _ServerTcp(socketserver.ThreadingTCPServer):
    allow_reuse_address = True
    daemon_threads = True


class ServerImap:
    def __init__(self, contesto_srv, casella: Casella, *, tls="ssl"):
        self.srv = _ServerTcp(("127.0.0.1", 0), _Imap)
        self.srv.contesto, self.srv.casella, self.srv.tls = contesto_srv, casella, tls
        self.porta = self.srv.server_address[1]
        self.casella = casella

    def avvia(self):
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()
        return self

    def ferma(self):
        self.srv.shutdown()
        self.srv.server_close()
