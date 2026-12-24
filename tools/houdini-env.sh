#!/bin/bash
# SOURCED, never executed: the one place that knows where Houdini is and
# how to mirror a directory. Every caller sources this - a private copy
# is a platform that silently has no suite, no ship step and no gate.

# Git Bash and MSYS2 report MINGW64_NT-*; Cygwin reports CYGWIN_NT-*.
amaze_is_windows() {
    case "$(uname -s)" in
        MINGW*|MSYS*|CYGWIN*) return 0 ;;
        *) return 1 ;;
    esac
}

# Every install, oldest first. Counted if it has bin/hython, never by
# name. NOT `ls -d <glob>` - that exits non-zero on no match and kills
# the caller under pipefail.
amaze_houdini_roots() {
    # nonomatch, function-scoped: zsh aborts on an unmatched glob, and zsh sources this file too.
    [ -n "${ZSH_VERSION:-}" ] && setopt localoptions nonomatch 2>/dev/null
    local d found=""
    if amaze_is_windows; then
        local vendor
        vendor="$(cygpath -u "${PROGRAMFILES:-C:/Program Files}" 2>/dev/null \
                  || printf '%s' "/c/Program Files")/Side Effects Software"
        for d in "$vendor"/*; do
            if [ -x "$d/bin/hython.exe" ]; then found="$found$d"$'\t'"$d"$'\n'; fi
        done
    else
        for d in /Applications/Houdini/Houdini*/Frameworks/Houdini.framework/Versions/Current/Resources; do
            if [ -x "$d/bin/hython" ]; then found="$found$d"$'\t'"$d"$'\n'; fi
        done
        # Linux: /opt/hfsMAJOR.MINOR is SideFX's symlink to the current
        # build, so the glob matches every install twice. Keep the
        # symlink, drop the directory it resolves to, and KEY IT ON THE
        # BUILD - keyed on itself, hfs22.0 sorts below every point-build
        # beside it and tail -1 returns a stale leftover.
        local resolved covered=$'\n'
        for d in /opt/hfs*; do
            if [ -L "$d" ] && [ -x "$d/bin/hython" ]; then
                resolved="$(cd "$d" 2>/dev/null && pwd -P)"
                found="$found${resolved:-$d}"$'\t'"$d"$'\n'
                covered="$covered$resolved"$'\n'
            fi
        done
        for d in /opt/hfs*; do
            if [ ! -L "$d" ] && [ -x "$d/bin/hython" ]; then
                resolved="$(cd "$d" 2>/dev/null && pwd -P)"
                case "$covered" in *$'\n'"$resolved"$'\n'*) continue ;; esac
                found="$found$d"$'\t'"$d"$'\n'
            fi
        done
    fi
    if [ -n "$found" ]; then printf '%s' "$found" | sort -V | cut -f2; fi
}

# The build every default run uses: the LOWEST install of the newest major,
# because a newer build beside it is a daily. `--all-versions` runs them all.
amaze_houdini() {
    local roots major root
    roots="$(amaze_houdini_roots)"
    [ -n "$roots" ] || return 0
    major="$(amaze_houdini_major "$(printf '%s\n' "$roots" | tail -1)")"
    while IFS= read -r root; do
        if [ "$(amaze_houdini_major "$root")" = "$major" ]; then
            printf '%s\n' "$root"
            return 0
        fi
    done <<< "$roots"
}

# A root's major version from its own spelling: Houdini22.0.x, Houdini 22.0.x, hfs22.0.
amaze_houdini_major() {
    printf '%s' "$1" | sed -nE 's/.*([Hh]oudini ?|hfs)([0-9]+).*/\2/p'
}

# A root's MAJOR.MINOR from its own spelling, the __HVER__ of a preferences folder: 22.0.
amaze_houdini_version() {
    printf '%s' "$1" | sed -nE 's/.*([Hh]oudini ?|hfs)([0-9]+\.[0-9]+).*/\2/p'
}

# The user's own preferences folder for a MAJOR.MINOR: $HOUDINI_USER_PREF_DIR with
# __HVER__ filled in when it is set, else the platform's default; nothing without a version.
amaze_houdini_user_prefs() {
    local version="${1:-}"
    [ -n "$version" ] || return 0
    if [ -n "${HOUDINI_USER_PREF_DIR:-}" ]; then
        printf '%s\n' "${HOUDINI_USER_PREF_DIR//__HVER__/$version}"
    elif amaze_is_windows; then
        printf '%s\n' "$HOME/Documents/houdini$version"
    elif [ "$(uname -s)" = "Darwin" ]; then
        printf '%s\n' "$HOME/Library/Preferences/houdini/$version"
    else
        printf '%s\n' "$HOME/houdini$version"
    fi
}

amaze_hython() {
    local root="${1:-}"
    if [ -x "$root/bin/hython.exe" ]; then
        printf '%s\n' "$root/bin/hython.exe"
    elif [ -x "$root/bin/hython" ]; then
        printf '%s\n' "$root/bin/hython"
    else
        return 1
    fi
}

# Houdini's own Python, not Houdini: hython's version, started in well under a second.
amaze_plain_python() {
    [ -n "${ZSH_VERSION:-}" ] && setopt localoptions nonomatch 2>/dev/null
    local root="${1:-}" candidate
    for candidate in \
            "$root/../../../../Python.framework/Versions/Current/bin/python3" \
            "$root/python/bin/python3" \
            "$root"/python3*/python.exe; do
        # EXECUTED before it is trusted: one present but unable to start falls through to hython
        if [ -x "$candidate" ] && "$candidate" -c '' >/dev/null 2>&1; then
            printf '%s\n' "$candidate"
            return 0
        fi
    done
    return 1
}

# APP_VERSION of the Amaze under a root, a checkout or an install; nothing when it has none.
amaze_app_version() {
    local file="${1:-}/scripts/python/amaze/branding.py"
    [ -f "$file" ] || return 0
    awk -F'"' '/^APP_VERSION *= *"/ { print $2; exit }' "$file"
}

# The files of a checkout that are in no commit, compared by content with HEAD; untracked ones too.
amaze_maintainer_hooks() {    # repo: the folder the hooks in tools/git-hooks look for their checks in
    printf '%s\n' "${AMAZE_PRIVATE_HOOKS:-$1/../AmazeNotes/tools/git-hooks}"
}

amaze_uncommitted() {
    git -C "${1:-}" diff --name-only HEAD 2>/dev/null
    git -C "${1:-}" ls-files --others --exclude-standard 2>/dev/null
}

# Package files that may define $AMAZE, one list for every platform, most authoritative LAST.
# Keep ~/Library last: on macOS it is the real pref dir and outranks a stray ~/houdini*.
amaze_package_files() {
    [ -n "${ZSH_VERSION:-}" ] && setopt localoptions nonomatch 2>/dev/null
    local f
    for f in "$HOME"/Documents/houdini*/packages/Amaze.json \
             /Applications/Houdini/sidefx_packages/Amaze.json \
             "$HOME"/houdini*/packages/Amaze.json \
             "$HOME"/Library/Preferences/houdini/*/packages/Amaze.json; do
        if [ -f "$f" ]; then printf '%s\n' "$f"; fi
    done
}

# Windows ships stub aliases that exist, are executable, and fail when
# run, so each candidate is EXECUTED before it is trusted.
amaze_python() {
    local c
    for c in python3 python; do
        if command -v "$c" >/dev/null 2>&1 && "$c" -c '' >/dev/null 2>&1; then
            printf '%s\n' "$c"
            return 0
        fi
    done
    return 1
}

# Mirror src into dst, extra files deleted, non-zero on failure -
# robocopy on Windows, where Git Bash has no rsync and the exit codes,
# argument rewriting and retry default are all traps. The two paths may
# differ because sync-install.sh diffs the trees afterwards.
amaze_mirror() {    # src dst [folder name left out]...: neither copies nor deletes one left out
    local src="${1:-}" dst="${2:-}"
    shift 2 || return 1
    if [ ! -d "$src" ]; then
        echo "amaze_mirror: no such source: $src" >&2
        return 1
    fi
    if amaze_is_windows; then
        local args rc=0
        args=(/MIR /NJH /NJS /NP /NDL /NFL /R:2 /W:1)
        if [ $# -gt 0 ]; then args+=(/XD "$@"); fi
        MSYS_NO_PATHCONV=1 robocopy \
            "$(cygpath -w "$src")" "$(cygpath -w "$dst")" \
            "${args[@]}" >/dev/null 2>&1 || rc=$?
        if [ "$rc" -ge 8 ]; then
            echo "amaze_mirror: robocopy failed ($rc): $src -> $dst" >&2
            return 1
        fi
        return 0
    fi
    local left_out=() name
    for name in "$@"; do left_out+=(--exclude "$name"); done
    rsync -a --delete ${left_out[@]+"${left_out[@]}"} "$src/" "$dst/"
}
