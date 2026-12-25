# Khác biệt giữa docs v2 và contract vòng loại

**Vòng loại** dùng [OpenAPI trong repo](../openapi/agenthub.v1.yaml), [Run v1](run-protocol-v1.md) và [các schema](../packages/contracts/). Xem [ADR 0004](adr/0004-qualifier-source-of-truth.md).
**Bán kết** theo `7. OpenAPI Specification.yaml` trong bộ docs v2 (chưa nằm trong repo). Cả hai dùng tiền tố `/v1`. Bảng dưới lược bỏ tiền tố này.

| Chỗ khác | Vòng loại (đang chạy) | Docs v2 (bán kết) |
|---|---|---|
| Trường REST | `rental_id`, `version_id` | `rentalId`, `agentVersionId`. Khung host vẫn có trường snake_case |
| Trạng thái phiên bản | `pending`, `approved`, `rejected` | `DRAFT`, `IN_REVIEW`, `PUBLISHED`, `REJECTED`, `LOCKED` |
| Tài khoản hiện tại | `GET /auth/me` | `GET /me` |
| Duyệt phiên bản | `POST /admin/versions/{id}/review` | `POST /admin/agent-versions/{agentVersionId}/decision` |
| Thu hồi quyền của máy | `POST /hosts/{id}/revoke` | `DELETE /hosts/{hostId}` |
| Thuê agent | Không có ngân sách hay hạn thuê trong `Rental` | Khi tạo phải gửi `budgetMinor`. Phản hồi có `remainingBudgetMinor`, còn `expiresAt` có thể vắng hoặc là `null` |
| `Idempotency-Key` | Bắt buộc UUID cho cả 10 POST | Chuỗi 8–100 ký tự, bắt buộc ở 5 POST gồm `/sample-trials`, `/rentals`, `/payments/checkout`, `/runs`, `/disputes` |
| Digest manifest | `digest` gồm `sha256:` rồi 64 ký tự hex thường | `manifestDigest` chỉ gồm 64 ký tự hex thường |
| Manifest `v1alpha1` | `metadata` và `spec` cấm trường ngoài schema (`additionalProperties: false`) | `spec` bắt buộc có `acceptanceChecks`, `servedRegions`, `aiProvider`. Có thể thêm `metadata.summary` |
| Giá trong manifest | Một gói `per_successful_run` | Một gói `PER_TASK` hoặc `PER_MINUTE` (theo phút từ Release 3) |
| Khung host | `run.ack` dùng `ack_event_id`. Không có `host.ready` | `ack` dùng `ack_seq`. Có `host.ready` sau `host.hello` |
| Mã lỗi | `offer_expired`, `offer_rejected`, `lease_expired`, `invalid_sequence`, `invalid_frame`, `adapter_failed`, `cancelled` | Cả 7 mã đều vắng trong `ErrorResponse.code`. `HostErrorFrame.code` là chuỗi tự do. `run.cancelled` là tên khung |
| Thanh toán | Sổ kép giả lập. `hold` chuyển tiền vào `reserved`, sau đó `capture` để thu hoặc `release` để trả lại | `payments` lưu khoản thanh toán qua nhà cung cấp. Sổ kép `ledger_entries` ghi `CHARGE`, `PLATFORM_FEE`, `PROVIDER_FEE`, `DEVELOPER_EARNING`… |

## Docs v2 cần sửa

- `draft/manifest.example.yaml` và `draft/AGENTHUB_PLATFORM_PLAN.md` §3.4 — Bổ sung ba trường bắt buộc trong `spec` ở bảng trên. Thay hai gói giá cũ bằng một gói `PER_TASK` cho Release 1.
- `5. Functional Requirements.docx` §2.3, bước 3 kiểm tra manifest — Tách `trialsPerDay` khỏi danh sách trường báo lỗi khi thiếu. Theo `ManifestSpec` trong tài liệu 7, trường này mặc định là 20.

Đã kiểm bằng `jsonschema`. Hai manifest mẫu trong repo chỉ hợp lệ ở vòng loại. Cả 9 manifest trong `6. API Specification.docx` và 9 manifest trong OpenAPI v2 đều hợp lệ ở v2, đều bị schema vòng loại từ chối. Mẫu trong `draft/manifest.example.yaml` trượt cả hai.

## BR-26 — Chờ nhóm xác nhận

Theo docs v2, **renter chịu phí 15%** khi khiếu nại được chấp nhận. Nếu đã thu 5,00 USD, renter nhận lại 4,25 USD, nền tảng giữ 0,75 USD và developer nhận 0 USD.

**2. Bussiness Rules.docx**, §1, BR-26

> [MUST] Khi khiếu nại được chấp nhận, renter nhận lại số tiền đã thu trừ platform fee. Nền tảng giữ platform fee, developer không nhận tiền cho task đó.

**3. Usecase Specifications.docx**, §2.3, bước 3

> Số tiền được hoàn bằng số tiền đã thu trừ platform fee. Ví dụ task 5.00 USD thì nhận lại 4.25 USD.

**4. Logical Datamodel Specification.docx**, §3.23, `refunds`

> Khoản hoàn tiền của một khiếu nại được chấp nhận: renter nhận lại số đã thu trừ platform fee; nền tảng giữ platform fee (BR-26).

**5. Functional Requirements.docx**, §2.10, BR-26

> Chấp nhận thì Renter nhận lại số đã thu trừ platform fee; platform fee do nền tảng giữ, Developer không nhận tiền task đó.

**6. API Specification.docx**, §3.12.5 và **7. OpenAPI Specification.yaml**, API-DSP-05

> Chấp nhận thì renter nhận lại số đã thu trừ platform fee và developer không nhận tiền task đó. Ví dụ task 5.00 USD: thu 500, platform fee 75, hoàn 425 (đơn vị nhỏ nhất).
