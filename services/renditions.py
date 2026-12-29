"""The original pages of a document as a PDF, for the viewer: a PDF as it is; Word, PowerPoint and
Excel converted with LibreOffice (installed on the server, no outside service), once per file —
the copy is kept by the file's sha256 (see app/models/rendition.py)."""

from __future__ import annotations

import hashlib
import logging
import os
import re
import shutil
import subprocess
import tempfile
import threading
import zipfile
from collections.abc import Callable
from pathlib import Path

CONVERTIBLE = {".doc", ".docx", ".ppt", ".pptx", ".xls", ".xlsx", ".odt", ".odp", ".ods", ".rtf"}
SHEETS = {".xls", ".xlsx"}
TIMEOUT = 180  # seconds; a big board pack takes well under a minute
# ponytail: one conversion at a time (LibreOffice is heavy); per-file locks if many new files are
# opened at the same moment. Each file is converted once, so this only slows the first opening.
_lock = threading.Lock()
log = logging.getLogger(__name__)


class RenditionError(Exception):
    def __init__(self, status_code: int, message: str):
        super().__init__(message)
        self.status_code = status_code
        self.message = message


def _ext(filename: str) -> str:
    return filename[filename.rfind(".") :].lower() if "." in filename else ""


def soffice() -> str | None:
    """The LibreOffice program, or None when it is not installed."""
    for exe in (
        os.environ.get("SOFFICE_PATH"),
        shutil.which("soffice"),
        shutil.which("libreoffice"),
        r"C:\Program Files\LibreOffice\program\soffice.exe",
    ):
        if exe and Path(exe).is_file():
            return exe
    return None


def convert(filename: str, data: bytes) -> bytes:
    """An office file as PDF bytes. Raises RenditionError with a plain message on failure."""
    ext = _ext(filename)
    exe = soffice()
    if exe is None:
        raise RenditionError(
            503,
            "The original pages can't be shown yet: the page converter is not installed on the "
            "server. The text is shown instead.",
        )
    with _lock, tempfile.TemporaryDirectory() as tmp:
        t = Path(tmp)
        src = t / f"file{ext}"
        src.write_bytes(data)
        if ext in SHEETS:
            if ext == ".xls":  # the old format: make an .xlsx first so its print setting can be changed
                _soffice(exe, t, "xlsx", src)
                if (t / "file.xlsx").is_file():
                    src = t / "file.xlsx"
            if src.suffix == ".xlsx":
                try:
                    fit_columns_to_width(src, t / "sheet.xlsx")
                    src = t / "sheet.xlsx"
                except (zipfile.BadZipFile, UnicodeDecodeError, KeyError):
                    pass  # not a normal .xlsx inside: convert it as it is
        done = _soffice(exe, t, "pdf", src)
        out = src.with_suffix(".pdf")
        if not out.is_file() or out.stat().st_size == 0:
            # The converter's own messages (never the document's text), for pm2 logs.
            log.warning(
                "page conversion failed for %s: exit %s: %s",
                ext,
                done.returncode,
                done.stderr.decode("utf-8", "replace")[-300:].replace("\n", " | "),
            )
            raise RenditionError(422, "This file could not be turned into pages. The text is shown instead.")
        return out.read_bytes()


def _soffice(exe: str, tmp: Path, target: str, src: Path) -> subprocess.CompletedProcess[bytes]:
    # Its own LibreOffice profile: two runs sharing one would block each other.
    profile = (tmp / "profile").as_uri()
    try:
        return subprocess.run(
            [
                exe,
                "--headless",
                "--norestore",
                f"-env:UserInstallation={profile}",
                "--convert-to",
                target,
                "--outdir",
                str(tmp),
                str(src),
            ],
            capture_output=True,
            timeout=TIMEOUT,
            check=False,
        )
    except subprocess.TimeoutExpired:
        raise RenditionError(
            504, "This file took too long to turn into pages. The text is shown instead."
        ) from None


PORTRAIT_PT, LANDSCAPE_PT = 510, 690  # Letter paper less the usual margins, in points
MIN_SCALE = 70  # below this the words are too small to read on a tablet


def _col_number(letters: str) -> int:
    n = 0
    for ch in letters:
        n = n * 26 + ord(ch) - 64
    return n


def _sheet_width_pt(x: str) -> float:
    """How wide the sheet's used columns are, in points, from its column widths (in characters)."""
    used = re.search(r'<dimension ref="[A-Z]+\d+:([A-Z]+)\d+"', x)
    last = _col_number(used.group(1)) if used else 10
    default = re.search(r'defaultColWidth="([\d.]+)"', x)
    widths = dict.fromkeys(range(1, last + 1), float(default.group(1)) if default else 8.43)
    for c in re.finditer(r"<col\b[^>]*>", x):
        lo, hi, w = (re.search(rf'\b{a}="([\d.]+)"', c.group(0)) for a in ("min", "max", "width"))
        hidden = 'hidden="1"' in c.group(0) or 'hidden="true"' in c.group(0)
        if lo and hi and w:
            for n in range(int(lo.group(1)), min(int(hi.group(1)), last) + 1):
                widths[n] = 0.0 if hidden else float(w.group(1))
    return sum((w * 7 + 5) * 0.75 for w in widths.values() if w > 0)  # characters -> pixels -> points


def fit_columns_to_width(xlsx: Path, out: Path) -> None:
    """A sheet set to print "on one page" squeezes hundreds of rows until nobody can read them.
    Print it at a fixed size instead: as large as lets the columns fit across the page (turned
    sideways when the sheet is wide), never smaller than MIN_SCALE; rows run over as many pages as
    they need. A fixed size works the same in every LibreOffice version. Only the print settings
    change; cells, charts and colours are copied as they are."""
    # ponytail: column widths are estimated from the sheet (characters to points); a sheet with
    # very wide merged cells or pictures may still spill a column onto a second page.
    with zipfile.ZipFile(xlsx) as zin, zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as zout:
        for item in zin.infolist():
            data = zin.read(item.filename)
            if re.fullmatch(r"xl/worksheets/sheet\d+\.xml", item.filename):
                x = data.decode("utf-8")
                need = _sheet_width_pt(x) or 1.0
                wide = need > PORTRAIT_PT
                room = LANDSCAPE_PT if wide else PORTRAIT_PT
                scale = max(MIN_SCALE, min(100, int(room / need * 100)))
                x = re.sub(r'(<pageSetUpPr\b[^>]*?)\sfitToPage="(1|true)"', r"\1", x)
                setup = (
                    f'<pageSetup scale="{scale}" orientation="{"landscape" if wide else "portrait"}"'
                    ' fitToWidth="0" fitToHeight="0"/>'
                )
                if "<pageSetup" in x:
                    x = re.sub(r"<pageSetup\b[^>]*?(/>|>.*?</pageSetup>)", setup, x, count=1, flags=re.S)
                elif margins := re.search(r"<pageMargins\b[^>]*/>", x):
                    x = x.replace(margins.group(0), margins.group(0) + setup, 1)
                data = x.encode("utf-8")
            zout.writestr(item, data)


def pages(
    filename: str,
    data: bytes,
    cached: Callable[[str], bytes | None],
    keep: Callable[[str, bytes], None],
) -> bytes:
    """The PDF to show for a file: a PDF itself, or the kept (or newly made) converted copy."""
    ext = _ext(filename)
    if ext == ".pdf":
        return data
    if ext not in CONVERTIBLE:
        raise RenditionError(415, "This kind of file can't be shown as pages. Use Download to open it.")
    # Spreadsheets made before the rows were allowed to run over several pages were kept squeezed;
    # a different key makes them again.
    key = hashlib.sha256((b"sheet-scale:" if ext in SHEETS else b"") + data).hexdigest()
    pdf = cached(key)
    if pdf is None:
        pdf = convert(filename, data)
        keep(key, pdf)
    return pdf
