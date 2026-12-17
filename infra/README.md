# Docker Compose và Jenkins

## Chạy trên máy local hoặc server

Chạy từ thư mục gốc repository. Tạo `.env` từ `.env.example`, điền mật khẩu PostgreSQL và MinIO trước khi khởi động.

```bash
cp .env.example .env
# Điền POSTGRES_PASSWORD và MINIO_ROOT_PASSWORD trong .env
docker compose --env-file .env -f infra/docker-compose.yml up -d --build --wait
curl http://localhost:8000/health
```

Compose chạy API tối thiểu, PostgreSQL có pgvector, Redis và MinIO. API mặc định mở cổng 8000; các cổng hạ tầng chỉ lắng nghe trên `127.0.0.1`. Có thể đổi cổng bằng các biến trong `.env`. Dữ liệu của PostgreSQL, Redis và MinIO được giữ trong Docker volumes.

Để chạy bài kiểm tra hạ tầng trong container trên cùng mạng Compose:

```bash
docker compose --env-file .env -f infra/docker-compose.yml build test
docker compose --env-file .env -f infra/docker-compose.yml run --rm test
```

Container test chạy Ruff và pytest. Các bài test xác nhận phép tính vector trong PostgreSQL, ghi đọc Redis và truy cập MinIO bằng tài khoản đã cấu hình. Nếu PostgreSQL volume cũ chưa có extension vector, chạy một lần:

```bash
docker compose --env-file .env -f infra/docker-compose.yml exec postgres sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -v ON_ERROR_STOP=1 -f /docker-entrypoint-initdb.d/init-vector.sql'
```

`docker compose --env-file .env -f infra/docker-compose.yml down` dừng container và giữ các volumes.

## Jenkins trên built-in node

1. Trên Jenkins server, bật ít nhất một executor cho **Built-In Node**. Cài Git, Docker Engine và Docker Compose CLI plugin (`docker compose`); tài khoản chạy Jenkins cần truy cập Docker daemon. Jenkins cần Pipeline và Credentials Binding plugins. Không cần tạo node riêng. Nếu Jenkins vẫn dùng nhãn `master`, đổi `built-in` trong `Jenkinsfile` thành `master`.
2. Tạo Jenkins credential loại **Secret file** có ID `agenthub-env`. Nội dung file dựa trên `.env.example`, với `POSTGRES_PASSWORD` và `MINIO_ROOT_PASSWORD` thực. File này không được commit vào Git.
3. Đẩy nhánh `longt` lên GitHub. Tạo job **Pipeline** với **Pipeline script from SCM**: Git URL `https://github.com/anhduyBA/agenthub.git`, branch `*/longt`, script path `Jenkinsfile`. Chạy **Build Now** lần đầu; pipeline sẽ kiểm tra Git khoảng mỗi 5 phút để chạy khi có commit mới.

Pipeline checkout mã, kiểm tra Compose, build image API và test, khởi động các dịch vụ dữ liệu, chạy Ruff và pytest trong container, sau đó triển khai API và kiểm tra `/health`. Compose project luôn có tên `agenthub`, nên các lần chạy tiếp theo cập nhật cùng bộ container và giữ dữ liệu.

Repository hiện chưa có ứng dụng web, runner hoặc gateway. Pipeline chỉ triển khai API `/health` và ba dịch vụ dữ liệu cho đến khi mã của các thành phần đó được thêm vào.
