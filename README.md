# AgentHub

Nền tảng trung gian để developer đăng AI agent và end user thuê agent theo tác vụ hoặc thời gian. Thiết kế mới đề xuất agent, model và connector chạy trên máy/VM của developer; AgentHub vận hành marketplace, kết nối, cấp quyền, thanh toán qua đối tác và chia doanh thu. Xem [kế hoạch tổng thể, kiến trúc và SRS](docs/AGENTHUB_PLATFORM_PLAN.md).

Dự án dự thi **Hong Kong AI Agents Challenge 2026–2027**. Hạn nộp hồ sơ vòng loại: **3/1/2027**.

Hai file `.docx` trong `docs/` và `docs/manifest.example.yaml` mô tả phương án cũ, nơi nền tảng tự host agent. Kế hoạch Markdown mới là bản đề xuất để nhóm 4 developer chốt trước khi tiếp tục triển khai.

## Cấu trúc repo

```
agenthub/
  apps/web/             # marketplace + dev/end-user console
  services/api/         # FastAPI modular monolith (control plane)
  services/runner/      # đề xuất: dispatch + relay tới Developer Host
  services/gateway/     # đề xuất: connector credential broker
  packages/sdk-python/  # đề xuất: SDK/CLI + Developer Host
  agents/examples/      # agent mẫu
  infra/                # Docker Compose, Jenkins, triển khai
  docs/adr/             # quyết định kiến trúc
```

## Tình trạng hiện tại

Repository mới chạy API `/health`, PostgreSQL/pgvector, Redis, MinIO và các bài test hạ tầng. Marketplace, thanh toán, Developer Host, relay và connector chưa được xây dựng. [Bốn module lớn, người phụ trách và lộ trình](docs/AGENTHUB_PLATFORM_PLAN.md#7-kế-hoạch-triển-khai-theo-giai-đoạn) nằm trong bản kế hoạch.

## Chạy local

Từ thư mục gốc của repo, tạo `.env` với mật khẩu PostgreSQL và MinIO rồi chạy Docker Compose.

```bash
cp .env.example .env
# Điền POSTGRES_PASSWORD và MINIO_ROOT_PASSWORD trong .env
docker compose --env-file .env -f infra/docker-compose.yml up -d --build --wait
curl http://localhost:8000/health
```

Compose chạy PostgreSQL (pgvector), Redis, MinIO và API FastAPI tối thiểu. API hiện chỉ có `/health`; web, runner và gateway chưa có mã chạy. Xem [hướng dẫn hạ tầng](infra/README.md) để chạy test và triển khai Jenkins.

## Jenkins CI/CD

[Jenkinsfile](Jenkinsfile) chạy trên built-in node của Jenkins, build container, chạy Ruff và pytest, rồi triển khai API khi kiểm tra đạt. Xem [cách cấu hình Jenkins server](infra/README.md#jenkins-trên-built-in-node).

## Quy trình git

1. Mỗi task trên GitHub Projects tối đa 2 ngày, có mô tả và tiêu chí nghiệm thu.
2. Đổi API giữa module: sửa OpenAPI spec trước, mở PR spec riêng, chủ module liên quan duyệt.
3. Nhánh ngắn từ `main`: `feat/<module>-<mo-ta>`, `fix/...`, `chore/...`. Commit theo Conventional Commits, ví dụ `feat(registry): nhan manifest`.
4. PR dưới 400 dòng, CI xanh, người review chéo duyệt trong 24 giờ, squash merge.

Definition of Done: có test cho logic chính, chạy được bằng `docker compose up` trên máy người khác, cập nhật README/OpenAPI nếu đổi hành vi, demo được trên staging.
