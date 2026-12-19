# AgentHub Connector Credential Broker

Theo [kế hoạch developer-hosted](https://github.com/anhduyBA/agenthub/blob/5db34e1/docs/AGENTHUB_PLATFORM_PLAN.md),
Gateway giữ quyền connector theo consent và thực hiện thao tác đã được duyệt.
Developer Host chạy agent, model và MCP client. Broker sẽ nhận capability theo
run, kiểm tra grant còn hiệu lực và lấy credential từ kho bí mật phía server.

Bộ khung hiện tại phục vụ `GET /health`. Phản hồi `200 {"status":"ok"}` xác nhận
tiến trình đang phục vụ HTTP. Route thực thi tool và policy cấp quyền sẽ theo
OpenAPI, JSON Schema và hợp đồng run/grant sau khi được duyệt.

## Chạy local

Từ `services/gateway`, dùng Python 3.12.

```bash
python3.12 -m venv .venv
.venv/bin/python -m pip install -r requirements-dev.txt
.venv/bin/python -m pytest -q
.venv/bin/python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Từ terminal khác, chạy `curl -i http://127.0.0.1:8000/health`.

## Kiểm tra container độc lập

```bash
docker build -t agenthub-connector-broker:local .
docker run --rm -p 127.0.0.1:8000:8000 agenthub-connector-broker:local
```

Chạy lại lệnh curl sau khi container khởi động. Nếu Uvicorn local đang chạy,
dừng tiến trình đó trước khi chạy container trên cùng cổng.
