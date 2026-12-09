# SPDX-License-Identifier: AGPL-3.0-or-later
"""Scambi della pratica e scheda di ogni file (08 § 8.3, 20 § 2bis; decisione D-32 di Fabio del 9/12/2026).

Conversazione in ordine cronologico, corpo ripulito (citazioni e firme email ripiegate), allegati ad albero con i
contenitori, ``.p7m`` sbustati in silenzio, firme e file tecnici della PEC mai mostrati, scheda dei metadati dall'LLM
(finto) per ogni file anche dentro i contenitori e negli allegati di messaggi non classificati, correzione umana da
web e API. Nessuna rete, nessuna PEC reale."""
import zipfile
from datetime import timedelta
from email import message_from_bytes, policy
from email.message import EmailMessage
import html as H
import io

import pytest
from django.test import Client

import llm_finto
from aco.api import token as tok
from aco.core import archivio
from aco.core.models import Evento, Utente
from aco.pratiche import transizioni as tr
from aco.pratiche.models import MessaggioPec, MetadatiDocumento, TestoDocumento
from aco.risposte import corpo, descrivi, estrai_testo, scambi
from aco.web.utenti import crea_account
from test_analisi_risposte import CIG, VARIABILI, p7m, pdf_testo, zip_di
from test_m4 import ORA, _api, _in_attesa, base  # noqa: F401 (fixture)

PW = "password-lunga-123"
RUMORE = ("p7m", "p7s", "smime", "daticert", "postacert", "S/MIME", "firma verificata", "firma non verificata")

HTML = ("<html><head><style>p{color:red}</style><script>alert('x')</script></head><body>"
        "<p>Gentile richiedente,</p><p>si trasmettono in allegato il contratto e il listino richiesti.</p>"
        "<p>Cordiali saluti</p><p>--&nbsp;</p><p>Ufficio Protocollo<br>Comune di prova</p>"
        "<p>Il giorno 01/03/2027 ricerca@pec.esempio.it ha scritto:</p>"
        "<blockquote><p>Richiesta di accesso civico generalizzato</p></blockquote></body></html>")


# ---------------------------------------------------------------- corpo ripulito

def test_corpo_diviso_in_testo_citazione_e_coda():
    t = ("Si trasmette il contratto.\nCordiali saluti\n-- \nMario Bianchi\nUfficio Gare\n\n"
         "Il giorno lun 1 mar 2027 alle 10:00 ricerca@pec.esempio.it ha scritto:\n> Richiesta di accesso\n> grazie")
    d = corpo.dividi(t)
    assert d["testo"] == "Si trasmette il contratto.\nCordiali saluti"
    assert d["coda"].startswith("-- \nMario Bianchi") or d["coda"].startswith("--\nMario Bianchi")
    assert d["citazione"].startswith("Il giorno lun 1 mar 2027") and "> grazie" in d["citazione"]
    outlook = corpo.dividi("Vedi allegato.\n\nDa: Ufficio <u@pec.it>\nInviato: lunedì\nA: noi\nOggetto: Re: x\n\nvecchio")
    assert (outlook["testo"], outlook["citazione"].splitlines()[0]) == ("Vedi allegato.", "Da: Ufficio <u@pec.it>")
    avvertenza = corpo.dividi("Documenti in allegato.\nAi sensi del D.Lgs. 196/2003 questo messaggio è riservato.")
    assert avvertenza == {"testo": "Documenti in allegato.", "citazione": "",
                          "coda": "Ai sensi del D.Lgs. 196/2003 questo messaggio è riservato."}
    tutto_citato = "> solo una citazione\n> e basta"
    assert corpo.dividi(tutto_citato)["testo"] == tutto_citato  # mai un corpo vuoto per colpa delle regole


def test_html_ridotto_a_testo_sicuro():
    t = estrai_testo.da_html(HTML)
    assert "alert" not in t and "color:red" not in t and "<" not in t.replace("> ", "")
    d = corpo.dividi(t)
    assert d["testo"].startswith("Gentile richiedente,") and d["testo"].endswith("Cordiali saluti")
    assert "Ufficio Protocollo" in d["coda"] and "> Richiesta di accesso civico generalizzato" in d["citazione"]


# ---------------------------------------------------------------- un messaggio con contenitori e firme

def _inoltrata() -> bytes:
    m = EmailMessage()
    m["From"], m["To"], m["Subject"] = "gare@comune0.it", "protocollo@pec.comune0.it", "Listino"
    m.set_content("Ti inoltro il listino.")
    m.add_attachment(b"Listino dei prodotti\nProdotto: Microsoft 365 E3 | Prezzo: 30,50 euro", maintype="text",
                     subtype="plain", filename="listino.txt")
    return m.as_bytes()


def _risposta_complessa(p, *, tipo="risposta_ente", oggetto=None) -> MessaggioPec:
    m = EmailMessage()
    m["From"], m["To"] = p.pec_destinatario, "ricerca@pec.esempio.it"
    m["Subject"] = oggetto or f"Re: [{p.codice}] richiesta"
    m.set_content("Gentile richiedente, si trasmettono i documenti.\n-- \nUfficio Protocollo\n\n"
                  "Il giorno 01/03/2027 ricerca@pec.esempio.it ha scritto:\n> Richiesta di accesso civico")
    m.add_alternative(HTML, subtype="html")
    m.add_attachment(p7m(pdf_testo([f"CONTRATTO di servizi cloud, CIG {CIG[0]}", "Prot. n. 4471 del 03/02/2027",
                                    "Le parti convengono quanto segue." * 4])),
                     maintype="application", subtype="pkcs7-mime", filename="contratto.pdf.p7m")
    m.add_attachment(zip_di({"atti/determina.pdf.p7m": p7m(pdf_testo([f"Determina di affidamento CIG {CIG[1]}",
                                                                      "Comune di prova, 12/01/2026 " * 6])),
                             "atti/firma.p7s": b"0\x82firma staccata",
                             "offerta.txt": f"Offerta economica aggiudicata CIG {CIG[0]} INVENTA".encode()}),
                     maintype="application", subtype="zip", filename="atti.zip")
    m.add_attachment(message_from_bytes(_inoltrata(), policy=policy.default), filename="inoltro.eml")
    m.add_attachment(b"<postacert/>", maintype="application", subtype="xml", filename="daticert.xml")
    m.add_attachment(b"0\x82firma", maintype="application", subtype="pkcs7-signature", filename="smime.p7s")
    b = archivio.salva(m.as_bytes(), tipo_mime="message/rfc822", privato=True)
    msg = MessaggioPec.objects.create(
        pratica=p, casella=p.casella, direzione="entrata", tipo=tipo, da=p.pec_destinatario,
        a="ricerca@pec.esempio.it", oggetto=m["Subject"], chiave_entrata=f"sha256:{b.sha256}", eml_blob=b,
        postacert_blob=b, stato_pec="ricevuto", ricevuto_il=ORA + timedelta(days=3))
    return msg


def _uscita(p) -> MessaggioPec:
    m = EmailMessage()
    m["From"], m["To"], m["Subject"] = "ricerca@pec.esempio.it", p.pec_destinatario, f"Richiesta [{p.codice}]"
    m.set_content("Si trasmette in allegato la richiesta di accesso civico.")
    m.add_attachment(pdf_testo(["RICHIESTA DI ACCESSO CIVICO GENERALIZZATO"] * 5), maintype="application",
                     subtype="pdf", filename=f"{p.codice}.pdf")
    b = archivio.salva(m.as_bytes(), tipo_mime="message/rfc822", privato=True)
    return MessaggioPec.objects.create(
        pratica=p, casella=p.casella, direzione="uscita", tipo="richiesta", message_id=f"<{p.codice}@pec.esempio.it>",
        da="ricerca@pec.esempio.it", a=p.pec_destinatario, oggetto=m["Subject"], eml_blob=b, stato_pec="consegnato",
        inviato_il=ORA)


def _pratica(base):
    p = _in_attesa(base)
    p.variabili = VARIABILI
    p.save(update_fields=["variabili"])
    return p


def _nomi(nodi, cartella="") -> list[str]:
    uscita = []
    for x in nodi:
        nome = f"{cartella}{x['nome']}"
        uscita.append(nome + ("/" if x["tipo_nodo"] == "cartella" else ""))
        uscita += _nomi(x["figli"], nome + "/")
    return uscita


def test_albero_degli_allegati_con_p7m_trasparenti_e_senza_rumore(base):
    p = _pratica(base)
    m = _risposta_complessa(p)
    s = scambi.scambio(m)
    assert _nomi(s["allegati"]) == [
        "contratto.pdf", "atti.zip", "atti.zip/atti/", "atti.zip/atti/determina.pdf", "atti.zip/offerta.txt",
        "inoltro.eml", "inoltro.eml/Testo dell'email", "inoltro.eml/listino.txt"]
    assert s["n_file"] == 5
    contratto = s["allegati"][0]
    assert (contratto["formato"], contratto["esito"]) == ("PDF", "ok") and contratto["byte"] > 0
    assert "CONTRATTO di servizi cloud" in contratto["anteprima"]
    assert s["corpo"]["testo"] == "Gentile richiedente, si trasmettono i documenti."  # testo semplice preferito
    assert s["corpo"]["coda"].endswith("Ufficio Protocollo")
    assert contratto["percorso"] == "contratto.pdf"
    testo = repr(s)
    for parola in RUMORE:
        assert parola not in testo, parola
    # in archivio i file tecnici della busta non diventano documenti, il p7m originale sì (contenitore nascosto)
    percorsi = set(TestoDocumento.objects.filter(messaggio=m).values_list("percorso", flat=True))
    assert "contratto.pdf.p7m/contratto.pdf" in percorsi and not any("p7s" in x or "daticert" in x for x in percorsi)


def test_conversazione_in_ordine_e_allegati_in_uscita_solo_al_titolare(base):
    p = _pratica(base)
    e = _risposta_complessa(p)
    u = _uscita(p)
    tutti = scambi.conversazione(p, titolare=True)
    assert [x["id"] for x in tutti] == [u.id, e.id]  # cronologico, non per id
    assert tutti[0]["stato"] == "consegnato all'ente" and tutti[0]["allegati"][0]["anteprima"]
    altri = scambi.conversazione(p, titolare=False)
    assert altri[0]["completo"] is False and altri[0]["allegati"][0]["anteprima"] == ""
    assert altri[1]["completo"] is True


# ---------------------------------------------------------------- pagina web e scaricamento

def _entra(u) -> Client:
    crea_account(u.email, PW)
    c = Client()
    assert c.login(username=u.email, password=PW)
    return c


def test_pagina_della_pratica_mostra_la_conversazione(base):
    p = _pratica(base)
    e = _risposta_complessa(p)
    _uscita(p)
    c = _entra(base.u)
    r = c.get(f"/io/pratiche/{p.codice}/")
    html = r.content.decode()
    assert "<script>alert" not in html and "alert(" not in html  # l'HTML dell'ente non arriva mai come markup
    html = H.unescape(html)
    assert r.status_code == 200 and "Scambi con l'ente" in html
    assert html.index("Richiesta di accesso") < html.index("Messaggio dell'ente")
    for atteso in ("contratto.pdf", "atti.zip", "determina.pdf", "inoltro.eml", "listino.txt",
                   "Mostra il messaggio citato", "Mostra firma e avvertenze in calce", "Anteprima del testo"):
        assert atteso in html, atteso
    for parola in RUMORE:
        assert parola not in html, parola
    n = next(x["n"] for x in scambi.scambio(e)["allegati"] if x["nome"] == "contratto.pdf")
    d = c.get(f"/io/pratiche/{p.codice}/messaggi/{e.id}/file/{n}/")
    assert d.status_code == 200 and d.content.startswith(b"%PDF")  # sbustato
    assert d["Content-Disposition"].startswith('attachment; filename="contratto.pdf"')
    assert d["X-Content-Type-Options"] == "nosniff" and "no-store" in d["Cache-Control"]
    zip_n = next(x["n"] for x in scambi.scambio(e)["allegati"] if x["nome"] == "atti.zip")
    z = c.get(f"/io/pratiche/{p.codice}/messaggi/{e.id}/file/{zip_n}/")
    assert zipfile.ZipFile(io.BytesIO(z.content)).namelist()[0] == "atti/determina.pdf.p7m"  # originale intatto
    assert c.get(f"/io/pratiche/{p.codice}/messaggi/{e.id}/file/999/").status_code == 404
    estraneo = Utente.objects.create(email="altro@esempio.it", nome_visibile="Altro", creato_il=ORA)
    assert _entra(estraneo).get(f"/io/pratiche/{p.codice}/messaggi/{e.id}/file/{n}/").status_code == 404


# ---------------------------------------------------------------- scheda dei metadati dall'LLM

@pytest.fixture
def finto(monkeypatch, settings):
    return llm_finto.installa(monkeypatch, settings)


def test_scheda_per_ogni_file_anche_nei_contenitori_e_nella_posta_non_classificata(base, finto):
    p = _pratica(base)
    risposta = _risposta_complessa(p)
    ordinaria = _risposta_complessa(p, tipo="posta_ordinaria", oggetto="Comunicazione")
    tr.transita(p, "da_classificare", "messaggio_ente")
    esito = descrivi.descrivi_tutti()
    assert esito["errori"] == 0 and esito["descritti"] == 10  # 5 file per messaggio, anche dentro zip ed eml
    for m in (risposta, ordinaria):
        schede = {x.documento.percorso: x for x in MetadatiDocumento.objects.filter(messaggio=m)}
        assert set(schede) == {"contratto.pdf.p7m/contratto.pdf", "atti.zip/atti/determina.pdf.p7m/atti/determina.pdf",
                               "atti.zip/offerta.txt", "inoltro.eml/corpo", "inoltro.eml/listino.txt"}
        c = schede["contratto.pdf.p7m/contratto.pdf"].dati
        assert (c["categoria"], c["cig"], c["protocollo"]["numero"], c["data"]) == \
            ("contratto", [CIG[0]], "4471", "2027-02-03")
        assert c["voci_richieste"] == [1] and c["soddisfa"] == "richiesta" and c["confidenza"] == 0.8
        inventa = schede["atti.zip/offerta.txt"].dati
        assert inventa["confidenza"] == 0.0 and "ZZZZZZZZZZ" not in inventa["cig"]
        assert any("citazione assente" in x for x in inventa["errori"]) and any("CIG" in x for x in inventa["errori"])
    # idempotente: una seconda passata non richiama il modello
    chiamate = finto["chiamate"]
    assert descrivi.descrivi_tutti()["descritti"] == 0 and finto["chiamate"] == chiamate
    assert Evento.objects.filter(tipo="documento.descritto").count() == 10
    # nella pagina la scheda dice che cos'è ogni file
    html = H.unescape(_entra(base.u).get(f"/io/pratiche/{p.codice}/").content.decode())
    assert "Che cos'è: Contratto (contratto.pdf)" in html and "Soddisfa la richiesta?" in html


def test_il_prompt_non_nomina_il_p7m(base, finto):
    p = _pratica(base)
    m = _risposta_complessa(p)
    descrivi.descrivi_messaggio(m)
    x = MetadatiDocumento.objects.get(messaggio=m, documento__percorso="atti.zip/atti/determina.pdf.p7m/atti/determina.pdf")
    prompt = archivio.leggi(x.chiamata.input_blob_id).decode()
    assert "Documento: D" in prompt and "«atti/determina.pdf»" in prompt and "dentro «atti.zip»" in prompt
    assert ".p7m" not in prompt.rsplit("<<<FILE", 1)[0].split("## Il file", 1)[1]


def test_senza_llm_il_job_registra_i_documenti(base):
    p = _pratica(base)
    m = _risposta_complessa(p, tipo="non_riconosciuto")
    assert descrivi.descrivi_tutti() == {"registrati": 1, "descritti": 0, "errori": 0}
    assert TestoDocumento.objects.filter(messaggio=m).count() > 5 and not MetadatiDocumento.objects.exists()
    assert descrivi.descrivi_tutti()["registrati"] == 0  # già registrati


def test_correzione_umana_da_web_e_api(base, finto):
    p = _pratica(base)
    m = _risposta_complessa(p)
    descrivi.descrivi_messaggio(m)
    r = TestoDocumento.objects.get(messaggio=m, percorso="atti.zip/offerta.txt", versione_strumento=estrai_testo.VERSIONE)
    proposta = descrivi.corrente(r)
    c = _entra(base.u)
    risposta = c.post(f"/io/pratiche/{p.codice}/messaggi/{m.id}/file/{r.numero}/scheda/",
                      {"che_cosa": "Offerta economica dell'aggiudicatario", "titolo": "", "data": "05/02/2027",
                       "soddisfa": "richiesta", "sintesi": "Offerta per il CIG.", "nota": "letta da me"})
    assert risposta.status_code == 302 and risposta["Location"].endswith(f"#doc-{m.id}-{r.numero}")
    x = descrivi.corrente(r)
    assert (x.stato, x.autore_id, x.confidenza, x.dati["proposta_id"]) == ("corretta", base.u.id, 1.0, proposta.id)
    assert (x.dati["che_cosa"], x.dati["data"], x.dati["titolo"]) == ("Offerta economica dell'aggiudicatario",
                                                                      "2027-02-05", None)
    assert MetadatiDocumento.objects.filter(documento=r).count() == 2  # la proposta resta
    assert "corretta da una persona" in c.get(f"/io/pratiche/{p.codice}/").content.decode()
    errata = c.post(f"/io/pratiche/{p.codice}/messaggi/{m.id}/file/{r.numero}/scheda/", {"soddisfa": "forse"},
                    follow=True)
    assert "Scheda non salvata" in errata.content.decode() and MetadatiDocumento.objects.filter(documento=r).count() == 2
    t = tok.crea(base.u, "prova")
    j = _api("post", f"/pratiche/{p.codice}/messaggi/{m.id}/file/{r.numero}/scheda", t,
             data={"cig": [CIG[0]], "voci_richieste": [2], "nota": "via API"}, content_type="application/json")
    assert j.status_code == 200 and j.json()["cig"] == [CIG[0]] and j.json()["origine"] == "persona"
    assert j.json()["che_cosa"] == "Offerta economica dell'aggiudicatario"  # i campi non indicati restano
    assert _api("post", f"/pratiche/{p.codice}/messaggi/{m.id}/file/{r.numero}/scheda", t,
                data={"cig": ["ZZZZZZZZZZ"]}, content_type="application/json").status_code == 422


def test_api_scambi_e_file(base, finto):
    p = _pratica(base)
    m = _risposta_complessa(p)
    _uscita(p)
    descrivi.descrivi_messaggio(m)
    t = tok.crea(base.u, "prova")
    d = _api("get", f"/pratiche/{p.codice}/scambi", t).json()
    assert d["formato"] == "aco.scambi/1" and [x["direzione"] for x in d["messaggi"]] == ["uscita", "entrata"]
    e = d["messaggi"][1]
    assert e["corpo"]["testo"].startswith("Gentile richiedente") and e["data"].startswith("2027-")
    contratto = e["allegati"][0]
    assert contratto["nome"] == "contratto.pdf" and contratto["scheda"]["categoria"] == "contratto"
    assert contratto["url"] == f"/api/v1/pratiche/{p.codice}/messaggi/{m.id}/file/{contratto['n']}"
    zip_ = e["allegati"][1]
    assert zip_["tipo_nodo"] == "contenitore" and zip_["figli"][0]["tipo_nodo"] == "cartella"
    assert zip_["figli"][0]["figli"][0]["scheda"]["che_cosa"]
    f = _api("get", contratto["url"][len("/api/v1"):], t)
    assert f.status_code == 200 and f.content.startswith(b"%PDF") and f["X-Content-Type-Options"] == "nosniff"
    assert "p7m" not in str(d) and "p7s" not in str(d) and "daticert" not in str(d)
    assert _api("get", f"/pratiche/{p.codice}/scambi").status_code == 401
