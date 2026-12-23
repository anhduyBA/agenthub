# Catalog & Search (Tân, Duy chốt 23/12; người review: chờ chốt)

Vòng loại: API danh sách và chi tiết agent, công khai (không cần đăng nhập).

- `GET /v1/agents`: mỗi agent một dòng, là version **được duyệt** nộp sau cùng.
- `GET /v1/agents/{id}`: chi tiết theo `agent_id`. Agent chưa có version được duyệt trả
  `404 not_found`; id sai định dạng trả `422 invalid_request`.

Dữ liệu đọc qua `review.routes.get_store` (`SqlReviewStore.catalog()` trong
`registry/store.py`), nên test của Duy vẫn thay bằng `MemoryStore` được.

Chưa làm:

- `online` luôn `false`: cần trạng thái host từ relay của Châu.
- Tìm kiếm và lọc: chưa có trong hợp đồng v1.
