# Method document downloads

`GET /api/method/document/{ID}?format=md` reads the method from the current authorized dataset. The response is a UTF-8 reading document with metadata, numbered steps, references, and TeX source. It is not an upload round-trip format or the original uploaded file.

Install `requirements-documents.txt` and Pandoc, then set `METHOD_DOCUMENTS` in API settings. Paths are server configuration, never request parameters. Missing converters return 503. The conversion runs in the route thread pool, with two concurrent conversions per API worker and a 30-second total deadline by default; excess work returns 429 rather than building an unbounded queue.

Use `format=docx` for a real Word document. Text, tables, images, and supported math are converted from the same validated content; formulas use editable Office Math (OMML). Conversion warnings fail the request instead of silently replacing unsupported equations.

Use `format=pdf` for an A4 document with selectable text and MathML equations. Configure `METHOD_DOCUMENTS['chromium']` with a Chromium/Chrome executable and install appropriate Chinese fonts (e.g. Noto Sans CJK SC on Linux). The browser uses a temporary isolated profile, blocked network resources, and a fixed print template. Timeout terminates its process group. Set both `GPCS_TEST_PANDOC` and `GPCS_TEST_CHROMIUM` to run the PDF test; install `pypdf` in the test environment for text assertions.

PNG/JPEG data images are supported. For `assets/relative-name.png`, set `assetRoot` to an approved directory. Each image is limited to 2 MB and four million pixels, total images to 10 MB; method source is limited to 2 MB and output to 20 MB. External URLs, arbitrary file paths, and raw HTML/TeX are rejected with a section diagnostic. Markdown math syntax is supported. No image network requests are made.

Run the real HTTP conversion tests with `GPCS_TEST_PANDOC` set to the executable path. Without it, converter-dependent tests explicitly skip.
