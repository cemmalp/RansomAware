"""Eğitilmiş modelle tekil çıkarım."""

from __future__ import annotations

from pathlib import Path

import numpy as np

from ransomaware.domain import ModelPrediction
from ransomaware.features import FEATURE_NAMES, to_row
from ransomaware.ml.training import ModelBundle


class ModelPredictor:
    def __init__(self, bundle: ModelBundle) -> None:
        if not set(bundle.feature_names) <= set(FEATURE_NAMES):
            raise ValueError("Model, mevcut özellik şemasıyla eğitilmemiş. Modeli yeniden eğitin.")
        self._bundle = bundle

    @classmethod
    def load(cls, path: Path) -> ModelPredictor:
        return cls(ModelBundle.load(path))

    @property
    def threshold(self) -> float:
        return self._bundle.threshold

    def predict(self, features: dict[str, float]) -> ModelPrediction:
        row = np.asarray([to_row(features, tuple(self._bundle.feature_names))], dtype=np.float64)
        proba = float(self._bundle.predict_proba(row)[0])
        return ModelPrediction(
            probability=round(proba, 4),
            threshold=self._bundle.threshold,
            model_name=self._bundle.model_name,
        )
