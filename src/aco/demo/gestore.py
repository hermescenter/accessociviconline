# SPDX-License-Identifier: AGPL-3.0-or-later
"""Gestore PEC finto della demo: server SMTP e IMAP locali con TLS, ricevute e buste come quelle dei gestori italiani.

Solo libreria standard e ``cryptography`` (già dipendenza di base): niente aiosmtpd, così ``aco demo crea`` funziona con
la sola installazione normale. I messaggi (struttura di 02 § 7.1, DM 2/11/2005) sono gli stessi dei test PEC
(``tests/pec_finti.py``): daticert.xml, postacert.eml, firma S/MIME del gestore (che ACO scarta senza verificarla,
D-32). Ogni indirizzo dei gestori è in un dominio ``.demo.invalid`` (RFC 2606: non instradabile).
"""
from __future__ import annotations

import base64
import email
import re
import socket
import socketserver
import ssl
import threading
from datetime import datetime, timedelta, timezone
from email import policy
from email.message import EmailMessage
from email.utils import format_datetime
from ipaddress import IPv4Address
from pathlib import Path
from xml.sax.saxutils import escape

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.serialization import pkcs7
from cryptography.x509.oid import NameOID

GESTORE_MITTENTE = "GESTORE PEC DIMOSTRATIVO S.p.A. (DEMO)"
DOMINIO_GESTORE = "pec.gestore.demo.invalid"
DOMINIO_ENTI = "pec.ente.demo.invalid"


# ---------------------------------------------------------------- certificati

def _nome(cn):
    return x509.Name([x509.NameAttribute(NameOID.COUNTRY_NAME, "IT"),
                      x509.NameAttribute(NameOID.ORGANIZATION_NAME, "DEMO - non valido"),
                      x509.NameAttribute(NameOID.COMMON_NAME, cn)])


class Ca:
    """CA finta: firma il certificato TLS dei server locali e quelli dei gestori e degli enti (firme mai verificate)."""

    def __init__(self, cn="CA DIMOSTRATIVA di Accesso Civico Online (DEMO)"):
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
        (cartella / "srv.key").unlink()
        return srv, cli


def firma_cms(dati: bytes, firmatario, *, staccata: bool) -> bytes:
    cert, chiave = firmatario
    b = pkcs7.PKCS7SignatureBuilder().set_data(dati).add_signer(cert, chiave, hashes.SHA256())
    if staccata:
        return b.sign(serialization.Encoding.SMIME, [pkcs7.PKCS7Options.DetachedSignature])
    return b.sign(serialization.Encoding.DER, [pkcs7.PKCS7Options.Binary])


# ---------------------------------------------------------------- messaggi PEC (02 § 7.1)

def daticert(tipo, *, mittente, destinatario, oggetto, msgid, identificativo, data, consegna=None, errore="nessuno",
             errore_esteso=None, tipo_ricevuta="completa", gestore=GESTORE_MITTENTE) -> bytes:
    zona = data.strftime("%z") or "+0100"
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
        f"    <gestore-emittente>{escape(gestore)}</gestore-emittente>",
        f'    <data zona="{zona}">',
        f"      <giorno>{data:%d/%m/%Y}</giorno>",
        f"      <ora>{data:%H:%M:%S}</ora>",
        "    </data>",
        f"    <identificativo>{identificativo}</identificativo>",
        f"    <msgid>{escape(msgid)}</msgid>",
    ]
    if tipo == "avvenuta-consegna":
        righe.append(f'    <ricevuta tipo="{tipo_ricevuta}" />')
    if consegna:
        righe.append(f"    <consegna>{escape(consegna)}</consegna>")
    if errore_esteso:
        righe.append(f"    <errore-esteso>{escape(errore_esteso)}</errore-esteso>")
    righe += ["  </dati>", "</postacert>", ""]
    return "\n".join(righe).encode("utf-8")


OGGETTI = {"accettazione": "ACCETTAZIONE", "non-accettazione": "AVVISO DI NON ACCETTAZIONE",
           "presa-in-carico": "PRESA IN CARICO", "avvenuta-consegna": "CONSEGNA",
           "errore-consegna": "AVVISO DI MANCATA CONSEGNA",
           "preavviso-errore-consegna": "AVVISO DI MANCATA CONSEGNA PER SUP. TEMPO MASSIMO",
           "rilevazione-virus": "PROBLEMA DI SICUREZZA"}
TESTI = {"accettazione": "Il messaggio è stato accettato dal sistema",
         "non-accettazione": "Il messaggio non è stato accettato dal sistema",
         "presa-in-carico": "Il messaggio è stato preso in carico dal gestore del destinatario",
         "avvenuta-consegna": "Il messaggio è stato consegnato nella casella di destinazione",
         "errore-consegna": "Il messaggio non è stato consegnato",
         "preavviso-errore-consegna": "Il messaggio non risulta ancora consegnato dopo 12 ore",
         "rilevazione-virus": "Il messaggio contiene un virus ed è stato rifiutato"}


def _roma(data: datetime) -> datetime:
    from zoneinfo import ZoneInfo

    return data.astimezone(ZoneInfo("Europe/Rome"))


def _busta(intestazioni: dict, interno: EmailMessage, firmatario) -> bytes:
    testa = "".join(f"{k}: {v}\r\n" for k, v in intestazioni.items()).encode()
    if firmatario is None:
        return testa + interno.as_bytes(policy=policy.SMTP)
    dati = interno.as_bytes(policy=policy.SMTP)
    return testa + firma_cms(dati, firmatario, staccata=True).replace(b"\r\n", b"\n").replace(b"\n", b"\r\n")


def ricevuta(tipo, *, msgid, mittente, destinatario, oggetto, data: datetime, identificativo: str, firmatario,
             consegna=None, errore="nessuno", errore_esteso=None, originale: bytes | None = None,
             tipo_ricevuta: str = "completa") -> bytes:
    """Ricevuta firmata dal gestore; ``originale`` (consegna completa) allega il messaggio come postacert.eml."""
    d = _roma(data)
    interno = EmailMessage(policy=policy.SMTP)
    interno.set_content(f"Ricevuta di {tipo.replace('-', ' ')} — DEMO, gestore finto\n\n"
                        f"Il giorno {d:%d/%m/%Y} alle ore {d:%H:%M:%S} il messaggio\n\"{oggetto}\"\n"
                        f"proveniente da \"{mittente}\" e indirizzato a \"{destinatario}\":\n{TESTI[tipo]}.\n"
                        f"{('Errore: ' + errore_esteso) if errore_esteso else ''}\nIdentificativo: {identificativo}\n")
    interno.make_mixed()
    if originale is not None:
        interno.add_attachment(email.message_from_bytes(originale, policy=policy.SMTP), filename="postacert.eml")
    interno.add_attachment(daticert(tipo, mittente=mittente, destinatario=destinatario, oggetto=oggetto, msgid=msgid,
                                    identificativo=identificativo, data=d, consegna=consegna, errore=errore,
                                    errore_esteso=errore_esteso, tipo_ricevuta=tipo_ricevuta),
                           maintype="application", subtype="xml", filename="daticert.xml")
    intest = {"From": f'"Posta Certificata DEMO" <posta-certificata@{DOMINIO_GESTORE}>', "To": mittente,
              "Subject": f"{OGGETTI[tipo]}: {oggetto}", "Date": format_datetime(d),
              "Message-ID": f"<{identificativo}>", "X-Ricevuta": tipo, "X-Riferimento-Message-ID": msgid,
              "X-ACO-Demo": "gestore PEC finto"}
    if tipo == "avvenuta-consegna":
        intest["X-TipoRicevuta"] = tipo_ricevuta
    if tipo == "errore-consegna":
        intest["X-VerificaSicurezza"] = "errore"
    return _busta(intest, interno, firmatario)


def busta_trasporto(*, da, a, oggetto, testo, data: datetime, identificativo: str, message_id: str, firmatario,
                    in_reply_to=None, allegati=(), trasporto="posta-certificata", html: str | None = None) -> bytes:
    """Busta di trasporto con postacert.eml (risposta dell'ente). ``trasporto`` «errore» per una busta di anomalia."""
    d = _roma(data)
    orig = EmailMessage(policy=policy.SMTP)
    orig["From"], orig["To"], orig["Subject"] = da, a, oggetto
    orig["Message-ID"] = message_id
    orig["Date"] = format_datetime(d)
    orig["X-ACO-Demo"] = "risposta inventata"
    if in_reply_to:
        orig["In-Reply-To"] = in_reply_to
        orig["References"] = in_reply_to
    orig.set_content(testo)
    if html:
        orig.add_alternative(html, subtype="html")
    for nome, mime, contenuto in allegati:
        if mime == "message/rfc822":
            orig.add_attachment(email.message_from_bytes(contenuto, policy=policy.SMTP), filename=nome)
            continue
        p, _, s = mime.partition("/")
        orig.add_attachment(contenuto, maintype=p, subtype=s, filename=nome)
    interno = EmailMessage(policy=policy.SMTP)
    interno.set_content(f"Messaggio di posta certificata (DEMO)\n\nIl giorno {d:%d/%m/%Y} alle ore {d:%H:%M:%S} il "
                        f"messaggio \"{oggetto}\" è stato inviato da \"{da}\" indirizzato a: {a}\n"
                        "Il testo originale si trova nell'allegato postacert.eml.\n"
                        f"Identificativo messaggio: {identificativo}\n")
    interno.make_mixed()
    interno.add_attachment(email.message_from_bytes(orig.as_bytes(policy=policy.SMTP), policy=policy.SMTP),
                           filename="postacert.eml")
    interno.add_attachment(daticert(trasporto, mittente=da, destinatario=a, oggetto=oggetto, msgid=message_id,
                                    identificativo=identificativo, data=d),
                           maintype="application", subtype="xml", filename="daticert.xml")
    prefisso = "POSTA CERTIFICATA" if trasporto == "posta-certificata" else "ANOMALIA MESSAGGIO"
    intest = {"From": f'"Per conto di: {da}" <posta-certificata@{DOMINIO_GESTORE}>', "To": a,
              "Subject": f"{prefisso}: {oggetto}", "Date": format_datetime(d),
              "Message-ID": f"<{identificativo}>", "X-Trasporto": trasporto, "Reply-To": da,
              "X-ACO-Demo": "gestore PEC finto"}
    return _busta(intest, interno, firmatario)


def posta_ordinaria(*, da, a, oggetto, testo, data: datetime, message_id: str) -> bytes:
    """Messaggio non PEC (posta estranea): niente busta né daticert."""
    m = EmailMessage(policy=policy.SMTP)
    m["From"], m["To"], m["Subject"] = da, a, oggetto
    m["Date"] = format_datetime(_roma(data))
    m["Message-ID"] = message_id
    m["X-ACO-Demo"] = "posta inventata"
    m.set_content(testo)
    return m.as_bytes(policy=policy.SMTP)


# ---------------------------------------------------------------- server comuni

class _ServerTcp(socketserver.ThreadingTCPServer):
    allow_reuse_address = True
    daemon_threads = True
    errori = 0

    def handle_error(self, request, client_address):
        # connessioni estranee sulla porta locale (per esempio un browser o una sonda): si contano, non si stampano
        self.errori += 1


class _Linee(socketserver.StreamRequestHandler):
    """Le righe di una risposta partono insieme (un solo invio prima di leggere il comando seguente): con tante
    scritture piccole l'algoritmo di Nagle e l'ACK ritardato costano 40 ms a comando."""

    def _w(self, riga):
        self._buf.append(riga if isinstance(riga, bytes) else (riga + "\r\n").encode())

    def _leggi(self) -> bytes:
        if self._buf:
            self.request.sendall(b"".join(self._buf))
            self._buf = []
        return self.rfile.readline()

    def _tls(self):
        self._buf = []
        self.request.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        self.request = self.server.contesto.wrap_socket(self.request, server_side=True)
        self.rfile = self.request.makefile("rb")

    def finish(self):
        try:
            if self._buf:
                self.request.sendall(b"".join(self._buf))
        except OSError:
            pass


# ---------------------------------------------------------------- SMTP finto (TLS implicito, AUTH PLAIN/LOGIN)

class _Smtp(_Linee):
    def handle(self):
        srv = self.server.finto
        self._tls()
        self._w("220 smtp.demo.invalid ESMTP gestore PEC finto (DEMO)")
        utente, mittente, destinatari = None, None, []
        while True:
            riga = self._leggi()
            if not riga:
                return
            cmd = riga.decode("utf-8", "replace").rstrip("\r\n")
            v = cmd.split(" ", 1)[0].upper()
            arg = cmd[len(v):].strip()
            if v in ("EHLO", "HELO"):
                self._w("250-smtp.demo.invalid")
                self._w("250-AUTH PLAIN LOGIN")
                self._w("250-SIZE 104857600")
                self._w("250 8BITMIME")
            elif v == "AUTH":
                parti = arg.split()
                if parti[0].upper() == "PLAIN":
                    dato = parti[1] if len(parti) > 1 else None
                    if dato is None:
                        self._w("334 ")
                        dato = self._leggi().decode().strip()
                    _, u, p = base64.b64decode(dato).decode("utf-8", "replace").split("\0")
                else:
                    self._w("334 VXNlcm5hbWU6")
                    u = base64.b64decode(self._leggi().strip()).decode()
                    self._w("334 UGFzc3dvcmQ6")
                    p = base64.b64decode(self._leggi().strip()).decode()
                if srv.credenziali.get(u) == p:
                    utente = u
                    self._w("235 2.7.0 Authentication successful")
                else:
                    self._w("535 5.7.8 Authentication credentials invalid")
            elif v == "MAIL":
                if utente is None:
                    self._w("530 5.7.0 Authentication required")
                    continue
                mittente, destinatari = re.search(r"<([^>]*)>", arg).group(1), []
                self._w("250 2.1.0 OK")
            elif v == "RCPT":
                destinatari.append(re.search(r"<([^>]*)>", arg).group(1))
                self._w("250 2.1.5 OK")
            elif v == "DATA":
                self._w("354 End data with <CR><LF>.<CR><LF>")
                righe = []
                while True:
                    r = self._leggi()
                    if not r or r in (b".\r\n", b".\n"):
                        break
                    righe.append(r[1:] if r.startswith(b"..") else r)
                dati = b"".join(righe)
                risposta = srv.decidi(utente, mittente, list(destinatari), dati)
                self._w(risposta)
                mittente, destinatari = None, []
            elif v == "RSET":
                mittente, destinatari = None, []
                self._w("250 2.0.0 OK")
            elif v == "NOOP":
                self._w("250 2.0.0 OK")
            elif v == "QUIT":
                self._w("221 2.0.0 arrivederci")
                return
            else:
                self._w("502 5.5.2 comando non riconosciuto")


class ServerSmtp:
    """``decidi(utente, mittente, destinatari, dati) -> risposta`` lo fornisce il motore della demo."""

    def __init__(self, contesto, decidi):
        self.credenziali: dict[str, str] = {}
        self.decidi = decidi
        self.srv = _ServerTcp(("127.0.0.1", 0), _Smtp)
        self.srv.contesto, self.srv.finto = contesto, self
        self.porta = self.srv.server_address[1]

    def avvia(self):
        threading.Thread(target=self.srv.serve_forever, daemon=True, name="smtp-demo").start()
        return self

    def ferma(self):
        self.srv.shutdown()
        self.srv.server_close()


# ---------------------------------------------------------------- IMAP finto (più caselle, comandi di imap-tools)

class CasellaImap:
    def __init__(self, utente, password, uidvalidity=1751800000):
        self.utente, self.password, self.uidvalidity = utente, password, uidvalidity
        self.messaggi: list[tuple[int, bytes]] = []
        self.prossimo_uid = 1
        self.lock = threading.Lock()

    def aggiungi(self, dati: bytes) -> int:
        with self.lock:
            uid = self.prossimo_uid
            self.prossimo_uid += 1
            self.messaggi.append((uid, dati))
            return uid


class _Imap(_Linee):
    def handle(self):
        caselle = self.server.caselle
        self._tls()
        self._w("* OK [CAPABILITY IMAP4rev1] IMAP finto (DEMO) pronto")
        cas = None
        while True:
            riga = self._leggi()
            if not riga:
                return
            parti = riga.decode().rstrip("\r\n").split(" ", 2)
            tag, cmd, arg = parti[0], parti[1].upper(), (parti[2] if len(parti) > 2 else "")
            if cmd == "CAPABILITY":
                self._w("* CAPABILITY IMAP4rev1 UIDPLUS")
                self._w(f"{tag} OK CAPABILITY completed")
            elif cmd == "LOGIN":
                u, p = re.findall(r'"((?:[^"\\]|\\.)*)"', arg) or arg.split(" ", 1)
                c = caselle.get(u)
                if c is not None and c.password == p:
                    cas = c
                    self._w(f"{tag} OK LOGIN completed")
                else:
                    self._w(f"{tag} NO [AUTHENTICATIONFAILED] Invalid credentials")
            elif cas is None:
                self._w(f"{tag} BAD autenticarsi prima")
            elif cmd in ("SELECT", "EXAMINE"):
                self._w(f"* {len(cas.messaggi)} EXISTS")
                self._w(f"* OK [UIDVALIDITY {cas.uidvalidity}] UIDs valid")
                self._w(f"* OK [UIDNEXT {cas.prossimo_uid}] Predicted next UID")
                self._w(f"{tag} OK [READ-WRITE] SELECT completed")
            elif cmd == "STATUS":
                self._w(f'* STATUS "INBOX" (UIDVALIDITY {cas.uidvalidity} UIDNEXT {cas.prossimo_uid} '
                        f'MESSAGES {len(cas.messaggi)})')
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


class ServerImap:
    def __init__(self, contesto):
        self.caselle: dict[str, CasellaImap] = {}
        self.srv = _ServerTcp(("127.0.0.1", 0), _Imap)
        self.srv.contesto, self.srv.caselle = contesto, self.caselle
        self.porta = self.srv.server_address[1]

    def casella(self, utente, password) -> CasellaImap:
        c = self.caselle[utente] = CasellaImap(utente, password)
        return c

    def avvia(self):
        threading.Thread(target=self.srv.serve_forever, daemon=True, name="imap-demo").start()
        return self

    def ferma(self):
        self.srv.shutdown()
        self.srv.server_close()


def porta_libera() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]
