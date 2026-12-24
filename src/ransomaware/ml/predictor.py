"""Eğitilmiş modelle tekil çıkarım."""

from __future__ import annotations

from pathlib import Path

import numpy as np

from ransomaware.domain import FeatureContribution, ModelPrediction
from ransomaware.features import FEATURE_NAMES, to_row
from ransomaware.ml.explain import ForestExplainer
from ransomaware.ml.training import ModelBundle

TOP_CONTRIBUTIONS = 5


class ModelPredictor:
    def __init__(self, bundle: ModelBundle) -> None:
        if not set(bundle.feature_names) <= set(FEATURE_NAMES):
            raise ValueError("Model, mevcut özellik şemasıyla eğitilmemiş. Modeli yeniden eğitin.")
        self._bundle = bundle
        self._explainer = ForestExplainer.for_model(bundle.model)

    @classmethod
    def load(cls, path: Path) -> ModelPredictor:
        return cls(ModelBundle.load(path))

    @property
    def threshold(self) -> float:
        return self._bundle.threshold

    @property
    def can_explain(self) -> bool:
        return self._explainer is not None

    def predict(self, features: dict[str, float], *, explain: bool = True) -> ModelPrediction:
        """Olasılığı hesaplar; ``explain`` ise en etkili özelliklerin SHAP katkısını ekler."""
        names = tuple(self._bundle.feature_names)
        x = np.asarray(to_row(features, names), dtype=np.float64)
        proba = float(self._bundle.predict_proba(x[None, :])[0])
        base: float | None = None
        contributions: list[FeatureContribution] = []
        if explain and self._explainer is not None:
            base = round(self._explainer.base_value, 4)
            phi = self._explainer.shap_values(x)
            order = np.argsort(-np.abs(phi), kind="stable")[:TOP_CONTRIBUTIONS]
            contributions = [
                FeatureContribution(
                    feature=names[i], value=round(float(x[i]), 4), impact=round(float(phi[i]), 4)
                )
                for i in order
                if abs(phi[i]) >= 1e-4
            ]
        return ModelPrediction(
            probability=round(proba, 4),
            threshold=self._bundle.threshold,
            model_name=self._bundle.model_name,
            base_value=base,
            contributions=contributions,
        )
