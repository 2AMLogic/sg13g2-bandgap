#!/usr/bin/env bash
# Shared MSENSE-width extraction, sourced (not executed) by the experiment
# scripts under sim/*/ and the shared runners in sim/harness/ that bake the
# live XMSENSE transistor's w= value into a record; `git grep
# read_msense_width` for the current set.
#
# Caller contract:
#   - `set -euo pipefail` before sourcing.
#   - Needs REPO_ROOT -- set it yourself, or source this after
#     sim/lib/pvt_preflight.sh, which provides it.
#
# Provides on return:
#   read_msense_width() function -- see its header below

# read_msense_width NETLIST
#   Sets MSENSE_W (caller-visible, not local) to the w= value of NETLIST's
#   XMSENSE line -- NETLIST is repo-relative, resolved against REPO_ROOT --
#   including its unit suffix (w=7u gives MSENSE_W=7u). The diagnostic prefix
#   is the basename of `${BASH_SOURCE[1]}`: the file containing the call
#   expression, not the file where the `source` statement ran, so a call
#   inside a shared runner function names the runner, not the bench.
#
#   Call it as a plain statement, never inside a command substitution: that
#   subshell disables `set -e` propagation for the commands inside this
#   function on bash < 4.4 without `shopt -s inherit_errexit`. Under the
#   caller's `set -euo pipefail` a parseable w= returns 0 with MSENSE_W set
#   in both supported call shapes; on a malformed netlist (no XMSENSE line,
#   or one without a w= field) the call site's shape -- not this function --
#   decides which of two failure paths fires:
#     - plain statement: the function runs in the caller's shell, the failing
#       `grep` (or pipe assignment) is subject to errexit, and the script
#       exits immediately -- status 1, nothing on stderr;
#     - non-final command of an `&&` list, e.g. `( cd "${REPO_ROOT}" &&
#       read_msense_width ... && printf ... )`: errexit is suppressed inside
#       the function, the failed assignment leaves MSENSE_W empty, and control
#       reaches the explicit "could not parse" message -- status 3, stderr
#       prefixed with the caller's name.
#   The assignment-then-check ordering is what preserves that behaviour.
read_msense_width() {
  local netlist="$1"
  local caller_name
  caller_name="$(basename "${BASH_SOURCE[1]}")"

  local msense_line
  msense_line="$(grep -E '^XMSENSE ' "${REPO_ROOT}/${netlist}")"
  MSENSE_W="$(echo "${msense_line}" | grep -oE 'w=[0-9.]+u' | head -1 | sed -e 's/w=//')"
  if [[ -z "${MSENSE_W}" ]]; then
    echo "${caller_name}: could not parse XMSENSE's w= from ${netlist}" >&2
    exit 3
  fi
}
