#!/bin/bash
# Rigenera i PNG dai sorgenti SVG (richiede ImageMagick con supporto SVG).
cd "$(dirname "$0")/png"
for s in 16 32 48 64 128 180 192 256 512 1024; do convert -background none -density 1200 ../logo.svg -resize ${s}x${s} logo-$s.png; done
convert logo-16.png logo-32.png logo-48.png favicon.ico
for f in avatar-canale avatar-bot; do convert -density 150 ../$f.svg -resize 640x640 $f-640.png; convert $f-640.png -resize 512x512 $f-512.png; done
convert avatar-canale-640.png -resize 1080x1080 profilo-1080.png; convert avatar-canale-640.png -resize 400x400 profilo-400.png
for f in logotipo logotipo-negativo logo-negativo; do convert -background none -density 300 ../$f.svg $f.png; done
convert -background none -density 1200 ../simbolo-blu.svg -resize 400x simbolo-blu.png
for f in copertina-x-mastodon copertina-linkedin copertina-facebook copertina-youtube anteprima-github telegram-bot-descrizione anteprima-social; do convert -density 96 ../$f.svg $f.png; done
