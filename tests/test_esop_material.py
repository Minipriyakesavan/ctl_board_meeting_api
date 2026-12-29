"""The ESOP Association's fiduciary rules on the Board protocol page: copied in once (never fetched
while someone reads), always with the source link; with no copy, a clear message and the link.
Everyone signed in may read it; signed out 401; flag off 404."""

from datetime import date

import httpx
import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.services import esop_material

client = TestClient(app)

PAGE = """<html><nav><div class="field--name-body"><p>Join our advocacy network</p></div></nav>
<article class="node node--view-mode-full"><h1>ESOP Fiduciary Rules</h1>
<div class="text-formatted field field--name-body"><p><em>A guide to the ERISA rules.</em></p>
<h5>Prudent Man Rule</h5><p>A fiduciary must act with care&nbsp;and <strong>prudence</strong>.</p>
<h4>ERISA Rules</h4><h5>Self Dealing</h5><ul><li>Do not deal for yourself.</li><li>Nor for others.</li></ul>
</div></article><footer><div class="field--name-body"><p>Footer menu</p></div></footer></html>"""


@pytest.fixture(autouse=True)
def flag_on(monkeypatch):
    monkeypatch.setenv("FEATURE_BOARD_CYCLE", "true")


def test_only_the_article_is_copied_as_sections() -> None:
    md = esop_material.to_markdown(PAGE, date(2026, 12, 3))
    assert "advocacy" not in md and "Footer" not in md  # the site's menus are left out
    assert "<!-- source: https://www.esopassociation.org/articles/esop-fiduciary-rules -->" in md
    s = esop_material.sections(md)
    assert [x["title"] for x in s] == [
        "Introduction",
        "Prudent Man Rule",
        "Self Dealing",
    ]  # empty heading dropped
    assert s[1]["text"] == "A fiduciary must act with care and **prudence**."
    assert s[2]["text"] == "- Do not deal for yourself.\n- Nor for others."
    with pytest.raises(ValueError):
        esop_material.to_markdown("<html>no article</html>", date(2026, 12, 3))


def test_the_stored_copy_shows_with_its_source_and_date(monkeypatch, tmp_path) -> None:
    f = tmp_path / "copy.md"
    f.write_text(esop_material.to_markdown(PAGE, date(2026, 12, 3)), encoding="utf-8")
    monkeypatch.setattr(esop_material, "FILE", f)
    client.cookies.set("demo_persona", "ellis")
    r = client.get("/governance/esop-material").json()
    assert (r["publisher"], r["retrieved"], r["message"]) == (
        "The ESOP Association",
        "December 3, 2026",
        None,
    )
    assert r["url"] == esop_material.SOURCE_URL and len(r["sections"]) == 3


def test_no_copy_says_so_and_keeps_the_link(monkeypatch, tmp_path) -> None:
    monkeypatch.setattr(esop_material, "FILE", tmp_path / "missing.md")
    client.cookies.set("demo_persona", "abbott")
    r = client.get("/governance/esop-material").json()
    assert r["sections"] == [] and "could not be retrieved" in r["message"]
    assert r["url"] == esop_material.SOURCE_URL


def test_a_failed_import_keeps_the_existing_copy(monkeypatch, tmp_path) -> None:
    f = tmp_path / "copy.md"
    f.write_text("old copy", encoding="utf-8")
    monkeypatch.setattr(esop_material, "FILE", f)

    def down(*_a, **_k):
        raise httpx.ConnectError("no network")

    monkeypatch.setattr(esop_material.httpx, "get", down)
    assert esop_material.main() == 1
    assert f.read_text(encoding="utf-8") == "old copy"


def test_the_copy_in_the_repository_is_the_article() -> None:
    m = esop_material.material()
    assert m["message"] is None and m["retrieved"]
    assert "Prudent Man Rule" in [s["title"] for s in m["sections"]]


def test_signed_out_and_flag_off(monkeypatch) -> None:
    client.cookies.clear()
    assert client.get("/governance/esop-material").status_code == 401
    client.cookies.set("demo_persona", "ellis")
    monkeypatch.setenv("FEATURE_BOARD_CYCLE", "false")
    assert client.get("/governance/esop-material").status_code == 404
