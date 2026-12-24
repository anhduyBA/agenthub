# Bàn giao M1 · AgentHub

24/12/2026 · Nhánh `feat/duy/m1-host-relay`

## 1. Đang có gì

API chạy trọn luồng vòng loại trên PostgreSQL và Redis thật: đăng nhập → đăng agent → duyệt →
ghép máy → online → thuê → chạy → SSE → chia tiền → thu hồi máy. Agent chạy trên máy developer
qua lệnh `agenthub host login/serve`. Nhánh này gộp M0, sổ cái, module của Tân, adapter của Tâm và nhánh `longt`.

- Chạy thử luồng: [scripts/e2e](../scripts/e2e/README.md). Dựng server: [infra](../infra/README.md).
- Đưa máy developer online: [agenthub host](../packages/sdk-python/README.md).
- Quy tắc chạy và bảng trạng thái, tiền: [module Run](../services/api/app/modules/run/README.md).
- Docx và hợp đồng khác nhau thì theo [ADR 0004](adr/0004-qualifier-source-of-truth.md).

## 2. Đã kiểm và chưa kiểm

Bộ test trong container như Jenkins chạy: **463 passed, 4 skipped** (kịch bản 2–5 chờ tích hợp).

| Hành vi | Bằng chứng | Trạng thái |
|---|---|---|
| Ghép máy, thu hồi, heartbeat, mất 3 nhịp thì offline, kết nối mới thay kết nối cũ | `test_relay.py` | PASS |
| Accept muộn, result muộn, khung lặp, khung giả, sai lease, sai máy | `test_relay.py` | PASS |
| Huỷ trước và sau accept, huỷ đua với result, chỉ chốt tiền một lần | `test_relay.py` | PASS |
| Request song song cùng khoá ra một run, người khác không đọc được run | `test_relay.py` | PASS |
| API bị kill rồi khởi động lại, run dở kết thúc và nhả tiền | `test_relay.py` | PASS |
| Thu hồi máy đã commit thì result tới sau không được trả tiền | `test_relay.py` | PASS |
| Lệnh `agenthub host` thật với relay thật: run liên tiếp, huỷ, API chết, host chết, thu hồi, hai bản cùng máy | `test_host_cli.py`, Windows, Linux, macOS (Apple Silicon) | PASS |
| Đứt mạng im lặng 60 giây qua TLS: offline sau 38 giây, có mạng lại 7 giây thì tự online và chạy tiếp | Hai mạng Docker, chạy tay trên một máy | PASS |
| Nối lại 1, 2, 4… 60 giây, không chạy trùng, sai đồng hồ, tiến độ, log không lộ dữ liệu, kho khoá | `packages/sdk-python/tests` | PASS |
| Trọn luồng và kịch bản 1 qua HTTP, qua TLS bằng Caddy | `full_flow.py`, chạy trên một máy | PASS |
| Nâng, hạ, nâng lại schema khi DB đã có dữ liệu từ bản mới nhất của Tân | Chạy tay | PASS |
| Developer và người thuê ở hai mạng Docker tách biệt, chỉ gặp nhau qua TLS | `full_flow.py --remote-host`, chạy trên một máy | PASS |
| Model thật qua `agenthub host`, hai mạng Docker, TLS | Qwen2.5 7B qua Ollama, một hoá đơn mẫu, 33 giây trên CPU | PASS |
| Pipeline Jenkins từ checkout tới deploy kèm Caddy | Jenkins LTS trong container, Docker daemon riêng, commit `8726d5b` | PASS |
| Token trong Keychain, trọn luồng trên macOS | GitHub runner `macos-15`, model giả | PASS |
| 200 run, 20 máy cùng lúc, 50 luồng đọc catalog | Chạy tay trên laptop, máy giả lập: 200 thu đủ, 0 giao trùng, 0 lỗi 5xx | PASS |
| Sao lưu, khôi phục, file hỏng, sổ cái lệch bị từ chối | `infra/backup.sh`, chạy tay trên Compose | PASS |
| Staging công khai, hai mạng Internet thật | Cần VM và tên miền | CHƯA |
| Model trả phí sẽ dùng khi quay demo | Cần key của developer | CHƯA |
| Web | Thạch đang làm | CHƯA |
| MCP connector, adapter `claude -p` và `codex exec` | Ngoài phạm vi vòng loại theo bản chia việc 3 | CHƯA |
| Kịch bản 2–5 | Cần broker, MCP, PSP | CHƯA |

## 3. Việc của từng người

### Châu

Phần relay, `POST /v1/runs`, lease, idempotency, SSE và Compose đã có mã. Còn lại: đọc và duyệt
`modules/host`, `modules/run`; dựng VM công khai có TLS; cho Jenkins deploy nhánh chung.

```text
Đọc docs/HANDOFF_M1.md, infra/README.md và services/api/app/modules/{host,run}.
Review máy trạng thái và khoá trong run/service.py, báo lỗi kèm test tái hiện.
Dựng staging trên VM bằng docker-compose.staging.yml, tạo tài khoản demo, đặt AGENTHUB_DOMAIN trong credential agenthub-env rồi chạy Jenkins.
Xong khi scripts.e2e.full_flow --remote-host đạt với máy developer ở mạng khác. Không tăng số worker của API.
```

### Tâm

Lệnh `agenthub host login/serve`, tự nối lại, chống chạy trùng, tiến độ và dọn tiến trình đã có mã (Duy làm
hộ). Còn lại: đọc, duyệt và thử trên máy của bạn.

```text
Đọc packages/sdk-python/README.md rồi review packages/sdk-python/agenthub_host, chú ý host.py và local_process.py.
Chạy python -m pytest packages/sdk-python trên máy mình, báo lỗi kèm test tái hiện.
Ghép máy với staging bằng agenthub host login, chạy serve, thử tắt Wi-Fi giữa lúc run đang chạy.
Không làm MCP hay adapter claude/codex trước ngày nộp 3/1.
```

### Tân

```text
Rebase lên feat/duy/m1-host-relay. Nhánh này đã sửa: khoá điều khoản rental trong DB, thứ tự catalog, online thật, khoá idempotency theo người thuê.
Duy đã sửa thêm, nhờ review: gửi lại cùng Idempotency-Key trả đúng kết quả lúc tạo; accept_disclosure chỉ nhận true;
version và plan_id tối đa 64 ký tự; ký tự NUL trả 422; earnings cộng bằng SQL; mật khẩu seed riêng theo vai.
Còn lại: DB dev nào tạo từ revision cũ đã bị sửa nội dung thì xoá volume và migrate lại, đừng nâng tiếp.
```

### Thạch

```text
Làm apps/web theo openapi/agenthub.v1.yaml và docs/demo-script.md.
API không bật CORS: cho trình duyệt gọi /v1 cùng origin qua rewrites của Next.js.
SSE cần header Authorization nên dùng fetch đọc stream, không dùng EventSource. Nối lại bằng Last-Event-ID.
POST /v1/runs trả 202 cả khi máy offline, hãy đọc trường state. Giữ nguyên Idempotency-Key khi gửi lại.
Trước nút thuê phải hiện: developer đọc được dữ liệu, giá, và `refund_policy` của agent. Phí huỷ hiện là 0, đọc từ `cancel_charge_percent`, đừng ghi cứng.
```

### Duy

Duyệt PR của bốn bạn, chạy luồng đầy đủ trên staging với model thật, quay demo và nộp bài.
Hồ sơ và việc còn thiếu: [docs/submission](submission/README.md).

## 4. Cần chốt

1. Ai cấp VM, tên miền và trong ngày nào. Đây là điểm chặn của bản demo xuyên mạng.
2. Thứ tự merge: nhánh này chứa cả nhánh của Tân và Tâm, nên merge nó thay cho từng nhánh lẻ.
