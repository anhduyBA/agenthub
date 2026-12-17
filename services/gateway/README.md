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

## Kiểm tra luồng chat vòng loại

```bash
python -m pytest -q
```

Bộ test nạp client LLM từ hai agent mẫu, gửi request qua ứng dụng Gateway và dùng một upstream giả lập theo định dạng proxy LiteLLM. Test đối chiếu token run/eval, quyền gọi model, phản hồi chat và số token đã lưu trong SQLite. Nếu upstream thiếu usage, journal giữ lời gọi ở trạng thái chờ đối soát với hai trường token là NULL.

`create_app` nhận ba thành phần để chạy thử độc lập gồm bảng token thử nghiệm theo dấu SHA-256, HTTP client trỏ tới proxy và SQLite journal. Test chạy bằng token mẫu và dữ liệu mẫu trong thư mục tạm. Khi chạy `app.main:app` theo hướng dẫn ở trên, health check hoạt động và chat trả 503 cho tới khi ứng dụng được cấp đủ ba thành phần. Tích hợp staging cần bên cấp token thật, proxy có cấu hình provider và giao diện gửi UsageEvent đã thống nhất với Billing.
