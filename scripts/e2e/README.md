# Kiểm thử end-to-end

## Luồng đầy đủ trên API thật

Đăng agent → duyệt → ghép máy → online → thuê → chạy → SSE → đối chiếu sổ cái → kịch bản 1 →
thu hồi máy. Agent mẫu chạy thật trên máy bạn qua lệnh `agenthub host`. Cần API đang chạy và 3 tài
khoản demo, xem [infra](../../infra/README.md).

```powershell
python -m pip install -r scripts/e2e/requirements.txt ./services/review ./packages/sdk-python
$env:AGENTHUB_SEED_PASSWORD = "<mat-khau>"
$env:AGENTHUB_FAKE_MODEL = "1"   # Bỏ dòng này và đặt AGENTHUB_MODEL, AGENTHUB_MODEL_KEY để gọi model thật
python -m scripts.e2e.full_flow --base-url http://127.0.0.1:8000
```

Vai có mật khẩu riêng thì đặt thêm `AGENTHUB_SEED_PASSWORD_ADMIN`, `_DEVELOPER` hoặc `_END_USER`.

Mỗi lần chạy ghép một máy mới, tạo một rental và ghi bút toán giả lập vào DB đó. Agent đã duyệt thì dùng lại. Đừng chạy trên DB đang
dùng để quay demo.

### Developer và người thuê ở hai mạng

Trên máy người thuê, chạy `full_flow` với `--remote-host`. Script in ra hai lệnh `agenthub host`, chạy
chúng trên máy developer trong 9 phút. Mọi máy khác đang phục vụ agent này phải tắt trước.

```powershell
python -m scripts.e2e.full_flow --base-url https://staging.example.org --remote-host
```

Chế độ này kiểm run, output, sổ cái và thu hồi máy, không chạy kịch bản 1. Biến model đặt trên
máy developer, kèm `pip install -r agents/examples/requirements-live.txt`. Không cần key trả phí:
dùng Ollama trên máy developer, `AGENTHUB_MODEL=ollama_chat/qwen2.5:7b` (Apache 2.0) và
`AGENTHUB_MODEL_KEY` là chuỗi bất kỳ. Chạy `ollama run qwen2.5:7b hi` trước: lần nạp đầu mất gần
một phút, vượt giới hạn 60 giây của agent. Sau đó mỗi hoá đơn khoảng 30 giây trên CPU, cần 5–6 GB RAM.
Đừng dùng bản 1.5B (hay bỏ sót tổng tiền) hoặc 3B cho demo (giấy phép nghiên cứu).

### Trên trình duyệt

`web_flow` bấm trên web thật với ba vai, từ nộp agent tới ngắt máy, và báo lỗi nếu trang tràn ngang ở 375 px.
Cần DB mới có 3 tài khoản demo. Thêm `--shots <thư mục>` để lưu ảnh màn hình.

```powershell
python -m pip install -r scripts/e2e/requirements-web.txt ./services/review ./packages/sdk-python
python -m playwright install chromium
python -m scripts.e2e.web_flow --web-url http://localhost:3000
```

Muốn giữ máy online để thử web thì chạy [`agenthub host`](../../packages/sdk-python/README.md) trực tiếp.

## Scenario 1 · disconnect before ACK

From the repo root in a Python 3.12 virtual environment, run

```powershell
python -m pip install -r scripts/e2e/requirements.txt
python -m scripts.e2e.scenario1
python -m pytest scripts/e2e -q -rs
```

With no base URL set, a one-run fake relay binds a temporary loopback port. The
client uses actual HTTP and WS connections. It advertises the pinned digest,
waits for online presence, posts a run and closes the session on receipt of a
validated offer with matching input and a valid ACK window within the lease. It sends no ACK and has no execution path. It checks the run
never started, became unavailable, released its hold and returned the original POST outcome
on retry. Reusing the key with changed input must return 409 idempotency_conflict. The journal must have exactly two balanced, mutually reversing entries.
The static web mock cannot exercise this stateful scenario.

### Staging with the same client

Use a dedicated simulated rental and one paired device exclusively assigned to
the approved Invoice Reader digest. Stop other devices serving that listing.
Set AGENTHUB_RENTAL_ID and AGENTHUB_HOST_ID, then inject AGENTHUB_RENTER_TOKEN
and AGENTHUB_DEVICE_TOKEN from the test environment. Never commit or print them.
Run `python -m scripts.e2e.scenario1 --base-url https://staging.example.org`
with the real staging origin, excluding /v1. AGENTHUB_BASE_URL is also accepted.
Remote URLs require TLS. The script refuses non-simulated rental snapshots.
Use only test accounts. This creates a run and deliberately drops the session.
Check the run_id in relay and host traces during the integrated rehearsal.

The full flow above runs this client against the real relay.

See the [demo script](../../docs/demo-script.md) for the remaining scenario 1
races and scenarios 2–5. Four skipped tests name the missing integrations.
