#!/usr/bin/env bash
# Compila o firmware com as ferramentas Kalimba da Qualcomm e compara com o original. Nao acessa o aparelho.
# Uso: KCC=/caminho/tools/kcc ./scripts/firmware.sh 1.7.0 [--refazer-fonte]
# A primeira vez cria fonte/<versao>/*.asm; depois compila o que estiver la, com as suas mudancas.
set -euo pipefail
R="$(cd "$(dirname "$0")/.." && pwd)"; X="$R/scripts"; v="${1:?diga a versao: 1.4.0 ou 1.7.0}"; F="$R/fonte/$v"
mkdir -p "$F/obj" "$R/build"
if [ ! -f "$F/app.asm" ] || [ "${2:-}" = --refazer-fonte ]; then
  python3 -I "$X/9_fonte.py" elf "$R/particoes" "$v" "$F"
  "$X/kcc/k.sh" "$F" 'cd obj; k kobjdump -d -z -w --stop-address=0x68 partida_orig.elf > partida.lst & k kobjdump -d -z -w --start-address=0x8c app_orig.elf > app.lst & wait' 2>/dev/null
  python3 -I "$X/9_fonte.py" fonte "$R/particoes" "$v" "$F"
fi
roteiro() { cat > "$F/obj/$1.link" <<L
chip QCC512x_apps;
region PM_P0 0x00000000 0x000fffff CODE;
region DM_P0 $2 0x780fffff DATA;
segment pm_partida 1 PM_P0;
segment pm_app 2 PM_P0;
segment dmconst 1 DM_P0;
L
}
# os dados ficam logo depois do codigo, entao a primeira ligacao so mede o codigo
roteiro mede 0x78080000; rm -f "$F"/obj/{app,dados,partida}.o "$F"/obj/{mede,firmware}.elf
"$X/kcc/k.sh" "$F" 'k kas -kQCC512x_apps -minim -o obj/app.o app.asm & a=$!; k kas -kQCC512x_apps -o obj/partida.o partida.asm; k kas -kQCC512x_apps -o obj/dados.o dados.asm; wait $a
  cd obj; k klink --relax -T mede.link -o mede.elf partida.o app.o dados.o; k kobjdump -t mede.elf > mede.sym' 2>"$F/obj/erros.txt" || { grep -v '^wine' "$F/obj/erros.txt"; exit 1; }
fim=$(tr -d '\r' < "$F/obj/mede.sym" | awk '$NF=="$PM_P0.__Limit"{print substr($1,3)}')
[ ${#fim} = 6 ] || { echo "nao achei o fim do codigo na primeira ligacao" >&2; exit 1; }
roteiro firmware "0x78$fim"
"$X/kcc/k.sh" "$F/obj" 'k klink --relax -T firmware.link -o firmware.elf partida.o app.o dados.o; k kobjdump -t firmware.elf > firmware.sym
  for s in "PM_P0|0" "PM_P0|1" "DM_P0|0"; do k kobjcopy -O binary -j "$s" firmware.elf "$(echo "$s" | tr "|" _).bin"; done' 2>"$F/obj/erros.txt" || { grep -v '^wine' "$F/obj/erros.txt"; exit 1; }
cat "$F/obj/PM_P0_0.bin" "$F/obj/PM_P0_1.bin" "$F/obj/DM_P0_0.bin" > "$F/obj/p9.bin"
python3 -I "$X/10_empacotar.py" "$R"/firmware/"$v"/*.bin "$F/obj/p9.bin" "$F/obj/rotulos.txt" "$F/obj/firmware.sym" "$F/obj/longas.txt" "$R/build/V6PRO+_$v.bin"
