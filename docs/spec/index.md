---
title: Specifica tecnica
description: "Indice della specifica tecnica di Accesso Civico Online: sezioni 01-20, glossario, requisiti per sezione, MVP e stato reale di M1-M6, decisioni aperte per Fabio."
---

# Specifica tecnica

**Versione 0.41 (15/12/2026), bozza per revisione; M1-M6 implementati e provati senza invii reali; mancano il collaudo con caselle PEC reali (#9), la revisione legale del modello (#1) e il lancio della prima campagna (#10) (stato in § 5.0).** Dettaglia la [specifica funzionale](../specifica.md) fino al livello in cui si può scrivere il codice. Decisioni fisse (vedi `DECISIONI.md`): Python, solo SQLite autocontenuto, AGPL-3.0, solo PEC verso gli enti, al massimo 1 richiesta ogni N giorni per ente su tutta la piattaforma (predefinito 7), nessun limite per dominio PEC (2/12/2026), LLM configurabili, segnalazioni ANAC mai automatiche, riuso massimo di librerie. Decisioni del 1/12/2026: **costruzione da zero** con design nostro ([perché da zero](../perche-da-zero.md)), riuso di librerie per ogni componente, **uso anche locale** leggero (installazione con un comando, una cartella dati, nessun servizio esterno), **interfaccia MCP** con gli stessi permessi dell'API (mai invio, approvazioni, segnalazioni), **firma autografa in immagine** nei PDF. Decisioni del 2/12/2026: **categorie di richiesta** riusabili (17), **fino a 10 CIG dello stesso ente** per richiesta con al massimo 5 tipi di documento, **ambito soggettivo** e blocco «Ambito di applicazione» (18), modello di richiesta 0.3 con revisione legale in un documento separato, richiedente anche **persona giuridica** con il legale rappresentante (10 RAP-R05), **prima richiesta singola e poi una aggregata al mese** per ente (04 CAM-R04c, CAM-R04d), **più caselle PEC economiche** invece di una casella «massiva», con pool di invio, taratura dei limiti, invii nelle 24 ore e casella di ricezione separata (D-27; 02 PEC-R03f, PEC-R05d; 04 CAM-R03b, CAM-R03c, SCH-R43). Decisione del 3/12/2026: invii **7 giorni su 7** a **ritmo costante**, prima campagna con 1 casella di ricezione e 3 di invio, tutto inviato entro 4 mesi (D-29; 04 LIM-08, SCH-R02.6; 02 PEC-R05d). Decisioni del 7/12/2026: interpretazione delle risposte **solo via LLM** all'inizio, regole come segnale (D-30; 05 LLM-R36b), e **framework configurabile** di analisi delle risposte con domande, campi, metadati e KPI per campagna (D-31; 20). Decisione del 9/12/2026: **scambi della pratica** leggibili (conversazione, allegati ad albero, scheda dei metadati di ogni file con correzione umana) e **firme digitali come rumore tecnico**, mai verificate né mostrate (D-32; 02 § 8, 08 § 8.3, 20 § 2bis). Il primo cliente via API è il progetto analisi-spesa-ict.

## 1. Sezioni

| # | sezione | di cosa parla |
|---|---|---|
| 01 | [Dominio e dati](01-dominio-dati.md) | schema SQLite (fonte di verità), eventi append-only, archivio sha256, slot per ente (1 ogni N giorni), migrazioni |
| 02 | [PEC](02-pec.md) | caselle, invio SMTP, lettura IMAP, ricevute dai metadati della busta (firme ignorate), anomalie |
| 03 | [Workflow e termini](03-workflow-termini.md) | stati ed esiti (elenco unico), transizioni T01-T33, scadenze, sollecito, riesame, segnalazione ANAC |
| 04 | [Campagne e scheduler](04-campagne-scheduler.md) | caricamento, prova a secco, limiti, rampe, sospensioni, idempotenza |
| 05 | [LLM](05-llm.md) | fornitori configurabili, schema JSON, soglie, revisione umana, accuratezza |
| 06 | [Mappatura enti](06-mappatura-enti.md) | IndicePA, crawler di Amministrazione trasparente, instradamento, open data |
| 07 | [API e sicurezza](07-api-sicurezza.md) | API pubbliche e private, ruoli, webhook, permessi dei file, audit, GDPR |
| 08 | [Trasparenza, notifiche, interfaccia](08-trasparenza-notifiche-ui.md) | pagine pubbliche, indicizzazione e anteprime, log pubblico, Telegram, notifiche, code di revisione |
| 09 | [Architettura e operatività](09-architettura-operativita.md) | processi, job periodici, configurazione, CLI, deploy, backup, test; modalità locale § 5bis |
| 10 | [Profilo, documenti, estensioni](10-profilo-documenti-estensioni.md) | profilo utente, più caselle, documenti per rapporto, PDF unico, invito a pubblicare, statistiche, download, abusi, parametri per ente (CIG) |
| 11 | [Componenti riusati](11-componenti-riusati.md) | libreria per ogni componente, licenze, dipendenze (65 pacchetti misurati), extra opzionali, regola per aggiungerne |
| 12 | [Uso locale](12-locale-desktop.md) | installazione con un comando (uv tool / pipx collaudati in CI su tre sistemi, #11; porta tenuta aperta fino a uvicorn), procedura guidata, cartella dati unica, un processo, segreti in file + variabili d'ambiente come sul server |
| 13 | [Interfaccia MCP](13-mcp.md) | profilo pubblico in sola lettura e privato con token, stdio e HTTP, divieti |
| 14 | [Firma autografa](14-firma-autografa.md) | foto della firma, elaborazione con Pillow, conservazione come file privato, apposizione nei PDF, mai pubblica |
| 15 | [Oscuramento per la pubblicazione](15-anonimizzazione.md) | dati del richiedente e di terzi, strada ibrida froide/Alaveteli, PDF con PyMuPDF, revisione umana, test con zero fughe |
| 16 | [Batteria di test](16-test.md) | pytest, SMTP/IMAP finti, corpus PEC, termini con festività, limiti per ente e per casella, oscuramento, API/MCP, CI Linux/macOS/Windows, istanza demo (`aco demo crea`) |
| 17 | [Categorie di richiesta](17-categorie-richiesta.md) | blocco di categoria del modello di richiesta come oggetto versionato (YAML/JSON), campagne con override per riga, modelli v2-v7 (fino a 10 CIG dello stesso ente per richiesta; v6 con la richiesta determinata e non onerosa; v7 con una voce per ciascuna causale di rigetto e le tre verifiche nella compilazione e nella revisione), confronto con il ripiego dopo un diniego parziale |
| 18 | [Ambito soggettivo per ente](18-ambito-soggettivo.md) | categoria dell'art. 2-bis, catena di controllo e titoli quotati per ente, importati dal file aperto dell'osservatorio; API e CLI in lettura; blocco «Ambito di applicazione» nel modello di richiesta v4 |
| 19 | [Campagna permanente](19-campagna-permanente.md) | **proposta** (3/12/2026, #18): campagna sempre aperta che riceve righe ogni giorno via API da un osservatorio; deduplicazione per ente + CIG + documento, approvazione per regole (cambia CAM-R06, serve il sì di Fabio) o per lotto giornaliero, limite di righe nuove, campione, digest, pausa, ritiro automatico se il documento compare online, documenti ottenuti restituiti con sha256 |
| 20 | [Analisi delle risposte](20-analisi-risposte.md) | estrazione completa del testo dei documenti (PDF, OCR facoltativo, p7m, DOCX/ODT/XLSX, ZIP ed eml annidati), interpretazione solo via LLM con classificazione di ogni documento, schema di estrazione per campagna (domande, campi, validazione, mappatura ai metadati del consumatore), KPI dichiarativi, esportazione via API, CSV, JSON e webhook |

Regola di precedenza quando due sezioni sembrano dire cose diverse: lo **schema** è quello di 01 (più le tabelle di 10); le **librerie** quelle di 11; la **modalità locale** quella di 12; **MCP** quello di 13; la **firma** quella di 14; **stati, esiti e transizioni** sono quelli di 03; i **numeri dei limiti** sono quelli della [politica di invio](../limiti-di-invio.md). Una differenza trovata è un errore da correggere, non una scelta.

## 2. Glossario

| termine | significato | esempio |
|---|---|---|
| **pratica** | una richiesta a un ente e tutto ciò che segue | `ACO-2026-7K3Q9M` |
| **campagna** | molte pratiche con lo stesso testo verso molti enti | `contratti-cloud-2026`, 800 comuni |
| **richiedente** | il soggetto giuridico che chiede: persona fisica o persona giuridica rappresentata | «Associazione Esempio APS», rappresentata da Mario Rossi |
| **utente** | chi ha un account sulla piattaforma; può gestire più richiedenti | |
| **casella** | casella PEC da cui si invia e su cui arrivano le risposte | `richieste@pec.esempio.it` |
| **slot** | il permesso di inviare una richiesta a un ente, al massimo 1 ogni N giorni (predefinito 7) | ente `c_h501`, slot del 2027-01-18 |
| **seguito** | messaggio successivo alla richiesta (sollecito, riesame, riformulazione, invito a pubblicare): non consuma slot | |
| **G0** | giorno della ricevuta di consegna, da cui partono i termini | 2/3/2027 → risposta entro 1/4/2027 |
| **S1, S2, S_tar** | scadenze: risposta dell'ente (30 gg), riesame del RPCT (20 gg), ricorso al TAR (30 gg) | |
| **RPCT** | Responsabile della prevenzione della corruzione e della trasparenza; decide il riesame | |
| **AT** | sezione «Amministrazione trasparente» del sito dell'ente | |
| **IndicePA (IPA)** | elenco ufficiale degli enti e delle loro PEC | codice IPA `c_h501` |
| **daticert.xml** | file della ricevuta PEC con data e ora certificate | |
| **evento** | riga append-only che registra un fatto; base di log, notifiche, statistiche | `pec.consegnata` |
| **log pubblico** | catena di hash degli eventi pubblici di una campagna, verificabile da chiunque | |
| **prova a secco** | simulazione di una campagna senza invii, con calendario stimato | |
| **interpretazione** | classificazione di una risposta fatta dall'LLM, sempre controllabile da un umano | `tipo: diniego_parziale` |
| **invito a pubblicare** | richiesta all'ente di pubblicare in AT i documenti concessi | |
| **revisore legale** | ruolo che approva template, riesami, segnalazioni | |

## 3. Requisiti per sezione

Conteggio automatico dei requisiti numerati **definiti** (`XXX-Rnn` a inizio riga, di elenco, di titolo o di cella, senza ripetizioni) in ciascun file al 9/12/2026, versione 0.33: lo calcola `python tools/controlla_docs.py --conta` e la CI controlla che la tabella sia aggiornata. I criteri di accettazione sono a parte.

| sezione | prefissi principali | requisiti |
|---|---|---|
| 01 | UTE, RICH, PRA, LIM, EVT, MIG, GDPR, DATI, DOC… | 71 |
| 02 | PEC | 78 |
| 03 | WF | 39 |
| 04 | CAM, LIM, SCH | 51 |
| 05 | LLM | 62 |
| 06 | ENT | 38 |
| 07 | API, SEC, PRIV | 67 |
| 08 | PUB, LOG, DL, TG, NOT, OPS, UI | 76 |
| 09 | ARC, CFG, CLI, DEP, BAK, OBS, INT (i TST sono in 16) | 49 |
| 10 | PRF, CAS, RAP, PDF, INV, MAP, MOD, STA, ACC, DLP, EXT | 45 |
| 11 | DEP (R50 e seguenti) | 13 |
| 12 | LOC | 49 |
| 13 | MCP | 31 |
| 14 | FIR | 32 |
| 15 | ANO | 28 |
| 16 | TST, DEMO | 58 |
| 17 | CAT | 28 |
| 18 | AMB | 9 |
| 19 | PERM | 28 |
| 20 | ANR | 27 |
| **totale** | | **879** |

Il prefisso `LIM` compare in 01 e in 04, `DEP` in 09 e in 11, con numeri diversi: per citarli si scrive sempre la sezione (`01 LIM-R03`, `11 DEP-R50`).

## 4. Che cosa è stato allineato

**Nella 0.4 (decisioni del 1/12/2026):**

- Stack: resta **Django + django-ninja** (11 § 2 ha confrontato Starlette + SQLAlchemy, FastAPI, Litestar): D-02 risolta. Cambiano: uvicorn al posto di gunicorn, **imap-tools** al posto di imapclient, **fpdf2** al posto di WeasyPrint (niente Pango di sistema), verifica delle firme PEC in Python al posto del binario `openssl`, Telegram con `httpx` al posto di python-telegram-bot, niente argon2-cffi, PyNaCl, python-magic (02, 04, 07, 08, 09, 01).
- Due modalità: locale (predefinita, un processo, `127.0.0.1`) e server (processi separati); comando `accessocivico`, alias `aco` (09 § 5bis, 12).
- Extra opzionali e disattivati per default: `[server]` (Sentry, metriche, PyMuPDF, Presidio), `[llm]`, `[telegram]`, `[ocr]`, `[firma-digitale]` (11 § 4).
- MCP: stesse funzioni di servizio e permessi dell'API, divieti espliciti (07 § 4bis, 03 WF-R61, 04 SCH-R71).
- Firma autografa: tabella `firma_autografa` (01 RICH-R20), profilo del richiedente (10 § 1bis), PDF-R03 riscritto, pagina Firma (08 UI-R60).

**Nella 0.3:** «a settimana» con ISO e 7 giorni mobili insieme (D-01, poi sostituita da N giorni); slot mai liberati (D-07); `errore_invio` mai chiusura automatica; cifratura AES-256-GCM a busta (D-03); tabelle `evento` e `slot_invio` uniche; ruoli unici; doppia approvazione della segnalazione ANAC (poi ridotta al solo proprietario, decisione E); job periodici in un solo consumer; nuova sezione 10.

## 5. MVP: cosa entra nella prima release

**Obiettivo dell'MVP (release 1.0):** una persona o un piccolo gruppo invia richieste vere a enti veri, singole o in campagne **private**, **dal proprio computer** (modalità locale) o da un server, con la **firma autografa** nei PDF, segue ogni pratica fino alla chiusura con i termini di legge, e il primo cliente (analisi-spesa-ict) crea campagne e legge gli esiti via API. Nessuna pagina pubblica, nessun LLM obbligatorio.

Ordine di costruzione (ogni passo si chiude con i suoi criteri di accettazione prima del successivo):

| passo | contenuto | requisiti principali | si chiude quando |
|---|---|---|---|
| **M1. Fondamenta e modalità locale** | pacchetto installabile con `uv tool install`/`pipx`, cartella dati unica, processo unico `accessocivico serve`, schema 01 con migrazioni e trigger, eventi con catena di hash, archivio sha256, segreti in `segreti.env` + variabili d'ambiente (12 § 6), import IndicePA, job periodici, backup | 01 CA-01…CA-07, CA-11; 09 ARC-R20, § 5bis; 11 DEP-R50; 12 §§ 2, 4-6, 8; 06 § 2 | CA-01 verde su database vuoto; installazione pulita su Linux, Windows e macOS (12) |
| **M2. Nucleo PEC** | una o più caselle, invio SMTP, lettura IMAP (imap-tools), ricevute e `daticert.xml`, verifica firme, anomalie | 02 (tutta); 01 § 5.7 | 100 messaggi fra caselle proprie con tutti gli stati riconosciuti |
| **M3. Pratica singola con firma** | procedura guidata `accessocivico init` (PEC, anagrafica, documenti, firma), profilo e richiedenti, **firma autografa in immagine**, PDF unico (fpdf2) con anteprima e approvazione, slot per ente (1 ogni N giorni), scadenze, sollecito, riesame, classificazione **manuale**, ZIP della pratica | 10 §§ 1, 1bis, 2-4, 10; 12 § 3; 14 (tutta, tranne PAdES); 01 § 6; 03 T01-T24, T29-T32 | 10 richieste reali a 10 enti, ciclo completo, firma nei PDF, scadenze uguali al calcolo a mano |
| **M4. Campagne private, API e MCP in lettura** | caricamento da file e API, prova a secco, limiti, rampe, sospensioni, variabili per ente (CIG), API privata, token, webhook, riesame in blocco; **MCP in sola lettura** (stdio in locale, profilo privato con token), se resta nel modulo sottile di MCP-R03 | 04; 07 § 4.2, § 4bis, § 5, § 6; 10 § 11; 13 §§ 2-6 (solo lettura); 03 WF-R09 | analisi-spesa-ict crea una campagna di ≥ 100 enti via API e riceve gli esiti per CIG; un assistente legge una pratica via MCP e non trova strumenti di invio |

### 5.0 Stato reale

**Al 9/12/2026.** Riepilogo aggiornato a ogni commit che cambia lo stato (regola in `AGENTS.md`); il dettaglio storico di ogni passo segue sotto. 555 test pytest raccolti (9/12/2026, `pytest --collect-only`); CI su Linux, macOS e Windows (test, installazione con `uv tool` e `pipx`, collaudo in Chromium).

| passo | stato | criterio di uscita | cosa manca |
|---|---|---|---|
| M1 fondamenta | **fatto** | CA-01 verde; installazione pulita su tre sistemi | installazione con `uv tool`/`pipx` verde in CI su Linux, macOS e Windows ([#11](https://github.com/hermescenter/accessociviconline/issues/11), chiusa); restano CA-02 e CA-09 |
| M2 nucleo PEC | **fatto con server finti** | 100 messaggi fra caselle proprie | pool di caselle, ruoli invio/ricezione, taratura dei limiti e finestra 0-24 fatti (D-27, 2/12/2026); invii 7 giorni su 7 e ritmo costante fatti (D-29, 3/12/2026); collaudo con le due caselle PEC reali di Fabio ([#9](https://github.com/hermescenter/accessociviconline/issues/9)); raccolta dei testi d'errore dei fornitori ([#6](https://github.com/hermescenter/accessociviconline/issues/6): nessun gestore li pubblica; limiti dei gestori studiati nell'[analisi](../analisi/limiti-gestori-pec.md), default della casella 5 / 60 / 150) |
| M3 pratica singola | **fatto senza invii reali** | 10 richieste reali a 10 enti | invii reali dopo #9; classificazione manuale, ZIP, richiedenti e caselle da CLI fatti ([#14](https://github.com/hermescenter/accessociviconline/issues/14), chiusa) |
| M4 campagne, API, MCP | **fatto senza invii reali** | campagna di ≥ 100 enti creata e seguita via API | webhook, idempotenza, ETag, ambiti dei token fatti ([#12](https://github.com/hermescenter/accessociviconline/issues/12), chiusa); decisioni D-23, D-24 e notifica del webhook disattivato ([#15](https://github.com/hermescenter/accessociviconline/issues/15)); invio della campagna pilota ([#10](https://github.com/hermescenter/accessociviconline/issues/10)) |
| M5 interfaccia web | **fatto** (collaudo axe-core in Chromium) | pagine riservate usabili su computer e telefono | verifica con screen reader, dashboard pubblica completa, coda `bozze_legali`; le anomalie PEC, la posta da smistare, la pubblicazione con oscuramento e le estrazioni hanno la loro coda dal 9/12/2026 (#21) |
| M6 integrazione con l'osservatorio | **provata fino alla prova a secco** | campagna dell'osservatorio inviata e letta via API | categoria IPA dal TSV fatta ([#13](https://github.com/hermescenter/accessociviconline/issues/13), chiusa); approvazione e invii ([#10](https://github.com/hermescenter/accessociviconline/issues/10)); lettura notturna degli esiti |
| categorie di richiesta (17) | **attuata** | quattro categorie ICT d'esempio importabili | D-25, D-26; `campagna_aco.py` dell'osservatorio che passa la categoria ([#16](https://github.com/hermescenter/accessociviconline/issues/16)) |
| ambito soggettivo (18) | **attuata** | blocco «Ambito di applicazione» nella v4 | revisione legale del blocco ([#1](https://github.com/hermescenter/accessociviconline/issues/1), [#17](https://github.com/hermescenter/accessociviconline/issues/17)) |
| campagna permanente (19) | **proposta** (3/12/2026) | campagna dell'osservatorio che riceve righe ogni giorno e le invia nei limiti di 04 | decisioni P-1..P-5 di 19 § 12 (in particolare l'approvazione per regole PERM-R12 contro quella per lotto PERM-R16), revisione legale, poi codice ([#18](https://github.com/hermescenter/accessociviconline/issues/18)) |
| analisi delle risposte (20) | **attuata senza risposte reali** (7/12/2026) | prime risposte reali interpretate ed estratte, misura sull'insieme di riferimento | motore `llm` predefinito (D-30), schemi di estrazione e KPI (D-31), schemi A-E dell'osservatorio come esempi; coda web campo per campo fatta (9/12/2026, #21); mancano le risposte reali (#9, #10) e la misura di 05 § 6 ([#19](https://github.com/hermescenter/accessociviconline/issues/19)) |
| scambi della pratica e firme (D-32) | **attuata** (9/12/2026) | conversazione leggibile e accessibile con allegati e scheda di ogni file, firme mai mostrate | conversazione cronologica con corpo ripulito, allegati ad albero, scheda dei metadati dall'LLM con correzione (web e API), job `risposte_descrivi`, verifica S/MIME tolta ([#20](https://github.com/hermescenter/accessociviconline/issues/20)); misura del pacchetto `descrivi` con risposte reali (#9, #10) |
| istantanea pubblica settimanale (08 DL-R06..R09) | **attuata, cron attivo** (14/12/2026) | prima istantanea con dati reali dopo la prima campagna pubblica (#10) | solo campagne pubbliche con le letture dell'API pubblica, controllo bloccante, strumento comune degli altri progetti, [SNAPSHOTS.md](https://github.com/hermescenter/accessociviconline/blob/main/SNAPSHOTS.md) ([#24](https://github.com/hermescenter/accessociviconline/issues/24)) |
| piattaforma web pubblica (09 DEP-R08) | **attuata in forma dimostrativa** (14/12/2026) | iscrizioni aperte con un'istanza reale, dopo il collaudo PEC (#9) e la revisione legale (#1) | [piattaforma.accessociviconline.it](https://piattaforma.accessociviconline.it/accesso/): demo senza invii, credenziali pubbliche, ripristino ogni notte; anteprime social, JSON-LD, sitemap e llms.txt, con i dati demo fuori dagli indici (08 § 3.1, [#30](https://github.com/hermescenter/accessociviconline/issues/30)) |
| modello di richiesta 0.6 (modello v7) | **in revisione legale** | revisione legale chiusa | [#1](https://github.com/hermescenter/accessociviconline/issues/1); domande in un documento separato; la richiesta risponde voce per voce alle causali «massiva», «onerosa» ed «elaborazione», con le tre verifiche per chi compila e approva (17 CAT-R25, [#33](https://github.com/hermescenter/accessociviconline/issues/33)) |

Istanza demo (9/12/2026, [#21](https://github.com/hermescenter/accessociviconline/issues/21)): `aco demo crea` costruisce con il codice reale qualche mese di campagne, pratiche e PEC finte con enti e CIG reali e copertura di ogni stato e transizione ([16 § 14](16-test.md#14-istanza-demo-richiesta-di-fabio-del-9122026), [pagina Demo](../demo.md)). Le lacune che ha mostrato (16 § 14.1) sono **chiuse nel codice** lo stesso giorno: servizi per T08, T16, T25, T26 e T27 (03 § 14), conferma del collegamento debole e revisioni `ricevuta_orfana`, `messaggio_non_collegato`, `pec_anomalia` e `scadenza` aperte dal codice (02 § 15), tipo `parere_garante` con proroga del riesame (05 0.13), pubblicazione dei documenti ricevuti con oscuramento minimo e revisione umana obbligatoria (15 § 12, PyMuPDF), `invio.rinviato` una volta per motivo e data prevista, coda web delle estrazioni (20 0.3); la demo li usa tutti, senza scorciatoie. Restano fuori, per scelta o perché non decise: invio della segnalazione ANAC, stato `archiviata` delle campagne, campagna permanente (19).

Altre issue aperte: [#2](https://github.com/hermescenter/accessociviconline/issues/2) (giurisprudenza in testo integrale), [#3](https://github.com/hermescenter/accessociviconline/issues/3) (mappatura degli enti, dopo l'MVP), [#4](https://github.com/hermescenter/accessociviconline/issues/4) (fase 2 PEC: resta il collaudo reale di #9), [#5](https://github.com/hermescenter/accessociviconline/issues/5) (scelte aperte, vedi `DECISIONI.md`), [#7](https://github.com/hermescenter/accessociviconline/issues/7) (oscuramento: foto storta e decisioni), [#8](https://github.com/hermescenter/accessociviconline/issues/8) (modello decisionale in alternativa all'LLM, [analisi](../analisi/modelli-decisionali-email.md)).

Le campagne che l'osservatorio prepara (categorie A-D, società con obbligazioni quotate) sono descritte sul suo sito: [campagne di accesso civico ICT](https://analisi-spesa-ict.mxmap.it/progetto/campagne-accesso-civico-ict/) e [società con obbligazioni quotate](https://analisi-spesa-ict.mxmap.it/progetto/societa-quotate-obbligazioni/).

**Stato di M1 (1/12/2026): schema chiuso, installazione su Windows e macOS da provare.** Coperto da 149 test pytest: pacchetto installabile (`pip install -e .`, comando `aco`), cartella dati unica (`--dati`, `ACO_DATI`/`ACCESSOCIVICO_DATI`), `aco init|serve|stato|backup|enti aggiorna|archivio verifica`, `serve` = uvicorn + consumer huey in thread con blocco per cartella e copia `dati.db.<versione>.bak` prima delle migrazioni (LOC-R51), archivio sha256, import IndicePA (enti cessati con la sola `cessato_il`, decisione di Fabio), configurazione senza cifratura, job settimanale, backup coerente. Schema 01 § 5.1-5.9 e § 6 con i trigger (transizioni della pratica generate dalla tabella di 03 con python-statemachine, evento obbligatorio per ogni cambio di stato, accesso semplice senza riesame, rappresentanza, template approvato immutabile, approvazione della campagna, documenti ed eventi pubblici, slot 1 ogni N giorni); CA-01 (confronto con i blocchi SQL di 01), CA-02, CA-03 (thread, un processo), CA-04, CA-05 (tutte le coppie della tabella), CA-07, CA-11, CA-12, CA-15, CA-16, CA-17. Manca:
- ~~installazione pulita su Windows e macOS~~: fatta in CI con `uv tool` e `pipx` su tre sistemi il 2/12/2026 (#11);
- CA-03 con due processi separati (web e worker) e CA-06 (`aco eventi rigioca` su 1.000 pratiche con factory_boy): servono lo scheduler e le scadenze (M3);
- tabelle rinviate con il motivo in `tests/dati/schema_atteso.json` (01 § 5.10-5.12, FTS, tabelle di 10);
- `config/campi_ipa.yaml` con lo sha256 di un file IndicePA reale (ENT-R04c) e URL del CSV [da verificare]; avviso all'amministratore per import annullato solo nel log (notifiche in M4/M6);
- cartella predefinita per Windows/macOS (`%LOCALAPPDATA%`, `~/Library/Application Support`) da decidere con 12 § 4;
- decisioni: transizioni del potere sostitutivo per l'accesso semplice [da verificare] (la riapertura di una pratica chiusa è decisa: sì, 03 T31, Fabio 1/12/2026).

**Stato di M2 (1/12/2026): nucleo PEC implementato e provato con server finti; collaudo con caselle reali da fare.** 217 test pytest (68 nuovi per la PEC). Fatto: invio SMTP (`ssl`/`starttls`, bytes serializzati una volta e archiviati, Message-ID salvato prima, un destinatario), limiti per casella al minuto/ora/giorno (Europe/Rome), pause per limite del fornitore con ripresa da un solo messaggio e sospensione dopo 5 pause, ritentativi 4xx e A-SMTP, sospensione per credenziali, slot per ente prenotato subito prima dell'SMTP e consumato anche se la PEC non parte (D-07), finestra 9-12 per le richieste, invio interrotto mai ripetuto (PEC-R19); lettura IMAP con imap-tools per UID, UIDVALIDITY, deduplica; sbustamento e `daticert.xml` (anche `certdata.xml`), verifica S/MIME, ricevute collegate e transizioni della pratica (T03-T07, T10, T31, T32), risposte dell'ente per In-Reply-To, codice pratica o mittente; anomalie A-24H, A-ACC-30M, A-DEST, A-FIRMA, A-INDICEPA, A-NONPEC; job huey e `aco pec`. Dettaglio e scostamenti in [02 § 15](02-pec.md). Manca:
- collaudo con due caselle PEC reali (`aco pec collaudo`, PEC-R74) e criterio «100 messaggi fra caselle proprie» dal vivo (provato solo con i server finti);
- ~~fascio delle CA dei gestori (`ca-pec.pem` / `config/ca-pec.yaml`) e indice AgID~~: non servono più, le firme non si verificano (D-32, 9/12/2026, 02 § 8);
- IMAP IDLE, minimizzazione dei messaggi non correlati (PEC-R23b), metriche (PEC-R18g, § 10.2), anomalie per dominio e per campagna, PEC-R08 (`via_non_valida`, con il PDF di M3), scadenze alla consegna (M3).

**Stato di M3 (1/12/2026): pratica singola end-to-end implementata e provata con il gestore PEC finto; procedura guidata, classificazione manuale e prova con enti reali da fare.** 256 test pytest (39 nuovi). Fatto:
- **PDF unico** (10 § 4) con fpdf2 da template Jinja2 versionati (`aco/pratiche/modelli/`: richiesta generalizzata e semplice dal [modello di richiesta](../legale/modello-richiesta.md), sollecito, riesame, istanza al titolare del potere sostitutivo), registrati in `template_versione`; codice pratica e sha256 del testo nel piè di pagina, sha256 del PDF nella pratica e negli eventi; destinatario, oggetto, termini (30 giorni, controinteressati, riesame) e avvertenze; documento d'identità allegato quando serve (art. 65 CAD, 14 FIR-R17) e delega per la persona giuridica; anteprima = file inviato; approvazione sullo sha256 (T01).
- **Firma** (14): foto ripulita con Pillow e generatore «a penna» con 4 font OFL inclusi, riquadro in fondo ai PDF, eventi privati `firma.apposta`, revoca con cancellazione del file; `via_non_valida` prima dell'invio.
- **Scadenze** (03 § 6, § 14): calendario con `holidays` (domeniche e festività nazionali, 4 ottobre compreso; sabato configurabile), S1 e sollecito alla consegna, job huey `scadenze` ogni 15 minuti con sollecito al giorno 25, riesame da decidere a S1 per silenzio, riesame singolo o in blocco per i silenzi (D-05) con S2, potere sostitutivo per l'accesso semplice con S_ps, promemoria TAR prudente; funzioni per sospensione dei controinteressati e Garante.
- **Decisioni di Fabio del 1/12/2026**: errore SMTP definitivo → `errore_invio` (03 T33, migrazione `0004`); posta estranea cancellata dopo 24 h solo se si attiva `cancella_posta_estranea` (spenta di default, job `pec_minimizza`).
- **Correzioni dalla revisione** (1/12/2026): sospensione per controinteressati collegata a T13/T14 con sollecito spostato; un errore su una pratica non blocca più il job delle scadenze; riesame, istanza al potere sostitutivo e seguiti atomici e senza doppioni; il file della firma revocata si cancella solo a transazione confermata; anteprima PDF cancellata all'approvazione; `chiudi --esito` solo con esiti ammessi; posta estranea con file condivisi non riesaminata ogni ora.
- **CLI**: `aco pratica crea|anteprima|approva|invia|mostra|riesame [--silenzi]|potere-sostitutivo|chiudi`, `aco firma foto|genera|revoca`, `aco scadenze`, `aco eventi rigioca` (01 CA-06, provato su 1.000 pratiche senza factory_boy).

Manca per chiudere M3:
- procedura guidata da terminale: resta solo nell'interfaccia web (`/benvenuto/`, M5); ~~comandi per richiedenti, documenti e caselle~~ fatti (`aco richiedente`, `aco casella`, #14);
- ~~classificazione **manuale** delle risposte (T11-T18, T22 Garante, T13/T14 controinteressati) da CLI~~: fatta (`aco risposte conferma`, #14);
- ~~ZIP della pratica (10 § 10)~~ fatto (#14); firma disegnata nella pagina web (l'anteprima animata c'è, M5), coda `bozze_legali`;
- criterio «10 richieste reali a 10 enti»: serve il collaudo con caselle reali (le due caselle che Fabio fornirà) e il suo via libera agli invii;
- CA-02 (hypothesis), CA-09 (Graphviz), CA-10 di 03.

**Stato di M4 (1/12/2026): campagne, API REST, MCP e interpretazione implementati e provati senza invii reali; collaudo con analisi-spesa-ict da fare.** Il 2/12/2026 (issue #12) aggiunti webhook firmati con consegna e tentativi via huey e difesa SSRF, `Idempotency-Key` (7 giorni), limiti di frequenza in SQLite e tabella `audit` append-only con catena di hash, `aco verifica-audit` e `aco conservazione` (07 rev. 0.7; 328 test). 279 test pytest (9 nuovi dopo la revisione: coda di classificazione, oscuramento, sospensione, rampa, input non validi). MCP e LLM spenti di default; testo oscurato prima di uscire verso LLM e assistenti. Esempi d'uso in [API REST e MCP](../api.md). Fatto:
- **Campagne** (04, `aco/campagne/servizi.py`): creazione da CLI o API (private e pubbliche, D-11), limiti solo più restrittivi (CAM-R05); righe da CSV, JSON o filtri IndicePA (regione, categoria) con accorpamento per ente fino a 5 tipi di documento chiesti per ciascuno di al massimo 10 CIG dello stesso ente e scarti con motivo (CAM-R02..R04b, API-R13); limiti di campagna `richiesta_singola` e `prima_richiesta_singola` per la prima richiesta singola e le aggregate dopo (CAM-R04c, CAM-R04d); **calendario previsto** con rampa 50/200/500, 1 ogni N giorni per ente e per PEC (slot esistenti), capacità della casella (SCH-R42), nessun limite per dominio di default (LIM-05 = 0, decisione di Fabio del 2/12/2026; un'istanza o una campagna lo possono accendere), carico per dominio nel rapporto; **prova a secco obbligatoria** (rapporto JSON nell'archivio, nessuno slot, valida 7 giorni e solo per la stessa impronta di template e righe, CAM-R10..R12); approvazione solo del proprietario da sessione web o CLI locale, mai da token o MCP; avvio che crea le pratiche; job `campagne_giro` ogni 5 minuti, tutti i giorni (D-29) e nella finestra della campagna (0-24 di default), con la quota di ogni giro a ritmo costante (SCH-R02.5, SCH-R02.6), anteprima, approvazione e coda del PDF di M3 (gli invii restano del trasporto di M2, con slot e trigger); sospensione per dinieghi di irragionevolezza > 2 % (≥ 50 risposte, altrimenti 2), contando solo le classificazioni applicate o umane (SCH-R40), ripresa solo manuale con nota (SCH-R42).
- **API REST** django-ninja su `/api/v1/` (07 § 4): pubblica in sola lettura (campagne pubbliche, pratiche oscurate, enti, registro pubblico, statistiche) e privata con token Bearer (crea campagna, carica enti JSON/CSV, prova, attivazione, sospensione, pratiche con `aggiornate_dopo`, messaggi, eventi, revisioni con decisione, coda di classificazione); `approvazione` con token → 403; paginazione limit/offset; OpenAPI su `/api/v1/openapi.json` e `/api/v1/docs`. Token `aco_<amb>_<prefisso>_<segreto>`, solo sha256 nel database, scadenza ≤ 365 giorni, revoca automatica se finisce nella query string (API-R16..R20).
- **MCP** (13, `aco/mcp.py`, SDK ufficiale `mcp` 2.3, `MCPServer`): `aco mcp` su stdio, profilo pubblico e privato in lettura, più `coda_da_classificare` (prenotazione di 15 minuti) e `classifica_risposta` (unica scrittura, MCP-R18b: proposta con gli stessi controlli dell'LLM, sempre in revisione, nessun cambio di stato); test di architettura sugli import (MCP-R17).
- **Interpretazione** (05, `aco/risposte/`): regole deterministiche prima (ricevuta di protocollo, risposta automatica: T11 automatica sopra soglia), libreria `llm` come extra `[llm]` e **impostazione spenta di default** (`llm_attivo`), istruzioni versionate `interpreta-v001` con schema JSON, temperatura 0, citazioni verificate alla lettera sul testo (LLM-R20); senza LLM proposta a parole chiave in revisione; conferma o correzione umana come riga separata e applicazione degli effetti di 03 WF-R45 (T11, T12, T13, T15, T17/T17c, T18, T23). Tabelle `chiamata_llm`, `interpretazione`, `revisione`, `api_token` di 01 § 5.10/5.12 (migrazione `0005`).

Manca per chiudere M4:
- collaudo con analisi-spesa-ict su ≥ 100 enti veri (oggi provato con 120 enti finti e la prova a secco) e invii reali (dopo il collaudo delle caselle di M3);
- ~~cache/ETag (API-R10), ambiti dei token, PATCH della campagna, riesame in blocco via API, profilo MCP HTTP con token (MCP-R12) e `prova_campagna`/`crea_bozza_pratica` via MCP~~: fatti il 2/12/2026 (#12, 07 rev. 0.9, 13 rev. 0.8); il riesame in blocco via API è solo anteprima, la conferma resta alla web e alla CLI (API-R22, D-24);
- notifica al proprietario per webhook disattivato e allarme all'amministratore oltre il log (canali di M6, #15);
- rampa con le condizioni di SCH-R21 (anomalie < 5 %, consegne ≥ 80 %), sospensione per anomalie PEC > 5 % e per casella, priorità fra campagne (§ 7);
- giuria di più LLM, misura sull'insieme di riferimento (05 § 6), estrazione da allegati con OCR (05 § 9), Presidio per i nomi liberi (oggi espressioni regolari, 05 § 8), solo fornitori locali per le pratiche private, allineamento del dominio fra prova a secco e giro quando il limite per dominio è acceso.

**Stato di M5 (2/12/2026): interfaccia web implementata e provata con il client di Django e in Chromium (computer e telefono) con axe-core (#14); verifica manuale con screen reader e dashboard pubblica completa da fare.** 301 test pytest (22 in `tests/test_web.py`, 9 dalle correzioni delle revisioni, 08 § 11 versione 0.4). Template Django con Bootstrap Italia (CDN, `ACO_CSS_URL` per servirlo in locale), italiano, mobile first; login semplice senza 2FA (`django.contrib.auth`). Fatto (dettaglio in 08 § 11): procedura guidata `/benvenuto/` (account, anagrafica, persona giuridica e rapporto, casella PEC con prova, documento, firma da foto o generata con anteprima animata, `giorni_fra_richieste_per_ente` con la spiegazione «per non dare noia all'ente»); pratiche (elenco, dettaglio con cronologia e messaggi, anteprima PDF, invio con conferma sullo sha256); campagne (creazione, righe CSV, prova a secco, approvazione da web, avvio, sospensione, avanzamento, riesame in blocco); coda di revisione delle risposte; impostazioni con la **cancellazione della posta estranea spenta di default** e modificabile dall'amministratore; pagine pubbliche e registro pubblico solo in modalità server. Dopo le revisioni: primo account da web solo in locale da 127.0.0.1 (in server `aco createsuperuser`), limite per ente modificabile solo dall'amministratore, password PEC mai rimandata al browser, approvazione solo del titolare, `ACO_ALLOWED_HOSTS`.

Manca per chiudere M5:
- ~~collaudo in un browser vero (telefono e computer) e verifica automatica con axe-core~~ (fatti con Playwright in CI, #14); restano tastiera e screen reader (PUB-R08);
- dashboard completa (PUB-R03/R04 con Chart.js locale), pagina ente, `/limiti/`, log pubblico con catena (08 § 4), `id_pubblico` casuale negli URL pubblici (PUB-R01);
- code `anomalie_pec`, `bozze_legali`, `pubblicazione`, `mappatura_enti`, presa in carico (OPS-R02), scorciatoie (OPS-R06), firma disegnata (FIR-R31) e cursore della soglia (FIR-R07);
- prova della casella con caselle PEC reali (le due che Fabio fornirà).

**Stato di M6 (2/12/2026): integrazione con l'osservatorio (analisi-spesa-ict) provata fino alla prova a secco su enti reali; invii reali da fare.** 305 test pytest. Fatto:
- **client Python** `aco.client` (colla su `httpx`, già nella base; nessun metodo per approvare) e guida [Programmare una campagna via API](../campagna-via-api.md);
- **PDF di prova per ente**: `GET /api/v1/campagne/{codice}/prova/{codice_ipa}.pdf`, lo stesso testo che partirebbe con codice `ACO-PROVA`, senza blob né eventi; solo con la campagna in `prova_a_secco` (altrimenti 409); **fac-simile**: senza firma e senza copia del documento d'identità (riquadro «FAC-SIMILE»), così non serve l'evento `firma.apposta` (FIR-R12, RICH-R22) e i PDF scaricati in massa non portano dati del richiedente (D-22); usa la versione del modello già legata alla campagna, quindi la GET non scrive nel database;
- **import IndicePA dal file reale** «amministrazioni.txt» (TSV, `cod_amm`…, riconosciuto da solo; 23.775 enti, sha256 `ef7b1a8d…`): risolve in parte il [da verificare] di ENT-R04c; il CSV con `Codice_IPA` resta il formato predefinito. Il TSV non porta codice ISTAT del comune né codice di categoria: quei campi **non si aggiornano** (restano i valori precedenti, nessuna riga di storico), ed `ente_locale_o_regione` si ricava dalla tipologia in parole (comuni, province, regioni, città metropolitane) [da verificare: corrispondenza con L4/L5/L6/L35/L45]; con `ACO_IPA_CAMPI` impostata l'errore lo dice;
- nell'osservatorio `tools/accesso_civico/campagna_aco.py` costruisce la campagna da `persistenti.json` e si ferma alla prova a secco; prova del 2/12/2026 su un'istanza locale con richiedente fittizio: 20 enti reali, prova ok, 20/20 PDF corretti, nessuno slot, pratica o messaggio.

Manca per chiudere M6: ~~categoria IPA in codice per gli enti nuovi importati dal TSV~~ (fatta, #13), approvazione e invii reali (dopo il collaudo delle due caselle PEC di Fabio), lettura notturna degli esiti dall'osservatorio, webhook.

**Collaudo finale (2/12/2026): l'MVP funziona fino alla prova a secco; mancano gli invii reali.** 306 test pytest, CI verde su Linux, macOS e Windows. Provato dal vivo da un'installazione pulita (`pip install .` in un venv nuovo, 18 s, 50 pacchetti; `uv` e `pipx` non presenti sul server): `aco init`, `aco serve`, procedura guidata completa da `/benvenuto/` (account, anagrafica, casella, documento, firma generata con anteprima, limite per ente), pagine riservate, import del file IndicePA reale (23.775 enti, 6 s), token, campagna di **120 enti reali** creata dall'osservatorio via API con `campagna_aco.py`, prova a secco ok, PDF fac-simile corretti, approvazione con token rifiutata (403) e attivazione prima dell'approvazione rifiutata (409); MCP su stdio con l'extra `[mcp]`. Corretti nel collaudo: la campagna privata non era leggibile via MCP (aggiunti `campagne_proprie` e `campagna_propria`, 13 0.7); la pagina iniziale di un'istanza nuova portava al login invece che alla procedura guidata. Aperte le issue [#9](https://github.com/hermescenter/accessociviconline/issues/9) (caselle PEC reali), [#10](https://github.com/hermescenter/accessociviconline/issues/10) (lancio della prima campagna), [#11](https://github.com/hermescenter/accessociviconline/issues/11) (uv/pipx, Windows e macOS dal vivo), [#12](https://github.com/hermescenter/accessociviconline/issues/12) (residui API), [#13](https://github.com/hermescenter/accessociviconline/issues/13) (categoria IPA dal TSV), [#14](https://github.com/hermescenter/accessociviconline/issues/14) (residui CLI e web). Al 2/12/2026 sera #11-#14 sono chiuse; aperte dopo: #15 (decisioni D-23, D-24), #16 (categorie), #17 (ambito soggettivo).

MCP nell'MVP: entra in sola lettura perché costa poco (un modulo ≤ 400 righe che chiama le funzioni dell'API, 13 MCP-R03); se il montaggio nell'app Django ASGI [da verificare] o il peso delle dipendenze (11 § 8, punto 3) lo rendono costoso, slitta subito dopo l'MVP senza bloccarlo.

**Fuori dall'MVP** (in ordine, vedi [roadmap](../roadmap.md)): LLM sulle risposte con coda di revisione (05); crawler di AT e dashboard della mappatura (06 § 3, § 5); campagne pubbliche, log pubblico, API e MCP pubblici, Telegram, statistiche trasversali (08, 10 § 8); difensore civico, potere sostitutivo, segnalazioni ANAC, firma PAdES (extra `[firma-digitale]`); invito a pubblicare (10 § 5); moduli degli enti (10 § 7); eseguibile Windows (12 LOC-R06); scala nazionale.

L'instradamento nell'MVP usa solo la PEC di IndicePA e le correzioni manuali (10 § 6); il crawler viene dopo.

## 6. Decisioni aperte per Fabio

Risolte il 1/12/2026 (decisioni A-F in `DECISIONI.md`) e tolte dalla tabella: D-01 (1 richiesta ogni N giorni, predefinito 7), D-05 (riesame in blocco per le mancate risposte), D-07 (la PEC mai partita consuma lo slot), D-11 (campagne pubbliche per qualunque utente; ruoli solo utente e amministratore). Risolte dalle decisioni G-L dello stesso giorno: D-03 (nessuna cifratura di base dati e file, decisione J) e D-08 (gestore PEC irrilevante, caselle configurate con SMTP e IMAP e limiti di invio per casella, decisioni H e I).

| # | decisione | proposta | dove |
|---|---|---|---|
| D-04 | invito a pubblicare: solo dopo documenti inviati per PEC, o anche quando l'ente dà un link fuori da AT? | solo dopo documenti per PEC, uno per pratica | 10 § 5 |
| D-06 | fase in cui si compilano i moduli degli enti | dopo campagne pubbliche ed escalation (fase 8) | 10 § 7, roadmap |
| D-09 | CLI degli assistenti in abbonamento solo per uso personale/sviluppo | sì; in produzione API o modelli locali | 05 § 2.2, 09 § 12 |
| D-10 | email non PEC per le notifiche (conferme, riepiloghi) | sì, mai verso gli enti | 10 ACC-R05, 04 SCH-R41 |
| D-12 | versione di Django: 5.2 LTS o 6.1 (richiede Python ≥ 3.12) | 5.2 LTS se django-ninja e huey non sono verificati su 6.1 (oggi `django>=5.2,<6`) | 11 § 8 |
| D-13 | MCP nella base o in un extra `[mcp]` (circa 15 pacchetti in meno); SDK `mcp` o `fastmcp` | extra incluso nell'installazione consigliata (oggi extra `[mcp]`, SDK `mcp` 2.x) | 11 § 8, 13 MCP-R05 |
| D-14 | tetto delle dipendenze della base (70, oggi 65 misurati) | alleggerire: certvalidator e MCP fuori dalla base, `httpx2` client unico | 11 DEP-R52 |
| D-15 | `structlog` nella base, in `[server]` o niente | solo `logging` stdlib | 11 § 8 |
| D-16 | limite 1 ogni N giorni per ente: in locale vale solo per l'istanza; serve un registro comune facoltativo? | registro comune facoltativo, dopo l'MVP | 04 SCH-R70, 12 § 9 |
| D-17 | firma in immagine obbligatoria o consigliata; inchiostro nero o blu | consigliata; blu | 14 § 6 |
| D-18 | MCP: sospensione di una campagna esponibile? ambito `mcp` separato sui token? | no nell'MVP; sì, ambito separato | 13 § 10 |
| D-19 | nome del comando: `accessocivico` con alias `aco` | sì (oggi il pacchetto installa solo `aco`) | 12 LOC-R32, 13 |
| D-22 | PDF di prova via API: fac-simile senza firma né documento d'identità (oggi) o completo con evento `firma.apposta` a ogni scaricamento? | fac-simile | 04, 14 |
| D-23 | ZIP della pratica e del blocco «I miei dati» (10 DLP-R02): generati alla richiesta e scaricati subito (oggi) o in un task huey con link autenticato valido 7 giorni? | alla richiesta; il task solo se gli ZIP in blocco diventano troppo grandi per una richiesta | 10 § 10 |
| D-24 | riesame in blocco: confermabile anche con un token API o solo da web e CLI (oggi: l'API mostra l'anteprima, la conferma risponde 403)? | solo web e CLI, come le altre approvazioni (API-R22) | 07 § 4.2, 03 WF-R09 |
| D-25 | invito a pubblicare nella richiesta: la v2 (modello 0.2) non lo contiene più; rimetterlo in una v3 o lasciarlo solo al seguito INV-R01? | rimetterlo come frase facoltativa dopo la revisione legale | 10 § 5, 17 CAT-R22 |
| D-26 | «parziale, utile»: basta l'esito `parziale` con il dettaglio dalla valutazione del ripiego (oggi) o serve un nuovo esito in 03 (migrazione della tabella `pratica`)? | dettaglio dalla valutazione, nessun nuovo esito | 03 § 3.2, 17 CAT-R34 |
| D-27 | casella PEC per le campagne: quale gestore e piano (per contratto molte caselle ordinarie vietano l'invio da programma) | **decisa da Fabio il 2/12/2026**: niente Legalmail Massiva (troppo costosa); più caselle economiche, anche di gestori diversi, con limiti misurati per casella e invii nelle 24 ore; caselle di invio e di ricezione separate. Restano aperte la scelta dei gestori e la domanda legale sull'invio notturno e sul domicilio di ricezione ([analisi](../analisi/limiti-gestori-pec.md) 0.2, `DECISIONI.md`) | 02 PEC-R03f, PEC-R05d, PEC-R20, PEC-R21b; 04 CAM-R03b, CAM-R03c, SCH-R43 |
| D-21 | primo account in modalità server: solo da terminale (`aco createsuperuser`, oggi) o codice monouso stampato da `aco init` da inserire in `/benvenuto/`? | solo da terminale | 08 § 11 |
| D-28 | campagna permanente: le righe conformi alle regole approvate entrano in coda senza approvazione di ogni campagna (cambia CAM-R06 e CAM-R12) | sì, dopo almeno 30 giorni di approvazione per lotto giornaliero (PERM-R16) senza righe respinte; valori iniziali 50 righe al giorno, campione 5 %, regole valide 90 giorni | 19 § 5, § 12 |

Restano anche i punti [da verificare] della revisione legale (sospensione dei termini per i controinteressati, sabato e patroni nelle scadenze, conservazione delle ricevute dopo una cancellazione GDPR), elencati in 01 § 12 e 03 § 13.

## 7. Registro delle revisioni

**Revisione 0.41 (15/12/2026, richiesta di Fabio, #33).** Le tre causali di rigetto: modello di richiesta 0.6 e modello `richiesta_generalizzato` v7, con una voce esplicita ciascuna per «non è massiva», «non è onerosa» e «non richiede elaborazione»; le stesse tre verifiche, con gli avvisi, nella nuova richiesta, nella pratica in bozza, nella categoria, nella prova a secco, nell'API e nell'MCP (17 0.4, CAT-R25; analisi legale 0.7). Requisiti 879 (+1).

**Revisione 0.40 (15/12/2026, richiesta di Fabio, #30).** Indicizzazione e anteprime della piattaforma: 08 0.11 (§ 3.1, PUB-R63..R72: robots, sitemap dinamiche, llms.txt, Open Graph con immagini generate, JSON-LD, tag di verifica dei motori, pagine pubbliche dell'ente e del documento) e 16 0.11 (DEMO-R14: in demo si indicizza solo la pagina d'accesso). Requisiti 878 (+11).

**Revisione 0.39 (15/12/2026, richiesta di Fabio, #29).** Interfaccia web rifatta con Bootstrap Italia 2.18.3 servito dalla piattaforma: 08 0.10 (§ 8.0, OPS-R30..R36). La decisione aperta D-20 è chiusa: niente CDN, come chiede PUB-R09. Requisiti 867 (+7).

**Revisione 0.38 (15/12/2026, richiesta di Fabio, #27).** 16 0.10 (DEMO-R13): pulsante «Entra nella demo» nella pagina di accesso dell'istanza demo e della piattaforma pubblica; requisiti 860 (+1).

**Revisione 0.37 (14/12/2026, decisione di Fabio).** Piattaforma pubblica dimostrativa su piattaforma.accessociviconline.it: 09 0.14 (DEP-R07 proxy HTTPS e CSRF, DEP-R08 istanza demo pubblica senza invii, iscrizioni disattivate, ripristino notturno), pagina di accesso con le credenziali demo e «Iscriviti» disattivato, pulsanti «Accedi» e «Iscriviti» sul sito; requisiti 859 (+2).

**Revisione 0.36 (14/12/2026, decisione di Fabio).** Modello di richiesta 0.5 e modello `richiesta_generalizzato` v6 con il paragrafo «Richiesta determinata e non onerosa» (17 0.3, CAT-R24), dopo l'analisi legale 0.6 (Ad. Plen. 10/2020, Cons. Stato 9470/2024 e 7973/2025); requisiti 857 (+1).

**Revisione 0.35 (14/12/2026, decisioni di Fabio del 13 e 14/12/2026, #24).** Istantanea pubblica settimanale dei dati: 08 0.9 (DL-R06..R09), comando `aco istantanea`, `tools/release/` e `pipeline/` con lo strumento comune degli altri progetti, `SNAPSHOTS.md`; stato in § 5.0; requisiti 856 (+4).

**Revisione 0.34 (9/12/2026, richiesta di Fabio, #21).** Lacune della demo colmate nel codice e nella demo: 01 0.13 (migrazione `0013`: `segnalata_anac`, `revisione.ricevuta_id`, `parere_garante`, stati e campi di `documento_ricevuto`, tipi di evento 13), 02 0.15 (revisioni aperte dal codice, smistamento, riformulazione, `invio.rinviato` una volta), 03 0.9 (T08, T16, T25, T26, T27, WF-R53), 05 0.13 (`parere_garante`, pacchetto `interpreta` v003), 07 0.12, 08 0.8 (code web), 09 0.13 (CLI), 11 0.6 (PyMuPDF in base), 15 0.3 (§ 12 attuazione minima), 16 0.9 (§ 14.1 chiuso), 20 0.3 (coda web delle estrazioni); stato in § 5.0; conteggio dei requisiti invariato (852).

**Revisione 0.33 (9/12/2026, richiesta di Fabio, #21).** Istanza demo: 16 0.8 con il § 14 (DEMO-R01..R12, attuato) e le lacune emerse (§ 14.1); 09 0.12 (comando `aco demo`, `--dati` anche dopo il sottocomando); 11 0.5 (`jsonschema` dichiarata nella base: l'installazione pulita non partiva); stato in § 5.0; pagina [Demo](../demo.md); conteggio dei requisiti rifatto (852).

**Revisione 0.32 (9/12/2026, decisione di Fabio D-32, #20).** Scambi della pratica e firme digitali come rumore tecnico: 02 0.14 (§ 8 riscritto, nessuna verifica S/MIME, `firma.py` e `A-FIRMA` tolti), 08 0.7 (§ 8.3, OPS-R20-R25), 20 0.2 (§ 2bis, ANR-R08, R09, R09b; `estrai-testo-v2`), 01 0.12 (`firma_gestore` tolta, `metadati_documento`, migrazione `0012`), 05 0.12 (pacchetto `descrivi` v001), 07 0.11 (API degli scambi), 09 0.11 (ARC-R08, R09), 11 0.4 (via `pyhanko-certvalidator`, base 37 pacchetti), 16 0.7; stato in § 5.0; conteggio dei requisiti rifatto (840).

**Revisione 0.31 (7/12/2026, decisioni di Fabio D-30 e D-31, #19).** Nuova sezione [20](20-analisi-risposte.md) (ANR-R01..R41, attuata): estrazione completa del testo, interpretazione solo via LLM con classificazione per documento, schema di estrazione per campagna, KPI dichiarativi, esportazione e webhook `estrazione.completata`; 05 0.11 (LLM-R36b, pacchetti completi, cache, costo, stato di § 4bis e § 9); 01 0.11 (§ 5.10bis: `testo_documento`, `schema_estrazione_versione`, `estrazione`; `chiamata_llm.chiave_cache` e `costo_eur`; migrazione `0011`); stato in § 5.0; conteggio dei requisiti rifatto (831).

**Revisione 0.30 (3/12/2026, decisione di Fabio D-29, #6).** Invii 7 giorni su 7 (04 0.15 LIM-08: esclusioni di calendario come opzioni dell'istanza spente; giorno valido, SCH-R04, SCH-R05, criterio 6), ritmo costante della distribuzione e della taratura (04 SCH-R02.6, 02 0.13 PEC-R05d e PEC-R20), 01 0.10 (LIM-R05), 09 0.10 (job e configurazione); politica di invio 0.11, analisi legale 0.4 (domanda 7 estesa ai festivi), API 0.7; stato in § 5.0; conteggio dei requisiti invariato.

**Revisione 0.29 (3/12/2026, proposta per Fabio, #18).** Nuova sezione [19](19-campagna-permanente.md) (PERM-R01..R28), **proposta**: campagna permanente alimentata ogni giorno via API dall'osservatorio, deduplicazione su tutta l'istanza, approvazione per regole (D-28, cambia CAM-R06) con l'alternativa prudente per lotto giornaliero, limite di righe nuove, campione, digest, pausa, ritiro automatico, esiti per riga e documenti restituiti con sha256. Conteggio dei requisiti rifatto (806). Nessun codice.

**Revisione 0.28 (2/12/2026, decisione di Fabio D-27, #6).** Più caselle PEC economiche invece di Legalmail Massiva: 02 0.12 (PEC-R03f ruoli delle caselle, PEC-R05d taratura dei limiti, PEC-R20 finestra 0-24, PEC-R21b lettura di tutte le caselle, PEC-R50b correlazione fra caselle, PEC-R13 `Reply-To` alla casella di ricezione), 04 0.14 (CAM-R03b pool di invio, CAM-R03c casella di ricezione, LIM-07 0-24, SCH-R02.5 distribuzione uniforme, SCH-R43 pausa e sospensione nel pool), 01 0.9 (`casella_pec.ruolo`, `casella_pec.taratura`, `campagna.casella_ricezione_id`, `campagna_casella`; migrazione `0010`), 09 0.9 (job `pec_taratura`); modello di richiesta 0.4 (`{pec_ricezione}`, modelli v5 e semplice v2), analisi legale 0.3 (domande 7 e 8), politica di invio 0.10, analisi dei gestori 0.2 con le prove archiviate (sha256) in `docs/analisi/prove-gestori-pec/`; D-27 decisa; conteggio dei requisiti rifatto (778).

**Revisione 0.27 (2/12/2026, #6).** [Analisi dei limiti dei gestori PEC](../analisi/limiti-gestori-pec.md) 0.1: default della casella 5 / 60 / **150** al posto di 100, che non aveva fonte (02 0.11 PEC-R05b, 01 0.8, 04 0.13 LIM-10 e SCH-R42); preset dei gestori come dati in `config/preset-pec.yaml` (02 PEC-R05c) con `tests/test_preset_pec.py`; migrazione `0009` di solo stato; nuova decisione aperta D-27 (quale casella per le campagne); politica di invio 0.9.

**Revisione 0.26 (2/12/2026, decisione di Fabio).** Prima richiesta singola, poi una aggregata al mese per ente: 04 0.12 con CAM-R04c e CAM-R04d (limiti `richiesta_singola` e `prima_richiesta_singola`, LIM-04c e LIM-04d); stato in § 5.0; conteggio dei requisiti rifatto; politica di invio 0.8.

**Revisione 0.25 (2/12/2026, allineamento di specifica e sito).** § 5.0 con lo stato reale di M1-M6, delle spec 17 e 18 e del modello di richiesta, e le issue aperte; voci «manca» già fatte barrate con l'issue; conteggio dei requisiti rifatto da `tools/controlla_docs.py --conta` (770, con la 18) e controllato in CI; sezioni 17 e 18 in ordine; T01-T33; decisioni del 2/12/2026 nell'intestazione; note sullo stato attuale di D-12, D-13, D-19. Versioni in testa allineate al registro in 01 (0.7), 02 (0.10), 06 (0.5), 08 (0.6, canale di sviluppo Telegram), 09 (0.8), 11 (0.3), 12 (0.5), 16 (0.6); 05 0.10 (versione in testa, stato del § 4bis, rimando a #8).

**Revisione 0.24 (2/12/2026, decisione di Fabio).** Nessun limite per dominio PEC destinatario di default: `INVII_GIORNO_DOMINIO` = 0 (LIM-05 disattivo), chiude la proposta delle revisioni 0.21-0.22. 04 0.10, 01 0.7, 02 0.10, 09 0.8, 10 0.12, 16 0.6; politica di invio 0.7.

**Revisione 0.23 (2/12/2026, ambito soggettivo).** Nuova sezione [18](18-ambito-soggettivo.md) (AMB-R01..R12): tabella `ambito_soggettivo` (migrazione `aco_enti 0003`), `aco ambito aggiorna [--da-file | --istantanea] [--forza]` e `aco ambito mostra`, istantanea del file aperto dell'osservatorio nel pacchetto, `GET /api/v1/pub/ambito` e `/ambito/{cf}`, modello `richiesta_generalizzato` v4 con il blocco facoltativo «Ambito di applicazione»; modello di richiesta 0.3.

**Revisione 0.22 (2/12/2026, correzione).** Il limite per dominio PEC torna a 3 al giorno di default (scenario prudente): togliere il limite era una proposta registrata per errore come decisione di Fabio. Due scenari (con limite / senza limite, `invii_giorno_dominio` = 0 d'istanza); 04 0.9, 01 0.6, 02 0.9, 09 0.7; politica di invio 0.6.

**Revisione 0.21 (2/12/2026, limite per ente e non per dominio; proposta, non decisione: vedi 0.22).** Il limite di invio vale per ente destinatario, non per gestore o dominio PEC: LIM-05 (`invii_giorno_dominio`) disattivo di default (`null` = nessun limite), accendibile da istanza o campagna come limite più stretto. 04 0.8 (LIM-05, LIM-R05/R06/R07, CAM-R05, CAM-R10.4, SCH-R02, SCH-R42, esempi), 01 0.5 (LIM-R05, CAMP-R01, CA-14), 02 0.8 (PEC-R06), 03 0.8 (WF-R30), 09 0.6 (config), 10 0.11 (INV-R02), 16 0.4 (TST-R52). Politica di invio 0.5.

**Revisione 0.20 (2/12/2026, fino a 10 CIG per richiesta, decisione di Fabio).** 04 0.7: CAM-R04 conta i **tipi** di documento (≤ 5, LIM-04 `tipi_documento_per_richiesta`), nuova CAM-R04b: fino a 10 CIG dello stesso ente per richiesta (LIM-04b `cig_per_richiesta`), ciascuno con gli stessi tipi, variabili `cig` e `contratti` (colonne `cig`, `oggetto_gara`, `anno_gara`). 17 0.2: campo `variabili_obbligatorie` (CAT-R14), modello `richiesta_generalizzato` v3 con l'elenco dei contratti (CAT-R23; v1 e v2 restano per le pratiche già create), esempi B, C, D senza CIG ripetuti nei documenti. 07 0.10: `cig` in `POST /api/v1/pratiche`. 10 0.10: RAP-R05 (organizzazione con il legale rappresentante, `aco richiedente organizzazione`, frase del PDF dal rapporto registrato). Politica di invio 0.4.

**Revisione 0.19 (2/12/2026, categorie di richiesta).** Nuova sezione [17](17-categorie-richiesta.md) (CAT-R01..R40): categoria di richiesta versionata e immutabile, formato `aco.categoria-richiesta/1` in YAML o JSON, gestione da web, API, CLI e MCP (sola lettura), campagne con categoria e override per riga, modello `richiesta_generalizzato` v2 conforme al modello di richiesta 0.2 (la v1 resta per le pratiche esistenti), confronto deterministico con il ripiego dopo un diniego o accoglimento parziale («parziale, utile» oppure riesame con argomenti), quattro categorie ICT di esempio in `esempi/categorie/`. 01 0.4 (tabelle), 04 0.6, 10 0.9, 11 (PyYAML), 13 0.9. Decisioni per Fabio: D-25, D-26.

**Revisione 0.18 (2/12/2026, #12 e #14).** 07 0.9: ETag e `If-None-Match` (API-R10), `PATCH` della campagna con `If-Match` (API-R08), ambiti `api`/`mcp` dei token (MCP-R13), anteprima del riesame in blocco via API (conferma solo web/CLI, D-24), `POST /api/v1/pratiche` in bozza, lettura dei documenti in audit (SEC-R09), ancora dell'audit nel registro pubblico (SEC-R15). 13 0.8: MCP su HTTP (`/mcp/pub`, `/mcp` con token, MCP-R07..R12), `prova_campagna` e `crea_bozza_pratica`. 10 0.8: esportazione in blocco da `/io/esporta/` e `aco pratica zip --tutte`; DLP-R02 resta a Fabio (D-23). 01: EVT-R03 ammette l'evento pubblico `audit.ancora`.

**Revisione 0.17 (2/12/2026, revisione di #14).** 03 0.7: la fine della sospensione non può precedere l'inizio (web, CLI, T14); date dalla CLI con errore leggibile; controllo di stato di T22 dentro la transazione. 10 0.7: ZIP `0600` con `O_EXCL`, nessuna sovrascrittura con `--out`, copie cancellate dopo 7 giorni, download con POST, eventi PEC dei messaggi nell'export, confine di fiducia della CLI.

**Revisione 0.16 (2/12/2026, issue #14).** 03 0.6 (classificazione manuale da CLI e web, T14, T22), 08 0.5 (Playwright e axe-core, zero violazioni gravi, job CI `browser`), 09 0.4 (CLI), 10 0.6 (ZIP della pratica, CLI per richiedenti e caselle; scostamento DLP-R02 proposto a Fabio). 347 test.

**Revisione 0.15 (2/12/2026, revisione di #12).** 07 0.8: segreto del webhook non salvato nelle risposte idempotenti, chiave prenotata prima della vista (409 se in corso), limite per IP sulle rotte pubbliche anche con token inventati, 429 e blocchi in audit, token in query bloccato e contato come fallimento, webhook su più IP, evento e audit all'eliminazione del webhook (338 test).

**Revisione 0.14 (2/12/2026, issue #12).** 07 0.7: webhook (firma Standard Webhooks, consegna huey con 6 tentativi, SSRF con risoluzione unica), `Idempotency-Key` 7 giorni, limiti di frequenza in SQLite (60/min IP, 600/min token, blocco dopo 5 token falsi), tabella `audit` append-only con catena, `aco verifica-audit`, `aco conservazione`. Stato di M4 aggiornato.

**Revisione 0.13 (2/12/2026, revisione di #13).** 06 0.5: tabella delle categorie IPA dal CSV open data con sha256, categorie non riconosciute visibili nell'import, numeri rigenerabili con `aco conta_categorie_ipa`.

**Revisione 0.12 (2/12/2026, issue #13).** 06 0.4: categoria IPA ricavata dal TSV «amministrazioni.txt» (ENT-R04d), filtri per categoria e regione verificati sul file reale (il conteggio dei requisiti in § 3 resta quello del 1/12).

**Revisione 0.11 (2/12/2026, collaudo finale).** Stato reale dopo il collaudo dal vivo in § 5; issue #9-#14.

**Revisione 0.10 (2/12/2026, M6).** Correzioni dalle revisioni: anteprima PDF solo in `prova_a_secco`, fac-simile senza firma e documento, nessuna scrittura nella GET; import del TSV senza cancellare codice ISTAT e categoria; D-22.

**Revisione 0.9 (2/12/2026, M6).** Stato di M6 in § 5: client, PDF di prova via API, import di «amministrazioni.txt», campagna dall'osservatorio.

**Revisione 0.8 (2/12/2026).** Correzioni di M5 dalle revisioni (08 0.4); D-21 aggiunta.

**Revisione 0.7 (2/12/2026, M5).** Stato di M5 in § 5: interfaccia web; D-20 aggiunta.

**Revisione 0.6 (1/12/2026, M4).** Stato di M4 in § 5: campagne, API REST, MCP e interpretazione delle risposte; LLM spento di default.

**Test (1/12/2026).** Aggiunta la 16 (batteria di test, decisione L).

**Revisione 1/12/2026 (decisioni G e J).** Indice e D-03 allineati: niente 2FA, niente cifratura di base dati e file (la cifratura AES-GCM citata nella nota della 0.3 è superata).

**Revisione 1/12/2026 (decisioni G-L).** Aggiunte le sezioni 15 (oscuramento, strada ibrida) e 16 (test) al conteggio: 701 requisiti; tolte D-03 e D-08, risolte.
