"""Create the downloadable sample CVs from the running prototype's fixture pages."""

from io import BytesIO
from zipfile import ZIP_DEFLATED, ZipFile

import pymupdf

from server import BOARDS, CVS, HERE


def pdf_for(item):
    with pymupdf.open() as doc:
        for number, content in enumerate(item["pages"], 1):
            page = doc.new_page()
            page.insert_text((49, 65), "Synthetic CV", fontname="helv", fontsize=24)
            page.insert_text((49, 97), item["identity"]["name"], fontname="helv", fontsize=16)
            page.insert_text((49, 118), item["identity"]["email"], fontname="helv", fontsize=11)
            body = content or "Simulated unreadable page"
            end = page.insert_textbox(pymupdf.Rect(49, 180, 547, 740), body, fontname="helv", fontsize=14)
            if end < 0:
                raise RuntimeError("Fixture text exceeds its page")
            page.insert_text((49, 789), f"Synthetic fixture · {number}/{len(item['pages'])}", fontname="helv", fontsize=10)
        if item.get("scan_only"):
            with pymupdf.open() as scanned:
                for page in doc:
                    sheet = scanned.new_page(width=page.rect.width, height=page.rect.height)
                    sheet.insert_image(sheet.rect, pixmap=page.get_pixmap())
                return scanned.tobytes(garbage=4, deflate=True)
        return doc.tobytes(garbage=4, deflate=True)


def main():
    output = BytesIO()
    with ZipFile(output, "w", ZIP_DEFLATED) as archive:
        files = {key: pdf_for(item) for key, item in CVS.items()}
        for key, board in BOARDS:
            archive.writestr(f"{CVS[key]['tenant']}/{board}/{key}.pdf", files[key])
    (HERE / "synthetic-cvs.zip").write_bytes(output.getvalue())
    for filename, profile in (("cb-data-engineer", "cb-data-engineer"),
                              ("cb-data-engineer-duplicate", "cb-data-engineer"),
                              ("cb-scan-only", "cb-scan-only")):
        (HERE / "samples" / (filename + ".pdf")).write_bytes(files[profile])


if __name__ == "__main__":
    main()
