#!/usr/bin/env bash
# Lance toute la suite : tests Python du kit + tests Node des skills embarquées (avec échecs connus tolérés).
# Code de sortie non nul si un test du kit échoue ou si un test upstream échoue plus que prévu.
set -uo pipefail
KIT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
PY="${PYTHON:-python3}"
# Pas de bytecode en cache : sur exFAT (dates à la seconde), un .pyc de même taille peut masquer une modification.
export PYTHONDONTWRITEBYTECODE=1
status=0

echo "==> Tests Python du kit"
( cd "$KIT/tests/python" && "$PY" -m unittest discover -p 'test_*.py' ) || status=1

echo "==> Tests Node des skills embarquées"
if ! command -v node >/dev/null; then
  echo "node absent : tests Node ignorés"; exit $status
fi
total=0; passed=0; failed=0; tolerated=0
while IFS= read -r f; do
  rel="${f#"$KIT"/}"
  # format « spec » imposé : sans terminal (CI), Node choisirait TAP et le nom des tests en échec serait perdu
  out="$(cd "$KIT" && node --test --test-reporter=spec "$rel" 2>&1)"
  p=$(grep -E '^(ℹ|#) pass ' <<<"$out" | awk '{print $3}'); p=${p:-0}
  n=$(grep -E '^(ℹ|#) fail ' <<<"$out" | awk '{print $3}'); n=${n:-0}
  t=$(grep -E '^(ℹ|#) tests ' <<<"$out" | awk '{print $3}'); t=${t:-0}
  total=$((total + t)); passed=$((passed + p)); failed=$((failed + n))
  max=$("$PY" -c "import json,sys; d=json.load(open(sys.argv[1])); print(d.get(sys.argv[2],{}).get('max_fail',0))" "$KIT/tests/known-failures.json" "$rel")
  if (( n > max )); then
    echo "  ✗ $rel : $n échec(s), $max toléré(s)"; status=1
    # tests en échec, avec leur message d'erreur (section « failing tests » du format spec)
    sed -n '/failing tests:/,$p' <<<"$out" | grep -vE '^\s+at ' | head -40 | sed 's/^/      /'
  elif (( n > 0 )); then
    tolerated=$((tolerated + n)); echo "  ~ $rel : $n échec(s) connu(s)"
  fi
done < <(find "$KIT/skills" -name '*.test.mjs' | sort)
echo "  Node : $total tests, $passed réussis, $failed échecs (dont $tolerated connus et documentés)"
exit $status
