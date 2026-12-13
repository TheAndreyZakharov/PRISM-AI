import { useEffect, useRef, useState } from "react";
import { LocalApiError, localApi } from "./api";

export type ApiPath = `/v1/${string}`;
type Filters = Record<string, string | number | undefined>;

export function minorUnitFactor(currency = "RUB") {
  const digits =
    new Intl.NumberFormat("ru-RU", {
      style: "currency",
      currency,
    }).resolvedOptions().maximumFractionDigits ?? 2;
  return 10 ** digits;
}

export function errorText(error: unknown) {
  return error instanceof LocalApiError
    ? error.message
    : "Локальный сервис недоступен. Повторите запрос.";
}

export function useResource<T>(
  path: ApiPath | undefined,
  filters: Filters = {},
  revision: number | string = 0,
) {
  const serialized = JSON.stringify(filters);
  const [refresh, setRefresh] = useState(0);
  const [result, setResult] = useState<{
    key: string;
    data?: T;
    error?: string;
  }>();
  const key = JSON.stringify([path, serialized, refresh, revision]);
  useEffect(() => {
    if (!path) return;
    let closed = false;
    void localApi<T>(path, { query: JSON.parse(serialized) as Filters }).then(
      (data) => {
        if (!closed) setResult({ key, data });
      },
      (error: unknown) => {
        if (!closed) setResult({ key, error: errorText(error) });
      },
    );
    return () => {
      closed = true;
    };
  }, [key, path, serialized]);
  return {
    data: result?.key === key ? result.data : undefined,
    error: result?.key === key ? result.error : undefined,
    refresh: () => setRefresh((current) => current + 1),
  };
}

export function useLocalWrite() {
  const keys = useRef(new Map<string, string>());
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  async function write<T>(
    method: "POST" | "PATCH" | "DELETE",
    path: ApiPath,
    body: unknown,
    onSuccess: (value: T) => void,
  ) {
    const identity = JSON.stringify([method, path, body]);
    const key = keys.current.get(identity) ?? newRequestKey();
    keys.current.set(identity, key);
    setBusy(true);
    setError("");
    try {
      const result = await localApi<T>(path, {
        method,
        body,
        idempotencyKey: key,
      });
      keys.current.delete(identity);
      onSuccess(result);
    } catch (error) {
      if (error instanceof LocalApiError && error.status < 500)
        keys.current.delete(identity);
      setError(errorText(error));
    } finally {
      setBusy(false);
    }
  }

  return { write, busy, error };
}

export function newRequestKey() {
  const bytes = crypto.getRandomValues(new Uint8Array(24));
  return Array.from(bytes, (byte) => byte.toString(16).padStart(2, "0")).join(
    "",
  );
}

export function dateTime(value: string) {
  return new Date(value).toLocaleString("ru-RU", {
    dateStyle: "medium",
    timeStyle: "short",
  });
}

export function localTimeInput(date = new Date()) {
  const local = new Date(date.getTime() - date.getTimezoneOffset() * 60_000);
  return local.toISOString().slice(0, 19);
}

export function formValue(data: FormData, field: string): string {
  return String(data.get(field) ?? "").trim();
}

export function applicationDates(data: FormData) {
  const from = formValue(data, "applied_from");
  const until = formValue(data, "applied_until");
  return {
    applied_from: from ? new Date(`${from}T00:00:00`).toISOString() : undefined,
    applied_until: until
      ? new Date(`${until}T00:00:00`).toISOString()
      : undefined,
  };
}
