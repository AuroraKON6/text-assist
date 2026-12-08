/**
 * Build an API URL from an optional base URL.
 * Empty base keeps relative paths (Vite proxy / same-origin deployment).
 * Never produces duplicate slashes at the join point.
 */
export function buildApiUrl(base: string | undefined, path: string): string {
  const cleanBase = (base ?? "").trim().replace(/\/+$/, "");
  const cleanPath = path.startsWith("/") ? path : `/${path}`;
  return `${cleanBase}${cleanPath}`;
}
