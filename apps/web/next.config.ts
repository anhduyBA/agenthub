import type { NextConfig } from "next";

// API không bật CORS, nên trình duyệt gọi /v1 cùng origin và Next chuyển tiếp.
// Next ghi địa chỉ này vào bản build: đổi AGENTHUB_API_URL thì phải build lại.
const api = process.env.AGENTHUB_API_URL ?? "http://127.0.0.1:4010";

const config: NextConfig = {
  output: "standalone",
  poweredByHeader: false,
  // gzip gom các sự kiện SSE lại rồi mới gửi, tiến độ sẽ tới trễ.
  compress: false,
  rewrites: async () => [{ source: "/v1/:path*", destination: `${api}/v1/:path*` }],
};

export default config;
