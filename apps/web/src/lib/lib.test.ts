import { readFileSync } from "node:fs";
import { afterEach, describe, expect, it, vi } from "vitest";
import { parse } from "yaml";
import { ApiError, errorText, newKey, post, RetryKey } from "./api";
import { inOrder, label, money } from "./format";
import { buildInput, KNOWN_INPUTS, parseJsonInput } from "./input";
import { parseManifest, statusOf } from "./manifest";
import { cancellation, chargedMinor } from "./receipt";
import { sseParser, type StreamEvent, watchRun } from "./run";
import { STATE_LABEL } from "./run-text";
import { safeNext, session } from "./session";
import type { LedgerEntry, Run, Version } from "./types";

const root = new URL("../../../../", import.meta.url);
const read = (path: string) => readFileSync(new URL(path, root), "utf8");

afterEach(() => {
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

describe("khớp với hợp đồng trong repo", () => {
  it("có nhãn cho mọi trạng thái run", () => {
    const states = JSON.parse(read("packages/contracts/run-state.v1.schema.json")).enum;
    expect(Object.keys(STATE_LABEL).sort()).toEqual([...states].sort());
  });

  it.each(["invoice-extractor", "support-reply"])("form của %s khớp inputSchema trong manifest", (dir) => {
    const manifest = parse(read(`agents/examples/${dir}/agenthub.yaml`));
    const schema = KNOWN_INPUTS[manifest.metadata.slug]!;
    expect(schema.properties).toEqual(manifest.spec.inputSchema.properties);
    expect(schema.required).toEqual(manifest.spec.inputSchema.required);
    const output = Object.keys(manifest.spec.outputSchema.properties);
    expect(inOrder(["zzz", ...output].reverse())).toEqual([...output, "zzz"]);
  });
});

describe("Idempotency-Key", () => {
  it("giữ khoá khi gửi lại, đổi khi nội dung đổi hoặc sau khi xong", () => {
    const retry = new RetryKey();
    const first = retry.for({ a: 1 });
    expect(retry.for({ a: 1 })).toBe(first);
    const changed = retry.for({ a: 2 });
    expect(changed).not.toBe(first);
    retry.clear();
    expect(retry.for({ a: 2 })).not.toBe(changed);
  });

  it("vẫn ra UUID v4 khi trang không phải https", () => {
    vi.stubGlobal("crypto", { getRandomValues: crypto.getRandomValues.bind(crypto) });
    expect(newKey()).toMatch(/^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/);
  });
});

describe("SSE", () => {
  const text = 'id: 1\nevent: run\ndata: {"a":"é"}\n\n: keepalive\n\nid: 2\r\nevent: run\r\ndata: x\r\ndata: y\r\n\r\n';
  it.each([1, 3, 7, 1000])("ghép đúng khi mỗi mẩu dài %i ký tự", (size) => {
    const events: StreamEvent[] = [];
    const feed = sseParser((e) => events.push(e));
    for (let i = 0; i < text.length; i += size) feed(text.slice(i, i + size));
    expect(events).toEqual([
      { id: "1", event: "run", data: '{"a":"é"}' },
      { id: "2", event: "run", data: "x\ny" },
    ]);
  });

  const sse = (id: number, state: string) => `id: ${id}\nevent: run\ndata: ${JSON.stringify({ state })}\n\n`;
  it("nối lại bằng Last-Event-ID và dừng khi run kết thúc", async () => {
    const calls: (string | null)[] = [];
    const replies = [
      () => new Response(sse(1, "offered") + sse(2, "running")),
      () => { throw new TypeError("network"); },
      () => new Response("{}", { status: 503 }),
      () => new Response(sse(3, "succeeded")),
    ];
    vi.stubGlobal("fetch", async (_: string, init: RequestInit) => {
      calls.push(new Headers(init.headers).get("Last-Event-ID"));
      return replies[calls.length - 1]!();
    });
    const seen: string[] = [];
    const link: boolean[] = [];
    await watchRun("r", (run: Run) => seen.push(run.state), (up) => link.push(up), new AbortController().signal, 1);
    expect(seen).toEqual(["offered", "running", "succeeded"]);
    expect(calls).toEqual([null, "2", "2", "2"]);
    expect(link).toEqual([true, false, false, false, true]);
  });

  it("bỏ sự kiện cũ khi nối lại và đóng luồng ngay khi xong", async () => {
    const cancel = vi.fn();
    const fetch = vi.fn()
      .mockResolvedValueOnce(new Response(sse(9, "offered") + sse(10, "running")))
      .mockResolvedValueOnce(new Response(new ReadableStream({
        start(controller) {
          controller.enqueue(new TextEncoder().encode(sse(9, "offered") + sse(10, "running") + sse(11, "failed") + sse(12, "running")));
        },
        cancel,
      })));
    vi.stubGlobal("fetch", fetch);
    const seen: string[] = [];
    await watchRun("r", (run) => seen.push(run.state), () => {}, new AbortController().signal, 1);
    expect(seen).toEqual(["offered", "running", "failed"]);
    expect(cancel).toHaveBeenCalledOnce();
  });

  it("không cập nhật sau khi rời trang giữa hai sự kiện cùng mẩu", async () => {
    const abort = new AbortController();
    const seen = vi.fn(() => abort.abort());
    vi.stubGlobal("fetch", async () => new Response(sse(1, "running") + sse(2, "failed")));
    await watchRun("r", seen, () => {}, abort.signal);
    expect(seen).toHaveBeenCalledOnce();
  });

  it("ngắt luồng đang chờ dữ liệu khi rời trang", async () => {
    const abort = new AbortController();
    const cancel = vi.fn();
    const fetch = vi.fn(async () => new Response(new ReadableStream({ cancel })));
    vi.stubGlobal("fetch", fetch);
    await watchRun("r", () => {}, () => queueMicrotask(() => abort.abort()), abort.signal);
    expect(cancel).toHaveBeenCalledOnce();
    expect(fetch).toHaveBeenCalledOnce();
  });

  it("không thử lại khi run không tồn tại", async () => {
    const fetch = vi.fn(async () => Response.json({ code: "not_found", message: "Run not found" }, { status: 404 }));
    vi.stubGlobal("fetch", fetch);
    await expect(watchRun("r", () => {}, () => {}, new AbortController().signal, 1)).rejects.toMatchObject({ status: 404 });
    expect(fetch).toHaveBeenCalledTimes(1);
  });
});

describe("tiền", () => {
  it("đổi theo số chữ số lẻ của từng loại tiền", () => {
    expect(money(500, "USD")).toBe("5.00 USD");
    expect(money(123456, "HKD")).toBe("1,234.56 HKD");
    expect(money(Number.MAX_SAFE_INTEGER, "USD")).toBe("90,071,992,547,409.91 USD");
    expect(money(500, "JPY")).toBe("500 JPY");
  });

  it("phí huỷ lấy từ rental và làm tròn nửa lên", () => {
    const price = { id: "p", mode: "per_successful_run" as const, amountMinor: 501, currency: "USD" };
    expect(cancellation({ price, cancel_charge_percent: 50 })).toContain("2.51 USD (50%");
    expect(cancellation({ price, cancel_charge_percent: 0 })).toBe("Cancelling is free.");
    expect(cancellation({ price: { ...price, amountMinor: 1 }, cancel_charge_percent: 49 })).toBe("Cancelling is free.");
  });

  it("số đã thu không gồm phần trả lại khi huỷ muộn", () => {
    const capture = (postings: [string, number][]): LedgerEntry[] => [{
      run_id: "", rental_id: "", kind: "capture", currency: "USD",
      postings: postings.map(([account, amount_minor]) => ({ account, side: "credit", amount_minor })),
    }];
    expect(chargedMinor(capture([["developer", 425], ["platform", 75]]))?.amount).toBe(500);
    expect(chargedMinor(capture([["developer", 212], ["platform", 38], ["payer", 250]]))?.amount).toBe(250);
    expect(chargedMinor([])).toBeNull();
  });
});

describe("input", () => {
  const schema = KNOWN_INPUTS["support-reply"]!;
  it("bỏ ô trống không bắt buộc và tách dòng cho mảng", () => {
    expect(buildInput(schema, { message: "Hi", company: " ", kb: "a\n\n b " })).toEqual({ input: { message: "Hi", kb: ["a", "b"] }, errors: {} });
  });
  it("báo ô thiếu và ô quá dài", () => {
    expect(Object.keys(buildInput(schema, { company: "x".repeat(121) }).errors)).toEqual(["message", "company"]);
    expect(buildInput(schema, { message: "😀".repeat(4000) }).errors).toEqual({});
  });
  it("chỉ nhận JSON object", () => {
    expect(parseJsonInput('{"a":1}')).toEqual({ a: 1 });
    for (const bad of ["[]", "null", "1", "{"]) expect(parseJsonInput(bad)).toBeNull();
  });
});

describe("manifest", () => {
  it("đọc manifest mẫu của repo", async () => {
    expect(await parseManifest(read("agents/examples/invoice-extractor/agenthub.yaml"))).toMatchObject({ metadata: { slug: "invoice-reader", version: "0.1.0" } });
  });
  it("trả câu lỗi khi YAML sai hoặc thiếu trường", async () => {
    for (const bad of ["a: [", "", "a: 1\na: 2", "metadata: {slug: a, version: 1.0}", "a: &x 1\nb: *x"])
      expect(typeof (await parseManifest(bad))).toBe("string");
  });
  it("đọc trạng thái theo đúng version trong lịch sử", () => {
    const note = { agent_id: "a", slug: "s", name: "S", version_id: "v", at: 0 };
    expect(statusOf({ ...note, version_id: undefined }, undefined)).toBe("Not submitted");
    expect(statusOf(note, undefined)).toBe("Status unavailable");
    const versions = ["approved", "pending", "rejected"].map((status) => ({ version_id: status, status } as Version));
    expect(versions.map((v) => statusOf({ ...note, version_id: v.version_id }, versions))).toEqual(["Published", "In review", "Rejected"]);
  });
});

it("next chỉ nhận đường dẫn nội bộ", () => {
  expect(safeNext("/tasks/1?a=b", "/x")).toBe("/tasks/1?a=b");
  for (const bad of [null, "", "tasks", "/x/..//evil.test", "/%2e//evil.test", "/login", "//evil.test", "/\\evil.test", "https://evil.test", "/\t/evil.test"])
    expect(safeNext(bad, "/x")).toBe("/x");
});

it("401 khi đăng nhập không xoá phiên đang mở ở tab khác", async () => {
  const account = { user_id: "a", role: "end_user" as const, display_name: "A" };
  vi.spyOn(session, "get").mockReturnValue({ account, access_token: "a" });
  const set = vi.spyOn(session, "set");
  vi.stubGlobal("fetch", async (_: string, init: RequestInit) => {
    expect(new Headers(init.headers).has("Authorization")).toBe(false);
    return Response.json({ code: "unauthorized" }, { status: 401 });
  });
  await expect(post("/v1/auth/login", {}, newKey())).rejects.toMatchObject({ status: 401 });
  expect(set).not.toHaveBeenCalled();
});

it("không ghi kết quả POST cho tài khoản vừa đăng nhập ở tab khác", async () => {
  const account = { user_id: "a", role: "end_user" as const, display_name: "A" };
  const get = vi.spyOn(session, "get").mockReturnValue({ account, access_token: "a" });
  vi.stubGlobal("fetch", async () => {
    get.mockReturnValue({ account: { ...account, user_id: "b" }, access_token: "b" });
    return Response.json({ run_id: "r" });
  });
  await expect(post("/v1/runs", {}, newKey())).rejects.toThrow(/account changed/);
});

it("nhãn và câu lỗi", () => {
  expect(label("invoice_number")).toBe("Invoice number");
  expect(label("maxRuns")).toBe("Max runs");
  expect(errorText(new ApiError(422, "invalid_manifest", "bad price"))).toBe("bad price");
  expect(errorText(new TypeError("x"))).toMatch(/connection/);
});
