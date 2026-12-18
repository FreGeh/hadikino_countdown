#!/bin/sh
set -eu

if [ "$(uname -m)" != x86_64 ]; then
    echo "This HaDiKino build requires Linux x86-64." >&2
    exit 1
fi

work=$(mktemp -d "${TMPDIR:-/tmp}/hadikino.XXXXXXXX")
trap 'rm -rf -- "$work"' EXIT
archive_line=$(awk '/^__ARCHIVE_BELOW__$/ {print NR + 1; exit}' "$0")
tail -n "+$archive_line" "$0" | tar -xJ -C "$work"

export PATH="$work/bin:$PATH"
export HADIKINO_USER_ASSETS="${XDG_DATA_HOME:-$HOME/.local/share}/hadikino/assets"
export PYTHONNOUSERSITE=1
unset PYTHONHOME PYTHONPATH

case "${1:-}" in
    cli)
        shift
        set -- "$work/app/cli.py" "$@"
        ;;
    --licenses)
        find "$work" -iname '*license*' -type f -print | while IFS= read -r license; do
            printf '\n--- %s ---\n' "${license#"$work"/}"
            cat "$license"
        done
        exit
        ;;
    *)
        set -- "$work/app/app.py" --open-browser "$@"
        ;;
esac

"$work/python/bin/python3" "$@" <&0 &
child=$!
trap 'kill "$child" 2>/dev/null || true; wait "$child" 2>/dev/null || true; exit 130' INT TERM
wait "$child"
exit
__ARCHIVE_BELOW__
