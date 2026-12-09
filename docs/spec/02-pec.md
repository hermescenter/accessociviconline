---
title: "Specifica tecnica 02: sottosistema PEC"
description: "Caselle PEC, invio SMTP, ricezione IMAP (IDLE e polling), sbustamento, riconoscimento delle ricevute dai metadati della busta (firme digitali ignorate), correlazione alla pratica, anomalie, metriche e test con caselle di prova."
---

# 02. Sottosistema PEC

**Versione 0.15 (9/12/2026), bozza per revisione; attuata in M2 (§ 15, revisioni e riformulazione dal 9/12/2026), collaudo con caselle reali da fare (#9).** Dipende da: [specifica funzionale](../specifica.md) § 3, § 4.1; [politica di invio](../limiti-di-invio.md); [analisi legale](../legale/analisi.md) § 4.

Questa sezione dice come la piattaforma invia, riceve e interpreta i messaggi PEC. Non decide *cosa* inviare né *quando* (lo fanno il workflow della pratica e lo scheduler): riceve un messaggio pronto, lo spedisce e restituisce eventi («accettato», «consegnato il 3/3/2027 alle 10:14:02», «mancata consegna»).

Convenzioni: **DEVE** = obbligatorio; **DOVREBBE** = consigliato, si può derogare motivando nel codice. `[da verificare]` = fatto non ancora controllato su fonte primaria: chi implementa non lo dà per buono e scrive un test che lo isoli.

## 1. Fonti tecniche

| fonte | uso |
|---|---|
| DPR 68/2005 e DM 2/11/2005 (regole tecniche) | formato di buste e ricevute, tempi (12 h / 24 h) |
| RFC 6109 (informativa, 2011) | intestazioni `X-*`, struttura MIME, XML, verifica § 4.5 |
| Note integrative AgID alle regole tecniche v12.0 | dettagli dei gestori [da verificare quali punti ci toccano] |
| ETSI EN 319 532 / Policy IT REM v2.0 (AgID, 14/5/2024) | evoluzione verso REM/SERCQ: solo come motivo per l'astrazione del trasporto (§ 3) |

Nota sul nome del file XML: i gestori italiani usano `daticert.xml`; il nome `certdata.xml` attribuito alla RFC 6109 [da verificare sul testo della RFC]. Il parser DEVE accettare entrambi i nomi (PEC-R31), qualunque sia l'esito della verifica.

## 2. Librerie (riuso, poco codice nostro)

| bisogno | libreria | note |
|---|---|---|
| comporre e leggere MIME | `email` (stdlib, `email.policy.default`) | niente parser MIME nostro |
| invio | `smtplib` (stdlib), `SMTP_SSL` porta 465 o `STARTTLS` 587 | |
| ricezione | **`imap-tools`** (IDLE, UID, flag; Apache-2.0, 0 dipendenze, 11 § 2) | scelta unica, al posto di `imapclient` (allineamento con 11). Criterio scritto: si usa la libreria che (a) espone IDLE, UID FETCH con `BODY.PEEK[]` e `UIDVALIDITY` senza codice nostro, (b) ha un rilascio negli ultimi 12 mesi, (c) passa il test di caduta IDLE di PEC-R73. `imapclient` soddisfa (a) [da verificare (b) e (c)]; `imap-tools` ha `MailBox.idle` [da verificare da quale versione] e si adotta solo se `imapclient` fallisce un criterio |
| XML | `xml.etree` (stdlib, 11 § 2); `lxml` solo se già presente via pyHanko | parsing con `resolve_entities=False`, `no_network=True` |
| firma S/MIME | **nessuna**: dalla D-32 (9/12/2026) la firma della busta non si verifica (§ 8) | prima della D-32: `cryptography` + `asn1crypto` + `pyhanko-certvalidator`; ~~in origine: è lo stesso metodo di go-pec; `endesive` come alternativa pura Python [da verificare: verifica di firme `multipart/signed` detached]; `cryptography` espone `pkcs7` per firmare ma non per verificare [da verificare sulla versione corrente], quindi `openssl cms` resta la scelta~~ |
| coda dei job | huey (SqliteHuey, `coda.db`), come da stack generale | |
| festivi e finestra oraria | `holidays` (paese `IT`) | nessuna tabella di festivi nostra; usata da `in_finestra()` (PEC-R20) |
| segreti | file fuori dal database o variabili d'ambiente (specifica § 11) | |
| caselle finte nei test | `aiosmtpd` (SMTP) + server IMAP di test (`greenmail` in container oppure `dovecot`) [da verificare: quale è più leggero in CI] | |

Riferimento di progetto (non dipendenza): **go-pec** di danzipie (`ParsePec`, verifica con OpenSSL). Lo si legge per confrontare i casi coperti. Non esiste, a quanto ci risulta, una libreria Python matura per la PEC [da verificare su PyPI/GitHub con «pec», «daticert», «postacert» prima di scrivere il modulo `sbusta`]: se ne esiste una mantenuta e con licenza compatibile con AGPL-3.0, si usa quella.

## 3. Architettura

Quattro componenti, ognuno un modulo Python piccolo:

```
pec/
  trasporto.py   # interfaccia Trasporto + TrasportoPEC (SMTP/IMAP)
  ricezione.py   # worker IMAP: IDLE o polling, scarica, archivia, accoda
  sbusta.py      # funzione pura: bytes .eml -> Busta (tipo, daticert, parti)
  correla.py     # Busta -> messaggio inviato / pratica
  anomalie.py    # regole a tempo (24 h, rimbalzi ripetuti, ...)
```

- **PEC-R01** Il trasporto DEVE essere un'interfaccia astratta `Trasporto` con almeno `invia(messaggio) -> EsitoInvio` e `ricevi() -> Iterator[bytes]`. `TrasportoPEC` è l'unica implementazione iniziale. Una futura `TrasportoREM` (eIDAS, ETSI EN 319 532) si aggiunge senza toccare workflow e database. La data di passaggio obbligatorio a REM non è nota [da verificare].
- **PEC-R02** `sbusta.py` DEVE essere una **funzione pura** (input: bytes; output: struttura dati; nessun accesso a rete o database). È il modulo più testato.
- **PEC-R03** Invio e ricezione girano come job huey o come processo dedicato gestito da systemd, mai dentro una richiesta web.

## 4. Caselle

Ogni casella appartiene a un **richiedente** (specifica § 3): l'invio dalla PEC del richiedente è una delle vie valide dell'art. 65 CAD (analisi legale § 4).

### 4.1 Dati di una casella (tabella `casella_pec`, schema in 01 § 5.2; chi la usa: 10 § 2)

| campo | esempio | note |
|---|---|---|
| `id` | 7 | |
| `richiedente_id` | 3 | |
| `indirizzo` | `mario.rossi@pec.it` | univoco |
| `smtp_host`, `smtp_porta`, `smtp_tls` | `smtps.pec.aruba.it`, 465, `ssl` | `smtp_tls` ∈ `ssl` (TLS implicito, di solito 465), `starttls` (di solito 587); si inseriscono a mano come per un normale programma di posta; i nomi Aruba sono solo un esempio [da verificare su https://guide.pec.it] |
| `imap_host`, `imap_porta`, `imap_tls` | `imaps.pec.aruba.it`, 993, `ssl` | `imap_tls` ∈ `ssl`, `starttls` |
| `utente`, `password` | `mario.rossi@pec.it`, `…` | utente di login (di solito l'indirizzo); se SMTP e IMAP usano utenti diversi, `smtp_utente`/`imap_utente` facoltativi. Protezione: permessi dei file, nessuna cifratura (PEC-R04) |
| `max_per_minuto`, `max_per_ora`, `max_per_giorno` | 30, 1000, 5000 (casella per invii automatizzati, es. Legalmail Massiva) | limiti di invio della casella, configurabili (PEC-R05); `NULL` = nessun limite su quella scala, ma `max_per_giorno` è obbligatorio (default 5 / 60 / 150, come in 01 e PEC-R05b) |
| `preset` | `NULL` | facoltativo, solo promemoria di dove vengono i parametri (PEC-R05c), es. `legalmail-massiva-essential` |
| `pausa_fino_a` | `NULL` | istante prima del quale la casella non invia, dopo un errore di superamento limite del fornitore (PEC-R18c) |
| `limite_dimensione_mb` | 30 | fissato dal gestore o dalle regole tecniche, non dalla RFC 6109; valori per offerta [da verificare per gestore] |
| `tipo_ricevuta` | `completa` | vedi PEC-R14 |
| `cartelle` | `{"in": "INBOX"}` | alcuni gestori mettono le ricevute in cartelle diverse [da verificare] |
| `stato`, `motivo_sospensione` | `attiva`, `NULL` | vedi § 4.2 (unico modello degli stati) |
| `stato_salute` | `ok` / `degradata` | solo informativo, non ferma gli invii (§ 4.2) ; **non** è una colonna: si calcola, lo stato salvato è `casella_pec.stato` di 01 |
| `ultimo_uid_visto`, `uidvalidity` | 18234, 1700000000 | per la ricezione idempotente |
| `e_domicilio_digitale` | 1 | vero se l'indirizzo è il domicilio digitale del richiedente iscritto in INAD (art. 65 CAD); vedi PEC-R08 |
| `ruolo` | `invio_ricezione` | `invio`, `ricezione` o `invio_ricezione` (default, come prima): PEC-R03f |
| `taratura` | `NULL` | stato della taratura prudente dei limiti (JSON): PEC-R05d |

### 4.2 Stati della casella (modello unico)

- **PEC-R03b** Una casella ha **un solo** campo di stato, `stato` ∈ `attiva`, `sospesa`, `dismessa` (01 § 5.2). Non esiste uno stato `in_errore` né `credenziali_non_valide`: sono motivi di `sospesa`.

| da | a | quando | `motivo_sospensione` | come si esce |
|---|---|---|---|---|
| `attiva` | `sospesa` | primo errore di autenticazione SMTP o IMAP (`535`, `5.7.8`, login IMAP rifiutato) (PEC-R24b) | `credenziali` | l'utente aggiorna la password; il salvataggio prova il login (PEC-R07) e, se riesce, torna `attiva` |
| `attiva` | `sospesa` | 3 errori SMTP 4xx o di rete **non** riconosciuti come limite del fornitore in 1 ora (`A-SMTP`) | `errori_smtp` | «riprendi» manuale del titolare dopo `aco pec prova-casella` riuscita |
| `attiva` | `sospesa` | 5 pause consecutive per limite del fornitore senza un invio riuscito (PEC-R18e) | `limite_fornitore` | «riprendi» manuale del titolare, con proposta di limiti più bassi (PEC-R18d) |
| `attiva` | `sospesa` | decisione del titolare o dell'amministratore | `manuale` | «riprendi» manuale |
| qualunque | `dismessa` | la casella non si usa più (resta per lo storico) | — | non si esce |

- **PEC-R03c** La **pausa** (`pausa_fino_a` nel futuro) non è uno stato: la casella resta `attiva` e riprende da sola alla scadenza (PEC-R18d). Gli errori riconosciuti come limite del fornitore (PEC-R18b) **non** contano per `A-SMTP`: valgono solo per PEC-R18e.
- **PEC-R03d** `stato_salute` (`ok` / `degradata`) è solo un indicatore per l'interfaccia: `degradata` con ≥ 3 `A-ACC-30M` nello stesso giorno, torna `ok` il giorno dopo senza nuove `A-ACC-30M`. Non ferma gli invii.
- **PEC-R03e** Ogni passaggio di stato produce un evento `pec.casella_stato` (da, a, motivo, utente o «sistema») e una notifica al titolare. Il ritorno ad `attiva` è sempre umano, salvo la fine di una pausa.

- **PEC-R03f** Ruoli della casella (decisione di Fabio del 2/12/2026, D-27): `invio` (solo invii, nessun domicilio per le risposte), `ricezione` (solo domicilio digitale per le risposte, mai usata per inviare: lo scheduler la salta), `invio_ricezione` (default, il comportamento di prima). Una campagna ha un **pool** di caselle di invio e, se vuole, una **casella di ricezione** dedicata (04 CAM-R03b, CAM-R03c); un'istanza può indicare una casella di ricezione predefinita (parametro `casella_ricezione` di `parametro_istanza`, id della casella, 0 = nessuna). Perché: ridurre il rischio che la sospensione di una casella di invio da parte del gestore (che blocca anche la ricezione) faccia perdere le risposte degli enti con i termini che corrono. Si configura dalla web (procedura guidata, campo «Ruolo»), dalla CLI (`aco casella aggiungi|modifica --ruolo`) e, per la campagna, da web, CLI (`aco campagna crea --casella-invio … --casella-ricezione …`) e API (`caselle_invio`, `casella_ricezione`, 07 § 4.2).
- **PEC-R04** Il gestore PEC è irrilevante (decisione H): una casella si configura come in un normale programma di posta, con host, porta, TLS, utente e password di SMTP e di IMAP. Nessuna cifratura della password né del database (decisione J): la protezione è data dai permessi del file `dati.db` (0600, cartella 0700) e del sistema. Una casella le cui credenziali falliscono va in `sospesa` (PEC-R24b), con allarme.
- **PEC-R05** Limiti per casella (decisione I). Prima di ogni invio (richieste **e** seguiti) lo scheduler DEVE contare i messaggi della casella con `smtp_iniziato_il` negli ultimi 60 s, 60 min e nel giorno di calendario (Europe/Rome) e confrontarli con `max_per_minuto`, `max_per_ora`, `max_per_giorno`. Il conteggio si fa su `messaggio_pec` (nessun contatore separato da tenere allineato) nella stessa transazione `IMMEDIATE` che prenota lo slot (01 LIM-R01). Se un limite è raggiunto, il messaggio resta in coda fino al primo istante in cui tutti e tre sono rispettati e dentro la finestra di invio (PEC-R20). I tentativi falliti con 4xx contano (il fornitore li ha visti), i messaggi mai partiti no.
- **PEC-R05b** Valori: li sceglie l'utente dal contratto del suo fornitore; in mancanza, i default dell'istanza `max_per_minuto` 5, `max_per_ora` 60, `max_per_giorno` **150** (capacità 150 al giorno sia in 24 ore sia nella finestra 9-12, 04 SCH-R42). Sono sotto i limiti pubblicati più stretti per le caselle ordinarie: 6 messaggi al minuto di Legalmail ([Allegato tecnico](https://qtsp.infocert.it/pdf/Allegato_Tecnico_LegalMail.pdf) § 3.1) e 200 invii al giorno di Postecertifica Base ([prodotto](https://www.poste.it/prodotti/pec-postecertifica.html)), con un margine del 25 % ([analisi dei limiti dei gestori PEC](../analisi/limiti-gestori-pec.md), #6). Fino alla 0.10 il default era 100, metà dei «circa 200 al giorno» di Poste riferiti da un forum, mai verificato. Il default non autorizza l'uso automatizzato di una casella ordinaria: Poste/Postel e Legalmail ordinaria lo vietano per contratto, Aruba lo subordina alla sua approvazione; per le campagne serve una casella fatta per gli invii da programma (es. Legalmail Massiva: 60 al minuto, 10.000 al giorno, ricevute escluse dal conteggio). Se il contratto del fornitore conta nel limite anche altro (per esempio i messaggi ricevuti), l'utente abbassa `max_per_giorno` di conseguenza: niente logica per fornitore nel codice.
- **PEC-R05c** Preset dei fornitori PEC: **facoltativi**, solo **dati**. Stanno in `config/preset-pec.yaml` (dalla 0.11: 7 righe, `aco.preset-pec/1`; dalla 0.12 anche un esempio di pool `esempio_pool`) con limiti pubblicati dal gestore, valori proposti con margine, clausola sull'uso automatizzato, fonte (URL), data di verifica e livello per ogni riga, e servono solo a precompilare la procedura guidata; la casella salva i valori, non il riferimento al preset, e funziona anche se il preset sparisce. Nessun ramo di codice per gestore. Test: `tests/test_preset_pec.py` (fonte per ogni riga, proposta mai sopra il limite del gestore).
- **PEC-R05d** Taratura prudente dei limiti (decisione di Fabio del 2/12/2026, D-27: più caselle economiche, limiti effettivi da **misurare**). `aco pec taratura --avvia [--casella X] [--massimo-giorno N …] [--passo 0.25]` porta la casella a **2 al minuto, 20 all'ora, 50 al giorno**; il job `pec_taratura` (ogni giorno alle 0:07) controlla il giorno prima: se ci sono **segnali** (errore di limite del fornitore PEC-R18b, qualunque errore SMTP 4xx/5xx che non sia di credenziali, non accettazione, ricevuta di accettazione arrivata più di 10 minuti dopo l'invio) la casella torna all'**ultimo valore sicuro** (l'ultimo giorno provato senza segnali; se non c'è, i valori iniziali) e la taratura si ferma; se il giorno è stato **provato** (invii ≥ 80 % del limite del giorno) e non ci sono segnali, i tre limiti crescono del passo (+25 %), mai oltre il **massimo** configurato (default 10 / 120 / 500) né oltre i **limiti pubblicati** dal gestore nel preset della casella (`preset`, PEC-R05c); un giorno con pochi invii non prova nulla e non cambia i limiti. **Ritmo costante** (decisione di Fabio del 3/12/2026, D-29; 04 SCH-R02.6): la misura avviene inviando al valore corrente distribuito in modo uniforme nelle 24 ore, 7 giorni su 7 (50 al giorno = in media un invio ogni 28,8 minuti), senza raffiche di recupero; per questo, con invii uniformi, `max_per_minuto` e `max_per_ora` restano tetti di sicurezza e la grandezza davvero misurata è il limite **giornaliero**. Il giorno provato si conta sugli invii (`smtp_iniziato_il`) del giorno di calendario Europe/Rome precedente: un giorno in cui il tetto della campagna (rampa, 04 LIM-06) o le pratiche disponibili tengono la casella sotto l'80 % non è provato e non alza i limiti (es. rampa a 50 nella prima settimana con 3 caselle da 50: circa 17 invii per casella, nessun aumento finché la rampa non sale). Un segnale durante l'invio (pausa PEC-R18c, errore SMTP) torna subito al valore sicuro, senza aspettare il controllo. Ogni passo è un evento `pec.taratura` (avviata, aumento, segnale con il **testo SMTP**, massimo raggiunto, fermata): i testi raccolti alimentano PEC-R18b e l'issue [#6](https://github.com/hermescenter/accessociviconline/issues/6). Stato e valori: `aco pec taratura` (JSON), `aco pec caselle`, pagina Impostazioni della web. La taratura misura il ritmo, non autorizza l'uso automatizzato che un contratto vieti (§ 5 dell'[analisi](../analisi/limiti-gestori-pec.md)). Attuata in `aco/pec/taratura.py`, test in `tests/test_pool_taratura.py`.
- **PEC-R06** Il limite per casella è **in aggiunta** ai limiti della [politica di invio](../limiti-di-invio.md) (al massimo 1 richiesta ogni N giorni per ente su tutta la piattaforma, default N = 7, 01 § 6; ≤ 500 al giorno per campagna). Nessun limite per dominio PEC destinatario di default (decisione di Fabio del 2/12/2026, 04 LIM-05, LIM-R07): il limite vale per ente e l'antispam del gestore si governa con questi limiti della casella mittente; un'istanza o una campagna lo possono accendere. Il vincolo per ente è applicato nel database dal trigger `trg_slot_n_giorni` della tabella `slot_invio` (01 § 6); il sottosistema PEC non lo reimplementa ma DEVE rifiutare un invio di tipo `richiesta` che non abbia la riga corrispondente (difesa in profondità).
- **PEC-R07** Comando `aco pec prova-casella <id>`: login SMTP e IMAP, elenco cartelle, nessun invio. Esito registrato in `evento`.
- **PEC-R08** Se `e_domicilio_digitale = 0`, l'invio da quella casella non basta da solo come via valida dell'art. 65 CAD: il messaggio DEVE rispettare 14 FIR-R17: PDF firmato digitalmente (PAdES), oppure firma in immagine **e** copia del documento d'identità. Il trasporto rifiuta un messaggio di tipo `richiesta`, `sollecito`, `riesame` o `segnalazione` che non li contiene (errore `via_non_valida`).
- **PEC-R09** Si raccomanda al richiedente una **casella dedicata** alle pratiche, non il domicilio digitale personale: la piattaforma legge la casella intera (§ 6) e una casella dedicata riduce i dati estranei trattati.
- **PEC-R06b** Regola unica, al massimo 1 richiesta ogni N giorni per ente (`giorni_fra_richieste_per_ente`, predefinito 7; 01 LIM-R02, D-01): la difesa in profondità di PEC-R06 rifiuta un invio `richiesta` se esiste un invio `richiesta` allo stesso ente (o alla stessa PEC destinataria, doppioni di IndicePA: 06 ENT-R33) con `inviato_il` negli ultimi N giorni. Il vincolo vale su **tutta la piattaforma**: due richiedenti diversi che scrivono allo stesso ente entro N giorni non partono entrambi; il secondo slitta.

Esempio di dimensionamento (da spiegare a Fabio, decisione sua): una campagna su ~23.000 enti con 1 richiesta ogni N giorni per ente (default 7), distribuita su 5 giorni lavorativi, fa ~4.600 invii al giorno. Con la politica attuale (≤ 500/giorno per campagna) la campagna dura ~46 giorni lavorativi e serve almeno una casella con limite ≥ 500 al giorno, oppure 3 caselle da 200 (valide solo se ciascuna è domicilio digitale di un richiedente o se i messaggi rispettano 14 FIR-R17, PEC-R08). Il limite di 200/giorno di Poste è riferito da utenti di un forum [da verificare nel manuale operativo Poste].

## 5. Invio

### 5.1 Composizione

- **PEC-R10** Il messaggio si compone con `email.message.EmailMessage` (policy `default`, UTF-8). Parti: testo semplice; PDF unico della richiesta; eventuale copia del documento d'identità (analisi legale § 4). Niente HTML, niente immagini incorporate.
- **PEC-R11** Il `Message-ID` lo genera la piattaforma con `email.utils.make_msgid(domain=<dominio_istanza>)` e lo salva **prima** dell'invio nella tabella `messaggio_pec` (`stato = in_invio`). È la chiave di correlazione principale (§ 8).
- **PEC-R12** L'oggetto DEVE contenere il codice della pratica fra parentesi quadre, es. `Istanza di accesso civico generalizzato [ACO-2027-000123]`. Formato del codice: `ACO-AAAA-NNNNNN`. Serve a correlare le **risposte** dell'ente, che non portano `X-Riferimento-Message-ID`.
- **PEC-R13** Intestazioni aggiunte: `Reply-To` uguale alla **casella di ricezione** della pratica (04 CAM-R03c; senza casella di ricezione è il mittente, come prima); `X-ACO-Pratica: ACO-2027-000123` (non standard: può essere rimossa dal gestore, quindi solo indizio secondario).
- **PEC-R14** `X-TipoRicevuta: completa` di default: la ricevuta completa contiene la richiesta con gli allegati ed è la prova più forte. Se la dimensione × destinatari supera il limite della casella si usa `breve` e lo si annota nell'evento.
- **PEC-R15** **Un solo destinatario per messaggio**, senza eccezioni (niente To multipli, niente Cc/Bcc). La segnalazione ANAC che deve raggiungere anche l'RPCT si fa con **due messaggi distinti** (uno ad ANAC, uno all'RPCT), entrambi manuali e approvati (specifica § 10.2). Così ogni ricevuta di consegna si riferisce a un solo messaggio e a un solo destinatario, e PEC-R53 resta valida.
- **PEC-R15b** Un messaggio di tipo `segnalazione` parte **solo** dal comando manuale `aco pec invia-segnalazione` eseguito da un umano: il database lo impone con `CHECK (tipo <> 'segnalazione' OR approvato_da IS NOT NULL)` (§ 11) e il trasporto rifiuta una `segnalazione` che non arriva da quel comando (errore `segnalazione_non_manuale`), anche se `approvato_da` è valorizzato.
- **PEC-R16** Il messaggio si serializza **una sola volta**: `dati = msg.as_bytes(policy=email.policy.SMTP)`. Prima dell'invio quei bytes si salvano in archivio content-addressed (`archivio/blobs/sha256/…`) e il loro sha256 va in `messaggio_pec.sha256_inviato`. Si spediscono esattamente quei bytes (PEC-R17).

### 5.2 Spedizione

- **PEC-R17** `smtplib.SMTP_SSL` (o `STARTTLS`), `login`, `smtp.sendmail(mittente, [destinatario], dati)` con i bytes salvati in PEC-R16 (**non** `send_message`, che riserializza: toglie Bcc e può cambiare fine riga e folding), `quit`; timeout 60 s. Un **lotto** è l'insieme degli invii accodati per la stessa casella in uno stesso giro dello scheduler; una connessione per lotto, al massimo 20 messaggi per connessione (oltre, nuova connessione).
- **PEC-R18** Esiti del dialogo SMTP:
  - `250` → `stato = inviato`, `inviato_il = now()`.
  - errore 4xx o di rete → nuovo tentativo con attesa 5, 15, 45 minuti; un tentativo che cadrebbe fuori finestra (PEC-R20) slitta all'inizio della prossima finestra valida, senza superare i limiti; dopo 3 fallimenti `stato = errore_invio` e anomalia `A-SMTP`.
  - errore 5xx → `errore_invio` subito, nessun nuovo tentativo automatico, anomalia; **eccezione**: gli errori riconosciuti come superamento di un limite del fornitore seguono PEC-R18b-R18f.

### 5.3 Superamento dei limiti del fornitore

Il fornitore può avere limiti propri, non pubblicati o diversi da quelli configurati. Si riconoscono dall'errore SMTP e si gestiscono con una pausa della **casella**, non del singolo messaggio.

- **PEC-R18b** Errori trattati come «limite del fornitore» (`A-LIMITE-FORNITORE`):
  - codice `421` o `450`/`451`/`452` con testo che contiene (senza distinguere maiuscole) `rate`, `limit`, `too many`, `quota`, `exceeded`, `try again later`, `superat`, `troppi`;
  - codici estesi RFC 3463 [RFC 3463](https://www.rfc-editor.org/rfc/rfc3463) `4.7.0`, `4.7.1` (errore di policy temporaneo), `4.5.3` (troppi destinatari), `5.7.1` o `5.5.3`, sempre **solo** se il testo contiene una delle parole sopra (alcuni fornitori rispondono con 5xx anche a un limite temporaneo [da verificare sui testi reali]). `4.3.2` («system not accepting network messages») **non** è un limite di invio: è un errore 4xx ordinario (PEC-R18);
  - una connessione chiusa dal server, senza codice, è sempre un errore di rete (PEC-R18), mai un limite: senza testo non si distingue da un guasto.
  Tutto ciò che non rientra qui segue PEC-R18. Le parole chiave sono [proposta]: nessun gestore pubblica codici o testi SMTP di superamento né la durata dei blocchi ([analisi](../analisi/limiti-gestori-pec.md) § 2); la raccolta dei testi reali è il ticket [#6](https://github.com/hermescenter/accessociviconline/issues/6) e il collaudo con caselle reali (#9) [da verificare].
  I testi esatti dei fornitori si raccolgono in `tests/pec/limiti/` man mano che compaiono; l'elenco delle parole è configurabile in `config.toml`.
- **PEC-R18c** Effetto: la casella va in pausa (`pausa_fino_a`), con attesa a crescita esponenziale per tentativi consecutivi: 5 min, 15 min, 45 min, 2 h 15 min, poi «domani all'apertura della finestra» (PEC-R20), con ±10 % di variazione casuale. Il messaggio che ha ricevuto l'errore torna in coda **senza** contare come tentativo fallito (non va in `errore_invio` per questo motivo) e mantiene il suo slot (01 LIM-R01: lo slot è legato al messaggio), con il `giorno` della prenotazione; se riparte un altro giorno, gli N giorni per ente si contano dall'invio reale (01 LIM-R03). La connessione del lotto si chiude: nessun altro messaggio parte da quella casella fino alla fine della pausa.
- **PEC-R18d** Ripresa: alla fine della pausa si invia **un solo** messaggio di prova del ritmo (il primo in coda); se va (`250`), il contatore dei tentativi consecutivi si azzera e la casella riprende ai limiti configurati. Dopo 3 pause nello stesso giorno, la piattaforma **propone** all'utente di abbassare `max_per_ora` / `max_per_giorno` al numero di invii riusciti prima del primo errore (non lo cambia da sola).
- **PEC-R18e** Dopo 5 pause consecutive senza un invio riuscito, la casella va in `sospesa` con `motivo_sospensione = limite_fornitore` e allarme al titolare (§ 4.2) (le campagne su quella casella si sospendono, 04 SCH-R40). Un errore di autenticazione (`535`, `5.7.8`) non è un limite: vale PEC-R24b.
- **PEC-R18f** Ogni pausa produce un evento `pec.limite_fornitore` con casella, codice, codice esteso, testo della risposta del server (troncato a 500 caratteri), invii della casella nell'ultimo minuto/ora/giorno e durata della pausa.
- **PEC-R18g** Metriche (esposte come le altre di § 10): `aco_pec_limite_fornitore_totale{casella}` (pause), `aco_pec_casella_in_pausa{casella}` (0/1), `aco_pec_invii_rinviati_limite_totale{casella,scala}` con `scala` ∈ `minuto`, `ora`, `giorno`, `fornitore` (rinvii per limite configurato o per errore del fornitore), e nel cruscotto il ritardo medio introdotto dai limiti.
- **PEC-R18h** Test (con `aiosmtpd`, § 12): un server finto che risponde `421 4.7.0 Too many messages, try again later` dopo k messaggi; si verifica che (1) la casella va in pausa per 5 min, (2) il messaggio non va in `errore_invio` e resta con il suo slot, (3) nessun altro messaggio parte durante la pausa (orologio finto con `time-machine`), (4) dopo la pausa parte un solo messaggio e poi si riprende, (5) dopo 5 pause la casella è `sospesa` (`limite_fornitore`); (6) le 421 per limite non aprono `A-SMTP`; più un test per ciascun limite configurato (minuto, ora, giorno) e per il cambio di giorno a mezzanotte Europe/Rome.
- **PEC-R19** Idempotenza: se il processo muore dopo il `250` ma prima di scrivere `inviato`, al riavvio un messaggio in `in_invio` da più di 10 minuti **non** si reinvia automaticamente: si attende 30 minuti la ricevuta di accettazione con quel Message-ID; se arriva, si recupera lo stato; se non arriva, va in revisione umana (`richiede_revisione = 1`). Un doppio invio allo stesso ente è peggio di un ritardo.
- **PEC-R19b** Caso diverso da PEC-R19: il processo ha registrato il `250` (`stato = inviato`) ma la ricevuta di accettazione non arriva. Nessun reinvio: vale l'anomalia `A-ACC-30M` e, dopo 24 h, `A-24H` con revisione umana.
- **PEC-R20** La finestra di invio è definita da **una sola funzione** `in_finestra(dt, finestra=None) -> bool`, in un modulo comune usato sia dallo scheduler (spec 04, criterio 6) sia dal trasporto. Regola (LIM-07, LIM-08): **tutti i giorni** (decisione di Fabio del 3/12/2026, D-29; fino alla 0.12 lun-ven esclusi festivi, prefestivi e 5-25 agosto, ora opzioni dell'istanza `invio_escludi_*` spente di default, funzione `giorno_utile`); **ore 0-24** ora italiana come default dell'istanza (decisione di Fabio del 2/12/2026, D-27; fino alla 0.11 erano le 9-12), o la finestra della campagna (limite `finestra_oraria`, es. `[9, 12]`, 04 CAM-R05). Il trasporto rifiuta un invio fuori finestra se il messaggio è di tipo `richiesta` (con la finestra della sua campagna). Esempio con la finestra 9-12: un 4xx alle 11:50 di un martedì feriale, con nuovo tentativo previsto alle 12:35, slitta al mercoledì alle 9:00 (se il mercoledì è valido); con 0-24 e il default 7 giorni su 7 un nuovo tentativo previsto il sabato alle 0:05 parte il sabato; con l'esclusione del fine settimana accesa slitta al lunedì alle 0:00.

## 6. Ricezione

- **PEC-R21** Un worker per casella, gestito da systemd (`aco-pec-ricevi@<id>.service`). Usa **IMAP IDLE** se il server lo annuncia in `CAPABILITY`; altrimenti **polling** ogni 2 minuti. Anche con IDLE, ogni 29 minuti si rinnova IDLE e ogni 15 minuti si fa un controllo completo per UID (alcuni server lasciano cadere IDLE in silenzio).
- **PEC-R21b** Si leggono **sempre tutte le caselle**, di invio e di ricezione (D-27): le ricevute di accettazione e consegna arrivano alla casella mittente e alcuni enti rispondono comunque al mittente invece che al domicilio indicato. Si legge anche una casella `sospesa` per limiti di invio o per errori SMTP (la sospensione dell'invio non deve far perdere risposte); non si legge una casella `dismessa` o con le credenziali rifiutate (PEC-R24b). Ogni messaggio si collega alla pratica come prima (§ 9), con il riferimento cercato fra i messaggi di **tutte** le caselle del richiedente (PEC-R50b).
- **PEC-R22** Si scaricano i messaggi per **UID** maggiore di `ultimo_uid_visto`, con `BODY.PEEK[]` (non cambia il flag `\Seen`). Se `UIDVALIDITY` cambia, si riscarica tutta la cartella e si deduplica per sha256.
- **PEC-R23** Per ogni messaggio, in quest'ordine:
  1. calcolo sha256 dei bytes grezzi; salvataggio nell'archivio content-addressed (se il blob esiste già non è un errore né un segnale di duplicato: l'archivio è content-addressed e riscrivere lo stesso blob è innocuo);
  2. riga in `messaggio_in` (`sha256`, `casella_id`, `uidvalidity`, `uid`, `ricevuto_il`, `stato_elaborazione = da_elaborare`). Il **duplicato si decide qui**, in SQLite: `UNIQUE(casella_id, uidvalidity, uid)` e indice su `sha256`; se la riga esiste già, si salta il messaggio (nient'altro da fare);
  3. aggiornamento di `ultimo_uid_visto` nella stessa transazione;
  4. accodamento del job `elabora(sha256)`.
- **PEC-R23b** Minimizzazione (GDPR art. 5 c. 1 lett. c): la casella può contenere posta estranea alle pratiche. Si archiviano in modo **permanente** solo i messaggi correlati con le chiavi 1-4 di PEC-R50 e quelli finiti «da smistare». Per gli altri si conservano solo sha256, UID, data, mittente e tipo PEC; il blob scaricato per classificarlo (le chiavi si leggono anche nel `postacert.eml`, quindi il corpo serve) si cancella dall'archivio entro 24 h [da verificare con revisione legale; il trattamento va annotato in `docs/legale/analisi.md`]. Questa è un'eccezione esplicita all'archivio append-only, limitata ai messaggi non correlati. **Decisione di Fabio del 1/12/2026: è un'impostazione (`cancella_posta_estranea`), DISATTIVATA di default.** Se attiva, il lavoro huey `pec_minimizza` (ogni ora) cancella il file dei messaggi senza pratica e senza pratiche candidate ricevuti da più di 24 h; restano mittente, data, oggetto, UID e sha256 (riga `blob` con `cancellato_il`, evento `archivio.cancellato`). Attuato in M3 (`aco/pec/minimizza.py`).
- **PEC-R24** La piattaforma **non cancella mai** messaggi dalla casella né li sposta. Cancellazione o archiviazione lato gestore è una scelta manuale del richiedente (la casella può riempirsi: vedi anomalia `A-CASELLA-PIENA` sul nostro lato, se il gestore la segnala [da verificare come la segnala]).
- **PEC-R24b** Se il login IMAP o SMTP fallisce per credenziali (password scaduta o cambiata), la casella va in `sospesa` (`credenziali`, § 4.2) al primo errore di autenticazione, con allarme al richiedente; il worker smette di ritentare il login finché un umano non aggiorna il segreto (nessun ciclo di tentativi, che può anche far bloccare l'account dal gestore).
- **PEC-R24c** Se `UIDVALIDITY` cambia e nel frattempo il richiedente ha cancellato messaggi, quei messaggi non si recuperano: si riscarica ciò che c'è, si deduplica per sha256 su `messaggio_in` e si registra un evento `pec.uidvalidity_cambiato` con il numero di UID prima e dopo.
- **PEC-R25** Il job `elabora` è idempotente: rieseguirlo sullo stesso sha256 produce lo stesso risultato e non duplica eventi (vincolo `UNIQUE(sha256)` su `busta`).

## 7. Sbustamento e riconoscimento

### 7.1 Struttura attesa

```
multipart/signed; protocol="application/pkcs7-signature"
├── multipart/mixed
│   ├── text/plain (o multipart/alternative)   testo per la persona
│   ├── message/rfc822  postacert.eml           messaggio originale (buste di trasporto, ricevute complete)
│   └── application/xml daticert.xml            dati di certificazione
└── application/pkcs7-signature smime.p7s      firma del gestore: scartata, mai verificata né mostrata (§ 8, D-32)
```

### 7.2 Classificazione

- **PEC-R30** `sbusta(bytes) -> Busta` restituisce: `tipo`, `sottotipo_errore`, `daticert` (dizionario), `postacert` (bytes o `None`), `allegati_originali` (lista con nome, tipo MIME, sha256), `intestazioni` (`X-Ricevuta`, `X-Trasporto`, `X-Riferimento-Message-ID`, `X-TipoRicevuta`, `X-VerificaSicurezza`, `Message-ID`, `From`, `Subject`, `Date`), `problemi` (lista di stringhe).
- **PEC-R31** Il tipo si decide così, in ordine:
  1. `X-Ricevuta` presente → tipo ricevuta (tabella sotto);
  2. altrimenti `X-Trasporto: posta-certificata` → `busta_trasporto` (messaggio PEC in arrivo, per esempio la risposta dell'ente);
  3. `X-Trasporto: errore` → `busta_anomalia`;
  4. nessuna di queste → `posta_ordinaria` (caso raro: di norma un messaggio da casella non PEC arriva dentro una busta di anomalia, punto 3, oppure è rifiutato dal gestore [da verificare per gestore]).
  Se l'intestazione manca ma c'è `daticert.xml`, vale l'attributo `tipo` di `<postacert>` e si aggiunge un problema `intestazione_mancante`. Se intestazione e XML non concordano, vince l'XML e si registra `incoerenza_tipo`.

| `X-Ricevuta` | oggetto tipico | tipo interno | effetto sul `messaggio_pec` inviato |
|---|---|---|---|
| `accettazione` | `ACCETTAZIONE: …` | `accettazione` | `inviato → accettato` |
| `non-accettazione` | `AVVISO DI NON ACCETTAZIONE: …` (anche `PER VIRUS`) | `non_accettazione` | `→ non_accettato` (finale) |
| `presa-in-carico` | `PRESA IN CARICO: …` | `presa_in_carico` | nessun cambio di stato; si registra |
| `avvenuta-consegna` | `CONSEGNA: …` | `consegna` | `accettato → consegnato` (finale positivo) |
| `errore-consegna` | `AVVISO DI MANCATA CONSEGNA: …` | `mancata_consegna` | `→ mancata_consegna` (finale) |
| `preavviso-errore-consegna` | `AVVISO DI MANCATA CONSEGNA PER SUP. TEMPO MASSIMO: …` | `preavviso_mancata_consegna` | `→ preavviso` (non finale) |
| `rilevazione-virus` | `PROBLEMA DI SICUREZZA: …` | `virus` | `→ virus` (finale) |

- **PEC-R32** L'oggetto **non** si usa per classificare (cambia fra gestori e può essere tradotto); si usa solo come controllo incrociato e si registra `incoerenza_oggetto` se non torna.
- **PEC-R33** `daticert.xml` si legge con `lxml` (nessuna entità esterna, nessuna rete). Campi estratti:

| XPath | campo | esempio |
|---|---|---|
| `/postacert/@tipo` | `tipo` | `avvenuta-consegna` |
| `/postacert/@errore` | `errore` | `nessuno`, `no-dest`, `no-dominio`, `virus`, `altro` [da verificare l'elenco completo nel DM] |
| `intestazione/mittente` | `mittente` | `mario.rossi@pec.it` |
| `intestazione/destinatari` (+ `@tipo`) | `destinatari` | `[{"indirizzo": "protocollo@pec.comune.x.it", "tipo": "certificato"}]` |
| `intestazione/oggetto` | `oggetto` | |
| `dati/gestore-emittente` | `gestore` | `ARUBA PEC S.p.A.` |
| `dati/data/giorno`, `dati/data/ora`, `dati/data/@zona` | `data_certificata` | `03/03/2027`, `10:14:02`, `+0100` → `2027-03-03T10:14:02+01:00` |
| `dati/identificativo` | `id_pec` | `opec2xx.20270303101402.12345.67.1.8@pec.aruba.it` |
| `dati/msgid` | `msgid_originale` | `<1709...@aco.example.org>` |
| `dati/ricevuta/@tipo` | `tipo_ricevuta` | `completa` |
| `dati/consegna` | `consegnato_a` | `protocollo@pec.comune.x.it` |
| `dati/errore-esteso` | `errore_esteso` | `5.1.1 - casella inesistente` |

- **PEC-R34** La data certificata si converte in `datetime` con fuso esplicito e si salva in ISO 8601. **È la data che fa partire il termine di 30 giorni**: l'art. 5 c. 6 d.lgs. 33/2013 lo fa decorrere «dalla presentazione dell'istanza» e qui si assume che la presentazione coincida con la consegna attestata dalla ricevuta di avvenuta consegna (art. 6 DPR 68/2005, art. 45 c. 2 CAD) [interpretazione, da confermare in revisione legale]. Una consegna fuori orario d'ufficio o in un festivo si registra con la sua data certificata; come conti il termine in quel caso lo decide la sezione scadenze [da verificare in revisione legale]. In ogni caso il modulo scadenze legge `consegna.data_certificata`, mai la data di invio né l'intestazione `Date`.
- **PEC-R35** `msgid` si normalizza (con parentesi angolari, minuscolo solo nel dominio) prima del confronto. Le varianti con o senza `<>` devono combaciare.

### 7.3 Casi limite dello sbustamento

| caso | comportamento |
|---|---|
| `daticert.xml` assente in una ricevuta | `problemi += daticert_mancante`; si correla per `X-Riferimento-Message-ID`; la ricevuta **non** vale come prova di consegna finché un umano non la conferma |
| XML malformato o con codifica sbagliata (es. ISO-8859-1 dichiarata UTF-8) | un secondo tentativo con `lxml` `recover=True`; se riesce, problema `xml_recuperato`; altrimenti `daticert_illeggibile` |
| ricevuta `sintetica` (niente `postacert.eml`) | normale; nessun problema |
| ricevuta `breve` | si registrano gli hash degli allegati così come sono. Il confronto con quelli inviati (anomalia `A-HASH`) è **bloccato** finché non si verifica l'algoritmo degli hash nella ricevuta breve (si sospetta SHA-1 nel DM 2/11/2005) [da verificare] |
| busta di trasporto annidata (l'ente inoltra una PEC dentro un'altra PEC) | si sbusta solo il livello esterno; i `.eml` interni restano allegati con il loro sha256 |
| allegati `.p7m` (file firmati dall'ente) | si salvano così come sono; il modulo documenti (20 ANR-R02) li sbusta in silenzio e mostra solo il documento interno, senza verificare la firma (D-32) |
| messaggio senza firma (`multipart/mixed` diretto), firma alterata o di una CA sconosciuta | nessuna differenza: il tipo si riconosce dalle intestazioni e da `daticert.xml` (§ 8, D-32) |
| oggetto con caratteri codificati (RFC 2047) | decodifica con `email.header`; mai confronto sull'oggetto grezzo |
| dimensione > 100 MB | si archivia comunque, non si sbusta; si marca `troppo_grande` e `richiede_revisione = 1` (test dedicato con un campione sintetico da 101 MB) |
| `daticert` estivo (`zona = +0200`) | conversione con il fuso dichiarato, non con quello del server (campione estivo obbligatorio in PEC-R70) |
| risposta dell'ente a una pratica già chiusa | si correla normalmente e la pratica si **riapre** (03 T31, `chiusa → da_classificare`; decisione di Fabio del 1/12/2026); l'esito precedente resta negli eventi |

## 8. Firme digitali: rumore tecnico, nessuna verifica

**Decisione D-32 di Fabio (9/12/2026), supera la verifica S/MIME della versione 0.13.** Le firme digitali sono rumore tecnico: non si mostrano e non si considerano mai.

- **PEC-R40** Nessuna validazione o verifica di firme: né la firma S/MIME del gestore sulla busta (`smime.p7s`), né le firme dei documenti (`.p7m` CAdES, `.p7s` staccate, PAdES nei PDF, XAdES negli XML). `sbusta()` prende la prima parte di `multipart/signed` e scarta la firma senza registrarla; nessun esito di firma nelle tabelle, negli eventi, nelle revisioni, nei KPI o nell'interfaccia.
- **PEC-R41** Le ricevute si riconoscono **dai metadati della busta**: `X-Ricevuta`/`X-Trasporto` e `daticert.xml` (§ 7.2), poi si correlano (§ 9) e aggiornano lo stato di consegna (§ 9.1). Una ricevuta firmata, alterata, di una CA sconosciuta o senza firma vale allo stesso modo. Le anomalie che restano sono sui metadati (`DATICERT` se manca `daticert.xml`, `A-DEST`, `A-INDICEPA`, …).
- **PEC-R42** `smime.p7s`, `daticert.xml`, `postacert.eml` e la busta di trasporto restano in archivio (sha256) solo come **dato tecnico** per collegare le ricevute e come prova; non compaiono nella pagina della pratica né nell'API degli scambi (08 § 8.3). I `.p7m` si sbustano in silenzio e si mostra solo il documento interno, con il nome senza `.p7m` (20 ANR-R02).
- **PEC-R43** *(tolto dalla 0.14)* CRL, fascio delle CA dei gestori (`ca-pec.pem`, `config/ca-pec.yaml`) e indice LDIF di AgID non servono più.
- **PEC-R44** *(tolto dalla 0.14)* Nessuna revisione per firma non valida: la prova della consegna è la ricevuta archiviata con il suo `daticert.xml` e il suo sha256.

## 9. Correlazione alla pratica

- **PEC-R50** Ordine delle chiavi, la prima che trova vince:
  1. `X-Riferimento-Message-ID` (ricevute) → `messaggio_pec.message_id`;
  2. `daticert/msgid` → stessa colonna (se l'intestazione manca);
  3. per le risposte dell'ente: `In-Reply-To` / `References` del `postacert.eml` → `message_id` di un nostro messaggio;
  4. codice `ACO-AAAA-NNNNNN` nell'oggetto del `postacert.eml` o nel testo;
  5. mittente = PEC dell'ente di una pratica aperta di quel richiedente, se ce n'è **una sola** aperta verso quell'ente.
- **PEC-R50b** Caselle separate (D-27): la chiave 3 cerca il `message_id` fra i messaggi in uscita di **tutte** le caselle del richiedente, non solo di quella che ha ricevuto: la richiesta parte da una casella di invio, la risposta arriva alla casella di ricezione. Le chiavi 1-2 (ricevute) restano sulla casella mittente, dove le ricevute arrivano.
- **PEC-R51** Se nessuna chiave trova una pratica, o la 5 ne trova più di una, il messaggio va nella coda **«da smistare»** (admin), con la lista dei candidati. Mai assegnazione a caso.
- **PEC-R52** Le chiavi 1-2 danno correlazione `certa`; 3-4 `forte`; 5 `debole`. Il livello si salva. Una correlazione `debole` non fa avanzare la pratica oltre `da_classificare` senza conferma umana.
- **PEC-R53** Una ricevuta di consegna DEVE avere `consegnato_a` uguale al destinatario del messaggio inviato (confronto case-insensitive). Se diverso: anomalia `A-DEST`; lo stato passa comunque a `consegnato` ma con `richiede_revisione = 1`, perché il caso tipico è un alias o un inoltro configurato dall'ente (es. inviato a `protocollo@pec.comune.x.it`, consegnato a `protocollo.generale@pec.comune.x.it`). Un umano decide se la consegna vale per il termine.
- **PEC-R54** Ogni correlazione genera un `evento` append-only (`tipo = pec.ricevuta.consegna`, `pratica_id`, `messaggio_pec_id`, `busta_sha256`, `data_certificata`), base del log pubblico.

### 9.1 Macchina a stati del messaggio inviato

```
in_invio → inviato → accettato → consegnato                     (ok)
                   ↘ non_accettato                              (finale)
                     accettato → preavviso → mancata_consegna   (12 h, poi 24 h)
                     accettato → mancata_consegna | virus       (finale)
                     inviato/accettato + 24 h senza esito → anomalia A-24H
errore_invio                                                    (finale, SMTP)
```

- **PEC-R55** Le transizioni sono monotone: una ricevuta arrivata tardi non fa tornare indietro uno stato finale (es. `accettazione` dopo `consegna` per ritardi IMAP) ma si registra. `consegna` dopo `preavviso` è valida e porta a `consegnato`.
- **PEC-R56** Dopo `non_accettato`, `mancata_consegna` o `virus` **non** c'è nuovo invio automatico. La pratica passa a `richiede_revisione`; un nuovo tentativo verso lo stesso ente, anche con indirizzo corretto, è una nuova riga di invio soggetta al limite di 1 ogni N giorni per ente (se il tentativo fallito ha già occupato lo slot, si va al successivo: D-07).

## 10. Anomalie e metriche

### 10.1 Anomalie

| codice | regola | effetto |
|---|---|---|
| `A-24H` | `inviato` o `accettato` da > 24 h senza esito finale | allarme admin; pratica `richiede_revisione` |
| `A-ACC-30M` | nessuna accettazione entro 30 min dall'invio (con polling a 2 min e controllo ogni 15 min l'anomalia si apre fra 30 e 47 min; il test accetta quella tolleranza) | avviso; `stato_salute = degradata` se ≥ 3 nello stesso giorno (solo indicatore, PEC-R03d) |
| `A-DEST` | `consegnato_a` diverso dal destinatario | revisione |
| `A-NONPEC` | `busta_anomalia` o `posta_ordinaria` da un indirizzo di ente, o `destinatari/@tipo = esterno` | il destinatario non è PEC: segnalare l'indirizzo IndicePA come sospetto |
| `A-INDICEPA` | mancata consegna per casella inesistente o dominio inesistente | indirizzo IndicePA errato; candidato per `richieste-e-raccomandazioni` |
| `A-PIENA` | `errore-esteso` che indica casella piena [da verificare i testi dei gestori] | propone un nuovo tentativo dopo 7 giorni; parte **solo** dopo conferma umana, come nuova riga soggetta al limite di 1 ogni N giorni (PEC-R56) |
| `A-DOMINIO` | ≥ 3 mancate consegne nello stesso dominio destinatario in 7 giorni | sospende gli invii verso quel dominio |
| `A-SMTP` | errori SMTP ripetuti sulla stessa casella | casella `sospesa` (`errori_smtp`) dopo 3 errori 4xx o di rete in 1 ora; gli errori di limite del fornitore (PEC-R18b) non contano (§ 4.2) |
| `A-HASH` | hash della ricevuta breve diverso dal nostro | revisione. **Non attiva** finché l'algoritmo non è verificato (§ 7.3) |
| `A-GIORNO` | anomalie PEC > 5 % degli invii del giorno di una campagna | **sospensione automatica della campagna** (politica di invio) |

- **PEC-R60** Le regole a tempo girano ogni 15 minuti (job periodico huey). Ogni anomalia è una riga `anomalia` (codice, oggetto, prima e ultima occorrenza, stato aperta/chiusa) e un evento; le notifiche vanno al sistema di notifiche (Telegram personale, email) di chi ha la campagna.

### 10.2 Metriche (calcolate da SQLite, esposte in dashboard e API)

- tempo accettazione e tempo consegna (mediana, 95° percentile) per gestore mittente e per dominio destinatario;
- quota di consegnati, non accettati, mancate consegne, virus, `A-24H` per campagna e per giorno;
- quota di firme valide per gestore emittente;
- invii per casella per giorno rispetto al limite;
- messaggi «da smistare» aperti e loro età;
- enti con indirizzo IndicePA rivelatosi errato (numero e lista).

Esempio di riga API: `{"gestore":"aruba","giorno":"2027-03-03","inviati":180,"accettati":180,"consegnati":176,"mancate":3,"a24h":1,"mediana_consegna_s":42}`.

## 11. Tabelle SQLite (schema minimo)

```sql
CREATE TABLE messaggio_pec (            -- inviati
  id INTEGER PRIMARY KEY,
  pratica_id INTEGER NOT NULL REFERENCES pratica(id),
  casella_id INTEGER NOT NULL REFERENCES casella_pec(id),
  tipo TEXT NOT NULL CHECK (tipo IN ('richiesta','sollecito','riesame','segnalazione','altro')),
  approvato_da TEXT, approvato_il TEXT,   -- obbligatori per la segnalazione
  message_id TEXT NOT NULL UNIQUE,
  destinatario TEXT NOT NULL,
  sha256_inviato TEXT NOT NULL,
  stato TEXT NOT NULL,
  inviato_il TEXT, accettato_il TEXT, consegnato_il TEXT,   -- date certificate da daticert
  richiede_revisione INTEGER NOT NULL DEFAULT 0,
  CHECK (tipo <> 'segnalazione' OR (approvato_da IS NOT NULL AND approvato_il IS NOT NULL))
);
CREATE TABLE messaggio_in (             -- ogni messaggio scaricato
  id INTEGER PRIMARY KEY,
  casella_id INTEGER NOT NULL REFERENCES casella_pec(id),
  uidvalidity INTEGER NOT NULL, uid INTEGER NOT NULL,
  sha256 TEXT NOT NULL, ricevuto_il TEXT NOT NULL,
  stato_elaborazione TEXT NOT NULL,
  UNIQUE (casella_id, uidvalidity, uid)
);
CREATE INDEX messaggio_in_sha ON messaggio_in(sha256);
CREATE TABLE busta (                    -- ogni messaggio ricevuto
  sha256 TEXT PRIMARY KEY,
  casella_id INTEGER NOT NULL, uid INTEGER, ricevuto_il TEXT NOT NULL,
  tipo TEXT NOT NULL, x_riferimento_message_id TEXT,
  daticert_json TEXT, firma_esito TEXT, firma_cert_sha256 TEXT,
  messaggio_pec_id INTEGER REFERENCES messaggio_pec(id),
  pratica_id INTEGER REFERENCES pratica(id),
  correlazione TEXT CHECK (correlazione IN ('certa','forte','debole','nessuna')),
  problemi_json TEXT
);
CREATE INDEX busta_xrif ON busta(x_riferimento_message_id);
```

I bytes stanno solo nell'archivio content-addressed; in SQLite solo campi estratti e sha256. Lo schema di `casella_pec` (campi SMTP/IMAP, `password` in chiaro, `max_per_minuto`/`max_per_ora`/`max_per_giorno`, `pausa_fino_a`, `stato`, `motivo_sospensione`) è solo in 01 § 5.2, fonte unica; qui non si ripete.

## 12. Test

### 12.1 Unitari (nessuna rete)

- **PEC-R70** Cartella `tests/pec/campioni/` con `.eml` reali **anonimizzati** (indirizzi e nomi sostituiti, firma ovviamente invalidata) o sintetici, almeno uno per: ogni riga della tabella § 7.2, busta di trasporto, busta di anomalia, ricevuta completa/breve/sintetica, `daticert.xml` assente, XML malformato, oggetto RFC 2047, busta annidata, `daticert` estivo con `zona = +0200`, e una busta di anomalia per ogni gestore incontrato. Per ognuno un `.json` con il risultato atteso di `sbusta()`.
- **PEC-R71** I campioni sono firmati con una CA finta (`cryptography`) come le buste vere; un test prova che firmata, alterata, di una CA sconosciuta o senza firma la stessa ricevuta si riconosce allo stesso modo e che il modulo `firma.py` non esiste più (D-32).
- **PEC-R71b** Casella: salvataggio con login SMTP e IMAP di prova (`aiosmtpd` e server IMAP di test), con `ssl` e `starttls`; password sbagliata → non salvata (CA-PEC-90); passaggi di stato di § 4.2 con evento `pec.casella_stato`; criterio 8 (password solo nella sua colonna). Limiti e pause: PEC-R18h.
- **PEC-R72** Copertura di `sbusta.py` e della correlazione (`ricezione.py`) ≥ 90 % delle righe.

### 12.2 Integrazione (in CI)

- **PEC-R73** Un «gestore finto» in Python: server SMTP (`aiosmtpd`) che accetta il messaggio e deposita nella casella IMAP di test (greenmail o dovecot in container) una ricevuta di accettazione e una di consegna firmate con la CA finta, con ritardi configurabili. Scenari: tutto ok; solo accettazione (→ `A-24H` con orologio simulato); mancata consegna; ricevute in ordine invertito; ricevuta duplicata; caduta della connessione IDLE; crash simulato fra il passo 1 e il passo 2 di PEC-R23 (al riavvio il messaggio si elabora una volta); sha256 dei bytes ricevuti da `aiosmtpd` uguale a `sha256_inviato`; password cambiata a worker attivo (casella `sospesa`, nessun ciclo); consegna a un alias (`A-DEST` + revisione).

### 12.3 Caselle di prova reali (manuale, prima del rilascio)

- **PEC-R74** Due caselle PEC di prova di gestori diversi (es. una Aruba, una Poste o Legalmail), intestate al progetto, **mai** enti pubblici come destinatari. Lo script `aco pec collaudo` invia da A a B e da B ad A, attende le ricevute, verifica tutto il percorso e produce un rapporto con sha256 dei messaggi. Le caselle e il loro costo sono una decisione di Fabio.
- **PEC-R75** Prova di mancata consegna: invio a un indirizzo inesistente su un dominio PEC del gestore di prova. Prova di destinatario non PEC: invio a una casella ordinaria di proprietà del progetto [da verificare: alcuni gestori bloccano l'invio verso caselle ordinarie, altri lo consentono].
- **PEC-R76** I campioni reali raccolti in collaudo, anonimizzati, entrano in `tests/pec/campioni/` (uno per fornitore PEC incontrato, solo come casi di prova: il codice non ha logica per fornitore, PEC-R04).

## 13. Criteri di accettazione

1. Dato un `.eml` di ciascun tipo in § 7.2, `sbusta()` restituisce il tipo atteso e i campi di `daticert` attesi (test PEC-R70 verdi).
2. Un messaggio inviato con il gestore finto passa `in_invio → inviato → accettato → consegnato` e `consegnato_il` è la data in `daticert.xml`, non l'ora di arrivo IMAP.
3. Lo stesso `.eml` ricevuto due volte (o il worker riavviato a metà) produce **una** busta e **un** evento.
4. Senza ricevute per 24 h (orologio simulato) si apre `A-24H` e la pratica è `richiede_revisione`.
5. Una ricevuta con firma di una CA sconosciuta, alterata o senza firma è correlata e aggiorna lo stato di consegna come le altre: nessuno stato della firma, nessuna anomalia, nessuna revisione (D-32, 9/12/2026; fino alla 0.13: `catena_non_valida` e revisione).
6. Un secondo invio di tipo `richiesta` allo stesso ente entro N giorni è rifiutato dal database (`LIMITE_PER_ENTE`) anche lanciando due worker in parallelo.
7. Dopo una mancata consegna non parte nessun invio automatico verso lo stesso ente.
8. La password di casella sta solo in `casella_pec.password` (PEC-R04): un test cerca la stringa del segreto di prova in log, eventi, `evento.dati`, risposte API/MCP ed esportazioni e non la trova; in `dati.db` compare una sola volta, in quella colonna.
9. Il collaudo con le caselle reali (PEC-R74) produce ricevute riconosciute da entrambi i gestori (dai metadati della busta; la firma non si verifica, D-32).
10. Un job huey che prova a inviare un messaggio di tipo `segnalazione` riceve un errore (dal trasporto e, senza `approvato_da`, dal `CHECK` del database).
11. Un worker ucciso dopo il salvataggio del blob e prima della riga in `messaggio_in` non perde il messaggio: al riavvio viene elaborato una volta sola.
12. Lo sha256 dei bytes ricevuti dal server SMTP di test coincide con `sha256_inviato`.
13. Un nuovo tentativo SMTP che cadrebbe fuori da `in_finestra()` parte alla prossima finestra valida.

## 14. Fuori da questa sezione

Scelta dell'indirizzo dell'ente (instradamento: specifica § 6); calcolo delle scadenze legali (sezione scadenze); interpretazione delle risposte con LLM; estrazione dei documenti `.p7m`; invio delle segnalazioni ANAC (sempre manuale, specifica § 10.2).

## Registro delle revisioni

| versione | data | modifica |
|---|---|---|
| 0.15 | 9/12/2026 | lacune emerse dalla demo (#21), § 15: revisioni `ricevuta_orfana`, `messaggio_non_collegato` (anche per il collegamento debole) e `pec_anomalia` aperte dal codice, decisioni di smistamento; riformulazione con gli effetti della richiesta senza slot; `invio.rinviato` una volta per motivo e data prevista |
| 0.1 | 1/12/2026 | prima stesura |
| 0.3 | 1/12/2026 | PEC-R08 allineata a 14 FIR-R17 e estesa a `segnalazione`; slot «1 ogni N giorni per ente» (decisione D) in PEC-R06, esempio, PEC-R56 |
| 0.6 | 1/12/2026 | implementazione M2 (§ 15): scelte e scostamenti; § 7.3 riapertura delle pratiche chiuse (T31) |
| 0.7 | 1/12/2026 | decisioni di Fabio: errore SMTP definitivo → pratica `errore_invio` (03 T33); PEC-R23b come impostazione disattivata di default, attuata (job `pec_minimizza`); PEC-R08 attuata in M3 (`via_non_valida` prima dell'accodamento) |
| 0.14 | 9/12/2026 | decisione D-32 di Fabio: firme digitali come rumore tecnico. § 8 riscritto (PEC-R40-R44): nessuna verifica S/MIME, ricevute riconosciute dai metadati della busta, `smime.p7s`/`daticert.xml`/`postacert.eml` solo dato tecnico; tolti `firma.py`, `firma_gestore`, `A-FIRMA`, `ca-pec.pem`; criteri 5 e 9, PEC-R71/R72, § 7.3 e § 15 allineati (#20) |
| 0.13 | 3/12/2026 | decisione di Fabio del 3/12/2026 (D-29): PEC-R20 con invii 7 giorni su 7 (esclusioni di calendario come opzioni spente); PEC-R05d misura a ritmo costante (04 SCH-R02.6), giorno provato contato sul giorno di calendario |
| 0.12 | 2/12/2026 | decisione di Fabio del 2/12/2026 (D-27: più caselle economiche, niente Legalmail Massiva): PEC-R03f ruoli della casella (`invio`, `ricezione`, `invio_ricezione`) e casella di ricezione dedicata; PEC-R05d taratura prudente dei limiti (2/20/50, +25 % dopo un giorno provato, ritorno al valore sicuro al primo segnale con il testo SMTP); PEC-R20 finestra 0-24 di default, 9-12 solo se la campagna la chiede; PEC-R21b lettura di tutte le caselle, anche sospese per l'invio; PEC-R50b correlazione fra caselle del richiedente; `Reply-To` = casella di ricezione (PEC-R10); § 4.1 con `ruolo` e `taratura` |
| 0.11 | 2/12/2026 | PEC-R05b: default 5 / 60 / **150** (era 100, senza fonte) dai limiti pubblicati dei gestori ([analisi](../analisi/limiti-gestori-pec.md), #6); casella per invii automatizzati come esempio in § 4.1; PEC-R05c: preset dei gestori come dati in `config/preset-pec.yaml`, con test; PEC-R18b: nessun gestore pubblica i testi SMTP di superamento |
| 0.10 | 2/12/2026 | PEC-R06: nessun limite per dominio di default, decisione di Fabio del 2/12/2026 (chiude la proposta della 0.8) |
| 0.9 | 2/12/2026 | (superata dalla 0.10) PEC-R06: torna il limite di 3 al giorno per dominio di default; la 0.8 era una proposta registrata per errore come decisione di Fabio |
| 0.8 | 2/12/2026 | (corretta dalla 0.9) PEC-R06: niente limite per dominio PEC destinatario di default (decisione di Fabio: il limite vale per ente; l'antispam dei gestori si governa con i limiti della casella, PEC-R05) |
| 0.2 | 1/12/2026 | revisione: deduplica in SQLite, serializzazione unica, segnalazione bloccata nei dati, due messaggi per ANAC/RPCT, finestra condivisa, minimizzazione, domicilio digitale, casi limite, fonti marcate |

## Revisione (0.2)

Accolte tutte le osservazioni della revisione del 1/12/2026, con questi adattamenti motivati:

- **Più destinatari della segnalazione**: scelti due messaggi distinti invece della tabella `messaggio_destinatario`; è la soluzione più semplice e lascia valide PEC-R15, PEC-R53 e la macchina a stati.
- **Privacy**: non accolto alla lettera «il corpo non si scarica»: per correlare con le chiavi 3-4 serve il `postacert.eml`, cioè il corpo. Si scarica, si classifica e, se non correlato, si cancella entro 24 h (PEC-R23b). Questo deroga all'archivio append-only e va approvato da Fabio e confermato in revisione legale.
- **Ordine dei criteri di accettazione**: i nuovi criteri 10-13 sono aggiunti senza rinumerare quelli esistenti, per non rompere i riferimenti.
- Nessuna osservazione scartata come infondata; i fatti non verificati restano marcati [da verificare].


### 0.3 (1/12/2026) — allineamento fra sezioni

Tabella `casella` → `casella_pec` (nome di 01); `invii_ente` → `slot_invio` (01 § 6); PEC-R06b non più opzionale e senza il rimando a un «§ 23» della 04 che non esiste; il CC all'RPCT di una segnalazione ANAC è il secondo messaggio descritto in 03 § 8.3; uso delle caselle da parte di più richiedenti e caselle storiche in 10 § 2.

## Allineamento alle decisioni del 1/12/2026

Decisioni di Fabio del 1/12/2026 (`DECISIONI.md`): costruzione da zero con design nostro ([perché](../perche-da-zero.md)), riuso massimo di librerie ([11](11-componenti-riusati.md)), uso anche locale e leggero ([12](12-locale-desktop.md)), interfaccia MCP ([13](13-mcp.md)), firma autografa in immagine ([14](14-firma-autografa.md)). In caso di conflitto sulle **librerie** vale la 11; sulla **modalità locale** la 12; su **MCP** la 13; sulla **firma** la 14.

- **PEC-R90.** Il sottosistema PEC funziona uguale in modalità locale e server (12): stessa casella, stessi limiti, IMAP IDLE con ripiego a polling; al riavvio dopo giorni di computer spento riprende dall'ultimo UID (12 LOC-R33).
- **PEC-R91.** Le credenziali SMTP e IMAP della casella si inseriscono come in un normale programma di posta (PEC-R04), con lo stesso meccanismo in locale e sul server; nessuna cifratura e nessun portachiavi del sistema: protezione con i permessi dei file (decisione J). La procedura guidata (`accessocivico init`, 12 § 3) prova login IMAP e SMTP prima di salvarle.
- **PEC-R92.** Nessun invio via MCP (13 § 5). La via valida dell'invio (PEC-R08) si legge insieme a 14 FIR-R17: la firma in immagine si aggiunge, non sostituisce domicilio digitale o documento d'identità.

*Accettazione:* CA-PEC-90, `accessocivico init` con password errata non salva la casella e mostra l'errore del server IMAP.

**Allineamento 1/12/2026 (sera).** Limite per ente con un solo parametro `giorni_fra_richieste_per_ente` (predefinito 7, D-01); slot `non_partito` consumato (D-07); riesame in blocco per le mancate risposte (D-05). Fonte unica: 01 § 6.

### 0.4 (1/12/2026) — PEC configurata come casella normale e limiti per casella (decisioni H e I di Fabio, 1/12/2026)

§ 4.1: tolti `gestore`, `segreto_ref` e `config/gestori.yaml`; campi SMTP/IMAP con host, porta, TLS, utente, password; limiti `max_per_minuto`, `max_per_ora`, `max_per_giorno`; `pausa_fino_a`; preset dei fornitori facoltativi e futuri (PEC-R05c). PEC-R04, PEC-R05, PEC-R91 riscritti; nuovi PEC-R05b, R05c; nuova § 5.3 sul superamento dei limiti del fornitore (PEC-R18b-R18h: errori 4xx/5xx riconosciuti, pausa con attesa crescente, ripresa con un messaggio, metriche, test). Restano da allineare il § 11 (tabelle) e il § 12 (test) a questi campi [fatto nella 0.5].

### 0.5 (1/12/2026) — revisione «H+I PEC»

Password PEC in chiaro in `casella_pec.password` come unica via (allineate 07 SEC-R01/R02/R04, 09 CFG-R02, 12 LOC-R40/R42/CA-LOC-40, 16 TST-R82, criterio 8); nuovo § 4.2 con il modello unico degli stati della casella (`in_errore` tolto, `motivo_sospensione`, uscita da ogni stato; le pause per limite non contano per `A-SMTP`); `config/gestori.yaml` → `config/ca-pec.yaml` solo per le CA; PEC-R18b senza `4.3.2` e senza la regola sulle connessioni chiuse, ticket #6 per i testi reali; PEC-R18c e 01 LIM-R03: giorno dello slot invariato, N giorni dall'invio reale; PEC-R05b senza il riferimento a Legalmail; § 11 rimanda a 01 § 5.2, § 12 con PEC-R71b; PEC-R76 senza «uno per gestore» come requisito.

## 15. Implementazione M2 (codice in `src/aco/pec/`)

Moduli: `sbusta.py` (funzione pura), `trasporto.py` (smtplib, imap-tools), `invio.py`, `ricezione.py` (correlazione inclusa), `anomalie.py`, `caselle.py` (stati e prova), `finestra.py` (`in_finestra`, PEC-R20). Job huey `pec_invia` (ogni minuto), `pec_leggi` (ogni 2 minuti), `pec_anomalie` (ogni 15 minuti), spegnibili da `config.toml`. Comandi: `aco pec caselle | prova-casella <id> | invia [--casella] | leggi [--casella] | anomalie | riprendi <id> | taratura [--casella] [--avvia | --ferma | --controlla]`. Dalla 0.12 (D-27): `pool.py` (pool di invio, casella di ricezione, ridistribuzione, 04 CAM-R03b/c, SCH-R43), `taratura.py` (PEC-R05d, job `pec_taratura` ogni giorno alle 0:07), migrazione `aco_pratiche 0010` (`casella_pec.ruolo`, `casella_pec.taratura`, `campagna.casella_ricezione_id`, tabella `campagna_casella`).

Scelte e scostamenti dalla spec, con il motivo:

- **Tabelle**: vale 01 (fonte unica), non il § 11. Niente `messaggio_in` né `busta`: le buste ricevute sono `messaggio_pec` (`direzione='entrata'`, `chiave_entrata` = identificativo PEC o sha256) e `ricevuta_pec`; la deduplica sta nei loro `UNIQUE`. Aggiunte a 01: `messaggio_pec.smtp_iniziato_il`, `smtp_tentativi`, `smtp_esito`, `prossimo_tentativo_il`, `richiede_revisione`, stato `errore_invio`; `casella_pec.ultima_lettura_imap_il`, `pause_consecutive` (migrazione `aco_pratiche 0003`). Lo stato «in invio» di § 9.1 è `in_coda` con `smtp_iniziato_il` valorizzato e `smtp_esito` vuoto.
- **Revisioni aperte dal codice** (0.15, #21; prima c'erano solo eventi e `richiede_revisione`): ricevuta orfana → revisione `ricevuta_orfana` con `revisione.ricevuta_id` (01 PEC-R04); messaggio senza pratica → `messaggio_non_collegato` con i candidati (PEC-R51, 01 PEC-R05), visibile al titolare della casella; collegamento `debole` (PEC-R52) → `messaggio_non_collegato` sulla pratica, che resta ferma finché una persona non conferma; anomalie che chiedono una decisione (`A-DEST`, `A-INDICEPA`, `DATICERT`, `A-NONPEC`, `INVIO-INCERTO`, `A-24H`) → `pec_anomalia` sul messaggio. Una revisione si apre una volta per oggetto e motivo (`aco/pratiche/revisioni.py`). Decisioni (`aco/pec/smistamento.py`, da web, CLI e API): `collega` (conferma il debole o collega a una pratica scelta: poi T10 o T31 come un collegamento forte; evento `pec.collegamento_confermato`), `estraneo`, ricevuta `estranea` o collegata al messaggio inviato con quel Message-ID (solo il riferimento, nessun effetto di stato ricalcolato), `chiudi` con decisione per anomalie e scadenze. Chiudere un'anomalia non rimette in coda nulla (PEC-R19: mai reinvio automatico).
- **Riformulazione** (03 T16): il messaggio `riformulazione` ha gli effetti della richiesta (T03 all'invio, T05 e nuova G0 alla consegna, T06, T07, T33, recupero dalla ricevuta) e la sua finestra oraria, ma non prende lo slot per ente (LIM-R04).
- **`invio.rinviato` una volta per motivo e data prevista** (0.15, #21): lo slot per ente occupato si ritenta a ogni giro, ma l'evento (con `data_prevista` = ultimo slot dell'ente o della PEC + N giorni) si scrive solo se per la pratica non c'è già lo stesso motivo con la stessa data; stesso trattamento per `via_non_valida` e per gli errori della campagna (`invio.rinviato(...)`). Prima: fino a 1440 eventi al giorno per pratica con il job ogni minuto.
- **Elaborazione in linea**: il blob si salva prima, poi in una sola transazione righe, eventi e `ultimo_imap_uid` (PEC-R23); niente job `elabora` separato. Il criterio 11 resta vero: un crash dopo il blob rilegge il messaggio e i vincoli scartano i doppioni.
- **Firma**: dalla 0.14 (D-32, 9/12/2026) nessuna verifica: `firma.py` tolto, `firma_gestore` tolta da `messaggio_pec` e `ricevuta_pec` (migrazione `aco_pratiche 0012`), niente `ca-pec.pem`, niente anomalia `A-FIRMA`, niente revisione `firma_non_valida`. Fino alla 0.13 la firma si verificava con `asn1crypto` + `cryptography` contro `<cartella dati>/ca-pec.pem`.
- **XML**: `xml.etree` (11), DOCTYPE rifiutato; codifica sbagliata ritentata in latin-1 (`xml_recuperato`).
- **Message-ID**: `<codice-pratica.64-bit-casuali@dominio-casella>`, corto per non essere ripiegato a 78 colonne (con `make_msgid` il ripiego rompeva il confronto).
- **IMAP**: polling per UID; **IDLE non implementato** (PEC-R21): il job ogni 2 minuti basta in modalità locale. I bytes si leggono con `UID FETCH (BODY.PEEK[])` sul client imaplib di imap-tools, che altrimenti ricostruisce il messaggio e cambierebbe lo sha256.
- **Errore SMTP definitivo** su una `richiesta`: messaggio `errore_invio`, slot `non_partito` (D-07), pratica resta `in_coda` con `richiede_revisione` (03 non ha una transizione `in_coda → errore_invio`) [da decidere in 03].
- **A-24H** porta la pratica in `errore_invio` (03 T07); una consegna tardiva la riporta a `in_attesa_risposta` (T32).
- **Tentativi 4xx**: 3 tentativi (attese 5 e 15 minuti), poi `errore_invio`; A-SMTP sospende la casella dopo 3 errori 4xx/rete in 1 ora.
- **Non ancora fatto**: PEC-R08 (`via_non_valida`: serve il PDF di M3), PEC-R14 (passaggio a `breve` oltre il limite di dimensione), PEC-R18d proposta di limiti più bassi dopo 3 pause, PEC-R18g metriche, A-DOMINIO, A-GIORNO, A-PIENA, A-HASH, `stato_salute`, `aco pec collaudo` con caselle reali (PEC-R74, decisione di Fabio sulle caselle).

Test (16): `tests/test_pec_unita.py` (corpus di 16 campioni in `tests/dati/pec/campioni/` con `.json` atteso, rigenerabile con `genera_campioni.py`; firme ignorate: firmata, alterata, CA sconosciuta, senza firma; classificazione SMTP; finestra), `tests/test_pool_taratura.py` (pool, ruoli, casella di ricezione, finestra, taratura, D-27) e `tests/test_pec_integrazione.py` (aiosmtpd e un server IMAP minimo in Python, entrambi con TLS implicito e STARTTLS e una CA finta: criteri 2-8, 10-13 e PEC-R18h, 100 messaggi con tutti gli stati). Il server IMAP in Python risolve il [da verificare] di 16 TST-R21: gira su Linux, macOS e Windows senza Docker.
