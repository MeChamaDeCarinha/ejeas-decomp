#!/usr/bin/env bash
# Roda comandos com as ferramentas Kalimba num conteiner sem rede: k.sh <pasta de trabalho> '<comandos>'.
# Nos comandos, "k kas ..." chama kas.exe. KCC = pasta tools/kcc do ADK QCC512x 6.4, que cada um precisa ter com licenca.
set -euo pipefail
: "${KCC:?defina KCC com o caminho da pasta tools/kcc do ADK}"
[ -f "$KCC/bin/klink.exe" ] || { echo "nao achei $KCC/bin/klink.exe" >&2; exit 1; }
docker image inspect kcc-wine >/dev/null 2>&1 || docker build -q -t kcc-wine "$(dirname "$0")" >/dev/null
exec docker run --rm --network none -u "$(id -u):$(id -g)" -v "$(cd "$KCC" && pwd)":/kcc:ro -v "$(cd "$1" && pwd)":/w -w /w kcc-wine \
  bash -c 'set -e; mkdir -p $HOME; wineboot >/dev/null 2>&1; k(){ p=$1; shift; wine /kcc/bin/$p.exe "$@"; }; '"$2"
