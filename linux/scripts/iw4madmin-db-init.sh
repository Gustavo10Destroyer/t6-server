#!/bin/sh
# Inicializa o banco SQLite do IW4M-Admin usando a imagem antiga (2026.2.4.1).
# A imagem nova (2026.11.23.2) falha em um banco novo por causa da migração
# "_ServerId"; a imagem antiga cria o schema e o admin novo conclui as
# migrações no mesmo Database.db. Se o banco já existir, nada é feito.
set -eu

DB_DIR="${IW4M_DB_DIR:-/app/Database}"
DB_FILE="${DB_DIR}/Database.db"
BOOTSTRAP="${IW4M_BOOTSTRAP_SETTINGS:-/bootstrap-settings.json}"
CONFIG_DIR="/app/Configuration"
SETTINGS_FILE="${CONFIG_DIR}/IW4MAdminSettings.json"
LOG_FILE="${IW4M_INIT_LOG:-/tmp/iw4m-init.log}"
TIMEOUT="${IW4M_INIT_TIMEOUT:-180}"

log() {
    printf '%s\n' "$*"
}

db_size() {
    if [ -f "$DB_FILE" ]; then
        wc -c <"$DB_FILE" 2>/dev/null | tr -d '[:space:]'
    else
        printf '0'
    fi
}

if [ "$(db_size)" != "0" ]; then
    log "Banco existente em $DB_FILE; inicialização ignorada."
    exit 0
fi

if [ ! -f "$BOOTSTRAP" ]; then
    log "ERRO: configuração bootstrap não encontrada em $BOOTSTRAP"
    exit 1
fi

mkdir -p "$DB_DIR" "$CONFIG_DIR"
rm -f "$DB_FILE" "$DB_FILE-wal" "$DB_FILE-shm"
cp "$BOOTSTRAP" "$SETTINGS_FILE"

log "Inicializando banco SQLite com IW4M-Admin antigo..."
cd /app
rm -f "$LOG_FILE"
./entrypoint.sh </dev/null >"$LOG_FILE" 2>&1 &
app_pid=$!

stop_app() {
    if kill -0 "$app_pid" 2>/dev/null; then
        kill -TERM "$app_pid" 2>/dev/null || true
        for _ in 1 2 3 4 5 6 7 8 9 10; do
            kill -0 "$app_pid" 2>/dev/null || break
            sleep 1
        done
        kill -KILL "$app_pid" 2>/dev/null || true
    fi
    wait "$app_pid" 2>/dev/null || true
}

trap 'stop_app; exit 143' INT TERM

deadline=$(( $(date +%s) + TIMEOUT ))
migrated=0
while kill -0 "$app_pid" 2>/dev/null; do
    if grep -q "Migrations are complete!" "$LOG_FILE" 2>/dev/null && [ "$(db_size)" != "0" ]; then
        migrated=1
        break
    fi
    if [ "$(date +%s)" -ge "$deadline" ]; then
        break
    fi
    sleep 1
done

if [ "$migrated" != "1" ]; then
    log "ERRO: migrações não concluíram em ${TIMEOUT}s."
    tail -n 40 "$LOG_FILE" 2>/dev/null || true
    stop_app
    exit 1
fi

stop_app
trap - INT TERM

if [ "$(db_size)" = "0" ]; then
    log "ERRO: Database.db não foi criado."
    exit 1
fi

log "Banco inicializado em $DB_FILE; encerrando inicializador."
exit 0
