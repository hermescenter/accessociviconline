# Decisioni

## Prese

- **2026-12-01 — Repository autonomo** (Fabio Pietrosanti): la piattaforma vive in `hermescenter/accessociviconline`, orientata al riuso; il progetto analisi-spesa-ict la coordina all'inizio e la usa via API.
- **2026-12-01 — Solo PEC** (Fabio): ogni invio e ricezione passa per PEC.
- **2026-12-01 — Limiti conservativi pubblici** (Fabio): preset prudente, comunicato pubblicamente.

- **2026-12-01 — Licenza AGPL-3.0** (Fabio).
- **2026-12-01 — Python + SQLite autocontenuto** (Fabio): niente server di database.
- **2026-12-01 — LLM configurabili** (Fabio): API compatibili OpenAI, modelli locali, CLI degli assistenti in abbonamento.
- **2026-12-01 — Al massimo 1 richiesta a settimana per ente destinatario** (Fabio), su tutta la piattaforma.
- **2026-12-01 — Segnalazioni ANAC nella specifica** (Fabio): § 10.2, mai automatiche.
- **2026-12-01 — Monitoraggio di ufficio accesso civico e registro degli accessi** (Fabio): la misura sistematica va nel monitoraggio della trasparenza (progetto analisi-spesa-ict / transparency monitoring); qui si usa solo per l'instradamento.
- **2026-12-01 — Grafica ispirata a Bootstrap Italia**, mobile first, logo e immagine social.
- **2026-12-01 — Costruzione da zero** (Fabio): design nostro, niente fork di froide o Alaveteli; il perché, con considerazioni tecniche e funzionali verificate sul codice, è pubblicato in [Perché da zero](docs/perche-da-zero.md) e in spec 11 § 1.
- **2026-12-01 — Riuso massimo dei componenti** (Fabio): una libreria esistente per ogni componente (email/IMAP/SMTP, coda, scheduler, macchina a stati, template, PDF, firma, errori/log, festività, web/API, auth, Telegram, LLM, MCP), «non reinventiamo l'acqua calda»; codice nostro solo come colla e logica di dominio italiana. Scelte e regola per aggiungere dipendenze in spec 11.
- **2026-12-01 — Uso locale leggero** (Fabio): nasce per server ma gira anche sul computer di una persona; poche dipendenze, nessun servizio esterno obbligatorio (niente Redis, DB server, Docker obbligatorio), installazione con un comando (`uv tool`/`pipx`), procedura guidata (PEC, anagrafica, documenti, firma), tutto in una cartella dati; Sentry, Telegram, LLM remoto opzionali e disattivabili. Spec 12. Perché: chi fa richieste da sé non deve gestire un server.
- **2026-12-01 — Interfaccia MCP** (Fabio): oltre alle API, stesse funzioni e permessi; profilo pubblico in sola lettura, privato autenticato; invio, approvazioni e segnalazioni ANAC **mai** via MCP. Spec 13. Perché: gli assistenti AI possono consultare e preparare, ma ogni atto verso un ente resta una scelta umana.
- **2026-12-01 — Firma autografa in immagine** (Fabio): nel profilo del richiedente si carica la foto della firma, apposta nei PDF di richiesta, sollecito, riesame e segnalazione; mai pubblica, conservata cifrata. Spec 14.
- **2026-12-01 — Django + django-ninja confermati** (conseguenza del riuso, spec 11 § 2): risolve la D-02 della spec; versione di Django ancora aperta (D-12).

## Aperte (proposte)

| tema | proposta | chi decide |
|---|---|---|
| limiti secondari (domini PEC, rampa) | valori della [politica di invio](docs/limiti-di-invio.md) | revisione legale |
| template di base | modulo «tipo» degli enti, derivato da Linee guida ANAC / Circolare 2/2017 | revisione legale |
