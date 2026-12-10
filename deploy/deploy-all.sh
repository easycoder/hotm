#!/usr/bin/env bash
# Publish the API and then the UI. A failed API deploy stops here: the new
# pages expect the API that was uploaded first.
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"

"$ROOT/deploy/deploy-api.sh"
"$ROOT/deploy/deploy-ui.sh"
