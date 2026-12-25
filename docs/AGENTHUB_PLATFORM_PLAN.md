# AgentHub — kế hoạch sản phẩm, kiến trúc và SRS

**Bản nháp v0.1 · 17/12/2026 · nhánh `longt` · nhóm 4 developer**

> Tài liệu này là nguồn định hướng cho thiết kế **developer-hosted**. Hai file `.docx`, `docs/manifest.example.yaml` và ADR 0001 mô tả phương án cũ trong đó nền tảng tự host agent, model và connector; các phần đó cần được cập nhật sau khi nhóm duyệt tài liệu này. Các con số về thời gian, tải và phí bên dưới là mục tiêu đề xuất, chưa phải cam kết sản phẩm.

## 1. Mục tiêu và ranh giới sản phẩm

AgentHub là sàn để developer đăng agent và end user thuê agent hoàn thành một công việc hoặc sử dụng theo thời gian. **Agent, model và mã connector chạy trên máy/VM do developer quản lý**; laptop hoặc PC cá nhân có thể là host đầu tiên. Nền tảng vận hành danh mục, danh tính, kết nối hai phía, cấp quyền theo hợp đồng thuê, theo dõi trạng thái, xử lý giao dịch và chia doanh thu. Nền tảng không cấp model key hay chạy agent thay developer.

| Bên | Sở hữu và vận hành | Không thể giả định |
| --- | --- | --- |
| Developer | Mã agent, máy host, model hoặc CLI/API được phép dùng, connector/MCP server, giá niêm yết, hỗ trợ khách | Laptop luôn online; chi phí model được nền tảng kiểm chứng |
| End user | Đề bài, dữ liệu, quyền connector, ngân sách và quyết định thuê | Dữ liệu vẫn bí mật với developer sau khi chạy trên máy của họ |
| AgentHub | Web/API, catalog, hợp đồng thuê, relay, consent, credential broker giới hạn, thanh toán qua PSP, sổ cái, kiểm duyệt và audit | Có quyền truy cập model key của developer; có thể tự giữ tiền như một ví được cấp phép |
| PSP | Thu tiền, hoàn tiền, chuyển tiền cho seller theo sản phẩm và thị trường được hỗ trợ | Mọi PSP đều hỗ trợ giữ tiền dài hạn hay mô hình escrow |

**Mục tiêu MVP:** một developer đăng một agent; máy developer kết nối outbound; một end user xem giá, cấp quyền cho một connector đọc dữ liệu, thanh toán test mode, gửi tác vụ, nhận kết quả và biên nhận; developer nhìn thấy thu nhập và phí sàn. **Chưa làm trong MVP:** ví tiền nạp sẵn, chạy mã tùy ý trên máy sàn, nhiều loại connector có quyền ghi, tự động chia phí model theo token, hứa hẹn bảo mật tuyệt đối khỏi developer, SLA cho laptop của seller.

### Thực trạng repository ngày lập kế hoạch

- Đã có: Compose cho PostgreSQL/pgvector, Redis, MinIO; API FastAPI chỉ có `GET /health`; 3 bài test hạ tầng; Jenkinsfile build/test/deploy bộ khung đó.
- Chưa có: identity, catalog, rental, billing thật, relay, developer host, SDK, giao diện web, MCP connector, thanh toán, kiểm duyệt agent. Các thư mục `apps/web`, `services/runner`, `services/gateway`, `packages/sdk-python` hiện chủ yếu là README.
- `services/runner` của thiết kế cũ sẽ trở thành **dispatch/relay control plane**, không khởi động container agent trên server. `services/gateway` sẽ trở thành **connector credential broker** giới hạn, không proxy model cho mọi agent.

## 2. Hành trình người dùng

1. Developer tạo tài khoản, khai báo tổ chức/payout, cài `agenthub host` trên máy của mình và ghép máy với tài khoản bằng mã một lần.
2. Developer cấu hình adapter model/CLI **trên máy của họ**, đăng manifest agent có version, mô tả input/output, connector cần dùng, quyền, giá và điều kiện sẵn sàng. Nền tảng kiểm tra schema, thử nghiệm có kiểm soát và duyệt listing.
3. End user tìm agent, xem giá, trạng thái online, nhà cung cấp, loại dữ liệu sẽ gửi tới developer và phạm vi connector. Họ cấu hình các trường công khai và cấp từng quyền cần thiết.
4. Nền tảng tạo rental, xác nhận khả năng thanh toán qua PSP, rồi gửi job qua kết nối outbound đang mở tới host của developer. Host xác nhận nhận job trước khi tính thời gian.
5. Agent chạy local; connector/MCP của developer dùng quyền gắn với rental/run; kết quả và sự kiện tiến độ trở về end user qua relay. End user có thể hủy và xem biên nhận.
6. Hệ thống chốt phí hợp lệ, ghi sổ cái, khấu trừ hoa hồng, yêu cầu PSP payout cho developer theo chu kỳ và hỗ trợ hoàn tiền/tranh chấp.

```mermaid
flowchart LR
    EU[End user / trình duyệt] --> WEB[Web marketplace]
    DEV[Developer / trình duyệt] --> WEB
    WEB --> API[Control plane API]
    API --> DB[(PostgreSQL: catalog, rental, ledger)]
    API --> Q[(Redis: lease, queue, presence)]
    API --> PSP[PSP: charge, refund, payout]
    API --> RELAY[Relay: WSS, event stream]
    RELAY <-->|Kết nối outbound TLS| HOST[AgentHub Host trên PC/VM developer]
    HOST --> ADAPTER[Adapter: HTTP / Codex / Claude / AGY]
    ADAPTER --> MODEL[Model và tài khoản AI của developer]
    HOST --> MCP[MCP connector của developer]
    MCP --> BROKER[Credential broker: capability theo run]
    BROKER --> EXT[Dịch vụ của end user, ví dụ Drive]
    API --> BROKER
```

**Ranh giới tin cậy:** AgentHub xác thực và giới hạn quyền, nhưng host do developer kiểm soát. Developer có thể xem input, output và dữ liệu tool đã đến host. UI phải nói rõ điều này trước khi thuê. Với connector nhạy cảm, host **không nhận refresh token hoặc API key dài hạn**; broker giữ token và chỉ thực hiện thao tác đã được end user đồng ý. Broker là lớp giữ quyền, không phải nơi chạy agent hay model.

## 3. Kiến trúc kỹ thuật đề xuất

### 3.1 Control plane trên server

- **FastAPI modular monolith** cho Identity, Catalog, Rental, Run, Connector Grant, Billing, Review/Admin. Mỗi module có interface riêng, migration và test riêng; không import model DB của module khác. Giữ ý tưởng modular monolith của ADR 0001, thay đổi nơi chạy agent.
- **Relay/dispatcher** là tiến trình hoặc module tách khi cần scale. AgentHub Host chủ động mở `wss://` tới relay nên không cần mở cổng inbound trên laptop, NAT hay IP cố định. Device token riêng cho từng máy, heartbeat, reconnect và lease cho từng run.
- **PostgreSQL** giữ metadata, version agent, rental, run, ledger bất biến và audit. **Redis** dùng presence/lease/queue ngắn hạn; không là nguồn sự thật của tiền. **MinIO/S3** chỉ giữ artifact do user cho phép, có TTL và quyền theo rental.
- **Credential broker** lưu tham chiếu secret trong vault/KMS, đổi OAuth token và thực thi các thao tác allowlist bằng capability ngắn hạn. Không làm proxy HTTP tùy ý tới URL do developer đưa vào.
- **Payment adapter** nói chuyện với PSP; webhook được xác thực và xử lý idempotent. UI “số dư chờ/đã trả” phản ánh ledger và PSP, không tự phát hành ví nạp sẵn.

### 3.2 Developer Host trên laptop/PC/VM

- `agenthub host login` ghép máy; `agenthub host serve` giữ kết nối outbound, công bố agent version và năng lực host, nhận một job theo lease, dừng khi timeout/cancel và gửi event có số thứ tự.
- Adapter đầu tiên nên là **HTTP/local process** với hợp đồng JSON rõ ràng; thêm `codex exec`, `claude -p`, `agy -p` qua adapter riêng sau khi kiểm tra phiên bản, cơ chế output, quyền và **điều khoản thương mại**. Không nhận chuỗi shell tùy ý từ manifest. Chạy subprocess trong workspace tạm với giới hạn thời gian/tài nguyên và policy tool rõ ràng.
- Model key, tài khoản CLI và chi phí model thuộc developer. Nền tảng chỉ biết adapter/khả năng được công bố; token count do host gửi là telemetry, **không là căn cứ tính tiền** khi chưa có chứng từ kiểm chứng độc lập.
- Máy offline thì listing hiện “không sẵn sàng”; job chưa được host nhận không thu phí. Host reconnect dùng device ID và resume cursor; duplicate offer cùng `run_id` không được chạy hai lần.

### 3.3 Connector và cấu hình của end user

Developer đăng **connector descriptor** kèm agent: tên tool/MCP server, chức năng, `inputSchema`/`outputSchema`, OAuth scopes hoặc quyền cần thiết, các trường cấu hình không bí mật theo JSON Schema. Platform sinh form cấu hình từ descriptor đã kiểm duyệt; end user chỉ cấp tập quyền là giao giữa manifest yêu cầu và những gì họ đồng ý.

| Cách cấp quyền | MVP | Ranh giới |
| --- | --- | --- |
| Tham số không bí mật: folder ID, locale, định dạng đầu ra | Có | Lưu theo rental; validate schema và giới hạn độ dài |
| OAuth qua broker cho một connector đọc dữ liệu được duyệt | Có | Platform giữ refresh token; host chỉ có capability theo `rental_id/run_id/tool/scope/expiry`; broker chặn URL và action ngoài allowlist |
| API key hoặc OAuth token gửi thẳng tới host developer | Không mặc định | Nếu bổ sung, cần consent nổi bật: developer có thể truy cập và sao chép credential; có nút revoke và giới hạn scope/thời gian |
| Connector tự viết cho mọi dịch vụ, quyền ghi/xóa | Sau MVP | Cần review, policy và cơ chế phê duyệt thao tác ghi riêng |

MCP là chuẩn giao tiếp tool **ở phía developer host**; chọn phiên bản SDK/MCP cụ thể khi bắt đầu coding, hỗ trợ version negotiation và không tự chế biến thể JSON-RPC. OAuth cho MCP qua HTTP tuân theo tài liệu MCP; connector chạy stdio trên host lấy credential từ môi trường local phù hợp với chuẩn, không tự giả lập OAuth HTTP. [MCP Authorization](https://modelcontextprotocol.io/specification/2026-07-28/basic/authorization).

### 3.4 Hợp đồng manifest v1alpha1

`docs/manifest.example.yaml` hiện là định dạng cũ. Trước khi đổi file mẫu, chốt schema và OpenAPI bằng PR riêng. Bản đề xuất:

```yaml
apiVersion: agenthub.io/v1alpha1
kind: Agent
metadata:
  slug: invoice-reader
  version: 0.1.0
  displayName: Invoice Reader
spec:
  execution:
    location: developer_host
    adapter: local_http        # host ánh xạ tới cấu hình local; không nhận shell command
    timeoutSeconds: 300
    maxConcurrentRuns: 1
  inputSchema:
    type: object
    required: [question]
    properties:
      question: {type: string, maxLength: 4000}
  outputSchema:
    type: object
    required: [answer]
    properties:
      answer: {type: string}
  connectors:
    - id: google_drive_read
      protocol: mcp
      authMode: brokered_oauth
      scopes: [drive.readonly]
      configSchema:
        type: object
        properties:
          folderId: {type: string, maxLength: 128}
  pricingPlans:
    - id: per_run_v1
      mode: per_successful_run
      currency: USD
      amountMinor: 500
    - id: per_minute_v1
      mode: active_minute
      currency: USD
      amountMinor: 50
      maxMinutes: 30
  disclosures:
    developerCanReadTaskData: true
    dataRetentionDaysOnHost: 0
```

Manifest bất biến theo `slug + version + digest`; thay đổi scope, giá hoặc adapter tạo version mới. Rental lưu **snapshot** giá, quyền, disclosure và version tại thời điểm thuê; không áp giá mới hồi tố. Platform validate JSON Schema và mô tả tool trước khi publish. `disclosures` là lời khai của developer, cần điều khoản và audit; platform không thể tự xác minh việc xóa dữ liệu trên máy riêng.

### 3.5 Giao thức Run v1

Control plane cấp `run_id`, `lease_id`, `idempotency_key` và deadline. Mọi frame có `v`, `type`, `event_id`, `run_id`, `seq`, `sent_at`; các frame từ host được xác thực theo device session. Loại tối thiểu: `host.hello`, `host.heartbeat`, `run.offer`, `run.accept`, `run.reject`, `run.started`, `run.progress`, `run.result`, `run.failed`, `run.cancel`, `run.cancelled`. `seq` tăng đơn điệu theo run; duplicate được ACK nhưng không phát lại công việc.

```json
{
  "v": 1,
  "type": "run.offer",
  "event_id": "uuid",
  "run_id": "uuid",
  "lease_id": "uuid",
  "seq": 1,
  "sent_at": "2026-12-17T10:00:00Z",
  "deadline_at": "2026-12-17T10:05:00Z",
  "agent_version_digest": "sha256:...",
  "input": {"question": "Tóm tắt hóa đơn trong folder đã cấp quyền"},
  "connector_capabilities": ["google_drive_read"]
}
```

Đây là **wire contract đề xuất**, chưa phải API đang chạy. Input nhỏ đi trong frame; artifact lớn dùng URL ký ngắn hạn và giới hạn kích thước. Capability thực là token ràng buộc run/tool, không phải chuỗi tên trong ví dụ. Mọi message và lỗi sẽ có JSON Schema trong bước 0.

```mermaid
sequenceDiagram
    actor U as End user
    participant P as Platform API + PSP
    participant R as Relay
    participant H as Developer Host
    participant C as Connector broker
    U->>P: Chọn agent, consent, ngân sách, POST /runs
    P->>P: Kiểm tra rental + giá snapshot + xác nhận thanh toán
    P->>R: run.offer(run_id, lease, deadline)
    R->>H: Gửi qua kết nối outbound đang mở
    H-->>R: run.accept
    R-->>P: Host đã nhận; bắt đầu tính active time
    H->>C: Gọi tool với capability theo run
    C-->>H: Dữ liệu đã được cho phép
    H-->>R: progress/result(seq tăng dần)
    R-->>U: Event stream và kết quả
    P->>P: Chốt phí, ghi ledger, yêu cầu PSP capture/transfer
    P-->>U: Biên nhận + nút khiếu nại
```

Trạng thái run: `created → offered → accepted → running → succeeded | failed | cancelled | timed_out`. `offered` hết hạn mà chưa `accepted` thì trả về `unavailable`, giải phóng khoản giữ; mất heartbeat khi `running` thì `interrupted`, dừng đồng hồ và đưa vào xử lý theo hợp đồng. Không tự chạy lại tác vụ có side effect; chỉ retry khi adapter khai báo idempotent và end user đồng ý.

## 4. Tiền, hoa hồng và khả năng kiểm chứng

**MVP ưu tiên giá cố định theo tác vụ thành công.** End user thấy tổng giá trước khi chạy; PSP xác nhận thanh toán; chỉ capture/chốt sau khi kết quả hợp lệ hoặc qua cửa sổ chấp nhận định nghĩa trong hợp đồng. Với run dài, phải kiểm tra thời hạn authorization của PSP và dùng luồng charge/refund thích hợp, không giả định có thể giữ authorization vô hạn. Job bị từ chối, host offline trước ACK, lỗi do host hoặc hủy trong thời gian miễn phí thì không thu theo quy tắc công bố. Phí model/CLI do developer tự gánh và tính trong giá bán; sàn thu tỷ lệ hoa hồng trên **giá dịch vụ đã chốt** (ví dụ cấu hình 15%, chưa phải giá chính thức).

**Giá theo thời gian** triển khai sau fixed-price: đo phút active mà relay quan sát từ `run.accept` tới hoàn thành/hủy/mất heartbeat, theo lease có hạn và trần ngân sách. Không thu phút khi host offline, job nằm trong hàng đợi, hoặc đã hủy; end user có thể xem đồng hồ và dừng. Thời gian online không chứng minh chất lượng công việc nên cần biên nhận, hoàn tiền và tranh chấp.

Quy tắc tiền phải dùng **đơn vị nhỏ nhất của tiền tệ** và snapshot trên rental: `gross_fixed = amount_minor` khi run đủ điều kiện; `gross_time = min(cap_minor, round_half_up(active_ms × rate_minor_per_minute / 60000))`; `platform_fee = round_half_up(gross × fee_bps / 10000)`; `developer_share = gross − platform_fee − provider_fee` theo hợp đồng công bố. Chỉ làm tròn một lần khi chốt run; refund/chargeback ghi bút toán bù. Ví dụ phí tác vụ 5,00 USD, hoa hồng 15% thì phí sàn 0,75 USD và phần developer trước phí PSP là 4,25 USD.

Các bảng `PaymentAttempt`, `LedgerEntry`, `Transfer`, `Refund`, `Dispute` lưu bút toán append-only và liên kết `rental_id/run_id`. Webhook PSP xử lý lặp an toàn bằng `provider_event_id`; tất cả lệnh tạo run, capture, refund, payout có idempotency key. Mỗi kỳ đối soát tổng ledger với PSP; sai lệch khóa payout và cảnh báo admin. Tên “escrow” chỉ dùng khi sản phẩm PSP và pháp lý thị trường thực sự hỗ trợ. Giai đoạn đầu dùng PSP test mode; **không tự triển khai ví nạp tiền**. Với thị trường Hong Kong, ví lưu giá trị dùng để trả bên thứ ba có thể thuộc phạm vi cấp phép của HKMA, nên cần quyết định thị trường và tư vấn pháp lý trước khi giữ tiền thật. [HKMA về stored value facilities](https://www.hkma.gov.hk/eng/smart-consumers/e-wallets-and-prepaid-cards/), [Stripe Connect: separate charges and transfers](https://docs.stripe.com/connect/separate-charges-and-transfers).

## 5. Dữ liệu và API v1

```mermaid
erDiagram
    USER ||--o{ AGENT : publishes
    USER ||--o{ RENTAL : buys
    USER ||--o{ DEVELOPER_HOST : owns
    AGENT ||--o{ AGENT_VERSION : has
    AGENT_VERSION ||--o{ RENTAL : selected_by
    RENTAL ||--o{ CONNECTOR_GRANT : authorizes
    RENTAL ||--o{ RUN : contains
    DEVELOPER_HOST ||--o{ RUN : executes
    RUN ||--o{ RUN_EVENT : emits
    RUN ||--o{ LEDGER_ENTRY : accounts_for
    RENTAL ||--o{ PAYMENT_ATTEMPT : funds
    PAYMENT_ATTEMPT ||--o{ REFUND : may_create
    RUN ||--o{ DISPUTE : may_create
```

| API/contract ưu tiên | Mục đích | Quy tắc chính |
| --- | --- | --- |
| `POST /v1/hosts/pair`, `GET /v1/hosts` | Ghép/thu hồi thiết bị developer | Mã một lần, device token riêng, quyền tối thiểu |
| `GET /v1/hosts/session` (WebSocket) | Kết nối outbound của host | Xác thực device, heartbeat, resume cursor, lease |
| `POST /v1/agents`, `POST /v1/agents/{id}/versions` | Đăng manifest/version | Schema + digest + review, không ghi đè version đã bán |
| `GET /v1/agents`, `GET /v1/agents/{id}` | Catalog | Giá snapshot mẫu, disclosure, trạng thái host |
| `POST /v1/rentals`, `GET /v1/rentals/{id}` | Thuê | Kiểm tra giá/quyền; idempotent; trạng thái thanh toán |
| `POST /v1/connector-grants`, `DELETE /v1/connector-grants/{id}` | Consent/revoke | Scope tối thiểu, audit, revoke tức thời với run mới |
| `POST /v1/runs`, `POST /v1/runs/{id}/cancel` | Giao việc/hủy | Trần ngân sách, lease, idempotency key |
| `GET /v1/runs/{id}/events` | SSE cho người thuê | Chỉ chủ rental/admin có quyền; resume theo event ID |
| `POST /v1/payments/checkout`, `POST /v1/webhooks/psp` | Thu tiền/đối soát | Xác thực webhook, trạng thái PSP là nguồn sự thật |
| `GET /v1/earnings`, `POST /v1/disputes` | Thu nhập/khiếu nại | Chỉ hiện ledger được phép; audit quyết định |

OpenAPI, JSON Schema cho manifest và connector descriptor, cùng bảng trạng thái phải được merge **trước** implementation phụ thuộc. Thay đổi wire protocol/giá/quyền yêu cầu version mới và migration; không đổi âm thầm.

## 6. SRS — yêu cầu phần mềm

### 6.1 Yêu cầu chức năng

| ID | Yêu cầu có thể kiểm thử | Tiêu chí nghiệm thu |
| --- | --- | --- |
| FR-01 | Đăng nhập end user/developer/admin và phân quyền | User A không đọc/sửa rental, dữ liệu hay payout của B; audit thao tác admin |
| FR-02 | Developer ghép/thu hồi host | Mã ghép hết hạn; token bị thu hồi làm WSS ngắt và không nhận run mới |
| FR-03 | Host báo hiện diện/năng lực | Heartbeat 15 giây; mất 3 nhịp chuyển offline và catalog cập nhật |
| FR-04 | Developer đăng agent version + manifest | Validate schema/digest; version đã publish bất biến; review trước khi bán |
| FR-05 | Catalog tìm/lọc/xem agent | Hiện giá, tác giả, disclosure, connector, trạng thái online và chính sách hoàn tiền |
| FR-06 | End user tạo rental | Lưu snapshot giá, version, scopes, kỳ hạn, ngân sách và trạng thái PSP |
| FR-07 | End user cấu hình connector | Form từ JSON Schema; secret không hiện trong log/API response; consent theo scope |
| FR-08 | Broker cấp quyền connector theo run | Capability hết hạn, gắn rental/run/tool; revoke chặn call tiếp theo |
| FR-09 | Gửi run qua host developer | Không có host online thì từ chối rõ ràng và không thu phí; ACK tối đa 10 giây |
| FR-10 | Stream tiến độ/kết quả và hủy | SSE resume được; kết quả chỉ đến đúng renter; cancel được ACK hoặc timeout |
| FR-11 | Adapter thực thi agent local | Timeout, giới hạn concurrency, thư mục tạm riêng, lỗi CLI được chuẩn hóa |
| FR-12 | Tính giá theo tác vụ | Chỉ chốt một lần trên kết quả hợp lệ; retry webhook/run không tạo charge đôi |
| FR-13 | Tính giá theo thời gian | Tính theo active lease, có trần, tạm dừng khi mất kết nối; UI thấy giá đang tăng |
| FR-14 | Hoa hồng và payout | Ledger cân bằng, công thức phí hiển thị, đối soát PSP trước payout |
| FR-15 | Hoàn tiền/tranh chấp | Có thời hạn và trạng thái; mọi quyết định ghi audit, không sửa bút toán cũ |
| FR-16 | Developer xem số liệu | Thấy run, lỗi, thu nhập chờ và đã trả của chính mình |
| FR-17 | Admin review/khóa listing | Có lý do, lịch sử, xử lý khiếu nại, khóa host/agent ảnh hưởng run mới |
| FR-18 | Tương thích adapter | Ít nhất một adapter HTTP/local process chạy end-to-end; CLI adapters có contract test và cờ bật riêng |

### 6.2 Yêu cầu phi chức năng và an toàn

| ID | Mục tiêu kiểm thử ban đầu | Cách đo |
| --- | --- | --- |
| NFR-01 | API p95 < 500 ms ở 50 request/s cho catalog/rental không gồm PSP | Load test staging; lưu report |
| NFR-02 | Platform pilot uptime mục tiêu 99,5%; trạng thái host của developer tách riêng | Probe API/relay mỗi phút; dashboard hai loại availability |
| NFR-03 | Host không cần inbound port; tất cả kết nối qua TLS và device credential xoay vòng | Test NAT và token revoke/reconnect |
| NFR-04 | Không ghi raw token, prompt, file khách vào log mặc định; artifact có TTL và quyền theo rental | Kiểm tra log, access test và retention job |
| NFR-05 | Dữ liệu thanh toán/connector mã hóa at rest; secret đặt trong vault/KMS, không trong manifest | Scan repo/image/log; test quyền và audit |
| NFR-06 | Mọi mutation có idempotency key; event run có thứ tự và dedupe | Test gửi lặp, reconnect, webhook lặp |
| NFR-07 | Một host lỗi/offline không làm API hoặc host khác mất dịch vụ | Fault injection: ngắt mạng/kill host |
| NFR-08 | Backup PostgreSQL hằng ngày; mục tiêu pilot RPO 24h, RTO 4h | Diễn tập khôi phục hàng tháng |
| NFR-09 | Giới hạn input, artifact, số run đồng thời và ngân sách mỗi rental | Test vượt ngưỡng trả lỗi rõ ràng, không phát sinh phí |
| NFR-10 | Trace `request_id/rental_id/run_id` xuyên API–relay–host–broker–payment | Dashboard và báo cáo sự cố không lộ secret |

### 6.3 Kịch bản kiểm thử bắt buộc

1. Host offline trước ACK, offline giữa run, reconnect với offer trùng và end user hủy đúng lúc result đến: không chạy/thu tiền hai lần.
2. End user thu hồi Drive scope, hết hạn capability, đổi cấu hình folder: run mới không còn quyền cũ; quyền ghi không được gọi qua connector chỉ đọc.
3. PSP gửi webhook trùng, sai chữ ký hoặc đảo thứ tự; payout lỗi rồi retry: ledger vẫn cân và không trả hai lần.
4. Agent gửi progress/result của rental khác, payload quá lớn, lệnh CLI thất bại, timeout, cố gọi endpoint broker ngoài allowlist: bị từ chối và có audit.
5. End-to-end test mode: developer publish → online → user thuê/config → run → kết quả → biên nhận → hoa hồng → refund/dispute.

## 7. Kế hoạch triển khai theo giai đoạn

Ước lượng cho **4 developer full time**, tính từ khi chốt phạm vi và đối tác thanh toán. Một bản demo “thin slice” có thể làm sớm hơn, còn sản phẩm thu tiền thật cần thêm review pháp lý, bảo mật và pilot.

| Giai đoạn | Thời lượng đề xuất | Việc cụ thể | Gate hoàn thành |
| --- | --- | --- | --- |
| 0. Chốt hợp đồng kỹ thuật | 1 tuần | Chọn use case đầu tiên; quyết định thị trường/PSP; chốt manifest, OpenAPI, Run protocol, trạng thái, phí và disclosure; mock cho web | 4 dev ký duyệt ADR/API; một flow trên giấy không còn điểm mơ hồ |
| 1. Thin slice không tiền thật | 2 tuần | Identity tối thiểu, catalog, host pairing/WSS, adapter local HTTP, offer/ACK/result, web run, ledger giả lập | Demo từ laptop developer qua NAT tới browser khác; offline không tính tiền |
| 2. Connector + CLI | 2 tuần | Một MCP connector đọc, consent/form, broker capability, adapter CLI đầu tiên được phép, review listing, test bảo mật | Một end user tự cấp quyền, run lấy đúng dữ liệu, revoke có hiệu lực |
| 3. Commerce test mode | 2 tuần | Rental snapshot, PSP test mode, fixed-price capture/refund, ledger kép, hoa hồng, earnings, dispute tối thiểu | Đối soát 10 luồng thành công/lỗi không chênh lệch; không charge đôi |
| 4. Time pricing và pilot | 2–3 tuần | Lease billing theo phút, giới hạn ngân sách, dashboard, retries, backup/restore, tải và fault test | 5–10 developer pilot, báo cáo lỗi/uptime/cost, xử lý tranh chấp mẫu |
| 5. Thu tiền thật | Sau pilot | KYC/payout, điều khoản, thuế, PSP production, review pháp lý nơi vận hành, hỗ trợ khách và quy trình sự cố | Có phê duyệt vận hành; test đối soát tiền thật giới hạn |

Nếu vẫn giữ mốc hồ sơ **03/01/2027** trong README cũ, thời gian còn lại chỉ đủ nhắm tới **một lát cắt** của giai đoạn 1: tài khoản tạo sẵn, một listing, một host kết nối outbound, một run trả kết quả và thanh toán giả lập. Đó là demo kỹ thuật, chưa phải sàn thu tiền thật.

### Backlog đầu tiên, chia cho 4 developer

Tên tạm **Bạn / Dev B / Dev C / Dev D**; thay bằng tên thật sau buổi planning. Mỗi task nên 1–3 ngày, có PR và người review khác chủ sở hữu. Cả nhóm cùng chịu trách nhiệm integration và test end-to-end.

| Module lớn / owner | Các task đầu tiên theo thứ tự | Phụ thuộc / người review |
| --- | --- | --- |
| **M1 — Platform, relay, vận hành / Bạn** | ADR kiến trúc và threat model; device pairing + revoke; WSS relay + presence; run lease/idempotency; Compose/Jenkins/staging; tracing + backup | Contract với M3/M4 trước khi code; Dev C review relay, Dev D review state/ledger |
| **M2 — Marketplace & trải nghiệm / Dev B** | UX flow và disclosure; catalog API/UI; trang developer publish/version; trang thuê và connector form; run SSE + cancel; dashboard lịch sử và earnings | Dùng OpenAPI/mock từ M1/M4; Bạn review API, Dev D review luồng giá/consent |
| **M3 — Developer Host, adapter, MCP / Dev C** | Host CLI `login/serve`; WSS client + reconnect/dedupe; adapter HTTP local; worker timeout/cancel; MCP connector đọc; contract test Codex/Claude/AGY khi được phép | M1 cung cấp Run protocol, M4 cung cấp capability; Bạn review bảo mật, Dev B review trải nghiệm developer |
| **M4 — Rental, connector grant, tiền / Dev D** | Rental/pricing snapshot; consent + broker capability; PSP test adapter/webhooks; ledger kép/fixed-price; refund/payout/earnings; time meter sau MVP | M1 cung cấp state/idempotency, M2 cung cấp UI; Bạn review ledger, Dev C review MCP boundary |

**Thứ tự khóa phụ thuộc:** (1) manifest + Run protocol + rental state + OpenAPI; (2) pairing/relay và mock catalog; (3) host adapter + web flow; (4) connector grant/broker; (5) PSP/ledger; (6) time pricing. Không để mỗi module tự định nghĩa `run_id`, giá, quyền hoặc lỗi theo cách khác nhau.

**Definition of Done mỗi module:** schema/API có version; test unit + integration cho logic chính; không hard-code credential; lỗi và trạng thái hiển thị rõ; metric/trace có `run_id`; README và migration cập nhật; CI xanh; review chéo. Mỗi sprint có một demo từ browser end user tới host developer thật.

## 8. Rủi ro và quyết định cần chốt

| Quyết định/rủi ro | Hướng xử lý trước khi code production |
| --- | --- |
| **Dùng tài khoản CLI cá nhân để phục vụ nhiều khách** | CLI headless là khả thi về kỹ thuật, nhưng điều khoản từng nhà cung cấp khác nhau. Không dùng hoặc bán lại quota/tài khoản cá nhân cho thuê nếu chưa được cho phép; ưu tiên API/commercial account của developer. Google nêu rõ không chia sẻ/pool/resell entitlement Antigravity, dù cho phép gọi harness nguyên bản qua headless. Kiểm tra tương tự với OpenAI/Anthropic theo gói và use case cụ thể trước khi bật adapter thương mại. |
| **Máy developer thấy dữ liệu end user** | Công bố trước khi thuê, chọn use case ít nhạy cảm trước, hạn chế dữ liệu và retention; broker chỉ giữ secret khỏi host, không thể giấu dữ liệu tool mà agent cần đọc. |
| **Laptop offline, mạng chập chờn** | Presence rõ trên catalog, ACK/lease/timeouts, không thu tiền khi chưa nhận job, không tự retry việc có side effect. |
| **Gian lận giá theo token/thời gian** | MVP dùng giá fixed-price theo kết quả; phút active do relay quan sát; token usage từ host chỉ tham khảo. Có trần ngân sách, khiếu nại và đánh giá seller. |
| **Connector tùy ý có thể truy cập dữ liệu/URL ngoài scope** | Chỉ duyệt connector có allowlist/action mapping; không làm generic credential proxy hoặc chấp nhận URL tùy ý trong MVP. |
| **Tiền giữ hộ, payout, thuế, KYC** | Chọn quốc gia bán đầu tiên và PSP hỗ trợ marketplace; làm test mode trước, xem xét pháp lý/KYC/thuế trước khi thu tiền thật. |
| **Lựa chọn use case đầu tiên** | Chọn một tác vụ có input/output đo được, connector chỉ đọc và giá cố định; ví dụ đọc hóa đơn từ một folder Drive. |

## 9. Tài liệu tham chiếu và trạng thái quyết định

- Repo hiện tại: `README.md`, `infra/README.md`, `docs/adr/0001-modular-monolith.md` và hai file thiết kế `.docx` trong `docs/`. Quyết định chuyển sang developer-hosted trong tài liệu này **cần ADR mới** khi nhóm chốt; không tiếp tục triển khai sandbox/model gateway tập trung theo tài liệu cũ.
- CLI automation: [Codex `codex exec`](https://learn.chatgpt.com/docs/non-interactive-mode), [Claude Code `claude -p`](https://code.claude.com/docs/en/headless), [Antigravity CLI headless](https://antigravity.google/docs/cli/headless/). Khả năng chạy headless không đồng nghĩa được phép bán lại quyền sử dụng model; xem [Antigravity terms](https://antigravity.google/terms/) và điều khoản gói tương ứng.
- Connector: [MCP Authorization](https://modelcontextprotocol.io/specification/2026-07-28/basic/authorization). Thanh toán: [Stripe Connect overview](https://docs.stripe.com/connect), [HKMA về ví lưu giá trị](https://www.hkma.gov.hk/eng/smart-consumers/e-wallets-and-prepaid-cards/). Đây là nguồn tham khảo thiết kế; đối tác thanh toán và quyền hoạt động phụ thuộc thị trường thực tế.
