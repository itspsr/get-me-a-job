from io import BytesIO
from zipfile import ZipFile
import pdfplumber
from docx import Document


def extract(data: bytes, media: str) -> str:
    if media == "pdf":
        with pdfplumber.open(BytesIO(data)) as pdf:
            if len(pdf.pages) > 20:
                raise ValueError("Use a PDF with up to twenty pages.")
            result = "\n".join(page.extract_text() or "" for page in pdf.pages)
    else:
        with ZipFile(BytesIO(data)) as archive:
            files = archive.infolist()
            if len(files) > 800 or sum(file.file_size for file in files) > 30_000_000:
                raise ValueError("DOCX archive exceeds size limits.")
        doc = Document(BytesIO(data))
        lines = [p.text for p in doc.paragraphs]
        lines += [cell.text for table in doc.tables for row in table.rows for cell in row.cells]
        result = "\n".join(lines)
    if len(result.strip()) < 25:
        raise ValueError("No readable text. Export a text-based PDF or DOCX.")
    return result[:26000]
