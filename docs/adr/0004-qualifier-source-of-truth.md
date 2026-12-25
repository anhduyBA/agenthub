# ADR 0004 — Nguồn chuẩn cho bản vòng loại và những chỗ lệch với bộ docx

24/12/2026, cập nhật 25/12/2026 · Duy (tech lead) đã chốt.

## Bối cảnh

Bộ tài liệu thiết kế 1–8 (docx) đúng hướng kiến trúc của [kế hoạch](../AGENTHUB_PLATFORM_PLAN.md):
agent chạy trên máy developer, máy tự mở WSS ra ngoài, FastAPI modular monolith, PostgreSQL,
Redis, MinIO. Nhưng tài liệu 5, 6, 7 mô tả bộ khung WSS, đường dẫn REST và kiểu dữ liệu khác
với hợp đồng M0 mà Tâm, Tân và web đã code theo. Theo cả hai thì hai đầu không nói chuyện được.

## Quyết định

1. **Dạng dữ liệu trên dây** theo M0: [OpenAPI](../../openapi/agenthub.v1.yaml),
   [Run v1](../run-protocol-v1.md) và `packages/contracts`. Tên trường snake_case.
2. **Quy tắc nghiệp vụ** theo tài liệu 2, khi không trái với M0.
3. Phân công theo bản 3. API trong tài liệu 7 (docs v2) là đích của bán kết. Web và host vòng loại
   không gọi theo bản đó. Bảng so sánh: [khác biệt với docs v2](../contract-v2-differences.md).
4. `LedgerEntry.kind` chỉ có `hold`, `capture`, `release`. Đã bỏ `reversal` vì không có mã nào ghi ra.
5. BR-26 (khiếu nại được chấp nhận thì người thuê vẫn mất phí sàn 15%) còn chờ nhóm xác nhận. Vòng loại
   chưa có khiếu nại nên chưa ảnh hưởng tới mã.

| Quy tắc | Cách code vòng loại làm |
|---|---|
| BR-4 | Chỉ thu tiền khi output đạt `outputSchema` của đúng digest đã thuê |
| BR-18 | Heartbeat 15 giây, mất 3 nhịp thì offline, host có 10 giây để accept |
| BR-19 | Mỗi máy một task cùng lúc (`MAX_PARALLEL_TASKS`), thêm giới hạn trong manifest |
| BR-21 | Huỷ trước accept không mất tiền. Huỷ sau accept thu `CANCEL_CHARGE_PERCENT`, ghim vào rental lúc thuê. Duy chốt 0% ngày 24/12, tài liệu 2 đang ghi 50% |
| BR-28 | Chỉ người thuê đọc được run. Người khác, kể cả admin, nhận 404 hoặc 403 |
| BR-42 | Giữ tiền xong mới giao việc, cùng một transaction |
| BR-44 | Mã ghép dùng một lần, sống 10 phút, tối đa 5 mã còn hạn |

## Chỗ lệch cần sửa trong docx

| Tài liệu | Đang ghi | Bản chạy được |
|---|---|---|
| 5, 6, 7 | `ack(ack_seq)`, tên khung riêng, nối lại phiên | `run.ack` gắn `ack_event_id`. Host chỉ mở tiến trình sau khi nhận ACK của accept. Mất phiên thì run kết thúc |
| 5, 6, 7 | Adapter `local_http`, input ghi ra file | `local_process`: JSON qua stdin, một object JSON ở stdout |
| 5 · FR-AGT-01, 04 | Máy bận trả `host_offline`, huỷ muộn trả `cancel_too_late` | `offer_rejected` và `conflict`, vì bảng mã lỗi v1 không có mã kia |
| 5 · FR-AGT-03, 05 | `resume_cursors`, gửi lại khung chưa ACK, file kết quả lớn | Mất phiên thì run là `interrupted`, máy dừng agent và bỏ kết quả. Kết quả nằm gọn trong một khung 256 KiB |
| 5 · FR-AGT-02 | Thư mục chạy là workspace tạm | Chạy ở thư mục agent, thư mục tạm riêng qua `AGENTHUB_WORK_DIR` |
| 4, 5 | Tra khoá idempotency trước khi ghi | Unique index `(renter_user_id, idempotency_key)`. Request song song cùng khoá ra đúng một run |
| 4, 5 | Release không ghi ledger, bắt buộc mã PSP | Có bút toán hold, capture, release. Chưa có PSP |
| 8 · SCR-11 | "charged only when a result passes the checks" | Đúng khi phí huỷ là 0. Nếu đặt khác 0, màn thuê phải báo mức thu |
| 1, 4, 7 | `developerCanAccessData` có thể false | Luôn true và người thuê phải đồng ý |

## Phí huỷ

Đã chốt: huỷ luôn miễn phí (24/12/2026). BR-21 và Vision Document cần sửa từ 50% về 0%. Muốn thu lại
thì đặt `CANCEL_CHARGE_PERCENT`, chỉ áp dụng cho rental tạo sau đó.
Điểm yếu cần xét lại trước khi thu tiền thật: người thuê huỷ sát lúc xong thì developer mất chi phí model.

## Hệ quả

API chạy đúng một worker vì relay giữ kết nối WSS trong bộ nhớ. Khởi động lại API sẽ kết thúc
các run đang mở và nhả tiền. Cần nhiều worker thì tách relay ra `services/runner` và chuyển
khung qua Redis. Trạng thái run và lease đã nằm trong Postgres nên không phải đổi.
