# Bàn giao M1 · AgentHub

24/12/2026 · Nhánh `feat/duy/m1-host-relay`

## 1. Đang có gì

API chạy trọn luồng vòng loại trên PostgreSQL và Redis thật: đăng nhập → đăng agent → duyệt →
ghép máy → online → thuê → chạy → SSE → chia tiền → thu hồi máy. Agent chạy trên máy developer
qua adapter của Tâm. Nhánh này gộp M0, sổ cái, module của Tân, adapter của Tâm và nhánh `longt`.

- Chạy thử luồng: [scripts/e2e](../scripts/e2e/README.md). Dựng server: [infra](../infra/README.md).
- Quy tắc chạy và bảng trạng thái, tiền: [module Run](../services/api/app/modules/run/README.md).
- Docx và hợp đồng khác nhau thì theo [ADR 0004](adr/0004-qualifier-source-of-truth.md).

## 2. Đã kiểm và chưa kiểm

Bộ test trong container như Jenkins chạy: **397 passed, 5 skipped** (4 kịch bản chờ tích hợp, 1 test chỉ cho macOS).

| Hành vi | Bằng chứng | Trạng thái |
|---|---|---|
| Ghép máy, thu hồi, heartbeat, mất 3 nhịp thì offline, kết nối mới thay kết nối cũ | `test_relay.py` | PASS |
| Accept muộn, result muộn, khung lặp, khung giả, sai lease, sai máy | `test_relay.py` | PASS |
| Huỷ trước và sau accept, huỷ đua với result, chỉ chốt tiền một lần | `test_relay.py` | PASS |
| Request song song cùng khoá ra một run, người khác không đọc được run | `test_relay.py` | PASS |
| API bị kill rồi khởi động lại, run dở kết thúc và nhả tiền | `test_relay.py` | PASS |
| Thu hồi máy đã commit thì result tới sau không được trả tiền | `test_relay.py` | PASS |
| Trọn luồng và kịch bản 1 qua HTTP, qua TLS bằng Caddy | `full_flow.py`, chạy trên một máy | PASS |
| Nâng, hạ, nâng lại schema khi DB đã có dữ liệu từ bản mới nhất của Tân | Chạy tay | PASS |
| Developer và người thuê ở hai mạng Docker tách biệt, chỉ gặp nhau qua TLS | `full_flow.py --remote-host`, chạy trên một máy | PASS |
| Model thật trong luồng trên | Qwen2.5 3B qua Ollama, một hoá đơn mẫu | PASS |
| Pipeline Jenkins từ checkout tới deploy kèm Caddy | Jenkins LTS trong container, Docker daemon riêng | PASS |
| 200 run, 20 máy cùng lúc, 50 luồng đọc catalog | Chạy tay trên laptop, máy giả lập: 200 thu đủ, 0 giao trùng, 0 lỗi 5xx | PASS |
| Sao lưu, khôi phục, file hỏng, sổ cái lệch bị từ chối | `infra/backup.sh`, chạy tay trên Compose | PASS |
| Staging công khai, hai mạng Internet thật | Cần VM và tên miền | CHƯA |
| Model trả phí sẽ dùng khi quay demo | Cần key của developer | CHƯA |
| Web, Host CLI | Chưa có mã | CHƯA |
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

```text
Đọc docs/run-protocol-v1.md, services/api/app/modules/host/README.md và scripts/e2e/demo_host.py.
Làm lệnh `agenthub host login` và `agenthub host serve` trong packages/sdk-python, dùng LocalProcessAdapter sẵn có.
Chỉ mở tiến trình sau khi nhận run.ack của run.accept. Lưu run_id đã nhận xuống đĩa để không chạy trùng.
Tự kết nối lại khi rớt mạng hoặc mã 4408, dừng hẳn khi 4403 hoặc 4409. Token cất trong kho khoá của hệ điều hành.
Xong khi full_flow.py đạt với lệnh mới thay cho demo_host.py.
```

### Tân

```text
Rebase lên feat/duy/m1-host-relay. Nhánh này đã sửa: khoá điều khoản rental trong DB, thứ tự catalog, online thật, khoá idempotency theo người thuê.
Còn lại: nâng schema từ các revision cũ đã bị sửa nội dung; mật khẩu seed riêng cho từng vai trò;
gửi lại cùng Idempotency-Key phải trả kết quả gốc; accept_disclosure chỉ nhận đúng true, không nhận 1;
giới hạn độ dài version và plan_id; tính earnings bằng SQL. Mỗi mục kèm test.
```

### Thạch

```text
Làm apps/web theo openapi/agenthub.v1.yaml và docs/demo-script.md.
API không bật CORS: cho trình duyệt gọi /v1 cùng origin qua rewrites của Next.js.
SSE cần header Authorization nên dùng fetch đọc stream, không dùng EventSource. Nối lại bằng Last-Event-ID.
POST /v1/runs trả 202 cả khi máy offline, hãy đọc trường state. Giữ nguyên Idempotency-Key khi gửi lại.
Trước nút thuê phải hiện: developer đọc được dữ liệu, giá, và mức thu khi huỷ sau lúc máy nhận việc (cancel_charge_percent).
```

### Duy

Duyệt PR của bốn bạn, chạy luồng đầy đủ trên staging với model thật, quay demo và nộp bài.
Hồ sơ và việc còn thiếu: [docs/submission](submission/README.md).

## 4. Cần chốt

1. Giữ phí huỷ 50% (BR-21) hay đặt 0 cho bản demo. Nếu giữ thì sửa câu ở SCR-11.
2. Ai cấp VM, tên miền và trong ngày nào. Đây là điểm chặn của bản demo xuyên mạng.
3. Thứ tự merge: nhánh này chứa cả nhánh của Tân và Tâm, nên merge nó thay cho từng nhánh lẻ.
