#!/usr/bin/env bash
# Renderiza las escenas 3D y las codifica para la web (public/media/<escena>.webm, .mp4 y .webp).
# Uso (desde web/):  bash blender/render.sh [escena ...]     (sin argumentos: todas)
# Variables: BLENDER (ruta del ejecutable), FRAMES (carpeta temporal para los cuadros).
set -euo pipefail
cd "$(dirname "$0")/.."
BLENDER="${BLENDER:-/c/Program Files/Blender Foundation/Blender 5.3/blender.exe}"
FRAMES="${FRAMES:-$(mktemp -d)}"
OUT=public/media
mkdir -p "$OUT" "$FRAMES"
SCENES=("$@")
[ ${#SCENES[@]} -gt 0 ] || SCENES=(hero ciudadano autoridad plan impacto nino2027 modelo riesgo_alto riesgo_medio riesgo_bajo casos accion simulador lluvias establecimientos analisis eda lepto dengue_casa ira calor alertas comunidad asistente agua_red suministros ajuste cult_arroz cult_mango cult_banano cult_frutales cult_transporte cult_poblacion cult_agroexp desconocido cal_ahora cal_verano cal_otono mar_serie noaa_enfen escala techo mochila salud limpieza preparacion)

for s in "${SCENES[@]}"; do
  rm -f "$FRAMES/$s"_*.png
  "$BLENDER" -b --factory-startup --python-exit-code 1 -P blender/escenas.py -- "$s" "$FRAMES" >"$FRAMES/$s.log" 2>&1 \
    || { tail -30 "$FRAMES/$s.log"; exit 1; }
  case "$s" in
    hero) W=1280; H=800; POSTER=170 ;;
    riesgo_*|casos|accion|eda|lepto|dengue_casa|ira|calor|alertas|comunidad|asistente|agua_red|suministros|ajuste|cult_*|desconocido|cal_*|mar_serie|noaa_enfen|escala|techo|mochila|salud|limpieza) W=600; H=400; POSTER=48 ;;
    *) W=800; H=600; POSTER=60 ;;
  esac
  # Los cuadros salen con fondo transparente: aquí se les pone el cielo (degradado de arriba hacia abajo)
  SKY="gradients=s=${W}x${H}:c0=0xbfdcff:c1=0xf3f9ff:x0=0:y0=0:x1=0:y1=${H}:r=24:speed=0.00001"
  COMP="[0:v][1:v]overlay=shortest=1:format=auto,format=yuv420p"
  ffmpeg -v error -y -f lavfi -i "$SKY" -framerate 24 -i "$FRAMES/${s}_%04d.png" -filter_complex "$COMP" \
    -c:v libvpx-vp9 -b:v 0 -crf 36 -row-mt 1 -an "$OUT/$s.webm"
  ffmpeg -v error -y -f lavfi -i "$SKY" -framerate 24 -i "$FRAMES/${s}_%04d.png" -filter_complex "$COMP" \
    -c:v libx264 -preset slow -crf 27 -movflags +faststart -an "$OUT/$s.mp4"
  ffmpeg -v error -y -f lavfi -i "$SKY" -i "$FRAMES/${s}_$(printf %04d $POSTER).png" -filter_complex "[0:v][1:v]overlay=format=auto" \
    -frames:v 1 -c:v libwebp -quality 82 "$OUT/$s.webp"
  echo "OK $s"
done
du -h "$OUT"/*
