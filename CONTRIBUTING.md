# Contribuire ad Accesso Civico Online

Grazie! Il modo più rapido è dare al tuo agente AI uno dei prompt di **[AGENT-QUICKSTART.md](AGENT-QUICKSTART.md)**. Le
regole complete, per persone e agenti, sono in **[AGENTS.md](AGENTS.md)**.

## Che cosa puoi fare

| sei… | puoi… |
|---|---|
| sviluppatore o sviluppatrice | prendere un'issue `good first issue` o `help wanted`, migliorare test, installazione su Windows e macOS, accessibilità dell'interfaccia |
| giurista o esperto di accesso civico | rivedere il [modello di richiesta](docs/legale/modello-richiesta.md) e l'[analisi legale](docs/legale/analisi.md) aprendo un'issue con le fonti |
| chi fa campagne di accesso civico | provare la [demo](docs/demo.md), proporre categorie di richiesta (`esempi/categorie/`) e schemi di estrazione |
| chi usa un agente AI | seguire [AGENT-QUICKSTART.md](AGENT-QUICKSTART.md) e dichiarare il modello nella pull request |
| semplicemente curioso | aprire un'issue o scrivere nella [chat Telegram](https://t.me/+AxGZs3Ul8OYxMWI0) |

## Regole in breve

1. **Nessuna PEC reale** e nessun contatto con gli enti: si prova con la demo e con i server finti dei test.
2. **Un'issue per ogni lavoro**, aperta prima di iniziare e citata nei commit (`#n`).
3. **Fork, branch e pull request.** Mai push su `main`, mai merge della propria pull request: approva Fabio Pietrosanti.
4. **Test e documenti verdi:** `python -m pytest` e `python tools/controlla_docs.py` («tutto allineato»).
5. **Specifica e sito allineati nella stessa pull request** (AGENTS.md § 2).
6. **In italiano** documentazione, commit e pull request.
7. **Dichiara** l'agente o il modello usato, che cosa hai verificato e che cosa no.

## Licenza

Codice AGPL-3.0 ([LICENSE](LICENSE)); documentazione e dati CC BY 4.0. Contribuendo accetti di rilasciare il tuo
contributo con le stesse licenze.
