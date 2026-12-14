import io

from pypdf import PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject, NumberObject, StreamObject

import settings
from services.papers.detect import Route, detect


def text_pdf(pages: list[str]) -> bytes:
    writer = PdfWriter()
    font = writer._add_object(DictionaryObject({
        NameObject("/Type"): NameObject("/Font"), NameObject("/Subtype"): NameObject("/Type1"), NameObject("/BaseFont"): NameObject("/Helvetica"),
    }))
    for text in pages:
        page = writer.add_blank_page(612, 792)
        content = DecodedStreamObject()
        content.set_data(f"BT /F1 12 Tf 20 700 Td ({text}) Tj ET".encode())
        page[NameObject("/Contents")] = writer._add_object(content)
        page[NameObject("/Resources")] = DictionaryObject({NameObject("/Font"): DictionaryObject({NameObject("/F1"): font})})
    out = io.BytesIO()
    writer.write(out)
    return out.getvalue()


def image_pdf(pages: int) -> bytes:
    writer = PdfWriter()
    image = StreamObject()
    image.set_data(b"\x80")
    image.update({
        NameObject("/Type"): NameObject("/XObject"), NameObject("/Subtype"): NameObject("/Image"), NameObject("/Width"): NumberObject(1),
        NameObject("/Height"): NumberObject(1), NameObject("/ColorSpace"): NameObject("/DeviceGray"), NameObject("/BitsPerComponent"): NumberObject(8),
    })
    ref = writer._add_object(image)
    for _ in range(pages):
        page = writer.add_blank_page(612, 792)
        content = DecodedStreamObject()
        content.set_data(b"q 612 0 0 792 0 0 cm /Im0 Do Q")
        page[NameObject("/Contents")] = writer._add_object(content)
        page[NameObject("/Resources")] = DictionaryObject({NameObject("/XObject"): DictionaryObject({NameObject("/Im0"): ref})})
    out = io.BytesIO()
    writer.write(out)
    return out.getvalue()


def blank_pdf(pages: int) -> bytes:
    writer = PdfWriter()
    for _ in range(pages):
        writer.add_blank_page(612, 792)
    out = io.BytesIO()
    writer.write(out)
    return out.getvalue()


long_text = "Explain the tree traversal orders and give an example for each of them in detail. " * 4

# 1. A digital paper routes to text, with page markers.
digital = detect(text_pdf([long_text, long_text]))
assert digital.route is Route.TEXT and digital.text_pages == 2 and "[Page 2]" in digital.text, digital

# 2. An image-only PDF keeps the PDF route.
scan = detect(image_pdf(2))
assert scan.route is Route.PDF and scan.text_pages == 0 and scan.text == "", scan

# 3. A mostly-scanned paper (one digital page in five) stays on the PDF.
mixed = detect(text_pdf([long_text] + ["."] * 4))
assert mixed.route is Route.PDF, mixed

# 4. Short text under TEXT_MIN_CHARS is not a text layer.
assert detect(text_pdf(["Page one", "Page two"])).route is Route.PDF

# 5. Papers over the page cap stay on the PDF so the prompt is bounded.
original = settings.TEXT_MAX_PAGES
settings.TEXT_MAX_PAGES = 1
assert detect(text_pdf([long_text, long_text])).route is Route.PDF
settings.TEXT_MAX_PAGES = original

# 6. Blank, damaged and encrypted input fail cleanly with ValueError.
for bad, why in ((blank_pdf(2), "no content"), (b"%PDF-1.4 garbage", "unreadable"), (b"", "unreadable")):
    try:
        detect(bad)
    except ValueError:
        pass
    else:
        raise AssertionError(f"{why} should fail")
writer = PdfWriter()
writer.add_blank_page(612, 792)
writer.encrypt("secret")
sealed = io.BytesIO()
writer.write(sealed)
try:
    detect(sealed.getvalue())
except ValueError as error:
    assert "Encrypted" in str(error)
else:
    raise AssertionError("encrypted should fail")
print("ok: detector routes text, scans, mixed, long and bad PDFs")
