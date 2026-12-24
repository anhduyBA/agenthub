# Developer Host: Local Process Adapter

Adapter nội bộ cho `agenthub host`: chạy một agent local bằng một tiến trình trên máy developer. Mỗi run gửi đúng một JSON object vào stdin, nhận một JSON object từ stdout; stderr dành cho log. Package chưa có lệnh Host CLI hoặc kết nối relay.

## Chạy thử offline

Từ `packages/sdk-python`, dùng Python 3.9+:

```bash
python3 -m unittest discover -s tests -v
```

Chạy agent fixture mà không cần model API:

```python
import sys
from pathlib import Path
from agenthub_host import LocalProcessAdapter, LocalRunRequest

fixture = Path("tests/fixtures/agent.py").resolve()
run = LocalProcessAdapter().start(LocalRunRequest(
    run_id="demo-1",
    command=[sys.executable, str(fixture)],
    agent_dir=fixture.parent,
    input={"value": "xin chào"},
    timeout_seconds=5,
))
result = run.wait()
print(result.status, result.output)
```

`start()` trả về handle để gọi `wait(timeout=...)` hoặc `cancel()`. Timeout của `wait()` chỉ giới hạn thời gian chờ của caller; `timeout_seconds` trong request mới là giới hạn chạy agent. `cancel()` gọi nhiều lần hoặc sau khi run đã xong đều an toàn.

## Hợp đồng nội bộ

- `command` là argv do cấu hình agent local cung cấp; adapter không chạy qua shell.
- `input` phải là JSON object; stdout phải chứa đúng một JSON object UTF-8. Exit code khác 0 hoặc output sai đều là run thất bại.
- Mỗi run có `AGENTHUB_RUN_ID`, `AGENTHUB_WORK_DIR` và `TMPDIR`/`TMP`/`TEMP` trỏ tới thư mục tạm riêng. Thư mục được xóa sau khi có kết quả, kể cả khi timeout, cancel hoặc lỗi.
- `environment` chỉ chứa các biến mà developer chủ động cấp cho agent, ví dụ key model của chính họ. Adapter không tự đưa toàn bộ môi trường của Host vào agent, không dùng Model Gateway token cũ và không ghi secret vào log.
- Giới hạn stdout và stderr hiện là 1 MiB mỗi luồng; chỉ giữ 64 KiB cuối của stderr trong kết quả. Vượt giới hạn sẽ dừng run. Đây là giá trị nội bộ, cần đối chiếu Run protocol v1 trước khi công bố thành contract.
- Trạng thái và mã lỗi trong `LocalRunResult` là nội bộ, chưa phải trạng thái/mã lỗi trên relay. Host CLI sẽ map chúng sau khi Run protocol v1 được chốt.

Agent chạy với quyền của tài khoản developer. Thư mục tạm **không phải sandbox bảo mật**. Timeout và cancel dừng process group trên macOS/Linux; Windows dùng `taskkill /T /F`, cần được kiểm chứng trên Windows trước khi công bố hỗ trợ đầy đủ.
