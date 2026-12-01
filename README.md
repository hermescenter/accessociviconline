# Accesso Civico Online

Piattaforma libera per gestire **richieste di accesso civico generalizzato** (FOIA italiano, art. 5 c. 2 d.lgs. 33/2013) via **PEC**, dalla singola richiesta alle **campagne** su migliaia di enti, con tracciamento dei termini di legge, solleciti, riesame dell'RPCT, segnalazione ad ANAC, dashboard e open data.

> **Stato: progettazione (v0.1, dicembre 2026).** Questo repository contiene la specifica, l'analisi legale, la roadmap e un prototipo di interfacce con **dati fittizi** per la revisione collaborativa. Non c'è ancora codice di invio e **nessuna richiesta è stata inviata**.

Sito: <https://hermescenter.github.io/accessociviconline/> · Chat Telegram: <https://t.me/+AxGZs3Ul8OYxMWI0>

## Documenti

| documento | contenuto |
|---|---|
| [Specifica funzionale](docs/specifica.md) | attori, oggetti, flussi, stati PEC, workflow legale, API, notifiche, dashboard |
| [Analisi legale](docs/legale/analisi.md) | FOIA massivo: norme, circolari, giurisprudenza, perché le richieste della piattaforma non sono «massive» |
| [Politica di invio](docs/limiti-di-invio.md) | limiti conservativi per ente e per tempo, pubblici e non modificabili al rialzo dalle campagne pubbliche |
| [Modello di richiesta](docs/legale/modello-richiesta.md) | testo del PDF unico, basato sul modulo che RPCT e URP conoscono già |
| [Roadmap](docs/roadmap.md) | fasi, criteri di uscita |
| [Prototipo interfacce](docs/mockup/index.html) | schermate con dati fittizi |
| [Decisioni](DECISIONI.md) | decisioni prese e aperte |
| [Kit di identità](docs/brand/index.md) | logo, avatar Telegram, copertine social, colori, testi per canale e bot |

## Principi

1. **Solo PEC**, con ricevute di accettazione e consegna conservate e verificate.
2. **Rispetto dell'ente**: una richiesta piccola, chiara e motivata per ente; limiti di frequenza pubblici; dialogo cooperativo se l'ente chiede di ridefinire.
3. **Trasparenza delle campagne pubbliche**: richieste, risposte, stati e documenti consultabili e scaricabili; log pubblico; bot Telegram pubblico.
4. **Proposta di pubblicazione**: ogni richiesta invita l'ente a pubblicare il documento sul proprio sito e a indicarne il link.
5. **Riuso**: componenti indipendenti, API pubbliche e private, dati aperti, licenza libera.

## Origine

Nasce dalle esigenze del progetto [analisi-spesa-ict](https://github.com/mxmap-it/analisi-spesa-ict) (spesa ICT della PA), che sarà il primo utilizzatore via API, ma vive di vita propria ed è pensato per qualunque campagna di accesso civico.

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
