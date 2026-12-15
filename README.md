<p align="center"><img src="docs/brand/png/logotipo.png" alt="Accesso Civico Online" width="420"></p>

# Accesso Civico Online

Piattaforma libera per gestire **richieste di accesso civico generalizzato** (FOIA italiano, art. 5 c. 2 d.lgs. 33/2013) via **PEC**, dalla singola richiesta alle **campagne** su migliaia di enti, con tracciamento dei termini di legge, solleciti, riesame dell'RPCT, segnalazione ad ANAC, dashboard e open data.

> **Stato (2/12/2026): prima release (MVP, passi M1-M6) implementata e provata senza invii reali; nessuna richiesta è stata inviata.** Il codice (`src/aco`, comando `aco`) copre pratiche singole, campagne private, API REST, MCP, interfaccia web, categorie di richiesta e ambito soggettivo; 413 test, CI su Linux, macOS e Windows. Prima della prima PEC mancano il collaudo con caselle PEC reali ([#9](https://github.com/hermescenter/accessociviconline/issues/9)), la revisione legale del modello di richiesta 0.3 ([#1](https://github.com/hermescenter/accessociviconline/issues/1)) e l'approvazione della prima campagna ([#10](https://github.com/hermescenter/accessociviconline/issues/10)). Stato di ogni passo nella [specifica tecnica § 5.0](docs/spec/index.md#50-stato-reale).

Sito: <https://accessociviconline.it/> · Chat Telegram: <https://t.me/+AxGZs3Ul8OYxMWI0>

**Con il tuo agente AI:** dagli uno dei prompt di [AGENT-QUICKSTART.md](AGENT-QUICKSTART.md), per provarla o per contribuire.

**Provarla senza PEC reali:** `aco demo crea && aco serve --dati ~/.local/share/accessociviconline-demo`, poi <http://127.0.0.1:8766/> con `demo@demo.invalid` / `demo-accesso-civico`: qualche mese di campagne e pratiche con enti e CIG reali, risposte inventate e marcate DEMO ([pagina Demo](docs/demo.md)).

## Documenti

| documento | contenuto |
|---|---|
| [Specifica funzionale](docs/specifica.md) | attori, oggetti, flussi, stati PEC, workflow legale, API, notifiche, dashboard |
| [Specifica tecnica](docs/spec/index.md) | sezioni 01-20 (schema, PEC, termini, campagne, LLM, API, MCP, firma, oscuramento, test, categorie di richiesta, ambito soggettivo, campagna permanente, analisi delle risposte), stato reale di M1-M6, decisioni aperte |
| [Analisi delle risposte](docs/analisi-risposte.md) | testo di tutti i documenti, interpretazione solo via LLM, schema di estrazione per campagna (domande, campi, metadati) e KPI |
| [Perché da zero](docs/perche-da-zero.md) | perché non un fork di froide o Alaveteli |
| [Analisi legale](docs/legale/analisi.md) | FOIA massivo: norme, circolari, giurisprudenza, perché le richieste della piattaforma non sono «massive» |
| [Politica di invio](docs/limiti-di-invio.md) | 1 richiesta ogni N giorni per ente (predefinito 7), al massimo 5 tipi di documento per fino a 10 CIG dello stesso ente, nessun limite per dominio PEC; pubblici e non modificabili al rialzo dalle campagne pubbliche |
| [Modello di richiesta](docs/legale/modello-richiesta.md) | versione 0.3, in revisione legale: testo base, blocchi di categoria, ripiego per i motivi ostativi, blocco «Ambito di applicazione» |
| [API REST e MCP](docs/api.md) · [Campagna via API](docs/campagna-via-api.md) | esempi per i programmi che creano campagne e leggono gli esiti |
| [Modelli decisionali](docs/analisi/modelli-decisionali-email.md) | Laya, Jev, Nev per classificare le PEC di risposta (#8) |
| [Limiti dei gestori PEC](docs/analisi/limiti-gestori-pec.md) | Quanti invii al minuto e al giorno per gestore e piano, divieti di uso automatizzato, casella proposta per le campagne (#6) |
| [Roadmap](docs/roadmap.md) | fasi, criteri di uscita, stato reale |
| [Prototipo interfacce](docs/mockup/index.html) | schermate con dati fittizi |
| [Decisioni](DECISIONI.md) | decisioni prese e aperte |
| [SNAPSHOTS.md](SNAPSHOTS.md) | istantanea pubblica settimanale dei dati (solo campagne pubbliche) con i comandi per replicarla |
| [AGENT-QUICKSTART.md](AGENT-QUICKSTART.md) · [CONTRIBUTING.md](CONTRIBUTING.md) | un prompt da dare al proprio agente AI per provare ACO da zero o contribuire ([pagina Contribuire](docs/contribuire.md)) |
| [AGENTS.md](AGENTS.md) | regole per chi lavora sul repository (persone e agenti AI): specifica e sito sempre allineati, contributori esterni (§ 7) |
| [Kit di identità](docs/brand/index.md) | logo, avatar Telegram, copertine social, colori, testi per canale e bot |

## Principi

1. **Solo PEC**, con ricevute di accettazione e consegna conservate e verificate.
2. **Rispetto dell'ente**: una richiesta piccola, chiara e motivata per ente; limiti di frequenza pubblici; dialogo cooperativo se l'ente chiede di ridefinire.
3. **Trasparenza delle campagne pubbliche**: richieste, risposte, stati e documenti consultabili e scaricabili; log pubblico; bot Telegram pubblico.
4. **Il link basta**: se un documento è già pubblicato, l'ente può indicarne il link; l'invito a pubblicare i documenti concessi è un seguito della pratica (10 § 5; se rimetterlo nella richiesta è la decisione aperta D-25).
5. **Riuso**: componenti indipendenti, API pubbliche e private, dati aperti, licenza libera.

## Origine

Nasce dalle esigenze del progetto [analisi-spesa-ict](https://github.com/mxmap-it/analisi-spesa-ict) (spesa ICT della PA), che sarà il primo utilizzatore via API ([campagne di accesso civico ICT](https://analisi-spesa-ict.mxmap.it/progetto/campagne-accesso-civico-ict/), [società con obbligazioni quotate](https://analisi-spesa-ict.mxmap.it/progetto/societa-quotate-obbligazioni/)), ma vive di vita propria ed è pensato per qualunque campagna di accesso civico.

## Licenza

Codice: **AGPL-3.0** ([LICENSE](LICENSE)). Documentazione e dati: CC BY 4.0.

## Sviluppo

Python 3.12. Dalla radice del repository:

```sh
python3.12 -m venv .venv
.venv/bin/pip install -e ".[test]"
.venv/bin/aco --help
.venv/bin/pytest
```

La cartella dati è `$ACO_DATI` oppure `~/.local/share/accessociviconline`. I file temporanei vanno in `.lavoro/` (mai `/tmp`). I test usano `.lavoro/test-dati`.

Prima di ogni push: `python tools/controlla_docs.py` (link del sito, versioni e registri delle spec, llms.txt, indice della specifica; lo esegue anche la CI). Le regole sono in [AGENTS.md](AGENTS.md).

Gli avanzamenti del progetto entrano anche nel [registro attività dell'Osservatorio](https://osservatorio.mxmap.it/registro/) e nel canale [@osservatoriops](https://t.me/osservatoriops) (contesto «Accesso Civico Online», [#28](https://github.com/hermescenter/accessociviconline/issues/28)).

Aggiornamenti nel gruppo Telegram: il bot pubblica una sintesi AI dello sviluppo (commit e issue) tre volte al giorno, con `strumenti/sintesi_telegram.py`.
