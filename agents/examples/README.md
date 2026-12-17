# Agent mẫu (Duy, review: Tâm)

Hai agent chạy theo [ADR 0002](../../docs/adr/0002-agent-runtime-contract.md): JSON vào stdin, JSON ra stdout, gọi model qua Model Gateway, không giữ key.

| Agent | Làm gì | Input | Output chính |
| --- | --- | --- | --- |
| `invoice-extractor` | Trích dữ liệu hoá đơn tiếng Anh hoặc Trung phồn thể | `{"text": ...}` | nhà cung cấp, số hoá đơn, ngày ISO, tiền tệ ISO, tổng, dòng hàng, cảnh báo |
| `support-reply` | Soạn trả lời khách song ngữ từ kho kiến thức | `{"message", "kb": [...], "company"}` | ngôn ngữ, danh mục, có chuyển người thật không, câu trả lời |

Model chỉ đọc và viết. Những phần cần chắc chắn được làm bằng code để ổn định và test được:
- Chuẩn hoá số tiền, tiền tệ và ngày.
- Đối chiếu tổng dòng hàng với tổng hoá đơn.
- Nhận diện ngôn ngữ.
- Chuyển người thật khi tin nhắn có từ nhạy cảm, như luật sư, 投訴, 消委會.

Hai agent này thuộc nhóm Tài chính & Kinh doanh, ngách tạm chọn là doanh nghiệp nhỏ ở Hong Kong. Chốt ngách xong (21/12) thì sửa prompt và bộ eval cho khớp.

## Chạy thử một lượt

```
cd agents/examples/invoice-extractor
set AGENTHUB_GATEWAY_URL=http://localhost:4000      # LiteLLM proxy hoặc gateway của Tâm
echo {"text": "INVOICE INV-1\nTotal HK$100"} | python -m agent
```

Build image: `docker build -t invoice-extractor:0.1.0 agents/examples/invoice-extractor`.

## Việc tiếp theo
- 22/12: chạy eval với gateway thật của Tâm, sửa prompt đến khi đạt từ 80% trở lên.
- Bán kết: `invoice-extractor` đọc file từ Google Drive qua Connector Hub (`gdrive.read`), thêm 1–3 agent.

## Chạy eval với model thật (gateway tạm)

Trong lúc chờ Model Gateway của Tâm, dùng LiteLLM chạy trên máy. Tên model trùng với manifest, nên đổi sang gateway thật chỉ cần đổi `AGENTHUB_GATEWAY_URL`.

1. Sao chép `.env.example` thành `.env` ở gốc repo. Điền `GEMINI_API_KEY` (miễn phí, lấy ở https://aistudio.google.com/apikey) hoặc `ANTHROPIC_API_KEY` (trả phí).
2. Cửa sổ 1: `.\scripts\dev-gateway.ps1`. Lần đầu script tự cài LiteLLM và tự sinh `LITELLM_MASTER_KEY` vào `.env`. Gateway chỉ nghe trên `127.0.0.1:4000` và từ chối request không có khoá.
3. Cửa sổ 2: `.\scripts\eval-live.ps1` chạy bằng Gemini miễn phí. Thêm `-Model claude-sonnet-5-5` để chạy bằng Claude. Báo cáo được ghi vào `reports/` (đã gitignore).

Gói miễn phí của Gemini giới hạn số request mỗi phút, nên script chạy từng case một. Google có thể dùng dữ liệu gửi qua gói miễn phí để cải thiện sản phẩm: chỉ chạy dữ liệu mẫu, không dùng hoá đơn hay tin nhắn thật của khách.
