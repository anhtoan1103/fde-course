"""Create the downloadable sample CVs from the running prototype's fixture pages."""

from io import BytesIO
import os
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

import pymupdf

from server import BOARDS, CVS, HERE


def pdf_for(item):
    font = Path(os.environ.get("WINDIR", "C:/Windows")) / "Fonts/calibri.ttf"
    with pymupdf.open() as doc:
        for number, content in enumerate(item["pages"], 1):
            page = doc.new_page()
            page.insert_font(fontname="cvfont", fontfile=str(font))
            page.insert_text((49, 65), "Hồ sơ thực hành · Synthetic résumé", fontname="cvfont", fontsize=24)
            page.insert_text((49, 97), item["identity"]["name"], fontname="cvfont", fontsize=16)
            page.insert_text((49, 118), item["identity"]["email"], fontname="cvfont", fontsize=11)
            body = content or "Trang mô phỏng không đọc được · Simulated unreadable page"
            end = page.insert_textbox(pymupdf.Rect(49, 180, 547, 740), body, fontname="cvfont", fontsize=14)
            if end < 0:
                raise RuntimeError("Fixture text exceeds its page")
            page.insert_text((49, 789), f"Synthetic fixture · {number}/{len(item['pages'])}", fontname="cvfont", fontsize=10)
        doc.subset_fonts()
        return doc.tobytes(garbage=4, deflate=True)


def main():
    output = BytesIO()
    with ZipFile(output, "w", ZIP_DEFLATED) as archive:
        files = {key: pdf_for(item) for key, item in CVS.items()}
        for key, board in BOARDS:
            archive.writestr(f"{CVS[key]['tenant']}/{board}/{key}.pdf", files[key])
    (HERE / "synthetic-cvs.zip").write_bytes(output.getvalue())


if __name__ == "__main__":
    main()
