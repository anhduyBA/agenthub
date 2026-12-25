# Docker Compose và Jenkins

## Chạy trên máy local hoặc server

Chạy từ thư mục gốc repository. Tạo `.env` từ `.env.example`, điền mật khẩu PostgreSQL và MinIO trước khi khởi động.

```bash
cp .env.example .env
# Điền POSTGRES_PASSWORD và MINIO_ROOT_PASSWORD trong .env
docker compose --env-file .env -f infra/docker-compose.yml up -d --build --wait
curl http://localhost:8000/health
```

Compose chạy PostgreSQL có pgvector, Redis và MinIO, nâng schema bằng service `migrate`, rồi mới mở API. Migration lỗi thì API không khởi động. API mặc định mở cổng 8000; các cổng hạ tầng chỉ lắng nghe trên `127.0.0.1`. [Web](../apps/web/README.md) mở ở http://localhost:3000. Có thể đổi cổng bằng các biến trong `.env`. Dữ liệu của PostgreSQL, Redis và MinIO được giữ trong Docker volumes.

Tạo 3 tài khoản demo (chạy lại không tạo trùng). Máy chủ công khai phải thêm `-e AGENTHUB_SEED_PASSWORD_ADMIN='<mat-khau-khac>'` và
`-e AGENTHUB_SEED_PASSWORD_DEVELOPER='<mat-khau-khac>'`, vì giám khảo chỉ nên có mật khẩu người thuê:

```bash
docker compose --env-file .env -f infra/docker-compose.yml exec -e AGENTHUB_SEED_PASSWORD='<mat-khau>' api python -m app.modules.identity.seed
```

API phải chạy đúng một worker vì relay giữ các kết nối WSS trong bộ nhớ. Khởi động lại API sẽ kết thúc các run đang mở và nhả tiền, nên không deploy lúc đang quay demo.

## Staging có TLS

Máy developer chỉ được nối tới máy chủ ở xa qua `https`/`wss`. Trên VM có IP công khai:

1. Trỏ bản ghi A của tên miền về VM, mở cổng 80 và 443.
2. Trong `.env` đặt `AGENTHUB_DOMAIN=<ten-mien>`. File staging tự giới hạn cổng 8000 trong `127.0.0.1`.
3. Chạy lệnh dưới. Caddy tự xin và gia hạn chứng chỉ.

```bash
docker compose --env-file .env -f infra/docker-compose.yml -f infra/docker-compose.staging.yml up -d --build --wait
curl https://<ten-mien>/health
```

Sau đó chạy [luồng đầy đủ](../scripts/e2e/README.md) với `--remote-host`, máy developer ở mạng khác. Bước này đã thử giữa hai mạng Docker tách biệt với CA nội bộ của Caddy, chưa thử trên VM công khai. Jenkins cũng deploy kèm Caddy khi credential `agenthub-env` có `AGENTHUB_DOMAIN`.

## Sao lưu và khôi phục

`backup.sh` sao lưu PostgreSQL. Redis chỉ giữ trạng thái online nên không cần sao lưu, MinIO chưa được ứng dụng dùng tới.

```bash
infra/backup.sh backup  /srv/agenthub-backup           # giữ 14 bản mới nhất, đổi bằng KEEP
infra/backup.sh verify  /srv/agenthub-backup/<file>    # khôi phục thử vào DB tạm rồi xoá
infra/backup.sh restore /srv/agenthub-backup/<file>    # thay DB đang chạy
```

`verify` và `restore` đều kiểm sổ cái cân trước khi nhận bản sao lưu. `restore` nạp xong mới dừng API, và giữ DB cũ với tên `<db>_before_<giờ>`. Giao dịch sau thời điểm sao lưu chỉ còn trong DB cũ đó.

Trên staging, chạy hằng ngày bằng cron của tài khoản có quyền Docker, và chép file sang một máy khác vì cùng ổ đĩa thì mất VM là mất cả hai:

```cron
0 3 * * * cd /srv/agenthub && ENV_FILE=/srv/agenthub/.env infra/backup.sh backup /srv/agenthub-backup
```

Khi chạy kèm Caddy, đặt thêm `COMPOSE_FILE=infra/docker-compose.yml:infra/docker-compose.staging.yml`.

## Chạy test trong container

Test chạy trên cùng mạng Compose:

```bash
docker compose --env-file .env -f infra/docker-compose.yml build test
docker compose --env-file .env -f infra/docker-compose.yml run --rm test
docker compose --env-file .env -f infra/docker-compose.yml build web-test
docker compose --env-file .env -f infra/docker-compose.yml run --rm --no-deps web-test
```

Container test chạy Ruff và toàn bộ pytest của repo, gồm relay thật trên PostgreSQL và Redis. Test relay tự tạo một DB tạm rồi xoá, không đụng dữ liệu của ứng dụng. Nếu PostgreSQL volume cũ chưa có extension vector, chạy một lần:

```bash
docker compose --env-file .env -f infra/docker-compose.yml exec postgres sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -v ON_ERROR_STOP=1 -f /docker-entrypoint-initdb.d/init-vector.sql'
```

`docker compose --env-file .env -f infra/docker-compose.yml down` dừng container và giữ các volumes.

## Jenkins trên built-in node

1. Trên Jenkins server, bật ít nhất một executor cho **Built-In Node**. Cài Git, Docker Engine và Docker Compose CLI plugin (`docker compose`); tài khoản chạy Jenkins cần truy cập Docker daemon. Jenkins cần plugin Pipeline, Git, Credentials Binding, Plain Credentials và Timestamper. Không cần tạo node riêng. Nếu Jenkins vẫn dùng nhãn `master`, đổi `built-in` trong `Jenkinsfile` thành `master`.
2. Tạo Jenkins credential loại **Secret file** có ID `agenthub-env`. Nội dung file dựa trên `.env.example`, với `POSTGRES_PASSWORD` và `MINIO_ROOT_PASSWORD` thực. File này không được commit vào Git.
3. Đẩy nhánh cần deploy lên GitHub, thường là `main`. Tạo job **Pipeline** với **Pipeline script from SCM**: Git URL `https://github.com/anhduyBA/agenthub.git`, branch `*/main`, script path `Jenkinsfile`. Chạy **Build Now** lần đầu; pipeline sẽ kiểm tra Git khoảng mỗi 5 phút để chạy khi có commit mới.

Pipeline checkout mã, kiểm tra Compose, build image API, web và test, khởi động các dịch vụ dữ liệu, chạy test web, Ruff và pytest trong container, sau đó nâng schema, triển khai API và web rồi kiểm tra `/v1/agents` qua cả hai. Compose project luôn có tên `agenthub`, nên các lần chạy tiếp theo cập nhật cùng bộ container và giữ dữ liệu.

Web mở ở cổng 3000 trên máy chủ. Khi có Caddy, `https://<ten-mien>/` là web, còn `/v1` và `/health` đi thẳng tới API.
