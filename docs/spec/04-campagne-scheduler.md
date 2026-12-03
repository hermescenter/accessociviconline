---
title: "Specifica tecnica 04: campagne e scheduler"
description: "Come si carica una campagna, la prova a secco, il calendario di invio, il limite di 1 richiesta ogni N giorni per ente su tutta la piattaforma, rampe, sospensioni automatiche, priorità, idempotenza e ripartenza."
---

# 04 — Campagne e scheduler

**Versione 0.15 (3/12/2026), attuata in M4; invii reali da fare (#9, #10).** Riferimenti: [Politica di invio](../limiti-di-invio.md) (fonte dei limiti numerici), [Specifica](../specifica.md) § 7-8, `DECISIONI.md` (1/12/2026: al massimo 1 richiesta ogni N giorni per ente, predefinito 7, su tutta la piattaforma; 2/12/2026: nessun limite per dominio PEC). Se un numero qui e nella politica di invio non coincide, vale la politica di invio e questo file va corretto.

Prefisso dei requisiti: **CAM-** (campagne), **SCH-** (scheduler), **LIM-** (limiti).

## 1. Concetti

| termine | significato |
|---|---|
| **Campagna** | stessa richiesta (template) a molti enti. Ha `slug` e `ident` stabili (ripresi da froide, MIT), visibilità pubblica/privata, limiti, calendario. |
| **Pratica** | una richiesta verso un ente dentro una campagna (o singola, fuori campagna). |
| **Invio** | un messaggio PEC che *apre* una pratica. Conta nel limite per ente (1 ogni N giorni). |
| **Seguito** | sollecito, riesame, risposta a chiarimento, istanza al potere sostitutivo della stessa pratica. **Non** conta nel limite per ente (1 ogni N giorni); settimanale (politica di invio), ma rispetta orario, limiti della casella e, se attivo, il limite per dominio (LIM-05). |
| **Slot** | la riserva di un invio verso un ente: (ente, PEC normalizzata, giorno di invio, messaggio); un ente ha al massimo uno slot ogni N giorni. |
| **Settimana** | 7 giorni di calendario, come dice la politica di invio. |
| **Giorno valido** | dal 3/12/2026 (D-29) **ogni giorno**, sabato, domenica e festivi compresi; le esclusioni di LIM-08 (fine settimana, festivi, prefestivi, 5-25 agosto) sono opzioni dell'istanza, spente di default. Fuso `Europe/Rome`. |

> Regola unica (decisione di Fabio D-01, 1/12/2026): **al massimo 1 richiesta ogni N giorni per ente**, con N = `giorni_fra_richieste_per_ente` (predefinito 7). Serve a non dare noia all'ente. La vecchia doppia regola (settimana ISO + 7 giorni) è tolta: con N = 7 la sola distanza in giorni copre già il caso venerdì-martedì.

## 2. Caricamento della campagna

**CAM-R01.** Una campagna si crea da admin Django, da API privata (`POST /api/privata/campagne`) o da file. Formato del file: YAML per i metadati + CSV (UTF-8, separatore `,`) per l'elenco enti. Validazione con `pydantic`; lettura CSV con il modulo standard `csv`.

Esempio `campagna.yaml`:
```yaml
slug: contratti-cloud-2026
ident: spesaict-cloud-2026        # stabile, usato dal cliente analisi-spesa-ict
titolo: "Contratti cloud 2024-2025"
visibilita: pubblica
template: richiesta_cig.j2
richiedente: org:mxmap-it
casella: pec-campagne-1
priorita: 50                     # 0-100, default 50
limiti:                          # solo più restrittivi dei default (CAM-R05)
  invii_giorno_campagna: 200
calendario:
  inizio: 2027-01-11
  fine: 2027-06-30
```
Esempio `enti.csv`:
```csv
codice_ipa,parametri_json
c_h501,"{""cig"": [""A01B2C3D4E""], ""anno"": 2025}"
r_lazio,"{""cig"": [""Z1234567AB"", ""Z7654321BA""], ""anno"": 2024}"
```

**CAM-R02.** Per ogni riga: l'ente si risolve con il **codice IPA** su IndicePA (copia locale); la PEC destinataria viene dalla **mappatura enti** (spec 06: ad es. l'ufficio indicato in Amministrazione trasparente per l'accesso civico), con IndicePA come default; mai dal CSV. Per ogni pratica si registra la **fonte dell'indirizzo** (`indicepa` / `mappatura:<url>`). Righe con codice inesistente, ente cessato o senza PEC → scartate con motivo nel rapporto di caricamento; il resto della campagna si carica.

**CAM-R03.** Duplicati: la stessa coppia (campagna, ente) compare una volta sola (`UNIQUE(campagna_id, ente_id)`). Un CSV ricaricato non crea doppioni (vedi § 8).

**CAM-R03b.** Pool di caselle di invio (decisione di Fabio del 2/12/2026, D-27: più caselle PEC economiche, anche di gestori diversi, invece di una casella «massiva»). Una campagna ha una casella di invio principale (`campagna.casella`) e, se vuole, altre caselle di invio dello stesso richiedente (tabella `campagna_casella`, 01 § 5.5); solo caselle con ruolo `invio` o `invio_ricezione` (02 PEC-R03f). Ogni nuova richiesta va alla casella **disponibile** (attiva, non in pausa) con la **quota di capacità di oggi ancora libera** più alta (residuo / capacità di SCH-R42): un round-robin pesato sulla capacità, per cui due caselle da 150 e una da 300 ricevono un quarto, un quarto e metà delle richieste. Una pratica resta **legata alla casella da cui è partita** (`pratica.casella`): ricevute, solleciti, riesami e istanze al titolare del potere sostitutivo partono dalla stessa casella se è attiva (parametro d'istanza `seguiti_stessa_casella`, default 1); se è sospesa, da un'altra casella di invio del pool (con 0: sempre dal pool, per capacità residua). Il limite per ente (LIM-01) non cambia: lo slot è per ente, qualunque casella invii. Il budget di oggi della campagna usa la capacità delle caselle di invio non sospese del pool (SCH-R42). Cambiare il pool invalida la prova a secco (CAM-R12). Web, CLI (`--casella-invio`, ripetibile) e API (`caselle_invio`).

**CAM-R03c.** Casella di ricezione: una campagna (o l'istanza, parametro `casella_ricezione`) può indicare una casella di ricezione dedicata (ruolo `ricezione` o `invio_ricezione`), che è il **domicilio digitale per le risposte**: il modello di richiesta v5 la scrive come «Domicilio digitale per ogni comunicazione relativa alla presente istanza: {pec_ricezione}» e ogni messaggio la mette in `Reply-To` (02 PEC-R13), per la richiesta e per i seguiti. Senza casella di ricezione vale la casella di invio della pratica, come prima. Il software legge **sempre** la casella di ricezione e tutte le caselle di invio (02 PEC-R21b). Perché: la sospensione di una casella di invio da parte del gestore blocca anche la sua ricezione; con un domicilio separato le risposte degli enti continuano ad arrivare. Validità e opponibilità di un domicilio diverso dalla PEC mittente: domanda per gli avvocati ([analisi legale](../legale/analisi.md) § 7, domanda 8).

**CAM-R04.** Ogni richiesta chiede **al massimo 5 tipi di documento** individuati (per esempio «Contratto con il capitolato», «Offerta economica aggiudicata», «Documento con prodotto o piattaforma e localizzazione dei dati»), limite `tipi_documento_per_richiesta` (LIM-04). Il limite conta i **tipi**, non i contratti: lo stesso tipo chiesto per più CIG conta una volta (CAM-R04b). Una pratica che dopo l'accorpamento delle righe dello stesso ente supera il limite → errore di validazione (`variabili_non_valide: N tipi di documento, massimo 5`); lo sviluppatore **non** la spezza in più pratiche: due pratiche allo stesso ente violerebbero «1 richiesta aperta per ente per campagna».

**CAM-R04b.** Una richiesta può riferirsi a **fino a 10 contratti (CIG) dello stesso ente**, limite `cig_per_richiesta` (LIM-04b); per **ciascun** CIG si chiedono gli stessi tipi di documento della richiesta (della categoria, 17 CAT-R11, o della riga). Le righe dello stesso ente si accorpano: i CIG distinti di tutte le righe vanno nella variabile `cig` (elenco) e in `contratti` (elenco di `{cig, oggetto, anno}` dalle colonne `cig`, `oggetto_gara`, `anno_gara`); senza `riferimento` vale «CIG a, b, …». Oltre 10 CIG → errore di validazione (`variabili_non_valide: N CIG, massimo 10`), mai spezzata (come CAM-R04): chi ha più contratti con lo stesso ente li divide in campagne o giri successivi, che rispettano LIM-01. Senza categoria e senza documenti propri, i CIG diventano **un** tipo di documento («Contratto e atti relativi ai CIG …»), non un documento per CIG. Il modello `richiesta_generalizzato` v3 elenca i contratti uno per riga (17 CAT-R23). Decisione di Fabio Pietrosanti del 2/12/2026: riduce il numero di richieste verso lo stesso ente (10 contratti in una richiesta invece di 2-10 richieste a N giorni di distanza, LIM-01); il carico per l'ente cresce con i **tipi** di documento, mentre i contratti dello stesso ente si cercano negli stessi archivi e negli stessi fascicoli. Entrambi i limiti, come gli altri, una campagna li può solo stringere (CAM-R05).

**CAM-R04c.** Una campagna con il limite `richiesta_singola` (sì/no, default no; LIM-04c) contiene solo **richieste singole**: ogni pratica chiede **un solo tipo di documento** per **al massimo un contratto** (un CIG o nessuno). Una pratica che dopo l'accorpamento delle righe dello stesso ente ha più tipi o più CIG → errore di validazione (`variabili_non_valide: richiesta singola: N tipi di documento e M CIG, ammessi 1 tipo e al massimo 1 CIG`), mai ridotta d'ufficio. Senza categoria un CIG senza documenti propri diventa già un tipo («Contratto e atti del CIG …», CAM-R04b): per chiedere un tipo diverso per un CIG si usa una categoria con i documenti della riga.

**CAM-R04d.** Una campagna con il limite `prima_richiesta_singola` (sì/no, default no; LIM-04d) parte verso un ente **solo dopo** che l'ente ha avuto (slot di invio, LIM-R01) una richiesta di una campagna con `richiesta_singola`; con `giorni_fra_richieste_per_ente` di campagna a 30 (CAM-R05) la richiesta aggregata parte almeno 30 giorni di calendario dopo l'**invio** della singola, e le successive una ogni 30 giorni (LIM-01 conta tutte le campagne). Lo scheduler fa slittare le pratiche degli enti senza singola inviata (SCH-R02.4) e il calendario previsto le lascia senza data, con il motivo «in attesa della richiesta singola (CAM-R04d)». Una campagna non può avere insieme `richiesta_singola` e `prima_richiesta_singola` (aspetterebbe se stessa). Una richiesta di una campagna senza `richiesta_singola` non sblocca l'attesa. Decisione di Fabio Pietrosanti del 2/12/2026: la prima richiesta a ogni ente riguarda un solo documento (il più utile), il resto arriva aggregato dopo un mese, poi una richiesta al mese finché l'ente ne ha; la sequenza la compone il cliente (per esempio analisi-spesa-ict) con una campagna di richieste singole e campagne aggregate successive.

**CAM-R05.** I limiti di campagna possono solo essere **più restrittivi** dei default di istanza. Una campagna pubblica con un limite più largo è rifiutata al caricamento. La finestra oraria (`finestra_oraria`, LIM-07) è una coppia `[inizio, fine]` di ore intere: più stretta significa contenuta in quella d'istanza (es. `[9, 12]` dentro `[0, 24]`). In istanza privata l'amministratore può cambiare i default; la pagina pubblica mostra sempre i **limiti effettivi** di ogni campagna. Un limite che l'istanza non ha (valore `null`, come LIM-05 di default) una campagna lo può **accendere** con qualunque valore positivo (è più stretto di «nessun limite»); se l'istanza lo ha acceso, la campagna non lo può né allargare né spegnere.

**CAM-R06.** Stati della campagna: `bozza → provata → approvata → attiva ⇄ sospesa → conclusa` (più `annullata` da qualunque stato prima di `conclusa`). Solo `attiva` produce invii. Il passaggio `provata → approvata` richiede **una** di queste: (a) sessione web autenticata del proprietario della campagna; (b) CLI locale dello stesso utente. Nessun token, personale o di servizio, approva: riceve **403** (allineato a 07 API-R22 e SEC-R18). L'evento registra utente e mezzo. Anche la ripresa `sospesa → in_invio` (SCH-R42) si fa solo da web o CLI: con un token l'attivazione di una campagna sospesa riceve 403.

**CAM-R01b.** Una campagna può usare una **categoria di richiesta** versionata (destinatari, documenti richiesti ed esclusi, ripiego, finalità) e ogni riga può sovrascriverne le voci: regole in [17](17-categorie-richiesta.md) § 4 (CAT-R10..R13).

**CAM-R07.** Dopo il caricamento il template e i parametri sono **congelati**: si salva lo sha256 del template renderizzato per ogni pratica. Cambiare il template crea una nuova versione della campagna, valida solo per le pratiche non ancora inviate.

## 3. Prova a secco

**CAM-R10.** `provata` si raggiunge solo con una prova a secco riuscita. La prova (comando `manage.py prova_campagna <slug>` e bottone in admin) fa **tutto tranne inviare**:
1. risolve gli enti e le PEC (CAM-R02);
2. renderizza testo e PDF di ogni pratica (Jinja2 + fpdf2, 11 § 2), salvandone sha256;
3. esegue lo scheduler in modalità simulata (§ 4-6) e produce il **calendario previsto**: per ogni ente la data di invio stimata, tenendo conto degli slot già occupati da altre campagne;
4. produce un rapporto: righe scartate e motivo, enti che slittano per il limite per ente, durata stimata della campagna, carico per dominio PEC (dominio più carico e numero di pratiche, **solo informativo**; i giorni minimi dovuti a LIM-05 compaiono solo se LIM-05 è attivo), primi 5 PDF di esempio.

**CAM-R11.** La prova non scrive nella tabella `slot_invio` né in `invii`. Scrive solo in `prove_campagna` (rapporto JSON + data). Ripeterla è innocuo.

**CAM-R12.** Il calendario previsto è indicativo: lo stato reale cambia (altre campagne, sospensioni). La prova scade dopo 7 giorni e vale **solo** per lo sha256 del template e del CSV su cui è stata eseguita: qualunque cambio (template, CSV, parametri) la invalida e la campagna torna `bozza`.

Esempio di riga del rapporto:
```
c_h501  Comune di Roma  protocollo@pec.comune.roma.it  invio previsto 2027-01-12 09:20  (slot libero)
r_lazio Regione Lazio   ...                            invio previsto 2027-01-19 09:05  (slittato: slot 2027-W02 occupato da campagna "pnrr-1-2")
```

## 4. Limiti

Tutti i limiti numerici stanno in una tabella di configurazione dell'istanza (`limiti_istanza`) con i default della politica di invio, sovrascrivibili per campagna solo in senso restrittivo.

| id | limite | default | dove si applica |
|---|---|---|---|
| **LIM-01** | `giorni_fra_richieste_per_ente`: al massimo 1 richiesta ogni N giorni allo stesso ente, tutta la piattaforma. *Serve a non dare noia all'ente.* | **7** | trigger `trg_slot_n_giorni` (01 § 6) e controllo nella stessa transazione dello slot (LIM-R01); una campagna può solo aumentarlo |
| LIM-03 | richieste aperte per ente, per campagna | 1 | vincolo DB |
| LIM-04 | `tipi_documento_per_richiesta`: tipi di documento per richiesta (CAM-R04) | ≤ 5 | validazione al caricamento |
| LIM-04b | `cig_per_richiesta`: contratti (CIG) dello stesso ente per richiesta, ciascuno con gli stessi tipi (CAM-R04b) | ≤ 10 | validazione al caricamento |
| LIM-04c | `richiesta_singola`: ogni pratica un solo tipo di documento per al massimo un CIG (CAM-R04c) | no | validazione al caricamento; «sì» è sempre più stretto |
| LIM-04d | `prima_richiesta_singola`: la pratica parte solo dopo la richiesta singola all'ente (CAM-R04d) | no | scheduler e calendario previsto; «sì» è sempre più stretto |
| LIM-05 | `invii_giorno_dominio`: invii+seguiti al giorno verso lo stesso dominio PEC destinatario | **0 = nessun limite** (default, decisione di Fabio del 2/12/2026, LIM-R07); un'istanza (`parametro_istanza`) lo accende con un valore positivo; una campagna lo può accendere o stringere | scheduler, solo se attivo |
| LIM-06 | invii al giorno per campagna | ≤ 500, con rampa (§ 5) | scheduler |
| LIM-07 | finestra oraria (`finestra_oraria`) | **0-24** Europe/Rome nei giorni utili (7 giorni su 7 dal 3/12/2026, LIM-08), invii distribuiti in modo uniforme con variazione casuale (SCH-R02.5) a ritmo costante (SCH-R02.6); decisione di Fabio del 2/12/2026 (D-27), fino alla 0.13 era 9:00-12:00; una campagna può restringerla (es. `[9, 12]`) | scheduler e trasporto (02 PEC-R20) |
| LIM-08 | giorni vietati | **nessuno** di default: si invia 7 giorni su 7 (decisione di Fabio del 3/12/2026, D-29; fino alla 0.14: sabato, domenica, festivi nazionali, giorno prima di un festivo, 5-25 agosto). Le quattro esclusioni restano **opzioni dell'istanza**, spente di default: `invio_escludi_weekend`, `invio_escludi_festivi`, `invio_escludi_prefestivi`, `invio_escludi_agosto` (configurazione, `ACO_INVIO_ESCLUDI_*`). Nessuna esclusione tecnica: il gestore PEC accetta e consegna anche nei festivi | scheduler e trasporto (`giorno_utile`, 02 PEC-R20) |
| LIM-09 | sollecito | 1, al giorno 25 dalla consegna | scheduler (seguito) |
| LIM-10 | invii per casella PEC mittente: `max_per_minuto`, `max_per_ora`, `max_per_giorno` (01 `casella_pec`) | configurabili per casella; default dell'istanza 5 / 60 / 150 (02 PEC-R05b, dai limiti pubblicati dei gestori: [analisi](../analisi/limiti-gestori-pec.md)); capacità giornaliera con la formula di SCH-R42 | scheduler, nella transazione dello slot (02 PEC-R05) |
| LIM-11 | pausa della casella dopo un errore di limite del fornitore | 5, 15, 45 min, 2 h 15, poi giorno dopo (02 PEC-R18c) | trasporto + scheduler |

**LIM-R01.** Il limite si garantisce in due modi, entrambi obbligatori:
- **database**: il trigger `trg_slot_n_giorni` di 01 rifiuta due slot dello stesso ente a meno di N giorni; la stessa PEC destinataria conta come lo stesso ente, per i doppioni di IndicePA (06 ENT-R33);
- **codice**: il controllo si ripete nella **stessa** transazione `BEGIN IMMEDIATE` che inserisce lo slot: `SELECT max(giorno)` degli slot dell'ente *o* della stessa PEC; se < N giorni → slitta alla prima data utile; altrimenti `INSERT`.

Lo schema di `slot_invio` è **uno solo**, in [01 § 6](01-dominio-dati.md#6-vincolo-cardine-al-massimo-1-richiesta-ogni-n-giorni-per-ente): trigger degli N giorni, nessuna `DELETE`, stati `prenotato | usato | non_partito | fallito_consegna`.
Lo slot è legato al **messaggio**, non alla pratica: dopo una mancata consegna la pratica torna `in_coda` con un nuovo messaggio (spec 03, T08) e riceve un nuovo slot, non prima di N giorni.

Transazione con Django: il backend SQLite apre transazioni DEFERRED. Si imposta in `DATABASES['default']['OPTIONS']` `"transaction_mode": "IMMEDIATE"` (Django ≥ 5.1, note di rilascio 5.1 [da verificare sul testo]; vedi 09 § 1) e `"init_command": "PRAGMA journal_mode=WAL; PRAGMA busy_timeout=5000;"`. In alternativa, `BEGIN IMMEDIATE` a mano su una connessione dedicata. Un `IntegrityError` (`LIMITE_PER_ENTE`) o un controllo degli N giorni fallito → la pratica slitta (SCH-R02.4).

**LIM-R02.** Due casi distinti:
- **`non_accettazione`** (errore SMTP o ricevuta di non accettazione del gestore mittente, virus compreso): la PEC non è partita → slot marcato `non_partito`, **consumato** come gli altri (01 LIM-R03; mai `DELETE`; decisione di Fabio D-07);
- **`mancata_consegna`** (la PEC è partita ma non è arrivata): slot **consumato** (`fallito_consegna`), nuovo tentativo non prima di 7 giorni.

In entrambi i casi la pratica va in `errore_invio` (03 T06), non in coda: il nuovo tentativo parte da T08.

Quale ricevuta emetta davvero il gestore in caso di virus (non accettazione o mancata consegna) è [da verificare sulle regole tecniche PEC, DPR 68/2005 e DM 2/11/2005]; si classifica dalla ricevuta effettiva.

**LIM-R03.** LIM-03 con indice parziale:
```sql
CREATE UNIQUE INDEX una_aperta ON pratica(campagna_id, ente_id) WHERE stato <> 'chiusa';
```

**LIM-R04.** Le pratiche singole (fuori campagna) e le campagne private usano gli **stessi** slot: il limite è per istanza, non per campagna né per richiedente.

**LIM-R05.** Una sola regola: lo slot ha due chiavi, `ente_id` **e** `pec_norm` (LIM-R01). Due codici IPA con lo stesso indirizzo PEC (es. unione di comuni) hanno slot distinti che **si bloccano a vicenda**: chi arriva per primo prende la settimana e fa partire i 7 giorni per entrambi. Niente accorpamento su un «primo ente» (dipenderebbe dall'ordine di caricamento e da una PEC che può cambiare). Quanto spesso succede nei dati IndicePA: [da verificare].

**LIM-R06.** I limiti valgono anche per i **seguiti** solo per LIM-05 (se attivo), LIM-07, LIM-08, LIM-10. I seguiti hanno precedenza sugli invii nuovi (§ 7) perché sono legati a pratiche già aperte.

**LIM-R07.** **Nessun limite per dominio PEC** (decisione di Fabio del 2/12/2026, DECISIONI.md). LIM-05 è **disattivo di default** (`INVII_GIORNO_DOMINIO` = 0, cioè `invii_giorno_dominio` = `null` nei limiti effettivi). Perché: molti enti condividono domini PEC di gestori (`pec.it`, `legalmail.it`) o di reti regionali (`pec.regione.lombardia.it`); il vecchio limite di 3 al giorno per dominio rallentava le campagne senza proteggere l'ente. Il «non dare noia» si governa per ente (LIM-01, LIM-03); l'antispam dei gestori si governa con i limiti della casella mittente (LIM-10, 02 PEC-R05/R06). Resta:
1. un'istanza lo riaccende con la riga `invii_giorno_dominio` di `parametro_istanza` (01 § 6): un valore positivo è il limite, 0 lo lascia spento; una campagna con `limiti.invii_giorno_dominio` lo può solo stringere (CAM-R05); se l'istanza l'ha spento, un valore positivo è sempre più stretto di «nessun limite»;
2. la prova a secco mostra il carico per dominio come informazione (CAM-R10.4); come vincolo solo se attivo.
3. vale il più stretto fra istanza e campagna: un `null` salvato in una campagna non spegne un limite acceso dopo nell'istanza.
Esempio: 10 comuni diversi con PEC `@pec.it` partono lo stesso giorno con il default; con l'istanza a 3 partono in 4 giorni (3+3+3+1). Senza limite partono insieme se la rampa (SCH-R20) e la casella (SCH-R42) lo consentono.
L'elenco dei domini condivisi è una tabella di configurazione con la fonte di ogni riga.

## 5. Rampe

**SCH-R20.** Ogni campagna parte con una rampa sul LIM-06: settimana 1 → 50/giorno, settimana 2 → 200/giorno, dalla settimana 3 → 500/giorno (o il limite di campagna se più basso). Le settimane contano dal primo giorno con almeno un invio, non dalla data di inizio.

**SCH-R21.** Il passo successivo della rampa scatta solo se nella settimana precedente: nessuna sospensione automatica, anomalie PEC < 5 %, almeno l'80 % delle PEC inviate ha ricevuta di consegna. Altrimenti si resta al passo corrente e il proprietario della campagna riceve un avviso.

**SCH-R22.** Dopo una sospensione la campagna riparte dal passo **precedente** a quello in cui era (minimo 50).

## 6. Calendario e calcolo del prossimo invio

**SCH-R01.** Lo scheduler è un task periodico **huey** (`SqliteHuey`, file `coda.db` separato da `dati.db`), con `@periodic_task(crontab(minute='*/5'))`. Nessuno scheduler scritto da noi. I giorni festivi si calcolano con la libreria **`holidays`** (`holidays.Italy()`); Pasquetta inclusa; patroni locali esclusi.

**SCH-R07.** huey esegue i task periodici solo nel consumer avviato con i periodici attivi; due consumer così duplicano i giri. Requisito: **un solo** processo consumer con i periodici attivi; gli altri worker con i periodici disattivati (opzione `-n`/`--no-periodic` [da verificare nella versione scelta]). La riconciliazione di SCH-R61 parte dall'hook `@huey.on_startup()` se esiste nella versione scelta [da verificare]; altrimenti da un comando `ExecStartPre` in systemd.

**SCH-R02.** Ciclo di un giro (per ogni campagna, dentro la sua finestra LIM-07, altrimenti la salta):
1. legge le campagne `attive`, ordinate per priorità (§ 7);
2. per ogni campagna calcola il budget residuo di oggi: `min(rampa, limite campagna) − invii di oggi`;
3. prende le pratiche `in_coda` con `prossimo_tentativo <= ora`, in ordine stabile (`priorita desc, id asc`);
4. per ognuna: controlla LIM-05 (se attivo), LIM-08, LIM-10, LIM-01; prova a riservare lo slot (LIM-R01); se riesce, accoda il task huey `invia_pec(pratica_id)` e marca la pratica `in_invio`; se no, imposta `prossimo_tentativo` al primo giorno valido dopo N giorni dall'ultimo slot e registra il motivo;
5. distribuisce gli invii nella finestra in modo **uniforme con variazione casuale** (D-27): a ogni giro (ogni 5 minuti) la quota è il budget residuo di oggi diviso per i giri rimasti fino alla chiusura della finestra; la parte frazionaria diventa un invio in più con quella probabilità. Con 0-24 un budget di 150 fa in media un invio ogni 10 minuti, a istanti irregolari, senza raffiche a mezzanotte; con 9-12 lo stesso calcolo su 36 giri. Ogni pratica va alla casella scelta da CAM-R03b; se nessuna casella del pool può inviare, il giro della campagna si ferma.
6. **ritmo costante** (SCH-R02.6, decisione di Fabio del 3/12/2026, D-29): la quota di un giro non supera mai `1,2 × tetto di oggi / giri della finestra` (288 giri in 24 ore; il margine del 20 % assorbe la variazione casuale, senza di esso un giorno su 23 a 50 invii resterebbe sotto l'80 % e non sarebbe «provato»), dove il tetto di oggi è `min(rampa, limite di campagna, capacità del pool)`; un avvio a metà giornata, una pausa di casella o un giro saltato **non** si recuperano con una raffica (il residuo del giorno resta non inviato). Le caselle del pool ricevono le pratiche in proporzione alla capacità (CAM-R03b), quindi ogni casella invia anch'essa a ritmo costante: con 3 caselle a 50 al giorno (inizio della taratura, 02 PEC-R05d) e tetto 150, in media un invio del pool ogni 9,6 minuti e uno per casella ogni 28,8 minuti. Così la taratura **misura i limiti a ritmo costante** al valore corrente e li alza gradualmente (+25 % dopo un giorno provato). Il giorno è quello di calendario Europe/Rome: a mezzanotte il residuo riparte dal tetto del nuovo giorno (nessun riporto); un messaggio accodato alle 23:58 e partito alle 0:03 conta nel giorno di partenza per i limiti della casella (02 PEC-R05) e nel giorno di accodamento per il budget della campagna. Attuata in `aco/pec/finestra.py` (`quota_giro` con `tetto`, `giri_finestra`, `MARGINE_RITMO`) e `aco/campagne/servizi.py` (`tetto_oggi`, `giro`); test `test_ritmo_costante_della_taratura`, `test_ritmo_costante_senza_recupero` in `tests/test_pec_unita.py`.

**SCH-R03.** Un ente che slitta **non** blocca gli altri: si passa al successivo. Il motivo dello slittamento è visibile nella dashboard e, per campagne pubbliche, nel log pubblico («slittato al 2027-01-18: ente già contattato negli ultimi 7 giorni»; senza dire da quale campagna se privata).

**SCH-R04.** Solo con l'opzione `invio_escludi_prefestivi` accesa (LIM-08; spenta di default dal 3/12/2026): prefestivo = giorno prima di un festivo di `holidays.Italy()` (che non include le domeniche; non si aggiungono). Esempio con l'opzione accesa: 24/12 → niente invii; 31/12 → niente (1/1 festivo). Di default (D-29) si invia anche in questi giorni.

**SCH-R05.** (Conta solo se l'istanza accende un'esclusione di LIM-08: di default ogni giorno è valido.) La data del sollecito calcolata in 03 (`anticipa_feriale`) resta anticipata al giorno feriale: regola dei termini non toccata dalla D-29 [proposta: allinearla ai giorni di invio, da decidere con Fabio]. Un seguito che cade su un giorno non valido si anticipa al **giorno valido** precedente (mai al sabato o alla domenica), senza posticiparlo oltre la scadenza dell'ente. Eccezione agosto: se il giorno 25 cade nel 5-25 agosto, il sollecito si sposta al primo giorno valido **dopo** il 25 agosto, se è ancora prima di S1; altrimenti si salta e se ne registra il motivo.

**SCH-R06.** L'ora usata è quella del server convertita in `Europe/Rome` con `zoneinfo`. Cambio d'ora: la finestra resta in ora locale (0-24, o quella della campagna).

## 7. Priorità

**SCH-R30.** Ordine di servizio in un giro:
1. seguiti **già approvati** da un umano (WF-R05) con scadenza calcolata entro 3 giorni (S_tar: ricorso al TAR, 30 gg, art. 116 c.p.a. [da verificare]). Il richiedente non ha un termine di legge per il riesame; il riesame non è mai automatico. L'istanza al potere sostitutivo (art. 2 c. 9-bis L. 241/1990) per l'accesso civico generalizzato è [da verificare]: il d.lgs. 33/2013 art. 5 c. 7 prevede il riesame al RPCT;
2. altri seguiti (solleciti, risposte a chiarimenti, riesami approvati senza scadenza vicina);
3. **pratiche singole** di utenti (non in campagna);
4. campagne per `priorita` decrescente; a parità, quella con meno invii nella settimana (equità round-robin);
5. dentro la campagna: `priorita` della pratica, poi `id`.

**SCH-R31.** Contesa sullo stesso ente: se due campagne vogliono lo stesso ente entro gli stessi N giorni vince quella servita prima secondo SCH-R30; l'altra slitta. Per evitare che una campagna enorme blocchi per mesi un ente, una pratica slittata **3 volte** guadagna +10 di priorità per ogni ulteriore slittamento (massimo 100). Il +10 non basta se le concorrenti sono già a 100: c'è quindi un **tetto all'età**: dopo **5 settimane valide** di attesa per lo stesso ente, vale FIFO assoluto per ente (vince la pratica che aspetta da più tempo, a prescindere dalla priorità; solleciti esclusi).

**SCH-R32.** La priorità di campagna la cambia solo il proprietario della campagna o un amministratore; da API privata è accettata solo nell'intervallo 0-70 (le priorità alte restano decisione umana).

## 8. Sospensioni automatiche

**SCH-R40.** Un controllo (task huey ogni 15 minuti, più a fine giornata) sospende la campagna (`attiva → sospesa`) quando:
- anomalie PEC (non accettazione, mancata consegna, preavviso, virus) > **5 %** degli invii delle **ultime 24 h con esito noto** (accettazione + consegna o anomalia), con almeno 20 invii (sotto 20: soglia assoluta di 3 anomalie). Le ricevute di mancata consegna possono arrivare fino a 24 h dopo: gli invii senza esito non entrano nel denominatore;
- dinieghi motivati da «irragionevolezza» o carico eccessivo > **2 %** delle risposte classificate (sui 30 giorni mobili, almeno 50 risposte; sotto 50: 2 dinieghi del genere). La classificazione viene dall'LLM, ma se la confidenza è bassa la risposta conta solo dopo conferma umana;
- la casella PEC mittente restituisce errori di autenticazione, oppure va in `sospesa` (02 § 4.2) dopo 5 pause consecutive per limite del fornitore (02 PEC-R18e): con una sola casella di invio la campagna si sospende; con un pool vale SCH-R43. Una singola pausa per limite del fornitore **non** sospende la campagna: i nuovi invii vanno sulle altre caselle del pool o, con una sola casella, aspettano la fine della pausa.

**SCH-R43.** Pausa e sospensione di una casella del pool (D-27). Una casella in **pausa** (02 PEC-R18c) non riceve nuove richieste finché la pausa dura: il giro le manda alle altre caselle disponibili (avviso nel log). Una casella che va in **`sospesa`** o `dismessa` (blocco del gestore, credenziali, errori SMTP, limite del fornitore) esce dal pool: per ogni campagna in invio che la usa si scrive l'evento `campagna.casella_esclusa` (casella, motivo, ruoli, caselle rimaste, messaggi in coda su quella casella), che è l'**avviso** al proprietario (registro; la notifica personale su Telegram arriva da quell'evento con le notifiche di 08); se non resta **nessuna** casella di invio attiva la campagna si sospende (SCH-R41). Le richieste già in coda sulla casella sospesa (al massimo quelle di un giro) restano legate a lei: il messaggio è già composto con quel mittente e quell'impronta; ripartono quando torna attiva o si decidono a mano. Se la casella sospesa è la **casella di ricezione**, l'avviso lo dice: le risposte non si leggono finché non torna attiva (02 PEC-R21b); per questo la casella di ricezione non si usa per inviare (02 PEC-R03f). La ripresa di una casella è manuale (`aco pec riprendi`), e con lei torna nel pool.

**SCH-R42.** I limiti si sommano: un invio parte solo se rispetta insieme LIM-01 (`giorni_fra_richieste_per_ente`), LIM-05 (solo se attivo), LIM-06 (con rampa), LIM-07/08, LIM-10 e se la casella non è in pausa (LIM-11). Nel calcolo del prossimo invio (§ 6) il budget di oggi di una campagna è anche limitato dalla capacità residua delle sue caselle. Capacità giornaliera di una casella = min(`max_per_giorno`, `max_per_ora` × ore della finestra, `max_per_minuto` × minuti della finestra), con la finestra della campagna (LIM-07: 24 ore e 1.440 minuti di default, 3 ore e 180 minuti con 9-12); un limite `NULL` non conta. Esempio con 24 ore: 5 / 60 / 150 (default) → min(150, 1440, 7200) = 150; 10 / 20 / 500 → min(500, 480, 14400) = 480 (con 9-12: 60); 2 / 20 / 50 (inizio della taratura, 02 PEC-R05d) → 50. La capacità di una campagna è la somma delle capacità delle caselle di invio non sospese del suo pool (CAM-R03b): tre caselle da 200 al giorno → 600. Residuo di oggi = capacità − invii di oggi (compresi i messaggi in coda non ancora partiti). La prova a secco (§ 3) usa la stessa formula per stimare la durata e segnala quale limite fa da collo di bottiglia.

**SCH-R41.** Effetti della sospensione: nessun nuovo invio; i task `invia_pec` già accodati ma non partiti vengono annullati (non hanno slot: lo slot si prenota solo subito prima dell'SMTP, 01 LIM-R01); i **seguiti continuano** (le scadenze di legge non si fermano). Notifica al proprietario della campagna via **Telegram personale e notifica in app** (non per email: la casella PEC campagne non si usa per notifiche; un'email da SMTP non PEC è decisione da chiedere a Fabio) e, per le campagne pubbliche, riga nel log pubblico con il motivo e le cifre.

**SCH-R42.** La ripresa è **solo manuale** (proprietario della campagna o amministratore), con una nota obbligatoria. Mai ripresa automatica.

**SCH-R43.** Sospensione globale («freno d'emergenza»): un flag d'istanza `invii_bloccati` ferma tutti gli invii nuovi e i seguiti non urgenti. Comando `manage.py freno on|off`.

**SCH-R44.** Nessuna sospensione o ripresa produce segnalazioni ad ANAC: quelle restano sempre manuali.

## 9. Idempotenza

**SCH-R50.** Ogni invio ha una chiave di idempotenza = `Message-ID` generato con `email.utils.make_msgid(domain=...)` e **salvato nel DB prima** di aprire la connessione SMTP. Stati della pratica nello scheduler: `in_coda → in_invio → inviata` (poi la macchina a stati PEC della sezione dedicata).

**SCH-R51.** Il task `invia_pec(pratica_id)`:
1. in transazione: se lo stato non è `in_invio` → esce senza fare nulla (task duplicato);
2. se `smtp_iniziato_il` è valorizzato e c'è una ricevuta di accettazione con `X-Riferimento-Message-ID` uguale → marca `inviata` ed esce (invio già avvenuto);
3. se `smtp_iniziato_il` è valorizzato, nessuna ricevuta, e non è trascorsa la **finestra di accettazione** della casella → riprogramma il controllo, **non reinvia**;
4. se `smtp_iniziato_il` è valorizzato, finestra trascorsa, nessuna ricevuta e nessun errore SMTP registrato → `da_verificare` e coda di revisione umana. **Mai reinvio automatico** al buio;
5. altrimenti (`smtp_iniziato_il` vuoto, primo tentativo): genera l'.eml e il suo sha256 e li salva; scrive e **committa** `smtp_iniziato_il`; invia **esattamente quei byte** (`smtplib.SMTP_SSL.sendmail` con il messaggio serializzato); marca `inviata`.

La finestra di accettazione è un parametro per casella (default 30 minuti, [da verificare per gestore]), coerente con `senza_ricevute_24h` della spec 03.

**SCH-R52.** Il ricaricamento di un CSV aggiorna solo le pratiche ancora in `bozza`/`in_coda`; quelle già inviate non cambiano. Il caricamento restituisce un riepilogo: nuove, aggiornate, invariate, scartate.

**SCH-R53.** Le API private di creazione accettano l'header `Idempotency-Key`; la stessa chiave entro **7 giorni** restituisce la stessa risposta (un cliente batch come analisi-spesa-ict può ripetere a giorni di distanza). Per le campagne c'è anche l'idempotenza naturale su (`ident` campagna, codice IPA), già garantita da CAM-R03. Prima di scrivere la tabella `chiavi_idempotenza` si cerca un pacchetto mantenuto per Django/django-ninja [da verificare quale].

## 10. Ripartenza

**SCH-R60.** Tutto lo stato sta in `dati.db` e `coda.db`; nessuno stato solo in memoria. Il consumer huey e il web sono servizi systemd con `Restart=on-failure`.

**SCH-R61.** All'avvio del consumer (hook `@huey.on_startup()`) una procedura di riconciliazione:
- pratiche `in_invio` senza Message-ID → tornano `in_coda`, slot liberato;
- pratiche `in_invio` con Message-ID → si applica SCH-R51 passi 2-4 (si leggono prima le ricevute via IMAP);
- slot `riservato` da più di 2 ore senza pratica `in_invio`/`inviata` → liberati, con log.

**SCH-R62.** Fermo lungo (es. server spento 3 giorni): lo scheduler **non recupera** gli invii persi concentrandoli; riparte dal budget del giorno corrente. I seguiti scaduti durante il fermo vengono mostrati al proprietario della campagna come «in ritardo per fermo» e inviati al primo giro valido.

**SCH-R63.** Ripristino da backup (Litestream/snapshot): dopo il ripristino lo scheduler parte con `invii_bloccati = on` finché un amministratore non ha riconciliato le ricevute IMAP con il DB (comando `manage.py riconcilia_pec --dal <data>`), per non reinviare PEC già partite dopo l'ultimo backup.

## 11. Casi limite

| caso | comportamento atteso |
|---|---|
| Stesso ente in due campagne attive, entro N giorni | la prima per priorità prende lo slot, l'altra slitta di N giorni (SCH-R31) |
| Ente cambia PEC su IndicePA fra caricamento e invio | si usa la PEC aggiornata al momento dell'invio; il cambio è registrato nella pratica |
| Ente soppresso dopo il caricamento | pratica `chiusa` con esito `annullata_ente_cessato`, nessuno slot consumato |
| Mancata consegna | slot `fallito_consegna`; nuovo messaggio con nuovo slot non prima di 7 giorni, solo dopo verifica della PEC (mappatura/IndicePA) |
| Non accettazione (anche per virus) | slot liberato (LIM-R02) |
| Invio venerdì, nuovo tentativo martedì (N = 7) | non si invia: mancano 7 giorni (LIM-01); primo giorno valido dal venerdì successivo |
| Campagna con 23.000 enti e limite 500/giorno | con la rampa (SCH-R20): settimana 1 = 250, settimana 2 = 1.000, poi 2.500/settimana → circa 11 settimane (circa 54 giorni validi), di più con festivi, prefestivi, 5-25 agosto, capacità della casella (SCH-R42) e LIM-05 se attivo; la prova a secco lo mostra |
| Budget del giorno esaurito alle 10:30 | i giri successivi non inviano nuovi, solo seguiti |
| 24/12 è lunedì | nessun invio (vigilia di festivo); lo slot resta disponibile per gli altri giorni |
| Settimana di Ferragosto (5-25 agosto) | nessun invio; seguiti approvati con scadenza vicina sì [da confermare con Fabio]; sollecito spostato come da SCH-R05 |
| Seguito e invio nuovo allo stesso dominio, LIM-05 acceso a 3 e già raggiunto | il seguito urgente passa avanti; l'invio nuovo slitta al giorno dopo |
| 10 enti diversi con PEC sullo stesso dominio `pec.it`, default (nessun limite per dominio) | partono tutti lo stesso giorno se rampa e casella lo consentono; `pec.it` con 10 pratiche, senza giorni minimi |
| come sopra, istanza con `invii_giorno_dominio` = 3 (limite riacceso) | partono in 4 giorni (3+3+3+1); il rapporto della prova a secco mostra `pec.it` con 10 pratiche e 4 giorni minimi |
| Due worker huey prendono la stessa pratica | il secondo trova lo stato non `in_invio` o lo slot già preso ed esce (SCH-R51.1) |

## 12. Librerie (riuso)

| bisogno | libreria |
|---|---|
| coda e task periodici | `huey` (`SqliteHuey`, `periodic_task`, `crontab`) |
| festivi italiani | `holidays` |
| fusi orari | `zoneinfo` (standard) |
| validazione caricamento | `pydantic` |
| CSV / YAML | `csv` (standard), `PyYAML` |
| admin, ruoli, migrazioni | Django |
| API | django-ninja |
| backup continuo di SQLite | Litestream (strumento esterno in Go, Apache-2.0), solo modalità server e facoltativo |

Licenze: il progetto è **AGPL-3.0**. Le dipendenze elencate hanno licenze compatibili: huey MIT, holidays MIT, pydantic MIT, Django BSD-3, django-ninja MIT [da verificare], PyYAML MIT, Litestream Apache-2.0 (processo separato, non collegato al codice).

Codice nostro: il ciclo di SCH-R02, la riconciliazione di SCH-R61, i controlli di SCH-R40. Tutto il resto è configurazione.

## 13. Criteri di accettazione

1. **Test di concorrenza**: (a) 8 thread provano a riservare lo stesso ente nello stesso giorno → esattamente 1 riesce; (b) 8 thread provano a riservare lo stesso ente a 4 giorni da un invio precedente (N = 7) → nessuno riesce; (c) due enti con la stessa PEC → 1 solo slot; (d) con N = 14 un tentativo a 10 giorni è rifiutato.
2. Due campagne con 100 enti in comune: dopo 4 settimane simulate (orologio finto, `freezegun` o `time-machine`), nessun ente ha due invii a meno di N giorni.
3. Una campagna pubblica con `invii_giorno_campagna: 1000` viene rifiutata al caricamento.
4. Prova a secco su 1.000 enti: nessuna riga in `slot_invio` né in `invii`; rapporto con date previste e motivi di slittamento.
5. Rampa: in un test simulato la campagna invia al massimo 50/giorno nella prima settimana, 200 nella seconda, 500 dalla terza; con orologio finto e ricevute iniettate che portano le anomalie al 6 % degli invii con esito noto nelle ultime 24 h, la campagna è `sospesa` entro 15 minuti (orologio finto) e non riparte da sola.
6. Di default (D-29) si invia ogni giorno, sabato, domenica, festivi, prefestivi e agosto compresi (`test_default_7_giorni_su_7`); con le opzioni di LIM-08 accese nessun invio nei giorni esclusi né fuori dalla finestra della campagna (test parametrici 2027-2030, compreso il 24/12 di lunedì nel 2029; `test_esclusioni_una_per_volta`, `test_esclusioni_dalla_configurazione`). Gli invii di un giorno sono a ritmo costante, senza raffiche di recupero (SCH-R02.6).
7. Uccidendo il consumer durante `invia_pec` (prima e dopo la chiamata SMTP, con server SMTP finto `aiosmtpd`), al riavvio non partono PEC doppie e nessuna pratica resta in `in_invio` più di 2 ore.
8. Ricaricare lo stesso CSV due volte produce lo stesso numero di pratiche.
9. I seguiti continuano durante una sospensione di campagna.
10. Nessun percorso di codice dello scheduler crea segnalazioni ANAC (test che verifica l'assenza di chiamate al modulo segnalazioni).
11. Un token di servizio che chiede `provata → approvata` riceve 403 (CAM-R06).
12. Due consumer huey avviati: il numero di giri dello scheduler per intervallo non cambia (SCH-R07).
13. Un ente conteso da 5 campagne riceve un invio di ciascuna campagna entro 5 settimane valide (SCH-R31).
14. Cambiare template o CSV dopo la prova a secco impedisce l'approvazione (CAM-R12).

## Registro delle revisioni

**0.2 (1/12/2026).** Applicate le correzioni della revisione: LIM-02b (7 giorni) normativo con controllo in transazione; schema `slot_invio` legato al messaggio, con `pec_norm`; `transaction_mode` IMMEDIATE in Django; `non_accettazione` ≠ `mancata_consegna`; LIM-R05 con una sola regola; LIM-R07 sui domini condivisi; `smtp_iniziato_il` ed .eml salvato prima dell'invio (SCH-R51); finestra di accettazione per casella; finestra 24 h con esito noto per le anomalie; priorità dei seguiti senza «scadenze di legge» del richiedente; giorno valido e agosto (SCH-R04/R05); un solo consumer con periodici (SCH-R07); approvazione umana testabile (CAM-R06); prova legata agli hash (CAM-R12); fonte della PEC dalla mappatura (CAM-R02); tetto all'età (SCH-R31); TTL idempotenza 7 giorni; licenze; nuovi criteri 11-14 e test 2027-2030.

Scartato o corretto rispetto alla revisione:
- calcolo «23.000 enti»: la revisione indicava circa 51 giorni lavorativi; rifatto il conto: 5 + 5 + 21.750/500 = 43,5 → circa 54 giorni validi (circa 11 settimane). Si riporta 54;
- «togliere il potere sostitutivo» : non tolto, marcato [da verificare] (spetta all'analisi legale decidere);
- l'email al proprietario della campagna non è eliminata come opzione: resta decisione da chiedere a Fabio;
- i «festivi» della politica: non si aggiungono le domeniche a `holidays.Italy()`, perché le domeniche hanno un'opzione a sé (`invio_escludi_weekend`, LIM-08 dalla 0.15).


### 0.3 (1/12/2026) — allineamento fra sezioni

Schema di `slot_invio` tolto da qui (fonte unica 01 § 6); 7 giorni ora anche nel trigger del database; `non_accettazione` non libera più lo slot (`non_partito`, D-07) e la pratica va in `errore_invio`; SCH-R41 senza `DELETE`; job periodici elencati in 09 § 1.5.

## Allineamento alle decisioni del 1/12/2026

Decisioni di Fabio del 1/12/2026 (`DECISIONI.md`): costruzione da zero con design nostro ([perché](../perche-da-zero.md)), riuso massimo di librerie ([11](11-componenti-riusati.md)), uso anche locale e leggero ([12](12-locale-desktop.md)), interfaccia MCP ([13](13-mcp.md)), firma autografa in immagine ([14](14-firma-autografa.md)). In caso di conflitto sulle **librerie** vale la 11; sulla **modalità locale** la 12; su **MCP** la 13; sulla **firma** la 14.

- **SCH-R70.** In modalità locale lo scheduler gira nel processo unico (12 LOC-R30); le esecuzioni periodiche perse a computer spento non si recuperano una per una ma con il giro di recupero di 12 LOC-R33. Il limite di 1 richiesta ogni N giorni per ente vale anche in locale (12 § 9): un'istanza locale non sa degli invii di altre istanze, quindi il vincolo è per istanza [proposta per Fabio: controllo facoltativo su un registro comune].
- **SCH-R71.** Avviare, approvare o sospendere una campagna non si fa via MCP (13 § 5, MCP-R19); la prova a secco in sola lettura sì.

**Ruoli (decisione E del 1/12/2026).** Esistono solo `utente` e `amministratore` (01 § 2, 07 § 5.2). Dove questa sezione nomina `operatore` si legge **proprietario della campagna** (chi l'ha creata) o, fuori dalle campagne, il titolare della pratica; dove nomina `revisore_legale` si legge **proprietario della campagna** (approvazione di template, riesami e segnalazione ANAC).

**Allineamento 1/12/2026 (sera).** Limite per ente con un solo parametro `giorni_fra_richieste_per_ente` (predefinito 7, D-01); slot `non_partito` consumato (D-07); riesame in blocco per le mancate risposte (D-05). Fonte unica: 01 § 6.

**Revisione 1/12/2026 (D, E — ruoli).** Slot senza settimana ISO (parametro unico N giorni, D-01); `operatore` sostituito da proprietario della campagna / amministratore.

**Revisione 1/12/2026 (decisioni H e I di Fabio, 1/12/2026).** LIM-10 con tre limiti per casella configurabili (minuto, ora, giorno), nuovo LIM-11 (pausa dopo errore di limite del fornitore), SCH-R40 allineato a 02 PEC-R18e, nuovo SCH-R42 (somma dei limiti, capacità delle caselle nella prova a secco).

### 0.4 (1/12/2026) — M4
Attuati §§ 2-4, 6, 8 (sospensione per irragionevolezza) con gli stati di 01 (`prova_a_secco`, `in_invio`, `completata`); calendario simulato condiviso fra prova a secco e `data_prevista` dell'API; approvazione solo del proprietario da web o CLI. Da fare: SCH-R21, anomalie PEC, priorità, webhook, Idempotency-Key (stato in index § 5).

### 0.5 (1/12/2026) — correzioni dopo la revisione di M4
CAM-R06 allineato a 07: nessun token approva o riprende. SCH-R41 attuato: le richieste già in coda di una campagna sospesa non partono (restano in coda e ripartono alla ripresa). SCH-R22: alla ripresa la rampa riparte dal passo precedente (salvato nell'evento `campagna.ripresa`). Avvio e ripresa con aggiornamento condizionale dello stato (niente doppio `campagna.avviata`). Ancora da fare: SCH-R21, anomalie PEC (SCH-R40), LIM-R07 punto 2 (dominio condiviso), fonte dell'indirizzo per pratica (CAM-R02).

### 0.6 (2/12/2026) — categorie di richiesta
CAM-R01b: campagna con categoria di richiesta (17 § 4); i documenti della categoria si compongono dopo l'accorpamento delle righe dello stesso ente; la categoria entra nell'impronta della prova a secco (CAM-R12). Nuove campagne con il modello `richiesta_generalizzato` v2 (17 § 5); quelle già create restano sulla v1.

### 0.7 (2/12/2026) — fino a 10 CIG per richiesta (decisione di Fabio)
CAM-R04 riscritta: il limite di 5 conta i **tipi** di documento, non i contratti. Nuova CAM-R04b: fino a 10 CIG dello stesso ente per richiesta, ciascuno con gli stessi tipi; variabili `cig` e `contratti` (colonne `cig`, `oggetto_gara`, `anno_gara`); senza categoria i CIG sono un solo tipo di documento. Limiti `tipi_documento_per_richiesta` (LIM-04, 5) e `cig_per_richiesta` (LIM-04b, 10) fra i limiti d'istanza, stringibili per campagna (CAM-R05); le campagne create prima li ereditano dai default. Modello `richiesta_generalizzato` v3 con l'elenco dei contratti (17 CAT-R23). Rapporto di caricamento: per ente anche `tipi_documento` e `cig`.

### 0.15 (3/12/2026) — 7 giorni su 7 e ritmo costante (decisione di Fabio, D-29)
LIM-08: nessun giorno escluso di default (si invia anche sabato, domenica, festivi, prefestivi e 5-25 agosto); le quattro esclusioni restano opzioni dell'istanza spente (`invio_escludi_*`). Nuova SCH-R02.6: ritmo costante, la quota di un giro non supera `1,2 × tetto di oggi / giri della finestra` (niente raffiche di recupero), così la taratura (02 PEC-R05d) misura i limiti al valore corrente con invii uniformi nelle 24 ore. Giorno valido, LIM-07, SCH-R04, SCH-R05 e criterio 6 riscritti. Vincolo dei 4 mesi per l'osservatorio registrato nella D-29 (nessun cambio di logica qui).

### 0.14 (2/12/2026) — più caselle economiche, finestra di 24 ore (decisione di Fabio, D-27)
Nuove CAM-R03b (pool di caselle di invio, round-robin pesato sulla capacità, pratica legata alla sua casella, seguiti dalla stessa casella o dal pool) e CAM-R03c (casella di ricezione dedicata, domicilio digitale per le risposte); LIM-07 a 0-24 di default con `finestra_oraria` di campagna (CAM-R05: solo più stretta); SCH-R02.5 distribuzione uniforme con variazione casuale; SCH-R06; SCH-R40 e nuova SCH-R43 (pausa e sospensione di una casella del pool, avviso `campagna.casella_esclusa`); SCH-R42 con la finestra della campagna e la capacità del pool; criterio 6. Test in `tests/test_pool_taratura.py`.

### 0.13 (2/12/2026) — limiti della casella dai gestori PEC (#6)
LIM-10: default dell'istanza 5 / 60 / 150 al posto di 5 / 60 / 100, che non aveva fonte ([analisi dei limiti dei gestori PEC](../analisi/limiti-gestori-pec.md)); SCH-R42 con gli esempi aggiornati. Nessun cambio di logica.

### 0.12 (2/12/2026) — prima richiesta singola, poi aggregate ogni 30 giorni (decisione di Fabio)
Nuove CAM-R04c (`richiesta_singola`: un tipo di documento per al massimo un CIG) e CAM-R04d (`prima_richiesta_singola`: la pratica parte solo dopo la richiesta singola all'ente); limiti sì/no LIM-04c e LIM-04d fra i limiti d'istanza (default no, «sì» sempre più stretto, CAM-R05); con `giorni_fra_richieste_per_ente` = 30 di campagna danno «una richiesta al mese per ente, la prima singola». Test in `tests/test_richiesta_singola.py`. Politica di invio 0.8.

### 0.11 (2/12/2026) — allineamento dei testi
Intestazione, SCH-R03 (esempio di slittamento) e SCH-R70: «1 richiesta ogni N giorni per ente» (D-01) al posto di «a settimana»; nessun requisito cambia.

### 0.10 (2/12/2026) — nessun limite per dominio PEC (decisione di Fabio)
LIM-05 disattivo di default (`INVII_GIORNO_DOMINIO` = 0): decisione di Fabio del 2/12/2026, che chiude la proposta della 0.8 corretta dalla 0.9. LIM-R07 riscritta; tabella degli esempi invertita (default senza limite, istanza a 3 come caso opzionale). Test `test_default_nessun_limite_per_dominio`, `test_limite_dominio_acceso_da_istanza`, `test_limite_dominio_solo_piu_stretto`. Politica di invio 0.7.

### 0.9 (2/12/2026, superata dalla 0.10) — limite per dominio: correzione, proposta e non decisione
LIM-05 torna a 3 di default (scenario prudente); il default «nessun limite» della 0.8 era una proposta registrata per errore come decisione di Fabio. LIM-R07 descrive i due scenari; un'istanza spegne il limite con 0; tabella degli esempi con entrambi gli scenari. Test `test_default_limite_per_dominio` e `test_scenario_senza_limite_per_dominio`. Politica di invio 0.6.

### 0.8 (2/12/2026) — limite per ente, non per dominio (proposta, registrata per errore come decisione; corretta dalla 0.9)
LIM-05 (`invii_giorno_dominio`) disattivo di default (`null` = nessun limite): il limite di invio vale per ente destinatario, non per gestore o dominio PEC. LIM-R07 riscritta (motivo: domini condivisi di gestori e reti regionali; antispam governato dai limiti della casella, LIM-10). CAM-R05: un limite che l'istanza non ha la campagna lo può solo accendere. LIM-R06, SCH-R02, SCH-R42 e la tabella degli esempi dicono «se attivo»; CAM-R10.4: carico per dominio solo informativo. Politica di invio 0.5.
