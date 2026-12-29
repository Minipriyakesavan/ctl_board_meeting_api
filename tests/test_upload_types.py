import pytest

from app.services.reports import ReportError, check_upload

OLE = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"  # how every old Office (97-2003) file starts


def test_old_excel_xls_is_accepted() -> None:
    assert check_upload("Budget 2026.xls", OLE + b"rest") == "application/vnd.ms-excel"


def test_a_fake_xls_is_refused() -> None:
    with pytest.raises(ReportError, match="real .xls"):
        check_upload("Budget.xls", b"PK\x03\x04 not really old excel")


def test_unknown_type_names_xls_in_the_message() -> None:
    with pytest.raises(ReportError, match=r"Excel \(.xlsx or .xls\)"):
        check_upload("notes.txt", b"hello")
