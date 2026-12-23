# Run (Châu, review: Tân)

Vòng loại: tạo run, trạng thái run, lease và idempotency khi giao việc cho host.

`access.rentals_of_runs(db, run_ids)`: rental của từng run, cho Billing đọc điều khoản tiền
mà không import model Run.
