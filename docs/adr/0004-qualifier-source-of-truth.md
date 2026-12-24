# ADR 0004 — Nguồn chuẩn cho bản vòng loại và những chỗ lệch với bộ docx

24/12/2026 · Duy · Chờ nhóm duyệt.

## Bối cảnh

Bộ tài liệu thiết kế 1–8 (docx) đúng hướng kiến trúc của [kế hoạch](../AGENTHUB_PLATFORM_PLAN.md):
agent chạy trên máy developer, máy tự mở WSS ra ngoài, FastAPI modular monolith, PostgreSQL,
Redis, MinIO. Nhưng tài liệu 5, 6, 7 mô tả bộ khung WSS, đường dẫn REST và kiểu dữ liệu khác
với hợp đồng M0 mà Tâm, Tân và web đã code theo. Theo cả hai thì hai đầu không nói chuyện được.

## Quyết định

1. **Dạng dữ liệu trên dây** theo M0: [OpenAPI](../../openapi/agenthub.v1.yaml),
   [Run v1](../run-protocol-v1.md) và `packages/contracts`. Tên trường snake_case.
2. **Quy tắc nghiệp vụ** theo tài liệu 2, khi không trái với M0.
3. Phân công theo bản 3. API trong tài liệu 7 là bản mở rộng cho giai đoạn sau.

| Quy tắc | Cách code vòng loại làm |
|---|---|
| BR-4 | Chỉ thu tiền khi output đạt `outputSchema` của đúng digest đã thuê |
| BR-18 | Heartbeat 15 giây, mất 3 nhịp thì offline, host có 10 giây để accept |
| BR-19 | Mỗi máy một task cùng lúc (`MAX_PARALLEL_TASKS`), thêm giới hạn trong manifest |
| BR-21 | Huỷ trước accept không mất tiền. Huỷ sau accept thu 50%, ghim vào rental lúc thuê |
| BR-28 | Chỉ người thuê đọc được run. Người khác, kể cả admin, nhận 404 hoặc 403 |
| BR-42 | Giữ tiền xong mới giao việc, cùng một transaction |
| BR-44 | Mã ghép dùng một lần, sống 10 phút, tối đa 5 mã còn hạn |

## Chỗ lệch cần sửa trong docx

| Tài liệu | Đang ghi | Bản chạy được |
|---|---|---|
| 5, 6, 7 | `ack(ack_seq)`, tên khung riêng, nối lại phiên | `run.ack` gắn `ack_event_id`. Host chỉ mở tiến trình sau khi nhận ACK của accept. Mất phiên thì run kết thúc |
| 5, 6, 7 | Adapter `local_http`, input ghi ra file | `local_process`: JSON qua stdin, một object JSON ở stdout |
| 4, 5 | Tra khoá idempotency trước khi ghi | Unique index `(renter_user_id, idempotency_key)`. Request song song cùng khoá ra đúng một run |
| 4, 5 | Release không ghi ledger, bắt buộc mã PSP | Có bút toán hold, capture, release. Chưa có PSP |
| 8 · SCR-11 | "charged only when a result passes the checks" | Trái với BR-21. Màn thuê phải báo mức thu khi huỷ sau accept |
| 1, 4, 7 | `developerCanAccessData` có thể false | Luôn true và người thuê phải đồng ý |

## Cần nhóm và mentor chốt

Phí huỷ 50% là lựa chọn nghiệp vụ, không phải ràng buộc kỹ thuật. Đặt `CANCEL_CHARGE_PERCENT=0`
nếu muốn bản demo luôn hoàn đủ. Rental đã tạo giữ mức cũ.

## Hệ quả

API chạy đúng một worker vì relay giữ kết nối WSS trong bộ nhớ. Khởi động lại API sẽ kết thúc
các run đang mở và nhả tiền. Cần nhiều worker thì tách relay ra `services/runner` và chuyển
khung qua Redis. Trạng thái run và lease đã nằm trong Postgres nên không phải đổi.
