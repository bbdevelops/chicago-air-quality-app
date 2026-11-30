"""Framework-neutral core of the Chicago Air Quality Explorer (no Dash or Streamlit imports).

Purpose: load the pipeline outputs and compute everything the dashboard shows, as plain pandas/numpy.
Inputs:  data/clean/* written by run_pipeline.py.
Outputs: frames, dataclasses and theme tokens consumed by dash_app/ and the notebooks.

    loading.py     read + validate data/clean files (slim dtypes)      -> PipelineData
    metrics.py     filter and aggregate                                -> city / sensor / neighborhood frames
    estimation.py  vectorized IDW fill for uncovered neighborhoods     -> map-ready neighborhood metrics
    analytics.py   lead-lag and spike analysis                         -> correlation / concordance frames
    windows.py     default day, presets, prior + context windows       -> (start, end) dates
    selection.py   one selection end-to-end                            -> Selection, ContextSeries
    kpis.py        headline AQI + KPI numbers                          -> KpiSummary
    markers.py     sensor marker sizes + size-legend bins
    geo.py         GeoJSON simplify/round, centroids, distance matrix
    palettes.py    theme tokens (dark|light x standard|cvd)            -> ThemeTokens
    colorcheck.py  CVD simulation, CIEDE2000, WCAG contrast
    registry.py    metrics / layers / pollutants / labels (add new ones here)
    state.py       ViewState + URL query-string codec
"""
