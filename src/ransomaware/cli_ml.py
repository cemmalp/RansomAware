"""Veri seti, model eğitimi ve deney komutları (``ransomaware train`` vb.)."""

from __future__ import annotations

import json
from enum import StrEnum
from pathlib import Path
from typing import Annotated

import typer

from ransomaware.config import get_settings
from ransomaware.domain import AnalysisMode
from ransomaware.dynamic import LocalReportStore

ml_app = typer.Typer()

_DEFAULT_DATASET = Path("data/processed/dataset.jsonl")


class SplitKind(StrEnum):
    GROUP = "group"
    TEMPORAL = "temporal"


class FeatureSet(StrEnum):
    AUTO = "auto"
    STATIC = "static"
    ALL = "all"


# --------------------------------------------------------------------------- dataset


@ml_app.command("build-dataset")
def build_dataset_cmd(
    samples_dir: Annotated[Path, typer.Option(help="İzole ortamdaki örnek dizini")],
    labels: Annotated[Path, typer.Option()] = Path("data/labels.csv"),
    out: Annotated[Path, typer.Option()] = _DEFAULT_DATASET,
) -> None:
    """Etiketli örneklerden kanıt deposu ve özellik veri seti üretir."""
    from ransomaware.evidence_store import EvidenceStore
    from ransomaware.ml.dataset import build_dataset, read_labels, save_jsonl
    from ransomaware.static import StaticAnalyzer

    s = get_settings()
    rows = read_labels(labels)
    n = save_jsonl(
        build_dataset(
            rows,
            samples_dir=samples_dir,
            analyzer=StaticAnalyzer(),
            reports=LocalReportStore(s.reports_dir),
            evidence_store=EvidenceStore(s.evidence_dir),
        ),
        out,
    )
    typer.echo(f"{n}/{len(rows)} kayıt yazıldı: {out}")


@ml_app.command("collect-benign")
def collect_benign_cmd(
    root: Annotated[
        list[Path],
        typer.Option(
            help="Taranacak dizin (birden çok kez verilebilir)", exists=True, file_okay=False
        ),
    ],
    limit: Annotated[int, typer.Option(min=1, help="En fazla toplanacak örnek")] = 1000,
    max_per_dir: Annotated[int, typer.Option(min=1, help="Dizin başına en fazla örnek")] = 25,
    ext: Annotated[
        list[str] | None, typer.Option(help="Dosya uzantısı (varsayılan .exe, .dll)")
    ] = None,
    skip_dir: Annotated[
        list[str] | None, typer.Option(help="Atlanacak ek dizin adı (birden çok kez verilebilir)")
    ] = None,
    unsigned_only: Annotated[
        bool, typer.Option("--unsigned-only", help="Yalnızca gömülü imzası olmayan dosyalar")
    ] = False,
    labels: Annotated[Path, typer.Option()] = Path("data/labels.csv"),
    seed: int = 42,
) -> None:
    """Temiz makinedeki meşru PE dosyalarını 'benign' etiketler (dosyalar kopyalanmaz)."""
    from ransomaware.evidence_store import EvidenceStore
    from ransomaware.ml.benign import DEFAULT_EXTENSIONS, DEFAULT_SKIP_DIRS, collect_benign
    from ransomaware.ml.dataset import append_labels, read_labels
    from ransomaware.static import StaticAnalyzer

    s = get_settings()
    known = {r.sha256 for r in read_labels(labels)} if labels.is_file() else set()
    rows, stats = collect_benign(
        root,
        analyzer=StaticAnalyzer(),
        evidence_store=EvidenceStore(s.evidence_dir),
        limit=limit,
        max_per_dir=max_per_dir,
        extensions=ext or DEFAULT_EXTENSIONS,
        skip_dirs=DEFAULT_SKIP_DIRS | set(skip_dir or ()),
        unsigned_only=unsigned_only,
        known_sha256=known,
        seed=seed,
    )
    added = append_labels(labels, rows)
    typer.echo(
        f"Taranan={stats.scanned} toplanan={stats.collected} mükerrer={stats.duplicates} "
        f"PE_değil={stats.not_pe} imzalı_atlanan={stats.signed_skipped} hata={stats.errors}"
    )
    typer.echo(f"{added} yeni etiket eklendi: {labels}")


# --------------------------------------------------------------------------- train / evaluate


@ml_app.command()
def train(
    dataset: Annotated[Path, typer.Option()] = _DEFAULT_DATASET,
    split: Annotated[SplitKind, typer.Option()] = SplitKind.GROUP,
    test_size: Annotated[float, typer.Option(min=0.05, max=0.5)] = 0.2,
    val_size: Annotated[float, typer.Option(min=0.05, max=0.5)] = 0.1,
    features: Annotated[FeatureSet, typer.Option(help="auto: kapsam dengesizse statik")] = (
        FeatureSet.AUTO
    ),
    seed: int = 42,
) -> None:
    """Modeli benzerlik gruplarına göre sızıntısız bölmeyle eğitir ve kaydeder."""
    from ransomaware.features import FEATURE_NAMES, STATIC_FEATURES
    from ransomaware.ml import assign_groups, group_split, temporal_split, train_model
    from ransomaware.ml.dataset import load_jsonl
    from ransomaware.ml.training import choose_feature_names

    s = get_settings()
    records = load_jsonl(dataset)
    if features is FeatureSet.AUTO:
        names, reason = choose_feature_names(records)
        typer.secho(reason, fg=typer.colors.CYAN)
    else:
        names = STATIC_FEATURES if features is FeatureSet.STATIC else FEATURE_NAMES
    groups = assign_groups([r.imphash for r in records], [r.tlsh for r in records])
    if split is SplitKind.TEMPORAL:
        sp = temporal_split(
            [r.first_seen for r in records], groups, test_size=test_size, val_size=val_size
        )
    else:
        sp = group_split(
            [r.label for r in records], groups, test_size=test_size, val_size=val_size, seed=seed
        )
    typer.echo(
        f"{len(records)} örnek, {len(set(groups))} benzerlik grubu → "
        f"eğitim={len(sp.train)} doğrulama={len(sp.val)} test={len(sp.test)}"
    )
    bundle = train_model(records, sp, seed=seed, feature_names=names)
    bundle.save(s.model_path)
    typer.echo(f"Seçilen model: {bundle.model_name} (eşik {bundle.threshold:.2f})")
    typer.echo(json.dumps(bundle.val_metrics, indent=2))
    typer.echo(f"Kaydedildi: {s.model_path}")


@ml_app.command()
def evaluate(dataset: Annotated[Path, typer.Option()] = _DEFAULT_DATASET) -> None:
    """Kayıtlı modeli, eğitimde hiç kullanılmamış test kümesinde değerlendirir."""
    from ransomaware.ml import ModelBundle, compute_metrics, per_family_recall
    from ransomaware.ml.dataset import load_jsonl
    from ransomaware.ml.training import to_matrix

    s = get_settings()
    bundle = ModelBundle.load(s.model_path)
    test_ids = set(bundle.test_sha256)
    records = [r for r in load_jsonl(dataset) if r.sha256 in test_ids]
    if not records:
        typer.secho("Test kümesi boş.", fg=typer.colors.RED, err=True)
        raise typer.Exit(1)
    x, y = to_matrix(records, tuple(bundle.feature_names))
    pred = (bundle.predict_proba(x) >= bundle.threshold).astype(int).tolist()
    report = {
        **compute_metrics(y.tolist(), pred).summary(),
        "family_recall": per_family_recall([r.family for r in records], y.tolist(), pred),
    }
    typer.echo(json.dumps(report, indent=2, ensure_ascii=False))


# --------------------------------------------------------------------------- experiment


@ml_app.command()
def experiment(
    modes: Annotated[
        str, typer.Option(help="Virgülle ayrılmış: model,single,dual")
    ] = "model,single,dual",
    dataset: Annotated[Path, typer.Option()] = _DEFAULT_DATASET,
    out: Annotated[Path, typer.Option()] = Path("experiments/results.csv"),
    limit: Annotated[int | None, typer.Option(min=1)] = None,
    sample: Annotated[
        int | None,
        typer.Option(
            min=2, help="Dengeli ve çeşitli N örnek seç (yarısı zararlı, yarısı zararsız)"
        ),
    ] = None,
    budget: Annotated[
        float | None, typer.Option(min=0.0, help="Bu dolar tutarı aşılmadan deney durur")
    ] = None,
    yes: Annotated[bool, typer.Option("--yes", "-y", help="API maliyeti onayını atla")] = False,
) -> None:
    """Tek ajan ve iki ajan yaklaşımlarını aynı test örneklerinde karşılaştırır."""
    from ransomaware.evidence_store import EvidenceStore
    from ransomaware.experiment import run_experiment, select_sample, summarize, write_csv
    from ransomaware.ml import ModelBundle
    from ransomaware.ml.dataset import DatasetRecord, load_jsonl
    from ransomaware.pipeline import AnalysisPipeline

    s = get_settings()
    mode_list = [AnalysisMode(m.strip()) for m in modes.split(",") if m.strip()]
    test_ids = set(ModelBundle.load(s.model_path).test_sha256)
    records = [r for r in load_jsonl(dataset) if r.sha256 in test_ids]
    store = EvidenceStore(s.evidence_dir)
    uses_agents = any(m is not AnalysisMode.MODEL_ONLY for m in mode_list)
    pipeline = AnalysisPipeline.from_settings(s, with_agents=uses_agents)

    if sample is not None:

        def probability(rec: DatasetRecord) -> float | None:
            stored = store.get(rec.sha256)
            pred = pipeline.with_prediction(stored).prediction if stored else None
            return pred.probability if pred else None

        records = select_sample(records, probability, sample)
    records = records[:limit]

    if uses_agents and not yes:
        cap = f", en fazla {budget:.2f} $" if budget is not None else ""
        typer.confirm(
            f"{len(records)} örnek × {len(mode_list)} mod için Claude API çağrısı yapılacak "
            f"(ücretlidir{cap}). Devam edilsin mi?",
            abort=True,
        )

    rows = run_experiment(pipeline, records, store, mode_list, budget_usd=budget)
    write_csv(rows, out)
    typer.echo(json.dumps(summarize(rows), indent=2, ensure_ascii=False))
    typer.echo(f"Ayrıntılar: {out}")
