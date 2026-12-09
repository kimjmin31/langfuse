"""외부 계정 없이 실행할 때 쓰는 로컬 어댑터 (이력서 폴더, 마크다운 발행)"""
import io
import re
from datetime import datetime
from pathlib import Path
from typing import Any
from pypdf import PdfReader
from screening.domain.service.integration_service import DossierPublisher, ResumeSource
from screening.infrastructure.adapters.dossier import dossier_markdown

RESUME_SUFFIXES = (".pdf", ".md", ".txt")

def pdf_to_text(data: bytes) -> str:
    reader = PdfReader(io.BytesIO(data))
    return "\n".join(page.extract_text() or "" for page in reader.pages)

class LocalResumeSource(ResumeSource):
    async def read_resume(self, resume_path: str) -> str:
        path = Path(resume_path)
        if path.suffix.lower() == ".pdf":
            return pdf_to_text(path.read_bytes())
        return path.read_text(encoding="utf-8")

class MarkdownPublisher(DossierPublisher):
    def __init__(self, output_dir: str):
        self._output_dir = Path(output_dir)

    async def publish(self, state: dict[str, Any]) -> str:
        self._output_dir.mkdir(parents=True, exist_ok=True)
        safe_name = re.sub(r"[^\w가-힣-]", "_", state.get("applicant_name", "candidate"))
        path = self._output_dir / f"{datetime.now():%Y%m%d_%H%M%S}_{safe_name}.md"
        path.write_text(dossier_markdown(state), encoding="utf-8")
        return path.resolve().as_uri()
