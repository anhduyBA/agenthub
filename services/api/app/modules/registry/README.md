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

## Cửa công khai (`versions.py`)

- `approved_version(db, version_id)`: điều khoản của version đã duyệt, cho Rental.
- `version_owners(db, version_ids)`: developer sở hữu từng version, cho sổ cái.
