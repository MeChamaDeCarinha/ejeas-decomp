#!/usr/bin/env bash
# Compila o C de decomp/ para o PC. Gera, em build/, um programa e uma biblioteca por versao.
set -euo pipefail
R="$(cd "$(dirname "$0")/.." && pwd)"; P="$R/scripts/pc"; mkdir -p "$R/build"
OP=(-std=gnu11 -O1 -Wall -Wno-unused -fwrapv -fno-strict-aliasing -I "$P")
pids=()
for v in ${@:-1.4.0 1.7.0}; do
  ( gcc "${OP[@]}" -fPIC -c "$R/decomp/v6pro_plus_$v.c" -o "$R/build/$v.o"
    gcc "${OP[@]}" "$R/build/$v.o" "$P/kalimba.c" "$P/main.c" -o "$R/build/v6pro_plus_$v"
    gcc "${OP[@]}" -fPIC -shared "$R/build/$v.o" "$P/kalimba.c" -o "$R/build/v6pro_plus_$v.so"
    "$R/build/v6pro_plus_$v" "$R/particoes/p9_${v//./}.bin" ) & pids+=($!)
done
for p in "${pids[@]}"; do wait "$p"; done
