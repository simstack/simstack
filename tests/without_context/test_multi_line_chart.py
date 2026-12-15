from types import SimpleNamespace

import pytest

from simstack.models import ArtifactModel
from simstack.models.charts_artifact import (
    ChartArtifactModel,
    make_multi_line_chart,
)
from simstack.util.safe_code_executor import safe_code_executor


def _artifacts():
    return [
        ArtifactModel(
            name="Series A / unsafe",
            data={"plot_data": [{"x": 2, "y": 20}, {"x": 1, "y": 10}]},
        ),
        ArtifactModel(
            name="Series B",
            data={"plot_data": [{"x": 1, "y": 15}, {"x": 3, "y": 30}]},
        ),
    ]


def test_make_multi_line_chart_is_installed_core_function_with_safe_series_keys():
    chart = make_multi_line_chart(_artifacts(), x_key="x", y_key="y")

    assert make_multi_line_chart.__module__ == "simstack.models.charts_artifact"
    assert [series.yKey for series in chart.series] == [
        "Series_A___unsafe__0",
        "Series_B__1",
    ]
    assert chart.data == [
        {"x": 1.0, "Series_A___unsafe__0": 10.0, "Series_B__1": 15.0},
        {"x": 2.0, "Series_A___unsafe__0": 20.0},
        {"x": 3.0, "Series_B__1": 30.0},
    ]


def test_make_multi_line_chart_matches_legacy_empty_behavior():
    chart = make_multi_line_chart([], x_key="x", y_key="y", chart_title="Empty")

    assert chart.data == []
    assert chart.series == []
    assert chart.title.text == "Empty"
    assert chart.axes[0].min is None
    assert chart.axes[0].max is None


def test_make_multi_line_chart_preserves_original_series_samples_in_mongodb_document():
    artifacts = _artifacts()
    artifacts[0].data["plot_data"][1]["x"] = 0

    chart = make_multi_line_chart(artifacts, x_key="x", y_key="y")
    restored = ChartArtifactModel.model_validate_doc(chart.model_dump_doc())
    expected_series_data = [
        [
            {"x": 0.0, "Series_A___unsafe__0": 10.0},
            {"x": 2.0, "Series_A___unsafe__0": 20.0},
        ],
        [
            {"x": 1.0, "Series_B__1": 15.0},
            {"x": 3.0, "Series_B__1": 30.0},
        ],
    ]

    assert [series.data for series in chart.series] == expected_series_data
    assert [series.data for series in restored.series] == expected_series_data


def test_make_multi_line_chart_preserves_line_and_marker_palette_in_mongodb_document():
    chart = make_multi_line_chart(_artifacts(), x_key="x", y_key="y")
    restored = ChartArtifactModel.model_validate_doc(chart.model_dump_doc())
    expected_colors = ["#FF6B6B", "#4ECDC4"]

    assert [series.stroke for series in chart.series] == expected_colors
    assert [series.marker["fill"] for series in chart.series] == expected_colors
    assert [series.stroke for series in restored.series] == expected_colors
    assert [series.marker["fill"] for series in restored.series] == expected_colors


def test_safe_code_executor_exposes_packaged_chart_function():
    code = """
def build_chart(arg):
    return make_multi_line_chart(arg.child_artifacts, x_key="x", y_key="y")
"""
    artifact_arguments = SimpleNamespace(child_artifacts=_artifacts())

    result = safe_code_executor(code, artifact_arguments)

    assert result["success"] is True
    assert isinstance(result["result"], ChartArtifactModel)
    assert result["result"].series[0].yKey == "Series_A___unsafe__0"


def test_make_multi_line_chart_requires_axis_keys():
    with pytest.raises(ValueError, match="x_key and y_key"):
        make_multi_line_chart(_artifacts())


def test_chart_edits_round_trip_separately_from_node_styles():
    series_id = "$energy.1"
    marker = {"enabled": False, "shape": "star", "size": 0, "fill": "#ff0000", "stroke": "#110000"}
    series = {"type": "line", "xKey": "x", "yKey": "energy", "id": series_id,
              "stroke": "#ff0000", "strokeWidth": 0, "lineDash": [3, 1, 2, 1],
              "marker": marker, "label": {"enabled": False, "fontSize": 10}}
    chart = ChartArtifactModel.model_validate_doc({"title": {"text": "Samples"}, "series": [series]})
    assert chart.visual_overrides is None
    chart.visual_overrides = {"legendEnabled": False, "seriesStyleOverridesById": {
        series_id: {"stroke": "#00ff00", "markerSize": 0}}}

    restored = ChartArtifactModel.model_validate_doc(chart.model_dump_doc())

    assert restored.visual_overrides == chart.visual_overrides
    assert restored.series[0].model_dump(include=set(series)) == series
