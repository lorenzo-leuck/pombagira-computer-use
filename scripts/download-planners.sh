#!/usr/bin/env bash
# Downloads local planner candidates into Ollama, to compare them with the cloud planner.
# Ollama keeps them in its own folder (/usr/share/ollama/.ollama/models when it runs as a service).
#   scripts/download-planners.sh           the three candidates, about 17 GB
#   scripts/download-planners.sh qwen      only one of them: qwen, fara or owl
#   scripts/download-planners.sh --remove  deletes them again
set -euo pipefail

declare -A MODELS=(
  [qwen]="hf.co/unsloth/Qwen3.5-9B-GGUF:Q4_K_M"                       # general model, the base of Fara
  [fara]="hf.co/bartowski/Fara1.5-9B-GGUF:Q4_K_M"                     # Microsoft, trained on web pages
  [owl]="hf.co/mradermacher/GUI-Owl-1.5-8B-Instruct-GGUF:Q4_K_M"      # Alibaba, trained on desktops
)
ORDER=(qwen fara owl)

command -v ollama >/dev/null || { echo "Ollama is not installed: https://ollama.com/download/linux"; exit 1; }
ollama list >/dev/null 2>&1 || { echo "Ollama is not running. Start it with: sudo systemctl start ollama"; exit 1; }

if [ "${1:-}" = --remove ]; then
  for name in "${ORDER[@]}"; do ollama rm "${MODELS[$name]}" 2>/dev/null || true; done
  exit 0
fi

wanted=("${ORDER[@]}")
if [ $# -gt 0 ]; then
  [ -n "${MODELS[$1]:-}" ] || { echo "Unknown model: $1. Use qwen, fara or owl."; exit 1; }
  wanted=("$1")
fi

for name in "${wanted[@]}"; do
  model="${MODELS[$name]}"
  echo "== $name: $model"
  ollama pull "$model"     # resumes if it stops halfway: just run the script again
  if ollama show "$model" | grep -qi vision; then
    echo "   ready, and it can see pictures"
  else
    echo "   ready, but WITHOUT pictures: 'look' and 'copy' will not work with it"
  fi
done
echo
echo "Done. To see them: ollama list"
