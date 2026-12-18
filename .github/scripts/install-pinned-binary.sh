#!/usr/bin/env bash
# Installs a pinned release binary for the rest of a CI job: downloads it
# with a bounded retry, checks it against its pinned sha256, and only then
# makes it executable, runs it and puts its directory on PATH.
#
# Usage: install-pinned-binary.sh URL SHA256 DEST [--attempts N] [--delay SECONDS]
#   DEST        the file the verified binary is installed as
#   --attempts  total download attempts before giving up (default 5)
#   --delay     seconds to wait between attempts (default 5)
# $GITHUB_PATH, when set, receives DEST's directory once the binary is verified.
# Exit status: 0 once the verified binary is installed and `DEST --version`
# succeeds; 1 otherwise (every attempt failed, the digest did not match the
# pin, the binary did not run, or an argument is unusable). A failure leaves
# no DEST behind: nothing unverified is made executable, run or put on PATH.
#
# Every download failure is retried, not only curl's "transient" set: curl's
# own --retry skips the low-level connection errors (exit 7, "Failed to
# connect") that a momentary network fault produces.

set -euo pipefail

usage() {
  echo "usage: $0 URL SHA256 DEST [--attempts N] [--delay SECONDS]" >&2
  exit 1
}

die() {
  echo "::error::$*" >&2
  exit 1
}

[ $# -ge 3 ] || usage
url=$1
want=$2
dest=$3
shift 3

attempts=5
delay=5
while [ $# -gt 0 ]; do
  case "$1" in
    --attempts) [ $# -ge 2 ] || usage; attempts=$2; shift 2 ;;
    --delay) [ $# -ge 2 ] || usage; delay=$2; shift 2 ;;
    *) usage ;;
  esac
done
[[ "$attempts" =~ ^[1-9][0-9]*$ ]] || die "--attempts must be a positive integer (got '$attempts')"
[[ "$delay" =~ ^[0-9]+([.][0-9]+)?$ ]] || die "--delay must be a number of seconds (got '$delay')"
bin_dir=$(dirname -- "$dest")
part=$dest.part

mkdir -p -- "$bin_dir"
trap 'rm -f -- "$part"' EXIT

attempt=1
while :; do
  rc=0
  curl -fsSL -o "$part" "$url" || rc=$?
  if [ "$rc" -eq 0 ]; then
    break
  fi
  if [ "$attempt" -ge "$attempts" ]; then
    die "download of $url failed on all $attempts attempt(s); last curl exit $rc"
  fi
  echo "::warning::attempt $attempt/$attempts: download of $url failed (curl exit $rc);" \
    "retrying in ${delay}s" >&2
  attempt=$((attempt + 1))
  sleep "$delay"
done

got=$(sha256sum -- "$part")
got=${got%% *}
[ "$got" = "$want" ] || die "sha256 mismatch for $url: pinned $want, downloaded $got"
echo "$dest: sha256 OK"

mv -f -- "$part" "$dest"
chmod +x -- "$dest"
rc=0
"$dest" --version || rc=$?
[ "$rc" -eq 0 ] || die "$dest --version exited $rc"

if [ -n "${GITHUB_PATH:-}" ]; then
  echo "$bin_dir" >> "$GITHUB_PATH"
fi
