#!/usr/bin/env bash
# Run the Audiveris CLI in batch mode and export MusicXML (.mxl) from a PDF / scan image.
#
#   AUDIVERIS_BIN=/path/to/audiveris scripts/omr_audiveris.sh <input.pdf|png|jpg> --out <dir> [--timeout SEC]
#
# AUDIVERIS_BIN: Audiveris 5.11+ launcher (an executable, or a bash launcher script that sets the jar
# classpath and TESSDATA_PREFIX). When unset, `audiveris` from PATH is used. Audiveris is a separate
# program (AGPL-3.0); the skill only runs it as an external process and never links or modifies it.
# Prints the produced .mxl path on stdout. Exit codes: 2 usage/input, 3 no launcher, 4 timeout, 1 no export.
set -u
usage() { echo "Usage: $0 <input.pdf|.png|.jpg> --out <dir> [--timeout SEC]" >&2; exit 2; }
input=""; out=""; timeout_s="${AUDIVERIS_TIMEOUT:-900}"
while [ $# -gt 0 ]; do
  case "$1" in
    --out) [ $# -ge 2 ] || usage; out="$2"; shift 2 ;;
    --timeout) [ $# -ge 2 ] || usage; timeout_s="$2"; shift 2 ;;
    -h|--help) usage ;;
    -*) echo "Unknown option: $1" >&2; usage ;;
    *) [ -z "$input" ] || usage; input="$1"; shift ;;
  esac
done
[ -n "$input" ] && [ -n "$out" ] || usage
[ -f "$input" ] || { echo "ERROR: input not found: $input" >&2; exit 2; }
mkdir -p "$out"
if [ -n "${AUDIVERIS_BIN:-}" ]; then
  [ -f "$AUDIVERIS_BIN" ] || { echo "ERROR: AUDIVERIS_BIN='$AUDIVERIS_BIN' not found" >&2; exit 3; }
  if [ -x "$AUDIVERIS_BIN" ]; then runner=("$AUDIVERIS_BIN"); else runner=(bash "$AUDIVERIS_BIN"); fi
elif command -v audiveris >/dev/null 2>&1; then
  runner=("$(command -v audiveris)")
else
  echo "ERROR: no Audiveris launcher. Install Audiveris 5.11+ (Java + its tessdata), or set AUDIVERIS_BIN to a launcher script." >&2
  exit 3
fi
log="$out/audiveris.log"
stamp="$out/.omr-start"
: > "$stamp"
if command -v timeout >/dev/null 2>&1; then
  timeout "$timeout_s" "${runner[@]}" -batch -export -force -output "$out" "$input" > "$log" 2>&1
else
  "${runner[@]}" -batch -export -force -output "$out" "$input" > "$log" 2>&1
fi
rc=$?
rm -f "$stamp"
if [ "$rc" -eq 124 ] || [ "$rc" -eq 137 ]; then
  echo "ERROR: Audiveris timed out after ${timeout_s}s (log: $log)" >&2; exit 4
fi
mxl="$(find "$out" -name '*.mxl' -newer "$log" 2>/dev/null | sort | head -1)"
if [ -z "$mxl" ]; then
  base="$(basename "$input")"; base="${base%.*}"
  mxl="$(find "$out" -name "$base*.mxl" 2>/dev/null | sort | head -1)"
fi
if [ -z "$mxl" ]; then
  echo "ERROR: Audiveris produced no .mxl (exit $rc); see $log" >&2; exit 1
fi
echo "$mxl"
