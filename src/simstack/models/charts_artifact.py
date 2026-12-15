from typing import List, Union, Literal, Optional, Dict, Any, ClassVar

from simstack.models.document import EmbeddedModel, Field, Model, ObjectId

from simstack.models.artifact_models import ArtifactModel
from simstack.models import simstack_model


# Chart Series Definitions
class AGChartSeriesBase(EmbeddedModel):
    """Base class for AG-Charts series configuration."""

    id: Optional[str] = None
    label: Optional[Dict[str, Any]] = None
    type: str = Field(..., description="Chart series type")
    xKey: str = Field(..., description="Key for x-axis data")
    yKey: str = Field(..., description="Key for y-axis data")
    visible: Optional[bool] = Field(
        default=True, description="Whether series is visible"
    )
    showInLegend: Optional[bool] = Field(default=True, description="Show in legend")
    legendItemName: Optional[str] = Field(default=None, description="Legend name shared by grouped series")
    title: Optional[str] = Field(default=None, description="Series title")
    # Chart data
    data: List[Dict[str, Any]] = Field(default_factory=list, description="Chart data")


class AGLineSeriesConfig(AGChartSeriesBase):
    """AG-Charts line series configuration."""

    type: Literal["line"] = "line"
    stroke: Optional[str] = Field(default=None, description="Line stroke color")
    strokeWidth: Optional[float] = Field(default=2, description="Line stroke width")
    strokeOpacity: Optional[float] = Field(default=1, description="Line stroke opacity")
    lineDash: Optional[List[float]] = Field(
        default=None, description="Line dash pattern"
    )
    marker: Optional[Dict[str, Any]] = Field(
        default=None, description="Marker configuration"
    )
    tooltip: Optional[Dict[str, Any]] = Field(
        default=None, description="Tooltip configuration"
    )


class AGBarSeriesConfig(AGChartSeriesBase):
    """AG-Charts bar series configuration."""

    type: Literal["bar"] = "bar"
    fill: Optional[str] = Field(default=None, description="Bar fill color")
    fillOpacity: Optional[float] = Field(default=1, description="Bar fill opacity")
    stroke: Optional[str] = Field(default=None, description="Bar stroke color")
    strokeWidth: Optional[float] = Field(default=0, description="Bar stroke width")
    cornerRadius: Optional[float] = Field(default=0, description="Bar corner radius")
    tooltip: Optional[Dict[str, Any]] = Field(
        default=None, description="Tooltip configuration"
    )


class AGRangeBarSeriesConfig(EmbeddedModel):
    """AG-Charts range-bar series configuration."""

    id: Optional[str] = None
    label: Optional[Dict[str, Any]] = None
    type: Literal["range-bar"] = "range-bar"
    xKey: str = Field(..., description="Key for x-axis data")
    yLowKey: str = Field(..., description="Key for low range value")
    yHighKey: str = Field(..., description="Key for high range value")
    xName: Optional[str] = Field(default=None, description="X axis display name")
    yName: Optional[str] = Field(default=None, description="Y axis display name")
    yLowName: Optional[str] = Field(default=None, description="Low value display name")
    yHighName: Optional[str] = Field(default=None, description="High value display name")
    direction: Optional[Literal["horizontal", "vertical"]] = Field(
        default=None, description="Bar rendering direction"
    )
    visible: Optional[bool] = Field(
        default=True, description="Whether series is visible"
    )
    showInLegend: Optional[bool] = Field(default=True, description="Show in legend")
    title: Optional[str] = Field(default=None, description="Series title")
    data: List[Dict[str, Any]] = Field(default_factory=list, description="Chart data")
    fill: Optional[str] = Field(default=None, description="Bar fill color")
    fillOpacity: Optional[float] = Field(default=1, description="Bar fill opacity")
    stroke: Optional[str] = Field(default=None, description="Bar stroke color")
    strokeWidth: Optional[float] = Field(default=0, description="Bar stroke width")
    cornerRadius: Optional[float] = Field(default=0, description="Bar corner radius")
    tooltip: Optional[Dict[str, Any]] = Field(
        default=None, description="Tooltip configuration"
    )


class AGColumnSeriesConfig(AGChartSeriesBase):
    """AG-Charts column series configuration."""

    type: Literal["column"] = "column"
    fill: Optional[str] = Field(default=None, description="Column fill color")
    fillOpacity: Optional[float] = Field(default=1, description="Column fill opacity")
    stroke: Optional[str] = Field(default=None, description="Column stroke color")
    strokeWidth: Optional[float] = Field(default=0, description="Column stroke width")
    cornerRadius: Optional[float] = Field(default=0, description="Column corner radius")
    tooltip: Optional[Dict[str, Any]] = Field(
        default=None, description="Tooltip configuration"
    )


class AGAreaSeriesConfig(AGChartSeriesBase):
    """AG-Charts area series configuration."""

    type: Literal["area"] = "area"
    lineDash: Optional[List[float]] = None
    fill: Optional[str] = Field(default=None, description="Area fill color")
    fillOpacity: Optional[float] = Field(default=0.8, description="Area fill opacity")
    stroke: Optional[str] = Field(default=None, description="Area stroke color")
    strokeWidth: Optional[float] = Field(default=2, description="Area stroke width")
    marker: Optional[Dict[str, Any]] = Field(
        default=None, description="Marker configuration"
    )
    tooltip: Optional[Dict[str, Any]] = Field(
        default=None, description="Tooltip configuration"
    )


class AGScatterSeriesConfig(AGChartSeriesBase):
    """AG-Charts scatter series configuration."""

    type: Literal["scatter"] = "scatter"
    strokeWidth: Optional[float] = None
    fill: Optional[str] = Field(default=None, description="Marker fill color")
    stroke: Optional[str] = Field(default=None, description="Marker stroke color")
    marker: Optional[Dict[str, Any]] = Field(
        default=None, description="Marker configuration"
    )
    tooltip: Optional[Dict[str, Any]] = Field(
        default=None, description="Tooltip configuration"
    )


class AGHeatmapSeriesConfig(AGChartSeriesBase):
    """AG-Charts heatmap series configuration."""

    type: Literal["heatmap"] = "heatmap"
    colorKey: str = Field(..., description="Key for heatmap color values")
    xName: Optional[str] = Field(default=None, description="X axis display name")
    yName: Optional[str] = Field(default=None, description="Y axis display name")
    colorName: Optional[str] = Field(default=None, description="Color value display name")
    colorRange: Optional[List[str]] = Field(
        default=None, description="Color interpolation range"
    )
    colorDomain: Optional[List[float]] = Field(
        default=None, description="Color domain [min, max]"
    )
    stroke: Optional[str] = Field(default=None, description="Cell border color")
    strokeWidth: Optional[float] = Field(default=None, description="Cell border width")
    tooltip: Optional[Dict[str, Any]] = Field(
        default=None, description="Tooltip configuration"
    )


class AGPieSeriesConfig(EmbeddedModel):
    """AG-Charts pie series configuration."""

    type: Literal["pie"] = "pie"
    angleKey: str = Field(..., description="Key for pie slice angles")
    radiusKey: Optional[str] = Field(
        default=None, description="Key for pie slice radius"
    )
    labelKey: Optional[str] = Field(
        default=None, description="Key for pie slice labels"
    )
    legendItemKey: Optional[str] = Field(
        default=None, description="Key for legend item labels"
    )
    calloutLabelKey: Optional[str] = Field(
        default=None, description="Key for callout labels"
    )
    sectorLabelKey: Optional[str] = Field(
        default=None, description="Key for sector labels"
    )
    visible: Optional[bool] = Field(
        default=True, description="Whether series is visible"
    )
    showInLegend: Optional[bool] = Field(default=True, description="Show in legend")
    title: Optional[str] = Field(default=None, description="Series title")
    fills: Optional[List[str]] = Field(default=None, description="Slice fill colors")
    strokes: Optional[List[str]] = Field(default=None, description="Slice stroke colors")
    tooltip: Optional[Dict[str, Any]] = Field(
        default=None, description="Tooltip configuration"
    )
    data: List[Dict[str, Any]] = Field(default_factory=list, description="Chart data")


class AGDonutSeriesConfig(EmbeddedModel):
    """AG-Charts donut series configuration."""

    type: Literal["donut"] = "donut"
    angleKey: str = Field(..., description="Key for donut slice angles")
    radiusKey: Optional[str] = Field(
        default=None, description="Key for donut slice radius"
    )
    labelKey: Optional[str] = Field(
        default=None, description="Key for donut slice labels"
    )
    legendItemKey: Optional[str] = Field(
        default=None, description="Key for legend item labels"
    )
    calloutLabelKey: Optional[str] = Field(
        default=None, description="Key for callout labels"
    )
    sectorLabelKey: Optional[str] = Field(
        default=None, description="Key for sector labels"
    )
    innerRadiusRatio: Optional[float] = Field(
        default=0.6, description="Inner radius ratio"
    )
    visible: Optional[bool] = Field(
        default=True, description="Whether series is visible"
    )
    showInLegend: Optional[bool] = Field(default=True, description="Show in legend")
    title: Optional[str] = Field(default=None, description="Series title")
    fills: Optional[List[str]] = Field(default=None, description="Slice fill colors")
    strokes: Optional[List[str]] = Field(default=None, description="Slice stroke colors")
    tooltip: Optional[Dict[str, Any]] = Field(
        default=None, description="Tooltip configuration"
    )
    data: List[Dict[str, Any]] = Field(default_factory=list, description="Chart data")


# Union type for all series configurations
AGChartSeries = Union[
    AGLineSeriesConfig,
    AGBarSeriesConfig,
    AGRangeBarSeriesConfig,
    AGColumnSeriesConfig,
    AGAreaSeriesConfig,
    AGScatterSeriesConfig,
    AGHeatmapSeriesConfig,
    AGPieSeriesConfig,
    AGDonutSeriesConfig,
]


# Axis Configurations
class AGChartAxisConfig(EmbeddedModel):
    """AG-Charts axis configuration."""

    type: Literal["category", "number", "time", "log"] = Field(
        ..., description="Axis type"
    )
    position: Literal["top", "right", "bottom", "left"] = Field(
        ..., description="Axis position"
    )
    title: Optional[str] = Field(default=None, description="Axis title")
    min: Optional[float] = Field(default=None, description="Minimum axis value")
    max: Optional[float] = Field(default=None, description="Maximum axis value")
    tick: Optional[Dict[str, Any]] = Field(
        default=None, description="Tick configuration"
    )
    label: Optional[Dict[str, Any]] = Field(
        default=None, description="Label configuration"
    )
    gridStyle: Optional[List[Dict[str, Any]]] = Field(
        default=None, description="Grid line style"
    )


# Legend Configuration
class AGChartLegendConfig(EmbeddedModel):
    """AG-Charts legend configuration."""

    enabled: bool = Field(default=True, description="Enable legend")
    position: Literal["top", "right", "bottom", "left"] = Field(
        default="right", description="Legend position"
    )
    spacing: float = Field(default=20, description="Legend spacing")
    item: Dict[str, Any] = Field(
        default_factory=dict, description="Legend item configuration"
    )


# Title Configuration
class AGChartTitleConfig(EmbeddedModel):
    """AG-Charts title configuration."""

    text: str = Field("Chart Title", description="Title text")
    # fontSize: Optional[int] = Field(default=16, description="Title font size")
    # fontWeight: Optional[str] = Field(default="bold", description="Title font weight")
    # color: Optional[str] = Field(default=None, description="Title color")


# Subtitle Configuration
class AGChartSubtitleConfig(EmbeddedModel):
    """AG-Charts subtitle configuration."""

    text: str = Field(..., description="Subtitle text")
    fontSize: Optional[int] = Field(default=12, description="Subtitle font size")
    color: Optional[str] = Field(default=None, description="Subtitle color")


# Frame Configuration
class AGChartFrameConfig(EmbeddedModel):
    """AG-Charts frame (border) configuration."""

    enabled: bool = Field(default=True, description="Enable chart frame/border")
    stroke: str = Field(default="black", description="Frame stroke color")
    strokeWidth: float = Field(default=1, description="Frame stroke width")
    cornerRadius: float = Field(default=0, description="Frame corner radius")
    opacity: float = Field(default=1, description="Frame opacity")


# Main Chart Model
@simstack_model
class ChartArtifactModel(Model):
    """AG-Charts configuration model."""

    __simstack_artifact_kind__: ClassVar[str] = "chart"

    parent_id: Optional[ObjectId] = None
    visual_overrides: Optional[Dict[str, Any]] = Field(
        default=None, description="Explicit chart and series edits, separate from the node's chart configuration."
    )

    # Chart data
    data: List[Dict[str, Any]] = Field(default_factory=list, description="Chart data")

    # Chart configuration
    title: AGChartTitleConfig = Field(..., description="Chart title configuration")
    # subtitle: AGChartSubtitleConfig = Field(..., description="Chart subtitle configuration")

    # Series configuration
    series: List[AGChartSeries] = Field(
        default_factory=list, description="Chart series configurations"
    )

    # Axes configuration
    axes: List[AGChartAxisConfig] = Field(
        default_factory=list, description="Chart axes configurations"
    )

    # # Legend configuration
    legend: AGChartLegendConfig = Field(
        default=AGChartLegendConfig(), description="Legend configuration"
    )
    #
    # Chart styling and behavior
    width: int = Field(default=800, description="Chart width in pixels")
    height: int = Field(default=400, description="Chart height in pixels")
    padding: Optional[Dict[str, int]] = Field(default=None, description="Chart padding")
    background: Optional[Dict[str, Any]] = Field(
        default=None, description="Background configuration"
    )
    frame: AGChartFrameConfig = Field(
        default=AGChartFrameConfig(enabled=False), description="Frame/border configuration"
    )

    # Animation
    animation: Optional[Dict[str, Any]] = Field(
        default=None, description="Animation configuration"
    )

    # Tooltip
    tooltip: Optional[Dict[str, Any]] = Field(
        default=None, description="Global tooltip configuration"
    )

    # Theme
    theme: Optional[str] = Field(default="ag-default", description="Chart theme")

    # Additional options
    options: Optional[Dict[str, Any]] = Field(
        default_factory=dict, description="Additional chart options"
    )

    def make_table_entries(
        self,
        max_recursion_level=1,
        drop_id=True,
        current_level=0,
        visited=None,
        field_prefix="",
    ):
        return {"title": self.title.text[:10]}

    def make_column_defs_instance(
        self,
        table_name=None,
        max_recursion_level=1,
        drop_id=True,
        current_level=0,
        visited=None,
        field_prefix="",
    ):
        return [{"field": "title", "headerName": "Chart"}]

    def make_table_entries_instance(
        self,
        max_recursion_level=1,
        drop_id=True,
        current_level=0,
        visited=None,
        field_prefix="",
    ):
        return self.make_table_entries(
            max_recursion_level=max_recursion_level,
            drop_id=drop_id,
            current_level=current_level,
            visited=visited,
            field_prefix=field_prefix,
        )

    @classmethod
    def ui_schema(cls) -> Dict[str, Any]:
        return {
            "ui:table": {
                "pagination": True,
                "paginationPageSize": 20,
                "domLayout": "autoHeight",
                "defaultColDef": {"flex": 1, "minWidth": 80, "resizable": True},
            }
        }

    @classmethod
    def ui_make_title(cls, ui_schema: Dict[str, Any], field: str, title: str) -> dict:
        if "ui:table" not in ui_schema:
            ui_schema = cls.ui_schema()
        return ui_schema


# Helper functions for creating specific chart types
def create_simple_line_chart(
    data: List[Dict[str, Any]],
    x_key: str,
    y_key: str,
    title: Optional[str] = None,
    parent_id: ObjectId = None,
) -> ChartArtifactModel:
    """Create a simple line chart."""
    chart_title = (
        AGChartTitleConfig(text=title) if title else AGChartTitleConfig(text="Chart")
    )
    # subtitle = AGChartSubtitleConfig(text="Subtitle")

    series = [
        AGLineSeriesConfig(
            type="line", xKey=x_key, yKey=y_key, title=y_key.title(), data=data
        )
    ]

    axes = [
        AGChartAxisConfig(type="number", position="bottom", title=x_key.title()),
        AGChartAxisConfig(type="number", position="left", title=y_key.title()),
    ]

    return ChartArtifactModel(
        parent_id=parent_id,
        data=data,
        title=chart_title,
        # subtitle=subtitle,
        series=series,
        axes=axes,
    )


def create_simple_bar_chart(
    data: List[Dict[str, Any]],
    x_key: str,
    y_key: str,
    title: Optional[str] = None,
    parent_id: Optional[ObjectId] = None,
) -> ChartArtifactModel:
    """Create a simple bar chart."""
    chart_title = (
        AGChartTitleConfig(text=title) if title else AGChartTitleConfig(text="Chart")
    )

    series = [
        AGColumnSeriesConfig(
            type="column", xKey=x_key, yKey=y_key, title=y_key.title(), data=data
        )
    ]

    axes = [
        AGChartAxisConfig(type="category", position="bottom", title=x_key.title()),
        AGChartAxisConfig(type="number", position="left", title=y_key.title()),
    ]

    return ChartArtifactModel(
        parent_id=parent_id, data=data, title=chart_title, series=series, axes=axes
    )


def create_simple_pie_chart(
    data: List[Dict[str, Any]],
    angle_key: str,
    label_key: str,
    title: Optional[str] = None,
    legend_item_key: Optional[str] = None,
    callout_label_key: Optional[str] = None,
    sector_label_key: Optional[str] = None,
    parent_id: Optional[ObjectId] = None,
) -> ChartArtifactModel:
    """Create a simple pie chart."""
    chart_title = (
        AGChartTitleConfig(text=title) if title else AGChartTitleConfig(text="Chart")
    )

    series = [
        AGPieSeriesConfig(
            type="pie",
            angleKey=angle_key,
            labelKey=label_key,
            legendItemKey=legend_item_key,
            calloutLabelKey=callout_label_key,
            sectorLabelKey=sector_label_key,
            title="Distribution",
            data=data,
        )
    ]

    return ChartArtifactModel(
        parent_id=parent_id, data=data, title=chart_title, series=series
    )


def create_simple_range_bar_chart(
    data: List[Dict[str, Any]],
    x_key: str,
    y_low_key: str,
    y_high_key: str,
    title: Optional[str] = None,
    parent_id: Optional[ObjectId] = None,
    direction: Optional[Literal["horizontal", "vertical"]] = None,
) -> ChartArtifactModel:
    """Create a simple range-bar chart."""
    chart_title = (
        AGChartTitleConfig(text=title) if title else AGChartTitleConfig(text="Chart")
    )

    series = [
        AGRangeBarSeriesConfig(
            type="range-bar",
            xKey=x_key,
            yLowKey=y_low_key,
            yHighKey=y_high_key,
            title=f"{y_low_key.title()} - {y_high_key.title()}",
            direction=direction,
            data=data,
        )
    ]

    axes = [
        AGChartAxisConfig(type="category", position="bottom", title=x_key.title()),
        AGChartAxisConfig(
            type="number",
            position="left",
            title=f"{y_low_key.title()} / {y_high_key.title()}",
        ),
    ]

    return ChartArtifactModel(
        parent_id=parent_id, data=data, title=chart_title, series=series, axes=axes
    )


def create_simple_area_chart(
    data: List[Dict[str, Any]],
    x_key: str,
    y_key: str,
    title: Optional[str] = None,
    parent_id: Optional[ObjectId] = None,
) -> ChartArtifactModel:
    """Create a simple area chart."""
    chart_title = (
        AGChartTitleConfig(text=title) if title else AGChartTitleConfig(text="Chart")
    )

    series = [
        AGAreaSeriesConfig(
            type="area", xKey=x_key, yKey=y_key, title=y_key.title(), data=data
        )
    ]

    axes = [
        AGChartAxisConfig(type="category", position="bottom", title=x_key.title()),
        AGChartAxisConfig(type="number", position="left", title=y_key.title()),
    ]

    return ChartArtifactModel(
        parent_id=parent_id, data=data, title=chart_title, series=series, axes=axes
    )


def create_simple_scatter_chart(
    data: List[Dict[str, Any]],
    x_key: str,
    y_key: str,
    title: Optional[str] = None,
    parent_id: Optional[ObjectId] = None,
) -> ChartArtifactModel:
    """Create a simple scatter chart."""
    chart_title = (
        AGChartTitleConfig(text=title) if title else AGChartTitleConfig(text="Chart")
    )

    series = [
        AGScatterSeriesConfig(
            type="scatter", xKey=x_key, yKey=y_key, title=y_key.title(), data=data
        )
    ]

    axes = [
        AGChartAxisConfig(type="number", position="bottom", title=x_key.title()),
        AGChartAxisConfig(type="number", position="left", title=y_key.title()),
    ]

    return ChartArtifactModel(
        parent_id=parent_id, data=data, title=chart_title, series=series, axes=axes
    )


def create_simple_heatmap_chart(
    data: List[Dict[str, Any]],
    x_key: str,
    y_key: str,
    color_key: str,
    title: Optional[str] = None,
    parent_id: Optional[ObjectId] = None,
    x_axis_type: Literal["category", "number", "time", "log"] = "category",
    y_axis_type: Literal["category", "number", "time", "log"] = "category",
) -> ChartArtifactModel:
    """Create a simple heatmap chart."""
    chart_title = (
        AGChartTitleConfig(text=title) if title else AGChartTitleConfig(text="Chart")
    )

    series = [
        AGHeatmapSeriesConfig(
            type="heatmap",
            xKey=x_key,
            yKey=y_key,
            colorKey=color_key,
            title=color_key.title(),
            data=data,
        )
    ]

    axes = [
        AGChartAxisConfig(type=x_axis_type, position="bottom", title=x_key.title()),
        AGChartAxisConfig(type=y_axis_type, position="left", title=y_key.title()),
    ]

    return ChartArtifactModel(
        parent_id=parent_id, data=data, title=chart_title, series=series, axes=axes
    )


def create_simple_donut_chart(
    data: List[Dict[str, Any]],
    angle_key: str,
    label_key: str,
    title: Optional[str] = None,
    legend_item_key: Optional[str] = None,
    callout_label_key: Optional[str] = None,
    sector_label_key: Optional[str] = None,
    inner_radius_ratio: float = 0.6,
    parent_id: Optional[ObjectId] = None,
) -> ChartArtifactModel:
    """Create a simple donut chart."""
    chart_title = (
        AGChartTitleConfig(text=title) if title else AGChartTitleConfig(text="Chart")
    )

    series = [
        AGDonutSeriesConfig(
            type="donut",
            angleKey=angle_key,
            labelKey=label_key,
            legendItemKey=legend_item_key,
            calloutLabelKey=callout_label_key,
            sectorLabelKey=sector_label_key,
            innerRadiusRatio=inner_radius_ratio,
            title="Distribution",
            data=data,
        )
    ]

    return ChartArtifactModel(
        parent_id=parent_id, data=data, title=chart_title, series=series
    )


def create_multi_series_line_chart(
        data: List[Dict[str, Any]],
        x_key: str,
        y_keys: List[str],
        title: Optional[str] = None,
        parent_id: Optional[ObjectId] = None,
) -> ChartArtifactModel:
    """Create a line chart with multiple y-axis series."""
    chart_title = AGChartTitleConfig(text=title) if title else AGChartTitleConfig(text="Chart")
    colors = [
        "#FF6B6B",  # red
        "#4ECDC4",  # teal
        "#45B7D1",  # light blue
        "#96CEB4",  # sage green
        "#FECA57",  # yellow
        "#A29BFE",  # light purple
        "#FF8C94",  # pink
        "#55EFC4",  # mint
        "#81ECEC",  # cyan
    ]

    series = []
    for i, y_key in enumerate(y_keys):
        series.append(
            AGLineSeriesConfig(
                type="line",
                xKey=x_key,
                yKey=y_key,
                title=y_key.title(),
                data=data,
                stroke=colors[i % len(colors)]
            )
        )

    axes = [
        AGChartAxisConfig(type="number", position="bottom", title=x_key.title()),
        AGChartAxisConfig(type="number", position="left", title="Values"),
    ]

    return ChartArtifactModel(
        parent_id=parent_id,
        data=data,
        title=chart_title,
        series=series,
        axes=axes,
    )


def make_multi_line_chart(
    artifact_list: List[ArtifactModel], **kwargs: Any
) -> ChartArtifactModel:
    """Create the project-independent legacy multi-series line chart artifact.

    Each series keeps its original samples; different x-grids need no interpolation.
    The merged shared table is retained for compatibility with existing consumers.
    """
    task_id = kwargs.get("task_id", None)
    chart_title_text = kwargs.get("chart_title", "Chart")
    x_axis_title = kwargs.get("x_axis_title", "X")
    y_axis_title = kwargs.get("y_axis_title", "Y")
    x_key = kwargs.get("x_key", None)
    y_key = kwargs.get("y_key", None)

    if x_key is None or y_key is None:
        raise ValueError("x_key and y_key must be provided.")

    if not artifact_list:
        return ChartArtifactModel(
            parent_id=task_id,
            data=[],
            title=AGChartTitleConfig(text=chart_title_text),
            series=[],
            axes=[
                AGChartAxisConfig(type="number", position="bottom", title=x_axis_title),
                AGChartAxisConfig(type="number", position="left", title=y_axis_title),
            ],
            legend=AGChartLegendConfig(enabled=True, position="right", spacing=15),
        )

    def _series_key(name: str, idx: int) -> str:
        safe = "".join(
            ch if (ch.isalnum() or ch in ("_", "-")) else "_"
            for ch in (name or "series")
        )
        return f"{safe}__{idx}"

    colors = ["#FF6B6B", "#4ECDC4", "#45B7D1", "#96CEB4", "#FECA57"]
    combined_rows: Dict[float, Dict[str, Any]] = {}
    series_configs: List[AGLineSeriesConfig] = []
    x_min = float("inf")
    x_max = float("-inf")
    y_min = float("inf")
    y_max = float("-inf")

    for idx, artifact in enumerate(artifact_list):
        plot_data = artifact.data.get("plot_data", [])
        if plot_data is None:
            continue

        this_y_key = _series_key(getattr(artifact, "name", "series"), idx)
        color = colors[idx % len(colors)]
        series_points: List[Dict[str, Any]] = []
        for point in plot_data:
            if x_key not in point or y_key not in point:
                continue
            x_val = float(point[x_key])
            y_val = float(point[y_key])
            x_min = min(x_min, x_val)
            x_max = max(x_max, x_val)
            y_min = min(y_min, y_val)
            y_max = max(y_max, y_val)
            series_points.append({x_key: x_val, this_y_key: y_val})
            combined_rows.setdefault(x_val, {x_key: x_val})[this_y_key] = y_val

        series_configs.append(
            AGLineSeriesConfig(
                type="line",
                xKey=x_key,
                yKey=this_y_key,
                title=getattr(artifact, "name", this_y_key),
                data=sorted(series_points, key=lambda point: point[x_key]),
                stroke=color,
                strokeWidth=2,
                strokeOpacity=1.0,
                marker={"enabled": True, "size": 3, "fill": color},
                tooltip={},
            )
        )

    return ChartArtifactModel(
        parent_id=task_id,
        data=[combined_rows[key] for key in sorted(combined_rows)],
        title=AGChartTitleConfig(text=chart_title_text),
        series=series_configs,
        axes=[
            AGChartAxisConfig(
                type="number",
                position="bottom",
                title=x_axis_title,
                min=(x_min if x_min != float("inf") else None),
                max=(x_max if x_max != float("-inf") else None),
            ),
            AGChartAxisConfig(
                type="number",
                position="left",
                title=y_axis_title,
                min=(y_min if y_min != float("inf") else None),
                max=(y_max if y_max != float("-inf") else None),
            ),
        ],
        legend=AGChartLegendConfig(enabled=True, position="right", spacing=15),
        width=900,
        height=600,
        padding={"top": 30, "right": 80, "bottom": 60, "left": 60},
        theme="ag-default",
        animation={"enabled": True, "duration": 1200},
        options={"zoom": {"enabled": True, "enableSelecting": True, "enableScrolling": True}},
    )
