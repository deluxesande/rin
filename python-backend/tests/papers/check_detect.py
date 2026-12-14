import io

from pypdf import PdfWriter

import settings
from services.papers.detect import BlankPaper, Route, detect
from tests.papers.pdfs import blank_pdf, image_pdf, text_pdf


long_text = "Explain the tree traversal orders and give an example for each of them in detail. " * 4

# 1. A digital paper routes to text, with page markers.
digital = detect(text_pdf([long_text, long_text]))
assert digital.route is Route.TEXT and digital.text_pages == 2 and "[Page 2]" in digital.text, digital

# 2. An image-only PDF keeps the PDF route.
scan = detect(image_pdf(2))
assert scan.route is Route.PDF and scan.text_pages == 0 and scan.text == "", scan
assert "[Page 1]" in detect(text_pdf(["Page one", "Page two"])).text  # short layers still feed the marks check

# 3. A mostly-scanned paper (one digital page in five) stays on the PDF.
mixed = detect(text_pdf([long_text] + ["."] * 4))
assert mixed.route is Route.PDF, mixed

# 3b. A scan whose pages only carry a footer has text on every page but no text layer; it must not count as digital.
footer = detect(text_pdf(["Page 1 of 3", "Page 2 of 3", "Page 3 of 3"]))
assert footer.route is Route.PDF and footer.text_pages == 0, footer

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
    except ValueError as error:
        assert isinstance(error, BlankPaper) == (why == "no content")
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
