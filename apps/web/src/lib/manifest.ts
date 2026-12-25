import type { Manifest, Version } from "./types";
import type { SubmissionNote } from "./history";

/**
 * Đọc manifest YAML hoặc JSON. Chỉ kiểm phần web cần để đăng ký; schema đầy đủ do API kiểm.
 * Trả chuỗi khi có lỗi để hiện dưới ô nhập.
 */
export async function parseManifest(text: string): Promise<Manifest | string> {
  const { parseDocument } = await import("yaml");
  const doc = parseDocument(text);
  const problem = doc.errors[0];
  if (problem) return problem.message.split("\n")[0]!;
  let value: Manifest;
  try {
    value = doc.toJS({ maxAliasCount: 0 });
  } catch {
    return "YAML aliases are not supported.";
  }
  for (const field of ["slug", "version", "displayName"] as const)
    if (typeof value?.metadata?.[field] !== "string") return `metadata.${field} is missing or is not text.`;
  return value;
}

export type VersionStatus = "Published" | "In review" | "Rejected" | "Not submitted" | "Status unavailable";

/** Catalog chỉ có bản mới nhất, nên đọc trạng thái từng bản từ lịch sử. */
export function statusOf(note: SubmissionNote, history: Version[] | undefined): VersionStatus {
  if (!note.version_id) return "Not submitted";
  const version = history?.find((v) => v.version_id === note.version_id);
  if (!version) return "Status unavailable";
  return version.status === "approved" ? "Published" : version.status === "rejected" ? "Rejected" : "In review";
}
