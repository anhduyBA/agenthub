# Sổ cái kép giả lập

Dùng chung `app.state.ledger` trong một tiến trình. Dữ liệu mất khi khởi động lại.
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
`on_run_state(app.state.ledger, run_id, state, snapshot)`. Chỉ cần truyền snapshot
khi `created`. Dùng UUID của run do máy chủ cấp.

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

Nhánh DB của Tân tại `45254ac` chưa có bảng rental và ledger. Khi có bảng,
triển khai `LedgerRepository` với một hold và tối đa một capture **hoặc** release
cho mỗi run. Ghi snapshot, các dòng và trạng thái run trong cùng giao dịch
hoặc dùng outbox bền vững. Cần thống nhất tên bảng, khóa ngoại và nơi lưu log admin.
