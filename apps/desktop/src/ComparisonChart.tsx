import {
  BarChart,
  LineChart,
  type BarSeriesOption,
  type LineSeriesOption,
} from "echarts/charts";
import { GridComponent, TooltipComponent } from "echarts/components";
import { type ComposeOption, use } from "echarts/core";
import * as echarts from "echarts/core";
import { SVGRenderer } from "echarts/renderers";
import ReactEChartsCore from "echarts-for-react/esm/core";
import { Component, type ReactNode, useState } from "react";

use([BarChart, LineChart, GridComponent, TooltipComponent, SVGRenderer]);

class ChartBoundary extends Component<
  { children: ReactNode },
  { failed: boolean }
> {
  state = { failed: false };

  static getDerivedStateFromError() {
    return { failed: true };
  }

  render() {
    return this.state.failed ? (
      <p role="status" className="comparison-note">
        Отрисовка графика недоступна. Значения сохранены в таблице ниже.
      </p>
    ) : (
      this.props.children
    );
  }
}

type Series = { label: string; color?: string };
export type ComparisonRow = {
  id: string;
  label: string;
  values: (number | null)[];
  note?: string;
};

const colors = ["#28715a", "#aa5b31", "#506ca0", "#7b638f", "#68766f"];
const number = new Intl.NumberFormat("ru-RU", { maximumFractionDigits: 1 });

export default function ComparisonChart({
  title,
  rows,
  series,
  unit,
  note,
  stacked = false,
  trend = false,
  max,
  onRow,
}: {
  title: string;
  rows: ComparisonRow[];
  series: Series[];
  unit?: string;
  note?: string;
  stacked?: boolean;
  trend?: boolean;
  max?: number;
  onRow?: (id: string) => void;
}) {
  const [hidden, setHidden] = useState<string[]>([]);
  const scale =
    Number.parseFloat(getComputedStyle(document.documentElement).fontSize) / 16;
  const format = (value: number) =>
    `${number.format(value)}${unit ? ` ${unit}` : ""}`;
  const labels = new Map(rows.map((row) => [row.id, row.label]));
  const multiple = series.length > 1;
  const entries = series.map((item, index) => ({
    label: item.label,
    color: item.color ?? colors[index % colors.length],
    index,
  }));
  const selected = entries.filter((item) => !hidden.includes(item.label));
  const visible = selected.length ? selected : entries;
  const numberAxis = {
    type: "value" as const,
    min: 0,
    max,
    name: unit,
    nameLocation: "middle" as const,
    nameGap: 26 * scale,
    nameTextStyle: { fontSize: 12 * scale },
    axisLabel: {
      color: "#51645a",
      fontSize: 12 * scale,
      formatter: (value: number) => number.format(value),
    },
    splitLine: { lineStyle: { color: "#dce6de" } },
  };
  const categories = {
    type: "category" as const,
    inverse: !trend,
    data: rows.map((row) => row.id),
    axisLine: { show: false },
    axisTick: { show: false },
    axisLabel: {
      color: "#34463e",
      overflow: "truncate" as const,
      width: (trend ? 80 : 115) * scale,
      fontSize: 12 * scale,
      formatter: (id: string) => labels.get(id) ?? "",
      interval: trend ? ("auto" as const) : 0,
      hideOverlap: trend,
    },
  };
  const option: ComposeOption<BarSeriesOption | LineSeriesOption> = {
    animation: false,
    color: visible.map((item) => item.color),
    grid: {
      top: 12,
      bottom: 44 * scale,
      left: trend ? 64 * scale : "30%",
      right: trend ? 18 : "10%",
    },
    xAxis: trend ? categories : numberAxis,
    yAxis: trend ? numberAxis : categories,
    tooltip: {
      trigger: "axis",
      renderMode: "richText",
      confine: true,
      textStyle: { fontSize: 14 * scale },
      formatter: (params: { dataIndex: number } | { dataIndex: number }[]) => {
        const first = Array.isArray(params) ? params[0] : params;
        const row = first && rows[first.dataIndex];
        if (!row) return "";
        return [
          row.label,
          ...visible.map(({ index, label }) => {
            const value = row.values[index];
            return `${label} · ${value == null ? "—" : format(value)}`;
          }),
          row.note,
        ]
          .filter(Boolean)
          .join("\n");
      },
    },
    series: visible.map((item) => {
      const data = rows.map((row) => row.values[item.index]);
      if (trend)
        return {
          name: item.label,
          data,
          type: "line",
          connectNulls: false,
          showSymbol: rows.length < 32,
          symbol: "circle",
          symbolSize: 7,
        };
      return {
        name: item.label,
        data,
        type: "bar",
        stack: stacked ? "total" : undefined,
        barMaxWidth: 22,
        cursor: onRow ? "pointer" : "default",
      };
    }),
  };

  return (
    <section className="comparison-chart editor" aria-label={title}>
      <h4>{title}</h4>
      {note && <p className="comparison-note">{note}</p>}
      {rows.some((row) => row.values.some((value) => value != null)) ? (
        <>
          {multiple && (
            <div
              className="chart-legend"
              role="group"
              aria-label="Ряды графика"
            >
              {entries.map((item) => {
                const shown = visible.includes(item);
                return (
                  <button
                    key={item.label}
                    type="button"
                    className="quiet-button"
                    aria-pressed={shown}
                    disabled={shown && visible.length === 1}
                    onClick={() => {
                      if (shown) {
                        setHidden(
                          selected.length
                            ? [...hidden, item.label]
                            : [item.label],
                        );
                      } else {
                        setHidden(
                          hidden.filter((label) => label !== item.label),
                        );
                      }
                    }}
                  >
                    <span
                      style={{ backgroundColor: item.color }}
                      aria-hidden="true"
                    />
                    {item.label}
                  </button>
                );
              })}
            </div>
          )}
          <ChartBoundary>
            <div aria-hidden="true">
              <ReactEChartsCore
                echarts={echarts}
                option={option}
                opts={{ renderer: "svg" }}
                notMerge
                style={{
                  width: "100%",
                  height:
                    scale *
                    (trend
                      ? 248
                      : Math.max(
                          148,
                          rows.length *
                            (stacked ? 34 : Math.max(36, series.length * 14)) +
                            59,
                        )),
                }}
                onEvents={
                  onRow
                    ? {
                        click: ({ dataIndex }: { dataIndex: number }) => {
                          if (rows[dataIndex]) onRow(rows[dataIndex].id);
                        },
                      }
                    : undefined
                }
              />
            </div>
          </ChartBoundary>
        </>
      ) : (
        <p className="empty-state">В этом сравнении пока нет значений.</p>
      )}
      {rows.length > 0 && (
        <details>
          <summary>Точные значения</summary>
          <div
            className="table-scroll"
            role="region"
            aria-label={`Таблица · ${title}`}
            tabIndex={0}
          >
            <table className="workspace-table">
              <thead>
                <tr>
                  <th scope="col">Запись</th>
                  {series.map(({ label }) => (
                    <th scope="col" key={label}>
                      {label}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {rows.map((row) => (
                  <tr key={row.id}>
                    <th scope="row">
                      {onRow ? (
                        <button
                          type="button"
                          className="quiet-button"
                          onClick={() => onRow(row.id)}
                        >
                          {row.label}
                        </button>
                      ) : (
                        row.label
                      )}
                      {row.note && <small>{row.note}</small>}
                    </th>
                    {series.map(({ label }, index) => (
                      <td key={label}>
                        {row.values[index] == null
                          ? "—"
                          : format(row.values[index])}
                      </td>
                    ))}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </details>
      )}
    </section>
  );
}
