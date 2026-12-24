# Host (Châu, review: Duy)

Ghép máy developer, phiên WSS và trạng thái online.

| File | Việc |
|---|---|
| `routes.py` | Phát mã ghép, đổi mã lấy device token, danh sách máy, thu hồi |
| `session.py` | WSS `/v1/hosts/session`: xác thực, hello, heartbeat, chuyển khung run |
| `relay.py` | Các kết nối đang mở, trong bộ nhớ của tiến trình API |
| `presence.py` | Online/offline trong Redis, tự hết hạn |

- DB chỉ lưu SHA-256 của mã ghép và device token.
- Presence chỉ để hiển thị. Giao việc dựa vào kết nối thật, nên Redis hỏng thì catalog báo
  offline chứ run và tiền không sai.
- Mỗi máy một kết nối. Kết nối mới thay kết nối cũ, run đang chạy ở kết nối cũ kết thúc.
- Hello chỉ được nhận digest đã duyệt của chính developer đó.

| Mã đóng WSS | Ý nghĩa | Host nên làm |
|---|---|---|
| 4403 | Máy bị thu hồi | Dừng hẳn |
| 4408 | Thiếu hello hoặc mất heartbeat | Kết nối lại |
| 4409 | Có kết nối mới của cùng máy | Dừng, đang có bản khác chạy |
| 1008, 1009 | Sai giao thức, khung quá 256 KiB | Sửa host |

Bị từ chối trước khi mở WSS thì nhận HTTP 401 (token sai) hoặc 403 (đã thu hồi).
