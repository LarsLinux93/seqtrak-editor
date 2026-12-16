#!/bin/sh
# Regenerate spec/ from the official Yamaha PDF.
# Usage: tools/extract/build_all.sh /path/to/SEQTRAK_data_list_En_D0.pdf
# Needs: python3, pip install pdfplumber jsonschema
set -e
PDF="$1"; HERE="$(cd "$(dirname "$0")" && pwd)"; ROOT="$HERE/../.."
TMP="$(mktemp -d)"
python3 -I "$HERE/extract_params.py" "$PDF" "$TMP/params_raw.json"
python3 -I "$HERE/extract_lists.py" "$PDF" "$TMP/lists"
mkdir -p "$ROOT/spec/tables"
cp "$TMP"/lists/*.json "$ROOT/spec/tables/"
python3 -I "$HERE/build_spec.py" "$TMP/params_raw.json" "$TMP/lists" "$ROOT/spec"
python3 -I "$ROOT/tools/validate.py" "$ROOT/spec"
