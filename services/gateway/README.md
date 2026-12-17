# Gateway: Model Gateway + Connector Hub (Tâm)

Vòng loại: LiteLLM, đếm token và ghi usage; một connector MCP (Google Drive đọc).

## Chạy Gateway trên máy local

Chạy các lệnh sau từ thư mục `services/gateway` với Python 3.12.

```bash
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements-dev.txt
python -m pytest -q tests/test_health.py
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Mở terminal thứ hai để kiểm tra tiến trình.

```bash
curl -i http://127.0.0.1:8000/health
```

Kết quả mong đợi là HTTP 200 với JSON `{"status":"ok"}`. Endpoint này kiểm tra khả năng phục vụ HTTP của Gateway và chạy được trước khi cấu hình khóa model. Nhấn Ctrl+C ở terminal chạy Uvicorn để dừng.

## Chạy bằng Docker độc lập

Từ cùng thư mục, build image và chạy container trên cổng 8000 sau khi đã dừng Uvicorn local.

```bash
docker build -t agenthub-gateway:local .
docker run --rm -p 127.0.0.1:8000:8000 agenthub-gateway:local
```

Dùng lại lệnh curl ở trên để kiểm tra container. Nhấn Ctrl+C để dừng.
