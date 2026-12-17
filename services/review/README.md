# Review & Eval (Duy, review: Tâm)

Kiểm tra một phiên bản agent trước khi lên sàn, theo ba bước:

1. **Manifest:** tên, semver, runtime, entrypoint, giới hạn CPU/RAM/timeout, scope connector, giá, bộ eval (ít nhất 5 case). Chính sách nằm ở đầu `agenthub_review/manifest.py`.
2. **Quét image** bằng Trivy. Mặc định từ chối nếu có lỗ hổng CRITICAL, hoặc quá 5 lỗ hổng HIGH.
3. **Eval:** chạy từng case trong `eval/cases.jsonl` của dev, chấm theo các check, so với `pass_threshold`.

Kết luận: `approved`, `needs_review` (đạt nhưng có cảnh báo, admin duyệt tay) hoặc `rejected`. Hợp đồng chạy agent và định dạng case: [ADR 0002](../../docs/adr/0002-agent-runtime-contract.md).

## Chạy

```
python -m venv .venv
.venv/Scripts/pip install -e "services/review[dev]"     # macOS/Linux: .venv/bin/pip
.venv/Scripts/python -m pytest services/review -q
```

Review một agent (cần gateway thật hoặc LiteLLM proxy ở `AGENTHUB_GATEWAY_URL`):

```
agenthub-review agents/examples/invoice-extractor --out report.json
agenthub-review agents/examples/invoice-extractor --image invoice-extractor:0.1.0 --executor docker --require-scan
```

Mã thoát: 0 khi `approved` hoặc `needs_review`, 1 khi `rejected`.

## Nối với module khác

| Ai | Dùng gì |
| --- | --- |
| Tân (Registry) | Gọi `review_agent(...)` trong worker arq sau khi nhận bản mới, lưu `report.model_dump_json()` vào EvalReport. `load_manifest` dùng chung để đọc manifest. |
| Châu (Sandbox) | Cài một class có `run(payload, *, timeout_s, run_id) -> ExecResult` theo ADR 0002, truyền vào `review_agent(executor=...)`. |
| Tâm (Gateway, CLI) | `agenthub test` gọi `review_agent(..., skip_scan=True)`. Gateway cần chấp nhận token `AGENTHUB_EVAL_RUN_TOKEN` cho lượt eval. |

`LocalProcessExecutor` chạy code của agent ngay trên máy, không cô lập. Chỉ dùng cho agent của chính nhóm, trong dev và CI.

## Test

Test chạy hai agent mẫu bằng tiến trình con thật, với một Model Gateway giả (`tests/conftest.py`) trả câu trả lời dựng sẵn trong `tests/fixtures/fake_llm.json`. Không cần mạng, không tốn tiền model. Thêm case eval mới cho agent mẫu thì thêm câu trả lời giả tương ứng vào file đó.
