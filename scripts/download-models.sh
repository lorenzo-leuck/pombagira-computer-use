#!/usr/bin/env bash
# Downloads the local AI models for pombagira-computer-use.
#
#   scripts/download-models.sh            both models (about 7.0 GB)
#   scripts/download-models.sh dexter     mouse control only (about 4.5 GB)
#   scripts/download-models.sh speech     streaming speech only (about 2.6 GB)
#   scripts/download-models.sh --status   bytes on disk and in total, per model (quick)
#   scripts/download-models.sh --check    verify what is on disk, download nothing
#
# Files go to models/ in the data folder (scripts/data-dir.sh), or to $MODELS_DIR, in the standard Hugging Face cache
# layout. To use them, start programs with:
#   HF_HOME=<that folder> HF_HUB_OFFLINE=1
#
# Safe to run again: finished files are
# skipped and interrupted ones resume. Every file is pinned to an exact version
# and checked by SHA-256. Needs only curl and coreutils. No account or API key.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
. "$ROOT/scripts/data-dir.sh"
MODELS_DIR="${MODELS_DIR:-$DATA/models}"

# Columns: sha256, bytes, path
DEXTER_REPO=SteelmanLabs/Dexter-1-0.8B   # Apache-2.0
DEXTER_REV=145b45ae6225c1623f0da38c93705b7cb0a6a4c6
DEXTER_FILES='
cfc7749b96f63bd31c3c42b5c471bf756814053e847c10f3eb003417bc523d30 11358 LICENSE
d65529970d0a7507dd0a8b8768c2c5263d79ebe4ea1f759baedf93189113d765 3593 README.md
8adea425017f5883b9a8ea1471edf623332891faf003e018a4356bdaed88d53f 26 config.json
a8abcd35b70e40b2e25e99161fe21b9371439e6bf3884f3da1583630d0384d09 308 model_settings.json
95caed4e8ce6f4f0ffd008975ebe009c558ef317a85d4a817bb670e5d35fa63e 883 pretrained_model/config.json
55ba0e092d13f1369c4c2966d5d9c35be05011b38d0451a3bd19b5839fa13639 4433456944 pretrained_model/model.safetensors
3f72decee9d0bb0ae2d22153de5542b74efdc28b8c1eadd04c51876bf231101c 368 pretrained_model/policy_preprocessor_step_5_normalizer_processor.safetensors
273d8e0e683b885071fb17e08d71e5f2a5ddfb5309756181681de4f5a1822d80 7755 processor/chat_template.jinja
84670ee6ab7185bc4b4fe7a65a9d4fc86ea7196ec994b26fc6102b19887cca93 2584 processor/config.json
a9d356d7bdf1ef4949e3e748e95b8e10ad9d4e2e838eddc38a0a7b6b94d1db8d 3353259 processor/merges.txt
27225450ac9c6529872ee1924fcb0962ff5634834f817040f444118116f4e516 390 processor/preprocessor_config.json
5f9e4d4901a92b997e463c1f46055088b6cca5ca61a6522d1b9f64c4bb81cb42 12807982 processor/tokenizer.json
49e2b6e395f959f077f1e992b338919c0d4a9732fc6e613995e06557f843500c 16709 processor/tokenizer_config.json
7768af27c1fafa9cc9011c1dc20067e03f8915e03b63504550e11d5066986d13 385 processor/video_preprocessor_config.json
ce99b4cb2983d118806ce0a8b777a35b093e2000a503ebde25853284c9dfa003 6722759 processor/vocab.json
'

SPEECH_REPO=nvidia/nemotron-3.5-asr-streaming-0.6b   # OpenMDW-1.1
SPEECH_REV=ea30d66debe3740a08b573244286791d423d6b3e
SPEECH_FILES='
a3344caadf796c084c6b90a9fa5978068fd45e3a019790bebe50489bb3c0f7b7 54239 README.md
62d186fd91f518e00e7867500f1f5819225e8ee95ea3e21b546514bf2048e845 1376 config.json
993e5d4cb74a6fe9d6e7084a76b3313c1446740679be4676570c23b664fdc07e 193 generation_config.json
9eebdd6590289cb3030f310858f3df93256600a800a3e8200c5993d5f967e174 2552062944 model.safetensors
ec47870f1091ea4f25539208387b45b902c92d0e3f997a30061ef88f73437ab0 2519 processor_config.json
3f3d481deb073b64c2082e8c7860d487a3a62774bf4e9e4faac83007e181f246 752051 tokenizer.json
5c641c5b3f50702a60082690d27c1ce7fcb5a92c4a624793bcae0f21eda3d6e0 881 tokenizer_config.json
'

snapshot_dir() { echo "$MODELS_DIR/hub/models--${1//\//--}/snapshots/$2"; }
die() { echo "Error: $*" >&2; exit 1; }
hash_ok() { [ "$(sha256sum "$1" | cut -d' ' -f1)" = "$2" ]; }

# Bytes still missing for one model.
missing_bytes() {
  local dir=$1 files=$2 total=0 sha size path have
  while read -r sha size path; do
    [ -n "$sha" ] || continue
    [ -f "$dir/$path" ] && continue
    have=$(stat -c %s "$dir/$path.part" 2>/dev/null || echo 0)
    [ "$have" -lt "$size" ] || have=$((size - 1))      # all here but not checked yet: not installed
    total=$((total + size - have))
  done <<<"$files"
  echo "$total"
}

get_model() {
  local name=$1 repo=$2 rev=$3 files=$4 dir sha size path out bad=0
  dir="$(snapshot_dir "$repo" "$rev")"
  echo "== $name ($repo)"
  while read -r sha size path; do
    [ -n "$sha" ] || continue
    out="$dir/$path"
    if [ -f "$out" ]; then
      if hash_ok "$out" "$sha"; then echo "   ok       $path"; continue; fi
      echo "   DAMAGED  $path"
      if [ "$CHECK" = 1 ]; then bad=1; continue; fi
      mv "$out" "$out.damaged"
    elif [ "$CHECK" = 1 ]; then
      echo "   missing  $path"; bad=1; continue
    fi
    mkdir -p "$(dirname "$out")"
    if [ "$(stat -c %s "$out.part" 2>/dev/null || echo 0)" -lt "$size" ]; then
      echo "   getting  $path ($(numfmt --to=si "$size"))"
      curl -fL --progress-bar --retry 5 --retry-delay 3 --connect-timeout 20 \
        -C - -o "$out.part" "https://huggingface.co/$repo/resolve/$rev/$path" \
        || die "download of $path stopped. Run the script again to resume."
    fi
    if ! hash_ok "$out.part" "$sha"; then
      rm -f "$out.part"
      die "$path failed its checksum and was removed. Run the script again."
    fi
    mv "$out.part" "$out"
  done <<<"$files"
  if [ "$CHECK" = 0 ]; then
    # Tells Hugging Face libraries which version "main" is when offline.
    mkdir -p "$dir/../../refs"
    printf %s "$rev" >"$dir/../../refs/main"
  fi
  return "$bad"
}

status_line() {
  local name=$1 dir=$2 files=$3 total=0 sha size path
  while read -r sha size path; do [ -z "$sha" ] || total=$((total + size)); done <<<"$files"
  echo "$name $((total - $(missing_bytes "$dir" "$files"))) $total"
}

CHECK=0 want=()
for arg in "$@"; do
  case "$arg" in
    --check) CHECK=1 ;;
    --status)
      status_line dexter "$(snapshot_dir "$DEXTER_REPO" "$DEXTER_REV")" "$DEXTER_FILES"
      status_line speech "$(snapshot_dir "$SPEECH_REPO" "$SPEECH_REV")" "$SPEECH_FILES"
      exit 0 ;;
    dexter|speech) want+=("$arg") ;;
    all) want+=(dexter speech) ;;
    -h|--help) sed -n '2,16s/^# \{0,1\}//p' "$0"; exit 0 ;;
    *) die "unknown option '$arg' (try --help)" ;;
  esac
done
[ ${#want[@]} -gt 0 ] || want=(dexter speech)
command -v curl >/dev/null || die "curl is not installed"

if [ "$CHECK" = 0 ]; then
  mkdir -p "$MODELS_DIR"
  need=0
  for m in "${want[@]}"; do
    case "$m" in
      dexter) need=$((need + $(missing_bytes "$(snapshot_dir "$DEXTER_REPO" "$DEXTER_REV")" "$DEXTER_FILES"))) ;;
      speech) need=$((need + $(missing_bytes "$(snapshot_dir "$SPEECH_REPO" "$SPEECH_REV")" "$SPEECH_FILES"))) ;;
    esac
  done
  free=$(df --output=avail -B1 "$MODELS_DIR" | tail -1)
  echo "Folder: $MODELS_DIR"
  echo "To download: $(numfmt --to=si "$need"). Free space: $(numfmt --to=si "$free")."
  [ "$free" -gt $((need + 1000000000)) ] || die "not enough free disk space"
fi

status=0
for m in "${want[@]}"; do
  case "$m" in
    dexter) get_model dexter "$DEXTER_REPO" "$DEXTER_REV" "$DEXTER_FILES" || status=1 ;;
    speech) get_model speech "$SPEECH_REPO" "$SPEECH_REV" "$SPEECH_FILES" || status=1 ;;
  esac
done
[ "$status" = 0 ] && echo "All files present and verified." || echo "Some files are missing or damaged."
exit "$status"
