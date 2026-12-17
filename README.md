# AgentHub

Nền tảng thuê và cho thuê AI agent. Dev đẩy agent lên, nền tảng host agent trong sandbox, cấp sẵn model và connector, giữ tiền của khách (escrow) và chia doanh thu cho dev.

Dự án dự thi **Hong Kong AI Agents Challenge 2026–2027**. Hạn nộp hồ sơ vòng loại: **3/1/2027**.

Tài liệu thiết kế đầy đủ: `docs/AgentHub - Thiet ke he thong va chia viec.docx`. Bảng chia việc riêng: `docs/AgentHub - Chia viec theo module.docx`.

## Cấu trúc repo

```
agenthub/
  apps/web/             # Next.js: marketplace + dev console          (Thạch)
  services/api/         # FastAPI modular monolith (control plane)     (Tân, Thạch)
  services/runner/      # orchestrator + sandbox runtime               (Châu)
  services/gateway/     # model gateway + connector hub (MCP)          (Tâm)
  packages/sdk-python/  # SDK + CLI cho dev: agenthub push             (Tâm)
  agents/examples/      # agent mẫu                                    (Duy)
  infra/                # docker-compose, terraform                   (Châu)
  docs/adr/             # quyết định kiến trúc                         (Duy)
```

## Chia việc theo module

| Module | Phụ trách | Review | Thư mục |
| --- | --- | --- | --- |
| Identity & Org | Tân | Thạch | `services/api/app/modules/identity` |
| Agent Registry | Tân | Tâm | `services/api/app/modules/registry` |
| Rental & Contract | Tân | Châu | `services/api/app/modules/rental` |
| Billing & Usage | Tân | Duy | `services/api/app/modules/billing` |
| Catalog & Search | Thạch | Tân | `services/api/app/modules/catalog` |
| Orchestrator | Châu | Tân | `services/runner` |
| Sandbox Runtime | Châu | Tâm | `services/runner` |
| Observability & Trust | Châu | Duy | `infra`, dùng chung |
| Model Gateway | Tâm | Châu | `services/gateway` |
| Connector Hub (MCP) | Tâm | Tân | `services/gateway` |
| Review & Eval | Duy | Tâm | `services/runner`, `services/api` |
| Agent mẫu | Duy | Tâm | `agents/examples` |
| SDK + CLI | Tâm | Thạch | `packages/sdk-python` |
| Web app | Thạch | Tân | `apps/web` |
| Tích hợp end-to-end, demo | Duy | Cả nhóm | `tests/e2e` |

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
