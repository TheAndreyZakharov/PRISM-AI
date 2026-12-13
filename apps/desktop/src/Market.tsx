import { invoke } from "@tauri-apps/api/core";
import { useState } from "react";
import type { components } from "../../../packages/contracts/api.generated";
import ComparisonChart, { type ComparisonRow } from "./ComparisonChart";
import EntityPicker from "./EntityPicker";
import { useJob } from "./Imports";
import { dateTime, formValue, useLocalWrite, useResource } from "./workspace";

type S = components["schemas"];
type Snapshot = S["MarketSnapshot"];

const sourceNames = { trudvsem: "Работа России", hh_ru: "hh.ru" };

function amount(value: number | null | undefined, currency?: string | null) {
  return value == null
    ? "—"
    : `${(value / 100).toLocaleString("ru-RU")} ${currency ?? ""}`;
}

function MarketComparisonCharts({
  snapshot,
  data,
}: {
  snapshot: Snapshot;
  data: S["MarketComparison"];
}) {
  const publicSource = snapshot.provider === "trudvsem";
  const marketSalary = publicSource ? data.advertised_salary : data.salary;
  const salaryCount = publicSource ? data.advertised_salary_n : data.salary_n;
  const rubles = (value: number | null | undefined) =>
    value == null ? null : value / 100;
  const inYears = (months: number | null) =>
    months == null ? null : months / 12;
  const salaryRows: ComparisonRow[] = [];
  if (data.local_salary_currency === "RUB")
    salaryRows.push({
      id: "local",
      label: "Наша вакансия",
      values: [
        rubles(data.local_salary_min_minor),
        rubles(data.local_salary_max_minor),
      ],
    });
  if (marketSalary)
    salaryRows.push({
      id: "market-average",
      label: "Рынок · среднее",
      values: [
        rubles(marketSalary.mean_min_minor),
        rubles(marketSalary.mean_max_minor),
      ],
      note: `${salaryCount} полных вилок`,
    });
  else
    salaryRows.push(
      ...snapshot.listings
        .filter(
          (item) =>
            item.salary_currency === "RUB" &&
            (publicSource
              ? item.salary_gross == null
              : item.salary_gross === true) &&
            item.salary_min_minor != null &&
            item.salary_max_minor != null &&
            item.salary_min_minor <= item.salary_max_minor,
        )
        .slice(0, 6)
        .map((item) => ({
          id: item.provider_id,
          label: item.title,
          values: [
            rubles(item.salary_min_minor),
            rubles(item.salary_max_minor),
          ],
          note: item.employer,
        })),
    );

  return (
    <div className="comparison-grid">
      <ComparisonChart
        title="Зарплатные вилки"
        unit="₽"
        series={[{ label: "Нижняя граница" }, { label: "Верхняя граница" }]}
        rows={salaryRows}
        note={[
          marketSalary
            ? "Средние границы по полным опубликованным вилкам."
            : `Малая выборка · ${salaryCount} полных вилок. Показаны до шести отдельных объявлений.`,
          publicSource
            ? "Налоговый статус рынка неизвестен."
            : "Рыночные суммы указаны до налогов.",
          data.local_salary_currency && data.local_salary_currency !== "RUB"
            ? "Внутренняя вилка указана в другой валюте."
            : "",
        ]
          .filter(Boolean)
          .join(" ")}
      />
      <ComparisonChart
        title="Требуемый опыт"
        unit="лет"
        series={[{ label: "Опыт" }]}
        rows={[
          {
            id: "local",
            label: "Наша вакансия",
            values: [inYears(data.local_experience_months)],
            note: "Наибольший порог среди обязательных критериев",
          },
          {
            id: "market",
            label: "Рынок · среднее",
            values: [inYears(data.market_experience_months.mean)],
            note: `${data.market_experience_months.records} из ${data.records} карточек с числовым опытом`,
          },
        ]}
        note={
          data.market_experience_months.records < 30
            ? "Малая выборка. Среднее описывает этот снимок."
            : "Средний опубликованный минимум опыта."
        }
      />
      <ComparisonChart
        title="Количество требований к навыкам"
        unit="навыков"
        series={[{ label: "Количество навыков" }]}
        rows={[
          {
            id: "local",
            label: "Наша вакансия",
            values: [data.local_skill_count],
            note: "Критерии типа «Навык»",
          },
          {
            id: "market",
            label: "Рынок · среднее",
            values: [data.market_skill_counts.mean],
            note: `${data.market_skill_counts.records} из ${data.records} карточек со структурированными навыками`,
          },
        ]}
        note="Для рынка учитываются заполненные теги навыков. Обязанности и текст требований в этот подсчёт не входят."
      />
      {data.local_skills.length > 0 && (
        <ComparisonChart
          title="Какие из наших навыков встречаются на рынке"
          unit="вакансий"
          series={[{ label: "Упоминания" }]}
          max={data.records || undefined}
          rows={data.local_skills
            .slice()
            .sort((a, b) => b[1] - a[1])
            .slice(0, 12)
            .map(([label, count], index) => ({
              id: String(index),
              label,
              values: [count],
            }))}
          note={`До 12 навыков по числу упоминаний. Всего карточек в снимке · ${data.records}.`}
        />
      )}
    </div>
  );
}

export default function Market({
  open,
  initialVacancyId,
}: {
  open: (section: "imports", id?: string) => void;
  initialVacancyId?: string;
}) {
  const [jobId, setJobId] = useState<string>();
  const [picked, setPicked] = useState<string>();
  const [previous, setPrevious] = useState<string>();
  const [role, setRole] = useState(initialVacancyId ?? "");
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
        <h2>Поиск на портале «Работа России»</h2>
        <form
          onSubmit={(event) => {
            event.preventDefault();
            const data = new FormData(event.currentTarget);
            capture("snapshots", {
              provider: "trudvsem",
              query: formValue(data, "query"),
              area: formValue(data, "area") || undefined,
              result_limit: Number(formValue(data, "resultLimit")),
            });
          }}
        >
          <div className="editor-grid">
            <label>
              Должность или специальность
              <input
                name="query"
                autoComplete="off"
                maxLength={200}
                placeholder="Инженер по водоснабжению"
                required
              />
            </label>
            <label>
              Регион
              <select name="area" defaultValue="7800000000000">
                <option value="7800000000000">Санкт-Петербург</option>
                <option value="">Вся Россия</option>
              </select>
            </label>
            <label>
              Максимум вакансий в снимке
              <input
                name="resultLimit"
                type="number"
                min={1}
                max={100}
                step={1}
                defaultValue={60}
                required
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
            Ссылка на вакансию на портале «Работа России»
            <input name="url" type="url" maxLength={500} required />
          </label>
          <button disabled={searching || operation.busy}>
            Получить по ссылке
          </button>
        </form>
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
                {item.query.query} · {sourceNames[item.provider]} ·{" "}
                {dateTime(item.captured_at)}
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
            {sourceNames[snapshot.provider]} ·{" "}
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
          {snapshot.provider === "trudvsem" &&
            !snapshot.query.query.startsWith("trudvsem.ru/vacancy/card/") && (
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
                        formValue(
                          new FormData(event.currentTarget),
                          "interval",
                        ),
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
                        schedules.data?.[snapshot.query_key]
                          ?.interval_minutes ?? 60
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
            <div className="editor">
              <h3>Сравнение · {comparison.data.title}</h3>
              <MarketComparisonCharts
                snapshot={snapshot}
                data={comparison.data}
              />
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
              {snapshot.provider === "trudvsem" ? (
                <p>
                  {comparison.data.advertised_salary
                    ? `Медиана опубликованных границ · ${amount(comparison.data.advertised_salary.median_min_minor, "RUB")} – ${amount(comparison.data.advertised_salary.median_max_minor, "RUB")}. Налоговый статус не указан.`
                    : "Для расчёта медианы нужно 30 опубликованных вилок с обеими границами в рублях."}{" "}
                  Вилок в снимке · {comparison.data.advertised_salary_n}.
                </p>
              ) : (
                <p>
                  {comparison.data.salary
                    ? `Медианные границы зарплаты до налогов · ${amount(comparison.data.salary.median_min_minor, "RUB")} – ${amount(comparison.data.salary.median_max_minor, "RUB")}`
                    : "Для агрегированной вилки нужно 30 сопоставимых зарплат до налогов в рублях."}{" "}
                  Сопоставимых записей · {comparison.data.salary_n}.
                </p>
              )}
              <p>
                Востребованные навыки рынка ·{" "}
                {comparison.data.leading_skills
                  .map(([skill, count]) => `${skill} (${count})`)
                  .join(", ") || "нет данных"}
              </p>
              {!!comparison.data.local_skills.length && (
                <p>
                  Упоминания навыков внутренней вакансии в рыночных карточках ·{" "}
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
                      item.experience_months != null
                        ? `Опыт от ${(item.experience_months / 12).toLocaleString("ru-RU")} лет`
                        : undefined,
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
                          : " · налоговый статус не указан"}
                    </p>
                  )}
                  <p className="preserved-text">{item.description}</p>
                  {!!item.skills.length && (
                    <p>Навыки · {item.skills.join(", ")}</p>
                  )}
                  <div className="field-actions">
                    <button
                      type="button"
                      className="quiet-button"
                      onClick={() => {
                        setOpenError("");
                        void invoke("open_market_vacancy", {
                          url: item.url,
                        }).catch(() =>
                          setOpenError(
                            "Не удалось открыть ссылку на вакансию.",
                          ),
                        );
                      }}
                    >
                      Открыть на {sourceNames[snapshot.provider]}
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
          <h2>Расписания</h2>
          <ul className="job-list">
            {Object.entries(schedules.data ?? {}).map(([key, rule]) => (
              <li className="job-row" key={key}>
                <span>
                  {rule.filters.query} ·{" "}
                  {rule.filters.provider === "trudvsem"
                    ? `каждые ${rule.interval_minutes} мин.`
                    : "hh.ru · приостановлено"}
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
