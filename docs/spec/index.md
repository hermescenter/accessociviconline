---
title: Specifica tecnica
description: "Indice della specifica tecnica di Accesso Civico Online: sezioni 01-10, glossario, requisiti per sezione, definizione dell'MVP e decisioni aperte per Fabio."
---

# Specifica tecnica

**Versione 0.3 (1/12/2026), bozza per revisione.** Dettaglia la [specifica funzionale](../specifica.md) fino al livello in cui si può scrivere il codice. Decisioni fisse (vedi `DECISIONI.md`): Python, solo SQLite autocontenuto, AGPL-3.0, solo PEC verso gli enti, al massimo 1 richiesta a settimana per ente su tutta la piattaforma, LLM configurabili, segnalazioni ANAC mai automatiche, riuso massimo di librerie. Il primo cliente via API è il progetto analisi-spesa-ict.

## 1. Sezioni

| # | sezione | di cosa parla |
|---|---|---|
| 01 | [Dominio e dati](01-dominio-dati.md) | schema SQLite (fonte di verità), eventi append-only, archivio sha256, slot settimanale, migrazioni |
| 02 | [PEC](02-pec.md) | caselle, invio SMTP, lettura IMAP, ricevute, firme, anomalie |
| 03 | [Workflow e termini](03-workflow-termini.md) | stati ed esiti (elenco unico), transizioni T01-T32, scadenze, sollecito, riesame, segnalazione ANAC |
| 04 | [Campagne e scheduler](04-campagne-scheduler.md) | caricamento, prova a secco, limiti, rampe, sospensioni, idempotenza |
| 05 | [LLM](05-llm.md) | fornitori configurabili, schema JSON, soglie, revisione umana, accuratezza |
| 06 | [Mappatura enti](06-mappatura-enti.md) | IndicePA, crawler di Amministrazione trasparente, instradamento, open data |
| 07 | [API e sicurezza](07-api-sicurezza.md) | API pubbliche e private, ruoli, webhook, cifratura, audit, GDPR |
| 08 | [Trasparenza, notifiche, interfaccia](08-trasparenza-notifiche-ui.md) | pagine pubbliche, log pubblico, Telegram, notifiche, code di revisione |
| 09 | [Architettura e operatività](09-architettura-operativita.md) | processi, job periodici, configurazione, CLI, deploy, backup, test |
| 10 | [Profilo, documenti, estensioni](10-profilo-documenti-estensioni.md) | profilo utente, più caselle, documenti per rapporto, PDF unico, invito a pubblicare, statistiche, download, abusi, parametri per ente (CIG) |

Regola di precedenza quando due sezioni sembrano dire cose diverse: lo **schema** è quello di 01 (più le tabelle di 10); **stati, esiti e transizioni** sono quelli di 03; i **numeri dei limiti** sono quelli della [politica di invio](../limiti-di-invio.md). Una differenza trovata è un errore da correggere, non una scelta.

## 2. Glossario

| termine | significato | esempio |
|---|---|---|
| **pratica** | una richiesta a un ente e tutto ciò che segue | `ACO-2026-7K3Q9M` |
| **campagna** | molte pratiche con lo stesso testo verso molti enti | `contratti-cloud-2026`, 800 comuni |
| **richiedente** | il soggetto giuridico che chiede: persona fisica o persona giuridica rappresentata | «Associazione Esempio APS», rappresentata da Mario Rossi |
| **utente** | chi ha un account sulla piattaforma; può gestire più richiedenti | |
| **casella** | casella PEC da cui si invia e su cui arrivano le risposte | `richieste@pec.esempio.it` |
| **slot** | il permesso di inviare una richiesta a un ente in una settimana | ente `c_h501`, settimana `2027-W03` |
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

Conteggio dei requisiti numerati distinti (`XXX-Rnn`) presenti in ciascun file al 1/12/2026; i criteri di accettazione sono a parte.

| sezione | prefissi | requisiti |
|---|---|---|
| 01 | UTE, RICH, PRA, LIM, EVT, MIG, GDPR, DATI, DOC… | 64 |
| 02 | PEC | 57 |
| 03 | WF | 36 |
| 04 | CAM, LIM, SCH | 43 |
| 05 | LLM | 48 |
| 06 | ENT | 33 |
| 07 | API, SEC, PRIV | 61 |
| 08 | PUB, LOG, DL, TG, NOT, OPS | 44 |
| 09 | ARC, CFG, CLI, DEP, BAK, OBS, INT, TST | 55 |
| 10 | PRF, CAS, RAP, PDF, INV, MAP, MOD, STA, ACC, DLP, EXT | 38 |
| **totale** | | **479** |

Il prefisso `LIM` compare in 01 (schema e vincoli) e in 04 (scheduler) con numeri diversi: per citarli si scrive sempre la sezione (`01 LIM-R03`, `04 LIM-R02`).

## 4. Che cosa è stato allineato nella 0.3

- «A settimana»: valgono **insieme** settimana ISO e 7 giorni mobili, vince la più restrittiva, finché Fabio non sceglie (01 LIM-R02, D-01).
- Slot mai liberati né cancellati, nemmeno dopo una non accettazione (`non_partito`, D-07).
- Errore PEC → stato `errore_invio` (03), mai chiusura automatica; elenco unico di stati ed esiti in 03, ripreso dal `CHECK` di 01.
- Cifratura unica: AES-256-GCM a busta (07 SEC-R06), al posto di Fernet (D-03).
- Tabelle `evento` e `slot_invio` definite una sola volta (01); nomi al singolare anche in 08.
- Ruoli: elenco unico di 01 (`utente`, `operatore`, `revisore_legale`, `amministratore`) con ambito su campagna; niente `operatore_campagna`.
- Segnalazione ANAC: due approvazioni distinte e RPCT in copia anche nella macchina a stati (03 WF-R40, WF-R44).
- Job periodici in un solo elenco e in un solo consumer (09 ARC-R20); Chart.js unica libreria dei grafici; Django ≥ 5.1 [da verificare].
- Nuova sezione 10 per le lacune: profilo, caselle multiple, documenti per rapporto, PDF unico, invito a pubblicare, statistiche aggregate, download, abusi, parametri per ente.

## 5. MVP: cosa entra nella prima release

**Obiettivo dell'MVP (release 1.0):** una persona o un piccolo gruppo invia richieste vere a enti veri, singole o in campagne **private**, segue ogni pratica fino alla chiusura con i termini di legge, e il primo cliente (analisi-spesa-ict) crea campagne e legge gli esiti via API. Nessuna pagina pubblica, nessun LLM obbligatorio.

Ordine di costruzione (ogni passo si chiude con i suoi criteri di accettazione prima del successivo):

| passo | contenuto | requisiti principali | si chiude quando |
|---|---|---|---|
| **M1. Fondamenta** | progetto Django, schema 01 con migrazioni e trigger, eventi con catena di hash, archivio sha256, import IndicePA, job periodici, backup | 01 CA-01…CA-07, CA-11; 09 ARC-R20, BAK; 06 § 2 | CA-01 verde su database vuoto; import IPA ripetibile |
| **M2. Nucleo PEC** | una o più caselle, invio SMTP, lettura IMAP, ricevute e `daticert.xml`, verifica firme, anomalie | 02 (tutta); 01 § 5.7 | 100 messaggi fra caselle proprie con tutti gli stati riconosciuti |
| **M3. Pratica singola** | profilo, richiedenti e documenti per rapporto, autorizzazioni sulle caselle, PDF unico con anteprima e approvazione, slot settimanale, scadenze, sollecito, riesame, classificazione **manuale** delle risposte, ZIP della pratica | 10 §§ 1-4, 10; 01 § 6; 03 T01-T24, T29-T32 | 10 richieste reali a 10 enti, ciclo completo, scadenze uguali al calcolo a mano |
| **M4. Campagne private e API** | caricamento da file e API, prova a secco, limiti, rampe, sospensioni, variabili per ente (CIG), API privata, token, webhook, riesame in blocco | 04; 07 § 4.2, § 5, § 6; 10 § 11; 03 WF-R09 | analisi-spesa-ict crea una campagna di ≥ 100 enti via API e riceve gli esiti per CIG |

**Fuori dall'MVP** (in ordine, vedi [roadmap](../roadmap.md)): LLM sulle risposte con coda di revisione (05); crawler di AT e dashboard della mappatura (06 § 3, § 5); campagne pubbliche, log pubblico, API pubblica, Telegram, statistiche trasversali (08, 10 § 8); difensore civico, potere sostitutivo, segnalazioni ANAC, firma PAdES; invito a pubblicare (10 § 5); moduli degli enti (10 § 7); scala nazionale.

L'instradamento nell'MVP usa solo la PEC di IndicePA e le correzioni manuali (10 § 6); il crawler viene dopo.

## 6. Decisioni aperte per Fabio

| # | decisione | proposta | dove |
|---|---|---|---|
| D-01 | «1 a settimana»: settimana ISO, 7 giorni mobili o entrambe? Esempio: venerdì 4/12 e lunedì 7/12 sono settimane diverse ma a 3 giorni | entrambe (la più prudente) | 01 LIM-R02 |
| D-02 | Django + django-ninja + huey al posto di «FastAPI o simile» | Django: admin, login, migrazioni già pronti | 09 § 12, specifica § 10 |
| D-03 | schema di cifratura | AES-256-GCM a busta, chiave master in credenziale systemd | 01 GDPR-R01, 07 SEC-R06 |
| D-04 | invito a pubblicare: solo dopo documenti inviati per PEC, o anche quando l'ente dà un link fuori da AT? | solo dopo documenti per PEC, uno per pratica | 10 § 5 |
| D-05 | riesame in blocco nelle campagne | sì per silenzio, no per dinieghi motivati | 03 WF-R09 |
| D-06 | fase in cui si compilano i moduli degli enti | dopo campagne pubbliche ed escalation (fase 8) | 10 § 7, roadmap |
| D-07 | uno slot la cui PEC non è mai partita (quota, non accettazione) conta come richiesta? | sì, conta (prudente) | 01 LIM-R03 |
| D-08 | gestore e numero di caselle PEC per il volume nazionale | da preventivi | 09 § 11 |
| D-09 | CLI degli assistenti in abbonamento solo per uso personale/sviluppo | sì; in produzione API o modelli locali | 05 § 2.2, 09 § 12 |
| D-10 | email non PEC per le notifiche (conferme, riepiloghi) | sì, mai verso gli enti | 10 ACC-R05, 04 SCH-R41 |
| D-11 | chi può creare campagne pubbliche | solo con approvazione di un amministratore | 10 ACC-R02 |

Restano anche i punti [da verificare] della revisione legale (sospensione dei termini per i controinteressati, sabato e patroni nelle scadenze, conservazione delle ricevute dopo una cancellazione GDPR), elencati in 01 § 12 e 03 § 13.
