"""Shared pytest fixtures (pyproject.toml puts the repo root and scripts/ on sys.path)."""

from __future__ import annotations

import pytest

from aqcore.loading import PipelineData
from tests.synthetic import build_synthetic_pipeline_data


@pytest.fixture
def synthetic_data() -> PipelineData:
    """Synthetic pipeline data with plain (object) string columns."""
    return build_synthetic_pipeline_data()


@pytest.fixture
def synthetic_data_categorical() -> PipelineData:
    """Same data with the categorical dtypes the real loader produces."""
    return build_synthetic_pipeline_data(categorical=True)
