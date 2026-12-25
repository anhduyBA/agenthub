import type { JsonSchema } from "./types";

/**
 * Listing trong hợp đồng v1 không trả inputSchema cho người thuê, nên form của hai agent
 * demo lấy từ agents/examples. Agent khác nhập JSON; API vẫn kiểm theo version đã thuê.
 * Khi Listing có inputSchema thì bỏ bảng này và truyền thẳng vào form.
 */
export const KNOWN_INPUTS: Record<string, JsonSchema> = {
  "invoice-reader": {
    type: "object",
    required: ["text"],
    properties: { text: { type: "string", minLength: 1, maxLength: 20000 } },
  },
  "support-reply": {
    type: "object",
    required: ["message"],
    properties: {
      message: { type: "string", minLength: 1, maxLength: 4000 },
      company: { type: "string", maxLength: 120 },
      kb: { type: "array", maxItems: 20, items: { type: "string", maxLength: 2000 } },
    },
  },
};

export type InputResult = { input: Record<string, unknown>; errors: Record<string, string> };

// JSON Schema đếm theo ký tự Unicode, còn .length đếm theo UTF-16.
const size = (text: string) => [...text].length;

/** Chuyển các ô nhập (chuỗi) thành input theo schema. Ô trống không bắt buộc thì bỏ qua. */
export function buildInput(schema: JsonSchema, values: Record<string, string>): InputResult {
  const input: Record<string, unknown> = {};
  const errors: Record<string, string> = {};
  for (const [name, field] of Object.entries(schema.properties ?? {})) {
    const text = values[name] ?? "";
    if (!text.trim()) {
      if (schema.required?.includes(name)) errors[name] = "Fill in this field.";
      continue;
    }
    if (field.type === "array") {
      const items = text.split("\n").map((line) => line.trim()).filter(Boolean);
      const max = field.items?.maxLength;
      if (field.maxItems !== undefined && items.length > field.maxItems)
        errors[name] = `Use at most ${field.maxItems} lines.`;
      else if (max !== undefined && items.some((item) => size(item) > max))
        errors[name] = `Keep each line under ${max.toLocaleString("en-US")} characters.`;
      input[name] = items;
    } else {
      if (field.maxLength !== undefined && size(text) > field.maxLength)
        errors[name] = `Use at most ${field.maxLength.toLocaleString("en-US")} characters.`;
      input[name] = text;
    }
  }
  return { input, errors };
}

export function parseJsonInput(text: string): Record<string, unknown> | null {
  try {
    const value = JSON.parse(text);
    return value && typeof value === "object" && !Array.isArray(value) ? value : null;
  } catch {
    return null;
  }
}
