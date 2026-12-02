#!/usr/bin/env bash
# test-guide-work-plan-verify-body.sh - Regression test for issue #792
#
# Guide ticks hand-typed the `WORK_PLAN check:` line (#791 trailing period,
# #784 "written by targeted edit (no render-hash)"), defeating the #15220
# docs-only gates. `guide-work-plan.sh verify-body` must refuse those and
# accept the machine-rendered line. Includes the #782 log-only control.
set -uo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
SRC="$HERE/../guide-work-plan.sh"
T=$(mktemp -d "${TMPDIR:-/tmp}/vb.XXXXXX"); trap 'rm -rf "$T"' EXIT
git init -q "$T/main" && git -C "$T/main" -c user.name=t -c user.email=t@t commit -q --allow-empty -m i
git -C "$T/main" worktree add -q "$T/docs-guide" -b g >/dev/null 2>&1
mkdir -p "$T/docs-guide/.loom/scripts" && cp "$SRC" "$T/docs-guide/.loom/scripts/" && : > "$T/docs-guide/.loom-managed"
H="$T/docs-guide/.loom/scripts/guide-work-plan.sh"
fails=0
chk() { # want(0|1) hash line label
    printf 'x\n%s\ny\n' "$3" | "$H" verify-body $2 2>/dev/null; local rc=$?
    if { [[ $1 == 0 && $rc == 0 ]] || [[ $1 == 1 && $rc != 0 ]]; }; then echo "PASS: $4"; else echo "FAIL: $4 (rc=$rc)"; fails=$((fails+1)); fi
}
h=661deb014e09
ok="- **WORK_PLAN check**: written (render-hash $h, 2026-12-02T08:39:07Z)"
chk 0 $h "$ok" "machine-rendered line, changed region"
chk 1 $h "$ok." "#791 trailing period refused"
chk 1 $h "- **WORK_PLAN check**: written by targeted edit (no render-hash), 2026-12-01T16:40:34Z" "#784 hashless prose refused"
chk 1 $h "- **WORK_PLAN check**: written (render-hash 000000000000, 2026-12-02T08:39:07Z)" "wrong hash refused"
chk 1 $h "x" "missing line refused for changed region"
chk 1 $h "$ok"$'\n'"$ok" "duplicate line refused"
chk 0 "" "- **WORK_PLAN check**: NOT RUN (render-hash none, 2026-12-02T08:39:07Z)" "#782 log-only NOT RUN control accepted"
chk 0 "" "no receipt line" "unchanged region without a line accepted"
chk 1 "" "- **WORK_PLAN check**: NOT RUN (render-hash none, 2026-12-02T08:39:07Z)." "unchanged region, trailing period refused"
# #796: malformed HASH is exit 2 (not the receipt-mismatch 1); quoted single args.
rc2() { # label hash... (args passed verbatim)
    local label=$1; shift
    printf 'x\n%s\ny\n' "$ok" | "$H" verify-body "$@" 2>/dev/null; local rc=$?
    if [[ $rc == 2 ]]; then echo "PASS: $label"; else echo "FAIL: $label (rc=$rc)"; fails=$((fails+1)); fi
}
rc2 "short hash exits 2" "661deb"
rc2 "non-hex 12-char hash exits 2" "661deb014e0z"
rc2 "regex metachar hash exits 2" ".*"
rc2 "uppercase hex exits 2" "661DEB014E09"
rc2 "13-char hash exits 2" "661deb014e091"
printf 'x\n%s\ny\n' "$ok" | "$H" verify-body "$h" 2>/dev/null; rc=$?
if [[ $rc == 0 ]]; then echo "PASS: well-formed matching hash exits 0"; else echo "FAIL: well-formed matching hash (rc=$rc)"; fails=$((fails+1)); fi
printf 'x\n%s\ny\n' "$ok" | "$H" verify-body 000000000000 2>/dev/null; rc=$?
if [[ $rc == 1 ]]; then echo "PASS: well-formed mismatching hash exits 1"; else echo "FAIL: mismatching hash (rc=$rc)"; fails=$((fails+1)); fi
printf 'x\nno line\ny\n' | "$H" verify-body "" 2>/dev/null; rc=$?
if [[ $rc == 0 ]]; then echo "PASS: explicit empty HASH keeps unchanged-region rule"; else echo "FAIL: explicit empty HASH (rc=$rc)"; fails=$((fails+1)); fi
printf 'x\nno line\ny\n' | "$H" verify-body 2>/dev/null; rc=$?
if [[ $rc == 0 ]]; then echo "PASS: omitted HASH keeps unchanged-region rule"; else echo "FAIL: omitted HASH (rc=$rc)"; fails=$((fails+1)); fi
exit $((fails>0))
