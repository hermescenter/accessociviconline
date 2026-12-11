# STATE — punto di ripresa

Per chiunque riprenda il lavoro, umano o Claude. Si aggiorna a ogni avanzamento (regola in AGENTS.md).

**Ultimo aggiornamento:** 2026-12-11 — passaggio alla sessione dedicata di sviluppo e operations.

## Come si lavora qui
- Sessione Claude dedicata «accesso-civico-online» (tmux `claude`, finestra omonima, e sessione tmux `accesso-civico-online`; remote control con lo stesso nome). Da qui si coordinano **sviluppo e operations** di Accesso Civico Online (ACO).
- Prima di iniziare: `AGENTS.md` (regole: spec, indice, roadmap, DECISIONI, sito e llms.txt nello stesso commit; `tools/controlla_docs.py` verde; test e CI verdi su Linux, macOS, Windows; nessuna PEC reale senza Fabio), `DECISIONI.md`, `docs/spec/index.md` § 5.0 «Stato reale», issue aperte.
- Push con `gh` come ubuntu (HTTPS). CI: `gh run list -w test`; macOS è lento (~35 min) e a volte GitHub annulla i job per mancanza di runner: si rilancia con `gh run rerun <id> --failed`.
- Server condiviso e con poca memoria (11/12: ~1 GB libero su 31): niente lavori pesanti in parallelo; la creazione della demo «media» dura ~14 minuti.
- Il bot Telegram di sviluppo pubblica sintesi AI alle 9:07, 13:07, 19:07 (`strumenti/sintesi_telegram.py`, cron di ubuntu, segreti in `~/.local/share/aco-bot/env`).

## Stato (11/12/2026)
- MVP M1-M6 fatto e provato senza invii reali; 555 test; spec 01-20; sito https://hermescenter.github.io/accessociviconline/ (Bootstrap Italia in copia locale dal 10/12).
- Funzioni recenti: categorie di richiesta (spec 17), ambito soggettivo e blocco «Ambito di applicazione» (spec 18), richieste fino a 10 CIG, persona giuridica (Associazione Hermes), prima richiesta singola poi una al mese, pool di caselle con ruoli (1 ricezione + N invio), taratura dei limiti a ritmo costante 24h 7/7, analisi delle risposte solo LLM con schemi di estrazione e KPI (spec 20), interfaccia degli scambi con allegati e contenitori, firme digitali trattate come rumore (mai verificate né mostrate), demo completa (`aco demo crea`, docs/demo.md, issue #21), lacune della spec chiuse (T08, T16, T25-T27, parere del Garante, revisioni, pubblicazione con oscuramento, coda estrazioni).
- Campagne dell'osservatorio (analisi-spesa-ict #86): 5 campagne A-E, 13.089 richieste a 8.068 enti; pagina https://analisi-spesa-ict.mxmap.it/progetto/campagne-accesso-civico-ict/ ; lo strumento dell'osservatorio crea le campagne via API fino alla prova a secco.

## In attesa di Fabio
- Caselle PEC reali per il collaudo (#9) e caselle per la campagna (1 ricezione + 3 invio, gestori diversi).
- Revisione legale del modello e delle domande (#1; documenti: modello https://claude.ai/artifact/5USNu1gdLnSWpTPNdiGtNe, revisione https://claude.ai/artifact/LC6NW82PoHpPqzB2HTunSe).
- Autorizzazione agli invii dopo il rendiconto del risultato parziale (analisi-spesa-ict #78).
- Decisioni aperte: scenario per stare nei 4 mesi (S7 proposto), Trenitalia/RAI, approvazione per regole della campagna permanente (D-28, spec 19), housing PSN cloud o no, solo spostamenti confermati nei numeri pubblicati, T08 con PDF rigenerato e nuova approvazione (proposta), D-23/D-24 (#15), D-25 invito a pubblicare.
- Bozza di release della demo `demo-2026-12-09` da pubblicare (va rigenerata dopo le ultime modifiche).

## Prossimi passi possibili (operations)
- Istanza ACO sul server per le campagne (utente dedicato, Caddy, dominio: forse sotto hermescenter.org, da decidere) — prepararla senza esporla finché Fabio non decide.
- Collaudo con le caselle reali appena arrivano: taratura, ricevute, lettura IMAP; raccogliere i testi degli errori (#6).
- Campagna permanente (spec 19) solo dopo la decisione D-28.
