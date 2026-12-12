import { useState } from "react";
import type { components } from "../../../packages/contracts/api.generated";
import {
  dateTime,
  formValue,
  localTimeInput,
  useLocalWrite,
  useResource,
} from "./workspace";

type S = components["schemas"];
type Expense = S["HiringCost"];
const rubles = (amount: number) =>
  new Intl.NumberFormat("ru-RU", { style: "currency", currency: "RUB" }).format(
    amount,
  );
const numericPercent = (value?: number | null, digits = 1) =>
  value == null ? "—" : `${(value * 100).toFixed(digits)}%`;
const today = () => localTimeInput().slice(0, 10);

function currencyDigits(currency: string) {
  if (["JPY", "KRW", "VND", "XAF", "XOF"].includes(currency)) return 0;
  if (["BHD", "KWD", "OMR", "TND", "JOD"].includes(currency)) return 3;
  return 2;
}

function expenseMinor(value: string, currency: string) {
  const [major, minor = ""] = value.replace(",", ".").split(".");
  const digits = currencyDigits(currency);
  if (!/^\d+(?:[.,]\d+)?$/.test(value) || minor.length > digits) return null;
  const total = Number(major + minor.padEnd(digits, "0"));
  return Number.isSafeInteger(total) ? total : null;
}

function ExpenseForm({
  item,
  vacancyId,
  done,
  close,
}: {
  item?: Expense;
  vacancyId: string;
  done: () => void;
  close: () => void;
}) {
  const write = useLocalWrite();
  const [error, setError] = useState("");
  return (
    <form
      className="editor inset-editor"
      onSubmit={(event) => {
        event.preventDefault();
        setError("");
        const form = new FormData(event.currentTarget);
        const currency = formValue(form, "currency").toUpperCase();
        const minor = expenseMinor(formValue(form, "amount"), currency);
        if (minor == null) {
          setError("Проверьте сумму и число дробных знаков валюты.");
          return;
        }
        const body: S["HiringCostInput"] = {
          category: formValue(form, "category"),
          currency,
          amount_minor: minor,
          incurred_on: formValue(form, "date"),
          source: item?.source ?? formValue(form, "source"),
          source_ref: item?.source_ref ?? formValue(form, "receipt"),
        };
        void write.write<Expense>(
          "POST",
          `/v1/vacancies/${vacancyId}/costs`,
          body,
          done,
        );
      }}
    >
      <div className="form-grid">
        <label>
          Статья расхода
          <input
            name="category"
            required
            defaultValue={item?.category}
            maxLength={200}
          />
        </label>
        <label>
          Сумма
          <input
            name="amount"
            inputMode="decimal"
            required
            defaultValue={
              item
                ? (
                    item.amount_minor /
                    10 ** currencyDigits(item.currency)
                  ).toFixed(currencyDigits(item.currency))
                : undefined
            }
          />
        </label>
        <label>
          Валюта
          <input
            name="currency"
            pattern="[A-Za-z]{3}"
            maxLength={3}
            required
            defaultValue={item?.currency ?? "RUB"}
          />
        </label>
        <label>
          Дата расхода
          <input
            name="date"
            type="date"
            max={today()}
            required
            defaultValue={item?.incurred_on ?? today()}
          />
        </label>
        <label>
          Источник или канал
          <input
            name="source"
            readOnly={!!item}
            required
            defaultValue={item?.source}
            maxLength={200}
          />
        </label>
        <label>
          Номер записи или документа
          <input
            name="receipt"
            readOnly={!!item}
            required
            defaultValue={item?.source_ref}
            maxLength={200}
          />
        </label>
      </div>
      {(error || write.error) && (
        <p className="problem" role="alert">
          {error || write.error}
        </p>
      )}
      <div className="editor-actions">
        <button className="primary-button" disabled={write.busy}>
          Сохранить расход
        </button>
        <button type="button" className="quiet-button" onClick={close}>
          Отмена
        </button>
      </div>
    </form>
  );
}

export function VacancyFinance({ vacancy }: { vacancy: S["Vacancy"] }) {
  const [open, setOpen] = useState(false);
  const [editing, setEditing] = useState<Expense | "new">();
  const [cursor, setCursor] = useState<string>();
  const [rates, setRates] = useState("");
  const base = `/v1/vacancies/${vacancy.id}` as const;
  const costs = useResource<{ items: Expense[]; next_cursor: string | null }>(
    open ? `${base}/costs` : undefined,
    { cursor },
  );
  const coverage = useResource<S["CostCoverage"]>(
    open ? `${base}/cost-coverage` : undefined,
  );
  const write = useLocalWrite();

  return (
    <details
      className="workspace-card editor match-panel"
      onToggle={(event) => setOpen(event.currentTarget.open)}
    >
      <summary>Расходы на подбор</summary>
      {open && (
        <div className="editor">
          {(costs.error || coverage.error || write.error) && (
            <p role="alert" className="problem">
              {costs.error || coverage.error || write.error}
            </p>
          )}
          {!costs.data && !costs.error && (
            <p role="status">Загружаем расходы…</p>
          )}
          {!vacancy.archived_at && (
            <button className="quiet-button" onClick={() => setEditing("new")}>
              Добавить расход
            </button>
          )}
          {editing && (
            <ExpenseForm
              key={editing === "new" ? editing : editing.id}
              item={editing === "new" ? undefined : editing}
              vacancyId={vacancy.id}
              done={() => {
                setEditing(undefined);
                costs.refresh();
              }}
              close={() => setEditing(undefined)}
            />
          )}
          {!costs.data?.items.length && costs.data && (
            <p>По вакансии пока нет расходов.</p>
          )}
          {!!costs.data?.items.length && (
            <div className="table-scroll">
              <table className="workspace-table">
                <thead>
                  <tr>
                    <th scope="col">Дата и статья</th>
                    <th scope="col">Расход</th>
                    <th scope="col">Источник</th>
                    <th scope="col">Учёт в рублях</th>
                    {!vacancy.archived_at && <th scope="col">Действие</th>}
                  </tr>
                </thead>
                <tbody>
                  {costs.data.items.map((item) => (
                    <tr key={item.id}>
                      <th scope="row">
                        {item.category}
                        <small>{item.incurred_on}</small>
                      </th>
                      <td>
                        {(
                          item.amount_minor /
                          10 ** currencyDigits(item.currency)
                        ).toLocaleString("ru-RU")}{" "}
                        {item.currency}
                      </td>
                      <td>
                        {item.source}
                        <small>{item.source_ref}</small>
                      </td>
                      <td>
                        {item.amount_rub_kopecks == null
                          ? "Курс на дату записи отсутствует"
                          : rubles(item.amount_rub_kopecks / 100)}
                        {item.fx_rate && (
                          <small>
                            Курс {item.fx_rate} · {item.fx_date}
                          </small>
                        )}
                      </td>
                      {!vacancy.archived_at && (
                        <td>
                          <button
                            className="quiet-button"
                            onClick={() => setEditing(item)}
                          >
                            Исправить
                          </button>
                        </td>
                      )}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
          {(cursor || costs.data?.next_cursor) && (
            <div className="editor-actions">
              {cursor && (
                <button
                  className="quiet-button"
                  onClick={() => setCursor(undefined)}
                >
                  К первым
                </button>
              )}
              {costs.data?.next_cursor && (
                <button
                  className="quiet-button"
                  onClick={() =>
                    setCursor(costs.data?.next_cursor ?? undefined)
                  }
                >
                  Далее
                </button>
              )}
            </div>
          )}
          {coverage.data && (
            <form
              className="editor inset-editor"
              key={coverage.data.revision}
              onSubmit={(event) => {
                event.preventDefault();
                const form = new FormData(event.currentTarget);
                void write.write<S["CostCoverage"]>(
                  "POST",
                  `${base}/cost-coverage`,
                  {
                    expected_revision: coverage.data?.revision ?? 0,
                    covered_through: formValue(form, "through") || null,
                    author: formValue(form, "author"),
                  },
                  coverage.refresh,
                );
              }}
            >
              <h4>Полнота расходов</h4>
              <p>
                {coverage.data.covered_through
                  ? `Подтверждено включительно по ${coverage.data.covered_through}`
                  : "Полнота записей ещё не подтверждена."}
              </p>
              <div className="form-grid">
                <label>
                  Дата полноты
                  <input
                    name="through"
                    type="date"
                    max={today()}
                    defaultValue={coverage.data.covered_through ?? ""}
                  />
                </label>
                <label>
                  Подтвердил
                  <input
                    name="author"
                    defaultValue={coverage.data.author ?? ""}
                    required
                    maxLength={200}
                  />
                </label>
              </div>
              <p>Пустая дата снимает подтверждение полноты.</p>
              <button className="quiet-button" disabled={write.busy}>
                Сохранить подтверждение
              </button>
            </form>
          )}
          <form
            className="editor-actions"
            onSubmit={(event) => {
              event.preventDefault();
              const form = new FormData(event.currentTarget);
              void write.write<{ currencies: number }>(
                "POST",
                "/v1/fx/snapshots",
                { snapshot_on: formValue(form, "rateDate") },
                (result) => setRates(`Сохранено курсов: ${result.currencies}.`),
              );
            }}
          >
            <label>
              Дата курсов
              <input
                type="date"
                name="rateDate"
                defaultValue={today()}
                max={today()}
                required
              />
            </label>
            <button className="quiet-button" disabled={write.busy}>
              Загрузить курсы Банка России
            </button>
            {rates && <span role="status">{rates}</span>}
          </form>
        </div>
      )}
    </details>
  );
}

export function PostHire({ application }: { application: S["Application"] }) {
  const [open, setOpen] = useState(false);
  const [editing, setEditing] = useState(false);
  const path = `/v1/applications/${application.id}/outcomes` as const;
  const resource = useResource<S["Outcome"][]>(open ? path : undefined);
  const write = useLocalWrite();
  const latest = resource.data?.[0];
  return (
    <details
      className="inset-editor match-panel"
      onToggle={(event) => setOpen(event.currentTarget.open)}
    >
      <summary>Результаты после выхода</summary>
      {open && (
        <div className="editor">
          {(resource.error || write.error) && (
            <p role="alert" className="problem">
              {resource.error || write.error}
            </p>
          )}
          {resource.data?.length === 0 && <p>Наблюдений пока нет.</p>}
          {latest && (
            <dl className="record-facts">
              <div>
                <dt>Выход</dt>
                <dd>{latest.started_on}</dd>
              </div>
              <div>
                <dt>Наблюдаемое качество</dt>
                <dd>{numericPercent(latest.observed.quality)}</dd>
              </div>
              <div>
                <dt>Результативность</dt>
                <dd>{numericPercent(latest.observed.performance)}</dd>
              </div>
              <div>
                <dt>Испытательный срок</dt>
                <dd>
                  {latest.observed.adaptation == null
                    ? "—"
                    : latest.observed.adaptation
                      ? "Пройден"
                      : "Не пройден"}
                </dd>
              </div>
              <div>
                <dt>Удержание на 365-й день</dt>
                <dd>
                  {latest.observed.retention_12m == null
                    ? "Окно наблюдения открыто"
                    : latest.observed.retention_12m
                      ? "Работает"
                      : "Выбыл"}
                </dd>
              </div>
              <div>
                <dt>Скорость достижения KPI</dt>
                <dd>{numericPercent(latest.observed.ramp_up_speed)}</dd>
              </div>
            </dl>
          )}
          {!application.archived_at && !editing && (
            <button className="quiet-button" onClick={() => setEditing(true)}>
              Записать наблюдение
            </button>
          )}
          {editing && (
            <form
              className="inset-editor editor"
              onSubmit={(event) => {
                event.preventDefault();
                const values = new FormData(event.currentTarget);
                const day = (name: string) => formValue(values, name) || null;
                const probation = formValue(values, "probation");
                const points = formValue(values, "performance");
                const body: S["OutcomeInput"] = {
                  expected_version: latest?.revision ?? 0,
                  probation_passed:
                    probation === "" ? null : probation === "yes",
                  performance_basis_points:
                    points === "" ? null : Math.round(Number(points) * 100),
                  window_start: day("window_start"),
                  window_end: day("window_end"),
                  productive_on: day("productive"),
                  left_on: day("left"),
                  observed_through: day("through"),
                  source: formValue(values, "source"),
                  author: formValue(values, "author"),
                  occurred_at: new Date(
                    formValue(values, "observed_at"),
                  ).toISOString(),
                };
                void write.write<S["Outcome"]>("POST", path, body, () => {
                  setEditing(false);
                  resource.refresh();
                });
              }}
            >
              <div className="form-grid">
                <label>
                  Испытательный срок
                  <select
                    name="probation"
                    defaultValue={
                      latest?.probation_passed == null
                        ? ""
                        : latest.probation_passed
                          ? "yes"
                          : "no"
                    }
                  >
                    <option value="">Результат ещё неизвестен</option>
                    <option value="yes">Пройден</option>
                    <option value="no">Не пройден</option>
                  </select>
                </label>
                <label>
                  Нормированная результативность, %
                  <input
                    type="number"
                    name="performance"
                    min={0}
                    max={100}
                    step="0.01"
                    defaultValue={
                      latest?.performance_basis_points == null
                        ? undefined
                        : latest.performance_basis_points / 100
                    }
                  />
                </label>
                <label>
                  90-й день
                  <input
                    name="window_start"
                    type="date"
                    defaultValue={latest?.window_start ?? ""}
                  />
                </label>
                <label>
                  180-й день
                  <input
                    name="window_end"
                    type="date"
                    defaultValue={latest?.window_end ?? ""}
                  />
                </label>
                <label>
                  Впервые достигнут KPI
                  <input
                    name="productive"
                    type="date"
                    max={today()}
                    defaultValue={latest?.productive_on ?? ""}
                  />
                </label>
                <label>
                  Первый день после ухода
                  <input
                    name="left"
                    type="date"
                    max={today()}
                    defaultValue={latest?.left_on ?? ""}
                  />
                </label>
                <label>
                  Работа подтверждена по
                  <input
                    name="through"
                    type="date"
                    max={today()}
                    defaultValue={latest?.observed_through ?? ""}
                  />
                </label>
                <label>
                  Дата отчёта
                  <input
                    type="datetime-local"
                    name="observed_at"
                    step="1"
                    defaultValue={localTimeInput()}
                    required
                  />
                </label>
                <label>
                  Источник
                  <input
                    name="source"
                    defaultValue={latest?.source}
                    required
                    maxLength={200}
                  />
                </label>
                <label>
                  Подтвердил
                  <input
                    name="author"
                    defaultValue={latest?.author}
                    required
                    maxLength={200}
                  />
                </label>
              </div>
              <p>
                Для результативности укажите нормированное измерение за полное
                окно с 90-го по 180-й день.
              </p>
              <div className="editor-actions">
                <button className="primary-button" disabled={write.busy}>
                  Сохранить наблюдение
                </button>
                <button
                  type="button"
                  className="quiet-button"
                  onClick={() => setEditing(false)}
                >
                  Отмена
                </button>
              </div>
            </form>
          )}
          {!!resource.data?.length && (
            <details>
              <summary>История наблюдений</summary>
              <ul className="record-list">
                {resource.data.map((row) => (
                  <li key={row.id}>
                    <strong>
                      {dateTime(row.available_at)} · версия {row.revision}
                    </strong>
                    <small>
                      {row.author} · {row.source} · качество{" "}
                      {numericPercent(row.observed.quality)}
                    </small>
                  </li>
                ))}
              </ul>
            </details>
          )}
        </div>
      )}
    </details>
  );
}
