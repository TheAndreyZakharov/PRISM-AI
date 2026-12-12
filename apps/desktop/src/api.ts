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

type NativeResponse<T> = { status: number; body: T | ApiErrorBody };

function resultBody<T>({ status, body }: NativeResponse<T>): T {
  if (status < 200 || status >= 300)
    throw new LocalApiError(status, body as ApiErrorBody);
  return body as T;
}

export async function localApi<T>(
  path: `/v1/${string}`,
  options: RequestOptions = {},
): Promise<T> {
  const query = Object.entries(options.query ?? {}).flatMap(([key, value]) =>
    value === undefined ? [] : [[key, String(value)]],
  );
  const response = await invoke<NativeResponse<T>>("local_api_request", {
    method: options.method ?? "GET",
    path,
    query,
    body: options.body ?? null,
    idempotencyKey: options.idempotencyKey ?? null,
  });
  return resultBody(response);
}

export async function selectImportFiles(
  kind: components["schemas"]["ImportKind"],
  vacancyId: string | undefined,
  idempotencyKey: string,
) {
  const response = await invoke<NativeResponse<
    components["schemas"]["Job"]
  > | null>("select_import_files", {
    kind,
    vacancyId: vacancyId ?? null,
    idempotencyKey,
  });
  return response ? resultBody(response) : null;
}
