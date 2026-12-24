"""Komut satırı arayüzü.

ransomaware analyze <yol|url> [--mode dual|single|model] [--json]
ransomaware build-dataset --samples-dir <dizin>
ransomaware train [--split group|temporal]
ransomaware evaluate
ransomaware experiment --modes model,single,dual [--limit N]
ransomaware watch [--folder <dizin>]
ransomaware canary place | watch | status | remove
"""

from __future__ import annotations

import json
import time
from enum import StrEnum
from pathlib import Path
from typing import Annotated

import typer
from dotenv import load_dotenv

from ransomaware.config import Settings, get_settings
from ransomaware.details import model_reasons
from ransomaware.domain import AnalysisMode, AnalysisResult, RiskLevel
from ransomaware.dynamic import LocalReportStore
from ransomaware.ingest import SourceError
from ransomaware.log import configure_logging

app = typer.Typer(
    name="ransomaware",
    help="RansomAware: fidye yazılımlarını çalıştırmadan önce analiz eder.",
    no_args_is_help=True,
)

_DEFAULT_DATASET = Path("data/processed/dataset.jsonl")
_RISK_COLORS = {
    RiskLevel.SAFE: typer.colors.GREEN,
    RiskLevel.SUSPICIOUS: typer.colors.YELLOW,
    RiskLevel.HIGH_RISK: typer.colors.RED,
    RiskLevel.UNCERTAIN: typer.colors.MAGENTA,
}


class SplitKind(StrEnum):
    GROUP = "group"
    TEMPORAL = "temporal"


class FeatureSet(StrEnum):
    AUTO = "auto"
    STATIC = "static"
    ALL = "all"


def _register_subcommands() -> None:
    from ransomaware.cli_canary import canary_app
    from ransomaware.cli_sources import sources_app

    app.add_typer(sources_app, name="sources")
    app.add_typer(canary_app, name="canary")


_register_subcommands()


@app.callback()
def _main(verbose: Annotated[bool, typer.Option("--verbose", "-v")] = False) -> None:
    load_dotenv()
    configure_logging("DEBUG" if verbose else "INFO")


def _settings() -> Settings:
    return get_settings()


# --------------------------------------------------------------------------- analyze


@app.command()
def analyze(
    target: Annotated[str, typer.Argument(help="Dosya yolu veya http(s) bağlantısı")],
    mode: Annotated[AnalysisMode, typer.Option(help="Analiz modu")] = AnalysisMode.DUAL_AGENT,
    as_json: Annotated[bool, typer.Option("--json", help="Sonucu JSON olarak yaz")] = False,
) -> None:
    """Bir dosyayı çalıştırmadan analiz eder ve risk değerlendirmesini gösterir."""
    from ransomaware.pipeline import AnalysisPipeline

    pipeline = AnalysisPipeline.from_settings(
        _settings(), with_agents=mode is not AnalysisMode.MODEL_ONLY
    )
    try:
        result = pipeline.analyze(target, mode)
    except SourceError as exc:
        typer.secho(f"Girdi hatası: {exc}", fg=typer.colors.RED, err=True)
        raise typer.Exit(2) from exc

    if as_json:
        typer.echo(result.model_dump_json(indent=2))
    else:
        _print_result(result)


def _print_result(r: AnalysisResult) -> None:
    e = r.evidence
    typer.echo(f"Dosya   : {e.sample.display_name}")
    typer.echo(f"SHA-256 : {e.sample.sha256}")
    typer.secho(f"Sonuç   : {r.risk_level.label_tr}", fg=_RISK_COLORS[r.risk_level], bold=True)
    if e.prediction:
        typer.echo(f"Model   : %{e.prediction.probability * 100:.0f} ({e.prediction.model_name})")
        for label, value in model_reasons(e.prediction)[1:]:
            typer.echo(f"          {label.removeprefix('• ')}: {value}")
    typer.echo(f"Mod     : {r.mode.value}  tur={r.rounds}  süre={r.duration_s}s\n")
    typer.echo(r.explanation + "\n")
    if e.findings:
        typer.echo("Bulgular:")
        for f in e.findings:
            typer.echo(f"  [{f.severity.value:>6}] {f.id}: {f.description}")
    for note in r.notes:
        typer.secho(f"Not: {note}", fg=typer.colors.BRIGHT_BLACK)


# --------------------------------------------------------------------------- watch


@app.command()
def watch(
    folder: Annotated[
        Path | None, typer.Option(help="İzlenecek klasör (varsayılan: İndirilenler)")
    ] = None,
    interval: Annotated[float, typer.Option(min=0.5, help="Kontrol aralığı (saniye)")] = 2.0,
    notify_all: Annotated[
        bool, typer.Option("--notify-all", help="Güvenli dosyalar dahil her sonuç için bildir")
    ] = False,
) -> None:
    """İndirilenler klasörüne gelen dosyaları açmadan inceler, riskliyse bildirim gösterir."""
    from ransomaware.notify import default_notifier
    from ransomaware.pipeline import AnalysisPipeline
    from ransomaware.watch import RISKY, DownloadWatcher

    target = (folder or Path.home() / "Downloads").expanduser()
    if not target.is_dir():
        typer.secho(f"Klasör bulunamadı: {target}", fg=typer.colors.RED, err=True)
        raise typer.Exit(2)

    # Ajanlar kullanılmaz: izleme ücretsiz ve çevrimdışı çalışır, dosya bilgisayardan çıkmaz.
    pipeline = AnalysisPipeline.from_settings(_settings(), with_agents=False)
    notifier = default_notifier()

    def analyze(path: Path) -> AnalysisResult:
        return pipeline.analyze(str(path), AnalysisMode.MODEL_ONLY)

    def notify(path: Path, r: AnalysisResult) -> None:
        notifier.show(
            f"RansomAware: {r.risk_level.label_tr}",
            f"{path.name}: dosyayı açmayın. {r.explanation}",
        )

    watcher = DownloadWatcher(
        target, analyze, notify, notify_levels=set(RiskLevel) if notify_all else RISKY
    )
    existing = watcher.prime()
    typer.echo(f"İzleniyor: {target} ({existing} mevcut dosya atlandı). Durdurmak için Ctrl+C.")
    try:
        while True:
            for path, r in watcher.poll():
                typer.secho(
                    f"{time.strftime('%H:%M:%S')}  {r.risk_level.label_tr:<11} {path.name}",
                    fg=_RISK_COLORS[r.risk_level],
                )
            time.sleep(interval)
    except KeyboardInterrupt:
        typer.echo("İzleme durduruldu.")


# --------------------------------------------------------------------------- API


_LOOPBACK = {"127.0.0.1", "localhost", "::1"}


@app.command()
def serve(
    host: Annotated[str, typer.Option(help="Dinlenecek adres")] = "127.0.0.1",
    port: Annotated[int, typer.Option(min=1, max=65535)] = 8000,
) -> None:
    """Mobil uygulama için HTTP API'yi başlatır (pip install -e .[api])."""
    try:
        import uvicorn

        from ransomaware.api import create_app
    except ImportError as exc:
        typer.secho(
            "API bağımlılıkları eksik: pip install -e .[api]", fg=typer.colors.RED, err=True
        )
        raise typer.Exit(1) from exc

    s = _settings()
    if host not in _LOOPBACK and s.api_key is None:
        typer.secho(
            "Yerel ağa açmadan önce .env içinde RANSOMAWARE_API_KEY ayarlayın.",
            fg=typer.colors.RED,
            err=True,
        )
        raise typer.Exit(2)
    uvicorn.run(create_app(s, local_only=host in _LOOPBACK), host=host, port=port)


# --------------------------------------------------------------------------- dataset


@app.command("build-dataset")
def build_dataset_cmd(
    samples_dir: Annotated[Path, typer.Option(help="İzole ortamdaki örnek dizini")],
    labels: Annotated[Path, typer.Option()] = Path("data/labels.csv"),
    out: Annotated[Path, typer.Option()] = _DEFAULT_DATASET,
) -> None:
    """Etiketli örneklerden kanıt deposu ve özellik veri seti üretir."""
    from ransomaware.ml.dataset import EvidenceStore, build_dataset, read_labels, save_jsonl
    from ransomaware.static import StaticAnalyzer

    s = _settings()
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


@app.command("collect-benign")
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
    from ransomaware.ml.benign import DEFAULT_EXTENSIONS, DEFAULT_SKIP_DIRS, collect_benign
    from ransomaware.ml.dataset import EvidenceStore, append_labels, read_labels
    from ransomaware.static import StaticAnalyzer

    s = _settings()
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


@app.command()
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

    s = _settings()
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


@app.command()
def evaluate(dataset: Annotated[Path, typer.Option()] = _DEFAULT_DATASET) -> None:
    """Kayıtlı modeli, eğitimde hiç kullanılmamış test kümesinde değerlendirir."""
    from ransomaware.ml import ModelBundle, compute_metrics, per_family_recall
    from ransomaware.ml.dataset import load_jsonl
    from ransomaware.ml.training import to_matrix

    s = _settings()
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


@app.command()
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
    from ransomaware.experiment import run_experiment, select_sample, summarize, write_csv
    from ransomaware.ml import ModelBundle
    from ransomaware.ml.dataset import DatasetRecord, EvidenceStore, load_jsonl
    from ransomaware.pipeline import AnalysisPipeline

    s = _settings()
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
