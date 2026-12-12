import { useState } from "react";
import { useResource } from "./workspace";

type Entry = { id: string; title?: string; display_name?: string };
type Page = { items: Entry[]; next_cursor: string | null };

export default function EntityPicker({
  kind,
  label,
  value,
  onChange,
  required,
  openOnly,
}: {
  kind: "vacancies" | "candidates";
  label: string;
  value: string;
  onChange: (value: string) => void;
  required?: boolean;
  openOnly?: boolean;
}) {
  const [search, setSearch] = useState("");
  const [cursor, setCursor] = useState<string>();
  const { data, error } = useResource<Page>(`/v1/${kind}`, {
    q: search.trim() || undefined,
    cursor,
    limit: 20,
    status: kind === "vacancies" && openOnly ? "open" : undefined,
  });
  const selected = useResource<Entry>(
    value && !data?.items.some((item) => item.id === value)
      ? `/v1/${kind}/${value}`
      : undefined,
  );
  return (
    <div className="picker-fields">
      <label>
        Поиск · {label}
        <input
          value={search}
          onChange={(event) => {
            setSearch(event.target.value);
            setCursor(undefined);
          }}
          maxLength={200}
        />
      </label>
      <label>
        {label}
        <select
          value={value}
          required={required}
          onChange={(event) => onChange(event.target.value)}
        >
          <option value="">{required ? "Выбрать" : "Без связи"}</option>
          {value && !data?.items.some((item) => item.id === value) && (
            <option value={value}>
              {selected.data?.title ??
                selected.data?.display_name ??
                "Выбранная запись"}
            </option>
          )}
          {data?.items.map((item) => (
            <option key={item.id} value={item.id}>
              {item.title ?? item.display_name}
            </option>
          ))}
        </select>
      </label>
      {(cursor || data?.next_cursor) && (
        <div className="job-pagination">
          {cursor && (
            <button
              className="quiet-button"
              type="button"
              onClick={() => setCursor(undefined)}
            >
              К первым
            </button>
          )}
          {data?.next_cursor && (
            <button
              className="quiet-button"
              type="button"
              onClick={() => setCursor(data.next_cursor ?? undefined)}
            >
              Ещё
            </button>
          )}
        </div>
      )}
      {error && (
        <p role="alert" className="problem">
          {error}
        </p>
      )}
      {data?.items.length === 0 && <p>Подходящих записей нет.</p>}
    </div>
  );
}
