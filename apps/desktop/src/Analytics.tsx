import { invoke } from "@tauri-apps/api/core";
import { useEffect, useRef, useState } from "react";
import type { components } from "../../../packages/contracts/api.generated";
import { stageLabels } from "./Applications";
import EntityPicker from "./EntityPicker";
import { localApi } from "./api";
import {
  dateTime,
  errorText,
  formValue,
  localTimeInput,
  useLocalWrite,
} from "./workspace";

type S = components["schemas"];
type Query = S["AnalyticsQuery"];
type Report = S["AnalyticsResult"];
type Row = Report["series"][number];
type Metric = Query["metric"];
type Navigate = (section: "vacancies" | "applications", id: string) => void;
const metrics: Partial<Record<Metric, string>> = {
  overview: "Сводка",
  funnel: "Воронка подбора",
  volume: "Отклики и закрытия по датам",
  stage_duration: "Длительность этапов",
  time_to_fill: "Срок заполнения вакансии",
  time_to_hire: "Срок найма от первого контакта",
  cost_per_hire: "Расходы и стоимость найма",
  match_distribution: "Распределение оценок соответствия",
  skill_coverage: "Покрытие навыков",
  outcomes: "Наблюдаемые результаты после выхода",
  efficiency: "Эффективность заполнения",
  model_quality: "Итоговая оценка модели",
  scenario_effect: "Сравнение заданных сценариев",
};
const rowLabels: Record<string, string> = {
  median: "Медиана",
  mean: "Среднее",
  p25: "25-й перцентиль",
  p75: "75-й перцентиль",
  quality: "Наблюдаемое качество",
  performance: "Результативность",
  adaptation: "Пройден испытательный срок",
  retention_12m: "Работают на 365-й день",
  ramp_up_speed: "Скорость достижения KPI",
  retention_incomplete: "Неполное окно удержания",
  cost_delta: "Разница стоимости",
  duration_delta: "Разница сроков",
  quality_delta: "Разница качества",
  cost_relative_pct: "Изменение стоимости",
  duration_relative_pct: "Изменение срока",
  quality_relative_pct: "Изменение качества",
  savings: "Разница общих затрат",
  roi_pct: "Сценарный ROI",
  confirmed: "Подтверждено",
  partial: "Частично подтверждено",
  unmet: "Не соответствует",
  unknown: "Нужно проверить",
};
const definitions: Partial<Record<Metric, string>> = {
  funnel:
    "Когорта заявок по дате отклика. Учитываются подтверждённые события к дате среза.",
  time_to_fill:
    "Календарные дни от открытия поиска до первого действующего принятого оффера. Когорта закрытых вакансий.",
  time_to_hire:
    "Календарные дни от первого контакта по заявке до принятия оффера. Когорта закрытых вакансий.",
  cost_per_hire:
    "Подтверждённые расходы закрытых вакансий, включая закрытие без найма, делятся на число выходов в тех же вакансиях. Расходы сгруппированы по источнику записи.",
  match_distribution:
    "Учитываются сохранённые оценки для действующей на дату среза версии требований.",
  skill_coverage:
    "Проверки навыков сгруппированы по вакансии и версии требований каждой заявки.",
  outcomes:
    "Когорта фактических выходов. Охват каждого результата указан отдельно.",
  efficiency:
    "База — сопоставимые вакансии за 12 месяцев. Для расчёта нужны наблюдаемое качество, расход, срок и база от 30 записей.",
};
const pageSize = 24;
const label = (key: string) =>
  rowLabels[key] || stageLabels[key as S["Stage"]] || key;
const rowName = (row: Row, index: number) =>
  row.application_id === row.key ? `Заявка ${index + 1}` : label(row.key);

function valueLabel(value: number | null, unit: string) {
  if (value === null) return "—";
  if (unit === "RUB")
    return new Intl.NumberFormat("ru-RU", {
      style: "currency",
      currency: "RUB",
    }).format(value);
  const formatted = (value * (unit === "share" ? 100 : 1)).toLocaleString(
    "ru-RU",
    { maximumFractionDigits: 2 },
  );
  return (
    formatted +
    (unit === "share" || unit === "percent"
      ? "%"
      : unit === "days"
        ? " дн."
        : "")
  );
}

function VolumeTrend({ rows }: { rows: Row[] }) {
  const canvas = useRef<HTMLCanvasElement>(null);
  const [selected, setSelected] = useState<string>();
  const dates = [...new Set(rows.map((row) => row.key))].sort();
  const indices = new Map(dates.map((date, index) => [date, index]));
  const encoded = JSON.stringify(rows);
  useEffect(() => {
    const element = canvas.current;
    if (!element) return;
    const values = JSON.parse(encoded) as Row[];
    const days = [...new Set(values.map((row) => row.key))].sort();
    const groups = ["Отклики", "Закрытия вакансий"];
    const bounds = [48, 18, 720, 164] as const;
    const largest = Math.max(1, ...values.map((row) => row.value ?? 0));
    const context = element.getContext("2d");
    if (!context) return;
    context.clearRect(0, 0, element.width, element.height);
    context.font = "13px sans-serif";
    context.fillStyle = "#53665a";
    context.fillText(String(largest), 6, bounds[1] + 5);
    context.fillText("0", 6, bounds[3] + 4);
    context.fillText(days[0] ?? "", bounds[0], 186);
    context.fillText(days[days.length - 1] ?? "", bounds[2] - 68, 186);
    context.strokeStyle = "#acbdb2";
    context.beginPath();
    context.moveTo(bounds[0], bounds[1]);
    context.lineTo(bounds[0], bounds[3]);
    context.lineTo(bounds[2], bounds[3]);
    context.stroke();
    groups.forEach((group, index) => {
      context.strokeStyle = index ? "#98694d" : "#247352";
      context.fillStyle = context.strokeStyle;
      context.lineWidth = 2.5;
      context.beginPath();
      const points = new Map(
        values
          .filter((value) => value.group === group)
          .map((value) => [value.key, value.value ?? 0]),
      );
      days.forEach((day, i) => {
        const x =
          bounds[0] +
          ((bounds[2] - bounds[0]) * i) / Math.max(1, days.length - 1);
        const y =
          bounds[3] -
          ((bounds[3] - bounds[1]) * (points.get(day) ?? 0)) / largest;
        if (i === 0) context.moveTo(x, y);
        else context.lineTo(x, y);
        if (days.length === 1) context.fillRect(x - 2, y - 2, 4, 4);
      });
      context.stroke();
    });
  }, [encoded]);
  return (
    <div className="workspace-card editor">
      <h3>Динамика по датам</h3>
      <canvas
        ref={canvas}
        width={740}
        height={200}
        className="volume-canvas"
        role="img"
        aria-label="Линии количества откликов и закрытых вакансий. Точные значения приведены в таблице."
        onClick={(event) => {
          const box = event.currentTarget.getBoundingClientRect();
          const location = ((event.clientX - box.left) / box.width) * 740;
          const index = Math.min(
            dates.length - 1,
            Math.max(
              0,
              Math.round(((location - 48) / 672) * (dates.length - 1)),
            ),
          );
          setSelected(dates[index]);
        }}
      />
      <p className="trend-legend">
        <span>Отклики</span>
        <span>Закрытия вакансий</span>
      </p>
      {selected && indices.has(selected) && (
        <p role="status">
          {selected} ·{" "}
          {rows
            .filter((row) => row.key === selected)
            .map((row) => `${row.group} ${row.value}`)
            .join(" · ")}
        </p>
      )}
    </div>
  );
}

function ScenarioFields() {
  return (
    <fieldset className="editor inset-editor">
      <legend>Два сценария для одной группы найма</legend>
      <div className="form-grid">
        <label>
          Группа
          <input name="segment" required maxLength={200} />
        </label>
        <label>
          Выходов в каждом сценарии
          <input name="hires" type="number" min={1} max={100_000} required />
        </label>
        <label>
          Затраты на систему, руб.
          <input name="system" type="number" min={0} step="0.01" required />
        </label>
      </div>
      {["base", "alternative"].map((prefix, index) => (
        <fieldset className="form-grid" key={prefix}>
          <legend>
            {index ? "Сценарий для сравнения" : "Базовый сценарий"}
          </legend>
          <label>
            Стоимость найма, руб.
            <input name={`${prefix}_cost`} type="number" min={0} step="0.01" />
          </label>
          <label>
            Медиана срока, дни
            <input name={`${prefix}_days`} type="number" min={0} step="0.01" />
          </label>
          <label>
            Качество, %
            <input
              name={`${prefix}_quality`}
              type="number"
              min={0}
              max={100}
              step="0.01"
            />
          </label>
        </fieldset>
      ))}
    </fieldset>
  );
}

function SkillsHeatmap({
  rows,
  openRecord,
}: {
  rows: Row[];
  openRecord: Navigate;
}) {
  const statuses = ["confirmed", "partial", "unmet", "unknown"];
  const cells = new Map<string, Row[]>();
  for (const row of rows) {
    const key = `${row.vacancy_id}:${row.key}`;
    cells.set(key, [...(cells.get(key) ?? []), row]);
  }
  return (
    <div className="workspace-card editor">
      <h3>Покрытие навыков</h3>
      <div className="table-scroll">
        <table className="workspace-table">
          <thead>
            <tr>
              <th scope="col">Вакансия и навык</th>
              {statuses.map((status) => (
                <th scope="col" key={status}>
                  {label(status)}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {[...cells.entries()].map(([key, values]) => (
              <tr key={key}>
                <th scope="row">
                  {values[0].vacancy_id && (
                    <button
                      className="quiet-button"
                      onClick={() => {
                        if (values[0].vacancy_id)
                          openRecord("vacancies", values[0].vacancy_id);
                      }}
                    >
                      {values[0].vacancy_title}
                    </button>
                  )}
                  <small>{values[0].key}</small>
                </th>
                {statuses.map((status) => {
                  const row = values.find((value) => value.group === status);
                  const tone =
                    (row?.value ?? 0) / Math.max(1, row?.records ?? 0);
                  return (
                    <td
                      key={status}
                      style={{
                        backgroundColor: `rgba(48, 123, 82, ${tone * 0.38})`,
                      }}
                    >
                      {row?.value == null
                        ? "—"
                        : `${row.value} / ${row.records}`}
                    </td>
                  );
                })}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}

function scenarioValues(form: FormData, prefix: string): S["ScenarioValues"] {
  const optional = (key: string, divisor = 1) => {
    const value = formValue(form, `${prefix}_${key}`);
    return value === "" ? null : Number(value) / divisor;
  };
  return {
    cost_per_hire: optional("cost"),
    duration_days: optional("days"),
    quality: optional("quality", 100),
  };
}

export default function Analytics({
  initialVacancyId,
  openRecord,
}: {
  initialVacancyId?: string;
  openRecord: Navigate;
}) {
  const [metric, setMetric] = useState<Metric>(
    initialVacancyId ? "funnel" : "overview",
  );
  const [vacancy, setVacancy] = useState(initialVacancyId ?? "");
  const [result, setResult] = useState<Report>();
  const [pending, setPending] = useState(false);
  const [error, setError] = useState("");
  const [exporting, setExporting] = useState(false);
  const [exportStatus, setExportStatus] = useState("");
  const [page, setPage] = useState(0);
  const [highlighted, setHighlighted] = useState<number>();
  const [rateStatus, setRateStatus] = useState("");
  const rateRequest = useLocalWrite();
  const [initial] = useState(() => {
    const start = new Date();
    start.setDate(start.getDate() - 30);
    const end = new Date();
    end.setDate(end.getDate() + 1);
    return [
      localTimeInput(start).slice(0, 10),
      localTimeInput(end).slice(0, 10),
    ] as const;
  });
  const name = result ? (metrics[result.query.metric] ?? "Отчёт") : "";
  const rows =
    result?.series.slice(page * pageSize, (page + 1) * pageSize) ?? [];
  const scales = new Map<string, number>();
  for (const row of rows) {
    const unit = row.unit ?? result?.unit ?? "count";
    scales.set(unit, Math.max(scales.get(unit) ?? 0, Math.abs(row.value ?? 0)));
  }

  async function calculate(query: Query) {
    setPending(true);
    setError("");
    setExportStatus("");
    try {
      setResult(
        await localApi<Report>("/v1/analytics", {
          method: "POST",
          body: query,
        }),
      );
      setPage(0);
      setHighlighted(undefined);
    } catch (problem) {
      setError(errorText(problem));
    } finally {
      setPending(false);
    }
  }

  async function save(format: "csv" | "png" | "pdf") {
    if (!result) return;
    setExporting(true);
    setExportStatus("");
    setError("");
    try {
      if (
        await invoke<boolean>("save_analytics_report", {
          format,
          query: result.query,
          title: name,
          page,
        })
      )
        setExportStatus("Отчёт сохранён.");
    } catch {
      setError("Не удалось сохранить отчёт.");
    } finally {
      setExporting(false);
    }
  }

  return (
    <div className="workspace-stack">
      <header className="page-heading">
        <h1>Графики</h1>
      </header>
      <form
        className="workspace-card editor"
        onSubmit={(event) => {
          event.preventDefault();
          const form = new FormData(event.currentTarget);
          const query: Query = {
            metric,
            from: formValue(form, "from"),
            until: formValue(form, "until"),
            cutoff_at: new Date(formValue(form, "cutoff")).toISOString(),
            vacancy_id: vacancy || undefined,
            role_family: formValue(form, "role") || undefined,
            seniority: formValue(form, "level") || undefined,
            source: formValue(form, "source") || undefined,
            stage: (formValue(form, "stage") as S["Stage"]) || undefined,
          };
          if (metric === "scenario_effect") {
            query.scenario = {
              segment: formValue(form, "segment"),
              hires: Number(formValue(form, "hires")),
              system_cost_rub: Number(formValue(form, "system")),
              baseline: scenarioValues(form, "base"),
              comparison: scenarioValues(form, "alternative"),
            };
          }
          void calculate(query);
        }}
      >
        <div className="form-grid">
          <label>
            Метрика
            <select
              value={metric}
              onChange={(event) => setMetric(event.target.value as Metric)}
            >
              {Object.entries(metrics).map(([key, title]) => (
                <option value={key} key={key}>
                  {title}
                </option>
              ))}
            </select>
          </label>
          <label>
            С даты
            <input type="date" name="from" defaultValue={initial[0]} required />
          </label>
          <label>
            До даты, исключая
            <input
              type="date"
              name="until"
              defaultValue={initial[1]}
              required
            />
          </label>
          <label>
            Дата среза
            <input
              type="datetime-local"
              name="cutoff"
              step="1"
              defaultValue={localTimeInput()}
              required
            />
          </label>
          <label>
            Семейство должностей
            <input name="role" maxLength={200} />
          </label>
          <label>
            Уровень
            <input name="level" maxLength={200} />
          </label>
          <label>
            Источник отклика
            <input name="source" maxLength={200} />
          </label>
          <label>
            Этап на дату среза
            <select name="stage">
              <option value="">Все</option>
              {Object.entries(stageLabels).map(([key, title]) => (
                <option value={key} key={key}>
                  {title}
                </option>
              ))}
            </select>
          </label>
        </div>
        <EntityPicker
          kind="vacancies"
          label="Вакансия"
          value={vacancy}
          onChange={setVacancy}
        />
        {metric === "scenario_effect" && <ScenarioFields />}
        <button className="primary-button" disabled={pending}>
          {pending ? "Считаем…" : "Построить отчёт"}
        </button>
      </form>
      {error && (
        <p role="alert" className="problem">
          {error}
        </p>
      )}
      {result && (
        <>
          <section className="workspace-card editor">
            <div className="panel-heading">
              <div>
                <h2>{name}</h2>
                <p>
                  {result.query.from} — {result.query.until} · срез{" "}
                  {dateTime(result.query.cutoff_at)} · {result.timezone}
                </p>
              </div>
              <div className="editor-actions" aria-label="Экспорт отчёта">
                {(["csv", "png", "pdf"] as const).map((format) => (
                  <button
                    key={format}
                    className="quiet-button"
                    disabled={exporting}
                    onClick={() => void save(format)}
                  >
                    {format.toUpperCase()}
                  </button>
                ))}
              </div>
            </div>
            <p>
              {definitions[result.query.metric]} {result.reason}
            </p>
            <p>
              Записей в когорте {result.records}
              {result.denominator == null
                ? ""
                : ` · знаменатель ${result.denominator}`}
              {result.records > 0 && result.records < 30
                ? " · Малая выборка"
                : ""}
            </p>
            {exportStatus && <p role="status">{exportStatus}</p>}
            {result.query.metric === "cost_per_hire" && (
              <div className="editor-actions">
                <button
                  className="quiet-button"
                  disabled={rateRequest.busy}
                  onClick={() => {
                    const snapshotOn = new Intl.DateTimeFormat("en-CA", {
                      timeZone: result.timezone ?? "Europe/Moscow",
                      year: "numeric",
                      month: "2-digit",
                      day: "2-digit",
                    }).format(new Date(result.query.cutoff_at));
                    void rateRequest.write<{ currencies: number }>(
                      "POST",
                      "/v1/fx/snapshots",
                      { snapshot_on: snapshotOn },
                      (answer) => {
                        setRateStatus(
                          `Сохранено курсов: ${answer.currencies}.`,
                        );
                        void calculate(result.query);
                      },
                    );
                  }}
                >
                  Загрузить курсы Банка России на дату среза
                </button>
                {rateStatus && <span role="status">{rateStatus}</span>}
                {rateRequest.error && (
                  <p role="alert" className="problem">
                    {rateRequest.error}
                  </p>
                )}
              </div>
            )}
          </section>
          {result.query.metric === "volume" && !!result.series.length && (
            <VolumeTrend rows={result.series} />
          )}
          {result.query.metric === "skill_coverage" && !!rows.length && (
            <SkillsHeatmap rows={rows} openRecord={openRecord} />
          )}
          {result.series.length ? (
            <section className="workspace-card editor">
              <h3>
                {result.query.metric === "skill_coverage"
                  ? "Покрытие навыков по вакансиям"
                  : "Значения отчёта"}
              </h3>
              <div className="table-scroll">
                <table className="workspace-table">
                  <thead>
                    <tr>
                      <th scope="col">Показатель</th>
                      <th scope="col">Срез</th>
                      <th scope="col">Значение</th>
                      <th scope="col">Наблюдения</th>
                    </tr>
                  </thead>
                  <tbody>
                    {rows.map((row, index) => {
                      const unit = row.unit ?? result.unit;
                      const formatted = valueLabel(row.value, unit);
                      return (
                        <tr
                          key={`${page}-${index}`}
                          className={
                            highlighted === index
                              ? "highlighted-row"
                              : undefined
                          }
                        >
                          <th scope="row">
                            {row.application_id || row.vacancy_id ? (
                              <button
                                className="quiet-button"
                                onClick={() => {
                                  if (row.application_id)
                                    openRecord(
                                      "applications",
                                      row.application_id,
                                    );
                                  else if (row.vacancy_id)
                                    openRecord("vacancies", row.vacancy_id);
                                }}
                              >
                                {rowName(row, page * pageSize + index)}
                              </button>
                            ) : (
                              rowName(row, page * pageSize + index)
                            )}
                            {row.vacancy_title && (
                              <small>{row.vacancy_title}</small>
                            )}
                          </th>
                          <td>{row.group ? label(row.group) : "—"}</td>
                          <td>
                            <span>{formatted}</span>
                            {row.value != null && !!scales.get(unit) && (
                              <button
                                className="report-bar"
                                title={formatted}
                                type="button"
                                aria-label={`${rowName(row, index)} ${formatted}`}
                                onClick={() => {
                                  setHighlighted(index);
                                  if (row.application_id)
                                    openRecord(
                                      "applications",
                                      row.application_id,
                                    );
                                  else if (row.vacancy_id)
                                    openRecord("vacancies", row.vacancy_id);
                                }}
                              >
                                <span
                                  style={{
                                    width: `${(100 * Math.abs(row.value)) / (scales.get(unit) || 1)}%`,
                                  }}
                                />
                              </button>
                            )}
                            {row.reason === "insufficient_reference" && (
                              <small>Недостаточно сопоставимых вакансий.</small>
                            )}
                            {row.reason === "missing_component" && (
                              <small>
                                Часть фактических показателей отсутствует.
                              </small>
                            )}
                          </td>
                          <td>
                            {row.records}
                            {row.denominator == null
                              ? ""
                              : ` / ${row.denominator}`}
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
              {result.series.length > pageSize && (
                <div className="editor-actions">
                  <button
                    className="quiet-button"
                    disabled={page === 0}
                    onClick={() => {
                      setHighlighted(undefined);
                      setPage(page - 1);
                    }}
                  >
                    Назад
                  </button>
                  <span>
                    {page + 1} из {Math.ceil(result.series.length / pageSize)}
                  </span>
                  <button
                    className="quiet-button"
                    disabled={(page + 1) * pageSize >= result.series.length}
                    onClick={() => {
                      setHighlighted(undefined);
                      setPage(page + 1);
                    }}
                  >
                    Далее
                  </button>
                </div>
              )}
            </section>
          ) : (
            <p className="empty-state">В выбранном срезе пока нет значений.</p>
          )}
        </>
      )}
    </div>
  );
}
