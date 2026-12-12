import { invoke } from "@tauri-apps/api/core";
import { useState } from "react";
import type { components } from "../../../packages/contracts/api.generated";
import { localApi } from "./api";
import { useJob } from "./Imports";
import { errorText, newRequestKey } from "./workspace";

type S = components["schemas"];
type Kind = "vacancies" | "candidates" | "applications" | "tasks";
type Row = {
  id: string;
  title?: string;
  display_name?: string;
  candidate_display_name?: string;
  revision?: number;
  status?: string;
};
type List = { items: Row[]; next_cursor: string | null };

const selectionFields: Record<Kind, keyof S["ExportSelection"]> = {
  vacancies: "vacancy_ids",
  candidates: "candidate_ids",
  applications: "application_ids",
  tasks: "task_ids",
};

export default function ListActions({
  kind,
  query,
  list,
  archived = false,
  onChange,
}: {
  kind: Kind;
  query: Record<string, string | number | undefined>;
  list: List | undefined;
  archived?: boolean;
  onChange: () => void;
}) {
  const [selected, setSelected] = useState<string[]>([]);
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState("");
  const [problem, setProblem] = useState("");
  const [fileId, setFileId] = useState<string>();
  const file = useJob(fileId);
  const rows =
    list?.items.filter(
      (item) =>
        kind !== "tasks" || ["open", "in_progress"].includes(item.status ?? ""),
    ) ?? [];
  const selectedRows = rows.filter(({ id }) => selected.includes(id));
  const action =
    kind === "tasks"
      ? "Отметить выполненными"
      : archived
        ? "Восстановить из архива"
        : "Архивировать";
  const fileActive =
    !!fileId &&
    !file.error &&
    (!file.job || ["queued", "running"].includes(file.job.state));

  async function changeSelected() {
    setBusy(true);
    setProblem("");
    setMessage("");
    const failed = [];
    for (const row of selectedRows) {
      const body =
        kind === "tasks"
          ? { status: "done" }
          : {
              archived: !archived,
              ...(kind === "applications"
                ? { expected_revision: row.revision }
                : {}),
            };
      try {
        await localApi(`/v1/${kind}/${row.id}`, {
          method: "PATCH",
          body,
          idempotencyKey: newRequestKey(),
        });
      } catch (error) {
        failed.push({ id: row.id, message: errorText(error) });
      }
    }
    setSelected(failed.map((row) => row.id));
    setMessage(`Обработано записей: ${selectedRows.length - failed.length}.`);
    setProblem(
      failed
        .map(({ message }) => message)
        .filter((value, index, all) => all.indexOf(value) === index)
        .join(" "),
    );
    setBusy(false);
    onChange();
  }

  async function exportFilter() {
    setBusy(true);
    setProblem("");
    setMessage("");
    try {
      const ids = new Set<string>();
      let cursor: string | undefined;
      do {
        const result: List = await localApi<List>(`/v1/${kind}`, {
          query: { ...query, cursor, limit: 100 },
        });
        for (const row of result.items) ids.add(row.id);
        cursor = result.next_cursor ?? undefined;
        if (ids.size > 10_000 || (ids.size === 10_000 && cursor)) {
          setProblem("Сузьте фильтр до 10 000 записей.");
          return;
        }
      } while (cursor);
      if (!ids.size) {
        setMessage("По выбранному фильтру нет записей для выгрузки.");
        return;
      }
      const job = await localApi<S["Job"]>("/v1/exports", {
        method: "POST",
        idempotencyKey: newRequestKey(),
        body: {
          destination: "local",
          format: "csv",
          selection: { [selectionFields[kind]]: [...ids] },
        },
      });
      setFileId(job.id);
    } catch (error) {
      setProblem(errorText(error));
    } finally {
      setBusy(false);
    }
  }

  return (
    <details className="list-actions">
      <summary>Действия со списком</summary>
      {!!rows.length && (
        <form
          className="editor"
          onSubmit={(event) => {
            event.preventDefault();
            void changeSelected();
          }}
        >
          <fieldset className="plain-fieldset">
            <legend>Записи на текущей странице</legend>
            {rows.map((row) => (
              <label className="inline-check" key={row.id}>
                <input
                  type="checkbox"
                  checked={selected.includes(row.id)}
                  disabled={busy}
                  onChange={(event) => {
                    const checked = event.target.checked;
                    setSelected((current) =>
                      checked
                        ? [...current, row.id]
                        : current.filter((id) => id !== row.id),
                    );
                  }}
                />
                {row.display_name ??
                  row.title ??
                  row.candidate_display_name ??
                  row.id}
              </label>
            ))}
          </fieldset>
          {!!selectedRows.length && (
            <label className="inline-check">
              <input
                type="checkbox"
                key={selectedRows.map(({ id }) => id).join()}
                required
              />
              Подтверждаю действие для выбранных записей
            </label>
          )}
          <button disabled={busy || !selectedRows.length}>
            {action} · {selectedRows.length}
          </button>
        </form>
      )}
      <form
        className="editor"
        onSubmit={(event) => {
          event.preventDefault();
          void exportFilter();
        }}
      >
        <label className="inline-check">
          <input type="checkbox" required />
          Сохранить записи по текущим фильтрам и связанные с ними данные
        </label>
        <button disabled={busy || fileActive || !list?.items.length}>
          Подготовить CSV по фильтру
        </button>
      </form>
      {fileActive && <p role="status">Подготавливаем выгрузку…</p>}
      {file.job?.result?.download_available && (
        <button
          type="button"
          className="quiet-button"
          onClick={() => {
            void invoke<boolean>("save_selection_export", {
              jobId: fileId,
            }).then(
              (saved) => {
                if (saved) setMessage("Выгрузка сохранена.");
              },
              () => setProblem("Не удалось сохранить выгрузку."),
            );
          }}
        >
          Сохранить ZIP
        </button>
      )}
      {(problem || file.error || file.job?.error?.message) && (
        <p role="alert" className="problem">
          {problem || file.error || file.job?.error?.message}
        </p>
      )}
      {message && <p role="status">{message}</p>}
    </details>
  );
}
