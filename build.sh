#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
SLINT_STYLE=fluent-dark SLINT_EMBED_RESOURCES=true cargo build --release --locked
cp "${CARGO_TARGET_DIR:-target}/release/arch-setup" .
