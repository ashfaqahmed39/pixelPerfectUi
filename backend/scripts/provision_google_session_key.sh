#!/bin/sh
set -eu

output=${1:-.google-session/keys.txt}
if ! command -v age-keygen >/dev/null 2>&1; then
  echo "age-keygen is required (install the age package)." >&2
  exit 1
fi
if [ -e "$output" ]; then
  echo "Refusing to overwrite existing identity: $output" >&2
  exit 1
fi

mkdir -p "$(dirname "$output")"
umask 077
age-keygen -o "$output"
recipient=$(age-keygen -y "$output")
printf '%s\n' "Created $output" "Set GOOGLE_SESSION_AGE_RECIPIENT=$recipient"
