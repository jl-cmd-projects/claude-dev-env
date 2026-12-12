#!/usr/bin/env bash

if [[ $OSTYPE == msys* ]]; then
    if (( PPID <= 1 )); then
        printf '%s\n' 'Missing parent shell. Run follow-log.sh first in a foreground pipeline.' >&2
        exit 1
    fi
    exec tail --pid="$PPID" -n 0 -F -- "$@"
fi

exec tail -n 0 -F -- "$@"
