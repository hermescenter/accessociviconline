# SPDX-License-Identifier: AGPL-3.0-or-later
"""Lacune emerse dalla demo (16 § 14.1, #21), colmate nel codice: T08, T16, T25, T26, T27, collegamento debole,
parere del Garante (05 ``parere_garante``), revisioni aperte dal codice, ``invio.rinviato`` una volta sola,
pubblicazione con oscuramento (15) e coda web delle estrazioni (20)."""
import io
from datetime import date, datetime, timedelta, timezone

import pytest
from fpdf import FPDF

from aco.api import letture as L
from aco.api import token as tok
from aco.core import archivio
from aco.core.models import Evento
from aco.pec import invio, ricezione, smistamento
from aco.pratiche import manuali, revisioni, segnalazioni, seguiti, termini
from aco.pratiche import transizioni as tr
from aco.pratiche.models import (DocumentoRicevuto, Estrazione, MessaggioPec, Pratica, Revisione, RicevutaPec,
                                 Scadenza, SlotInvio)
from aco.risposte import interpreta, pubblica
from pec_finti import ORA_TEST, busta_trasporto
from test_m4 import _api, _campagna, _in_attesa, _risposta, base  # noqa: F401 (fixture)
from test_pratica_singola import _nuova, _ore, _ric, pronto  # noqa: F401 (fixture)
from test_web import _entra

pytestmark = pytest.mark.django_db
U = "utente:1"


def _inviata(g, p=None, ora=ORA_TEST):
    p = p or _nuova(g)
    ant = seguiti.anteprima(p, oggi=date(2027, 3, 1))
    seguiti.approva(p, ant.blob.sha256, attore=U)
    m = seguiti.accoda(p, ora=ora)
    invio.invia_casella(g.casella, ora=ora)
    return p, m


def _a(p, *stati):
    for s in stati:
        tr.transita(p, s, "prova")
    p.refresh_from_db()
    return p


# ---------------------------------------------------------------- T08 correzione del destinatario

def test_t08_correzione_del_destinatario(pronto):
    g = pronto
    p, m = _inviata(g)
    ricezione.elabora(g.casella, _ric(g, m, "accettazione", datetime(2027, 3, 2, 10, 30)))
    ricezione.elabora(g.casella, _ric(g, m, "errore-consegna", datetime(2027, 3, 2, 10, 31)))
    p.refresh_from_db()
    assert p.stato == "errore_invio"
    with pytest.raises(manuali.NonAmmesso, match="7 giorni"):  # WF-R33
        manuali.correggi_destinatario(p, "accesso.civico@pec.comune.esempio.it", attore=U, ora=ORA_TEST)
    with pytest.raises(manuali.NonAmmesso, match="non valida"):
        manuali.correggi_destinatario(p, "non-una-pec", attore=U, ora=ORA_TEST + timedelta(days=8))
    dopo = ORA_TEST + timedelta(days=8)
    nuovo = manuali.correggi_destinatario(p, "accesso.civico@pec.comune.esempio.it", attore=U,
                                          fonte="https://comune.esempio.it/trasparenza", ora=dopo)
    p.refresh_from_db()
    assert p.stato == "in_coda" and p.pec_destinatario == "accesso.civico@pec.comune.esempio.it"
    assert (nuovo.tipo, nuovo.a, nuovo.tentativo) == ("richiesta", p.pec_destinatario, 2)
    ev = Evento.objects.filter(pratica_id=p.id, tipo="pratica.stato_cambiato").last()
    assert ev.dati["transizione"] == "T08" and ev.dati["pec_prima"] == "protocollo@pec.comune.esempio.it"
    invio.invia_casella(g.casella, ora=dopo)
    p.refresh_from_db()
    assert p.stato == "inviata" and SlotInvio.objects.filter(pratica=p).count() == 2  # nuovo slot (PEC-R56)


# ---------------------------------------------------------------- T16 riformulazione

def _risposta_pec(g, p, m, testo, *, rif=True, da=None, ora=datetime(2027, 3, 10, 11, 0)):
    return ricezione.elabora(g.casella, busta_trasporto(
        da=da or p.pec_destinatario, a=g.casella.indirizzo, oggetto=f"Re: {m.oggetto}" if rif else "Riscontro",
        testo=testo, in_reply_to=m.message_id if rif else None, firmatario=g.firmatario, data=ora))


def test_t16_riformulazione_nuovo_messaggio_e_nuova_s1(pronto):
    g = pronto
    p, m = _inviata(g)
    ricezione.elabora(g.casella, _ric(g, m, "avvenuta-consegna", datetime(2027, 3, 2, 10, 31)))
    _risposta_pec(g, p, m, "Si chiede di precisare i contratti di interesse indicando il periodo.")
    r = MessaggioPec.objects.get(pratica=p, direzione="entrata")
    interpreta.conferma(r, g.utente, dati={"tipo": "chiarimenti"})
    p.refresh_from_db()
    assert p.stato == "chiarimento_richiesto"
    with pytest.raises(manuali.NonAmmesso, match="almeno 20"):
        manuali.riformula(p, "breve", attore=U)
    ora = _ore(date(2027, 3, 12))
    rif = manuali.riformula(p, "Si precisano i contratti: CIG 1234567890, periodo 2025, servizi cloud.", attore=U,
                            ora=ora)
    p.refresh_from_db()
    assert p.stato == "in_coda" and rif.tipo == "riformulazione" and rif.a == p.pec_destinatario
    assert Evento.objects.filter(pratica_id=p.id, tipo="pratica.approvazione", dati__tipo="riformulazione").exists()
    invio.invia_casella(g.casella, ora=ora)
    p.refresh_from_db()
    assert p.stato == "inviata" and SlotInvio.objects.filter(pratica=p).count() == 1  # nessuno slot (LIM-R04)
    ricezione.elabora(g.casella, _ric(g, rif, "avvenuta-consegna", datetime(2027, 3, 12, 10, 0)))
    p.refresh_from_db()
    assert p.stato == "in_attesa_risposta"
    s1 = Scadenza.objects.get(pratica=p, tipo="risposta_ente", stato="aperta")
    assert s1.data_inizio == date(2027, 3, 12) and s1.scade_il == date(2027, 4, 12)  # nuova G0 (WF-R25)
    assert Scadenza.objects.filter(pratica=p, tipo="risposta_ente", stato="sostituita").exists()


# ---------------------------------------------------------------- T25, T26 difensore civico

def test_t25_t26_difensore_civico_e_scadenze(base):
    p = _a(_in_attesa(base), "riesame_da_decidere")
    with pytest.raises(manuali.NonAmmesso, match="enti locali"):
        manuali.difensore_civico(p, attore=U, difensore="Difensore regionale", notificato=True)
    p.ente.ente_locale_o_regione = True
    p.ente.save()
    with pytest.raises(manuali.NonAmmesso, match="competente"):
        manuali.difensore_civico(p, attore=U, notificato=True)
    with pytest.raises(manuali.NonAmmesso, match="notificato"):
        manuali.difensore_civico(p, attore=U, difensore="Difensore civico del Lazio")
    s = manuali.difensore_civico(p, attore=U, difensore="Difensore civico del Lazio", il=date(2027, 4, 1),
                                 notificato=True)
    p.refresh_from_db()
    assert p.stato == "difensore_civico" and s.tipo == "difensore_civico" and s.regola.startswith("S_dc")
    assert Evento.objects.filter(pratica_id=p.id, tipo="pratica.notifica_ricorso_amministrazione").exists()
    with pytest.raises(manuali.NonAmmesso):
        manuali.esito_difensore(p, "boh", attore=U)
    conf = manuali.esito_difensore(p, "fondato", attore=U, il=date(2027, 4, 20))
    p.refresh_from_db()
    assert p.stato == "escalation_da_decidere" and conf.regola.startswith("S_conf")
    assert conf.scade_il == date(2027, 5, 20)
    termini.controlla(_ore(date(2027, 5, 22)))  # S_conf superata: revisione «scadenza» per la persona
    assert Revisione.objects.filter(pratica=p, tipo="scadenza", stato="aperta", motivo__startswith="S_conf").exists()
    # di nuovo dal difensore, che non si pronuncia: T26 alla scadenza di S_dc
    manuali.difensore_civico(p, attore=U, difensore="Difensore civico del Lazio", il=date(2027, 5, 23),
                             notificato=True)
    termini.controlla(_ore(date(2027, 6, 24)))
    p.refresh_from_db()
    ev = Evento.objects.filter(pratica_id=p.id, tipo="pratica.stato_cambiato").last()
    assert p.stato == "escalation_da_decidere" and (ev.dati["transizione"], ev.dati["causa"]) == ("T26",
                                                                                                    "scadenza_S_dc")


def test_pratica_ferma_apre_una_revisione_scadenza_una_volta(base):
    """WF-R53: 60 giorni in riesame_da_decidere senza decisione; nessuna chiusura automatica."""
    p = _a(_in_attesa(base), "riesame_da_decidere")
    adesso = datetime.now(timezone.utc)
    assert termini.controlla(adesso + timedelta(days=59))["ferme"] == 0
    assert termini.controlla(adesso + timedelta(days=61))["ferme"] == 1
    r = Revisione.objects.get(pratica=p, tipo="scadenza")
    revisioni.chiudi(r, "decisione_presa", attore=U)
    assert termini.controlla(adesso + timedelta(days=62))["ferme"] == 0  # chiusa dalla persona: non si riapre per la stessa sosta
    p.refresh_from_db()
    assert p.stato == "riesame_da_decidere" and not p.richiede_revisione


# ---------------------------------------------------------------- T27 segnalazione ANAC preparata

def test_t27_segnalazione_preparata_mai_inviata(base):
    p = _a(_in_attesa(base), "riesame_da_decidere")
    with pytest.raises(segnalazioni.NonAmmessa, match="T27"):
        segnalazioni.prepara([p], "silenzio_ente_e_rpct", attore=U)
    tr.transita(p, "chiusa", "chiusura_manuale", esito="silenzio")
    q = _a(_in_attesa(base, ente=base.enti[1]), "riesame_da_decidere", "riesame_inviato", "escalation_da_decidere")
    with pytest.raises(segnalazioni.NonAmmessa, match="motivo"):
        segnalazioni.prepara([p, q], "per_dispetto", attore=U)
    codice = segnalazioni.prepara([p, q], "silenzio_ente_e_rpct", attore=U, nota="cumulativa")
    assert codice.startswith("SEG-") and codice.endswith("-0001")
    for x in (p, q):
        x.refresh_from_db()
        assert x.segnalata_anac and x.segnalazione_riferimento == codice
        assert Evento.objects.get(pratica_id=x.id, tipo="pratica.segnalazione_collegata").dati["transizione"] == "T27"
    assert (p.stato, q.stato) == ("chiusa", "escalation_da_decidere")  # non riapre, stato invariato
    prop = Evento.objects.get(tipo="segnalazione.proposta")
    assert prop.dati["inviata"] is False and prop.dati["tipo"] == "cumulativa"
    assert Revisione.objects.filter(tipo="segnalazione_anac", stato="aperta").count() == 1
    assert not MessaggioPec.objects.filter(tipo="segnalazione_anac").exists()  # mai un invio (PEC-R15b)
    with pytest.raises(segnalazioni.NonAmmessa, match="già"):
        segnalazioni.prepara([q], "silenzio_ente_e_rpct", attore=U)
    t = tok.crea(base.u, "esterno")
    assert _api("post", f"/pratiche/{q.codice}/segnalazione-anac", t).status_code == 403  # API-R22
    assert _api("get", f"/pratiche/{q.codice}", t).json()["segnalazione_riferimento"] == codice


# ---------------------------------------------------------------- parere del Garante (05, T11 + T22)

def test_parere_garante_proroga_il_riesame(base):
    p = _a(_in_attesa(base), "riesame_da_decidere")
    tr.transita(p, "riesame_inviato", "riesame_consegnato")
    termini.al_seguito_consegnato(p, "riesame", datetime(2027, 5, 5, 9, tzinfo=timezone.utc))
    m = _risposta(p, "In merito alla richiesta di riesame si comunica che è stato richiesto il parere del Garante "
                     "per la protezione dei dati personali ai sensi dell'art. 5, comma 7.")
    interpreta.conferma(m, base.u, dati={"tipo": "parere_garante"})
    p.refresh_from_db()
    assert p.stato == "riesame_inviato"  # T11: nessuna decisione nel merito, niente T23
    s2 = Scadenza.objects.get(pratica=p, tipo="riesame_rpct", stato="aperta")
    assert s2.giorni == 30 and s2.regola.endswith("T22") and s2.scade_il == date(2027, 6, 4)
    assert Evento.objects.filter(pratica_id=p.id, tipo="pratica.garante_sentito").exists()


# ---------------------------------------------------------------- revisioni aperte dal codice e smistamento

def test_ricevuta_orfana_e_posta_non_collegata_aprono_revisioni(pronto):
    g = pronto
    p, m = _inviata(g)
    ricezione.elabora(g.casella, _ric(g, m, "avvenuta-consegna", datetime(2027, 3, 2, 10, 31)))
    # ricevuta di un messaggio che ACO non ha inviato (01 PEC-R04)
    orfana = ricezione.elabora(g.casella, _ric(g, type(m)(message_id="<altro@pec.esempio.it>", da=m.da, a=m.a,
                                                          oggetto="X"), "accettazione", datetime(2027, 3, 3)))
    assert orfana == "orfana"
    r = Revisione.objects.get(tipo="ricevuta_orfana")
    assert r.ricevuta_id == RicevutaPec.objects.get(messaggio__isnull=True).id
    assert L.revisioni(g.utente).filter(id=r.id).exists()  # visibile al titolare della casella
    smistamento.ricevuta(r, "estranea", attore=U)
    assert Revisione.objects.get(id=r.id).stato == "chiusa"
    # PEC di terzi senza riferimenti: messaggio_non_collegato, poi la persona la collega a mano
    _risposta_pec(g, p, m, "Trasmettiamo i documenti richiesti.", rif=False, da="altro@pec.terzi.it")
    nc = Revisione.objects.get(tipo="messaggio_non_collegato")
    assert nc.pratica_id is None and L.revisioni(g.utente).filter(id=nc.id).exists()
    with pytest.raises(smistamento.NonCollegabile):
        smistamento.collega(nc.messaggio, attore=U)  # senza pratica serve il codice
    smistamento.collega(nc.messaggio, attore=U, codice=p.codice)
    p.refresh_from_db()
    assert p.stato == "da_classificare" and Revisione.objects.get(id=nc.id).stato == "chiusa"
    assert Evento.objects.filter(tipo="pec.collegamento_confermato", pratica_id=p.id).exists()


def test_collegamento_debole_si_conferma(pronto):
    g = pronto
    p, m = _inviata(g)
    ricezione.elabora(g.casella, _ric(g, m, "avvenuta-consegna", datetime(2027, 3, 2, 10, 31)))
    assert _risposta_pec(g, p, m, "Trasmettiamo i documenti.", rif=False) == "collegato_debole"
    p.refresh_from_db()
    r = Revisione.objects.get(tipo="messaggio_non_collegato", pratica=p)
    assert p.stato == "in_attesa_risposta" and p.richiede_revisione  # PEC-R52: non avanza da sola
    smistamento.collega(r.messaggio, attore=U)
    p.refresh_from_db()
    assert p.stato == "da_classificare" and not MessaggioPec.objects.get(id=r.messaggio_id).richiede_revisione


def test_anomalia_pec_apre_revisione_e_si_chiude(pronto):
    g = pronto
    p, m = _inviata(g)
    from pec_finti import ricevuta

    ricezione.elabora(g.casella, ricevuta("avvenuta-consegna", msgid=m.message_id, mittente=m.da, destinatario=m.a,
                                          oggetto=m.oggetto, firmatario=g.firmatario, data=datetime(2027, 3, 2, 10, 31),
                                          consegna="protocollo.generale@pec.comune.esempio.it"))
    r = Revisione.objects.get(tipo="pec_anomalia", pratica=p)
    assert r.motivo.startswith("A-DEST") and r.messaggio_id == m.id
    t = tok.crea(g.utente, "esterno")
    risposta = _api("post", f"/revisioni/{r.id}/decisione", t, data={"azione": "chiudi", "decisione": "consegna_valida"},
                    content_type="application/json")
    assert risposta.status_code == 200, risposta.content
    assert Revisione.objects.get(id=r.id).decisione == "consegna_valida"


# ---------------------------------------------------------------- invio.rinviato una volta per motivo e data

def test_invio_rinviato_una_volta_sola(pronto):
    g = pronto
    _inviata(g)
    secondo = _nuova(g)
    ant = seguiti.anteprima(secondo, oggi=date(2027, 3, 1))
    seguiti.approva(secondo, ant.blob.sha256, attore=U)
    seguiti.accoda(secondo, ora=ORA_TEST)
    for minuti in range(0, 120, 1):  # lo scheduler gira ogni minuto: prima 1440 eventi al giorno
        invio.invia_casella(g.casella, ora=ORA_TEST + timedelta(minutes=minuti))
    ev = list(Evento.objects.filter(tipo="invio.rinviato", pratica_id=secondo.id))
    assert len(ev) == 1 and ev[0].dati["motivo"] == "LIMITE_PER_ENTE"
    assert ev[0].dati["data_prevista"] == (ORA_TEST.date() + timedelta(days=7)).isoformat()
    assert invio.rinviato(secondo, "LIMITE_PER_ENTE", data_prevista=ev[0].dati["data_prevista"]) is False
    assert invio.rinviato(secondo, "LIMITE_PER_ENTE", data_prevista="2027-03-20") is True  # nuova data: nuovo evento


# ---------------------------------------------------------------- pubblicazione con oscuramento (15)

def _pdf(righe: list[str]) -> bytes:
    f = FPDF()
    f.add_page()
    f.set_font("helvetica", size=11)
    for r in righe:
        f.multi_cell(0, 7, r, new_x="LMARGIN", new_y="NEXT")
    return bytes(f.output())


def _pdf_scansione() -> bytes:
    from PIL import Image

    img = io.BytesIO()
    Image.new("RGB", (400, 400), "white").save(img, format="PNG")
    f = FPDF()
    f.add_page()
    f.image(io.BytesIO(img.getvalue()), x=10, y=10, w=100)
    return bytes(f.output())


def test_pubblicazione_con_oscuramento_e_revisione_umana(base, settings, monkeypatch):
    c = _campagna(base, pubblica=True)
    type(c).objects.filter(id=c.id).update(stato="in_invio")  # le pagine pubbliche non mostrano le bozze
    p = _in_attesa(base, campagna=c)
    m = _risposta(p, "Gentile Mario Rossi (codice fiscale RSSMRA80A01H501U), si trasmette il contratto.",
                  allegato_pdf=_pdf(["Contratto di servizi cloud", "Richiedente: Rossi Mario, Via Esempio 1, Roma",
                                     "PEC: ricerca@pec.esempio.it - CF RSSMRA80A01H501U", "Importo: 1.000 euro"]))
    docs = pubblica.prepara_messaggio(m)
    assert {d.nome_file for d in docs} == {"documento-0.txt", "documento-1.pdf"}
    assert pubblica.prepara_messaggio(m) == []  # idempotente
    for d in docs:
        assert d.oscuramento == "proposto" and not d.pubblico and d.oscuramenti["occorrenze"]
        testo = pubblica.testo(d, oscurato=True)
        assert "Rossi" not in testo and "RSSMRA80A01H501U" not in testo and "ricerca@pec" not in testo
        assert "Via Esempio" not in testo
    pdf = next(d for d in docs if d.nome_file.endswith(".pdf"))
    assert "Importo: 1.000 euro" in pubblica.testo(pdf, oscurato=True)
    assert "Mario Rossi" not in str(pdf.oscuramenti)  # il registro non contiene il testo oscurato (ANO-R19)
    # nessuna pubblicazione automatica (ANO-R01): pagina pubblica senza documenti
    monkeypatch.setattr(settings.CONF, "modalita", "server")
    from django.test import Client

    pubblica_prima = Client().get(f"/pratiche/{p.codice}/")
    assert pubblica_prima.status_code == 200 and b"documento-1.pdf" not in pubblica_prima.content
    assert Client().get(f"/pratiche/{p.codice}/documenti/{pdf.id}/").status_code == 404
    # la persona rivede dalla coda web e pubblica
    web = _entra(base.u)
    assert b"documento-1.pdf" in web.get("/io/pubblicazione/").content
    pagina = web.get(f"/io/pubblicazione/{pdf.id}/").content.decode()
    assert pagina.count("RSSMRA80A01H501U") == 1 and "Importo: 1.000 euro" in pagina  # originale e copia
    web.post(f"/io/pubblicazione/{pdf.id}/", {"azione": "pubblica"})  # senza conferma: niente
    assert not DocumentoRicevuto.objects.get(id=pdf.id).pubblico
    web.post(f"/io/pubblicazione/{pdf.id}/", {"azione": "pubblica", "conferma": "si"})
    pdf.refresh_from_db()
    assert pdf.pubblico and pdf.oscuramento == "fatto" and pdf.revisionato_da_id == base.u.id
    assert b"documento-1.pdf" in Client().get(f"/pratiche/{p.codice}/").content
    r = Client().get(f"/pratiche/{p.codice}/documenti/{pdf.id}/")
    assert r.status_code == 200 and r.content == archivio.leggi(pdf.blob_oscurato_id)
    assert r.content != archivio.leggi(pdf.blob_id)  # mai l'originale (ANO-R02)
    assert Evento.objects.filter(tipo="documento.pubblicato", pratica_id=p.id, pubblico=True).exists()
    # parole aggiunte da chi rivede (nomi di terzi), poi «non pubblicare»
    txt = next(d for d in docs if d.nome_file.endswith(".txt"))
    pubblica.ripeti(txt, base.u, ["contratto"])
    assert "contratto" not in pubblica.testo(txt, oscurato=True)
    pubblica.scarta(txt, base.u, nota="prova")
    txt.refresh_from_db()
    assert (txt.oscuramento, txt.pubblico) == ("non_pubblicabile", False)
    with pytest.raises(pubblica.NonPubblicabile):
        pubblica.approva(txt, base.u)


def test_scansione_e_campagna_privata_non_si_pubblicano(base):
    p = _in_attesa(base, campagna=_campagna(base, pubblica=True))
    m = _risposta(p, "Si trasmette il documento scansionato.", allegato_pdf=_pdf_scansione())
    scan = next(d for d in pubblica.prepara_messaggio(m) if d.documento.percorso != "corpo")
    assert scan.oscuramento == "non_pubblicabile" and scan.blob_oscurato_id is None
    assert "scansione" in scan.oscuramenti["motivo"]
    privata = _in_attesa(base, campagna=_campagna(base, codice="privata-2027"), ente=base.enti[2])
    assert pubblica.prepara_messaggio(_risposta(privata, "Si trasmette il contratto di Mario Rossi.")) == []


def test_dizionario_varianti_del_nome():
    diz = [("nome", "Mario Rossi"), ("nome", "Rossi Mario"), ("nome", "M. Rossi")]
    testo, n = pubblica.oscura_testo("Sig. MARIO  ROSSI, ovvero M. Rossi o Rossi\nMario; mario rossi", diz)
    assert "rossi" not in testo.lower() and n == {"nome": 4}
    assert pubblica.fughe("ma rio ro ssi", diz) == ["nome"]  # il controllo finale ignora gli spazi


# ---------------------------------------------------------------- coda web delle estrazioni (20)

def test_coda_web_delle_estrazioni_campo_per_campo(base):
    from pathlib import Path

    from aco.pratiche.models import SchemaEstrazioneVersione
    from aco.risposte import schema_estrazione as SE

    SE.importa((Path(SE.__file__).parent.parent / "demo/dati/estrazione/cmp-ict-a.yaml").read_bytes(), utente=base.u)
    sv = SchemaEstrazioneVersione.objects.get(codice="cmp-ict-a")
    p = _in_attesa(base)
    m = _risposta(p, "Prezzo unitario 1.000 euro, marchio Esempio.")
    from aco.pratiche.models import ChiamataLlm

    ch = ChiamataLlm.objects.create(fornitore="finto", tipo_fornitore="llm", modello="finto", esito="ok",
                                    versione_istruzioni="estrai-v001", eseguita_il=ORA_TEST,
                                    input_blob=archivio.salva(b"x", tipo_mime="text/plain"))
    x = Estrazione.objects.create(messaggio=m, schema=sv, chiamata=ch, creata_il=ORA_TEST, confidenza=0.6, dati={
        "documento": "D0", "documento_nome": "corpo", "valori": [
            {"campo": "prezzo_unitario", "valore": 1000.0, "riga": 0, "cig": None, "citazione": "",
             "confidenza": 0.6, "valido": True},
            {"campo": "marchio", "valore": "Esempio", "riga": 0, "cig": None, "citazione": "",
             "confidenza": 0.9, "valido": True}]})
    web = _entra(base.u)
    assert f"/io/estrazioni/{x.id}/".encode() in web.get("/io/estrazioni/").content
    pagina = web.get(f"/io/estrazioni/{x.id}/").content.decode()
    assert "prezzo_unitario" in pagina and "Esempio" in pagina
    # un campo corretto e uno tolto: correzione (riga nuova, la proposta resta)
    web.post(f"/io/estrazioni/{x.id}/", {"azione": "salva", "valore_0": "1200", "valore_1": "Esempio",
                                         "togli_1": "si", "nota": "letto sul documento"})
    n = Estrazione.objects.exclude(id=x.id).get()
    assert n.stato == "corretta" and [v["campo"] for v in n.dati["valori"]] == ["prezzo_unitario"]
    assert n.dati["valori"][0]["valore"] == 1200.0 and n.autore_id == base.u.id
    assert web.get(f"/io/estrazioni/{x.id}/").status_code == 404  # decisa: esce dalla coda


# ---------------------------------------------------------------- web e API delle azioni sulla pratica

def test_azioni_dalla_pagina_della_pratica(base):
    p = _a(_in_attesa(base), "riesame_da_decidere")
    p.ente.ente_locale_o_regione = True
    p.ente.save()
    web = _entra(base.u)
    pagina = web.get(f"/io/pratiche/{p.codice}/").content.decode()
    assert "Difensore civico" in pagina
    web.post(f"/io/pratiche/{p.codice}/azione/difensore/", {"difensore": "Difensore del Lazio", "data": "2027-04-01"})
    p.refresh_from_db()
    assert p.stato == "riesame_da_decidere"  # senza la notifica all'amministrazione: rifiutato
    web.post(f"/io/pratiche/{p.codice}/azione/difensore/", {"difensore": "Difensore del Lazio", "data": "2027-04-01",
                                                            "notificato": "si"})
    p.refresh_from_db()
    assert p.stato == "difensore_civico"
    t = tok.crea(base.u, "esterno")
    r = _api("post", f"/pratiche/{p.codice}/esito-difensore", t, data={"esito": "infondato", "il": "2027-04-20"},
             content_type="application/json")
    assert r.status_code == 200 and r.json()["stato"] == "escalation_da_decidere"
    web.post(f"/io/pratiche/{p.codice}/azione/segnala-anac/", {"motivo": "silenzio_ente_e_rpct"})
    p.refresh_from_db()
    assert p.segnalata_anac
    for azione in ("correzione-destinatario", "riformulazione"):
        assert _api("post", f"/pratiche/{p.codice}/{azione}", t).status_code == 403  # API-R22
    assert Pratica.objects.get(id=p.id).stato == "escalation_da_decidere"
