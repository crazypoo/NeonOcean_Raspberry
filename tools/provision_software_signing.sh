#!/usr/bin/env bash
# Run on the trusted release computer, NOT the Pi.
set -euo pipefail
cd "$(dirname "$0")/.."
umask 077
key_dir="${NEONOCEAN_SIGNING_DIR:-$HOME/.config/neonocean-signing}"
private="$key_dir/software-private.pem"
public=deployment/keys/software-public.pem
mkdir -p "$key_dir" deployment/keys
if [[ ! -f "$private" ]]; then
  if [[ -e "$public" ]]; then
    echo "Repository already has a public key. Recover its existing private key; refusing to generate a replacement." >&2
    exit 1
  fi
  openssl genpkey -algorithm ED25519 -out "$private"
fi
chmod 600 "$private"
temp=$(mktemp)
trap 'rm -f "$temp"' EXIT
openssl pkey -in "$private" -pubout -out "$temp"
if [[ -e "$public" ]] && ! cmp -s "$temp" "$public"; then
  echo "Signing key does not match the repository public key. Refusing to rotate." >&2
  exit 1
fi
if [[ ! -e "$public" ]]; then
  install -m 644 "$temp" "$public"
fi
echo "Public key: $public"
echo "Public key SHA256 fingerprint:"
openssl pkey -pubin -in "$public" -outform DER | openssl dgst -sha256
echo "Review and commit only $public. Keep the private key outside the checkout."
echo "For GitHub Actions signing, run:"
printf 'gh secret set NEONOCEAN_SOFTWARE_SIGNING_KEY --repo crazypoo/NeonOcean_Raspberry < %q\n' "$private"
