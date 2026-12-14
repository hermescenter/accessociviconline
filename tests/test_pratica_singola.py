# SPDX-License-Identifier: AGPL-3.0-or-later
"""M3: pratica singola end-to-end con il gestore PEC finto (nessun invio reale).

bozza -> anteprima (PDF con firma e documento) -> approvazione sullo sha256 -> coda -> SMTP ->
ricevute -> S1 e sollecito -> sollecito al giorno 25 -> silenzio a S1 -> riesame in blocco ->
consegna del riesame (S2) -> silenzio del RPCT -> escalation. Più via_non_valida (FIR-R17),
accesso semplice con potere sostitutivo, posta estranea (PEC-R23b) e rigioca (01 CA-06).
"""
import io
from pathlib import Path
from datetime import date, datetime, timedelta, timezone
from email import message_from_bytes, policy

import pytest
from PIL import Image, ImageDraw
from pypdf import PdfReader

from aco import firme
from aco.core import archivio
from aco.core.models import Blob, Evento
from aco.core.rigioca import rigioca
from aco.enti.models import Ente
from aco.pec import invio, minimizza, ricezione
from aco.pratiche import pdf as pdf_mod
from aco.pratiche import seguiti, termini
from aco.pratiche.models import DocumentoRichiedente, EnteRecapito, MessaggioPec, Scadenza, SlotInvio
from aco.pratiche.servizi import crea_pratica
from pec_finti import ORA_TEST, busta_trasporto, ricevuta

GIORNO = timedelta(days=1)


def _ore(d: date, h=10) -> datetime:
    return datetime(d.year, d.month, d.day, h - 1, 0, tzinfo=timezone.utc)  # ora di Roma in inverno


def _documento(r, scade=date(2030, 1, 1)):
    img = Image.new("RGB", (900, 600), "white")
    ImageDraw.Draw(img).rectangle((40, 40, 860, 560), outline="black", width=6)
    out = io.BytesIO()
    img.save(out, format="PNG")
    b = archivio.salva(out.getvalue(), tipo_mime="image/png", privato=True, contiene_dati_personali=True)
    return DocumentoRichiedente.objects.create(richiedente=r, tipo="carta_identita", blob=b, scade_il=scade,
                                               caricato_il=ORA_TEST)


@pytest.fixture
def pronto(gestore):
    g = gestore
    g.richiedente.dati_personali = {"luogo_nascita": "Roma", "data_nascita": "01/01/1980",
                                    "residenza": "Via Esempio 1, Roma", "luogo": "Roma"}
    g.richiedente.save()
    ris, seme = firme.genera(g.richiedente.denominazione, seme=11)
    g.firma = firme.conferma(g.richiedente, ris, origine="generata", font="mrs-saint-delafield", seme=seme)
    g.documento = _documento(g.richiedente)
    g.ente = Ente.objects.create(codice_ipa="c_h501", denominazione="Comune di Esempio",
                                 pec_istituzionale="protocollo@pec.comune.esempio.it")
    return g


def _nuova(g, tipo="generalizzato", ente=None):
    ente = ente or g.ente
    tv = pdf_mod.template_versione(seguiti.TIPO_TEMPLATE[tipo])
    return crea_pratica(ente=ente, richiedente=g.richiedente, casella=g.casella, template_versione=tv,
                        tipo_accesso=tipo, oggetto="Richiesta di accesso civico",
                        variabili={"documenti": ["Contratti di servizi cloud 2025 (CIG 1234567890)"],
                                   "periodo": "2025", "finalita": "ricerca sulla spesa ICT"},
                        pec_destinatario=ente.pec_istituzionale, motivo_instradamento="pec IndicePA",
                        creata_il=ORA_TEST)


def _ric(g, m, tipo, data):
    return ricevuta(tipo, msgid=m.message_id, mittente=m.da, destinatario=m.a, oggetto=m.oggetto,
                    firmatario=g.firmatario, consegna=m.a, data=data)


def _testo_pdf(dati: bytes) -> str:
    return " ".join(" ".join(p.extract_text() for p in PdfReader(io.BytesIO(dati)).pages).split())


def _pdf_inviato(g, i=-1) -> bytes:
    msg = message_from_bytes(g.smtp.ricevuti[i]["dati"] if isinstance(g.smtp.ricevuti[i], dict)
                             else g.smtp.ricevuti[i][2], policy=policy.default)
    return next(p for p in msg.iter_attachments() if p.get_content_type() == "application/pdf").get_content()


def test_ciclo_completo_fino_al_silenzio_del_rpct(pronto):
    g = pronto
    p = _nuova(g)
    # anteprima: PDF unico con testo, firma (evento privato) e documento d'identità (art. 65 CAD)
    ant = seguiti.anteprima(p, oggi=date(2027, 3, 1))
    dati = archivio.leggi(ant.blob.sha256)
    testo = _testo_pdf(dati)
    assert p.codice in testo and "CHIEDE" in testo and "Comune di Esempio" in testo
    assert "Contratti di servizi cloud 2025" in testo and "30 giorni" in testo and "riesame" in testo
    # v6 (14/12/2026): il paragrafo «Richiesta determinata e non onerosa» porta la richiesta a due pagine
    assert "documento d'identità del richiedente (pagina 3)" in testo
    assert ant.pagine == 3 and ant.firma_sha256 == g.firma.sha256_png
    assert ant.sha256_testo in testo.replace(" ", "")
    assert Blob.objects.get(sha256=ant.blob.sha256).privato
    ev = Evento.objects.get(tipo="firma.apposta", pratica_id=p.id)
    assert ev.dati["sha256_pdf"] == ant.blob.sha256 and not ev.pubblico
    # approvazione solo sullo sha256 mostrato (PDF-R02)
    with pytest.raises(seguiti.NonAmmesso):
        seguiti.approva(p, "0" * 64, attore="utente:1")
    seguiti.approva(p, ant.blob.sha256, attore="utente:1")
    m = seguiti.accoda(p, ora=ORA_TEST)
    p.refresh_from_db()
    assert p.stato == "in_coda" and m.tipo == "richiesta"
    invio.invia_casella(g.casella, ora=ORA_TEST)
    assert _pdf_inviato(g) == dati  # lo stesso file dell'anteprima (CA 3 di 10)
    # consegna: G0 e scadenze (WF-R04)
    ricezione.elabora(g.casella, _ric(g, m, "accettazione", datetime(2027, 3, 2, 10, 30)))
    ricezione.elabora(g.casella, _ric(g, m, "avvenuta-consegna", datetime(2027, 3, 2, 10, 31)))
    p.refresh_from_db()
    assert p.stato == "in_attesa_risposta"
    s = {x["tipo"]: x["scade_il"] for x in termini.riepilogo(p)}
    assert s == {"risposta_ente": "2027-04-01", "sollecito": "2027-03-26"}  # 27/3 è sabato: anticipato
    # giorno 25: sollecito automatico, con firma, senza slot (WF-R30)
    assert termini.controlla(_ore(date(2027, 3, 25))) == {"solleciti": 0, "s1": 0, "s2": 0, "s_ps": 0,
                                                         "errori": 0, "difensore": 0, "ferme": 0}
    assert termini.controlla(_ore(date(2027, 3, 26)))["solleciti"] == 1
    assert termini.controlla(_ore(date(2027, 3, 26)))["solleciti"] == 0  # idempotente
    sol = MessaggioPec.objects.get(pratica=p, tipo="sollecito")
    invio.invia_casella(g.casella, ora=_ore(date(2027, 3, 26)))
    p.refresh_from_db()
    assert p.stato == "sollecitata" and SlotInvio.objects.filter(pratica=p).count() == 1
    assert "2027" in _testo_pdf(_pdf_inviato(g)) and "01/04/2027" in _testo_pdf(_pdf_inviato(g))
    assert sol.a == p.pec_destinatario
    # S1 superata: riesame da decidere per silenzio, promemoria TAR (CA-05: una volta sola)
    for _ in range(2):
        termini.controlla(_ore(date(2027, 4, 2)))
    p.refresh_from_db()
    assert (p.stato, p.esito_parziale) == ("riesame_da_decidere", "silenzio")
    assert Evento.objects.filter(pratica_id=p.id, tipo="scadenza.superata").count() == 1
    assert Scadenza.objects.get(pratica=p, tipo="ricorso_tar", stato="aperta").scade_il == date(2027, 5, 1)
    # riesame in blocco per i silenzi (D-05), verso il RPCT mappato
    EnteRecapito.objects.create(ente=g.ente, ruolo="rpct", pec="rpct@pec.comune.esempio.it",
                                osservato_il=ORA_TEST)
    esito = seguiti.riesame_in_blocco([p], attore="utente:1", ora=_ore(date(2027, 4, 2)))
    assert esito == {"accodati": [p.codice], "esclusi": {}}
    rie = MessaggioPec.objects.get(pratica=p, tipo="riesame")
    assert rie.a == "rpct@pec.comune.esempio.it"
    assert Evento.objects.get(pratica_id=p.id, tipo="pratica.approvazione").dati["blocco"] is True
    invio.invia_casella(g.casella, ora=_ore(date(2027, 4, 2)))
    testo_r = _testo_pdf(_pdf_inviato(g))
    assert "riesame" in testo_r and "non è pervenuto alcun provvedimento" in testo_r
    ricezione.elabora(g.casella, _ric(g, rie, "avvenuta-consegna", datetime(2027, 4, 2, 11, 0)))
    p.refresh_from_db()
    assert p.stato == "riesame_inviato"
    assert Scadenza.objects.get(pratica=p, tipo="riesame_rpct").scade_il == date(2027, 4, 22)
    termini.controlla(_ore(date(2027, 4, 23)))
    p.refresh_from_db()
    assert (p.stato, p.esito_parziale) == ("escalation_da_decidere", "silenzio_rpct")
    assert rigioca()["ok"]


def test_via_non_valida_senza_documento(pronto):
    g = pronto
    DocumentoRichiedente.objects.update(scade_il=date(2027, 1, 1))  # scaduto
    p = _nuova(g)
    with pytest.raises(pdf_mod.ViaNonValida, match="documento"):
        seguiti.anteprima(p, oggi=date(2027, 3, 1))
    g.casella.e_domicilio_digitale = True  # domicilio digitale: basta la PEC (lett. c-bis)
    g.casella.save()
    firme.revoca(g.richiedente)
    p.refresh_from_db()
    ant = seguiti.anteprima(p, oggi=date(2027, 3, 1))
    testo = _testo_pdf(archivio.leggi(ant.blob.sha256))
    assert "Firmato elettronicamente da Mario Rossi" in testo and ant.pagine == 2  # FIR-R15 (richiesta v6 su due pagine)


def test_accesso_semplice_potere_sostitutivo(pronto):
    g = pronto
    p = _nuova(g, "semplice")
    ant = seguiti.anteprima(p, oggi=date(2027, 3, 1))
    assert "accesso civico semplice" in _testo_pdf(archivio.leggi(ant.blob.sha256))
    seguiti.approva(p, ant.blob.sha256, attore="utente:1")
    m = seguiti.accoda(p, ora=ORA_TEST)
    invio.invia_casella(g.casella, ora=ORA_TEST)
    ricezione.elabora(g.casella, _ric(g, m, "avvenuta-consegna", datetime(2027, 3, 2, 10, 31)))
    termini.controlla(_ore(date(2027, 4, 2)))
    p.refresh_from_db()
    assert p.stato == "riesame_da_decidere"
    with pytest.raises(seguiti.NonAmmesso, match="potere sostitutivo"):
        seguiti.riesame(p, attore="utente:1")
    ist = seguiti.potere_sostitutivo(p, attore="utente:1", ora=_ore(date(2027, 4, 2)))
    invio.invia_casella(g.casella, ora=_ore(date(2027, 4, 2)))
    ricezione.elabora(g.casella, _ric(g, ist, "avvenuta-consegna", datetime(2027, 4, 2, 11, 0)))
    p.refresh_from_db()
    assert p.stato == "potere_sostitutivo"
    assert Scadenza.objects.get(pratica=p, tipo="potere_sostitutivo").scade_il == date(2027, 4, 17)
    termini.controlla(_ore(date(2027, 4, 19)))
    p.refresh_from_db()
    assert p.stato == "escalation_da_decidere"


def test_sollecito_spento_se_arriva_una_risposta(pronto):
    g = pronto
    p = _nuova(g)
    ant = seguiti.anteprima(p, oggi=date(2027, 3, 1))
    seguiti.approva(p, ant.blob.sha256, attore="utente:1")
    m = seguiti.accoda(p, ora=ORA_TEST)
    invio.invia_casella(g.casella, ora=ORA_TEST)
    ricezione.elabora(g.casella, _ric(g, m, "avvenuta-consegna", datetime(2027, 3, 2, 10, 31)))
    risposta = busta_trasporto(da=p.pec_destinatario, a=g.casella.indirizzo, oggetto=f"Re: {m.oggetto}",
                               testo="Si trasmettono i documenti.", in_reply_to=m.message_id,
                               firmatario=g.firmatario)
    ricezione.elabora(g.casella, risposta)
    p.refresh_from_db()
    assert p.stato == "da_classificare"
    assert termini.controlla(_ore(date(2027, 3, 26)))["solleciti"] == 0
    assert termini.controlla(_ore(date(2027, 4, 2)))["s1"] == 0  # S1 sospesa finché si classifica
    assert not MessaggioPec.objects.filter(pratica=p, tipo="sollecito").exists()


def _estraneo(g, ora):
    b = busta_trasporto(da="newsletter@pec.fornitore.example", a=g.casella.indirizzo, oggetto="Offerta",
                        testo="Posta che non riguarda le pratiche.", firmatario=g.firmatario)
    ricezione.elabora(g.casella, b, ora=ora)
    return MessaggioPec.objects.get(direzione="entrata", pratica__isnull=True, oggetto="Offerta")


def test_posta_estranea_impostazione_spenta_di_default(gestore, settings):
    g = gestore
    assert settings.CONF.cancella_posta_estranea is False
    m = _estraneo(g, ORA_TEST)
    assert minimizza.esegui(ORA_TEST + 2 * GIORNO) == {"attiva": False, "cancellati": 0}
    assert archivio.percorso(m.eml_blob_id).exists()


def test_posta_estranea_cancellata_dopo_24h_se_attiva(gestore, settings, monkeypatch,
                                                     django_capture_on_commit_callbacks):
    g = gestore
    monkeypatch.setattr(settings.CONF, "cancella_posta_estranea", True)
    m = _estraneo(g, ORA_TEST)
    assert minimizza.esegui(ORA_TEST + timedelta(hours=23))["cancellati"] == 0
    with django_capture_on_commit_callbacks(execute=True):
        assert minimizza.esegui(ORA_TEST + timedelta(hours=25))["cancellati"] >= 1
    m.refresh_from_db()
    # restano mittente, data e sha256; il file no
    assert m.da == "newsletter@pec.fornitore.example" and m.ricevuto_il == ORA_TEST and len(m.eml_blob_id) == 64
    assert not archivio.percorso(m.eml_blob_id).exists()
    assert Blob.objects.get(sha256=m.eml_blob_id).cancellato_il is not None
    assert archivio.verifica()["errori"] == 0
    assert minimizza.esegui(ORA_TEST + timedelta(hours=26))["cancellati"] == 0  # idempotente
    assert not minimizza.estranei(ORA_TEST + timedelta(hours=26)).exists()


def test_posta_estranea_con_file_condiviso_non_torna_ogni_ora(gestore, settings, monkeypatch):
    g = gestore
    monkeypatch.setattr(settings.CONF, "cancella_posta_estranea", True)
    m = _estraneo(g, ORA_TEST)
    altro = MessaggioPec.objects.get(id=m.id)
    altro.pk, altro.imap_uid, altro.message_id = None, (m.imap_uid or 0) + 1000, f"copia-{m.message_id}"
    altro.chiave_entrata = f"copia-{m.chiave_entrata}"
    altro.ricevuto_il, altro.postacert_blob_id = ORA_TEST + timedelta(days=5), None
    altro.save()  # stesso .eml (es. lo stesso messaggio in due cartelle): non si cancella
    ora = ORA_TEST + timedelta(hours=25)
    assert minimizza.esegui(ora)["cancellati"] == (1 if m.postacert_blob_id else 0)
    assert archivio.percorso(m.eml_blob_id).exists()
    assert not minimizza.estranei(ora).filter(id=m.id).exists()


@pytest.mark.django_db
def test_ca06_rigioca_mille_pratiche(pronto):
    g = pronto
    from aco.pratiche import transizioni as tr

    for i in range(1000):
        p = _nuova(g)
        if i % 3:
            tr.transita(p, "approvata", "test")
        if i % 3 == 2:
            tr.transita(p, "in_coda", "test")
    esito = rigioca()
    assert esito["ok"] and esito["pratiche"] == 1000


def test_cli_crea_anteprima_approva_mostra(pronto, capsys):
    import json

    from aco.cli.principale import main
    from aco.pratiche.models import Pratica

    g = pronto
    assert main(["firma", "genera", g.richiedente.codice_fiscale, "--seme", "5"]) == 0
    out = capsys.readouterr().out
    assert "non è una firma autografa in senso stretto" in out and "--conferma" in out  # FIR-R27
    assert main(["pratica", "crea", "--casella", g.casella.indirizzo, "--ente", "c_h501",
                 "--documento", "Contratti cloud 2025", "--periodo", "2025"]) == 0
    codice = capsys.readouterr().out.strip()
    assert main(["pratica", "anteprima", codice]) == 0
    ant = json.loads(capsys.readouterr().out)
    assert ant["firma"] and ant["pagine"] == 3  # v6: richiesta su due pagine più il documento
    assert main(["pratica", "approva", codice, "--sha256", "f" * 64]) == 1
    capsys.readouterr()
    assert main(["pratica", "approva", codice, "--sha256", ant["sha256"], "--accoda"]) == 0
    assert not Path(ant["pdf"]).exists()  # l'anteprima con il documento d'identità si cancella
    with pytest.raises(SystemExit):
        main(["pratica", "chiudi", codice, "--esito", "acolta"])  # refuso: rifiutato
    assert Pratica.objects.get(codice=codice).stato == "in_coda"
    capsys.readouterr()
    assert main(["pratica", "mostra", codice]) == 0
    assert json.loads(capsys.readouterr().out)["messaggi"][0]["tipo"] == "richiesta"
    assert main(["scadenze"]) == 0
    capsys.readouterr()
    assert main(["eventi", "rigioca"]) == 0
    assert json.loads(capsys.readouterr().out)["ok"] is True


def _consegnata(g, tipo="generalizzato"):
    p = _nuova(g, tipo)
    ant = seguiti.anteprima(p, oggi=date(2027, 3, 1))
    seguiti.approva(p, ant.blob.sha256, attore="utente:1")
    m = seguiti.accoda(p, ora=ORA_TEST)
    invio.invia_casella(g.casella, ora=ORA_TEST)
    ricezione.elabora(g.casella, _ric(g, m, "avvenuta-consegna", datetime(2027, 3, 2, 10, 31)))
    p.refresh_from_db()
    assert p.stato == "in_attesa_risposta"
    return p


def _aperta(p, tipo):
    return Scadenza.objects.get(pratica=p, tipo=tipo, stato="aperta")


def test_sospensione_controinteressati_t13_t14(pronto):
    """WF-R24: T13 sposta S1 (stima 10+5), T14 la ricalcola con la fine vera; il sollecito segue S1."""
    from aco.pratiche import transizioni as tr

    g = pronto
    p = _consegnata(g)
    assert _aperta(p, "risposta_ente").scade_il == date(2027, 4, 1)
    tr.transita(p, "da_classificare", "test")
    tr.transita(p, "sospesa_controinteressati", "classificazione_controinteressati",
                dettagli={"sospensione_inizio": "2027-03-20"})
    s1 = _aperta(p, "risposta_ente")
    assert (s1.scade_il, s1.stima, s1.giorni_sospensione) == (date(2027, 4, 16), True, 15)
    assert _aperta(p, "sollecito").scade_il == date(2027, 4, 9)  # 11/4 domenica: anticipato
    # al giorno 25 originale la pratica è sospesa: niente sollecito, ma non si perde
    assert termini.controlla(_ore(date(2027, 3, 26)))["solleciti"] == 0
    tr.transita(p, "in_attesa_risposta", "ripresa_termine", dettagli={"sospensione_fine": "2027-03-28"})
    s1 = _aperta(p, "risposta_ente")
    assert (s1.scade_il, s1.stima, s1.giorni_sospensione) == (date(2027, 4, 9), False, 8)
    assert _aperta(p, "sollecito").scade_il == date(2027, 4, 2)  # 4/4 domenica: anticipato
    assert termini.controlla(_ore(date(2027, 4, 2)))["solleciti"] == 1
    assert termini.controlla(_ore(date(2027, 4, 9)))["s1"] == 0  # S1 9/4 non ancora superata
    assert termini.controlla(_ore(date(2027, 4, 10)))["s1"] == 1
    assert rigioca()["ok"]


def test_errore_su_una_pratica_non_blocca_le_scadenze(pronto, monkeypatch):
    g = pronto
    p1, p2 = _consegnata(g), _consegnata(g, "semplice")
    vero = seguiti.prepara

    def prepara(p, *a, **k):
        if p.id == p1.id:
            raise pdf_mod.ViaNonValida("documento d'identità scaduto")
        return vero(p, *a, **k)

    monkeypatch.setattr(seguiti, "prepara", prepara)
    conta = termini.controlla(_ore(date(2027, 3, 26)))
    assert (conta["errori"], conta["solleciti"]) == (1, 1)
    termini.controlla(_ore(date(2027, 3, 26)))  # anomalia una sola volta, scadenza ancora aperta
    assert Evento.objects.filter(pratica_id=p1.id, tipo="pec.anomalia",
                                 dati__codice="SOLLECITO-NON-PREPARATO").count() == 1
    assert _aperta(p1, "sollecito") and not MessaggioPec.objects.filter(pratica=p1, tipo="sollecito").exists()
    conta = termini.controlla(_ore(date(2027, 4, 2)))
    assert conta["s1"] == 2  # le S1 di entrambe vanno avanti


def test_potere_sostitutivo_non_parte_due_volte(pronto):
    g = pronto
    p = _consegnata(g, "semplice")
    seguiti.potere_sostitutivo(p, attore="utente:1", ora=_ore(date(2027, 4, 2)))
    with pytest.raises(seguiti.NonAmmesso, match="già in corso"):
        seguiti.potere_sostitutivo(p, attore="utente:1", ora=_ore(date(2027, 4, 2)))
    assert MessaggioPec.objects.filter(pratica=p, tipo="istanza_potere_sostitutivo").count() == 1


def test_prepara_atomica(pronto, monkeypatch):
    g = pronto
    p = _consegnata(g)

    def rotto(*a, **k):
        raise RuntimeError("coda non scrivibile")

    monkeypatch.setattr(invio, "prepara", rotto)
    n = Evento.objects.filter(pratica_id=p.id, tipo="pdf.generato").count()
    with pytest.raises(RuntimeError):
        seguiti.prepara(p, "sollecito", ora=_ore(date(2027, 3, 26)))
    assert Evento.objects.filter(pratica_id=p.id, tipo="pdf.generato").count() == n
