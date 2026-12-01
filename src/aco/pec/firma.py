# SPDX-License-Identifier: AGPL-3.0-or-later
"""Verifica della firma S/MIME del gestore (02 § 8) con asn1crypto + cryptography (11 § 2).

È verifica di firme, non cifratura (decisione J). Nessun binario di sistema (11 DEP-R50):
la PEC-R40 con ``openssl cms`` resta solo come controllo incrociato nei test.

Esiti (01 ``firma_gestore``):
- ``valida``: firma corretta e certificato del firmatario emesso da una CA del fascio;
- ``non_verificata``: firma corretta ma certificato fuori dal fascio (02 ``catena_non_valida``,
  PEC-R41 punto 2: revisione umana, nessun rifiuto) o errore di verifica;
- ``non_valida``: digest o firma sbagliati (messaggio alterato);
- ``assente``: messaggio senza firma.
La CRL (PEC-R43) non è verificata in M2.
"""
import hashlib
import logging
from pathlib import Path

from asn1crypto import cms
from cryptography import x509
from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec, padding, rsa

log = logging.getLogger(__name__)

_HASH = {"sha1": hashes.SHA1, "sha256": hashes.SHA256, "sha384": hashes.SHA384, "sha512": hashes.SHA512}


def carica_ancore(percorso: Path | None) -> list[x509.Certificate]:
    """Fascio PEM delle CA dei gestori (PEC-R41): file ``ca-pec.pem`` nella cartella dati."""
    if percorso is None or not Path(percorso).exists():
        return []
    return x509.load_pem_x509_certificates(Path(percorso).read_bytes())


def _emesso_da(cert: x509.Certificate, ancore: list[x509.Certificate]) -> bool:
    for ca in ancore:
        if cert == ca:
            return True
        try:
            cert.verify_directly_issued_by(ca)
            return True
        except (ValueError, TypeError, InvalidSignature):
            continue
    return False


def verifica(contenuto: bytes | None, firma: bytes | None, ancore: list[x509.Certificate]) -> dict:
    """Restituisce {esito, cert_sha256, soggetto, emittente}."""
    if not contenuto or not firma:
        return {"esito": "assente"}
    try:
        sd = cms.ContentInfo.load(firma)["content"]
        signer = sd["signer_infos"][0]
        sid = signer["sid"].chosen
        cert_der = None
        for c in sd["certificates"]:
            c = c.chosen
            if (c.serial_number == sid["serial_number"].native and c.issuer == sid["issuer"]):
                cert_der = c.dump()
        if cert_der is None:
            return {"esito": "non_verificata", "motivo": "certificato_mancante"}
        cert = x509.load_der_x509_certificate(cert_der)
        info = {"cert_sha256": hashlib.sha256(cert_der).hexdigest(),
                "soggetto": cert.subject.rfc4514_string(), "emittente": cert.issuer.rfc4514_string()}
        alg = signer["digest_algorithm"]["algorithm"].native
        h = _HASH[alg]
        attrs = signer["signed_attrs"]
        if attrs:
            digest = next((a["values"][0].native for a in attrs if a["type"].native == "message_digest"), None)
            if digest != hashlib.new(alg, contenuto).digest():
                return {"esito": "non_valida", "motivo": "digest", **info}
            dati = attrs.dump()
            dati = b"\x31" + dati[1:]  # [0] IMPLICIT -> SET OF (RFC 5652 § 5.4)
        else:
            dati = contenuto
        chiave = cert.public_key()
        sig = signer["signature"].native
        if isinstance(chiave, rsa.RSAPublicKey):
            chiave.verify(sig, dati, padding.PKCS1v15(), h())
        elif isinstance(chiave, ec.EllipticCurvePublicKey):
            chiave.verify(sig, dati, ec.ECDSA(h()))
        else:
            return {"esito": "non_verificata", "motivo": "algoritmo", **info}
    except InvalidSignature:
        return {"esito": "non_valida", "motivo": "firma", **(locals().get("info") or {})}
    except Exception as e:  # noqa: BLE001 - qualunque struttura illeggibile = errore di verifica
        log.warning("verifica S/MIME non riuscita: %s", e)
        return {"esito": "non_verificata", "motivo": f"errore_verifica: {type(e).__name__}"}
    if not _emesso_da(cert, ancore):
        return {"esito": "non_verificata", "motivo": "catena_non_valida", **info}
    return {"esito": "valida", **info}
