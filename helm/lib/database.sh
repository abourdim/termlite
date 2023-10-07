#!/usr/bin/env bash
# ═══════════════════════════════════════════════════════════════════
# TermLite — Database Management
# ═══════════════════════════════════════════════════════════════════
[[ -n "${_DATABASE_LOADED:-}" ]] && return 0
_DATABASE_LOADED=1

db_status() {
    msg_bold "Database Status"
    if [[ ! -f "$TERMLITE_DB" ]]; then
        msg_warn "Database not found: $TERMLITE_DB"
        return 1
    fi
    local size; size=$(file_size_human "$TERMLITE_DB")
    local age; age=$(file_age_seconds "$TERMLITE_DB")
    status_line "Location" "$TERMLITE_DB"
    status_line "Size" "$size"
    status_line "Modified" "${age}s ago"
    local vpy; vpy=$(venv_python)
    if [[ -f "$vpy" ]] || command -v "$vpy" &>/dev/null; then
        local counts
        counts=$("$vpy" -c "
import sqlite3
conn = sqlite3.connect('$TERMLITE_DB')
c = conn.cursor()
tables = c.execute(\"SELECT name FROM sqlite_master WHERE type='table'\").fetchall()
for t in tables:
    n = c.execute(f'SELECT COUNT(*) FROM {t[0]}').fetchone()[0]
    print(f'{t[0]}:{n}')
conn.close()
" 2>/dev/null)
        echo ""
        msg_bold "Tables"
        while IFS=: read -r tbl cnt; do
            status_line "  $tbl" "$cnt rows"
        done <<< "$counts"
    fi
}

db_backup() {
    if [[ ! -f "$TERMLITE_DB" ]]; then
        msg_err "No database to back up"
        return 1
    fi
    local backup_dir="$TERMLITE_DATA_DIR/backups"
    ensure_dir "$backup_dir"
    local backup_file="$backup_dir/termlite-$(timestamp).db"
    cp "$TERMLITE_DB" "$backup_file"
    msg_ok "Backup saved: $backup_file ($(file_size_human "$backup_file"))"
}

db_restore() {
    local backup_dir="$TERMLITE_DATA_DIR/backups"
    if [[ ! -d "$backup_dir" ]]; then
        msg_err "No backups found"
        return 1
    fi
    msg_bold "Available backups:"
    local i=0
    local -a backups
    while IFS= read -r f; do
        backups+=("$f")
        local fname; fname=$(basename "$f")
        local fsize; fsize=$(file_size_human "$f")
        echo "  ${C}$i${RESET}  $fname  ($fsize)"
        (( i++ ))
    done < <(ls -t "$backup_dir"/termlite-*.db 2>/dev/null)
    if [[ ${#backups[@]} -eq 0 ]]; then
        msg_err "No backups found"
        return 1
    fi
    local choice; choice=$(read_choice "Restore which backup?" "0")
    if [[ "$choice" =~ ^[0-9]+$ && "$choice" -lt ${#backups[@]} ]]; then
        if confirm "Restore ${backups[$choice]}? Current DB will be overwritten."; then
            db_backup  # backup current first
            cp "${backups[$choice]}" "$TERMLITE_DB"
            msg_ok "Restored from: $(basename "${backups[$choice]}")"
        fi
    fi
}

db_migrate() {
    msg "Running migrations..."
    local vpy; vpy=$(venv_python)
    # For now, migrations are embedded. Alembic comes in Phase 1.
    "$vpy" -c "
import sqlite3
conn = sqlite3.connect('$TERMLITE_DB')
c = conn.cursor()
# Add migration logic here as schema evolves
ver = c.execute('SELECT MAX(version) FROM schema_version').fetchone()[0] or 0
print(f'Current schema version: {ver}')
conn.close()
" 2>/dev/null
    msg_ok "Migrations complete"
}

db_purge() {
    if ! confirm_destructive "purge all metric and log data (sessions preserved)" "PURGE"; then
        return 0
    fi
    local vpy; vpy=$(venv_python)
    "$vpy" -c "
import sqlite3
conn = sqlite3.connect('$TERMLITE_DB')
c = conn.cursor()
c.execute('DELETE FROM metrics')
c.execute('DELETE FROM audit_log')
conn.commit()
print('Purged metrics and audit_log')
conn.close()
" 2>/dev/null
    msg_ok "Old data purged"
}

db_reset() {
    if ! confirm_destructive "delete the entire database and recreate" "RESET"; then
        return 0
    fi
    db_backup
    rm -f "$TERMLITE_DB"
    init_database
    msg_ok "Database reset complete"
}

db_export_sessions() {
    local out="$TERMLITE_DATA_DIR/sessions-export-$(timestamp).json"
    local vpy; vpy=$(venv_python)
    "$vpy" -c "
import sqlite3, json
conn = sqlite3.connect('$TERMLITE_DB')
conn.row_factory = sqlite3.Row
rows = conn.execute('SELECT * FROM sessions').fetchall()
data = [dict(r) for r in rows]
with open('$out', 'w') as f:
    json.dump(data, f, indent=2)
print(f'Exported {len(data)} sessions')
conn.close()
" 2>/dev/null
    msg_ok "Exported to: $out"
}

db_import_sessions() {
    local file="$1"
    if [[ -z "$file" || ! -f "$file" ]]; then
        msg_err "Provide a JSON file to import"
        return 1
    fi
    local vpy; vpy=$(venv_python)
    "$vpy" -c "
import sqlite3, json
with open('$file') as f:
    data = json.load(f)
conn = sqlite3.connect('$TERMLITE_DB')
c = conn.cursor()
count = 0
for s in data:
    c.execute('INSERT INTO sessions (name,host,port,username,auth_type,protocol) VALUES (?,?,?,?,?,?)',
        (s.get('name',''), s.get('host',''), s.get('port',22), s.get('username',''), s.get('auth_type','password'), s.get('protocol','ssh')))
    count += 1
conn.commit()
print(f'Imported {count} sessions')
conn.close()
" 2>/dev/null
    msg_ok "Import complete"
}

db_menu() {
    show_menu "Database" \
        "a:Status" \
        "b:Migrate" \
        "c:Backup" \
        "d:Restore" \
        "e:Export sessions (JSON)" \
        "f:Import sessions (JSON)" \
        "g:Purge old data" \
        "h:Reset (destructive)" \
        "q:Back"
    local choice; choice=$(read_choice "Choose")
    case "$choice" in
        a|1) db_status ;;
        b|2) db_migrate ;;
        c|3) db_backup ;;
        d|4) db_restore ;;
        e|5) db_export_sessions ;;
        f|6) printf "  File path: "; read -r fp; fp="${fp//$'\r'/}"; db_import_sessions "$fp" ;;
        g|7) db_purge ;;
        h|8) db_reset ;;
        q) return ;;
    esac
    pause
}
