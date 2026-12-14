#!/bin/bash
# Ripristino notturno della piattaforma dimostrativa (09 DEP-R08): l'istanza torna uguale alla copia pulita, così
# le modifiche dei visitatori non restano. Mantiene la configurazione pubblica e la password dell'amministratore.
# Cron (ogni notte alle 04:40): 40 4 * * * /home/ubuntu/accessociviconline/deploy/piattaforma/ripristina.sh >> /home/ubuntu/.local/share/aco-piattaforma/ripristino.log 2>&1
set -eu
B=/home/ubuntu/.local/share/aco-piattaforma
[ -f "$B/pulita/DEMO.json" ] || { echo "$(date -u +%FT%TZ) copia pulita assente"; exit 1; }
exec 9>"$B/ripristino.lock"; flock -n 9 || exit 0
sudo -n systemctl stop aco-piattaforma
rsync -a --delete "$B/pulita/" "$B/istanza/"
sudo -n systemctl start aco-piattaforma
echo "$(date -u +%FT%TZ) piattaforma ripristinata dalla copia pulita"
