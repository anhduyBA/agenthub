# Run (Châu, review: Tân)

Tạo run, giao việc, lease, huỷ, hết hạn và SSE.

- `service.py` là nơi duy nhất đổi trạng thái. Mọi thay đổi đi qua `_move` khi đang giữ
  khoá dòng run. Trạng thái, bút toán và sự kiện SSE commit cùng lúc, khung WSS gửi sau commit.
- `contract.py` kiểm khung bằng schema trong `packages/contracts`.
- `access.rentals_of_runs(db, run_ids)`: rental của từng run, cho Billing đọc điều khoản tiền
  mà không import model Run.

| Tình huống | Trạng thái | Tiền |
|---|---|---|
| Không có máy, máy bận, từ chối, quá 10 giây, rớt mạng trước accept | `unavailable` | Nhả đủ |
| Output đạt schema | `succeeded` | Thu đủ |
| Output sai schema, agent lỗi | `failed` | Nhả đủ |
| Quá hạn | `timed_out` | Nhả đủ |
| Rớt mạng hoặc API khởi động lại sau accept | `interrupted` | Nhả đủ |
| Huỷ trước accept | `cancelled` | Nhả đủ |
| Huỷ sau accept | `cancelled` | Nhả đủ. Nếu rental có `cancel_charge_percent` khác 0 thì thu theo mức đó |

`POST /v1/runs` trả 202 cả khi không có máy, lúc đó `state` là `unavailable`. Web đọc `state`,
không dựa vào mã HTTP. SSE nối lại bằng `Last-Event-ID` và tự đóng khi run kết thúc.

Test: `services/api/tests/test_relay.py` chạy uvicorn, Postgres, Redis và WebSocket thật.
