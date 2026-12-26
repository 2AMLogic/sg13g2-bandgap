#!/usr/bin/env bash
# Installs a pinned release binary for the rest of a CI job: downloads it
# with a bounded retry, checks it against its pinned sha256, makes the staged
# file executable and runs it, and only once that succeeds moves it into place
# and puts its directory on PATH.
#
# Usage: install-pinned-binary.sh URL SHA256 DEST [--attempts N] [--delay SECONDS]
#   DEST        the file the verified binary is installed as
#   --attempts  total download attempts before giving up (default 5)
#   --delay     seconds to wait between attempts (default 5)
# $GITHUB_PATH, when set, receives DEST's directory once the binary is verified.
# Exit status: 0 once the verified binary's `--version` succeeds and it is
# installed as DEST; 1 otherwise. Two kinds of failure differ in what ran:
#   - every attempt failed, the digest did not match the pin, or an argument is
#     unusable: nothing unverified was made executable or run;
#   - the digest matched but the staged binary's `--version` exited nonzero: the
#     verified file was executed once, from its staging path.
# Either way DEST is left exactly as it was (absent, or the previous binary on
# a reinstall) and nothing is put on PATH. DEST may be a bare filename; it is
# resolved against the current directory, and PATH is never searched for it.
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
mkdir -p -- "$bin_dir"
bin_dir=$(cd -- "$bin_dir" && pwd -P)
dest=$bin_dir/$(basename -- "$dest")
[ ! -d "$dest" ] || die "DEST $dest is a directory; it must name the file to install"
# One staging file per invocation, beside DEST so the final rename is atomic:
# overlapping installs never share (or remove) each other's download.
part=$(mktemp -- "$dest.part.XXXXXX")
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

# mktemp creates the file 0600; the installed binary gets the usual 0755.
chmod 755 -- "$part"
rc=0
"$part" --version || rc=$?
[ "$rc" -eq 0 ] || die "verified binary $dest: --version exited $rc; $dest left unchanged"
mv -fT -- "$part" "$dest" || die "could not install the verified binary as $dest"

if [ -n "${GITHUB_PATH:-}" ]; then
  echo "$bin_dir" >> "$GITHUB_PATH"
fi
