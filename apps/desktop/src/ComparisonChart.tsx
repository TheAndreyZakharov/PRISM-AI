import { BarChart, type BarSeriesOption } from "echarts/charts";
import {
  GridComponent,
  LegendComponent,
  LegendScrollComponent,
  TooltipComponent,
} from "echarts/components";
import { type ComposeOption, use } from "echarts/core";
import * as echarts from "echarts/core";
import { SVGRenderer } from "echarts/renderers";
import ReactEChartsCore from "echarts-for-react/esm/core";
import { Component, type ReactNode } from "react";

use([
  BarChart,
  GridComponent,
  LegendComponent,
  LegendScrollComponent,
  TooltipComponent,
  SVGRenderer,
]);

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
  max,
  onRow,
}: {
  title: string;
  rows: ComparisonRow[];
  series: Series[];
  unit?: string;
  note?: string;
  stacked?: boolean;
  max?: number;
  onRow?: (id: string) => void;
}) {
  const format = (value: number) =>
    `${number.format(value)}${unit ? ` ${unit}` : ""}`;
  const labels = new Map(rows.map((row) => [row.id, row.label]));
  const multiple = series.length > 1;
  const option: ComposeOption<BarSeriesOption> = {
    animation: false,
    color: series.map(
      (item, index) => item.color ?? colors[index % colors.length],
    ),
    grid: { top: multiple ? 51 : 12, bottom: 44, left: "30%", right: "10%" },
    legend: multiple
      ? { type: "scroll", top: 4, left: 3, textStyle: { color: "#34463e" } }
      : undefined,
    xAxis: {
      type: "value",
      min: 0,
      max,
      name: unit,
      nameLocation: "middle",
      nameGap: 26,
      axisLabel: {
        color: "#51645a",
        formatter: (value: number) => number.format(value),
      },
      splitLine: { lineStyle: { color: "#dce6de" } },
    },
    yAxis: {
      type: "category",
      inverse: true,
      data: rows.map((row) => row.id),
      axisLine: { show: false },
      axisTick: { show: false },
      axisLabel: {
        color: "#34463e",
        overflow: "truncate",
        width: 115,
        formatter: (id: string) => labels.get(id) ?? "",
        interval: 0,
      },
    },
    tooltip: {
      trigger: "axis",
      renderMode: "richText",
      confine: true,
      formatter: (params: { dataIndex: number } | { dataIndex: number }[]) => {
        const first = Array.isArray(params) ? params[0] : params;
        const row = first && rows[first.dataIndex];
        if (!row) return "";
        return [
          row.label,
          ...row.values.map(
            (value, index) =>
              `${series[index]?.label} · ${value == null ? "—" : format(value)}`,
          ),
          row.note,
        ]
          .filter(Boolean)
          .join("\n");
      },
    },
    series: series.map((item, index) => ({
      name: item.label,
      type: "bar",
      stack: stacked ? "total" : undefined,
      barMaxWidth: 22,
      cursor: onRow ? "pointer" : "default",
      data: rows.map((row) => row.values[index]),
    })),
  };

  return (
    <section className="comparison-chart editor" aria-label={title}>
      <h4>{title}</h4>
      {note && <p className="comparison-note">{note}</p>}
      {rows.some((row) => row.values.some((value) => value != null)) ? (
        <>
          <ChartBoundary>
            <div aria-hidden="true">
              <ReactEChartsCore
                echarts={echarts}
                option={option}
                opts={{ renderer: "svg" }}
                notMerge
                style={{
                  height: Math.max(
                    148,
                    rows.length *
                      (stacked ? 34 : Math.max(36, series.length * 14)) +
                      (multiple ? 95 : 59),
                  ),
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
          <details>
            <summary>Точные значения</summary>
            <div className="table-scroll">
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
        </>
      ) : (
        <p className="empty-state">В этом сравнении пока нет значений.</p>
      )}
    </section>
  );
}
