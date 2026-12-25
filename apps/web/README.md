# Web app (Thạch, review: Duy)

Marketplace, trang task, developer console và màn duyệt của admin.
Next.js, TypeScript, Tailwind. Kiểu dữ liệu theo [OpenAPI](../../openapi/agenthub.v1.yaml).

## Chạy

Cần Node 20.9 trở lên. Mặc định web nối mock ở cổng 4010, chỉ để xem màn hình:

```bash
python scripts/mock_api.py --port 4010   # terminal 1, từ gốc repo
cd apps/web && npm ci && npm run dev     # terminal 2, mở http://localhost:3000
```

Mock luôn trả vai người thuê. Muốn đi hết luồng thì nối API thật:

```bash
AGENTHUB_API_URL=http://127.0.0.1:8000 npm run dev
# PowerShell: $env:AGENTHUB_API_URL="http://127.0.0.1:8000"; npm run dev
```

Hoặc chạy cả web lẫn API bằng Compose, xem [infra](../../infra/README.md). `AGENTHUB_API_URL` được ghi vào bản
build, đổi địa chỉ thì phải build lại.

Kiểm tra trước khi mở PR: `npm run typecheck && npm test && npm run build`.

## Màn hình

| Đường dẫn | Vai | Việc |
|---|---|---|
| `/catalog` | Mọi người | Danh sách agent, giá, online |
| `/catalog/:id` | Mọi người | Điều khoản, disclosure, nút thuê |
| `/rentals/:id/new-task` | Người thuê | Nhập dữ liệu, xác nhận giữ tiền |
| `/tasks`, `/tasks/:id` | Người thuê | Tiến độ trực tiếp, huỷ, kết quả, biên lai |
| `/developer` | Developer | Ghép và ngắt máy, nộp manifest, thu nhập |
| `/admin/review` | Admin | Duyệt hoặc từ chối, bắt buộc lý do |

## Quy ước

- Trình duyệt chỉ gọi `/v1` cùng origin, Next chuyển tiếp tới API vì API không bật CORS.
- Mọi lời gọi đi qua `src/lib/api.ts`. Gửi lại thì giữ nguyên `Idempotency-Key` (`RetryKey`).
- SSE đọc bằng `fetch` trong `src/lib/run.ts`, nối lại sau 3 giây bằng `Last-Event-ID`.
- `POST /v1/runs` trả 202 cả khi máy offline: luôn đọc `state`.
- Số tiền đã thu lấy từ sổ cái, phí huỷ lấy từ `cancel_charge_percent` của rental, không ghi cứng.
- Chữ trên giao diện viết tiếng Anh. Không lưu input hay output vào trình duyệt.

## Đang chờ API

| Thiếu | Web đang làm tạm |
|---|---|
| `GET /v1/agents/{id}/versions` có trong OpenAPI nhưng API trả 405 | Console suy "Published" từ catalog. Bản bị từ chối vẫn hiện "Submitted" |
| API liệt kê rental, run và agent của tôi | Nhớ mã trong trình duyệt, đổi máy thì không thấy |
| `inputSchema` trong `Listing` | Form có sẵn cho hai agent mẫu, agent khác nhập JSON |
| API đăng xuất | Chỉ xoá token ở trình duyệt, token còn hạn trên server |
