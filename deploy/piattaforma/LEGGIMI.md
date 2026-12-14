# Piattaforma dimostrativa: piattaforma.accessociviconline.it

Spec 09 DEP-R08, decisione di Fabio del 14/12/2026. Istanza demo di ACO (16 § 14) pubblicata su internet in modalità `server`. Iscrizioni disattivate; nessun invio, perché gira senza consumer huey e con la guardia DEMO-R09. Ogni notte torna alla copia pulita.

| cosa | dove |
|---|---|
| copia pulita | `/home/ubuntu/.local/share/aco-piattaforma/pulita` (`aco demo crea --scala media`, poi la configurazione pubblica qui sotto) |
| istanza servita | `/home/ubuntu/.local/share/aco-piattaforma/istanza` (copia della pulita) |
| servizio | `aco-piattaforma.service` → `/etc/systemd/system/`, porta 127.0.0.1:8770 |
| web | blocco `Caddyfile` in `/etc/caddy/Caddyfile` |
| DNS | A `piattaforma.accessociviconline.it` → 51.158.36.151 (Internet.bs, `~/domains.py`) |
| ripristino | `ripristina.sh`, cron alle 04:40 |
| MCP | spento sull'istanza pubblica (`mcp_abilitato = false`) |
| password dell'amministratore demo | `~/.config/aco-piattaforma/admin.txt` (600): diversa da quella pubblicata in `docs/demo.md` |

Configurazione pubblica aggiunta al `config.toml` della copia pulita:

```toml
modalita = "server"
allowed_hosts = "piattaforma.accessociviconline.it"
url_pubblico = "https://piattaforma.accessociviconline.it"
proxy_fidati = "127.0.0.1"
mcp_abilitato = false
```

Per ricreare la demo, per esempio dopo un aggiornamento del codice che cambia i dati:

```bash
B=/home/ubuntu/.local/share/aco-piattaforma
.venv/bin/aco demo crea --scala media --dati $B/pulita --sostituisci
# poi la configurazione qui sopra e la password dell'amministratore, infine deploy/piattaforma/ripristina.sh
```

Dopo un aggiornamento del codice basta `sudo systemctl restart aco-piattaforma`: `aco serve` applica da sé le migrazioni.
