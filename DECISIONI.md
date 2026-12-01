# Decisioni

## Prese

- **2026-12-01 — Repository autonomo** (Fabio Pietrosanti): la piattaforma vive in `hermescenter/accessociviconline`, orientata al riuso; il progetto analisi-spesa-ict la coordina all'inizio e la usa via API.
- **2026-12-01 — Solo PEC** (Fabio): ogni invio e ricezione passa per PEC.
- **2026-12-01 — Limiti conservativi pubblici** (Fabio): preset prudente, comunicato pubblicamente.

- **2026-12-01 — Licenza AGPL-3.0** (Fabio).
- **2026-12-01 — Python + SQLite autocontenuto** (Fabio): niente server di database.
- **2026-12-01 — LLM configurabili** (Fabio): API compatibili OpenAI, modelli locali, CLI degli assistenti in abbonamento. *(estesa più sotto: «LLM: tutte le vie possibili»)*
- **2026-12-01 — Al massimo 1 richiesta a settimana per ente destinatario** (Fabio), su tutta la piattaforma. *(precisata più sotto: un solo parametro, 1 richiesta ogni N giorni, default 7)*
- **2026-12-01 — Segnalazioni ANAC nella specifica** (Fabio): § 10.2, mai automatiche.
- **2026-12-01 — Monitoraggio di ufficio accesso civico e registro degli accessi** (Fabio): la misura sistematica va nel monitoraggio della trasparenza (progetto analisi-spesa-ict / transparency monitoring); qui si usa solo per l'instradamento.
- **2026-12-01 — Grafica ispirata a Bootstrap Italia**, mobile first, logo e immagine social.
- **2026-12-01 — Costruzione da zero** (Fabio): design nostro, niente fork di froide o Alaveteli; il perché, con considerazioni tecniche e funzionali verificate sul codice, è pubblicato in [Perché da zero](docs/perche-da-zero.md) e in spec 11 § 1.
- **2026-12-01 — Riuso massimo dei componenti** (Fabio): una libreria esistente per ogni componente (email/IMAP/SMTP, coda, scheduler, macchina a stati, template, PDF, firma, errori/log, festività, web/API, auth, Telegram, LLM, MCP), «non reinventiamo l'acqua calda»; codice nostro solo come colla e logica di dominio italiana. Scelte e regola per aggiungere dipendenze in spec 11.
- **2026-12-01 — Uso locale leggero** (Fabio): nasce per server ma gira anche sul computer di una persona; poche dipendenze, nessun servizio esterno obbligatorio (niente Redis, DB server, Docker obbligatorio), installazione con un comando (`uv tool`/`pipx`), procedura guidata (PEC, anagrafica, documenti, firma), tutto in una cartella dati; Sentry, Telegram, LLM remoto opzionali e disattivabili. Spec 12. Perché: chi fa richieste da sé non deve gestire un server.
- **2026-12-01 — Interfaccia MCP** (Fabio): oltre alle API, stesse funzioni e permessi; profilo pubblico in sola lettura, privato autenticato; invio, approvazioni e segnalazioni ANAC **mai** via MCP. Spec 13. Perché: gli assistenti AI possono consultare e preparare, ma ogni atto verso un ente resta una scelta umana.
- **2026-12-01 — Firma autografa in immagine** (Fabio): nel profilo del richiedente si carica la foto della firma, apposta nei PDF di richiesta, sollecito, riesame e segnalazione; mai pubblica, conservata come file privato (non cifrata dalla decisione J). Spec 14.
- **2026-12-01 — Django + django-ninja confermati** (conseguenza del riuso, spec 11 § 2): risolve la D-02 della spec; versione di Django ancora aperta (D-12).

- **2026-12-01 — Principio «easy life»** (Fabio): a parità di risultato vince la soluzione più semplice da installare, configurare e spiegare. Le decisioni che seguono lo applicano.
- **2026-12-01 — Niente 2FA** (Fabio, G): nessuna autenticazione a due fattori, neppure per approvare segnalazioni ANAC; le approvazioni restano solo da sessione web. Spec 07 SEC-R18.
- **2026-12-01 — Niente cifratura di base dati e file** (Fabio, J): protezione con i permessi dei file e del sistema; niente AES-GCM a busta, chiave master, `segreti.env` cifrato. Supera D-03. La verifica S/MIME delle ricevute PEC non è cifratura e resta. Spec 01, 07, 12, 14.
- **2026-12-01 — PEC configurata come una casella normale** (Fabio, H): il gestore PEC è irrilevante; si inseriscono host, porta, TLS, utente e password di SMTP e IMAP. La password sta in chiaro nel database (`casella_pec.password`), protetta dai permessi (con J). I preset dei fornitori sono un comodo facoltativo da valutare dopo. Perché: è come configurare un normale programma di posta, niente logica per fornitore. Spec 02 § 4, 07 SEC-R01.
- **2026-12-01 — Limiti di invio per casella** (Fabio, I): `max_per_minuto`, `max_per_ora`, `max_per_giorno` configurabili per casella, sommati al limite per ente (`giorni_fra_richieste_per_ente`); un errore di limite del fornitore mette la casella in pausa con ripresa graduale. Perché: il fornitore PEC può avere limiti propri. Spec 02 PEC-R05, § 5.3; 04 SCH-R42.
- **2026-12-01 — Oscuramento dei dati per la pubblicazione** (Fabio, K): richieste e risposte pubblicate nelle campagne pubbliche oscurano i dati del richiedente e di terzi; si valuta il riuso chirurgico di codice autocontenuto di froide (OKF Germania) o Alaveteli (mySociety), compatibile con AGPL-3.0, oppure una reimplementazione; in ogni caso con una batteria di test. Spec 15.
- **2026-12-01 — Oscuramento: strada ibrida** (proposta della spec 15, da confermare da Fabio): si scrive da noi il motore (regole, PDF con PyMuPDF e rimozione vera del testo, revisione umana); si riusano solo pezzi piccoli e autocontenuti: tabella degli accenti e casi di test di Alaveteli (AGPL-3.0, tradotti), `replace_word`/`remove_closing` di froide (MIT, con avviso). Perché: il solo riuso copierebbe difetti noti e dipendenze pesanti; tutto da zero perderebbe test già provati.
- **2026-12-01 — Batteria di test per tutta la piattaforma** (Fabio, L): in particolare oscuramento, PEC, termini e limiti. Spec 16.
- **2026-12-01 — LLM: tutte le vie possibili** (Fabio): API compatibili OpenAI e altri fornitori, modelli locali leggeri (Ollama, llama.cpp, LM Studio), CLI in abbonamento (`claude -p`, `codex exec`, `gemini`), app desktop (ChatGPT, Claude, Grok) che si collegano al **nostro** server MCP, leggono la coda delle risposte da classificare e scrivono la classificazione: è l'unica scrittura nuova ammessa via MCP, con revisione umana sui casi critici. Spec 05 § 2.4, 13 MCP-R18b.
- **2026-12-01 — Generatore di firma** (Fabio): oltre alla foto, un generatore di firma «a penna» con font calligrafici liberi (OFL), piccole irregolarità e anteprima animata del tratto. La firma generata non è autografa in senso stretto: la validità dell'istanza (art. 65 CAD) poggia su copia del documento d'identità o invio dalla PEC personale [da verificare con revisione legale]. Spec 14 § 3.9.
- **2026-12-01 — Segreti mai nel portachiavi del sistema** (Fabio): un solo meccanismo, uguale su server e computer personale: file di configurazione dei segreti + variabili d'ambiente, permessi ristretti (`segreti.env` 0600); la cifratura facoltativa con passphrase è tolta dalla decisione J. `keyring` esce dalle dipendenze. Spec 12 § 6.
- **2026-12-01 — Periodicità per ente con un solo parametro** (Fabio): «al massimo 1 richiesta ogni N giorni per lo stesso ente», default N = 7, con la spiegazione accanto (serve a non dare noia all'ente). Parametro `giorni_fra_richieste_per_ente`. Risolve D-01: niente più doppia regola settimana ISO + 7 giorni. Spec 01 LIM-R02.
- **2026-12-01 — Slot consumato anche se la PEC non parte** (Fabio, D-07: sì).
- **2026-12-01 — Riesame in blocco per le mancate risposte nelle campagne** (Fabio, D-05: sì). I dinieghi motivati restano singoli.
- **2026-12-01 — Campagne pubbliche aperte a tutti, due soli ruoli** (Fabio, D-11): qualunque utente può creare una campagna pubblica; i ruoli sono solo `utente` e `amministratore`; chi possiede la campagna ne fa le revisioni. Spec 01 § 2, 07 § 5.2, 10 ACC-R02.
- **2026-12-01 — Niente cartella `privato/`** (Fabio, F): firma e documenti d'identità stanno nell'archivio `archivio/blobs/sha256/…` come blob privati (dalla decisione J non cifrati); 14 FIR-R09 allineata a 12 LOC-R20 e 01 RICH-R21.

- **2026-12-01 — Open data «accesso civico» come fonte arricchita** (Fabio): contatti e moduli degli enti arrivano dall'open data prodotto dal crawler del monitoraggio trasparenza di analisi-spesa-ict (#87, [specifica](https://analisi-spesa-ict.mxmap.it/progetto/opendata-accesso-civico/)); dipendenza dichiarata e facoltativa, ripiego su IndicePA; nessun crawler degli enti qui all'MVP (spec 06 § 6).

- **2026-12-01 — Oscuramento sui dati noti del mittente** (proposta per Fabio, da sua indicazione): dizionario di varianti dal profilo + corrispondenza approssimata (RapidFuzz) + redazione vera (PyMuPDF); scansioni e foto con OCR a due motori (Tesseract, RapidOCR), riquadri e appiattimento; controllo finale indipendente che blocca la pubblicazione; modelli piccoli solo come extra facoltativi. Da decidere: modalità paranoica di default, extra con PyTorch. Spec 15 v0.2.
- **2026-12-01 — Ente cessato: solo data di cessazione** (Fabio): per gli enti non più in IndicePA si tiene solo `ente.cessato_il` (NULL = presente); il campo `attivo` è tolto. Perché: la data dice anche quando l'ente è sparito. Spec 01 § 5.3, 06 ENT-R03.
- **2026-12-01 — Macchina a stati: python-statemachine 3.2** (verifica tecnica, in attuazione di «Riuso massimo»): licenza MIT, ultima versione 3.2.2 del 14/10/2026; la stessa tabella delle transizioni genera la macchina e il trigger SQLite `trg_pratica_transizione`. Perché: risolve il [da verificare] di 01 PRA-R01 e 11; django-fsm non serve.
- **2026-12-01 — Riapertura delle pratiche chiuse** (Fabio): una pratica `chiusa` si riapre (`chiusa → da_classificare`, 03 T31) quando l'ente scrive dopo la chiusura. Perché: le risposte tardive dell'ente sono frequenti e vanno classificate nella stessa pratica; l'esito precedente resta negli eventi (`pratica.stato_cambiato`). Spec 01 PRA-R03, PRA-R01b.

## Aperte (proposte)

| tema | proposta | chi decide |
|---|---|---|
| limiti secondari (domini PEC, rampa) | valori della [politica di invio](docs/limiti-di-invio.md) | revisione legale |
| transizioni dell'accesso semplice verso il potere sostitutivo | proposta in 01 PRA-R01b, fuori dalla tabella di 03 | revisione legale |
| template di base | modulo «tipo» degli enti, derivato da Linee guida ANAC / Circolare 2/2017 | revisione legale |
