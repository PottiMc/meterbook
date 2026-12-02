// Prefix-agnostic URLs. Behind Home Assistant ingress the app lives under a path prefix
// (e.g. /api/hassio_ingress/<token>/); the backend injects <base href="{prefix}/"> into
// index.html. Without a <base> (dev server) the app runs at "/".

function computeBasePath(): string {
  const href = document.querySelector("base")?.getAttribute("href") ?? "/";
  let path = new URL(href, window.location.href).pathname;
  if (!path.endsWith("/")) path += "/";
  return path;
}

/** Always ends with "/", e.g. "/" or "/api/hassio_ingress/abc/". */
export const BASE_PATH = computeBasePath();

/** For React Router: no trailing slash ("" at the root is fine for basename "/"). */
export const ROUTER_BASENAME = BASE_PATH === "/" ? "/" : BASE_PATH.replace(/\/$/, "");

/** "/import/csv/template" -> "<base>api/import/csv/template" */
export function apiUrl(path: string): string {
  return `${BASE_PATH}api${path.startsWith("/") ? path : `/${path}`}`;
}

/** A file from public/ (icons, manifest). */
export function assetUrl(file: string): string {
  return `${BASE_PATH}${file.replace(/^\//, "")}`;
}
