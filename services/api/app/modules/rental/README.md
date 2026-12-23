# Rental & Contract (Tân, review: Châu)

Vòng loại: thuê theo lượt, API kiểm tra quyền khi chạy.

## API

- `POST /v1/rentals` (chỉ `end_user`, cần `Idempotency-Key`): thuê một version **đã duyệt**.
  Rental chép lại digest, giá của plan, `fee_bps` lúc thuê, disclosures và scope của
  connector. Developer đổi giá hay sàn đổi phí sau đó không làm đổi rental cũ.
- `GET /v1/rentals/{id}`: chỉ người thuê đọc được. Rental của người khác trả 404 y như không có.

Quy tắc:

- Version chờ duyệt, bị từ chối hoặc không tồn tại đều trả `404 not_found`.
- `accept_disclosure` phải là `true`; plan không có trong manifest trả `422 invalid_request`.
- Gửi lại cùng key và cùng nội dung thì trả lại rental cũ. Cùng key nhưng khác nội dung
  trả `409 idempotency_conflict`. Key tính riêng cho từng người thuê.

Rental đọc version qua `registry.versions.approved_version`, không import model của Registry.

## Dùng cho Run API

Gọi `rental.access.rental_for_run(db, rental_id, renter_user_id)` trước khi giữ tiền:

```python
runnable = rental_for_run(db, body.rental_id, actor.user_id)
# 1. kiểm tra body.input theo runnable.input_schema (inputSchema của version đã chốt)
# 2. ledger.hold(run_id, runnable.terms)   # RentalSnapshot: giá và fee_bps lúc thuê
# 3. run.offer mang runnable.digest
```

Hàm ném `ReviewError`, route class của Run API đổi thành `{code, message}`:

| Trường hợp | Lỗi |
|---|---|
| Rental không có hoặc của người khác | `404 not_found` (giống nhau, không lộ rental tồn tại) |
| Rental `expired` hoặc `revoked` | `409 conflict` |
| Version không còn được duyệt | `409 conflict` |

Chưa có quota: hợp đồng v1 chưa định nghĩa.
