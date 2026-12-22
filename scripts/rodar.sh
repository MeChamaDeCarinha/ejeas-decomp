#!/usr/bin/env bash
# Refaz particoes/, extraidos/, mapas/, decomp/ e build/ a partir de firmware/, e confere o resultado.
# So le arquivos, nao acessa o aparelho. Precisa de python3 e gcc.
set -euo pipefail
R="$(cd "$(dirname "$0")/.." && pwd)"; X="$R/scripts"
mkdir -p "$R/particoes" "$R/extraidos" "$R/mapas" "$R/decomp"
python3 -I "$X/1_extrair_particoes.py" "$R"/firmware/1.7.0/*.bin "$R"/firmware/1.4.0/*.bin "$R/particoes" > "$R/extraidos/diferencas_de_texto.txt"
pids=()
for v in 1.4.0 1.7.0; do
  n="${v//./}"
  ( python3 -I "$X/4_extrair_arquivos.py" "$R/particoes/p7_$n.bin" "$R/extraidos/$v"
    python3 -I "$X/2_mapear.py" "$R/particoes" "$R/mapas" "$n" "$v"
    python3 -I "$X/3_anotar.py" "$R/mapas" "$v"
    python3 -I "$X/6_decompilar.py" "$R/particoes" "$v" "$R/decomp/v6pro_plus_$v.c" ) & pids+=($!)
  ( python3 -I "$X/5_conferir.py" "$R/particoes" "$v" ) & pids+=($!)
done
for p in "${pids[@]}"; do wait "$p"; done
"$X/compilar.sh"
python3 -I "$X/8_provar.py" "$R/particoes" "$R/build"
for v in 1.4.0 1.7.0; do python3 -I "$X/7_verificar.py" "$R/particoes" "$v"; done
