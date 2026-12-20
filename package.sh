#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
tar -cf - arch-setup engine.py launch | zstd -q -16 -o payload.zst -f
cat > setup.run <<'EOF'
#!/usr/bin/env bash
set -euo pipefail
[[ $EUID == 0 && -d /run/archiso ]] || { echo "Use the Arch live ISO."; exit 1; }
workdir=$(mktemp -d /run/archsetup-files.XXXXXX)
trap 'rm -rf -- "$workdir"' EXIT
offset=$(awk '/^__PAYLOAD__$/{print NR+1;exit}' "$0")
tail -n +"$offset" "$0" | zstd -dc | tar -xf - -C "$workdir"
bash "$workdir/launch" "$@"
exit 0
__PAYLOAD__
EOF
cat payload.zst >> setup.run
rm payload.zst
chmod 700 setup.run
sha256sum setup.run > SHA256SUMS
