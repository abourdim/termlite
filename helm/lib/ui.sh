#!/usr/bin/env bash
# ═══════════════════════════════════════════════════════════════════
# TermLite — UI Engine
# Colors, box drawing, menus, spinners, progress bars
# ═══════════════════════════════════════════════════════════════════
[[ -n "${_UI_LOADED:-}" ]] && return 0
_UI_LOADED=1

# ── Color Setup ──
setup_colors() {
    if [[ "${NO_COLOR:-}" != "" ]] || [[ ! -t 1 ]]; then
        R="" G="" Y="" B="" M="" C="" W="" DIM="" BOLD="" UL="" RESET=""
        BG_R="" BG_G="" BG_Y="" BG_B=""
        return
    fi
    R=$'\e[31m'    G=$'\e[32m'    Y=$'\e[33m'    B=$'\e[34m'
    M=$'\e[35m'    C=$'\e[36m'    W=$'\e[37m'    DIM=$'\e[2m'
    BOLD=$'\e[1m'  UL=$'\e[4m'    RESET=$'\e[0m'
    BG_R=$'\e[41m' BG_G=$'\e[42m' BG_Y=$'\e[43m' BG_B=$'\e[44m'
}
setup_colors

# ── Box Drawing ──
if [[ "${CAN_UNICODE:-true}" == "true" ]]; then
    BOX_TL="╭" BOX_TR="╮" BOX_BL="╰" BOX_BR="╯"
    BOX_H="─" BOX_V="│" BOX_T="┬" BOX_B="┴"
    BOX_BULLET="●" BOX_ARROW="▸" BOX_CHECK="✓" BOX_CROSS="✗" BOX_WARN="△" BOX_STAR="★"
    BOX_DOT="·" BOX_DASH="─" BOX_ELLIPSIS="…"
else
    BOX_TL="+" BOX_TR="+" BOX_BL="+" BOX_BR="+"
    BOX_H="-" BOX_V="|" BOX_T="+" BOX_B="+"
    BOX_BULLET="*" BOX_ARROW=">" BOX_CHECK="+" BOX_CROSS="x" BOX_WARN="!" BOX_STAR="*"
    BOX_DOT="." BOX_DASH="-" BOX_ELLIPSIS="..."
fi

# ── Terminal Width ──
term_width() {
    local w
    w=$(tput cols 2>/dev/null || echo 80)
    [[ "$w" -lt 40 ]] && w=40
    [[ "$w" -gt 120 ]] && w=120
    echo "$w"
}

# ── Print Helpers ──
msg()     { echo -e "${C}${BOX_ARROW}${RESET} $*"; }
msg_ok()  { echo -e "${G}${BOX_CHECK}${RESET} $*"; }
msg_err() { echo -e "${R}${BOX_CROSS}${RESET} $*" >&2; }
msg_warn(){ echo -e "${Y}${BOX_WARN}${RESET} $*"; }
msg_dim() { echo -e "${DIM}  $*${RESET}"; }
msg_bold(){ echo -e "${BOLD}$*${RESET}"; }

# ── Horizontal Rule ──
hr() {
    local w; w=$(term_width)
    local color="${1:-$DIM}"
    printf "%s" "$color"
    printf '%*s' "$w" '' | sed "s/ /${BOX_H}/g"
    printf "%s\n" "$RESET"
}

# ── Banner ──
banner() {
    local w; w=$(term_width)
    echo ""
    echo "${C}${BOLD}"
    cat << 'BANNER'
  ╔╦╗┌─┐┬─┐┌┬┐╦  ┬┌┬┐┌─┐
   ║ ├┤ ├┬┘││││  │ │ ├┤
   ╩ └─┘┴└─┴ ┴╩═╝┴ ┴ └─┘
BANNER
    echo "${RESET}${DIM}  Self-hosted remote access hub — v${TERMLITE_VERSION}${RESET}"
    echo ""
}

# ── Box ──
draw_box() {
    local title="$1" color="${2:-$C}" w
    w=$(term_width)
    local inner=$((w - 4))
    printf "%s%s%s%s%s%s\n" "$color" "$BOX_TL" "$(printf '%*s' "$inner" '' | tr ' ' "$BOX_H")" "$BOX_TR" "$RESET"
    if [[ -n "$title" ]]; then
        printf "%s%s%s %-*s %s%s\n" "$color" "$BOX_V" "$BOLD" "$((inner - 2))" "$title" "$RESET$color$BOX_V$RESET"
        printf "%s%s%s%s%s\n" "$color" "$BOX_V" "$(printf '%*s' "$inner" '' | tr ' ' "$BOX_H")" "$BOX_V" "$RESET"
    fi
}

draw_box_end() {
    local color="${1:-$C}" w
    w=$(term_width)
    local inner=$((w - 4))
    printf "%s%s%s%s%s\n" "$color" "$BOX_BL" "$(printf '%*s' "$inner" '' | tr ' ' "$BOX_H")" "$BOX_BR" "$RESET"
}

draw_box_line() {
    local text="$1" color="${2:-$C}" w
    w=$(term_width)
    local inner=$((w - 4))
    printf "%s%s%s %-*s %s%s\n" "$color" "$BOX_V" "$RESET" "$((inner - 2))" "$text" "$color$BOX_V" "$RESET"
}

# ── Spinner ──
_SPINNER_PID=""
_SPINNER_FRAMES=("⠋" "⠙" "⠹" "⠸" "⠼" "⠴" "⠦" "⠧" "⠇" "⠏")
[[ "${CAN_UNICODE:-true}" != "true" ]] && _SPINNER_FRAMES=("|" "/" "-" "\\")

spinner_start() {
    local msg="${1:-Working...}"
    (
        local i=0
        while true; do
            printf "\r  ${C}${_SPINNER_FRAMES[$i]}${RESET} %s " "$msg" >&2
            i=$(( (i + 1) % ${#_SPINNER_FRAMES[@]} ))
            sleep 0.1
        done
    ) &
    _SPINNER_PID=$!
    disown "$_SPINNER_PID" 2>/dev/null
}

spinner_stop() {
    local status="${1:-ok}" msg="${2:-}"
    if [[ -n "$_SPINNER_PID" ]]; then
        kill "$_SPINNER_PID" 2>/dev/null
        wait "$_SPINNER_PID" 2>/dev/null
        _SPINNER_PID=""
    fi
    printf "\r%*s\r" "$(term_width)" "" >&2  # clear line
    case "$status" in
        ok)   [[ -n "$msg" ]] && msg_ok "$msg" ;;
        err)  [[ -n "$msg" ]] && msg_err "$msg" ;;
        warn) [[ -n "$msg" ]] && msg_warn "$msg" ;;
    esac
}

# ── Progress Bar ──
progress_bar() {
    local current="$1" total="$2" label="${3:-}" w
    w=$(term_width)
    local bar_w=$((w - 30))
    [[ "$bar_w" -lt 10 ]] && bar_w=10
    local pct=0
    [[ "$total" -gt 0 ]] && pct=$(( current * 100 / total ))
    local filled=$(( pct * bar_w / 100 ))
    local empty=$(( bar_w - filled ))
    printf "\r  ${C}[${G}%*s${DIM}%*s${C}]${RESET} %3d%% %s " \
        "$filled" "" "$empty" "" "$pct" "$label" | tr ' ' '█' | head -c "$w"
    # Fix: manual bar drawing
    printf "\r  ${C}[${RESET}"
    printf "${G}%0.s█" $(seq 1 $filled 2>/dev/null)
    [[ "$empty" -gt 0 ]] && printf "${DIM}%0.s░" $(seq 1 $empty 2>/dev/null)
    printf "${C}]${RESET} %3d%% %s " "$pct" "$label"
}

progress_done() {
    printf "\n"
}

# ── Step Counter ──
_STEP_CURRENT=0
_STEP_TOTAL=0

step_init() {
    _STEP_TOTAL="$1"
    _STEP_CURRENT=0
}

step() {
    _STEP_CURRENT=$(( _STEP_CURRENT + 1 ))
    local label="$1"
    echo -e "\n${C}${BOLD}[${_STEP_CURRENT}/${_STEP_TOTAL}]${RESET} ${BOLD}${label}${RESET}"
}

# ── Menu ──
show_menu() {
    local title="$1"
    shift
    local options=("$@")
    echo ""
    draw_box "$title" "$C"
    local i=0
    for opt in "${options[@]}"; do
        local key="${opt%%:*}"
        local label="${opt#*:}"
        draw_box_line "  ${C}${BOLD}${key}${RESET}  ${BOX_ARROW}  ${label}"
        (( i++ ))
    done
    draw_box_end "$C"
    echo ""
}

read_choice() {
    local prompt="${1:-Choice}"
    local default="${2:-}"
    if [[ -n "$default" ]]; then
        printf "  ${C}${prompt}${RESET} ${DIM}[${default}]${RESET}: " >&2
    else
        printf "  ${C}${prompt}${RESET}: " >&2
    fi
    local choice
    read -r choice
    # Strip carriage return (MSYS2/mintty sends \r\n)
    choice="${choice//$'\r'/}"
    echo "${choice:-$default}"
}

# ── Confirm ──
confirm() {
    local msg="${1:-Are you sure?}" default="${2:-n}"
    local hint="y/N"
    [[ "$default" == "y" ]] && hint="Y/n"
    printf "  ${Y}${BOX_WARN}${RESET} %s ${DIM}[%s]${RESET}: " "$msg" "$hint" >&2
    local answer
    read -r answer
    answer="${answer//$'\r'/}"
    answer="${answer:-$default}"
    [[ "${answer,,}" == "y" || "${answer,,}" == "yes" ]]
}

# ── Destructive Confirm ──
confirm_destructive() {
    local action="$1" keyword="${2:-CONFIRM}"
    echo ""
    msg_warn "This will ${R}${BOLD}${action}${RESET}"
    printf "  Type ${R}${BOLD}%s${RESET} to proceed: " "$keyword"
    local answer
    read -r answer
    answer="${answer//$'\r'/}"
    [[ "$answer" == "$keyword" ]]
}

# ── Status Line ──
status_line() {
    local key="$1" value="$2" status="${3:-}"
    local color=""
    case "$status" in
        ok)   color="$G" ;;
        err)  color="$R" ;;
        warn) color="$Y" ;;
        info) color="$C" ;;
        *)    color="$W" ;;
    esac
    printf "  %-20s %s%s%s\n" "$key" "$color" "$value" "$RESET"
}

# ── Table ──
table_header() {
    local w; w=$(term_width)
    printf "  ${BOLD}${DIM}"
    printf "%-*s" "$@"
    printf "${RESET}\n"
    hr
}

table_row() {
    printf "  "
    printf "%-*s" "$@"
    printf "\n"
}

# ── Countdown ──
countdown() {
    local secs="$1" msg="${2:-Starting in}"
    for (( i=secs; i>0; i-- )); do
        printf "\r  ${DIM}%s %d...${RESET} " "$msg" "$i"
        sleep 1
    done
    printf "\r%*s\r" "$(term_width)" ""
}

# ── Pause ──
pause() {
    local msg="${1:-Press Enter to continue...}"
    printf "\n  ${DIM}%s${RESET}" "$msg"
    read -r
}
