#!/usr/bin/env bash
# ═══════════════════════════════════════════════════════════════════
# TermLite — Documentation
# ═══════════════════════════════════════════════════════════════════
[[ -n "${_DOCS_LOADED:-}" ]] && return 0
_DOCS_LOADED=1

_open_doc() {
    local file="$1"
    if [[ ! -f "$file" ]]; then
        msg_warn "Not found: $file"
        return 1
    fi
    if command -v less &>/dev/null; then
        less -R "$file"
    elif command -v more &>/dev/null; then
        more "$file"
    else
        cat "$file"
    fi
}

docs_open_browser() {
    local doc_index="$TERMLITE_ROOT/docs/site/index.html"
    if [[ -f "$doc_index" ]]; then
        open_browser "file://$doc_index"
        msg_ok "Opened docs in browser"
    else
        msg_warn "HTML docs not built yet. Showing README."
        _open_doc "$TERMLITE_ROOT/README.md"
    fi
}

docs_menu() {
    show_menu "Documentation" \
        "a:Open in browser" \
        "b:Quick start" \
        "c:Architecture" \
        "d:ADR index" \
        "e:Protocol notes" \
        "f:Keyboard shortcuts" \
        "g:Troubleshooting" \
        "h:API reference (Phase 1+)" \
        "q:Back"
    local choice; choice=$(read_choice "Choose")
    case "$choice" in
        a|1) docs_open_browser ;;
        b|2) _open_doc "$TERMLITE_ROOT/README.md" ;;
        c|3) _open_doc "$TERMLITE_ROOT/docs/adr/001-platform-detection.md" ;;
        d|4)
            msg_bold "Architecture Decision Records"
            for f in "$TERMLITE_ROOT/docs/adr/"*.md; do
                [[ -f "$f" ]] && echo "  $(basename "$f")"
            done
            printf "\n  Open which ADR? "; read -r adr; adr="${adr//$'\r'/}"
            [[ -n "$adr" ]] && _open_doc "$TERMLITE_ROOT/docs/adr/$adr"
            ;;
        e) msg_warn "Protocol notes: available in Phase 1+" ;;
        f) msg "Ctrl+C: Stop server | Ctrl+L: Clear log (in live mode)" ;;
        g) msg_warn "Troubleshooting guide: available in Phase 1+" ;;
        h) msg_warn "API reference: available in Phase 1+" ;;
        q) return ;;
    esac
    pause
}
