# SPDX-License-Identifier: AGPL-3.0-or-later
"""M5: interfaccia web con il client di Django (08 § 8, 12 § 3). Nessun invio reale."""
import io

import pytest
from django.contrib.auth import get_user_model
from django.test import Client
from PIL import Image, ImageDraw

from aco.core import impostazioni
from aco.core.models import Evento, ParametroIstanza, Utente
from aco.pec import minimizza
from aco.pratiche.models import (CasellaPec, DocumentoRichiedente, FirmaAutografa, Interpretazione, MessaggioPec,
                                 Pratica, Richiedente)
from aco.risposte import interpreta
from aco.web.utenti import crea_account
from test_m4 import CSV, DINIEGO, _campagna, _in_attesa, _risposta, base  # noqa: F401 (fixture)

PW = "password-lunga-123"


def _entra(u: Utente, *, amministratore=False) -> Client:
    crea_account(u.email, PW, amministratore=amministratore)
    c = Client()
    assert c.login(username=u.email, password=PW)
    return c


def _png_firma() -> bytes:
    img = Image.new("RGB", (900, 400), "white")
    ImageDraw.Draw(img).line([(100, 300), (300, 100), (500, 300), (800, 120)], fill="black", width=12)
    out = io.BytesIO()
    img.save(out, "PNG")
    return out.getvalue()


# ---------------------------------------------------------------- accesso

def test_pagine_private_chiedono_il_login(db):
    from django.contrib.auth import get_user_model
    get_user_model().objects.create_user(username="x@esempio.it", password="passwordlunga1")  # non primo avvio
    for url in ("/", "/io/pratiche/", "/io/campagne/", "/io/revisioni/", "/io/impostazioni/"):
        r = Client().get(url)
        assert r.status_code == 302 and r["Location"].startswith("/accesso/"), url
    assert Client().get("/accesso/").status_code == 200


def test_login_semplice(base):
    crea_account(base.u.email, PW)
    c = Client()
    r = c.post("/accesso/", {"username": base.u.email, "password": "sbagliata"})
    assert r.status_code == 200 and "_auth_user_id" not in c.session
    r = c.post("/accesso/", {"username": base.u.email, "password": PW})
    assert r.status_code == 302 and c.get("/").status_code == 200
    assert c.post("/uscita/").status_code == 302 and c.get("/").status_code == 302


def test_pagina_di_accesso_della_piattaforma_pubblica(db, settings, monkeypatch):
    """Piattaforma pubblica (09 OPS-R41): in modalità server niente «crea l'account» ma «Iscriviti» disattivato;
    nell'istanza demo le credenziali dimostrative in evidenza."""
    from django.contrib.auth import get_user_model
    get_user_model().objects.create_user(username="x@esempio.it", password="passwordlunga1")
    t = Client().get("/accesso/").content.decode()
    assert "Crea l'account" in t and "Iscriviti" not in t and "demo@demo.invalid" not in t
    monkeypatch.setattr(settings.CONF, "modalita", "server")
    monkeypatch.setattr(settings.CONF, "demo", True)
    t = Client().get("/accesso/").content.decode()
    assert "Crea l'account" not in t
    assert 'disabled aria-describedby="iscrizioni">Iscriviti</button>' in t
    assert "demo@demo.invalid" in t and "demo-accesso-civico" in t


def test_entra_nella_demo_senza_credenziali(db, settings, monkeypatch):
    """16 DEMO-R13 (#27): un clic entra come utente demo; solo in demo, solo POST, mai un amministratore."""
    from django.contrib.auth import get_user_model
    U = get_user_model()
    U.objects.create_user(username="demo@demo.invalid", password="demo-accesso-civico")
    U.objects.create_superuser(username="admin@demo.invalid", password="admin-accesso-civico")
    assert Client().post("/accesso/demo/").status_code == 404  # non demo
    assert "Entra nella demo" not in Client().get("/accesso/").content.decode()
    monkeypatch.setattr(settings.CONF, "demo", True)
    assert "Entra nella demo" in Client().get("/accesso/").content.decode()
    c = Client()
    assert c.get("/accesso/demo/").status_code == 405
    r = c.post("/accesso/demo/")
    assert r.status_code == 302 and r["Location"] == "/"
    assert U.objects.get(id=c.session["_auth_user_id"]).username == "demo@demo.invalid"
    assert c.get("/").status_code == 200
    U.objects.filter(username="demo@demo.invalid").update(is_superuser=True)  # mai entrare come amministratore
    assert Client().post("/accesso/demo/").status_code == 404
    c = Client(enforce_csrf_checks=True)
    assert c.post("/accesso/demo/").status_code == 403  # CSRF obbligatorio


# ---------------------------------------------------------------- procedura guidata

def test_procedura_guidata_completa(db, settings):
    c = Client()
    assert c.get("/benvenuto/").status_code == 200
    r = c.post("/benvenuto/", {"email": "Mario@Esempio.it", "nome": "Mario", "password": PW})
    assert r.status_code == 302 and r["Location"] == "/benvenuto/anagrafica/"
    u = Utente.objects.get(email="mario@esempio.it")
    assert get_user_model().objects.get(username="mario@esempio.it").is_superuser
    # dopo il primo account la pagina di benvenuto non crea altri account
    assert Client().get("/benvenuto/").status_code == 302

    r = c.post("/benvenuto/anagrafica/", {"denominazione": "Mario Rossi", "codice_fiscale": "xx"})
    assert "codice fiscale non valido" in r.content.decode()
    r = c.post("/benvenuto/anagrafica/", {"denominazione": "Mario Rossi", "codice_fiscale": "rssmra80a01h501u",
                                          "residenza": "Via Esempio 1, Roma", "luogo": "Roma"})
    assert r["Location"] == "/benvenuto/organizzazione/"
    rich = Richiedente.objects.get(utente=u)
    assert rich.codice_fiscale == "RSSMRA80A01H501U" and rich.dati_personali["luogo"] == "Roma"

    r = c.post("/benvenuto/organizzazione/", {"denominazione": "Associazione Trasparenza",
                                              "codice_fiscale": "12345678901", "sede": "Roma",
                                              "rapporto": "legale_rappresentante"})
    assert r["Location"] == "/benvenuto/casella/"
    assert rich.rappresenta.get().persona_giuridica.denominazione == "Associazione Trasparenza"

    r = c.post("/benvenuto/casella/", {"indirizzo": "mario@pec.esempio.it", "utente": "mario@pec.esempio.it",
                                       "password": "x", "smtp_host": "smtp.esempio.it", "smtp_porta": 465,
                                       "smtp_tls": "ssl", "imap_host": "imap.esempio.it", "imap_porta": 993,
                                       "imap_tls": "ssl", "max_per_giorno": 100})
    assert r["Location"] == "/benvenuto/documenti/"
    assert CasellaPec.objects.get().richiedente == rich

    doc = io.BytesIO(b"%PDF-1.4 documento finto")
    doc.name = "ci.pdf"
    r = c.post("/benvenuto/documenti/", {"tipo": "carta_identita", "scade_il": "2031-01-01", "file": doc})
    assert r["Location"] == "/benvenuto/firma/"
    assert DocumentoRichiedente.objects.get(richiedente=rich).blob.privato

    # firma generata: anteprima animata con avvertenza, PNG servito solo in sessione, poi conferma
    r = c.post("/benvenuto/firma/", {"azione": "genera", "origine": "generata", "font": "allura", "colore": "blu"})
    html = r.content.decode()
    assert "firma-animata" in html and "prodotta dal computer" in html and "seme=" in html
    seme = html.split("seme=")[1].split('"')[0]
    png = c.get(f"/benvenuto/firma/anteprima.png?origine=generata&font=allura&colore=blu&seme={seme}")
    assert png.status_code == 200 and png["Content-Type"] == "image/png" and png["Cache-Control"] == "no-store"
    assert Client().get("/benvenuto/firma/anteprima.png").status_code == 302
    r = c.post("/benvenuto/firma/", {"azione": "conferma", "origine": "generata", "font": "allura",
                                     "colore": "blu", "seme": seme})
    assert r["Location"] == "/benvenuto/limiti/"
    f = FirmaAutografa.objects.get(richiedente=rich)
    assert f.origine == "generata" and f.seme == int(seme)

    # parametro con spiegazione; non si scende sotto 7
    r = c.get("/benvenuto/limiti/")
    assert "per non dare noia all&#x27;ente" in r.content.decode()
    assert c.post("/benvenuto/limiti/", {"giorni_fra_richieste_per_ente": 3}).status_code == 200
    r = c.post("/benvenuto/limiti/", {"giorni_fra_richieste_per_ente": 10})
    assert r["Location"] == "/benvenuto/fine/"
    assert ParametroIstanza.objects.get(nome="giorni_fra_richieste_per_ente").valore == 10
    assert Evento.objects.filter(tipo="impostazione.cambiata").exists()
    assert c.get("/benvenuto/fine/").status_code == 200
    assert "Continua la procedura" not in c.get("/").content.decode()


def test_firma_da_foto(base):
    c = _entra(base.u)
    foto = io.BytesIO(_png_firma())
    foto.name = "firma.png"
    r = c.post("/benvenuto/firma/", {"azione": "carica_foto", "origine": "foto", "colore": "nero", "foto": foto})
    assert r.status_code == 200 and "firma-animata" in r.content.decode()
    assert c.get("/benvenuto/firma/anteprima.png?origine=foto&colore=nero").status_code == 200
    r = c.post("/benvenuto/firma/", {"azione": "conferma", "origine": "foto", "colore": "nero"})
    assert r.status_code == 302
    assert FirmaAutografa.objects.get(richiedente=base.r, revocata_il=None).origine == "foto"


def test_prova_casella_dalla_procedura(gestore):
    c = _entra(gestore.utente)
    cas = gestore.casella
    r = c.post("/io/impostazioni/", {"prova": cas.id})
    assert r.status_code == 302
    assert Evento.objects.filter(tipo="pec.prova_casella", dati__ok=True).exists()
    assert gestore.password not in c.get("/io/impostazioni/").content.decode()


# ---------------------------------------------------------------- pratiche

def test_pratica_crea_anteprima_e_invia_con_conferma(base):
    c = _entra(base.u)
    r = c.post("/io/pratiche/nuova/", {"ente": "c_000", "tipo": "generalizzato", "documenti": "Contratti cloud 2025"})
    assert r.status_code == 302
    p = Pratica.objects.get()
    assert c.get("/io/pratiche/").status_code == 200
    r = c.get(f"/io/pratiche/{p.codice}/")
    assert r.status_code == 200 and "pratica.creata" in r.content.decode()
    c.post(f"/io/pratiche/{p.codice}/anteprima/")
    p.refresh_from_db()
    assert p.pdf_blob_id
    pdf = c.get(f"/io/pratiche/{p.codice}/pdf/")
    assert pdf["Content-Type"] == "application/pdf" and pdf.content.startswith(b"%PDF")
    # senza la conferma non parte nulla
    c.post(f"/io/pratiche/{p.codice}/invia/", {"sha256": p.pdf_blob_id})
    p.refresh_from_db()
    assert p.stato == "bozza" and not MessaggioPec.objects.exists()
    # sha256 diverso dall'anteprima: rifiutato
    c.post(f"/io/pratiche/{p.codice}/invia/", {"sha256": "0" * 64, "conferma": "si"})
    p.refresh_from_db()
    assert p.stato == "bozza"
    c.post(f"/io/pratiche/{p.codice}/invia/", {"sha256": p.pdf_blob_id, "conferma": "si"})
    p.refresh_from_db()
    assert p.stato == "in_coda" and MessaggioPec.objects.get().stato_pec == "in_coda"


def test_pratica_di_altri_404(base):
    p = _in_attesa(base)
    altro = Utente.objects.create(email="altro@esempio.it", nome_visibile="X", creato_il=p.creata_il)
    c = _entra(altro)
    assert c.get(f"/io/pratiche/{p.codice}/").status_code == 404
    assert c.get(f"/io/pratiche/{p.codice}/pdf/").status_code == 404


# ---------------------------------------------------------------- campagne

def test_campagna_dalla_creazione_all_avvio(base):
    c = _entra(base.u)
    r = c.post("/io/campagne/nuova/", {"codice": "cloud-web", "titolo": "Contratti cloud", "tipo": "generalizzato",
                                       "casella": base.cas.id})
    assert r.status_code == 302
    url = "/io/campagne/cloud-web/"
    c.post(url + "righe/", {"csv": CSV})
    r = c.get(url)
    assert "ente_sconosciuto" in r.content.decode() or "c_zzz" in r.content.decode()
    c.post(url + "prova/")
    assert c.get(url).context["c"].stato == "prova_a_secco"
    c.post(url + "approva/")  # senza conferma
    assert c.get(url).context["c"].stato == "prova_a_secco"
    c.post(url + "approva/", {"conferma": "si"})
    assert Evento.objects.get(tipo="campagna.approvata").dati["mezzo"] == "web"
    c.post(url + "avvia/")
    r = c.get(url)
    assert r.context["c"].stato == "in_invio" and "Avanzamento" in r.content.decode()
    assert sum(x["n"] for x in r.context["per_stato"]) == 2
    c.post(url + "sospendi/", {"motivo": "prova"})
    assert c.get(url).context["c"].stato == "sospesa"
    c.post(url + "avvia/", {"nota": "ripresa"})
    assert c.get(url).context["c"].stato == "in_invio"
    assert not MessaggioPec.objects.exists()  # nessun invio dalla pagina: solo lo scheduler
    # un altro utente non vede la campagna
    altro = Utente.objects.create(email="altro@esempio.it", nome_visibile="X", creato_il=base.u.creato_il)
    assert _entra(altro).get(url).status_code == 404


def test_riesame_in_blocco_con_conferma(base):
    from aco.pratiche import transizioni as tr

    camp = _campagna(base, codice="silenzi")
    p = _in_attesa(base, campagna=camp)
    tr.transita(p, "riesame_da_decidere", "silenzio", esito_parziale="silenzio")
    c = _entra(base.u)
    assert p.codice in c.get("/io/campagne/silenzi/").content.decode()
    c.post("/io/campagne/silenzi/riesame/", {"pratica": [p.codice]})
    assert not MessaggioPec.objects.filter(tipo="riesame").exists()
    c.post("/io/campagne/silenzi/riesame/", {"pratica": [p.codice], "conferma": "si"})
    assert MessaggioPec.objects.filter(tipo="riesame", pratica=p).exists()


# ---------------------------------------------------------------- coda di revisione

def test_coda_di_revisione_conferma_e_correzione(base):
    c = _entra(base.u)
    p = _in_attesa(base)
    m = _risposta(p, DINIEGO)
    interpreta.interpreta(m)  # proposta a parole chiave, in revisione
    r = c.get("/io/revisioni/")
    assert r.status_code == 200 and f"/io/revisioni/{m.id}/" in r.content.decode()
    r = c.get(f"/io/revisioni/{m.id}/")
    assert r.status_code == 200 and "irragionevole" in r.content.decode()
    # correzione senza motivo: rifiutata
    r = c.post(f"/io/revisioni/{m.id}/", {"tipo": "documenti"})
    assert r.status_code == 200 and not Interpretazione.objects.filter(autore__isnull=False).exists()
    r = c.post(f"/io/revisioni/{m.id}/", {"tipo": "diniego", "sintesi": "diniego per irragionevolezza"})
    assert r.status_code == 302
    i = Interpretazione.objects.get(autore__isnull=False)
    assert i.tipo == "diniego" and i.applicata
    assert f"/io/revisioni/{m.id}/" not in c.get("/io/revisioni/").content.decode()


# ---------------------------------------------------------------- impostazioni

def test_posta_estranea_spenta_di_default_e_accendibile(base):
    assert minimizza.attiva() is False
    utente = _entra(base.u)
    r = utente.post("/io/impostazioni/", {"giorni_fra_richieste_per_ente": 7, "cancella_posta_estranea": "on"})
    assert r.status_code == 404 and minimizza.attiva() is False  # solo l'amministratore
    amm = _entra(base.u, amministratore=True)
    r = amm.get("/io/impostazioni/")
    assert r.status_code == 200 and 'name="cancella_posta_estranea"' in r.content.decode()
    assert "checked" not in r.content.decode().split('name="cancella_posta_estranea"')[1].split(">")[0]
    amm.post("/io/impostazioni/", {"giorni_fra_richieste_per_ente": 14, "cancella_posta_estranea": "on"})
    assert minimizza.attiva() is True and impostazioni.valore("giorni_fra_richieste_per_ente", 7) == 14
    amm.post("/io/impostazioni/", {"giorni_fra_richieste_per_ente": 14})
    assert minimizza.attiva() is False


# ---------------------------------------------------------------- pagine pubbliche

@pytest.fixture
def server(settings, monkeypatch):
    monkeypatch.setattr(settings.CONF, "modalita", "server")


def test_pagine_pubbliche_solo_in_modalita_server(base):
    assert Client().get("/campagne/").status_code == 404
    assert Client().get("/registro/").status_code == 404


def test_pagine_pubbliche(base, server):
    from aco.campagne import servizi as S

    pub = _campagna(base, codice="pubblica-1", pubblica=True)
    S.carica_righe(pub, S.righe_da_csv(CSV))
    S.prova_a_secco(pub)
    S.approva(pub, base.u, mezzo="web")
    S.avvia(pub, attore="utente:1")
    priv = _campagna(base, codice="privata-1")
    pp = _in_attesa(base, campagna=priv, ente=base.enti[3])
    c = Client()
    r = c.get("/campagne/")
    assert r.status_code == 200 and "pubblica-1" in r.content.decode() and "privata-1" not in r.content.decode()
    r = c.get("/campagne/pubblica-1/")
    assert r.status_code == 200
    html = r.content.decode()
    p = pub.pratiche.first()
    assert p.codice in html and "Mario Rossi" not in html and "RSSMRA" not in html
    r = c.get(f"/pratiche/{p.codice}/")
    assert r.status_code == 200 and "Mario Rossi" not in r.content.decode()
    assert c.get("/campagne/privata-1/").status_code == 404  # PUB-R02
    assert c.get(f"/pratiche/{pp.codice}/").status_code == 404
    r = c.get("/registro/")
    assert r.status_code == 200 and "campagna.avviata" in r.content.decode()
    assert "Codice sorgente" in r.content.decode()  # PUB-R10


# ---------------------------------------------------------------- correzioni dalle revisioni di M5

def test_primo_account_solo_in_locale_da_127(db, settings, monkeypatch):
    assert Client(REMOTE_ADDR="10.0.0.5").get("/benvenuto/").status_code == 403
    monkeypatch.setattr(settings.CONF, "modalita", "server")
    r = Client().post("/benvenuto/", {"email": "x@esempio.it", "nome": "X", "password": PW})
    assert r.status_code == 403 and "aco createsuperuser" in r.content.decode()
    assert not get_user_model().objects.exists()


def test_limiti_non_amministratore_sola_lettura_e_completamento_per_utente(base):
    impostazioni.imposta("giorni_fra_richieste_per_ente", 7, attore="test")
    amm = _entra(Utente.objects.create(email="amm@esempio.it", nome_visibile="A", creato_il=base.r.creato_il),
                 amministratore=True)
    amm.post("/benvenuto/anagrafica/", {"denominazione": "Anna Bianchi", "codice_fiscale": "BNCNNA80A41H501S",
                                         "residenza": "Roma"})
    assert amm.post("/benvenuto/limiti/", {"giorni_fra_richieste_per_ente": 10})["Location"] == "/benvenuto/fine/"
    c = _entra(base.u)
    r = c.get("/benvenuto/limiti/")  # il secondo utente non lo trova già fatto e legge la spiegazione
    html = r.content.decode()
    assert "noia" in html and 'name="giorni_fra_richieste_per_ente"' not in html and "10 giorni" in html
    n = Evento.objects.filter(tipo="impostazione.cambiata").count()
    r = c.post("/benvenuto/limiti/", {"giorni_fra_richieste_per_ente": 365})
    assert r["Location"] == "/benvenuto/fine/"
    assert impostazioni.valore("giorni_fra_richieste_per_ente", 7) == 10
    assert Evento.objects.filter(tipo="impostazione.cambiata").count() == n
    assert c.post("/io/impostazioni/", {"giorni_fra_richieste_per_ente": 365}).status_code == 404


def test_posta_estranea_da_config_non_si_salva_nel_db(base, settings, monkeypatch):
    monkeypatch.setattr(settings.CONF, "cancella_posta_estranea", True)
    amm = _entra(base.u, amministratore=True)
    amm.post("/io/impostazioni/", {"giorni_fra_richieste_per_ente": 14, "cancella_posta_estranea": "on"})
    assert impostazioni.valore("giorni_fra_richieste_per_ente", 7) == 14
    assert not ParametroIstanza.objects.filter(nome="cancella_posta_estranea").exists()
    monkeypatch.setattr(settings.CONF, "cancella_posta_estranea", False)
    assert minimizza.attiva() is False


def test_righe_csv_non_utf8_e_modulo_vuoto(base):
    c = _entra(base.u)
    camp = _campagna(base)
    f = io.BytesIO("codice_ipa,oggetto\nc_000,Attività è più\n".encode("cp1252"))
    f.name = "enti.csv"
    r = c.post(f"/io/campagne/{camp.codice}/righe/", {"file": f}, follow=True)
    assert r.status_code == 200 and "UTF-8" in r.content.decode()
    r = c.post(f"/io/campagne/{camp.codice}/righe/", {}, follow=True)
    assert r.status_code == 200 and "nessuna riga" in r.content.decode()
    assert not camp.righe.exists()


def test_organizzazione_rimandata_non_duplica(base):
    c = _entra(base.u)
    dati = {"denominazione": "Ass. T", "codice_fiscale": "12345678901", "sede": "Roma",
            "rapporto": "legale_rappresentante"}
    c.post("/benvenuto/organizzazione/", dati)
    c.post("/benvenuto/organizzazione/", {**dati, "rapporto": "delegato"})
    assert base.r.rappresenta.count() == 1 and base.r.rappresenta.get().rapporto == "delegato"


def test_password_casella_non_torna_al_browser(base):
    base.cas.password = "segretissima-pec"
    base.cas.save()
    c = _entra(base.u)
    assert "segretissima-pec" not in c.get("/benvenuto/casella/").content.decode()
    dati = {"indirizzo": base.cas.indirizzo, "utente": base.cas.utente, "password": "", "smtp_host": "127.0.0.1",
            "smtp_porta": 465, "smtp_tls": "ssl", "imap_host": "127.0.0.1", "imap_porta": 993, "imap_tls": "ssl",
            "max_per_giorno": 100}
    assert c.post("/benvenuto/casella/", dati).status_code == 302
    base.cas.refresh_from_db()
    assert base.cas.password == "segretissima-pec"


def test_amministratore_vede_ma_non_approva_pratiche_altrui(base):
    c = _entra(base.u)
    c.post("/io/pratiche/nuova/", {"ente": "c_000", "tipo": "generalizzato", "documenti": "Contratti"})
    p = Pratica.objects.get()
    c.post(f"/io/pratiche/{p.codice}/anteprima/")
    p.refresh_from_db()
    amm = _entra(Utente.objects.create(email="amm@esempio.it", nome_visibile="A", creato_il=p.creata_il),
                 amministratore=True)
    r = amm.get(f"/io/pratiche/{p.codice}/")
    assert r.status_code == 200 and "Approva e invia" not in r.content.decode()
    assert amm.get(f"/io/pratiche/{p.codice}/pdf/").status_code == 404
    assert amm.post(f"/io/pratiche/{p.codice}/invia/", {"sha256": p.pdf_blob_id, "conferma": "si"}).status_code == 404
    p.refresh_from_db()
    assert p.stato == "bozza"


def test_firma_generata_altra_variante(base):
    c = _entra(base.u)
    semi = set()
    for _ in range(2):  # «Un'altra variante» = nuova generazione senza seme
        html = c.post("/benvenuto/firma/", {"azione": "genera", "origine": "generata", "font": "allura"}
                      ).content.decode()
        assert "firma-animata" in html
        semi.add(html.split("seme=")[1].split('"')[0])
    assert all(s.isdigit() for s in semi)


def test_allowed_hosts_da_configurazione(monkeypatch):
    from aco.core.config import Configurazione
    monkeypatch.setenv("ACO_ALLOWED_HOSTS", "aco.esempio.it, b.esempio.it")
    assert Configurazione().allowed_hosts.replace(" ", "").split(",") == ["aco.esempio.it", "b.esempio.it"]


@pytest.mark.django_db
def test_primo_avvio_porta_alla_procedura_guidata():
    """Su un'istanza appena installata la pagina iniziale porta a /benvenuto/, non al login."""
    from django.test import Client
    r = Client().get("/")
    assert r.status_code == 302 and r["Location"].endswith("/benvenuto/")
