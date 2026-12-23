# Agent Registry (Tân, review: Tâm)

Vòng loại (developer-hosted): developer đăng ký slug, nộp manifest; admin duyệt từng
version. Không có image: agent chạy trên máy developer.

## Quy tắc trong DB

- `agents`: slug và chủ sở hữu không đổi, không xoá được.
- `agent_versions`: nội dung (manifest, digest, version) bất biến, không xoá được.
  Trạng thái chỉ đi `pending -> approved` hoặc `pending -> rejected`, một lần.
- `version_reviews`: mỗi version tối đa một dòng duyệt (reviewer, lý do, thời điểm,
  key), chỉ ghi thêm. Version chỉ rời `pending` khi đã có dòng duyệt cùng quyết định,
  nên ghi dòng duyệt trước rồi đổi trạng thái, trong cùng transaction.
- `idempotency_key` trên `agents` và `agent_versions` cho các POST tạo mới.

## API listing (`routes.py`)

- `POST /v1/agents` (chỉ developer, cần `Idempotency-Key`): đăng ký slug. Slug thuộc về
  người đăng ký đầu tiên; đăng ký lại slug đã có trả `409 conflict`.
- `POST /v1/agents/{id}/versions` (chỉ chủ agent): nộp manifest, version mới luôn
  `pending`. Manifest kiểm bằng `validate_manifest` của Duy; sai schema, slug khác agent
  hoặc có connector (chưa có broker) trả `422 invalid_manifest`. Số version đã dùng trả
  `409 conflict`. Agent của người khác trả 404 y như không tồn tại.
- Gửi lại cùng key và cùng nội dung trả kết quả cũ; khác nội dung trả
  `409 idempotency_conflict`. INSERT chạy trong savepoint nên lỗi trùng chỉ huỷ dòng đó.

## Cửa công khai (`versions.py`)

- `approved_version(db, version_id)`: điều khoản của version đã duyệt, cho Rental.
- `version_owners(db, version_ids)`: developer sở hữu từng version, cho sổ cái.
