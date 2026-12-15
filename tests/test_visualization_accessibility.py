from pathlib import Path


def test_comparison_chart_keeps_keyboard_accessible_values_and_drilldown():
    source = (
        Path(__file__).resolve().parents[1] / "apps/desktop/src/ComparisonChart.tsx"
    ).read_text(encoding="utf-8")

    assert 'role="region"' in source
    assert "aria-label={`Таблица · ${title}`}" in source
    assert "tabIndex={0}" in source
    assert '<table className="workspace-table">' in source
    assert '<button\n                          type="button"' in source
    assert "onClick={() => onRow(row.id)}" in source
