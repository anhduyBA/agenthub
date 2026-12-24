# AgentHub Host

Chạy agent của bạn trên máy của bạn và phục vụ người thuê qua AgentHub. Host tự mở kết nối
WSS ra ngoài, không cần mở cổng hay IP cố định. Model, key và chi phí model là của bạn.

## Dùng trong 3 bước

Cần Python 3.11 trở lên. Từ gốc repo:

```bash
python -m pip install ./services/review ./packages/sdk-python
agenthub host login --server https://<ten-mien> --code <ma-ghep>
agenthub host serve --config agents/examples/agenthub.host.toml
```

Mã ghép lấy ở trang developer hoặc `POST /v1/hosts/pairing-codes`, sống 10 phút, dùng một lần.
Dừng bằng Ctrl+C. Agent chỉ được thuê khi digest mà `serve` in ra đã được duyệt cho tài khoản của bạn.

Để chạy hai agent mẫu với model thật, cài thêm `agents/examples/requirements-live.txt`, đặt
`AGENTHUB_MODEL` và `AGENTHUB_MODEL_KEY` trước khi `serve`. Không có model thì đặt `AGENTHUB_FAKE_MODEL=1`.

## File cấu hình

```toml
max_parallel_tasks = 1          # server hiện cũng giới hạn 1 task mỗi máy

[[agents]]
manifest = "my-agent/agenthub.yaml"        # đường dẫn tính từ file cấu hình
command = ["python", "main.py"]            # danh sách tham số, không qua shell
dir = "my-agent"                           # thư mục chạy, mặc định cạnh file cấu hình
env = ["MY_MODEL_KEY"]                     # chỉ tên biến, giá trị đặt ngoài shell
```

`"python"` là Python đang chạy host. Agent chỉ nhận các biến có trong `env`, không nhận token của máy.
Lệnh chạy không bao giờ lấy từ manifest hay từ server.

## Agent cần làm gì

- Đọc một JSON object từ stdin, ghi đúng một JSON object ra stdout, thoát mã 0. Log ghi ra stderr.
- Biến có sẵn: `AGENTHUB_RUN_ID`, `AGENTHUB_DEADLINE_AT` (UTC, theo đồng hồ máy này),
  `AGENTHUB_WORK_DIR` (thư mục tạm riêng, xoá khi xong).
- Muốn báo tiến độ, ghi một dòng ra stderr. Người thuê đọc được dòng này, đừng đưa nội dung tác vụ vào:

```text
AGENTHUB_PROGRESS {"percent": 40, "message": "Reading the invoice"}
```

- Giới hạn: khung kết quả 256 KiB, stderr 1 MiB, tiến độ tối đa một lần mỗi giây.

## Host xử lý sự cố thế nào

| Tình huống | Host làm gì |
|---|---|
| Mất mạng, server khởi động lại, mã 4408 | Dừng agent đang chạy, nối lại sau 1, 2, 4… tối đa 60 giây. Run cũ là `interrupted`, không thu tiền |
| Máy bị thu hồi (4403, HTTP 401/403), có bản khác chạy cùng máy (4409) | Dừng hẳn, báo lý do, mã thoát 1 |
| Server gửi lại `run_id` đã nhận | Bỏ qua. `run_id` được ghi xuống đĩa trước khi accept, giữ 30 ngày |
| Chưa có `run.ack` cho accept | Không mở agent |
| Người thuê huỷ, hết giờ | Dừng cả cây tiến trình. macOS/Linux chờ 5 giây trước khi buộc dừng, Windows dừng ngay |
| Agent lỗi, output sai | Gửi đúng một `run.failed` |
| Đồng hồ máy sai | Không ảnh hưởng, hạn tính theo đồng hồ server |

Log không có token, input hay output. Cần tìm lỗi agent thì thêm `--show-agent-logs`, lúc đó phần
cuối stderr của agent hiện ra và có thể chứa dữ liệu tác vụ.

## Dữ liệu trên máy

`~/.agenthub` (đổi bằng `--home` hoặc `AGENTHUB_HOME`) giữ mã máy và sổ `run_id`. Device token nằm trong
kho khoá của hệ điều hành. Máy không có kho khoá, ví dụ VM Linux không giao diện, thì `login` dừng trước khi
dùng mã ghép và gợi ý `--token-file`: token lưu thành file riêng, quyền 600 trên macOS/Linux.

Thư mục tạm **không phải sandbox**. Agent chạy với quyền của tài khoản bạn, chỉ chạy code bạn tin.
Trên macOS/Linux, nếu chính host bị `kill -9` thì agent đang chạy không bị dừng theo.

## Mã nguồn

| File | Việc |
|---|---|
| `cli.py` | Hai lệnh `login`, `serve` |
| `host.py` | Phiên WSS, heartbeat, nối lại, vòng đời của run |
| `config.py` | Đọc file cấu hình, tính digest |
| `store.py` | Device token, sổ `run_id` (SQLite) |
| `protocol.py` | Kiểm khung hai chiều bằng `packages/contracts` |
| `local_process.py`, `windows_job.py` | Adapter: chạy agent, timeout, huỷ, dọn tiến trình |

Test: `python -m pytest packages/sdk-python -q`. Lệnh thật nối với relay thật:
`services/api/tests/test_host_cli.py`.

Chưa làm ở vòng loại, theo bản chia việc 3: MCP connector, adapter `claude -p` và `codex exec`.
