# API: control plane (Tân, Thạch)

FastAPI modular monolith. Mỗi thư mục trong `app/modules` là một module, có schema Postgres riêng.

Hiện chỉ có entrypoint `app.main:app` và endpoint `GET /health` để kiểm tra container. Các module nghiệp vụ chưa được triển khai.
