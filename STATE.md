# STATE — punto di ripresa

Per chiunque riprenda il lavoro, umano o Claude. Si aggiorna a ogni avanzamento (regola in AGENTS.md).

**Ultimo aggiornamento:** 2026-12-11 — campagna «valutazione comparativa» preparata fino alla prova a secco.

## Come si lavora qui
- Sessione Claude dedicata «accesso-civico-online» (tmux `claude`, finestra omonima, e sessione tmux `accesso-civico-online`; remote control con lo stesso nome). Da qui si coordinano **sviluppo e operations** di Accesso Civico Online (ACO).
- Prima di iniziare: `AGENTS.md` (regole: spec, indice, roadmap, DECISIONI, sito e llms.txt nello stesso commit; `tools/controlla_docs.py` verde; test e CI verdi su Linux, macOS, Windows; nessuna PEC reale senza Fabio), `DECISIONI.md`, `docs/spec/index.md` § 5.0 «Stato reale», issue aperte.
- Push con `gh` come ubuntu (HTTPS). CI: `gh run list -w test`; macOS è lento (~35 min) e a volte GitHub annulla i job per mancanza di runner: si rilancia con `gh run rerun <id> --failed`.
- Server condiviso e con poca memoria (11/12: ~1 GB libero su 31): niente lavori pesanti in parallelo; la creazione della demo «media» dura ~14 minuti.
- Il bot Telegram di sviluppo pubblica sintesi AI alle 9:07, 13:07, 19:07 (`strumenti/sintesi_telegram.py`, cron di ubuntu, segreti in `~/.local/share/aco-bot/env`).

## Stato (11/12/2026)
- MVP M1-M6 fatto e provato senza invii reali; 555 test; spec 01-20; sito https://accessociviconline.it/ (Bootstrap Italia in copia locale dal 10/12).
- Funzioni recenti: categorie di richiesta (spec 17), ambito soggettivo e blocco «Ambito di applicazione» (spec 18), richieste fino a 10 CIG, persona giuridica (Associazione Hermes), prima richiesta singola poi una al mese, pool di caselle con ruoli (1 ricezione + N invio), taratura dei limiti a ritmo costante 24h 7/7, analisi delle risposte solo LLM con schemi di estrazione e KPI (spec 20), interfaccia degli scambi con allegati e contenitori, firme digitali trattate come rumore (mai verificate né mostrate), demo completa (`aco demo crea`, docs/demo.md, issue #21), lacune della spec chiuse (T08, T16, T25-T27, parere del Garante, revisioni, pubblicazione con oscuramento, coda estrazioni).
- Campagna «valutazione comparativa» (progetto hermescenter/valutazionecomparativa, D-29 dell'11/12/2026, issue #19 e #21 di quel repository): tutti gli enti che dal 2024 hanno acquistato software, anche in cloud o SaaS, con la valutazione comparativa (art. 68 CAD) chiesta per al massimo 10 CIG per ente: uno Microsoft, uno Google, uno per gestionale principale, il resto per importo; il SaaS è software, il cloud senza software no (D-30). Selezione dai dati dell'Osservatorio ICT (regola 0.2): 11.713 enti, 44.594 CIG. Imbuto del software chiesto all'Osservatorio (mxmap-it/analisi-spesa-ict#92). Categoria `valutazione-comparativa-art68` e schema di estrazione in `strumenti/campagna_aco/` di quel repository. Prova a secco completa riuscita l'11/12 in un'istanza locale con richiedente e caselle finte (`.lavoro/vc-prova`, non in git): calendario di circa 12 settimane con una casella. Partenza intorno a gennaio 2027, solo dopo il decreto di riordino del CAD in GU e con il via libera di Fabio.
- Campagne dell'osservatorio (analisi-spesa-ict #86): 5 campagne A-E, 13.089 richieste a 8.068 enti; pagina https://analisi-spesa-ict.mxmap.it/progetto/campagne-accesso-civico-ict/ ; lo strumento dell'osservatorio crea le campagne via API fino alla prova a secco.

## In attesa di Fabio
- Caselle PEC reali per il collaudo (#9) e caselle per la campagna (1 ricezione + 3 invio, gestori diversi).
- Revisione legale del modello e delle domande (#1; documenti: modello https://claude.ai/artifact/5USNu1gdLnSWpTPNdiGtNe, revisione https://claude.ai/artifact/LC6NW82PoHpPqzB2HTunSe).
- Autorizzazione agli invii dopo il rendiconto del risultato parziale (analisi-spesa-ict #78).
- Decisioni aperte: scenario per stare nei 4 mesi (S7 proposto), Trenitalia/RAI, approvazione per regole della campagna permanente (D-28, spec 19), housing PSN cloud o no, solo spostamenti confermati nei numeri pubblicati, T08 con PDF rigenerato e nuova approvazione (proposta), D-23/D-24 (#15), D-25 invito a pubblicare.
- Bozza di release della demo `demo-2026-12-09` da pubblicare (va rigenerata dopo le ultime modifiche).

## Proposta di sviluppo per la campagna «valutazione comparativa» (A-14 di quel progetto)
- Categoria di richiesta con due campi facoltativi: `informazioni` (paragrafi nel corpo, dichiarati come non modificativi dell'oggetto) e `allegati` (testo fisso reso in PDF e unito alla richiesta). Servono per il § 3 e l'Allegato 1 del modello di richiesta 0.5 di quel progetto. Spec 17, nuova versione del modello di richiesta, test. Da fare solo con l'ok di Fabio.
- Enti fuori IndicePA: 638 enti (4.519 CIG) restano fuori perché le righe di campagna richiedono il codice IPA.

## MCP come interfaccia AI alle campagne (#22, 11/12/2026)
- Richiesta di Fabio: governare le campagne dalla chat (Claude, ChatGPT), con notifiche e verifiche degli avanzamenti, e LLM sul server o sul client. Oggi via MCP non esistono invio, approvazioni e attivazioni (MCP-R16): decisione di Fabio fra le strade A, B e C dell'issue (proposta A: approvazione con un link web di conferma).

## Indirizzo del sito: https://accessociviconline.it (dal 14/12/2026)

- **Dominio:** registrato il 14/12/2026 su Internet.bs (account di Fabio, `~/domains.py`), intestato ad Associazione Hermes (contatti copiati da valutazionecomparativa.it), per 1 anno a 5,99 €. **Scade il 14/12/2027**: va rinnovato (`python3 ~/domains.py renew accessociviconline.it 1 --yes`, dopo l'ok di Fabio).
- **DNS (TopDNS):** quattro record A e quattro AAAA verso GitHub Pages, `www` in CNAME verso `hermescenter.github.io`.
- **Sito:** GitHub Pages da `main:/docs`, con `docs/CNAME` e in `_config.yml` `url: https://accessociviconline.it` e `baseurl: ""`. Il vecchio indirizzo `hermescenter.github.io/accessociviconline` rimanda al nuovo.
- **Il prossimo cambio d'indirizzo** (per esempio l'istanza di produzione su un sottodominio) va aggiornato in questi punti:
  - impostazioni GitHub: homepage e descrizione (`gh repo edit`), anteprima social con `/home/ubuntu/bin/gh-social-preview hermescenter/accessociviconline docs/brand/png/anteprima-github.png`, da rigenerare prima con `docs/brand/genera.sh`;
  - immagini: `docs/assets/og.svg` e le anteprime del kit;
  - codice: `SITO` in `src/aco/pratiche/pdf.py` (citato nelle richieste v6 e v7), `URL_SITO` in `tools/controlla_docs.py`, `strumenti/sintesi_telegram.py`, demo;
  - testi: `docs/llms.txt`, `docs/robots.txt`, la descrizione del bot Telegram.

  Elenco completo: `git grep -l accessociviconline.it`.

## Piattaforma pubblica dimostrativa (14/12/2026, 09 DEP-R08)

https://piattaforma.accessociviconline.it è l'istanza demo in modalità server, con le istruzioni in `deploy/piattaforma/LEGGIMI.md`.
- **Accesso:** credenziali demo pubbliche; «Iscriviti» disattivato; password dell'amministratore in `~/.config/aco-piattaforma/admin.txt`.
- **Cosa gira:** servizio `aco-piattaforma` su 127.0.0.1:8770, senza consumer huey; MCP spento; blocco Caddy con backup `Caddyfile.bak-20261214-accessociviconline`.
- **Ripristino:** ogni notte alle 04:40 dalla copia pulita (cron di ubuntu).
- **Indicizzazione (#30):** anteprime social con immagini generate, JSON-LD, `robots.txt`, `sitemap.xml`, `llms.txt`; essendo una demo, i motori vedono solo la pagina d'accesso (DEMO-R14). Codici di verifica dei motori: `[verifiche_motori]` nel `config.toml`, ancora vuoti.
- **Apertura delle iscrizioni:** servirà un'istanza reale su questa URL, dopo #9 e #1, e la demo andrà su un altro sottodominio.

## Prossimi passi possibili (operations)
- Istanza ACO sul server per le campagne (utente dedicato, Caddy, dominio: forse sotto hermescenter.org, da decidere) — prepararla senza esporla finché Fabio non decide.
- Collaudo con le caselle reali appena arrivano: taratura, ricevute, lettura IMAP; raccogliere i testi degli errori (#6).
- Campagna permanente (spec 19) solo dopo la decisione D-28.
