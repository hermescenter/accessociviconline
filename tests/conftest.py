# SPDX-License-Identifier: AGPL-3.0-or-later
"""La cartella dati isolata è impostata da tests/_ambiente.py (plugin -p)."""

import pytest


@pytest.fixture(scope="session")
def _tls(tmp_path_factory):
    from pec_finti import Ca

    ca = Ca()
    srv, cli = ca.contesti_tls(tmp_path_factory.mktemp("tls"))
    return ca, srv, cli


@pytest.fixture
def gestore(_tls, monkeypatch, settings, db, request):
    """Gestore PEC finto (02 PEC-R73): SMTP e IMAP locali con TLS, CA del gestore in ca-pec.pem,
    una casella attiva collegata a entrambi. ``@pytest.mark.tls("starttls")`` per STARTTLS."""
    from pec_finti import Casella, ServerImap, ServerSmtp
    from types import SimpleNamespace

    from aco.core.models import Utente
    from aco.pec import trasporto
    from aco.pratiche.models import CasellaPec, Richiedente
    from pec_finti import ORA_TEST

    ca, srv, cli = _tls
    tls = (request.node.get_closest_marker("tls") or SimpleNamespace(args=("ssl",))).args[0]
    monkeypatch.setattr(trasporto, "contesto_ssl", lambda: cli)
    settings.DATI.mkdir(parents=True, exist_ok=True)
    (settings.DATI / "ca-pec.pem").write_bytes(ca.pem())
    password = "segreto-di-prova-7Qx"
    smtp = ServerSmtp(srv, tls=tls, password=password).avvia()
    imap_cas = Casella("ricerca@pec.esempio.it", password)
    imap = ServerImap(srv, imap_cas, tls=tls).avvia()
    u = Utente.objects.create(email="a@esempio.it", nome_visibile="A", creato_il=ORA_TEST)
    r = Richiedente.objects.create(utente=u, tipo="persona_fisica", denominazione="Mario Rossi",
                                   codice_fiscale="RSSMRA80A01H501U", creato_il=ORA_TEST)
    casella = CasellaPec.objects.create(
        richiedente=r, indirizzo="ricerca@pec.esempio.it", smtp_host="127.0.0.1", smtp_porta=smtp.porta,
        smtp_tls=tls, imap_host="127.0.0.1", imap_porta=imap.porta, imap_tls=tls,
        utente="ricerca@pec.esempio.it", password=password)
    firmatario = ca.emetti("Gestore PEC finto")
    yield SimpleNamespace(ca=ca, smtp=smtp, imap=imap, cas_imap=imap_cas, casella=casella, richiedente=r,
                          utente=u, password=password, firmatario=firmatario)
    smtp.ferma()
    imap.ferma()
    (settings.DATI / "ca-pec.pem").unlink(missing_ok=True)
