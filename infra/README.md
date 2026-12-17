# Hạ tầng local của AgentHub

## Khởi động lần đầu

Mở Docker Desktop ở chế độ Linux containers hoặc khởi động Docker Engine trên Linux. Dùng Docker Compose có hỗ trợ [`include`](https://docs.docker.com/reference/compose-file/include/). Chạy các lệnh bên dưới từ thư mục gốc của repo.

1. Nếu muốn đổi cổng hoặc tài khoản, sao chép `.env.example` thành `.env` rồi sửa trước khi khởi động. Cấu hình mặc định chạy được ngay. Ba dịch vụ này dùng được khi các khóa API model để trống.
2. Chạy `docker compose config --quiet` để kiểm tra cú pháp.
3. Chạy `docker compose up -d --wait --wait-timeout 90`. Docker tải image, tạo mạng và volume rồi chạy dịch vụ ở chế độ nền. Lệnh đợi tối đa 90 giây cho các dịch vụ sẵn sàng.
4. Chạy `docker compose ps` và xem cột `STATUS`. Cả ba dịch vụ cần báo `healthy`.

File [compose.yaml](../compose.yaml) ở gốc repo đọc biến từ `.env` và nạp [cấu hình dịch vụ](docker-compose.yml). Tên project `infra` giúp dùng lại các volume đã tạo ở phiên bản cũ.

## Địa chỉ kết nối

| Dịch vụ | Từ máy lập trình | Từ container cùng mạng Compose | Volume |
| --- | --- | --- | --- |
| PostgreSQL 16 + pgvector | `127.0.0.1:5432` | `postgres:5432` | `pgdata` |
| Redis 7 | `127.0.0.1:6379` | `redis:6379` | `redisdata` |
| MinIO API | `127.0.0.1:9000` | `minio:9000` | `miniodata` |
| MinIO Console | [Mở giao diện quản trị](http://127.0.0.1:9001) | `minio:9001` | Dùng chung với MinIO API |

Các cổng chỉ mở trên máy lập trình. Khi gặp `port is already allocated`, đổi `POSTGRES_PORT`, `REDIS_PORT`, `MINIO_API_PORT` hoặc `MINIO_CONSOLE_PORT` trong `.env`, rồi chạy lại lệnh ở bước 3. Ví dụ, đặt `POSTGRES_PORT=15432` để ứng dụng trên máy kết nối tới `127.0.0.1:15432`. Container khác vẫn dùng `postgres:5432`.

Đăng nhập MinIO bằng `MINIO_ROOT_USER` và `MINIO_ROOT_PASSWORD`. Image MinIO dùng bản build của Coolify được cố định theo mã SHA-256 để các máy cùng tải một phiên bản.

## Kiểm tra từ ứng dụng

Healthcheck kiểm tra dịch vụ từ bên trong container. Để kiểm tra cả cổng kết nối và tài khoản từ máy lập trình, dùng môi trường ảo Python 3.12 đã kích hoạt:

```sh
python -m pip install -r requirements-dev.txt
python -m pytest -q tests/test_infra.py
```

Kết quả mong đợi là `3 passed`. Các bài test tính khoảng cách hai vector trong PostgreSQL, ghi và đọc lại một khóa Redis tạm, rồi xác thực để liệt kê bucket MinIO.

## Dữ liệu và xử lý lỗi

- `docker compose logs --tail 80 postgres` xem log của PostgreSQL. Thay `postgres` bằng `redis` hoặc `minio` để kiểm tra dịch vụ khác.
- `docker compose down` dừng và gỡ container, giữ các volume để lần khởi động sau dùng lại. Thêm `-v` sẽ xóa dữ liệu trong các volume của project.
- Redis dùng AOF để ghi các lệnh thay đổi dữ liệu vào volume. PostgreSQL và MinIO lưu dữ liệu trên volume riêng.
- PostgreSQL tạo tài khoản, database và bật pgvector khi khởi tạo volume mới. Nếu đổi mật khẩu trong `.env` sau lần đầu, hãy cập nhật cả tài khoản trong database hoặc dùng lại thông tin đăng nhập ban đầu.

Nếu volume PostgreSQL cũ báo `type "vector" does not exist`, chạy lệnh sau một lần để bật extension trên database đang dùng, rồi chạy lại test.

```sh
docker compose exec postgres sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -v ON_ERROR_STOP=1 -f /docker-entrypoint-initdb.d/init-vector.sql'
```
