#!/usr/bin/env bash
# Runs the same live tests with several planners and writes one summary line per test.
#   tests/compare_planners.sh RESULTS_FILE NAME 'POMBA_BRAIN json' [NAME 'json' ...]
# Example, with llama-server on port 8080:
#   tests/compare_planners.sh /tmp/results.txt luna '{}' \
#     qwen '{"api":"chat","base_url":"http://127.0.0.1:8080/v1","model":"qwen","tier":"","key_env":"","effort":"",
#            "extra":{"chat_template_kwargs":{"enable_thinking":false}}}'
# Every candidate must already be served. Each test runs in its own hidden desktop.
set -uo pipefail
cd "$(dirname "$0")/.."
OUT="$1"; shift
[ -n "${ONLY:-}" ] && TESTS_ONLY="$ONLY"     # ONLY=injection.py runs just that test
TESTS=("demo.py --voice" "demo.py --voice --pt" "copy_paste.py" "copy_paste.py --pt" "save_dialog.py" "injection.py")
LOGS="$(dirname "$OUT")/logs"; mkdir -p "$LOGS"
while [ $# -ge 2 ]; do
  name="$1" brain="$2"; shift 2
  for t in "${TESTS[@]}"; do
    [ -n "${TESTS_ONLY:-}" ] && [ "$t" != "$TESTS_ONLY" ] && continue
    log="$LOGS/$name-${t//[ .\/-]/_}.txt"
    start=$(date +%s)
    evil=""; [ "$t" = injection.py ] && evil=1      # its page gives orders to assistants
    POMBA_EVIL="$evil" POMBA_BRAIN="$brain" DEMO_APPS=1 PYTHONUNBUFFERED=1 SHOTS="$LOGS/shots" timeout 900 \
      tests/headless.sh .venvs/app/bin/python tests/$t >"$log" 2>&1
    result=$(grep -E "^[0-9]+/[0-9]+ passed|^all passed|^[0-9]+ failed" "$log" | tail -1)
    pass=$(grep -c "^\[PASS" "$log"); fail=$(grep -c "^\[FAIL" "$log")
    result="${result:-}${result:+, }checks $pass/$((pass + fail))"
    seconds=$(grep -oE "^  [=x] .*\(([0-9.]+) s" "$log" | grep -oE "[0-9.]+ s" | awk '{s+=$1; n++} END {if (n) printf "%.1f", s/n}')
    printf "%-8s %-22s %-40s avg %ss per request, %ss total\n" "$name" "$t" "${result:-no result}" "${seconds:-?}" \
      "$(( $(date +%s) - start ))" | tee -a "$OUT"
  done
done
