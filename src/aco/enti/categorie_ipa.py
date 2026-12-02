# SPDX-License-Identifier: AGPL-3.0-or-later
"""Categorie degli enti IndicePA (codice, nome, tipologia), copiate dal file open data «categorie-enti.xlsx»
(dataset 1c7034cd-…, sha256 52e7057ef89b211665ebba009cc18d4ef7431e3acb724ad44262957ac53190ab, scaricato nel
mirror di analisi-spesa-ict, letto il 2/12/2026). Servono a «amministrazioni.txt», che porta la categoria solo
in parole: tipologia_istat = Nome_categoria, tipologia_amm = Tipologia_categoria (spec 06 § 2, issue #13).
"""
CATEGORIE = [
    ("C17", "Enti di Previdenza ed Assistenza Sociale in Conto Economico Consolidato privati",
     "Enti Nazionali di Previdenza ed Assistenza Sociale in Conto Economico Consolidato"),
    ("C16", "Enti di Previdenza ed Assistenza Sociale in Conto Economico Consolidato pubblici",
     "Enti Nazionali di Previdenza ed Assistenza Sociale in Conto Economico Consolidato"),
    ("L37", "Gestori di Pubblici Servizi", "Gestori di Pubblici Servizi"),
    ("SAG", "Stazioni Appaltanti Gestori di Pubblici Servizi", "Gestori di Pubblici Servizi"),
    ("L10", "Agenzie ed Enti per il Turismo", "Pubbliche Amministrazioni"),
    ("L19", "Agenzie ed Enti Regionali del Lavoro", "Pubbliche Amministrazioni"),
    ("L13", "Agenzie ed Enti Regionali di Sviluppo Agricolo", "Pubbliche Amministrazioni"),
    ("L2", "Agenzie ed Enti Regionali per la Formazione, la Ricerca e l'Ambiente", "Pubbliche Amministrazioni"),
    ("C10", "Agenzie Fiscali", "Pubbliche Amministrazioni"),
    ("L20", "Agenzie Regionali e Provinciale per la Rappresentanza Negoziale", "Pubbliche Amministrazioni"),
    ("L21", "Agenzie Regionali per le Erogazioni in Agricoltura", "Pubbliche Amministrazioni"),
    ("L22", "Agenzie Regionali Sanitarie", "Pubbliche Amministrazioni"),
    ("L15", "Agenzie, Enti e Consorzi Pubblici per il Diritto allo Studio Universitario", "Pubbliche Amministrazioni"),
    ("L1", "Altri Enti Locali", "Pubbliche Amministrazioni"),
    ("C13", "Automobile Club Federati ACI", "Pubbliche Amministrazioni"),
    ("C5", "Autorita' Amministrative Indipendenti", "Pubbliche Amministrazioni"),
    ("L40", "Autorita' di Bacino", "Pubbliche Amministrazioni"),
    ("L11", "Autorita' Portuali", "Pubbliche Amministrazioni"),
    ("L39", "Aziende e Consorzi Pubblici Territoriali per l'Edilizia Residenziale", "Pubbliche Amministrazioni"),
    ("L46", "Aziende ed Amministrazioni dello Stato ad Ordinamento Autonomo", "Pubbliche Amministrazioni"),
    ("L8", "Aziende Ospedaliere, Aziende Ospedaliere Universitarie, Policlinici e Istituti di Ricovero e Cura a "
           "Carattere Scientifico Pubblici", "Pubbliche Amministrazioni"),
    ("L34", "Aziende Pubbliche di Servizi alla Persona", "Pubbliche Amministrazioni"),
    ("L7", "Aziende Sanitarie Locali", "Pubbliche Amministrazioni"),
    ("L35", "Camere di Commercio, Industria, Artigianato e Agricoltura e loro Unioni Regionali",
     "Pubbliche Amministrazioni"),
    ("L45", "Citta' Metropolitane", "Pubbliche Amministrazioni"),
    ("L47", "Commissari Straordinari Governativi", "Pubbliche Amministrazioni"),
    ("L6", "Comuni e loro Consorzi e Associazioni", "Pubbliche Amministrazioni"),
    ("L12", "Comunita' Montane e loro Consorzi e Associazioni", "Pubbliche Amministrazioni"),
    ("L24", "Consorzi di Bacino Imbrifero Montano", "Pubbliche Amministrazioni"),
    ("L28", "Consorzi Interuniversitari di Ricerca", "Pubbliche Amministrazioni"),
    ("L42", "Consorzi per l'Area di Sviluppo Industriale", "Pubbliche Amministrazioni"),
    ("L36", "Consorzi tra Amministrazioni Locali", "Pubbliche Amministrazioni"),
    ("L44", "Enti di Regolazione dei Servizi Idrici e o dei Rifiuti", "Pubbliche Amministrazioni"),
    ("C8", "Enti e Istituzioni di Ricerca Pubblici", "Pubbliche Amministrazioni"),
    ("C3", "Enti Pubblici Non Economici", "Pubbliche Amministrazioni"),
    ("C7", "Enti Pubblici Produttori di Servizi Assistenziali, Ricreativi e Culturali", "Pubbliche Amministrazioni"),
    ("C14", "Federazioni Nazionali, Ordini, Collegi e Consigli Professionali", "Pubbliche Amministrazioni"),
    ("L16", "Fondazioni Lirico, Sinfoniche", "Pubbliche Amministrazioni"),
    ("C11", "Forze di Polizia ad Ordinamento Civile e Militare per la Tutela dell'Ordine e della Sicurezza "
            "Pubblica", "Pubbliche Amministrazioni"),
    ("L33", "Istituti di Istruzione Statale di Ogni Ordine e Grado", "Pubbliche Amministrazioni"),
    ("C12", "Istituti Zooprofilattici Sperimentali", "Pubbliche Amministrazioni"),
    ("L43", "Istituzioni per l'Alta Formazione Artistica, Musicale e Coreutica - AFAM", "Pubbliche Amministrazioni"),
    ("C2", "Organi Costituzionali e di Rilievo Costituzionale", "Pubbliche Amministrazioni"),
    ("L38", "Parchi Nazionali, Consorzi e Enti Gestori di Parchi e Aree Naturali Protette",
     "Pubbliche Amministrazioni"),
    ("C1", "Presidenza del Consiglio dei Ministri, Ministeri e Avvocatura dello Stato", "Pubbliche Amministrazioni"),
    ("L5", "Province e loro Consorzi e Associazioni", "Pubbliche Amministrazioni"),
    ("L4", "Regioni, Province Autonome e loro Consorzi e Associazioni", "Pubbliche Amministrazioni"),
    ("L31", "Teatri Stabili ad Iniziativa Pubblica", "Pubbliche Amministrazioni"),
    ("L18", "Unioni di Comuni e loro Consorzi e Associazioni", "Pubbliche Amministrazioni"),
    ("L17", "Universita' e Istituti di Istruzione Universitaria Pubblici", "Pubbliche Amministrazioni"),
    ("S01G", "Gestori di Pubblici Servizi", "Societa' in Conto Economico Consolidato"),
    ("S01", "Societa' in Conto Economico Consolidato", "Societa' in Conto Economico Consolidato"),
    ("SA", "Stazioni Appaltanti", "Stazioni Appaltanti"),
]
# Il nome da solo è ambiguo solo per «Gestori di Pubblici Servizi» (L37 / S01G): decide la tipologia
PER_NOME_E_TIPOLOGIA = {(n, t): c for c, n, t in CATEGORIE}
NOMI = {c: n for c, n, _ in CATEGORIE}


def codice(nome: str, tipologia: str = "") -> str | None:
    """Codice di categoria da tipologia_istat (+ tipologia_amm); None se non riconosciuta."""
    nome, tipologia = (nome or "").strip(), (tipologia or "").strip()
    if (nome, tipologia) in PER_NOME_E_TIPOLOGIA:
        return PER_NOME_E_TIPOLOGIA[(nome, tipologia)]
    trovati = {c for (n, _), c in PER_NOME_E_TIPOLOGIA.items() if n == nome}
    return trovati.pop() if len(trovati) == 1 else None
