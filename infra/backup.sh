#!/usr/bin/env bash
# Sao lưu và khôi phục PostgreSQL, nguồn sự thật duy nhất về run, rental và tiền.
# Redis chỉ giữ trạng thái online, tự có lại khi máy kết nối.
#
#   ENV_FILE=.env infra/backup.sh backup  /srv/backup          # in ra tên file
#   ENV_FILE=.env infra/backup.sh verify  /srv/backup/x.dump   # khôi phục thử vào DB tạm
#   ENV_FILE=.env infra/backup.sh restore /srv/backup/x.dump   # thay DB đang chạy
#
# Stack chạy với tên project khác hoặc nhiều file compose thì đặt COMPOSE_PROJECT_NAME, COMPOSE_FILE.
set -euo pipefail

cd "$(dirname "$0")/.."
export COMPOSE_FILE="${COMPOSE_FILE:-infra/docker-compose.yml}"
KEEP="${KEEP:-14}"

compose() { docker compose --env-file "${ENV_FILE:-.env}" "$@"; }
# Tên user và DB lấy trong container để mật khẩu không đi qua dòng lệnh của máy chủ.
pg() { compose exec -T postgres sh -euc "$1" sh "${@:2}"; }
die() { echo "$*" >&2; exit 1; }

backup() {
    local folder="$1" target
    mkdir -p "$folder"
    target="$folder/agenthub-$(date -u +%Y%m%dT%H%M%SZ).dump"
    partial="$target.partial"
    trap 'rm -f "$partial"' EXIT
    # File chứa dữ liệu khách và hash mật khẩu: chỉ chủ sở hữu được đọc.
    (umask 077 && pg 'pg_dump -Fc -U "$POSTGRES_USER" "$POSTGRES_DB"' >"$partial")
    # Đổi tên sau khi dump xong, nên file .dump luôn là bản đầy đủ.
    pg 'pg_restore --list >/dev/null' <"$partial"
    mv "$partial" "$target"
    find "$folder" -maxdepth 1 -name 'agenthub-*.dump' | sort -r | tail -n "+$((KEEP + 1))" |
        while read -r old; do rm -f "$old"; done
    echo "$target"
}

load() { # Khôi phục file $1 vào DB mới $2 rồi kiểm sổ cái, in ra phiên bản schema.
    pg 'createdb -U "$POSTGRES_USER" "$1"' "$2"
    pg 'pg_restore -U "$POSTGRES_USER" -d "$1" --no-owner --exit-on-error' "$2" <"$1"
    local unbalanced
    unbalanced="$(sql "$2" "SELECT count(*) FROM (SELECT 1 FROM billing.ledger_entries
        GROUP BY transaction_id, currency 
        HAVING sum(CASE side WHEN 'debit' THEN amount_minor ELSE -amount_minor END) <> 0) AS bad")"
    [ "$unbalanced" = 0 ] || die "Bản sao lưu có $unbalanced bút toán không cân"
    sql "$2" "SELECT 'schema=' || (SELECT version_num FROM alembic_version)
        || ' users=' || (SELECT count(*) FROM identity.users)
        || ' rentals=' || (SELECT count(*) FROM rental.rentals)
        || ' runs=' || (SELECT count(*) FROM run.runs)
        || ' ledger=' || (SELECT count(*) FROM billing.ledger_transactions)"
}

sql() { pg 'psql -X -U "$POSTGRES_USER" -d "$1" -v ON_ERROR_STOP=1 -Atc "$2"' "$1" "$2" </dev/null; }
drop() { pg 'dropdb -U "$POSTGRES_USER" --if-exists --force "$1" 2>/dev/null' "$1" </dev/null; }

verify() {
    trial="agenthub_verify_$$"
    trap 'drop "$trial"' EXIT
    load "$1" "$trial"
}

restore() {
    local live old
    live="$(pg 'echo "$POSTGRES_DB"' </dev/null)"
    old="${live}_before_$(date -u +%Y%m%dt%H%M%S)"
    fresh="${live}_restoring"
    # Khôi phục và kiểm xong ở DB bên cạnh rồi mới dừng API, nên file hỏng không gây gián đoạn.
    drop "$fresh"
    trap 'drop "$fresh"' EXIT
    load "$1" "$fresh"
    # Từ đây lỗi thì phải mở lại API trên DB cũ.
    trap 'drop "$fresh"; compose start api' EXIT
    compose stop api
    sql postgres "SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE datname = '$live'" >/dev/null
    # Một lệnh psql -c nhiều câu chạy trong cùng transaction: đổi tên cả hai hoặc không đổi gì.
    sql postgres "ALTER DATABASE \"$live\" RENAME TO \"$old\"; ALTER DATABASE \"$fresh\" RENAME TO \"$live\""
    trap - EXIT
    # Nâng schema nếu bản sao lưu cũ hơn mã đang chạy. API tự kết thúc run dở và nhả tiền.
    compose run --rm --no-deps migrate
    compose up -d --no-deps --wait --wait-timeout 180 api
    echo "Đã khôi phục. DB trước đó giữ ở $old, xoá bằng dropdb khi không cần nữa."
}

case "${1:-}" in
backup | verify | restore)
    [ $# -eq 2 ] || die "Cách dùng: infra/backup.sh $1 <đường dẫn>"
    [ "$1" = backup ] || [ -f "$2" ] || die "Không thấy file $2"
    "$1" "$2"
    ;;
*) die "Cách dùng: infra/backup.sh backup <thư mục> | verify <file> | restore <file>" ;;
esac
