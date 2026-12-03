#!/bin/sh
binary=$1
expected_digest=$2
subcommand=$3
policy=$4
python=$5
script=$6
shift 6

digest_record=
if [ -f "$binary" ] && [ -x "$binary" ]; then
    if command -v sha256sum >/dev/null 2>&1; then
        digest_record=$(sha256sum 2>/dev/null < "$binary")
    elif command -v shasum >/dev/null 2>&1; then
        digest_record=$(shasum -a 256 2>/dev/null < "$binary")
    fi
    if [ "${digest_record%% *}" = "$expected_digest" ]; then
        if [ "$subcommand" = git-hook ]; then
            exec "$binary" git-hook "$policy" --fallback-python "$python" --fallback-shim "$script" -- "$@"
        fi
        exec "$binary" managed-hook "$policy" "$python" "$script" "$@"
    fi
fi

exec "$python" "$script" "$@"
