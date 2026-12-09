# SPDX-License-Identifier: AGPL-3.0-or-later
"""Trasporto PEC (02 PEC-R01, § 5.2, § 6): SMTP con smtplib, IMAP con imap-tools.

La casella si configura come un normale programma di posta (decisione H): host, porta,
``ssl`` (TLS implicito) o ``starttls``. Nessuna logica per fornitore (PEC-R04).
"""
import imaplib
import smtplib
import socket
import ssl
from dataclasses import dataclass

from imap_tools import MailBox, MailBoxStartTls
from imap_tools.errors import MailboxLoginError

TIMEOUT = 60  # PEC-R17
MAX_PER_CONNESSIONE = 20

# PEC-R18b: parole che rendono un 4xx/5xx un «limite del fornitore» [proposta, ticket #6]
PAROLE_LIMITE = ("rate", "limit", "too many", "quota", "exceeded", "try again later", "superat", "troppi")
_ESTESI_LIMITE = ("4.7.0", "4.7.1", "4.5.3", "5.7.1", "5.5.3")


def contesto_ssl() -> ssl.SSLContext:
    """Contesto TLS con verifica del certificato; i test lo sostituiscono con la loro CA."""
    return ssl.create_default_context()


LOCALI = ("127.0.0.1", "::1", "localhost")


def controlla_demo(host: str) -> None:
    """16 DEMO-R09: un'istanza demo non si collega mai a un server PEC vero (solo ai server finti locali)."""
    from django.conf import settings

    if getattr(settings.CONF, "demo", False) and host not in LOCALI:
        raise OSError(f"istanza demo: connessione PEC verso {host} non ammessa (DEMO-R09)")


class ErroreCredenziali(Exception):
    """Login rifiutato (535, 5.7.8, LOGIN IMAP): casella sospesa (PEC-R24b)."""


@dataclass
class EsitoSmtp:
    """Classificazione di una risposta SMTP (02 § 5.2-5.3)."""
    tipo: str  # ok | limite | temporaneo | definitivo | rete | credenziali
    codice: int | None
    testo: str

    @property
    def descrizione(self) -> str:
        return (f"{self.codice} {self.testo}" if self.codice else self.testo)[:500]


def classifica(codice: int | None, testo: str) -> EsitoSmtp:
    t = (testo or "").lower()
    if codice is None:
        return EsitoSmtp("rete", None, testo)  # mai un limite senza codice (PEC-R18b)
    if codice < 400:
        return EsitoSmtp("ok", codice, testo)
    if codice == 535 or "5.7.8" in t:
        return EsitoSmtp("credenziali", codice, testo)
    parola = any(p in t for p in PAROLE_LIMITE)
    if parola and (codice in (421, 450, 451, 452) or any(e in t for e in _ESTESI_LIMITE)):
        return EsitoSmtp("limite", codice, testo)
    return EsitoSmtp("temporaneo" if codice < 500 else "definitivo", codice, testo)


def _testo(x) -> str:
    return x.decode("utf-8", "replace") if isinstance(x, bytes) else str(x)


class ConnessioneSmtp:
    """Una connessione per lotto (PEC-R17)."""

    def __init__(self, casella):
        self.casella = casella
        self.smtp = None

    def apri(self) -> None:
        c = self.casella
        controlla_demo(c.smtp_host)
        try:
            if c.smtp_tls == "ssl":
                self.smtp = smtplib.SMTP_SSL(c.smtp_host, c.smtp_porta, timeout=TIMEOUT, context=contesto_ssl())
            else:
                self.smtp = smtplib.SMTP(c.smtp_host, c.smtp_porta, timeout=TIMEOUT)
                self.smtp.starttls(context=contesto_ssl())
            self.smtp.login(c.smtp_utente or c.utente, c.password)
        except smtplib.SMTPAuthenticationError as e:
            self.chiudi()
            raise ErroreCredenziali(f"{e.smtp_code} {_testo(e.smtp_error)}") from e

    def invia(self, mittente: str, destinatario: str, dati: bytes) -> EsitoSmtp:
        """sendmail con i bytes salvati (PEC-R16/R17), mai send_message."""
        try:
            rifiutati = self.smtp.sendmail(mittente, [destinatario], dati)
        except smtplib.SMTPRecipientsRefused as e:
            codice, testo = next(iter(e.recipients.values()))
            return classifica(codice, _testo(testo))
        except smtplib.SMTPServerDisconnected as e:
            return classifica(None, f"connessione chiusa: {e}")
        except smtplib.SMTPResponseException as e:
            return classifica(e.smtp_code, _testo(e.smtp_error))
        except (OSError, smtplib.SMTPException) as e:
            return classifica(None, f"{type(e).__name__}: {e}")
        if rifiutati:
            codice, testo = next(iter(rifiutati.values()))
            return classifica(codice, _testo(testo))
        return EsitoSmtp("ok", 250, "OK")

    def chiudi(self) -> None:
        if self.smtp is not None:
            try:
                self.smtp.quit()
            except (OSError, smtplib.SMTPException):
                self.smtp.close()
            self.smtp = None


def apri_imap(casella):
    """MailBox di imap-tools già autenticata; ErroreCredenziali se il login è rifiutato."""
    c = casella
    controlla_demo(c.imap_host)
    if c.imap_tls == "ssl":
        mb = MailBox(c.imap_host, c.imap_porta, timeout=TIMEOUT, ssl_context=contesto_ssl())
    else:
        mb = MailBoxStartTls(c.imap_host, c.imap_porta, timeout=TIMEOUT, ssl_context=contesto_ssl())
    cartella = (c.cartelle or {}).get("in", "INBOX")
    try:
        mb.login(c.imap_utente or c.utente, c.password, initial_folder=cartella)
    except MailboxLoginError as e:
        try:
            mb.logout()
        except Exception:  # noqa: BLE001
            pass
        raise ErroreCredenziali(str(e)) from e
    return mb


def scarica(mb, uid: int) -> bytes | None:
    """UID FETCH BODY.PEEK[] (PEC-R22): bytes esatti, \\Seen invariato.

    imap-tools ricostruisce l'oggetto email (non i bytes originali): per lo sha256 serve
    la risposta grezza del client imaplib sottostante.
    """
    tipo, dati = mb.client.uid("FETCH", str(uid), "(BODY.PEEK[])")
    if tipo != "OK":
        raise imaplib.IMAP4.error(f"FETCH {uid}: {tipo}")
    for x in dati:
        if isinstance(x, tuple) and len(x) == 2:
            return x[1]
    return None


ERRORI_RETE = (OSError, socket.timeout, imaplib.IMAP4.error, smtplib.SMTPException)
