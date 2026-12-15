.. _chart_artifacts:

Chart artifacts
===============

A node author only needs to produce a chart artifact. For example, give two
line series a shared time grid and put the units in the axis titles.

.. code-block:: python

   from simstack.models.charts_artifact import create_multi_series_line_chart

   chart = create_multi_series_line_chart(
       data=[
           {"t": 0.0, "inlet": 298.15, "outlet": 300.0},
           {"t": 0.5, "inlet": 298.25, "outlet": 300.5},
       ],
       x_key="t", y_keys=["inlet", "outlet"], title="Temperature response",
   )
   chart.axes[0].title = "Time (ps)"
   chart.axes[1].title = "Temperature (K)"

Open the chart in **Results** or **Artifacts**. For a large chart, choose
**Load full charts** first. Choose **Export** → **Download data (.xvg)**.
Save the file as ``chart.xvg`` and open it in Grace.

.. code-block:: console

   $ xmgrace -nxy chart.xvg

The columns are time, inlet and outlet, in sample order. The file includes
all samples and series, even when zoomed in or when markers or series are
hidden. Named categories use positions starting at 1 with the original labels
in the file.

Line and scatter series can supply their own rows. NXY requires identical X
values in the same order and a finite Y value for every sample. When grids
differ, export is unavailable. SimStack never interpolates or drops rows.
