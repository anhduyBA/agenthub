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

## Jenkins CI

Dùng Docker Compose 2.24.4 trở lên để hỗ trợ ghi đè danh sách cổng. Chạy từ thư mục gốc của repo.

```sh
docker compose --env-file .env.example -p agenthub-ci -f infra/docker-compose.yml -f infra/compose.jenkins.yml up -d --build --wait --wait-timeout 180
```

Controller chỉ lắng nghe tại [localhost:8080](http://localhost:8080/) trên máy chủ. Đăng nhập bằng tài khoản `admin`. Lấy mật khẩu khởi tạo trên máy chạy Docker bằng lệnh sau.

```sh
docker exec agenthub-ci-jenkins-1 cat /var/jenkins_home/secrets/agenthub-admin
```

Sau khi đổi mật khẩu trong Jenkins, dùng mật khẩu mới cho những lần đăng nhập sau. Volume `jenkins_home` lưu tài khoản, cấu hình và lịch sử build.

### Chạy và xem kết quả

Job [AgentHub-CI](http://localhost:8080/job/AgentHub-CI/) tự chạy khi khởi tạo. Jenkins kiểm tra nhánh `codex/chau-platform-v2` trên GitHub khoảng mỗi 5 phút và build khi có commit mới. Dùng **Build Now** để chạy ngay. Chọn **Console Output** để xem lỗi Ruff hoặc **Test Result** để xem báo cáo JUnit của pytest.

Controller điều phối job, agent `agenthub-python` lấy code, tạo môi trường Python 3.12 mới, cài `requirements-dev.txt`, kiểm tra lint, định dạng và chạy test. Agent kết nối controller qua WebSocket nội bộ. Các dịch vụ dữ liệu của CI chỉ mở cổng trong mạng Docker của `agenthub-ci`.

Để theo dõi nhánh khác, đặt biến môi trường `AGENTHUB_BRANCH` rồi chạy lại lệnh khởi động. Cấu hình khởi tạo trong `infra/jenkins/bootstrap.groovy` đồng bộ nguồn Git của job mỗi khi controller khởi động. Cơ chế Poll SCM cho phép chạy CI qua localhost mà không cần tên miền hay webhook.

### Kiểm tra và dừng CI

```sh
docker compose --env-file .env.example -p agenthub-ci -f infra/docker-compose.yml -f infra/compose.jenkins.yml logs --tail 60 jenkins agent
docker compose --env-file .env.example -p agenthub-ci -f infra/docker-compose.yml -f infra/compose.jenkins.yml down
```
