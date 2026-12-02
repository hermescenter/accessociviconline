---
title: "Specifica tecnica 10: profilo, documenti e parti mancanti"
description: "Profilo utente, uso di più caselle PEC, documenti per tipo di rapporto, PDF unico con anteprima e approvazione, correzioni della mappatura, moduli degli enti, invito a pubblicare, statistiche aggregate, download delle pratiche private, registrazione e abusi, parametri per ente nelle API."
---

# 10. Profilo, documenti e parti mancanti

**Versione 0.12 (2/12/2026), bozza rivista; § 4 attuato in M3.** Questa sezione copre le lacune trovate nella revisione delle sezioni 01-09. Le tabelle seguono le convenzioni di [01 § 1](01-dominio-dati.md#1-convenzioni) e fanno parte dello stesso schema. Ciò che non è verificato è marcato **[da verificare]**; ciò che spetta a Fabio è marcato **[decisione di Fabio D-nn]** (elenco in [index § 6](index.md#6-decisioni-aperte-per-fabio)).

## 1. Profilo utente

```sql
CREATE TABLE profilo (
  utente_id     INTEGER PRIMARY KEY REFERENCES utente(id),
  lingua        TEXT NOT NULL DEFAULT 'it' CHECK (lingua IN ('it')),   -- v1 solo italiano; il campo c'è per non migrare dopo
  ore_silenziose TEXT NOT NULL DEFAULT '22:00-07:00',                 -- 08 NOT-R05
  termini_versione TEXT NOT NULL,                                     -- versione dei termini d'uso accettata (§ 9)
  termini_accettati_il TEXT NOT NULL,
  verificato_il TEXT                                                  -- email confermata (§ 9)
);
```

- **PRF-R01** Le preferenze di notifica (canale, ambito, frequenza) sono le righe di `iscrizione_notifica` (08 § 2); il profilo non le duplica. Default alla registrazione: `revisioni` e `anomalie` su `email`, `subito`; pratiche proprie su `email`, `quotidiano`.
- **PRF-R02** Collegamento a Telegram: dal profilo si genera un codice monouso (`collegamento_telegram.token`, validità 15 minuti); l'utente scrive `/start <codice>` al bot; il bot salva `chat_id`. Scollegare cancella la riga. Esempio: codice `K7Q2-9MWD`, scade alle 10:15.
- **PRF-R03** Pagine dell'utente (autenticate, mai pubbliche):

| pagina | contenuto |
|---|---|
| `/io/pratiche/` | le mie pratiche (filtri: stato, ente, scadenza più vicina) |
| `/io/campagne/` | campagne che possiedo, con stato e numeri |
| `/io/richiedenti/` | richiedenti che gestisco, documenti e scadenze (§ 3) |
| `/io/caselle/` | caselle PEC che posso usare e loro stato (§ 2) |
| `/io/notifiche/` | iscrizioni, Telegram, ore silenziose |
| `/io/esporta/` | esportazione dei miei dati (§ 10, art. 20 GDPR) |
| `/io/token/` | token API e MCP personali (07 § 5.1, 13 MCP-R13) |
| `/io/richiedenti/<id>/firma/` | firma autografa in immagine: carica foto, genera o disegna, anteprima, conferma, revoca (§ 1bis, 14 § 3.9) |

## 1bis. Profilo del richiedente: dati e firma

Il **richiedente** (01 § 5) ha un profilo che serve a comporre i PDF. Dati, dove stanno e chi li vede:

| dato | dove (01) | protezione | pubblico | usato in |
|---|---|---|---|---|
| nome, cognome, codice fiscale | `richiedente` | permessi di `dati.db` (`0600`) | mai | PDF, intestazione |
| denominazione (persona giuridica) | `richiedente` | permessi di `dati.db` | solo se la campagna è pubblica (08) | PDF, pagine pubbliche |
| domicilio digitale (PEC) | `richiedente` | permessi di `dati.db` (`0600`) | mai | PEC-R08 |
| documento d'identità | `documento_richiedente` (§ 3) | blob privato `0600` | mai | allegato al PDF |
| delega, visura | `documento_richiedente` (§ 3) | blob privato `0600` | mai | allegato al PDF |
| **firma autografa in immagine** | `firma_autografa` (01 RICH-R21, 14 FIR-R10) | blob privato `0600` | **mai** | richiesta, sollecito, riesame, segnalazione |

- **PRF-R04** Firma, tre modi (14 § 3.9, FIR-R26): 1) **foto** (JPEG/PNG; HEIC solo con l'extra `aco[heic]` (pillow-heif), altrimenti messaggio «esporta in JPEG», 14 FIR-R01) della firma su carta bianca, che Pillow raddrizza, ritaglia, rende trasparente e colora (14 § 3.2); 2) **genera** da nome e cognome con un font calligrafico OFL e anteprima animata a tratto di penna (FIR-R28..R30), con l'avvertenza legale di FIR-R27 sempre visibile [da verificare con revisione legale]; 3) **disegna** a mano libera con signature_pad (FIR-R31). L'utente conferma l'anteprima. Una sola firma attiva per richiedente; sostituirla revoca la precedente (14 § 3.8). Il file sta nell'archivio come blob privato `0600`, non cifrato (decisione J; 14 FIR-R09, 12 LOC-R20): non esiste una cartella `privato/`.
- **PRF-R05** La procedura guidata di primo avvio (12 § 3) chiede la firma dopo anagrafica e documenti; si può saltare e aggiungere dopo.
- **PRF-R06** La firma non è mai restituita da API o MCP, mai inviata a un LLM, mai nei log (14 FIR-R11).

## 2. Più caselle PEC

Una casella appartiene a un richiedente (01 § 5.2), ma può essere **usata** da altri richiedenti e utenti autorizzati.

```sql
CREATE TABLE casella_autorizzazione (
  id             INTEGER PRIMARY KEY,
  casella_id     INTEGER NOT NULL REFERENCES casella_pec(id),
  richiedente_id INTEGER NOT NULL REFERENCES richiedente(id),  -- per conto di chi si può inviare
  utente_id      INTEGER NOT NULL REFERENCES utente(id),       -- chi può usarla
  concessa_da    INTEGER NOT NULL REFERENCES utente(id),
  valida_dal TEXT NOT NULL, valida_al TEXT,
  UNIQUE (casella_id, richiedente_id, utente_id)
);
```

- **CAS-R01** Una pratica può partire da una casella solo se esiste un'autorizzazione valida per (casella, richiedente della pratica, utente che approva). Il titolare della casella ha l'autorizzazione implicita.
- **CAS-R02** Scelta della casella: per la pratica singola la sceglie l'utente fra quelle autorizzate (predefinita: la prima `attiva`); per le campagne la sceglie lo scheduler fra le caselle della campagna con più capacità residua (09 CFG-R04). La scelta si fissa in `pratica.casella_id` **al primo invio** e non cambia più.
- **CAS-R03** Tutti i seguiti (sollecito, riesame, riformulazione) partono dalla **stessa** casella del primo invio: l'ente risponde lì e il richiedente resta riconoscibile. Se quella casella è `dismessa`, il seguito parte da un'altra casella autorizzata con una frase nel PDF («le comunicazioni successive vanno a …») e un evento `pratica.casella_cambiata`.
- **CAS-R04** `aco-imap` legge **tutte le caselle non dismesse da meno di 180 giorni** [proposta]. Una casella dismessa resta in lettura finché ha pratiche aperte; la dismissione è bloccata se il segreto non è più leggibile e ci sono pratiche aperte (allarme).
- **CAS-R05** Casella condivisa da più richiedenti (es. associazione con più soci richiedenti): ammessa solo se nel PDF compare il richiedente formale e la casella non è il suo domicilio digitale; allora vale la regola di invio di 14 FIR-R17 (prevalente su 02 PEC-R08): firma in immagine **e** copia del documento d'identità, oppure PDF firmato digitalmente PAdES. Il nome del richiedente sta nell'oggetto del PDF, non nell'oggetto della PEC.
- **CAS-R06** Ogni casella ha i propri limiti di invio (`max_per_minuto`, `max_per_ora`, `max_per_giorno`, 01 `casella_pec`), modificabili dal titolare in `/io/caselle/`. Una casella usata da più richiedenti o campagne ha **un solo** insieme di limiti: i contatori sono per casella, non per chi la usa (il fornitore vede la casella).
- **CAS-R07** Superamento dei limiti del fornitore (02 § 5.3): la pagina `/io/caselle/` mostra lo stato (`attiva`, `in pausa fino alle …`, `sospesa` con il motivo, 02 § 4.2), l'ultimo errore del server con codice e testo, gli invii dell'ultimo minuto/ora/giorno e, dopo 3 pause in un giorno, la proposta di abbassare i limiti (02 PEC-R18d) con un pulsante per accettarla.
- **CAS-R08** Quando una casella è in pausa, CAS-R02 sceglie per le campagne un'altra casella della campagna con capacità residua; le pratiche già partite non cambiano casella (CAS-R03): i loro seguiti aspettano la fine della pausa, e se un termine di legge (es. riesame) scadrebbe durante l'attesa si avvisa il titolare.

## 3. Richiedenti: documenti per tipo di rapporto

- **RAP-R01** Documenti richiesti per ogni rapporto con una persona giuridica [da verificare con la revisione legale]:

| rapporto | documento della persona fisica | documento della persona giuridica | frase nel PDF |
|---|---|---|---|
| `legale_rappresentante` | identità | visura camerale (o statuto per gli enti non iscritti) | «in qualità di legale rappresentante di …» |
| `delegato` | identità | delega firmata dal legale rappresentante + identità del delegante | «in qualità di delegato di …, giusta delega del …» |
| `socio` | identità | delega (il socio non rappresenta da solo la società) | «in qualità di delegato di …» |
| `dipendente` | identità | delega | «in qualità di delegato di …» |

In pratica `socio` e `dipendente` agiscono come delegati: il rapporto resta registrato per sapere chi è la persona, ma il PDF usa la formula della delega.

- **RAP-R02** Scadenze: documento d'identità alla data indicata; visura con età massima **6 mesi** [proposta, da verificare]; delega alla data `valido_al` se indicata, altrimenti 12 mesi [proposta]. Lo scheduler blocca l'invio con un documento scaduto (estende 01 RICH-R02) e manda una notifica 30 e 7 giorni prima della scadenza.
- **RAP-R03** Caricamento: modulo web con tipo, scadenza, file (PDF, JPG, PNG; massimo 10 MB); il file si salva come blob privato `0600`, non cifrato (01 GDPR-R01, decisione J) e si mostra solo un'anteprima a bassa risoluzione al proprietario. Il tipo MIME si controlla con la libreria standard di Python (firma iniziale del file, come nel registro 0.2 di 01), senza `python-magic`.
- **RAP-R04** Persona giuridica senza persona fisica attiva collegata: non può creare pratiche.
- **RAP-R05** Configurazione di un'organizzazione richiedente (per esempio un'associazione nella persona del legale rappresentante): (1) la persona fisica con documento d'identità e firma (procedura guidata o `aco richiedente crea` e `aco richiedente documento`); (2) l'organizzazione e il rapporto, dal passo «organizzazione» della procedura guidata o con `aco richiedente organizzazione --denominazione … --codice-fiscale … --sede … [--rapporto legale_rappresentante] [--documento visura.pdf]`; (3) la casella PEC **dell'organizzazione** con `aco casella aggiungi … --richiedente <codice fiscale dell'organizzazione>`; (4) la campagna con quella casella: il richiedente della campagna è il titolare della casella (CAS-R05). Il PDF dice «Il/la sottoscritto/a <persona>, … in qualità di legale rappresentante di <organizzazione>, C.F./P.IVA …, con sede in …», è firmato dalla persona fisica e allega il suo documento d'identità e la visura o lo statuto, se caricati. La frase segue il `rapporto` registrato (RAP-R01), non la presenza di un allegato: fino alla 0.9 un legale rappresentante con la visura caricata era scritto come «delegato». [da fare: la formula «giusta delega del …» per il delegato; le scadenze di RAP-R02]

## 4. PDF unico: composizione, anteprima, approvazione

- **PDF-R01** Ordine delle parti del PDF unico, sempre lo stesso:
  1. richiesta (dal template, [modello di richiesta](../legale/modello-richiesta.md)), con la firma autografa in immagine se presente;
  2. eventuale modulo dell'ente compilato (solo dalla fase 8, § 7);
  3. documento d'identità della persona fisica (se serve, 14 FIR-R17);
  4. delega o visura (se persona giuridica, § 3).
  Ogni parte inizia su una pagina nuova; la prima pagina riporta l'elenco degli allegati con il numero di pagina. Unione con **pypdf** [da verificare licenza BSD]. Limite: 5 parti e la dimensione massima della casella (02, `limite_mb_messaggio`).
- **PDF-R02** Pratica singola: l'utente vede l'**anteprima** del PDF (stesso file che partirà), può modificare solo le variabili del template (oggetto, documenti, periodo, finalità) e approva. Ogni modifica genera un nuovo PDF con nuovo sha256; l'approvazione (T01 di 03) riguarda lo sha256 mostrato. Se il testo esce dal template (testo libero aggiunto) la pratica va nella coda `bozze_legali`, che rivede il proprietario della campagna o, per la pratica singola, un `amministratore`.
- **PDF-R03** Firma: v1 con **firma autografa in immagine** apposta da fpdf2 in fondo alla richiesta, al sollecito, al riesame e alla segnalazione ANAC (14 § 3.5); la via valida è quella di 14 FIR-R17 (domicilio digitale iscritto, oppure firma in immagine **e** copia del documento, oppure PAdES): la firma in immagine si aggiunge e non sostituisce il documento. Firma digitale PAdES con **pyHanko** nell'extra `[firma-digitale]`, fuori dall'MVP.

## 5. Invito a pubblicare

L'invito a pubblicare era **dentro la richiesta** nel modello v1 («Si invita inoltre codesta amministrazione… a pubblicare i documenti sul proprio sito»); il modello v2 (modello di richiesta 0.2, 17 CAT-R22) non lo contiene più e dice solo che, se un documento è già pubblicato, basta il link [proposta per Fabio: rimetterlo nella v3 o lasciarlo al solo seguito]. Qui si aggiunge il seguito.

- **INV-R01** Dopo T12 (`accolta`/`parziale` con documenti inviati per PEC, non come link), la piattaforma propone un **messaggio di invito**: ringrazia, chiede di pubblicare i documenti in Amministrazione trasparente (o nella sezione del d.lgs. 33/2013 pertinente) e di comunicare il link. Template `invito_pubblicazione`, approvato da un `amministratore`.
- **INV-R02** Non parte mai da solo: l'utente (o il proprietario della campagna, in blocco come WF-R09) lo approva. È un **seguito** della pratica: non consuma lo slot «1 richiesta ogni N giorni per ente» (01 § 6, LIM-R04) ma rispetta finestra oraria, limiti della casella e, se acceso, il limite per dominio (04 LIM-05, disattivo di default).
- **INV-R03** Stato: la pratica resta `chiusa` (esito invariato); si registra l'evento `invito.inviato`. Se arriva un link, l'evento `invito.pubblicato` con URL e sha256 della pagina; se dopo 60 giorni non arriva nulla, `invito.senza_seguito`. Nessun sollecito, nessuna escalation.
- **INV-R04** Massimo **un** invito per pratica [decisione di Fabio D-04: se farlo anche quando l'ente risponde con un link, per chiedere di spostarlo in AT].

## 6. Mappatura: correzioni degli utenti e storico dei moduli

```sql
CREATE TABLE correzione_mappatura (
  id INTEGER PRIMARY KEY,
  ente_id INTEGER NOT NULL REFERENCES ente(id),
  campo TEXT NOT NULL,                -- 'pec_ufficio', 'url_modulo', 'rpct', ...
  valore_proposto TEXT NOT NULL,
  url_prova TEXT, blob_prova TEXT REFERENCES blob(sha256),
  proposta_da INTEGER NOT NULL REFERENCES utente(id),
  stato TEXT NOT NULL DEFAULT 'aperta' CHECK (stato IN ('aperta','accolta','respinta')),
  deciso_da INTEGER REFERENCES utente(id), motivazione TEXT,
  creata_il TEXT NOT NULL
);
CREATE TABLE modulo_ente_versione (
  id INTEGER PRIMARY KEY,
  ente_id INTEGER NOT NULL REFERENCES ente(id),
  url TEXT NOT NULL, blob_sha256 TEXT NOT NULL REFERENCES blob(sha256),
  visto_dal TEXT NOT NULL, visto_al TEXT,         -- prima e ultima visita con questo sha256
  campi TEXT CHECK (campi IS NULL OR json_valid(campi)),   -- § 7
  UNIQUE (ente_id, blob_sha256)
);
```

- **MAP-R01** Chiunque abbia un account può segnalare un dato sbagliato (link «segnala un errore» sulla pagina dell'ente), con una prova (URL o file). La segnalazione entra nella coda `mappatura_enti` (08 § 8.1). Un `amministratore` (i dati dell'ente sono condivisi da tutti) la accoglie o la respinge con motivazione; se accolta diventa un valore con `fonte=correzione_manuale`, che vince sulle altre fonti (06 ENT-R54).
- **MAP-R02** Limite anti-abuso: 20 segnalazioni al giorno per utente [proposta].
- **MAP-R03** Ogni versione di un modulo resta (content-addressed); la pagina dell'ente mostra lo storico con le date. Una pratica cita sempre lo sha256 della versione vista.

## 7. Moduli degli enti: uso futuro (fase 8)

- **MOD-R01** Rappresentazione: `modulo_ente_versione.campi` è un JSON con `{"tipo":"pdf_acroform"|"pdf_piatto"|"docx"|"online", "campi":[{"nome","etichetta","tipo":"testo|data|scelta|firma","obbligatorio","mappa_a":"richiedente.nome|..."}]}`. I campi AcroForm si leggono con pypdf; i PDF piatti e i DOCX richiedono una mappatura manuale.
- **MOD-R02** Criterio: si usa il modulo dell'ente solo se (a) è `pdf_acroform` o ha una mappatura revisionata, (b) tutti i campi obbligatori sono mappati, (c) un `amministratore` ha approvato quella versione. Altrimenti si usa il nostro modello e si cita il modulo (06 ENT-R32). Il modulo online non si usa mai in automatico.
- **MOD-R03** Il modulo compilato si mette **in aggiunta** alla nostra richiesta, come parte 2 del PDF unico (PDF-R01), mai al posto suo.

## 8. Statistiche per campagne grandi

```sql
CREATE TABLE statistica_campagna (
  campagna_id INTEGER NOT NULL REFERENCES campagna(id),
  chiave TEXT NOT NULL,        -- 'stato:in_attesa_risposta', 'esito:accolta', 'regione:LAZ:esito:silenzio', 'giorni_risposta:p50'
  valore REAL NOT NULL,
  ultimo_evento_id INTEGER NOT NULL,   -- fino a quale evento è calcolata
  calcolata_il TEXT NOT NULL,
  PRIMARY KEY (campagna_id, chiave)
);
```

- **STA-R01** Gli indicatori delle dashboard si leggono da `statistica_campagna`, ricalcolata ogni 10 minuti solo per le campagne con eventi nuovi (09 ARC-R20). È una cache ricostruibile da `evento` e `pratica` (`aco statistiche ricostruisci`), non una fonte: un test confronta i valori con le query dirette.
- **STA-R02** Tempi di risposta richiesti, con 50.000 pratiche e 500.000 eventi: pagina della dashboard < 300 ms dal server; ricalcolo completo di una campagna < 30 s [obiettivo, da misurare in 09 TST-R09].
- **STA-R03** Statistiche trasversali (pagina `/statistiche/`): per ente, categoria IPA e regione, su tutte le campagne pubbliche: numero di pratiche, % risposte entro 30 giorni, mediana dei giorni, % silenzi. Stesse regole di 08 PUB-R06 (solo numeri, minimo 5 pratiche chiuse, n sempre visibile).

## 9. Registrazione, abusi, termini d'uso, email

- **ACC-R01** Registrazione con email e conferma (link monouso, 24 h), con `django-allauth` [da verificare la licenza MIT]. Account nuovo = ruolo `utente`: può creare pratiche singole (massimo 10 pratiche al mese [proposta]) e campagne private o pubbliche (ACC-R02).
- **ACC-R02** **Qualunque utente** può creare una campagna pubblica (decisione di Fabio D-11, 1/12/2026), senza approvazione preventiva. Chi crea la campagna ne è il proprietario e fa le revisioni (07 § 5.2). Condizioni: un richiedente con documento valido, prova a secco degli ultimi 7 giorni. I limiti di invio (01 LIM-R02, 04 § 1) valgono uguali per tutti. L'`amministratore` interviene solo dopo, per abuso (ACC-R03).
- **ACC-R03** Abusi: un `amministratore` può sospendere un account (tutte le sue pratiche non inviate si fermano, i seguiti di legge continuano). Segnali automatici in coda `anomalie`: tasso di dinieghi per irragionevolezza > 2 % (04 SCH-R40), testo libero con insulti o dati personali di terzi (filtro a parole chiave + revisione).
- **ACC-R04** Termini d'uso versionati (`docs/termini.md`), accettati alla registrazione e a ogni nuova versione; testo [da scrivere con la revisione legale].
- **ACC-R05** Email non PEC: solo per notifiche e conferme, da un server SMTP normale configurato in `aco.toml` (`[email]`), con `django.core.mail`. Mai per comunicare con gli enti (solo PEC), mai con allegati, contenuti come 08 NOT-R07.

## 10. Download per l'utente (pratiche private)

- **DLP-R01** Da ogni pratica, e in blocco da `/io/esporta/`, l'utente scarica uno ZIP con: `richiesta.pdf`, ogni `.eml` inviato e ricevuto (originali, byte per byte), le ricevute PEC con `daticert.xml`, i documenti ricevuti, `eventi.jsonl` della pratica e `manifest.json` con sha256 di ogni file. Serve come prova in un ricorso.
- **DLP-R02** Lo ZIP si genera in un task huey e resta scaricabile 7 giorni; il link è autenticato. Contiene dati personali: mai in cache pubblica.

## 11. API: parametri per ente (es. CIG)

- **EXT-R01** Nelle campagne ogni riga (ente) può avere **variabili proprie** (01 `pratica.variabili`): l'API privata accetta `POST /api/v1/campagne/{codice}/righe` con `{"codice_ipa":"c_h501","variabili":{"cig":["1234567890","ABCDEF1234"],"anno":2025},"rif_esterno":"spesaict-…"}`. Lo schema delle variabili è un JSON Schema per campagna, validato con `jsonschema`; il template le usa nell'elenco dei documenti.
- **EXT-R02** `rif_esterno` è il riferimento del cliente, restituito in ogni webhook e in `GET /api/v1/pratiche/{codice}`.
- **EXT-R03** Mappatura delle risposte: ogni `documento_ricevuto` può essere collegato a uno dei valori delle variabili (es. un CIG) dall'LLM (campo aggiuntivo `riferimenti_variabili` nell'output 05, con citazione obbligatoria come LLM-R20) o da un revisore. L'API restituisce `{"cig":"1234567890","documenti":[{"sha256":"…","tipo":"contratto"}],"stato":"ricevuto|negato|non_detenuto|mancante"}`. Un CIG senza documento collegato resta `mancante`, mai dedotto.

## 12. Criteri di accettazione

1. Utente con due caselle autorizzate: la pratica fissa la casella al primo invio; il sollecito parte dalla stessa; una risposta arrivata su una casella dismessa 30 giorni prima viene letta e collegata.
2. Delegato con delega scaduta ieri: invio bloccato, evento `invio.rinviato` con motivo `DOCUMENTO_SCADUTO`, notifica.
3. PDF unico per persona giuridica: 3 parti nell'ordine di PDF-R01, prima pagina con elenco allegati; sha256 dell'anteprima = sha256 inviato.
4. Invito a pubblicare: non parte senza approvazione; non crea righe in `slot_invio`.
5. Dashboard di una campagna con 50.000 pratiche sotto 300 ms; `aco statistiche ricostruisci` dà gli stessi valori della cache.
6. ZIP di una pratica: ogni sha256 in `manifest.json` corrisponde al file.
7. Campagna con variabili `cig`: una riga senza `cig` valido secondo lo schema è rifiutata con errore 422.
8. Account qualunque che crea una campagna pubblica: creata senza approvazione (decisione E, D-11; ACC-R02, 07 § 5.2); il creatore ne è proprietario e fa le revisioni; gli invii restano soggetti ai limiti di 01 § 6.
9. Richiedente con firma attiva: il PDF di richiesta, sollecito, riesame e segnalazione contiene l'immagine; la versione pubblica (08) no; la pagina `/io/richiedenti/<id>/firma/` non è raggiungibile da altri utenti (403).
10. In modalità locale (12) i passi 1-9 funzionano senza servizi esterni.

## Registro delle revisioni

- **0.12 (2/12/2026).** INV-R02: limite per dominio disattivo di default (04 LIM-05 0.10, decisione di Fabio del 2/12/2026).
- **0.11 (2/12/2026).** INV-R02: limite per dominio solo se acceso (04 LIM-05; dalla correzione 04 0.9 acceso a 3 di default, toglierlo è una proposta in attesa di Fabio).
- **0.10 (2/12/2026).** RAP-R05: come si configura un'organizzazione richiedente con il legale rappresentante; nuovo comando `aco richiedente organizzazione` (stesso modulo della procedura guidata); la frase del PDF segue il `rapporto` registrato. Nella CLI un codice fiscale numerico di 11 cifre (persona giuridica) si cerca prima come codice fiscale e poi come id. PDF-R01: nuove pratiche generalizzate con il modello v3 (17 CAT-R23).
- **0.9 (2/12/2026, spec 17).** PDF-R01: la richiesta generalizzata nuova usa il modello v2 (modello di richiesta 0.2), le pratiche esistenti restano sulla v1; § 5 annota che la v2 non contiene più l'invito a pubblicare.

- **0.6 (2/12/2026, #14).** § 10 attuato per la singola pratica: `aco pratica zip <codice>` (file `0600` in `<dati>/esportazioni/`) e `/io/pratiche/<codice>/zip/` (solo titolare, `Cache-Control: no-store`) con `richiesta.pdf`, `.eml` inviati e ricevuti byte per byte, ricevute con `daticert.xml`, documenti ricevuti, link, `eventi.jsonl` con gli hash della catena e `manifest.json` con gli sha256; zipfile della libreria standard, date fisse; evento `pratica.esportata`. **Scostamento da DLP-R02** [proposta per Fabio]: lo ZIP si genera alla richiesta, non in un task huey con link valido 7 giorni (una pratica pesa pochi MB); l'esportazione in blocco da `/io/esporta/` resta da fare. CLI per richiedenti e caselle (§ 1bis, § 2): `aco richiedente crea|elenco|documento`, `aco casella aggiungi|modifica|dismetti`, con la validazione dei moduli della web e la password mai da argomento.
- **0.7 (2/12/2026, revisione di #14).** ZIP della pratica (DLP-R01/R02). Dalla CLI il file nasce già `0600` (`os.open` con `O_EXCL`, senza la finestra dell'umask). La copia predefinita in `<dati>/esportazioni/` (cartella `0700`) si sostituisce in modo atomico e le copie con più di 7 giorni si cancellano a ogni esportazione. Con `--out` un file già esistente non viene mai sovrascritto e un percorso fuori dalla cartella dati produce un avviso. Nella web lo ZIP si scarica con un POST con CSRF: un GET risponde 405 e un prefetch non scrive l'evento `pratica.esportata`. Un utente diverso dal titolare riceve 404, provato da test. `eventi.jsonl` usa `eventi.campi()`, che è pubblica, e include anche gli eventi PEC senza pratica legati a un suo messaggio (`dati.messaggio_id`). Un test prova «stesso contenuto, stesso ZIP» confrontando gli sha256. **Accesso dalla CLI:** la CLI agisce come `utente:cli` e non controlla il titolare della pratica. Chi ha la shell dell'istanza e la cartella dati può già leggere tutto l'archivio, quindi `aco pratica zip` esporta qualunque pratica: è lo stesso confine di fiducia di 09 (installazione per un solo operatore), e per questo DLP-R02 vale per la web e per l'API, non per la shell.
- **0.8 (2/12/2026, #14).** Esportazione in blocco (DLP-R01): `/io/esporta/` (GET mostra quante pratiche, POST con CSRF scarica) e `aco pratica zip --tutte [--utente <email>]`. Una cartella per pratica, identica allo ZIP singolo (stessa funzione), più un `manifest.json` generale con lo sha256 del manifest di ogni pratica; evento `pratica.esportata` con `blocco: true` per ogni pratica. Lo ZIP si scrive a pezzi in un file temporaneo anonimo nella cartella dati (`<dati>/esportazioni/`, `0600`, cancellato alla chiusura), non in memoria; `Cache-Control: no-store`. Dalla web solo le pratiche proprie o delle proprie campagne. **DLP-R02 resta aperta** [decisione di Fabio, D-23]: generazione alla richiesta invece del task huey con link di 7 giorni.
- **0.5 (1/12/2026).** § 4 attuato (M3): PDF unico con fpdf2 da template Jinja2 versionati nel pacchetto (`aco/pratiche/modelli/<tipo>-v<n>.j2`, registrati in `template_versione` con il corpo come blob; un file cambiato senza nuova versione blocca la generazione, TPL-R01), parti nell'ordine di PDF-R01 unite con pypdf, elenco degli allegati con il numero di pagina nella prima parte, piè di pagina con codice pratica, modello e sha256 del testo; lo sha256 del PDF sta nella pratica (`pdf_blob`) e negli eventi `pdf.generato` e `pratica.stato_cambiato` (T01). Anteprima = file inviato (criterio 3, provato). Font del testo: Titillium Web (OFL, incluso). Manca: coda `bozze_legali` per testo libero (PDF-R02), parte 2 (moduli degli enti), limite di dimensione.
- **0.4 (1/12/2026).** Ruoli solo `utente`/`amministratore` scritti nelle regole (PRF-R03, PDF-R02, INV-R01/R02, MAP-R01 all'amministratore, MOD-R02) e criterio 8 (decisione E, D-11); CAS-R05, PDF-R01, PDF-R03 rimandano a 14 FIR-R17; INV-R02 con slot «1 ogni N giorni» (decisione D); HEIC come 14 FIR-R01; RICH-R21; RAP-R03 senza python-magic. La 0.3 conteneva già ACC-R02 e la nota sui ruoli (decisione E).
- **0.3 (1/12/2026).** PRF-R04: tre modi per la firma (foto, generata, disegnata) e avvertenza legale, dal generatore di 14 § 3.9 (decisione B); firma nell'archivio cifrato, niente `privato/` (decisione F). [superato dalla decisione J del 1/12/2026: nessuna cifratura]
- **0.2 (1/12/2026).** Allineata a 11-14: § 1bis profilo e firma, PDF-R03 con firma in immagine, token MCP, criteri 9-10.
- **0.1 (1/12/2026).** Prima stesura, dalle lacune A1-A6, A8, A10-A12, A15 della revisione delle sezioni 01-09.

## Allineamento alle decisioni del 1/12/2026

Decisioni di Fabio del 1/12/2026 (`DECISIONI.md`): costruzione da zero con design nostro ([perché](../perche-da-zero.md)), riuso massimo di librerie ([11](11-componenti-riusati.md)), uso anche locale e leggero ([12](12-locale-desktop.md)), interfaccia MCP ([13](13-mcp.md)), firma autografa in immagine ([14](14-firma-autografa.md)). In caso di conflitto sulle **librerie** vale la 11; sulla **modalità locale** la 12; su **MCP** la 13; sulla **firma** la 14.

**Ruoli (decisione E del 1/12/2026).** Esistono solo `utente` e `amministratore` (01 § 2, 07 § 5.2). Le regole sono scritte con questi due ruoli; i dati condivisi (mappatura enti, moduli, template comuni) li decide l'`amministratore`, le campagne il loro proprietario.

- **0.5 (1/12/2026) (decisioni H e I di Fabio, 1/12/2026).** CAS-R06-R08: limiti per casella configurabili e unici per casella, stato e proposta di riduzione in `/io/caselle/`, scelta di un'altra casella in pausa (rimando a 02 § 5.3 per errori 4xx/5xx, ritardo, ripresa, metriche).

- **Revisione 1/12/2026 (decisioni G e J).** Tabella del profilo: colonna «cifrato» sostituita da «protezione» (permessi dei file, nessuna cifratura: decisione J); ACC-R02 senza 2FA (decisione G).
