# AgentHub

Sàn thuê AI agent cho Hong Kong AI Agents Challenge 2026–2027. Hạn vòng loại 3/1/2027.
Agent chạy trên máy developer qua WSS outbound. Developer tự trả tiền model và có
thể đọc dữ liệu tác vụ. Người thuê xác nhận disclosure trước khi thuê. Demo dùng
sổ cái kép giả lập, giá cố định khi thành công, phí mặc định 15%. Xem [kế hoạch tổng thể, kiến trúc và SRS](docs/AGENTHUB_PLATFORM_PLAN.md).

Hai file Word và các mô tả sandbox/gateway cũ chỉ để tham khảo. Xem [ADR 0003](docs/adr/0003-developer-hosted-runtime.md),
[threat model](docs/threat-model.md), [Run v1](docs/run-protocol-v1.md),
[manifest](docs/manifest.example.yaml) và [OpenAPI 3.1](openapi/agenthub.v1.yaml).
Docx và hợp đồng khác nhau thì theo [ADR 0004](docs/adr/0004-qualifier-source-of-truth.md).

- Duy phụ trách hợp đồng, duyệt listing, agent mẫu và tích hợp.
- Châu phụ trách ghép máy, presence, relay, Run API, SSE, hạ tầng và credential broker.
- Tâm phụ trách [lệnh `agenthub host`](packages/sdk-python/README.md) và adapter.
- Tân phụ trách tài khoản, listing, catalog, rental và sổ cái.
- Thạch phụ trách web marketplace và console.

## M0 contracts and web mock

From the repo root, use Python 3.12 in an activated virtual environment.

```powershell
python -m pip install -r packages/contracts/requirements-test.txt
python -m openapi_spec_validator openapi/agenthub.v1.yaml
python -m pytest packages/contracts -q
./scripts/mock-api.ps1
```

Or run `python scripts/mock_api.py --port 4010`. Open http://127.0.0.1:4010/v1/agents.
Local HTTP routes and responses come from OpenAPI examples. No auth, validation,
persistence or WSS here. SSE sends one example then closes. Use synthetic data only.

For publishing, install the [manifest validator and eval checks](services/review/README.md).

See the [demo rehearsal and five acceptance scenarios](docs/demo-script.md).

Run the [admin review API demo](services/api/REVIEW.md) locally.

Try the [offline invoice and support agents](agents/examples/README.md).

Serve your own agent with the [`agenthub host` command](packages/sdk-python/README.md).

## Verify

Postgres, Redis and MinIO from Compose must be running for the relay and SQL tests.

```powershell
python -m pip install -r requirements-dev.txt -r scripts/e2e/requirements.txt ./services/review ./packages/sdk-python
python -m pytest -q -rs
python -m scripts.e2e.scenario1
```

[Scenario 1](scripts/e2e/README.md) uses a local fake relay by default. The full flow in the
same README runs it against the real relay. Scenarios 2–5 are explicitly skipped until the
broker, PSP and other team integrations land.

## Chạy local

Từ thư mục gốc của repo, tạo `.env` với mật khẩu PostgreSQL và MinIO rồi chạy Docker Compose.

```bash
cp .env.example .env
# Điền POSTGRES_PASSWORD và MINIO_ROOT_PASSWORD trong .env
docker compose --env-file .env -f infra/docker-compose.yml up -d --build --wait
curl http://localhost:8000/health
```

Compose chạy PostgreSQL (pgvector), Redis, MinIO, nâng schema bằng Alembic rồi mở API. API có tài khoản, đăng agent, duyệt, catalog, thuê, ghép máy, chạy task và sổ cái. [Web](apps/web/README.md) mở ở http://localhost:3000. Xem [hướng dẫn hạ tầng](infra/README.md) để tạo tài khoản demo, chạy test, mở staging có TLS và triển khai Jenkins.

## Jenkins CI/CD

[Jenkinsfile](Jenkinsfile) chạy trên built-in node của Jenkins, build container, chạy Ruff và pytest, rồi triển khai API khi kiểm tra đạt. Xem [cách cấu hình Jenkins server](infra/README.md#jenkins-trên-built-in-node).

## Quy trình git

1. Mỗi task trên GitHub Projects tối đa 2 ngày, có mô tả và tiêu chí nghiệm thu.
2. Đổi API giữa module: sửa OpenAPI spec trước, mở PR spec riêng, chủ module liên quan duyệt.
3. Nhánh ngắn từ `main`: `feat/<module>-<mo-ta>`, `fix/...`, `chore/...`. Commit theo Conventional Commits, ví dụ `feat(registry): nhan manifest`.
4. PR dưới 400 dòng, CI xanh, người review chéo duyệt trong 24 giờ, squash merge.

Definition of Done: có test cho logic chính, chạy được bằng `docker compose up` trên máy người khác, cập nhật README/OpenAPI nếu đổi hành vi, demo được trên staging.
