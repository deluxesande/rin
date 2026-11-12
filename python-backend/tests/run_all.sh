#!/bin/sh
# Run every check from the project root: sh tests/run_all.sh
# Stops at the first failure (and shows its full output)
set -e
for f in tests/*/check_*.py; do
    module=$(echo "${f%.py}" | tr / .)
    printf '%s: ' "$module"
    if ! out=$(uv run --env-file .env python -m "$module" 2>&1); then
        echo "FAILED"
        echo "$out"
        exit 1
    fi
    echo "$out" | tail -1
done
