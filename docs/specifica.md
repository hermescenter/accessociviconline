---
description: "Specifica funzionale di Accesso Civico Online: attori, richiedenti, caselle PEC, stati delle ricevute, workflow legale dell'accesso civico generalizzato, segnalazioni ANAC, LLM configurabili, API, Python e SQLite."
title: Specifica funzionale
---

# Specifica funzionale

**Versione 0.5 (9/12/2026), per revisione collaborativa.** Stato: prima release (MVP) implementata e provata senza invii reali; nessuna richiesta è ancora partita ([roadmap](roadmap.md)).

> **Specifica tecnica dettagliata:** questa pagina descrive *cosa* fa la piattaforma. Il *come* (schema SQLite, stati, PEC, scheduler, LLM, API, sicurezza, architettura, MVP e decisioni aperte) è nella [specifica tecnica](spec/index.md), sezioni 01-20. Dove le due dicono cose diverse, la specifica tecnica è più recente e va segnalata la differenza.

## 1. Scopo

Gestire richieste di accesso civico generalizzato via PEC, singole o in **campagne** fino a decine di migliaia di enti, seguendo ogni pratica dall'invio alla chiusura (documenti ricevuti, diniego, riesame, segnalazione), con misure, dashboard, open data e trasparenza pubblica opzionale.

## 2. Attori

| attore | cosa fa |
|---|---|
| **Utente** | account sulla piattaforma; crea pratiche e campagne; riceve notifiche personali |
| **Richiedente** | soggetto giuridico della richiesta: persona fisica, oppure persona giuridica rappresentata da una persona fisica (rapporto: legale rappresentante, delegato, socio, dipendente; per le prime campagne l'Associazione Hermes con il legale rappresentante, spec 10 RAP-R05) |
| **Revisore legale** | approva template, varianti, riesami ed esposti |
| **Proprietario della campagna** (un qualunque utente) | crea e carica la campagna, controlla le anomalie, decide le escalation, fa le revisioni |
| **Sistema esterno** | es. analisi-spesa-ict: crea campagne e legge esiti via API privata |
| **Pubblico** | consulta campagne pubbliche, log, documenti, bot Telegram pubblico |

## 3. Oggetti

- **Profilo utente**: identità di accesso, ruoli, preferenze di notifica (email, Telegram personale).
- **Richiedente**: anagrafica (persona fisica: nome, CF, nascita, residenza; persona giuridica: denominazione, CF/P.IVA, sede) + **documenti della persona fisica** (documento d'identità, scadenza; delega o visura per la persona giuridica) + rapporto persona fisica ↔ persona giuridica.
- **Casella PEC**: uno o più account (IMAP/SMTP del gestore), legati a un richiedente; limiti del gestore; stato di salute.
- **Ente**: da IndicePA (codice IPA, CF, PEC, categoria) + **mappatura accesso civico** (§ 6).
- **Template**: modello legale versionato (richiesta, sollecito, riesame, esposto), con revisione legale registrata.
- **Categoria di richiesta**: blocco riusabile e versionato del modello (destinatari, documenti richiesti ed esclusi, ripiego per motivo ostativo, finalità), in YAML o JSON (spec 17).
- **Ambito soggettivo dell'ente**: categoria dell'art. 2-bis d.lgs. 33/2013, catena di controllo e titoli quotati, importati dal file aperto dell'osservatorio analisi-spesa-ict (spec 18).
- **Campagna**: oggetto, categoria di richiesta, elenco enti con parametri per ente (es. fino a 10 CIG dello stesso ente per richiesta), template, richiedente, casella, limiti di invio, visibilità (pubblica/privata), calendario.
- **Pratica**: una richiesta a un ente; ha il PDF unico, i messaggi PEC, gli stati, le scadenze, i documenti ricevuti, l'interpretazione delle risposte.
- **Messaggio PEC**: busta, `daticert.xml`, ricevute, messaggio originale, allegati, sha256 di tutto.
- **Documento ricevuto**: file o link, con sha256, tipo, esito dell'oscuramento, visibilità.
- **Evento**: ogni cambio di stato, append-only (base del log pubblico e delle statistiche).

## 4. Stati

### 4.1 Stati PEC di ogni messaggio inviato

`in coda → inviato → accettazione ricevuta → consegna ricevuta` ; rami di errore: `non accettazione`, `mancata consegna` (casella piena, destinatario inesistente, non PEC), `preavviso di mancata consegna`, `rilevazione virus`, `nessuna ricevuta entro 24 h` (anomalia).

La piattaforma **sbusta** ogni messaggio in arrivo: riconosce il tipo dalla busta (`X-Ricevuta`, `X-Trasporto`), legge `daticert.xml` (la firma S/MIME del gestore si ignora: le firme digitali sono rumore tecnico, D-32), estrae `postacert.eml` e gli allegati, collega il messaggio alla pratica (Message-ID, `X-Riferimento-Message-ID`, codice pratica nell'oggetto).

**Anomalie misurate e allertate**: ricevute mancanti o tardive; destinatario non PEC (risposta da casella ordinaria); PEC dell'ente in IndicePA errata; caselle piene; rimbalzi ripetuti sullo stesso dominio; ritardo medio di consegna per gestore.

### 4.2 Stati della pratica (workflow legale)

```
bozza → approvata → in coda → inviata → consegnata
  → [risposta] → documenti forniti | link fornito | richiesta chiarimenti → riformulata
                 | controinteressati (termine sospeso) | diniego motivato | diniego non motivato
                 | differimento | rinvio ad altro ente | risposta senza documenti
  → [giorno 25 senza risposta] sollecito inviato
  → [giorno 31 senza risposta o diniego contestabile] riesame RPCT inviato
  → [RPCT risponde] esito riesame | [giorno 20+ silenzio] silenzio RPCT
  → [decisione umana] segnalazione ANAC (RPCT in copia) | ricorso/difensore civico (fuori piattaforma, registrato)
  → chiusa (con esito finale)
```

I termini si calcolano in giorni di calendario dalla **ricevuta di consegna**, con sospensione per controinteressati (fino a 10 giorni) e regole configurabili.

## 5. Interpretazione delle risposte (LLM)

L'LLM è facoltativo e **spento di default** (`llm_attivo`); senza LLM le risposte si classificano a mano. Dal 7/12/2026 (decisione di Fabio) l'interpretazione, quando l'LLM è acceso, si fa **solo via LLM**: le regole deterministiche restano un segnale registrato, per scorporare più avanti pezzi in software dedicato ([05](spec/05-llm.md) LLM-R36b). Ogni messaggio in arrivo (corpo e testo di **tutti** i documenti: PDF, scansioni con OCR, p7m, DOCX, ODT, XLSX, ZIP, con i dati personali oscurati) passa a un LLM con istruzioni versionate che restituisce un JSON con il tipo della risposta e, per ogni documento, che documento è e a quale voce richiesta corrisponde:
`{tipo: documenti|link|chiarimenti|diniego|differimento|controinteressati|incompetenza|ricevuta_protocollo|altro, motivi_diniego: [art. 5-bis ...], documenti_citati, link, scadenze_nuove, sintesi, confidenza}`.

- confidenza alta + tipo non critico (es. ricevuta di protocollo) → stato aggiornato automaticamente;
- dinieghi, chiarimenti, confidenza bassa → **coda di revisione umana**;
- la sintesi è mostrata nella pratica e, per campagne pubbliche, nel log pubblico;
- modello, versione delle istruzioni e input sono registrati (riproducibilità);
- ogni campagna può dichiarare le **domande** della richiesta e i **campi** che le risposte devono riempire (schema di estrazione): l'LLM propone i valori con citazione, il software li valida, i **KPI** della campagna si calcolano da sé e i metadati vanno a chi li usa via API ([20](spec/20-analisi-risposte.md), [guida](analisi-risposte.md)).

## 6. Mappatura degli enti

> **Fonte arricchita (decisione 1/12/2026):** contatti e moduli degli enti arrivano dall'[open data «accesso civico»](https://analisi-spesa-ict.mxmap.it/progetto/opendata-accesso-civico/) prodotto dal monitoraggio della trasparenza di analisi-spesa-ict. È una dipendenza facoltativa: senza, la piattaforma usa la PEC istituzionale di IndicePA. Dettagli in [spec 06 § 6](spec/06-mappatura-enti.html).

Un crawler rispettoso visita Amministrazione trasparente > Altri contenuti > Accesso civico di ogni ente e registra:
- se esiste un **ufficio dedicato** all'accesso civico (nome, PEC, email) o se si usa l'**URP** o il protocollo generale;
- il **modulo** che l'ente chiede di usare (PDF/DOCX/online), con sha256 e campi riconosciuti;
- il **registro degli accessi** (presenza, ultima data di aggiornamento);
- il nome del **RPCT** e il suo recapito.

Regola di instradamento: ufficio dedicato > ufficio indicato in AT > URP > PEC istituzionale IndicePA. Ogni scelta è motivata nella pratica.

Prodotti: **open data** (CSV/JSON, CC BY) e **dashboard** della mappatura (quanti enti hanno ufficio, modulo, registro aggiornato; per regione, categoria).

## 7. Campagne

- Caricamento da CSV/JSON o API: una riga per ente con le variabili del template; righe dello stesso ente accorpate in una richiesta con al massimo 5 tipi di documento per fino a 10 CIG.
- **Categoria di richiesta** riusabile (spec 17) e, per le società con obbligazioni quotate, blocco «Ambito di applicazione» inserito da solo (spec 18).
- **Prova a secco** obbligatoria: genera tutti i PDF, controlla i limiti, mostra il calendario di invio.
- Approvazione del proprietario della campagna (anche per i template nuovi; la revisione legale è un'attività, non un ruolo).
- Invio secondo la [politica di invio](limiti-di-invio.md); sospensione automatica sulle soglie.
- **Dashboard di campagna**: imbuto degli stati, esiti per tipo, tempi di risposta (mediana, distribuzione), scadenze imminenti, anomalie PEC, mappa per regione, classifica degli enti più rapidi e più lenti, documenti ricevuti.

## 8. Trasparenza delle campagne pubbliche

- Pagina pubblica della campagna: oggetto, limiti applicati, richiedente (nome dell'organizzazione), stato di ogni pratica, PDF inviati, risposte (oscurate), documenti scaricabili.
- **Log pubblico** append-only (eventi con data, pratica, stato, sha256), esportabile.
- **Bot Telegram pubblico** della campagna: riepilogo quotidiano e settimanale, eventi notevoli (primo documento ricevuto, dinieghi, riesami).
- Notifiche **personali** dell'utente (bot privato): scadenze, revisioni da fare, anomalie.

## 9. API

- **Pubblica** (lettura, senza autenticazione): campagne pubbliche, pratiche, eventi, documenti, mappatura enti, statistiche.
- **Privata** (token, ruoli): creare campagne e pratiche, caricare elenchi, approvare, leggere code di revisione, webhook sugli eventi.
- OpenAPI 3.1 pubblicata; formato degli eventi stabile per l'integrazione con altri progetti.

## 10. Architettura

| componente | scelta |
|---|---|
| linguaggio | **Python** (deciso) |
| base dati | **SQLite autocontenuto** (deciso): un file per istanza, modalità WAL, nessun server di database; backup = copia del file + archivio |
| backend e API | **Django + django-ninja + huey** (deciso, spec 11 § 2), OpenAPI 3.1; MCP con l'SDK ufficiale (extra `[mcp]`, spec 13) |
| code e scheduler | tabelle di coda nello stesso SQLite, un processo worker; nessun servizio esterno obbligatorio |
| PEC | IMAP/SMTP del gestore; parser della busta (`daticert.xml`); nessuna verifica di firme (D-32) |
| PDF | fpdf2 da template Jinja2 versionati (spec 10 § 4), firma autografa in immagine (spec 14); firma digitale PAdES facoltativa (extra `[firma-digitale]`) |
| archivio | file content-addressed (sha256), append-only, accanto al file SQLite |
| frontend | template Django con Bootstrap Italia, mobile first; pagine pubbliche solo in modalità server (spec 08) |
| Telegram | Bot API: un bot pubblico per istanza (campagne pubbliche) + notifiche personali; oggi il bot del progetto pubblica solo la sintesi AI dello sviluppo (spec 08 § 6.0) |
| uso | locale sul computer di una persona (predefinito, un processo) o server (spec 12) |

### 10.1 Modelli linguistici: fornitori configurabili

L'interpretazione delle risposte (§ 5) passa da un'interfaccia unica `interpreta(messaggio) → JSON` con **fornitori intercambiabili**, scelti per istanza e, se serve, per campagna:

| tipo di fornitore | esempi | note |
|---|---|---|
| **API compatibile OpenAI** (`/v1/chat/completions`) | qualunque servizio che espone questa interfaccia, inclusi gateway e router | `base_url`, `api_key`, `model` in configurazione |
| **modello locale** | server locali che espongono la stessa interfaccia (es. Ollama, llama.cpp server, vLLM) | nessun dato esce dalla macchina; scelta consigliata per risposte con dati personali |
| **abbonamento via riga di comando** | strumenti CLI degli assistenti in abbonamento, invocati in modalità non interattiva con il prompt e il messaggio su stdin, output JSON | usa i token inclusi nell'abbonamento dell'operatore; coda lenta, adatta a volumi bassi e alla revisione |

Per ogni chiamata si registrano fornitore, modello, versione delle istruzioni, hash dell'input e output (riproducibilità e confronto tra fornitori). Ordine di ripiego configurabile (es. locale → API → CLI). Un campione di risposte è classificato da due fornitori per misurare l'accordo.

Esempio di configurazione:

```yaml
llm:
  ordine: [locale, api, abbonamento]
  locale:      {tipo: openai_compatibile, base_url: "http://127.0.0.1:11434/v1", model: "qwen2.5:14b"}
  api:         {tipo: openai_compatibile, base_url: "https://api.esempio.ai/v1", api_key_env: ACO_LLM_KEY, model: "modello-x"}
  abbonamento: {tipo: cli, comando: ["assistente-cli", "-p", "--output-format", "json"], timeout_s: 180}
  revisione_umana_sotto_confidenza: 0.8
```

### 10.2 Segnalazioni ad ANAC

La segnalazione ad ANAC è l'ultimo passo del workflow (§ 4.2) e **non parte mai in automatico**:

1. **Quando si propone**: (a) silenzio dell'ente **e** del RPCT dopo il riesame; (b) diniego confermato dal RPCT senza motivazione sui criteri dell'art. 5-bis; (c) inadempienze di sistema emerse nella pratica: ufficio per l'accesso civico non indicato, registro degli accessi assente, dati obbligatori non pubblicati (art. 45 d.lgs. 33/2013, vigilanza ANAC sulla trasparenza).
2. **Contenuto**: fatti, cronologia con le ricevute PEC (sha256), richiesta, risposte, riesame, inadempienze riscontrate, richiesta di intervento; **RPCT dell'ente in copia**.
3. **Invio**: via PEC al protocollo ANAC (o al canale indicato da ANAC per le segnalazioni), dalla casella del richiedente.
4. **Approvazione**: proprietario della campagna, da sessione web (niente 2FA, decisione G del 1/12/2026); ogni segnalazione ha il suo template versionato.
5. **Aggregazione**: per le campagne, le inadempienze di sistema dello stesso tipo possono confluire in **una segnalazione cumulativa** con l'elenco degli enti, invece di migliaia di segnalazioni singole (meno carico anche per ANAC).
6. **Misure**: segnalazioni inviate, risposte di ANAC, esiti, tempi.

## 11. Requisiti non funzionali

- ogni pratica e ogni stato riproducibili dagli eventi; nessuna cancellazione;
- sicurezza: documenti d'identità mai pubblici, protetti dai permessi dei file (nessuna cifratura, decisione J del 1/12/2026); password delle caselle PEC nel database, protetta dai permessi come il resto della cartella dati (decisione H del 1/12/2026);
- scala: 50.000 pratiche per campagna, 500 invii/giorno, risposte elaborate entro 1 ora;
- accessibilità delle pagine pubbliche (WCAG 2.1 AA).

## Registro delle revisioni

- **0.5 (9/12/2026).** Decisione D-32: firme digitali come rumore tecnico (nessuna verifica S/MIME, `.p7m` sbustati in silenzio); conversazione della pratica con allegati ad albero e scheda di ogni file (spec 08 § 8.3, 20 § 2bis).
- **0.4 (7/12/2026).** Interpretazione solo via LLM, testo di tutti i documenti, schema di estrazione e KPI per campagna (decisioni di Fabio del 7/12/2026, spec 20); sezioni 01-20.
- **0.3 (2/12/2026).** Allineata alla specifica tecnica e alle decisioni: sezioni 01-18; Django + django-ninja + huey, fpdf2, template Django (non più FastAPI, WeasyPrint, pagine statiche); password PEC nel database (decisione H); LLM spento di default; categorie di richiesta, ambito soggettivo, fino a 10 CIG per richiesta; richiedente persona giuridica; uso locale; stato dell'MVP.
- **0.2 (1/12/2026).** Aggiunto il rimando alla [specifica tecnica](spec/index.md). Lo stack proposto nella specifica tecnica è Django + django-ninja + huey al posto di «FastAPI o simile» del § 10 [decisione di Fabio D-02]. Nessun contenuto della 0.1 è stato tolto.
- **0.1 (1/12/2026).** Prima stesura.
