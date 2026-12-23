# Billing & Usage (Tân, review: Duy)

Vòng loại: ví giả lập, sổ cái hold / capture. Usage event chỉ ghi thêm, không sửa.

## Sổ cái trên Postgres

`SqlRepository(db)` cài `LedgerRepository` của Duy (`app/modules/ledger`) trên bảng
`billing.ledger_transactions` và `billing.ledger_entries`. Logic tiền vẫn nằm ở `Ledger`.

```python
ledger = Ledger(SqlRepository(db))
runnable = rental_for_run(db, rental_id, actor.user_id)   # rental/access.py
db.add(run)                                              # run phải có trước khi hold
db.flush()
on_run_state(ledger, run.id, "created", runnable.terms)
db.commit()                                              # run và bút toán cùng một lần
```

- Không tự commit: người gọi commit trạng thái run và bút toán trong cùng transaction.
- Điều khoản tiền không lưu lại: suy ra qua run -> rental -> agent bằng
  `run.access.rentals_of_runs` và `rental.access.rental_terms`. Hold có điều khoản khác
  rental của run bị từ chối (`ValueError`).
- Mỗi run một hold và một bút toán chốt (capture **hoặc** release), giữ bằng index unique.
  Hai request chốt song song: request thua nhận lại bút toán thắng, `Ledger` báo
  `LedgerConflict` nếu khác loại.
- Cột `line` giữ thứ tự dòng, để đọc lại bút toán đúng như lúc ghi.

Chưa làm: API `/v1/ledger` và `/v1/earnings` vẫn đọc `MemoryRepository` của
`app.state.ledger`; chuyển sang SQL cần thống nhất với Duy.
