import { QueryClient } from "@tanstack/react-query";

export const API_BASE_URL =
  process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000";

export const WS_BASE_URL =
  process.env.NEXT_PUBLIC_WS_URL ?? "ws://localhost:8000/ws/events";

export const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      staleTime: 60_000,
      gcTime: 5 * 60_000,
      retry: (failureCount, error) => {
        const msg = (error as Error).message;
        if (msg.includes("401") || msg.includes("403") || msg.includes("404")) {
          return false;
        }
        return failureCount < 2;
      },
      refetchOnWindowFocus: true,
    },
  },
});

type ApiError = {
  detail: string;
  code?: string;
};

export class ApiHttpError extends Error {
  status: number;
  code?: string;

  constructor(status: number, message: string, code?: string) {
    super(message);
    this.status = status;
    this.code = code;
  }
}

async function apiFetch<T>(
  path: string,
  options: RequestInit = {},
): Promise<T> {
  const url = `${API_BASE_URL}${path}`;
  const token =
    typeof window !== "undefined"
      ? localStorage.getItem("sas-access-token")
      : null;

  const response = await fetch(url, {
    ...options,
    headers: {
      "Content-Type": "application/json",
      ...(token ? { Authorization: `Bearer ${token}` } : {}),
      ...options.headers,
    },
  });

  if (!response.ok) {
    const err: ApiError = await response
      .json()
      .catch(() => ({ detail: response.statusText }));

    if (response.status === 401 && typeof window !== "undefined") {
      // Try token refresh before giving up
      const refreshToken = localStorage.getItem("sas-refresh-token");
      if (refreshToken && !path.includes("/auth/")) {
        try {
          const refreshRes = await fetch(`${API_BASE_URL}/api/v1/auth/refresh`, {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ refresh_token: refreshToken }),
          });
          if (refreshRes.ok) {
            const { access_token } = await refreshRes.json() as { access_token: string };
            localStorage.setItem("sas-access-token", access_token);
            // Retry original request with new token
            return apiFetch<T>(path, options);
          }
        } catch { /* refresh failed — fall through to logout */ }
      }
      localStorage.removeItem("sas-access-token");
      localStorage.removeItem("sas-refresh-token");
      // Redirect to login
      window.location.href = "/login";
    }

    throw new ApiHttpError(
      response.status,
      err.detail || `HTTP ${response.status}`,
      err.code,
    );
  }

  if (response.status === 204) {
    return undefined as T;
  }
  return (await response.json()) as T;
}

export const api = {
  get: <T>(path: string): Promise<T> => apiFetch<T>(path),
  post: <T>(path: string, body: unknown): Promise<T> =>
    apiFetch<T>(path, { method: "POST", body: JSON.stringify(body) }),
  put: <T>(path: string, body: unknown): Promise<T> =>
    apiFetch<T>(path, { method: "PUT", body: JSON.stringify(body) }),
  delete: <T>(path: string): Promise<T> =>
    apiFetch<T>(path, { method: "DELETE" }),
  patch: <T>(path: string, body: unknown): Promise<T> =>
    apiFetch<T>(path, { method: "PATCH", body: JSON.stringify(body) }),
};
