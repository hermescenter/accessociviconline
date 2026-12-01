---
title: "Specifica tecnica 10: profilo, documenti e parti mancanti"
description: "Profilo utente, uso di più caselle PEC, documenti per tipo di rapporto, PDF unico con anteprima e approvazione, correzioni della mappatura, moduli degli enti, invito a pubblicare, statistiche aggregate, download delle pratiche private, registrazione e abusi, parametri per ente nelle API."
---

# 10. Profilo, documenti e parti mancanti

**Versione 0.1 (1/12/2026), bozza per revisione.** Questa sezione copre le lacune trovate nella revisione delle sezioni 01-09. Le tabelle seguono le convenzioni di [01 § 1](01-dominio-dati.md#1-convenzioni) e fanno parte dello stesso schema. Ciò che non è verificato è marcato **[da verificare]**; ciò che spetta a Fabio è marcato **[decisione di Fabio D-nn]** (elenco in [index § 6](index.md#6-decisioni-aperte-per-fabio)).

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
| `/io/campagne/` | campagne in cui ho un ruolo, con stato e numeri |
| `/io/richiedenti/` | richiedenti che gestisco, documenti e scadenze (§ 3) |
| `/io/caselle/` | caselle PEC che posso usare e loro stato (§ 2) |
| `/io/notifiche/` | iscrizioni, Telegram, ore silenziose |
| `/io/esporta/` | esportazione dei miei dati (§ 10, art. 20 GDPR) |
| `/io/token/` | token API e MCP personali (07 § 5.1, 13 MCP-R13) |
| `/io/richiedenti/<id>/firma/` | firma autografa in immagine: carica, anteprima, conferma, revoca (§ 1bis, 14) |

## 1bis. Profilo del richiedente: dati e firma

Il **richiedente** (01 § 5) ha un profilo che serve a comporre i PDF. Dati, dove stanno e chi li vede:

| dato | dove (01) | cifrato | pubblico | usato in |
|---|---|---|---|---|
| nome, cognome, codice fiscale | `richiedente` | sì | mai | PDF, intestazione |
| denominazione (persona giuridica) | `richiedente` | no | solo se la campagna è pubblica (08) | PDF, pagine pubbliche |
| domicilio digitale (PEC) | `richiedente` | sì | mai | PEC-R08 |
| documento d'identità | `documento_richiedente` (§ 3) | sì | mai | allegato al PDF |
| delega, visura | `documento_richiedente` (§ 3) | sì | mai | allegato al PDF |
| **firma autografa in immagine** | `firma_autografa` (01 RICH-R20, 14 FIR-R10) | sì | **mai** | richiesta, sollecito, riesame, segnalazione |

- **PRF-R04** Firma: si carica una foto (JPEG/PNG/HEIC [da verificare HEIC senza dipendenze]) della firma su carta bianca; Pillow raddrizza, ritaglia, rende trasparente lo sfondo e colora l'inchiostro (14 § 3.2); l'utente conferma l'anteprima. Una sola firma attiva per richiedente; sostituirla revoca la precedente (14 § 3.8).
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
- **CAS-R05** Casella condivisa da più richiedenti (es. associazione con più soci richiedenti): ammessa solo se nel PDF compare il richiedente formale e la casella non è il suo domicilio digitale; allora serve la copia del documento d'identità o la firma (02 PEC-R08). Il nome del richiedente sta nell'oggetto del PDF, non nell'oggetto della PEC.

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
- **RAP-R03** Caricamento: modulo web con tipo, scadenza, file (PDF, JPG, PNG; massimo 10 MB); il file si cifra subito (01 GDPR-R01) e si mostra solo un'anteprima a bassa risoluzione al proprietario. Il tipo MIME si controlla con `python-magic`.
- **RAP-R04** Persona giuridica senza persona fisica attiva collegata: non può creare pratiche.

## 4. PDF unico: composizione, anteprima, approvazione

- **PDF-R01** Ordine delle parti del PDF unico, sempre lo stesso:
  1. richiesta (dal template, [modello di richiesta](../legale/modello-richiesta.md)), con la firma autografa in immagine se presente;
  2. eventuale modulo dell'ente compilato (solo dalla fase 8, § 7);
  3. documento d'identità della persona fisica (se serve, 02 PEC-R08);
  4. delega o visura (se persona giuridica, § 3).
  Ogni parte inizia su una pagina nuova; la prima pagina riporta l'elenco degli allegati con il numero di pagina. Unione con **pypdf** [da verificare licenza BSD]. Limite: 5 parti e la dimensione massima della casella (02, `limite_mb_messaggio`).
- **PDF-R02** Pratica singola: l'utente vede l'**anteprima** del PDF (stesso file che partirà), può modificare solo le variabili del template (oggetto, documenti, periodo, finalità) e approva. Ogni modifica genera un nuovo PDF con nuovo sha256; l'approvazione (T01 di 03) riguarda lo sha256 mostrato. Il revisore legale entra solo se il testo esce dal template (testo libero aggiunto): la pratica va nella coda `bozze_legali`.
- **PDF-R03** Firma: v1 con **firma autografa in immagine** apposta da fpdf2 in fondo alla richiesta, al sollecito, al riesame e alla segnalazione ANAC (14 § 3.5); vale comunque la via di 02 PEC-R08 (domicilio digitale o copia del documento), la firma in immagine si aggiunge e non la sostituisce (14 FIR-R17). Firma digitale PAdES con **pyHanko** nell'extra `[firma-digitale]`, fuori dall'MVP.

## 5. Invito a pubblicare

L'invito a pubblicare è già **dentro la richiesta** (modello di richiesta: «Si invita inoltre codesta amministrazione… a pubblicare i documenti sul proprio sito»). Qui si aggiunge il seguito.

- **INV-R01** Dopo T12 (`accolta`/`parziale` con documenti inviati per PEC, non come link), la piattaforma propone un **messaggio di invito**: ringrazia, chiede di pubblicare i documenti in Amministrazione trasparente (o nella sezione del d.lgs. 33/2013 pertinente) e di comunicare il link. Template `invito_pubblicazione`, approvato dal revisore legale.
- **INV-R02** Non parte mai da solo: l'utente (o l'operatore della campagna, in blocco come WF-R09) lo approva. È un **seguito** della pratica: non consuma lo slot settimanale (01 LIM-R04) ma rispetta finestra oraria e limite per dominio.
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

- **MAP-R01** Chiunque abbia un account può segnalare un dato sbagliato (link «segnala un errore» sulla pagina dell'ente), con una prova (URL o file). La segnalazione entra nella coda `mappatura_enti` (08 § 8.1). Un operatore la accoglie o la respinge con motivazione; se accolta diventa un valore con `fonte=correzione_manuale`, che vince sulle altre fonti (06 ENT-R54).
- **MAP-R02** Limite anti-abuso: 20 segnalazioni al giorno per utente [proposta].
- **MAP-R03** Ogni versione di un modulo resta (content-addressed); la pagina dell'ente mostra lo storico con le date. Una pratica cita sempre lo sha256 della versione vista.

## 7. Moduli degli enti: uso futuro (fase 8)

- **MOD-R01** Rappresentazione: `modulo_ente_versione.campi` è un JSON con `{"tipo":"pdf_acroform"|"pdf_piatto"|"docx"|"online", "campi":[{"nome","etichetta","tipo":"testo|data|scelta|firma","obbligatorio","mappa_a":"richiedente.nome|..."}]}`. I campi AcroForm si leggono con pypdf; i PDF piatti e i DOCX richiedono una mappatura manuale.
- **MOD-R02** Criterio: si usa il modulo dell'ente solo se (a) è `pdf_acroform` o ha una mappatura revisionata, (b) tutti i campi obbligatori sono mappati, (c) il revisore legale ha approvato quella versione. Altrimenti si usa il nostro modello e si cita il modulo (06 ENT-R32). Il modulo online non si usa mai in automatico.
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

- **ACC-R01** Registrazione con email e conferma (link monouso, 24 h), con `django-allauth` [da verificare la licenza MIT]. Account nuovo = ruolo `utente`: può creare pratiche singole (massimo 10 pratiche al mese [proposta]) e campagne **private** fino a 20 enti.
- **ACC-R02** Una campagna **pubblica** o sopra 20 enti richiede l'approvazione di un `amministratore` e un revisore legale assegnato. Chi crea la campagna deve avere un richiedente con documento valido.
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
8. Account nuovo che crea una campagna pubblica: rifiutata finché un amministratore non approva.
9. Richiedente con firma attiva: il PDF di richiesta, sollecito, riesame e segnalazione contiene l'immagine; la versione pubblica (08) no; la pagina `/io/richiedenti/<id>/firma/` non è raggiungibile da altri utenti (403).
10. In modalità locale (12) i passi 1-9 funzionano senza servizi esterni.

## Registro delle revisioni

- **0.2 (1/12/2026).** Allineata a 11-14: § 1bis profilo e firma, PDF-R03 con firma in immagine, token MCP, criteri 9-10.
- **0.1 (1/12/2026).** Prima stesura, dalle lacune A1-A6, A8, A10-A12, A15 della revisione delle sezioni 01-09.

## Allineamento alle decisioni del 1/12/2026

Decisioni di Fabio del 1/12/2026 (`DECISIONI.md`): costruzione da zero con design nostro ([perché](../perche-da-zero.md)), riuso massimo di librerie ([11](11-componenti-riusati.md)), uso anche locale e leggero ([12](12-locale-desktop.md)), interfaccia MCP ([13](13-mcp.md)), firma autografa in immagine ([14](14-firma-autografa.md)). In caso di conflitto sulle **librerie** vale la 11; sulla **modalità locale** la 12; su **MCP** la 13; sulla **firma** la 14.
