# Identity (Tân, review: Thạch)

Vòng loại: 3 tài khoản tạo sẵn (end_user, developer, admin), đăng nhập bằng email và
mật khẩu, token Bearer. User A không đọc được dữ liệu của user B.

- Mật khẩu hash bằng Argon2id (`passwords.py`).
- Phiên đăng nhập lưu trong `identity.sessions`, chỉ lưu sha256 của token, thu hồi được.
- Tạo tài khoản demo (chạy lại không tạo trùng, không đổi mật khẩu đã có):

```powershell
docker compose -f infra/docker-compose.yml --env-file .env exec api alembic upgrade head
docker compose -f infra/docker-compose.yml --env-file .env exec -e AGENTHUB_SEED_PASSWORD=<mat-khau> api python -m app.modules.identity.seed
```

Email: `enduser@agenthub.local`, `developer@agenthub.local`, `admin@agenthub.local`.

## API

- `POST /v1/auth/login` (cần header `Idempotency-Key`): trả `access_token` hạn 12 giờ và
  thông tin tài khoản. Sai email hay sai mật khẩu đều trả cùng một lỗi 401.
- `GET /v1/auth/me` với `Authorization: Bearer <token>`.
- Route của module khác lấy người gọi qua `current_principal` (trong `review/routes.py`):
  token thiếu, sai, hết hạn hoặc đã thu hồi đều trả 401.

Khác hợp đồng: gửi lại cùng `Idempotency-Key` vẫn nhận token mới, vì muốn trả lại token
cũ thì phải lưu token gốc trong DB.
