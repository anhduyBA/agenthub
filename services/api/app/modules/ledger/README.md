# Sổ cái kép giả lập

API dùng `Ledger(SqlRepository(db))` trên bảng `billing.*` (xem
`billing/README.md`), mỗi request một session. `MemoryRepository` chỉ còn cho test và
`scripts/e2e`, ghi đè qua `app.dependency_overrides[get_ledger]`.
Mỗi bút toán có tổng ghi nợ bằng tổng ghi có. Chỉ dùng số nguyên theo đơn vị
nhỏ nhất của từng đồng tiền. Không có tiền thật, nạp tiền hay phí nhà cung cấp.

## Tân · Rental và Identity

- Khi tạo rental, gọi `configured_fee_bps()` và lưu kết quả cùng giá. Biến
  `AGENTHUB_FEE_BPS` mặc định là 1500 (15%), hợp lệ từ 0 đến 10000.
- Sau khi kiểm tra quyền thuê, trạng thái, phiên bản đã duyệt và hạn mức, tạo
  `RentalSnapshot.from_rental(rental, renter_user_id=owner_id, developer_user_id=dev_id)`.
  Truyền bản ghi theo OpenAPI và hai UUID từ máy chủ. Lấy chủ agent từ
  `registry.agents.developer_user_id` khi thuê. Không nhận ID chủ sở hữu từ client.
- Nối `current_principal` dùng chung với Review. Mặc định API trả 401.
  `GET /v1/ledger?run_id=…` dành cho người thuê hoặc admin có ghi log.
  `GET /v1/earnings` chỉ trả thu nhập của developer đang đăng nhập, tách theo tiền tệ.

## Tâm · Run API

Sau khi kiểm tra chuyển trạng thái theo Run v1, gọi
`on_run_state(Ledger(SqlRepository(db)), run_id, state, snapshot)` rồi commit cùng
trạng thái run. Chỉ cần truyền snapshot khi `created` (lấy từ
`rental.access.rental_for_run`). Dùng UUID của run do máy chủ cấp.

- `created` → `hold(run_id, snapshot)` chuyển từ `payer` sang `reserved`.
  `offered`, `accepted` và `running` không ghi thêm.
- `succeeded` sau khi kiểm tra kết quả → `capture(run_id)`. Phí sàn làm tròn
  half-up một lần bằng `(amount_minor * fee_bps + 5000) // 10000`.
  Developer nhận phần còn lại. Bỏ qua dòng có giá trị 0.
- `failed`, `unavailable`, `cancelled`, `timed_out`, `interrupted` →
  `release(run_id, state)` trả đủ khoản giữ. Nếu giữ tiền thất bại, Run ghi
  `failed/declined` và không gọi release vì chưa có khoản giữ.
- Gửi lại cùng thao tác và dữ liệu trả bút toán cũ. Đổi dữ liệu, thiếu hold
  hoặc chốt trái với kết quả đã ghi sẽ nhận `LedgerConflict`.
  Tra cứu qua `journal(run_id)`, `earnings(developer_user_id)` và
  `balance(account, currency, user_id)` (có trừ nợ, chỉ truyền user cho payer/developer).

## Cần chốt

Đã có `SqlRepository` (`billing/repository.py`): một hold và tối đa một capture
**hoặc** release cho mỗi run, ghi cùng transaction với trạng thái run. Còn lại: nơi
lưu log admin đọc sổ cái (hiện chỉ ghi qua logger `agenthub.audit.ledger`).
