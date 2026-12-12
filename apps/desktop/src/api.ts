import { invoke } from "@tauri-apps/api/core";
import type { components } from "../../../packages/contracts/api.generated";

type ApiErrorBody = components["schemas"]["Error"];

export class LocalApiError extends Error {
  constructor(
    public readonly status: number,
    public readonly details: ApiErrorBody,
  ) {
    super(details.message);
  }
}

type RequestOptions = {
  method?: "GET" | "POST" | "PATCH" | "DELETE";
  query?: Record<string, string | number | undefined>;
  body?: unknown;
  idempotencyKey?: string;
};

export async function localApi<T>(
  path: `/v1/${string}`,
  options: RequestOptions = {},
): Promise<T> {
  const query = Object.entries(options.query ?? {}).flatMap(([key, value]) =>
    value === undefined ? [] : [[key, String(value)]],
  );
  const response = await invoke<{ status: number; body: T | ApiErrorBody }>(
    "local_api_request",
    {
      method: options.method ?? "GET",
      path,
      query,
      body: options.body ?? null,
      idempotencyKey: options.idempotencyKey ?? null,
    },
  );
  if (response.status < 200 || response.status >= 300) {
    throw new LocalApiError(response.status, response.body as ApiErrorBody);
  }
  return response.body as T;
}
