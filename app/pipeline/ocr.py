from pdf2image import convert_from_path
import pytesseract
from app.config import settings

def pdf_to_images(pdf_path: str):
    images = convert_from_path(pdf_path, dpi=settings.PDF_DPI)
    return [(i + 1, img) for i, img in enumerate(images)]

def ocr_images(pages, lang: str = None):
    lang = lang or settings.OCR_LANG
    out = []
    for page_num, img in pages:
        text = pytesseract.image_to_string(img, lang=lang)
        out.append((page_num, text))
    return out
