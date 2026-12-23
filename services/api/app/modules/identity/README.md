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
