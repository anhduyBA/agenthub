import type { Listing, Manifest, Version } from "./types";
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

export type VersionStatus = "Published" | "In review" | "Rejected" | "Not submitted" | "Submitted";

/** Trạng thái một version: ưu tiên lịch sử từ API, sau đó tới catalog công khai. */
export function statusOf(note: SubmissionNote, history: Version[] | undefined, catalog: Listing[] | undefined): VersionStatus {
  if (!note.version_id) return "Not submitted";
  if (catalog?.some((a) => a.version_id === note.version_id)) return "Published";
  const version = history?.find((v) => v.version_id === note.version_id);
  if (!version) return "Submitted";
  return version.status === "approved" ? "Published" : version.status === "rejected" ? "Rejected" : "In review";
}
