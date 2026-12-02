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
exit $((fails>0))
