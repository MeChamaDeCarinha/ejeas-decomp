#!/usr/bin/env bash
# Baixa os firmwares oficiais da EJEAS e confere os hashes. O .exe dos pacotes nao e extraido.
set -euo pipefail
R="$(cd "$(dirname "$0")/.." && pwd)"; cd "$R/firmware"
baixar() { # versao, arquivo, id no Google Drive da EJEAS
  if [ ! -f "$2" ]; then
    curl -fsSL --max-time 300 -o "$2.parcial" "https://drive.usercontent.google.com/download?id=$3&export=download&confirm=t"
    mv "$2.parcial" "$2"
  fi
  grep -F "  $2" SHA256SUMS | sha256sum -c -
  mkdir -p "$1"; unzip -qjn "$2" '*_dfu_file.bin' -d "$1"
}
baixar 1.4.0 'V6PRO+_20240409_1.4.0.zip' 1etcnn9lu26SsOPGrhCa_8QNQPdOmw_Gh
baixar 1.7.0 'V6PRO+_20260521_1.7.0.zip' 16mtKfTw61NAUEj9CUuHfo5CNKOcRNQ9q
sha256sum -c SHA256SUMS
