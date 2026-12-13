import { useEffect, useRef, useState } from "react";
import type {
  components,
  paths,
} from "../../../packages/contracts/api.generated";
import { LocalApiError, localApi } from "./api";

type Job = components["schemas"]["Job"];
type Page =
  paths["/v1/jobs"]["get"]["responses"][200]["content"]["application/json"];

const kinds: Record<Job["kind"], string> = {
  import_preview: "Разбор документов",
  import_commit: "Подтверждение импорта",
  export: "Экспорт",
  prediction: "Прогноз",
  explanation: "Пояснение",
  market_capture: "Снимок рынка",
  analytics_report: "Аналитический отчёт",
  horilla_export: "Экспорт в Horilla",
  candidate_deletion: "Удаление данных",
  backup: "Резервная копия",
  restore_validate: "Проверка копии",
  restore_activate: "Восстановление",
};

const states: Record<Job["state"], string> = {
  queued: "В очереди",
  running: "Выполняется",
  completed: "Готово",
  failed: "Ошибка",
  cancelled: "Отменено",
};

export default function BackgroundJobs() {
  const [page, setPage] = useState<Page>();
  const [cursor, setCursor] = useState<string>();
  const [refresh, setRefresh] = useState(0);
  const [problem, setProblem] = useState("");
  const [actionProblem, setActionProblem] = useState("");
  const [busy, setBusy] = useState<string>();
  const keys = useRef(new Map<string, string>());

  useEffect(() => {
    let cancelled = false;
    let timer: ReturnType<typeof setTimeout> | undefined;

    async function load() {
      try {
        const result = await localApi<Page>("/v1/jobs", { query: { cursor } });
        if (!cancelled) {
          setPage(result);
          setProblem("");
        }
      } catch {
        if (!cancelled)
          setProblem("Не удалось получить очередь. Повторяем запрос…");
      } finally {
        if (!cancelled) timer = setTimeout(() => void load(), 2500);
      }
    }

    void load();
    return () => {
      cancelled = true;
      clearTimeout(timer);
    };
  }, [cursor, refresh]);

  async function change(job: Job, action: "cancel" | "retry") {
    const operation = `${job.id}/${action}`;
    const key = keys.current.get(operation) ?? crypto.randomUUID();
    keys.current.set(operation, key);
    setBusy(job.id);
    setActionProblem("");
    try {
      const updated = await localApi<Job>(`/v1/jobs/${operation}`, {
        method: "POST",
        idempotencyKey: key,
      });
      keys.current.delete(operation);
      setPage(
        (previous) =>
          previous && {
            ...previous,
            items: previous.items.map((item) =>
              item.id === job.id ? updated : item,
            ),
          },
      );
    } catch (error) {
      if (error instanceof LocalApiError && error.status < 500)
        keys.current.delete(operation);
      setActionProblem(
        error instanceof LocalApiError
          ? error.message
          : "Не удалось выполнить действие. Повторите попытку.",
      );
    } finally {
      setBusy(undefined);
      setRefresh((current) => current + 1);
    }
  }

  function openPage(next?: string) {
    setPage(undefined);
    setCursor(next);
  }

  return (
    <section className="job-panel" aria-labelledby="background-jobs-title">
      <h2 id="background-jobs-title">Фоновые задания</h2>
      {problem && <p role="status">{problem}</p>}
      {actionProblem && <p role="alert">{actionProblem}</p>}
      {!page && !problem && <p role="status">Загружаем очередь…</p>}
      {page?.items.length === 0 && <p>Очередь пуста.</p>}
      {!!page?.items.length && (
        <ul className="job-list">
          {page.items.map((job) => {
            const active = job.state === "queued" || job.state === "running";
            const retryable =
              job.kind !== "horilla_export" &&
              (job.state === "failed" || job.state === "cancelled");
            return (
              <li key={job.id} className="job-row">
                <div>
                  <strong>{kinds[job.kind]}</strong>
                  <p>
                    {states[job.state]} ·{" "}
                    <time dateTime={job.created_at}>
                      {new Date(job.created_at).toLocaleString("ru-RU")}
                    </time>
                  </p>
                  {job.state === "running" && (
                    <progress
                      aria-label="Ход задания"
                      max={job.total_count || undefined}
                      value={job.total_count ? job.progress_count : undefined}
                    />
                  )}
                  {job.error && <p>{job.error.message}</p>}
                </div>
                {(active || retryable) && (
                  <button
                    type="button"
                    disabled={busy !== undefined}
                    onClick={() =>
                      void change(job, active ? "cancel" : "retry")
                    }
                  >
                    {busy === job.id
                      ? "Выполняется…"
                      : active
                        ? "Отменить"
                        : "Повторить"}
                  </button>
                )}
              </li>
            );
          })}
        </ul>
      )}
      {(cursor || page?.next_cursor) && (
        <div className="job-pagination">
          {cursor && (
            <button type="button" onClick={() => openPage()}>
              К последним
            </button>
          )}
          {page?.next_cursor && (
            <button
              type="button"
              onClick={() => openPage(page.next_cursor ?? undefined)}
            >
              Ранее
            </button>
          )}
        </div>
      )}
    </section>
  );
}
