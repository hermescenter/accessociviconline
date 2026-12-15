# SPDX-License-Identifier: AGPL-3.0-or-later
"""URL dell'interfaccia web. Le pagine pubbliche seguono gli URL stabili di 08 § 3 (PUB-R01)."""
from django.contrib.auth import views as auth
from django.urls import path

from aco.web import demo, guidata, pubblico, viste
from aco.web import indicizzazione as I

app_name = "web"
urlpatterns = [
    path("", viste.cruscotto, name="cruscotto"),
    path("accesso/", auth.LoginView.as_view(template_name="web/accesso.html"), name="accesso"),
    path("accesso/demo/", demo.entra_demo, name="entra_demo"),  # 16 DEMO-R13: solo con demo = true
    path("uscita/", auth.LogoutView.as_view(next_page="web:accesso"), name="uscita"),
    path("benvenuto/", guidata.inizio, name="benvenuto"),
    path("benvenuto/firma/anteprima.png", guidata.anteprima_firma, name="anteprima_firma"),
    path("benvenuto/<slug:passo>/", guidata.passo, name="guidata"),
    path("io/pratiche/", viste.pratiche, name="pratiche"),
    path("io/pratiche/nuova/", viste.pratica_nuova, name="pratica_nuova"),
    path("io/pratiche/<str:codice>/", viste.pratica, name="pratica"),
    path("io/pratiche/<str:codice>/anteprima/", viste.pratica_anteprima, name="pratica_anteprima"),
    path("io/pratiche/<str:codice>/pdf/", viste.pratica_pdf, name="pratica_pdf"),
    path("io/pratiche/<str:codice>/invia/", viste.pratica_invia, name="pratica_invia"),
    path("io/pratiche/<str:codice>/zip/", viste.pratica_zip, name="pratica_zip"),
    path("io/pratiche/<str:codice>/azione/<slug:azione>/", viste.pratica_azione, name="pratica_azione"),
    path("io/pratiche/<str:codice>/messaggi/<int:messaggio_id>/file/<int:numero>/", viste.pratica_documento,
         name="pratica_documento"),
    path("io/pratiche/<str:codice>/messaggi/<int:messaggio_id>/file/<int:numero>/scheda/", viste.pratica_metadati,
         name="pratica_metadati"),
    path("io/esporta/", viste.esporta, name="esporta"),
    path("io/campagne/", viste.campagne, name="campagne"),
    path("io/campagne/nuova/", viste.campagna_nuova, name="campagna_nuova"),
    path("io/campagne/<slug:codice>/", viste.campagna, name="campagna"),
    path("io/campagne/<slug:codice>/<slug:azione>/", viste.campagna_azione, name="campagna_azione"),
    path("io/campagne/<slug:codice>/analisi-<str:cosa>.<str:formato>", viste.campagna_analisi,
         name="campagna_analisi"),
    path("io/categorie/", viste.categorie_vista, name="categorie"),
    path("io/categorie/<slug:codice>/", viste.categoria, name="categoria"),
    path("io/categorie/<slug:codice>/esporta.<str:formato>", viste.categoria_esporta, name="categoria_esporta"),
    path("io/revisioni/", viste.revisioni, name="revisioni"),
    path("io/revisioni/<int:messaggio_id>/", viste.revisione, name="revisione"),
    path("io/revisioni/altre/<int:rid>/", viste.revisione_altra, name="revisione_altra"),
    path("io/pubblicazione/", viste.pubblicazione, name="pubblicazione"),
    path("io/pubblicazione/<int:did>/", viste.pubblicazione_documento, name="pubblicazione_documento"),
    path("io/pubblicazione/<int:did>/file/", viste.pubblicazione_file, name="pubblicazione_file"),
    path("io/estrazioni/", viste.estrazioni, name="estrazioni"),
    path("io/estrazioni/<int:eid>/", viste.estrazione, name="estrazione"),
    path("io/impostazioni/", viste.impostazioni_vista, name="impostazioni"),
    # pubbliche, solo in modalità server (PUB-R60)
    path("campagne/", pubblico.campagne, name="pub_campagne"),
    path("campagne/<slug:codice>/", pubblico.campagna, name="pub_campagna"),
    path("pratiche/<str:codice>/", pubblico.pratica, name="pub_pratica"),
    path("pratiche/<str:codice>/documenti/<int:did>/", pubblico.documento, name="pub_documento"),
    path("pratiche/<str:codice>/documenti/<int:did>/scheda/", pubblico.documento_scheda, name="pub_documento_scheda"),
    path("enti/<str:codice_ipa>/", pubblico.ente, name="pub_ente"),
    path("registro/", pubblico.registro, name="pub_registro"),
    # indicizzazione e anteprime (08 PUB-R63..R72, #30)
    path("robots.txt", I.robots_txt, name="robots"),
    path("sitemap.xml", I.sitemap_indice, name="sitemap"),
    path("sitemap-pagine.xml", I.sitemap_pagine, name="sitemap_pagine"),
    path("sitemap-<slug:sezione>-<int:n>.xml", I.sitemap_sezione, name="sitemap_sezione"),
    path("llms.txt", I.llms_txt, name="llms"),
    path("manifest.webmanifest", I.manifest, name="manifest"),
    path("og/sito.png", I.og_immagine, name="og_sito"),
    path("og/campagne.png", I.og_immagine, {"tipo": "campagne"}, name="og_campagne"),
    path("og/<slug:tipo>/<str:codice>.png", I.og_immagine, name="og"),
    path("og/documento/<str:codice>/<int:did>.png", I.og_immagine, {"tipo": "documento"}, name="og_documento"),
]
