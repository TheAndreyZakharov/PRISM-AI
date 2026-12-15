import { invoke } from "@tauri-apps/api/core";
import { useEffect, useState } from "react";
import type { components } from "../../../packages/contracts/api.generated";
import { stageLabels } from "./Applications";
import ComparisonChart, { type ComparisonRow } from "./ComparisonChart";
import EntityPicker from "./EntityPicker";
import { useJob } from "./Imports";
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
  vacancy_comparison: "Сравнение вакансий",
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
  vacancy_responses: "Отклики",
  vacancy_match: "Медиана соответствия",
  vacancy_required: "Обязательные критерии",
  vacancy_optional: "Желательные критерии",
  vacancy_experience: "Максимальный обязательный порог опыта",
  vacancy_salary_min: "Зарплата от",
  vacancy_salary_max: "Зарплата до",
  vacancy_duration: "Срок заполнения",
  vacancy_cost: "Учтённые затраты",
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
  vacancy_comparison:
    "Отклики считаются по выбранному периоду. Опыт и требования берутся из версии на дату среза, зарплата и статус вакансии — из текущей карточки.",
  outcomes:
    "Когорта фактических выходов. Охват каждого результата указан отдельно.",
  efficiency:
    "База — сопоставимые вакансии за 12 месяцев. Для расчёта нужны наблюдаемое качество, расход, срок и база от 30 записей.",
};
const pageSize = 24;
type ExportFormat = "csv" | "png" | "pdf";
const exportFormats: ExportFormat[] = ["csv", "png", "pdf"];
const label = (key: string) =>
  rowLabels[key] || stageLabels[key as S["Stage"]] || key;
const rowName = (row: Row, index: number) =>
  row.application_id === row.key ? `Заявка ${index + 1}` : label(row.key);

function reportDates(days: number) {
  const now = new Date();
  const start = new Date(now);
  const end = new Date(now);
  start.setDate(start.getDate() - days + 1);
  end.setDate(end.getDate() + 1);
  return {
    from: localTimeInput(start).slice(0, 10),
    until: localTimeInput(end).slice(0, 10),
    cutoff_at: now.toISOString(),
  };
}

function valueLabel(value: number | null, unit: string) {
  if (value === null) return "—";
  if (unit === "RUB")
    return new Intl.NumberFormat("ru-RU", {
      style: "currency",
      currency: "RUB",
    }).format(value);
  if (/^[A-Z]{3}$/.test(unit))
    return `${value.toLocaleString("ru-RU", { maximumFractionDigits: 2 })} ${unit}`;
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
        : unit === "years"
          ? " лет"
          : "")
  );
}

const vacancyChartGroups: Record<string, string[]> = {
  Отклики: ["vacancy_responses"],
  "Текущие этапы": Object.keys(stageLabels),
  Соответствие: ["vacancy_match"],
  Требования: ["vacancy_required", "vacancy_optional"],
  "Требуемый опыт": ["vacancy_experience"],
  Оплата: ["vacancy_salary_min", "vacancy_salary_max"],
  "Срок заполнения": ["vacancy_duration"],
  "Учтённые затраты": ["vacancy_cost"],
};

function VacancyReportCharts({
  report,
  onRow,
  onApplication,
  onExport,
  exporting,
}: {
  report: Report;
  onRow: (id: string) => void;
  onApplication: (id: string) => void;
  onExport: (
    format: ExportFormat,
    chart: { group: string; page: number },
  ) => void;
  exporting: boolean;
}) {
  const [group, setGroup] = useState("Отклики");
  const [page, setPage] = useState(0);
  const keys = vacancyChartGroups[group];
  const byVacancy = new Map<string, Row[]>();
  for (const row of report.series) {
    if (!row.vacancy_id || row.group !== group) continue;
    const entries = byVacancy.get(row.vacancy_id) ?? [];
    entries.push(row);
    byVacancy.set(row.vacancy_id, entries);
  }
  const limit = 10;
  const from = page * limit;
  const visibleVacancies = Array.from(byVacancy).slice(from, from + limit);
  const visibleIds = new Set(visibleVacancies.map(([id]) => id));
  const observations = report.series.filter(
    (row) =>
      row.group === "Заявки по вакансиям" &&
      row.vacancy_id &&
      visibleIds.has(row.vacancy_id),
  );
  const units = new Map<string, ComparisonRow[]>();
  for (const [id, rows] of visibleVacancies) {
    const unit = rows[0].unit ?? "count";
    const chartRows = units.get(unit) ?? [];
    chartRows.push({
      id,
      label: rows[0].vacancy_title ?? "Вакансия",
      values: keys.map((key) => {
        const value = rows.find((row) => row.key === key)?.value;
        return value == null ? null : value * (unit === "share" ? 100 : 1);
      }),
      note:
        group === "Соответствие"
          ? `${rows[0].records} сохранённых оценок`
          : undefined,
    });
    units.set(unit, chartRows);
  }
  const labels: Record<string, string> = {
    count: group === "Требования" ? "критериев" : "заявок",
    share: "%",
    years: "лет",
    days: "дн.",
    RUB: "₽",
    money: "",
  };
  return (
    <section className="workspace-card editor">
      <div className="panel-heading">
        <h3>Вакансии в выбранном срезе</h3>
        <label>
          Показатель сравнения
          <select
            value={group}
            onChange={(event) => {
              setGroup(event.target.value);
              setPage(0);
            }}
          >
            {Object.keys(vacancyChartGroups).map((name) => (
              <option key={name}>{name}</option>
            ))}
          </select>
        </label>
      </div>
      {byVacancy.size > 0 && (
        <div
          className="editor-actions"
          aria-label="Экспорт выбранного сравнения"
        >
          {exportFormats.map((format) => (
            <button
              key={format}
              type="button"
              className="quiet-button"
              disabled={exporting}
              onClick={() => onExport(format, { group, page })}
            >
              График {format.toUpperCase()}
            </button>
          ))}
        </div>
      )}
      {Array.from(units, ([unit, rows]) => (
        <ComparisonChart
          key={unit}
          title={
            group === "Оплата" && unit !== "money"
              ? `${group} · ${unit}`
              : group
          }
          unit={labels[unit] ?? unit}
          rows={rows}
          series={keys.map((key) => ({ label: label(key) }))}
          stacked={group === "Текущие этапы" || group === "Требования"}
          max={unit === "share" ? 100 : undefined}
          onRow={onRow}
          note={
            group === "Оплата"
              ? "Валюты показаны отдельно. Вилки взяты из текущих карточек."
              : undefined
          }
        />
      ))}
      {observations.length > 0 && (
        <details>
          <summary>Малые выборки · заявки по вакансиям</summary>
          <p>Показаны вакансии с 1–29 откликами в текущем срезе.</p>
          <ChartExport
            group="Заявки по вакансиям"
            busy={exporting}
            save={(format, group) => onExport(format, { group, page })}
          />
          <div
            className="table-scroll"
            role="region"
            aria-label="Заявки по вакансиям"
            tabIndex={0}
          >
            <table className="workspace-table">
              <caption>Малая выборка · {observations.length} заявок</caption>
              <thead>
                <tr>
                  <th scope="col">Заявка</th>
                  <th scope="col">Дата отклика</th>
                  <th scope="col">Текущий этап</th>
                  <th scope="col">Соответствие</th>
                </tr>
              </thead>
              <tbody>
                {observations.map((row, index) => (
                  <tr key={row.application_id}>
                    <th scope="row">
                      <button
                        type="button"
                        className="quiet-button"
                        onClick={() => onApplication(row.application_id!)}
                      >
                        Заявка {index + 1} · {row.vacancy_title}
                      </button>
                    </th>
                    <td>{row.key}</td>
                    <td>{row.stage ? label(row.stage) : "Архив"}</td>
                    <td>{valueLabel(row.value, "share")}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </details>
      )}
      {byVacancy.size === 0 && (
        <p className="empty-state">В этом срезе нет вакансий.</p>
      )}
      {byVacancy.size > limit && (
        <div className="editor-actions">
          <button
            type="button"
            className="quiet-button"
            disabled={page === 0}
            onClick={() => setPage(page - 1)}
          >
            Назад
          </button>
          <span>
            {from + 1}–{Math.min(from + limit, byVacancy.size)} из{" "}
            {byVacancy.size}
          </span>
          <button
            type="button"
            className="quiet-button"
            disabled={from + limit >= byVacancy.size}
            onClick={() => setPage(page + 1)}
          >
            Далее
          </button>
        </div>
      )}
    </section>
  );
}

function VolumeTrend({ rows }: { rows: Row[] }) {
  const groups = ["Отклики", "Закрытия вакансий"];
  const days = new Map<string, Map<string, number | null>>();
  for (const row of rows) {
    if (!row.group || !groups.includes(row.group)) continue;
    const counts = days.get(row.key) ?? new Map();
    if (row.group) counts.set(row.group, row.value);
    days.set(row.key, counts);
  }
  return (
    <ComparisonChart
      title="Динамика по датам"
      trend
      unit="записей"
      series={groups.map((label) => ({ label }))}
      rows={Array.from(days, ([date, values]) => ({
        id: date,
        label: date,
        values: groups.map((group) => values.get(group) ?? null),
      }))}
    />
  );
}

function SmallOutcomeCohort({
  report,
  openRecord,
}: {
  report: Report;
  openRecord: Navigate;
}) {
  const outcomes = [
    "quality",
    "performance",
    "retention_12m",
    "adaptation",
    "ramp_up_speed",
  ];
  const applications = new Map<string, Map<string, number | null>>();
  for (const row of report.series) {
    if (!row.application_id || row.group !== "Наблюдения по заявкам") continue;
    const values = applications.get(row.application_id) ?? new Map();
    values.set(row.key, row.value);
    applications.set(row.application_id, values);
  }
  if (applications.size === 0) return null;
  return (
    <ComparisonChart
      title="Наблюдаемые результаты по отдельным заявкам"
      unit="%"
      max={100}
      note={`Малая выборка · число выходов ${report.records}. Показаны доступные наблюдения по каждой заявке.`}
      series={outcomes.map((key) => ({ label: label(key) }))}
      rows={Array.from(applications, ([id, values], index) => ({
        id,
        label: `Заявка ${index + 1}`,
        values: outcomes.map((key) => {
          const value = values.get(key);
          return value == null ? null : value * 100;
        }),
      }))}
      onRow={(id) => openRecord("applications", id)}
    />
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

const observationGroups = {
  funnel: "Этапы отдельных заявок",
  volume: "Отдельные отклики",
  match_distribution: "Наблюдения по заявкам",
  skill_coverage: "Навыки отдельных заявок",
  stage_duration: "Отдельные заявки",
  outcomes: "Наблюдения по заявкам",
  time_to_fill: "Закрытые вакансии",
  time_to_hire: "Заявки",
  cost_per_hire: "Закрытые вакансии",
} as const;

function observationGroup(report: Report): string | undefined {
  const metric = report.query.metric as keyof typeof observationGroups;
  const group = observationGroups[metric];
  if (
    !group ||
    ([
      "stage_duration",
      "time_to_fill",
      "time_to_hire",
      "cost_per_hire",
    ].includes(metric) &&
      report.records >= 30)
  )
    return;
  return report.series.some(
    (row) => row.group === group && (row.application_id || row.vacancy_id),
  )
    ? group
    : undefined;
}

function SmallApplicationActivity({
  report,
  onRow,
}: {
  report: Report;
  onRow?: (id: string) => void;
}) {
  const metric = report.query.metric;
  if (metric !== "funnel" && metric !== "volume") return null;
  const snapshots = new Map<string, string[]>();
  for (const row of report.series) {
    if (row.group !== observationGroups[metric] || !row.application_id)
      continue;
    const values = snapshots.get(row.application_id) ?? [];
    values.push(metric === "funnel" ? label(row.stage ?? row.key) : row.key);
    snapshots.set(row.application_id, values);
  }
  if (snapshots.size === 0) return null;
  const heading = metric === "funnel" ? "Достигнутые этапы" : "Дата отклика";
  return (
    <section className="workspace-card editor">
      <h4>{observationGroups[metric]}</h4>
      <p>Малая выборка · {snapshots.size} заявок в когорте.</p>
      <div
        className="table-scroll"
        role="region"
        tabIndex={0}
        aria-label={heading}
      >
        <table className="workspace-table">
          <thead>
            <tr>
              <th scope="col">Заявка</th>
              <th scope="col">{heading}</th>
            </tr>
          </thead>
          <tbody>
            {Array.from(snapshots, ([id, values], index) => (
              <tr key={id}>
                <th scope="row">
                  {onRow ? (
                    <button
                      type="button"
                      className="quiet-button"
                      onClick={() => onRow(id)}
                    >
                      Заявка {index + 1}
                    </button>
                  ) : (
                    `Заявка ${index + 1}`
                  )}
                </th>
                <td>{values.join(" · ")}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  );
}

const closingObservationGroup = "Отдельные закрытия";

function SmallVacancyClosings({
  report,
  onRow,
}: {
  report: Report;
  onRow?: (id: string) => void;
}) {
  if (report.query.metric !== "volume") return null;
  const closures = report.series.filter(
    (row) => row.group === closingObservationGroup,
  );
  if (!closures.length) return null;
  return (
    <section className="workspace-card editor">
      <h4>{closingObservationGroup}</h4>
      <p>Малая выборка · {closures.length} закрытий за период.</p>
      <div
        className="table-scroll"
        role="region"
        tabIndex={0}
        aria-label="Даты закрытия вакансий"
      >
        <table className="workspace-table">
          <thead>
            <tr>
              <th scope="col">Вакансия</th>
              <th scope="col">Дата закрытия</th>
            </tr>
          </thead>
          <tbody>
            {closures.map((row, index) => (
              <tr key={`${row.vacancy_id}-${row.key}-${index}`}>
                <th scope="row">
                  {onRow && row.vacancy_id ? (
                    <button
                      type="button"
                      className="quiet-button"
                      onClick={() => onRow(row.vacancy_id!)}
                    >
                      {row.vacancy_title}
                    </button>
                  ) : (
                    row.vacancy_title
                  )}
                </th>
                <td>{row.key}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  );
}

function SmallOperations({
  report,
  openRecord,
}: {
  report: Report;
  openRecord: Navigate;
}) {
  const metric = report.query.metric;
  if (
    metric !== "time_to_fill" &&
    metric !== "time_to_hire" &&
    metric !== "cost_per_hire"
  )
    return null;
  const group = observationGroup(report);
  if (!group) return null;
  const isHire = metric === "time_to_hire";
  const measurements = report.series.filter((row) => row.group === group);
  const caption =
    metric === "cost_per_hire" ? "Учтённые расходы" : "Измеренный срок";
  return (
    <ComparisonChart
      title={group}
      unit={metric === "cost_per_hire" ? "₽" : "дн."}
      series={[{ label: caption }]}
      rows={measurements.map((row, index) => ({
        id: (isHire ? row.application_id : row.vacancy_id)!,
        label: isHire ? `Заявка ${index + 1}` : row.key,
        values: [row.value],
      }))}
      onRow={(id) => openRecord(isHire ? "applications" : "vacancies", id)}
      note={`Малая выборка · ${measurements.length} записей.`}
    />
  );
}

function ObservationExport({
  report,
  busy,
  save,
}: {
  report: Report;
  busy: boolean;
  save: (format: ExportFormat, group: string) => void;
}) {
  const individual = observationGroup(report);
  const currentStages =
    report.query.metric === "stage_duration" &&
    report.series.some((row) => row.group === "Текущие заявки");
  const hasClosures =
    report.query.metric === "volume" &&
    report.series.some((row) => row.group === closingObservationGroup);
  const groups = [
    ...(individual ? [individual] : []),
    ...(currentStages ? ["Текущие заявки"] : []),
    ...(hasClosures ? [closingObservationGroup] : []),
  ];
  if (!groups.length) return null;
  return (
    <>
      {groups.map((group) => (
        <ChartExport key={group} group={group} busy={busy} save={save} />
      ))}
    </>
  );
}

function ChartExport({
  group,
  busy,
  save,
}: {
  group: string;
  busy: boolean;
  save: (format: ExportFormat, group: string) => void;
}) {
  return (
    <div
      className="editor-actions"
      role="group"
      aria-label={`Экспорт · ${group}`}
    >
      {exportFormats.map((format) => (
        <button
          key={format}
          type="button"
          className="quiet-button"
          disabled={busy}
          onClick={() => save(format, group)}
        >
          {group} {format.toUpperCase()}
        </button>
      ))}
    </div>
  );
}

function SmallMatchCohort({
  report,
  onRow,
}: {
  report: Report;
  onRow?: (applicationId: string) => void;
}) {
  const observations = report.series.filter((row) => row.application_id);
  if (!observations.length) return null;
  return (
    <ComparisonChart
      title="Наблюдения соответствия по заявкам"
      unit="%"
      series={[{ label: "Сохранённая оценка" }]}
      rows={observations.map((row, index) => ({
        id: row.application_id!,
        label: `Заявка ${index + 1}`,
        values: [row.value === null ? null : 100 * row.value],
        note: row.value === null ? "Оценка отсутствует" : undefined,
      }))}
      onRow={onRow}
      note={`Малая выборка · ${observations.length} заявок.`}
    />
  );
}

function SmallStageDuration({
  report,
  onRow,
}: {
  report: Report;
  onRow?: (applicationId: string) => void;
}) {
  const intervals = report.series.filter(
    (row) => row.group === "Отдельные заявки" && row.application_id,
  );
  const openIntervals = report.series
    .filter((row) => row.group === "Текущие заявки" && row.application_id)
    .sort((left, right) => (right.value ?? 0) - (left.value ?? 0));
  if (intervals.length === 0 && openIntervals.length === 0) return null;
  const applications = new Map<string, number>();
  const recordByRow = new Map<string, string>();
  const rows = intervals.map((row, index) => {
    const applicationId = row.application_id!;
    if (!applications.has(applicationId)) {
      applications.set(applicationId, applications.size + 1);
    }
    const id = `interval-${index}`;
    recordByRow.set(id, applicationId);
    return {
      id,
      label: `Заявка ${applications.get(applicationId)} · ${label(row.stage ?? row.key)}`,
      values: [row.value],
    };
  });
  return (
    <>
      {openIntervals.length > 0 && (
        <ComparisonChart
          title="Заявки дольше всего на текущем этапе"
          unit="дн."
          series={[{ label: "Дней с последнего перехода" }]}
          rows={openIntervals.slice(0, 20).map((row, index) => ({
            id: row.application_id!,
            label: `Заявка ${index + 1} · ${label(row.stage ?? row.key)}`,
            values: [row.value],
            note: row.last_activity_at
              ? `Последнее действие: ${dateTime(row.last_activity_at)}`
              : undefined,
          }))}
          onRow={onRow}
          note={`Активные заявки в выбранной когорте: ${openIntervals.length}. Показаны до 20 самых давних; срок считается от последнего перехода, известного на дату среза.`}
        />
      )}
      {report.records < 30 && (
        <ComparisonChart
          title="Завершённые интервалы по заявкам"
          unit="дн."
          series={[{ label: "Длительность этапа" }]}
          rows={rows}
          onRow={onRow ? (id) => onRow(recordByRow.get(id)!) : undefined}
          note={`Малая выборка · ${report.records} заявок в когорте · ${intervals.length} завершённых интервалов. Открытые интервалы учитываются отдельно выше.`}
        />
      )}
    </>
  );
}

const vacancyMetrics = {
  funnel: "Воронка",
  volume: "Динамика откликов",
  match_distribution: "Соответствие кандидатов",
  stage_duration: "Длительность этапов",
} as const;

const vacancyOverviewChartGroups = {
  funnel: "Достигли этапа",
  volume: "Динамика по датам",
  match_distribution: "Распределение соответствия",
  stage_duration: "Медианы этапов",
} as const;

export function VacancyCharts({
  vacancyId,
  openApplication,
}: {
  vacancyId: string;
  openApplication?: (id: string) => void;
}) {
  const [metric, setMetric] = useState<keyof typeof vacancyMetrics>("funnel");
  const [period, setPeriod] = useState(30);
  const [revision, setRevision] = useState(0);
  const [report, setReport] = useState<Report>();
  const [error, setError] = useState("");
  const [exporting, setExporting] = useState(false);
  const [exportMessage, setExportMessage] = useState("");

  async function saveChart(format: ExportFormat, group: string) {
    if (!report) return;
    setExporting(true);
    setExportMessage("");
    try {
      const written = await invoke<boolean>("save_analytics_report", {
        format,
        query: report.query,
        title: group,
        page: 0,
        chartGroup: group,
      });
      if (written) setExportMessage("График сохранён.");
    } catch {
      setExportMessage("Не удалось сохранить график.");
    } finally {
      setExporting(false);
    }
  }

  useEffect(() => {
    const controller = new AbortController();
    const query: Query = {
      metric,
      vacancy_id: vacancyId,
      ...reportDates(period),
    };
    void localApi<Report>("/v1/analytics", {
      method: "POST",
      body: query,
    }).then(
      (ready) => {
        if (!controller.signal.aborted) {
          setReport(ready);
          setError("");
        }
      },
      (failure: unknown) => {
        if (!controller.signal.aborted) {
          setReport(undefined);
          setError(errorText(failure));
        }
      },
    );
    return () => controller.abort();
  }, [metric, period, revision, vacancyId]);
  const rows = (report?.series ?? []).filter((row) =>
    metric === "funnel"
      ? row.group === "Достигли этапа"
      : metric === "stage_duration"
        ? row.key === "median"
        : !row.application_id,
  );
  return (
    <section className="workspace-card editor" aria-label="Графики вакансии">
      <h3>Графики вакансии</h3>
      <div className="editor-actions">
        <label>
          Показатель
          <select
            value={metric}
            onChange={(event) => {
              setReport(undefined);
              setError("");
              setMetric(event.target.value as keyof typeof vacancyMetrics);
            }}
          >
            {Object.entries(vacancyMetrics).map(([key, title]) => (
              <option key={key} value={key}>
                {title}
              </option>
            ))}
          </select>
        </label>
        <label>
          Период
          <select
            value={period}
            onChange={(event) => {
              setReport(undefined);
              setError("");
              setPeriod(Number(event.target.value));
            }}
          >
            {[30, 90, 365].map((days) => (
              <option key={days} value={days}>
                {days} дней
              </option>
            ))}
          </select>
        </label>
        <button
          type="button"
          className="quiet-button"
          onClick={() => {
            setReport(undefined);
            setError("");
            setRevision((previous) => previous + 1);
          }}
        >
          Обновить
        </button>
      </div>
      {error && (
        <p className="problem" role="alert">
          {error}
        </p>
      )}
      {!report && !error && <p role="status">Считаем показатели…</p>}
      {report &&
        metric === "volume" &&
        (rows.length ? (
          <VolumeTrend rows={rows} />
        ) : (
          <p className="empty-state">Откликов и закрытий за период пока нет.</p>
        ))}
      {report && metric === "match_distribution" && (
        <SmallMatchCohort report={report} onRow={openApplication} />
      )}
      {report && metric === "stage_duration" && (
        <SmallStageDuration report={report} onRow={openApplication} />
      )}
      {report && (
        <SmallApplicationActivity report={report} onRow={openApplication} />
      )}
      {report && <SmallVacancyClosings report={report} />}
      {report && (
        <ObservationExport report={report} busy={exporting} save={saveChart} />
      )}
      {report && !!rows.length && (
        <ChartExport
          group={vacancyOverviewChartGroups[metric]}
          busy={exporting}
          save={saveChart}
        />
      )}
      {exportMessage && <p role="status">{exportMessage}</p>}
      {report && metric !== "volume" && (
        <ComparisonChart
          title={vacancyMetrics[metric]}
          unit={metric === "stage_duration" ? "дн." : "заявок"}
          series={[
            { label: metric === "stage_duration" ? "Медиана" : "Количество" },
          ]}
          rows={rows.map((row, index) => ({
            id: `${row.key}-${index}`,
            label:
              metric === "stage_duration"
                ? label(row.group ?? row.key)
                : label(row.key),
            values: [row.value],
            note:
              metric === "stage_duration"
                ? `${row.records} завершённых интервалов`
                : undefined,
          }))}
          note={`Когорта заявок · ${report.records}.${report.records > 0 && report.records < 30 ? " Малая выборка." : ""}`}
        />
      )}
    </section>
  );
}

export default function Analytics({
  initialVacancyId,
  openRecord,
}: {
  initialVacancyId?: string;
  openRecord: Navigate;
}) {
  const [metric, setMetric] = useState<Metric>(
    initialVacancyId ? "funnel" : "vacancy_comparison",
  );
  const [vacancy, setVacancy] = useState(initialVacancyId ?? "");
  const [jobId, setJobId] = useState<string>();
  const [previousReport, setPreviousReport] = useState<Report>();
  const queue = useLocalWrite();
  const operation = useLocalWrite();
  const build = useJob(jobId);
  const pending =
    queue.busy ||
    (!!jobId &&
      !build.error &&
      (!build.job || ["queued", "running"].includes(build.job.state)));
  const result = build.job?.result?.report ?? previousReport;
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
    setPreviousReport(result);
    setError("");
    setExportStatus("");
    await queue.write<S["Job"]>("POST", "/v1/analytics/jobs", query, (job) => {
      setJobId(job.id);
      setPage(0);
      setHighlighted(undefined);
    });
  }

  async function save(
    format: ExportFormat,
    chart?: { group: string; page: number },
  ) {
    if (!result) return;
    setExporting(true);
    setExportStatus("");
    setError("");
    try {
      if (
        await invoke<boolean>("save_analytics_report", {
          format,
          query: result.query,
          title: chart ? `${name} · ${chart.group}` : name,
          page: chart?.page ?? page,
          chartGroup: chart?.group,
        })
      )
        setExportStatus(chart ? "График сохранён." : "Отчёт сохранён.");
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
            open_vacancies_only:
              metric === "vacancy_comparison" && form.has("openOnly"),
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
        {metric === "vacancy_comparison" && (
          <label className="inline-check">
            <input type="checkbox" name="openOnly" defaultChecked />
            Только вакансии, открытые сейчас
          </label>
        )}
        {metric === "scenario_effect" && <ScenarioFields />}
        <button className="primary-button" disabled={pending}>
          {pending ? "Считаем…" : "Построить отчёт"}
        </button>
        {pending && jobId && (
          <div className="editor-actions">
            <progress
              aria-label="Готовность отчёта"
              value={build.job?.progress_count ?? 0}
              max={build.job?.total_count ?? 1}
            />
            <button
              type="button"
              className="quiet-button"
              disabled={operation.busy}
              onClick={() =>
                void operation.write(
                  "POST",
                  `/v1/jobs/${jobId}/cancel`,
                  undefined,
                  build.refresh,
                )
              }
            >
              Отменить расчёт
            </button>
          </div>
        )}
      </form>
      {build.job?.state === "cancelled" && <p role="status">Расчёт отменён.</p>}
      {(queue.error || operation.error || build.error || build.job?.error) && (
        <p role="alert" className="problem">
          {queue.error ||
            operation.error ||
            build.error ||
            build.job?.error?.message}
        </p>
      )}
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
                {result.data_origin === "local" && (
                  <p>
                    Локальный профиль · {result.query.from} —{" "}
                    {result.query.until}
                    {" · срез "}
                    {dateTime(result.query.cutoff_at)} · {result.timezone}
                  </p>
                )}
                {result.data_origin === "synthetic" && (
                  <p>
                    Синтетическая оценка ·{" "}
                    {result.dataset_version ?? "выпуск не определён"}
                  </p>
                )}
                {result.data_origin === "scenario" && (
                  <p>Сценарный расчёт по введённым допущениям</p>
                )}
                {result.data_origin === "benchmark" && (
                  <p>
                    Сравнительный набор ·{" "}
                    {result.dataset_version ?? "выпуск не определён"}
                  </p>
                )}
              </div>
              <div className="editor-actions" aria-label="Экспорт отчёта">
                {exportFormats.map((format) => (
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
            <>
              <VolumeTrend rows={result.series} />
              <ChartExport
                group={vacancyOverviewChartGroups.volume}
                busy={exporting}
                save={(format, group) => void save(format, { group, page: 0 })}
              />
            </>
          )}
          {result.query.metric === "match_distribution" && (
            <SmallMatchCohort
              report={result}
              onRow={(id) => openRecord("applications", id)}
            />
          )}
          {result.query.metric === "stage_duration" && (
            <SmallStageDuration
              report={result}
              onRow={(id) => openRecord("applications", id)}
            />
          )}
          {result.query.metric === "outcomes" && (
            <SmallOutcomeCohort report={result} openRecord={openRecord} />
          )}
          <SmallApplicationActivity
            report={result}
            onRow={(id) => openRecord("applications", id)}
          />
          <SmallVacancyClosings
            report={result}
            onRow={(id) => openRecord("vacancies", id)}
          />
          <SmallOperations report={result} openRecord={openRecord} />
          <ObservationExport
            report={result}
            busy={exporting}
            save={(format, group) => void save(format, { group, page: 0 })}
          />
          {result.query.metric === "skill_coverage" &&
            rows.some((row) => !row.application_id) && (
              <SkillsHeatmap
                rows={rows.filter((row) => !row.application_id)}
                openRecord={openRecord}
              />
            )}
          {result.query.metric === "vacancy_comparison" && (
            <VacancyReportCharts
              key={result.query.cutoff_at}
              report={result}
              onRow={(id) => openRecord("vacancies", id)}
              onApplication={(id) => openRecord("applications", id)}
              onExport={(format, chart) => void save(format, chart)}
              exporting={exporting}
            />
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
