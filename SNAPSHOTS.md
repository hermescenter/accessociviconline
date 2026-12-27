# Snapshot settimanali dei dati

Ogni domenica il progetto pubblica uno snapshot **completo** dei suoi dati, prove comprese: chiunque può scaricarlo e
rifare tutto sul proprio server (decisione di Fabio, 13/12/2026). Contiene solo la proiezione pubblica dell'istanza (decisione di Fabio, 14/12/2026, #24): le campagne pubbliche con pratiche senza dati del richiedente, eventi pubblici e copie oscurate dei documenti pubblicati, prodotte da `aco istantanea esporta` con un controllo bloccante, più il repository completo come bundle git. Mai la cartella dati: niente campagne private, documenti d'identità, firme, credenziali PEC, token o risposte non oscurate.
Lo snapshot si fa con `tools/release/snapshot.py`, la configurazione è `pipeline/snapshot.json`.
`pubblicazione/dati/` è l'istantanea pubblica (formato `aco.istantanea-pubblica/1`, spec 08 DL-R06..R09: `LEGGIMI.md` e `manifest.json` dentro), `pubblicazione/git/` il repository completo come bundle git.

## Replica dell'ultima settimana

```
curl -fsSLO https://visibilita.51-158-36-151.sslip.io/snapshots/accessociviconline/replica.sh
bash replica.sh https://visibilita.51-158-36-151.sslip.io/snapshots/accessociviconline 2026-W52 ./accessociviconline
```

Lo script scarica il manifest e i pacchetti, verifica lo sha256 di ognuno ed estrae i file al loro posto; si può
interrompere e riprendere. Servono curl, sha256sum, zstd, tar e python3.

## Settimane disponibili

| settimana | creato | dimensione | pacchetti | commit del codice | file |
|---|---|---:|---:|---|---|
| 2026-W52 | 2026-12-27 | 0.02 GB | 2 | `00371f55eb` | [manifest](https://visibilita.51-158-36-151.sslip.io/snapshots/accessociviconline/2026-W52/manifest.json) · [replica](https://visibilita.51-158-36-151.sslip.io/snapshots/accessociviconline/2026-W52/REPLICA.md) |
| 2026-W51 | 2026-12-20 | 0.02 GB | 2 | `d3f17eb93a` | [manifest](https://visibilita.51-158-36-151.sslip.io/snapshots/accessociviconline/2026-W51/manifest.json) · [replica](https://visibilita.51-158-36-151.sslip.io/snapshots/accessociviconline/2026-W51/REPLICA.md) |

Si tengono le ultime settimane; i pacchetti che non cambiano sono condivisi, quindi una settimana nuova occupa solo
quello che è cambiato.
