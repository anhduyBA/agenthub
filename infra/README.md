# Hạ tầng (Châu)

## Chạy local

Chạy từ thư mục gốc của repo với Docker Compose v2 và Linux containers. Để tùy chỉnh tài khoản, sao chép `.env.example` thành `.env` trước lần chạy đầu tiên. PostgreSQL chỉ khởi tạo tài khoản và database khi tạo volume mới.

```sh
docker compose -f infra/docker-compose.yml up -d --wait --wait-timeout 90
docker compose -f infra/docker-compose.yml ps
```

Cả ba dịch vụ cần báo `healthy`. Trên `127.0.0.1`, PostgreSQL dùng cổng 5432, Redis dùng 6379 và MinIO dùng 9000 với [console ở cổng 9001](http://127.0.0.1:9001).

Volume PostgreSQL mới tự bật pgvector. Nếu volume cũ chưa có extension, chạy lệnh sau một lần.

```sh
docker compose -f infra/docker-compose.yml exec postgres sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -v ON_ERROR_STOP=1 -f /docker-entrypoint-initdb.d/init-vector.sql'
```

Dùng `docker compose -f infra/docker-compose.yml logs --tail 80` để xem lỗi và `docker compose -f infra/docker-compose.yml down` để dừng dịch vụ, giữ lại dữ liệu.

## Lint và test

Sau khi các dịch vụ sẵn sàng, kích hoạt môi trường ảo Python 3.12 rồi chạy ở thư mục gốc.

```sh
python -m pip install -r requirements-dev.txt
ruff check .
ruff format --check .
python -m pytest -q
```

Các bài test kiểm tra phép tính khoảng cách vector trong PostgreSQL, ghi đọc một khóa Redis tạm và xác thực để liệt kê bucket MinIO.
