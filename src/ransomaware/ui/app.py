"""Streamlit kullanıcı arayüzü (İP5).

Çalıştırma:  streamlit run src/ransomaware/ui/app.py
"""

from __future__ import annotations

import streamlit as st
from dotenv import load_dotenv

from ransomaware.config import get_settings
from ransomaware.domain import AnalysisMode, AnalysisResult, RiskLevel
from ransomaware.ingest import SourceError
from ransomaware.log import configure_logging
from ransomaware.pipeline import AnalysisPipeline

_BADGE = {
    RiskLevel.SAFE: ("🟢", "success"),
    RiskLevel.SUSPICIOUS: ("🟠", "warning"),
    RiskLevel.HIGH_RISK: ("🔴", "error"),
    RiskLevel.UNCERTAIN: ("🟣", "info"),
}
_MODE_LABELS = {
    AnalysisMode.DUAL_AGENT: "Worker + Supervisor (önerilen)",
    AnalysisMode.SINGLE_AGENT: "Yalnızca Worker",
    AnalysisMode.MODEL_ONLY: "Yalnızca makine öğrenmesi modeli",
}


@st.cache_resource  # type: ignore[untyped-decorator]
def _pipeline(with_agents: bool) -> AnalysisPipeline:
    load_dotenv()
    configure_logging()
    return AnalysisPipeline.from_settings(get_settings(), with_agents=with_agents)


def _render(result: AnalysisResult) -> None:
    icon, kind = _BADGE[result.risk_level]
    getattr(st, kind)(f"{icon} **{result.risk_level.label_tr}**\n\n{result.explanation}")

    e = result.evidence
    c1, c2, c3 = st.columns(3)
    c1.metric("Model olasılığı", f"%{e.prediction.probability * 100:.0f}" if e.prediction else "—")
    c2.metric("Bulgu sayısı", len(e.findings))
    c3.metric("Süre", f"{result.duration_s} sn")

    if e.findings:
        st.subheader("Teknik bulgular")
        st.dataframe(
            [
                {
                    "Kimlik": f.id,
                    "Önem": f.severity.value,
                    "Kaynak": f.source,
                    "Açıklama": f.description,
                }
                for f in e.findings
            ],
            hide_index=True,
            use_container_width=True,
        )
    for note in result.notes:
        st.caption(f"ℹ️ {note}")

    if result.worker:
        with st.expander("Worker gerekçesi"):
            st.write(result.worker.reasoning)
    if result.supervisor and result.supervisor.issues:
        with st.expander("Supervisor denetimi"):
            for issue in result.supervisor.issues:
                st.write(f"- {issue}")
    with st.expander("Ham sonuç (JSON)"):
        st.json(result.model_dump(mode="json"))


def main() -> None:
    st.set_page_config(page_title="RansomAware", page_icon="🛡️", layout="centered")
    st.title("🛡️ RansomAware")
    st.write(
        "Güvenliğinden emin olmadığınız dosyayı **çalıştırmadan önce** inceletin. "
        "Dosya hiçbir aşamada çalıştırılmaz."
    )

    target = st.text_input(
        "Dosya yolu veya indirme bağlantısı", placeholder=r"C:\Users\...\setup.exe"
    )
    mode = st.radio(
        "Analiz modu",
        list(_MODE_LABELS),
        format_func=lambda m: _MODE_LABELS[m],
        horizontal=False,
    )
    if target.startswith(("http://", "https://")):
        st.warning("Bağlantı ile analiz yalnızca izole analiz ortamında çalıştırılmalıdır.")

    if st.button("Analiz et", type="primary", disabled=not target.strip()):
        with st.spinner("Analiz ediliyor..."):
            try:
                pipeline = _pipeline(mode is not AnalysisMode.MODEL_ONLY)
                result = pipeline.analyze(target, mode)
            except SourceError as exc:
                st.error(f"Girdi hatası: {exc}")
                return
        _render(result)


main()
