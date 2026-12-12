import { invoke } from "@tauri-apps/api/core";
import { useState } from "react";
import type { components } from "../../../packages/contracts/api.generated";
import EntityPicker from "./EntityPicker";
import { useJob } from "./Imports";
import { dateTime, formValue, useLocalWrite, useResource } from "./workspace";

type S = components["schemas"];
type Snapshot = S["MarketSnapshot"];

const directoryFields = [
  ["area", "Код региона (Санкт-Петербург — 2)"],
  ["professional_role", "Код профессиональной роли"],
  ["employment", "Код занятости"],
  ["schedule", "Код графика"],
  ["work_format", "Код формата работы"],
] as const;

function amount(value: number | null | undefined, currency?: string | null) {
  return value == null
    ? "—"
    : `${(value / 100).toLocaleString("ru-RU")} ${currency ?? ""}`;
}

export default function Market({
  open,
}: {
  open: (section: "imports" | "settings", id?: string) => void;
}) {
  const [jobId, setJobId] = useState<string>();
  const [picked, setPicked] = useState<string>();
  const [previous, setPrevious] = useState<string>();
  const [role, setRole] = useState("");
  const [cursor, setCursor] = useState<string>();
  const [openError, setOpenError] = useState("");
  const pending = useJob(jobId);
  const operation = useLocalWrite();
  const searching =
    !!jobId &&
    !pending.error &&
    (!pending.job || ["running", "queued"].includes(pending.job.state));
  const completed =
    pending.job?.state === "completed"
      ? pending.job.result?.resource_id
      : undefined;
  const history = useResource<{
    items: Snapshot[];
    next_cursor: string | null;
  }>("/v1/market/snapshots", { limit: 10, cursor }, completed ?? 0);
  const snapshotId =
    picked ?? completed ?? previous ?? history.data?.items[0]?.id;
  const saved = useResource<Snapshot>(
    snapshotId ? `/v1/market/snapshots/${snapshotId}` : undefined,
  );
  const comparison = useResource<S["MarketComparison"]>(
    snapshotId && role
      ? `/v1/market/snapshots/${snapshotId}/compare/${role}`
      : undefined,
  );
  const schedules = useResource<S["MarketSchedules"]>("/v1/market/schedules");
  const snapshot = saved.data;

  function capture(path: "snapshots" | "links", body: unknown) {
    void operation.write<S["Job"]>(
      "POST",
      `/v1/market/${path}`,
      body,
      (value) => {
        setJobId(value.id);
        setPrevious(snapshotId);
        setPicked(undefined);
        setCursor(undefined);
      },
    );
  }

  function schedule(
    filters: S["MarketQuery"],
    interval_minutes: number | null,
  ) {
    void operation.write(
      "POST",
      "/v1/market/schedules",
      { filters, interval_minutes },
      schedules.refresh,
    );
  }

  return (
    <div className="workspace-stack">
      <header className="page-heading">
        <h1>Рынок вакансий</h1>
      </header>
      <section className="workspace-card editor">
        <h2>Поиск на hh.ru</h2>
        <form
          onSubmit={(event) => {
            event.preventDefault();
            const data = new FormData(event.currentTarget);
            const salary = formValue(data, "salary");
            capture("snapshots", {
              query: formValue(data, "query"),
              synonyms: formValue(data, "synonyms")
                .split(",")
                .map((item) => item.trim())
                .filter(Boolean),
              ...Object.fromEntries(
                directoryFields.map(([key]) => [
                  key,
                  formValue(data, key) || undefined,
                ]),
              ),
              salary_minor: salary
                ? Math.round(Number(salary) * 100)
                : undefined,
              currency: formValue(data, "currency") || undefined,
            });
          }}
        >
          <div className="editor-grid">
            <label>
              Запрос
              <input name="query" autoComplete="off" maxLength={200} required />
            </label>
            <label>
              До пяти синонимов через запятую
              <input name="synonyms" maxLength={354} />
            </label>
            {directoryFields.map(([name, label]) => (
              <label key={name}>
                {label}
                <input name={name} maxLength={80} pattern="[a-zA-Z0-9_]+" />
              </label>
            ))}
            <label>
              Зарплата от
              <input
                name="salary"
                type="number"
                min={0}
                max={100000000}
                step={1}
              />
            </label>
            <label>
              Код валюты
              <input
                name="currency"
                maxLength={3}
                pattern="[A-Z]{3}"
                placeholder="RUB"
              />
            </label>
          </div>
          <button disabled={searching || operation.busy}>
            Найти и сохранить снимок
          </button>
        </form>
        <form
          className="editor"
          onSubmit={(event) => {
            event.preventDefault();
            capture("links", {
              url: formValue(new FormData(event.currentTarget), "url"),
            });
          }}
        >
          <label>
            Ссылка на публичную вакансию
            <input name="url" type="url" maxLength={500} required />
          </label>
          <button disabled={searching || operation.busy}>
            Получить по ссылке
          </button>
        </form>
        <button
          type="button"
          className="quiet-button"
          onClick={() => open("settings")}
        >
          Настроить контакт для hh.ru
        </button>
        {searching && (
          <p role="status">Загружаем снимок. Сохранённые вакансии доступны.</p>
        )}
        {(pending.error || pending.job?.error || operation.error) && (
          <p role="alert" className="problem">
            {pending.error || pending.job?.error?.message || operation.error}
          </p>
        )}
      </section>

      <section className="workspace-card editor">
        <h2>Сохранённые снимки</h2>
        <label>
          Запрос и дата снимка
          <select
            value={snapshotId ?? ""}
            onChange={(event) => setPicked(event.target.value)}
          >
            <option value="" disabled>
              Выбрать снимок
            </option>
            {snapshotId &&
              !history.data?.items.some((item) => item.id === snapshotId) && (
                <option value={snapshotId}>
                  {snapshot?.query.query ?? "Выбранный снимок"}
                </option>
              )}
            {history.data?.items.map((item) => (
              <option key={item.id} value={item.id}>
                {item.query.query} · {dateTime(item.captured_at)}
              </option>
            ))}
          </select>
        </label>
        <div className="job-pagination">
          {cursor && (
            <button
              type="button"
              className="quiet-button"
              onClick={() => setCursor(undefined)}
            >
              К первым
            </button>
          )}
          {history.data?.next_cursor && (
            <button
              type="button"
              className="quiet-button"
              onClick={() => setCursor(history.data?.next_cursor ?? undefined)}
            >
              Ещё
            </button>
          )}
          <button
            type="button"
            className="quiet-button"
            onClick={history.refresh}
          >
            Обновить список
          </button>
        </div>
        {history.data?.items.length === 0 && (
          <p>Сохранённых снимков пока нет.</p>
        )}
        {(history.error || saved.error) && (
          <p role="alert" className="problem">
            {history.error || saved.error}
          </p>
        )}
      </section>

      {snapshot && (
        <section className="workspace-card editor">
          <h2>{snapshot.query.query}</h2>
          <p>
            Последняя синхронизация этого снимка ·{" "}
            <time dateTime={snapshot.captured_at}>
              {dateTime(snapshot.captured_at)}
            </time>
            {snapshot.stale ? " · Снимок старше суток" : ""}
          </p>
          {!!snapshot.query.synonyms?.length && (
            <p>Синонимы · {snapshot.query.synonyms.join(", ")}</p>
          )}
          <p>
            Сохранено {snapshot.listings.length} из{" "}
            {snapshot.found.toLocaleString("ru-RU")} результатов.
            {snapshot.limit_reached
              ? " Сузьте запрос для более полного покрытия."
              : ""}
          </p>
          {!/^hh\.ru\/\d+$/.test(snapshot.query.query) && (
            <div className="editor">
              <button
                type="button"
                onClick={() => {
                  capture("snapshots", snapshot.query);
                }}
                disabled={searching || operation.busy}
              >
                Обновить снимок по этому запросу
              </button>
              <form
                className="field-actions"
                key={snapshot.query_key}
                onSubmit={(event) => {
                  event.preventDefault();
                  schedule(
                    snapshot.query,
                    Number(
                      formValue(new FormData(event.currentTarget), "interval"),
                    ),
                  );
                }}
              >
                <label>
                  Интервал, минут
                  <input
                    name="interval"
                    type="number"
                    min={15}
                    max={1440}
                    required
                    defaultValue={
                      schedules.data?.[snapshot.query_key]?.interval_minutes ??
                      60
                    }
                  />
                </label>
                <button disabled={operation.busy}>
                  Включить плановое обновление
                </button>
              </form>
              <p>
                Обновления по расписанию выполняются, пока приложение открыто.
              </p>
            </div>
          )}
          <EntityPicker
            kind="vacancies"
            label="Внутренняя вакансия для сравнения"
            value={role}
            onChange={setRole}
          />
          {comparison.error && (
            <p role="alert" className="problem">
              {comparison.error}
            </p>
          )}
          {comparison.data && (
            <div>
              <h3>Сравнение · {comparison.data.title}</h3>
              <p>
                Внутренняя зарплатная вилка ·{" "}
                {amount(
                  comparison.data.local_salary_min_minor,
                  comparison.data.local_salary_currency,
                )}{" "}
                –{" "}
                {amount(
                  comparison.data.local_salary_max_minor,
                  comparison.data.local_salary_currency,
                )}
              </p>
              <p>
                {comparison.data.salary
                  ? `Медианные границы зарплаты до налогов · ${amount(comparison.data.salary.median_min_minor, "RUB")} – ${amount(comparison.data.salary.median_max_minor, "RUB")}`
                  : "Для агрегированной вилки нужно 30 сопоставимых зарплат до налогов в рублях."}{" "}
                Сопоставимых записей · {comparison.data.salary_n}.
              </p>
              <p>
                Востребованные навыки рынка ·{" "}
                {comparison.data.leading_skills
                  .map(([skill, count]) => `${skill} (${count})`)
                  .join(", ") || "нет данных"}
              </p>
              {!!comparison.data.local_skills.length && (
                <p>
                  Навыки внутренней вакансии в рыночных карточках ·{" "}
                  {comparison.data.local_skills
                    .map(
                      ([skill, count]) =>
                        `${skill} (${count} из ${comparison.data?.records})`,
                    )
                    .join(", ")}
                </p>
              )}
            </div>
          )}
          {openError && (
            <p role="alert" className="problem">
              {openError}
            </p>
          )}
          <ul className="job-list">
            {snapshot.listings.map((item) => (
              <li className="workspace-card" key={item.provider_id}>
                <details>
                  <summary>
                    <strong>{item.title}</strong> ·{" "}
                    {item.employer ?? "Работодатель не указан"}
                  </summary>
                  <p>
                    {[
                      item.location,
                      item.role_family,
                      item.published_at
                        ? dateTime(item.published_at)
                        : undefined,
                    ]
                      .filter(Boolean)
                      .join(" · ")}
                  </p>
                  {item.salary_currency && (
                    <p>
                      Зарплата ·{" "}
                      {amount(item.salary_min_minor, item.salary_currency)} –{" "}
                      {amount(item.salary_max_minor, item.salary_currency)}
                      {item.salary_gross === true
                        ? " до налогов"
                        : item.salary_gross === false
                          ? " после налогов"
                          : ""}
                    </p>
                  )}
                  <p style={{ whiteSpace: "pre-wrap" }}>{item.description}</p>
                  {!!item.skills.length && (
                    <p>Навыки · {item.skills.join(", ")}</p>
                  )}
                  <div className="field-actions">
                    <button
                      type="button"
                      className="quiet-button"
                      onClick={() => {
                        setOpenError("");
                        void invoke("open_hh_vacancy", { url: item.url }).catch(
                          () =>
                            setOpenError("Не удалось открыть ссылку на hh.ru."),
                        );
                      }}
                    >
                      Открыть на hh.ru
                    </button>
                    <button
                      type="button"
                      disabled={operation.busy}
                      onClick={() => {
                        void operation.write<S["Job"]>(
                          "POST",
                          "/v1/market/import",
                          {
                            snapshot_id: snapshot.id,
                            provider_id: item.provider_id,
                          },
                          (value) => open("imports", value.id),
                        );
                      }}
                    >
                      Проверить для импорта
                    </button>
                  </div>
                </details>
              </li>
            ))}
          </ul>
        </section>
      )}
      {!!Object.keys(schedules.data ?? {}).length && (
        <section className="workspace-card">
          <h2>Активные расписания</h2>
          <ul className="job-list">
            {Object.entries(schedules.data ?? {}).map(([key, rule]) => (
              <li className="job-row" key={key}>
                <span>
                  {rule.filters.query} · каждые {rule.interval_minutes} мин.
                </span>
                <button
                  type="button"
                  disabled={operation.busy}
                  onClick={() => schedule(rule.filters, null)}
                >
                  Отключить
                </button>
              </li>
            ))}
          </ul>
        </section>
      )}
    </div>
  );
}
