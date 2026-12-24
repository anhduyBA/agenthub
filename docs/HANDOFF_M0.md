# Bàn giao M0 · AgentHub

> Ghi lại trạng thái ngày 20/12. Tình trạng mới, phân công và prompt mẫu xem [bàn giao M1](HANDOFF_M1.md).

## 1. Tóm tắt

- Nhánh `feat/duy-m0-contracts` có hợp đồng, mock web, bộ kiểm tra manifest, API duyệt và hai agent mẫu.
- Python 3.12 trên Windows đạt **97 passed, 4 skipped, 1 warning** (Starlette TestClient dùng httpx). OpenAPI hợp lệ.
- Kịch bản 1 đạt với HTTP/WS trên máy cục bộ. Host ngắt sau offer, trước accept. Run chưa chạy, tiền giữ được giải phóng đủ.
- Chưa kiểm chứng trên staging. Kịch bản 2–5 còn chờ broker, MCP, PSP và tích hợp các dịch vụ.

## 2. Hợp đồng đã chốt

Các tệp dưới đây là nguồn chuẩn. ADR 0003 chờ nhóm duyệt. Đổi giao thức, giá hoặc quyền cần phiên bản mới.

- [ADR 0003](adr/0003-developer-hosted-runtime.md) và [threat model](threat-model.md) đặt agent, model và connector trên máy developer. Trước khi thuê phải xác nhận **developer có thể đọc dữ liệu tác vụ**.
- [Manifest v1alpha1](../packages/contracts/manifest.v1alpha1.schema.json) và [validator](../services/review/README.md) quy định digest `sha256:` + SHA-256 hex của JSON chuẩn RFC 8785. Giữ nguyên slug, version và digest sau publish. Catalog chỉ hiện bản approved mới nhất.
- [OpenAPI](../openapi/agenthub.v1.yaml) quy định mọi POST có `Idempotency-Key` UUID theo người gọi, method và path. Gửi lại cùng nội dung trả kết quả cũ. Đổi nội dung trả `409 idempotency_conflict`. Dùng chung [mã lỗi](../packages/contracts/error-code.v1.schema.json) cho HTTP và WSS.
- [Run v1](run-protocol-v1.md) và [schema WSS](../packages/contracts/run-message.v1.schema.json) quy định `host.hello`, `host.heartbeat`, `run.offer`, `run.accept`, `run.reject`, `run.ack`, `run.started`, `run.progress`, `run.result`, `run.failed`, `run.cancel`, `run.cancelled` và `error`. Frame tối đa 256 KiB. `seq` tăng theo bên gửi và run. Không chạy trùng `run_id`. Khóa dispatch độc lập với khóa HTTP.
- [Đồ thị trạng thái](../packages/contracts/run-state.v1.schema.json) có luồng chính created → offered → accepted → running → succeeded hoặc failed. Mất host trước ACK dẫn đến unavailable. Xem `x-transitions` cho cancelled, timed_out và interrupted. Giữ tiền khi tạo run, chỉ chốt một lần khi kết quả hợp lệ, giải phóng khoản giữ nếu không thành công. Phí mặc định 1.500 bps (15%) lấy từ cấu hình và lưu khi thuê.

## 3. Cách chạy

Từ gốc repo, kích hoạt virtualenv Python 3.12 và để trống `AGENTHUB_BASE_URL` khi chạy cục bộ.

```powershell
python -m pip install -r scripts/e2e/requirements.txt ./services/review
python -m pytest -q -rs
python -m openapi_spec_validator openapi/agenthub.v1.yaml
python -m scripts.e2e.scenario1
python scripts/mock_api.py --port 4010
```

Mock tại `http://127.0.0.1:4010/v1/agents` chỉ trả ví dụ tĩnh, không xác thực. Scenario 1 tự mở cổng riêng. Xem [demo duyệt](../services/api/REVIEW.md) và [hướng dẫn staging](../scripts/e2e/README.md).

## 4. Ma trận kiểm thử

Trong mỗi dòng, các test cùng thuộc tệp ghi đầu tiên. PASS chỉ áp dụng cho phạm vi đã nêu.

| Hành vi | Tệp::test hoặc người phụ trách | Trạng thái |
|---|---|---|
| Frame, mã lỗi, UUID, seq dương, UTC, lease bắt buộc | `test_contracts.py::test_frame` | PASS |
| Đồ thị run, dữ liệu HTTP, mock SSE | `test_contracts.py::test_run_graph_and_snapshots`, `test_http_examples`, `test_mock_http` | PASS |
| Khóa POST, xác nhận disclosure, miền giá trị phí | `test_contracts.py::test_post_keys_and_rental_terms` | PASS |
| Manifest sai, YAML mơ hồ, digest ổn định và đổi theo điều khoản | `test_manifest.py::test_invalid`, `test_bad_yaml`, `test_digest_is_canonical`, `test_json_digest_and_duplicate_keys` | PASS |
| Admin 401/403, duyệt/từ chối, bắt buộc lý do, chặn duyệt lại hoặc đồng thời | `test_review_api.py::test_access`, `test_decision_and_visibility`, `test_reason_required_and_final_decision`, `test_bad_input_and_missing_version`, `test_racing_reviewers` | PASS |
| Catalog ẩn bản chưa duyệt, giữ nguyên giá đã duyệt trong RAM | `test_review_api.py::test_latest_approved_only`, `test_review_snapshot_isolated` | PASS |
| Hai agent, tách token, stdin lỗi, stdout sai hoặc quá lớn | `test_examples.py::test_examples`, `test_local_provider_call`, `test_malformed_stdin`, `test_invalid_stdout`, `test_oversized_output_stops_writer` | PASS |
| Host mẫu timeout, hủy cây tiến trình, tách và dọn thư mục | `test_examples.py::test_stops_and_cleans_up`, `test_cancel_process_tree_with_blocked_stdin`, `test_private_workspaces` | PASS |
| Mô phỏng mất host trước ACK, retry/409, hold/release, sai phiên, sai hạn | `test_scenarios.py::test_scenario_1_offline_before_ack`, `test_reject_bad_settlement`, `test_scenario_1_wrong_session`, `test_wrong_offer`, `test_pre_ack_rejects_execution` | PASS |
| Heartbeat 15 giây, mất 3 nhịp offline, lease hết hạn, ACK muộn | Châu · relay thật | MISSING |
| Run API, SSE, idempotency bền vững, chống trùng run_id, thứ tự seq qua reconnect | Tâm · Host/Run, Châu · relay | MISSING |
| A không đọc dữ liệu B, kể cả khi nối lại SSE | Tân · identity/rental/ledger, Tâm · Run/SSE | MISSING |
| Publish bất biến trong DB, snapshot rental, hold/capture/release đúng một lần, phí cấu hình | Tân · listing và sổ cái | MISSING |
| Hiện disclosure trước thuê và chạy xuyên mạng | Thạch · web, Duy · ghép staging cùng Châu, Tâm, Tân | MISSING |

## 5. Cho từng người

### Châu · M1

**Prompt mẫu cho AI**

```text
Trong repo agenthub, dùng feat/duy-m0-contracts làm mốc hợp đồng.
Đọc docs/run-protocol-v1.md, packages/contracts/run-message.v1.schema.json và openapi/agenthub.v1.yaml.
Chỉ làm pairing, thu hồi và relay trong services/runner. Nối WSS /v1/hosts/session với Host của Tâm, cấp presence cho Tân.
Hoàn tất khi test được heartbeat 15 giây, offline sau 3 nhịp, từ chối ACK muộn và scripts/e2e/scenario1.py qua relay thật.
```

### Tâm · M3

**Prompt mẫu cho AI**

```text
Trong repo agenthub, lấy hợp đồng từ feat/duy-m0-contracts.
Tuân thủ docs/run-protocol-v1.md, packages/contracts/run-*.schema.json và openapi/agenthub.v1.yaml.
Làm Host CLI, adapter và Run API/SSE. Map digest tới agents/examples/local_process.py, nối relay Châu và kiểm tra rental của Tân.
Hoàn tất khi retry không tạo run mới, reconnect không chạy trùng, seq tăng, hủy dọn sạch và SSE từ chối người thuê khác.
```

### Tân · M4

**Prompt mẫu cho AI**

```text
Trong repo agenthub, dùng feat/duy-m0-contracts làm mốc.
Đọc openapi/agenthub.v1.yaml, docs/run-protocol-v1.md, packages/contracts/manifest.v1alpha1.schema.json và services/api/REVIEW.md.
Làm identity, listing, catalog, rental và ledger. Dùng validate_manifest, nối current_principal và app.state.review_store, thay catalog_stub.
Hoàn tất khi test chặn đọc chéo, giá và version bất biến, chỉ bán bản approved, sổ cân khi retry và chia phí theo fee_bps.
```

### Thạch · M2

**Prompt mẫu cho AI**

```text
Trong repo agenthub, lấy feat/duy-m0-contracts làm mốc cho apps/web.
Theo openapi/agenthub.v1.yaml, packages/contracts/error-code.v1.schema.json và docs/demo-script.md.
Nối mock cổng 4010 cho catalog, thuê, Run/SSE, console và admin. Dùng API duyệt cục bộ khi cần đổi trạng thái.
Hoàn tất khi hiện disclosure trước thuê, hiện trạng thái offline, giữ khóa khi retry, hiển thị unavailable và bắt buộc lý do duyệt.
```

## 6. Cần chốt với mentor và nhóm

- Xác nhận bước `run.ack` của relay sau `run.accept` và trước khi mở tiến trình. Đề xuất hiện tại cho host tối đa 10 giây để accept, không vượt deadline. Chốt xử lý khi mất ACK xác nhận.
- Chốt phí demo 15%, quy tắc khi mất mạng giữa run và khi cancel đến cùng result. Cần thử reconnect, offer trùng và hai tình huống này trên staging.
- API duyệt hiện lưu trong RAM, mặc định từ chối khi chưa nối identity. Host mẫu chạy mã tin cậy, chưa kiểm tra mô hình trả phí hoặc NAT. Chỉ dùng hóa đơn giả vì developer và nhà cung cấp model có thể đọc nội dung.
