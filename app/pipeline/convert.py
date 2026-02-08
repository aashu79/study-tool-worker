import os
import shutil
import subprocess
import tempfile
from pathlib import Path

SUPPORTED_IMAGES = {".png", ".jpg", ".jpeg", ".bmp", ".tif", ".tiff", ".webp"}
OFFICE_EXTS = {".doc", ".docx", ".ppt", ".pptx", ".xls", ".xlsx", ".odt", ".ods", ".odp"}

def convert_to_pdf(input_path: str) -> str:
    """
    Returns a path to a PDF.
    If input is already PDF, returns original path.
    For office docs, uses LibreOffice headless.
    For images, wraps into a one-page PDF via Pillow.
    """
    p = Path(input_path)
    ext = p.suffix.lower()

    if ext == ".pdf":
        return input_path

    if ext in OFFICE_EXTS:
        out_dir = Path(tempfile.mkdtemp(prefix="lo_out_"))
        try:
            subprocess.run(
                ["soffice", "--headless", "--nologo", "--nofirststartwizard",
                 "--convert-to", "pdf", "--outdir", str(out_dir), str(p)],
                check=True,
                capture_output=True,
                text=True,
            )
            produced = out_dir / f"{p.stem}.pdf"
            if not produced.exists():
                raise RuntimeError("LibreOffice did not produce PDF")
            fd, out_pdf = tempfile.mkstemp(prefix="converted_", suffix=".pdf")
            os.close(fd)
            shutil.move(str(produced), out_pdf)
            return out_pdf
        finally:
            shutil.rmtree(out_dir, ignore_errors=True)

    if ext in SUPPORTED_IMAGES:
        # Create single page PDF from image
        from PIL import Image
        img = Image.open(input_path).convert("RGB")
        fd, out_pdf = tempfile.mkstemp(prefix="img_", suffix=".pdf")
        os.close(fd)
        img.save(out_pdf, "PDF")
        return out_pdf

    raise ValueError(f"Unsupported file type: {ext}")
