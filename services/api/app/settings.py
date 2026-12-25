"""Tham số vận hành theo Appendix A của Business Rules, ghi đè bằng biến môi trường."""

import os


def _int(name: str, default: int, minimum: int = 1, maximum: int = 86_400) -> int:
    value = int(os.getenv(name, str(default)))
    if not minimum <= value <= maximum:
        raise ValueError(f"{name} must be in {minimum}..{maximum}")
    return value


# BR-18
HEARTBEAT_SECONDS = _int("HEARTBEAT_SECONDS", 15)
MISSED_HEARTBEATS = _int("MISSED_HEARTBEATS", 3)
# Run protocol v1: offer_expires_at không quá 10 giây sau khi gửi.
TASK_ACCEPT_SECONDS = _int("TASK_ACCEPT_SECONDS", 10, maximum=10)
# BR-19. Thời gian chạy và maxConcurrentRuns của agent lấy từ manifest.
MAX_PARALLEL_TASKS = _int("MAX_PARALLEL_TASKS", 1)
# BR-44
PAIRING_CODE_MINUTES = _int("PAIRING_CODE_MINUTES", 10)
PAIRING_CODE_MAX_ACTIVE = _int("PAIRING_CODE_MAX_ACTIVE", 5)
HOST_HELLO_TIMEOUT_SECONDS = _int("HOST_HELLO_TIMEOUT_SECONDS", 10)
# BR-21. Nhóm chốt 24/12/2026: huỷ luôn miễn phí. Rental ghim mức lúc thuê.
CANCEL_CHARGE_PERCENT = _int("CANCEL_CHARGE_PERCENT", 0, minimum=0, maximum=100)
REFUND_POLICY = (
    "You pay only for validated results. "
    + (
        f"Cancelling after the host accepts costs {CANCEL_CHARGE_PERCENT}% of the price. "
        if CANCEL_CHARGE_PERCENT
        else "Cancelling is free. "
    )
    + "Contact support to dispute a charge."
)

PRESENCE_TTL_SECONDS = HEARTBEAT_SECONDS * MISSED_HEARTBEATS
MAX_FRAME_BYTES = 256 * 1024
# Chừa chỗ cho phần còn lại của run.offer trong một khung 256 KiB.
MAX_INPUT_BYTES = 240 * 1024
