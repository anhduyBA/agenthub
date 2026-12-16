# ADR 0001: Modular monolith cho control plane

- Ngày: 15/12/2026
- Người quyết định: Duy (Tech Lead)
- Trạng thái: Đã chốt

## Bối cảnh
Nhóm 5 người, thời gian ngắn, không vận hành nổi nhiều microservice.

## Quyết định
Control plane là một codebase FastAPI (`services/api`), chia module rõ ranh giới, mỗi module một schema Postgres riêng. Tách riêng hai tiến trình vì khác yêu cầu bảo mật và tải: `services/runner` (chạy agent) và `services/gateway` (model + connector).

## Hệ quả
Module không import trực tiếp model DB của module khác, chỉ gọi qua interface của module đó. Khi một module cần scale, tách nó thành service mà không đổi API.
