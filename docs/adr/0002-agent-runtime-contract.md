# ADR 0002: Hợp đồng chạy agent

- Ngày: 17/12/2026
- Người đề xuất: Duy (Review & Eval, Agent mẫu)
- Cần duyệt: Châu (Sandbox), Tâm (Model Gateway, SDK), Tân (Registry)
- Trạng thái: Superseded by [ADR 0003](0003-developer-hosted-runtime.md). Historical only.

## Bối cảnh
Runner của Châu, Review & Eval của Duy và lệnh `agenthub test` của Tâm đều phải chạy agent của dev theo cùng một cách. Nếu mỗi bên tự đoán, đến lúc ghép 27/12 sẽ vỡ.

## Quyết định

### 1. Một lượt chạy = một tiến trình, JSON vào stdin, JSON ra stdout
- Container (hoặc tiến trình local) chạy lệnh `python -m agent`.
- Nền tảng ghi **một object JSON** vào stdin rồi đóng stdin. Đây là `input` của lượt chạy.
- Agent ghi **một object JSON** ra stdout rồi thoát với mã 0. Đây là `output`.
- Log đi ra stderr. Nền tảng gắn log đó vào trace của run.
- Mã thoát khác 0, hoặc stdout không phải JSON object, nghĩa là run thất bại.
- Quá `resources.timeout` trong manifest thì nền tảng giết tiến trình, run thất bại.

### 2. Biến môi trường nền tảng cấp
| Biến | Ý nghĩa |
| --- | --- |
| `AGENTHUB_GATEWAY_URL` | Gốc URL của Model Gateway. Agent gọi `POST {url}/v1/chat/completions` theo định dạng OpenAI (LiteLLM). |
| `AGENTHUB_RUN_TOKEN` | Token ngắn hạn của lượt chạy, gửi trong header `Authorization: Bearer`. Gateway dùng token này để đếm token và tính phí. |
| `AGENTHUB_MODEL` | Model mặc định, lấy từ `models[0].id` trong manifest. |
| `AGENTHUB_RUN_ID` | ID lượt chạy, dùng để ghi log. |

Agent **không** nhận key model thật và **không** có mạng ra ngoài trừ gateway.

### 3. Manifest, phần eval
Chấp nhận cả hai dạng:

```yaml
eval: ./eval/cases.jsonl
```

```yaml
eval:
  cases: ./eval/cases.jsonl
  pass_threshold: 0.8   # mặc định 0.8
```

Mỗi dòng của `cases.jsonl`:

```json
{"id": "inv-001", "input": {"text": "..."}, "checks": [
  {"type": "equals", "path": "currency", "value": "HKD"},
  {"type": "approx", "path": "total", "value": 1250.0, "tol": 0.01}
]}
```

Các loại check: `equals`, `approx` (mặc định `tol` 0.01), `contains`, `regex`, `in`, `exists`, `length_min`, `length_max`. `equals` phân biệt `false` với `0`. `path` đi vào output bằng dấu chấm, ví dụ `line_items.0.amount`. Một case đạt khi mọi check của nó đạt.

## Hệ quả
- Châu chỉ cần cài một executor sandbox theo đúng mục 1–2. Review & Eval dùng chung executor đó qua interface `Executor` trong `services/review`.
- Tâm có thể chuyển phần gọi gateway trong agent mẫu (`agent/llm.py`) vào SDK sau, không đổi hợp đồng.
- Gói trả phí theo lượt dễ đếm: một tiến trình là một lượt.
