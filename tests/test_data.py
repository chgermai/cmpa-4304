"""The real data file must validate against the Procedure model."""

from pathlib import Path

import pytest

from backend.models import Procedure
from backend.repository import load_procedures_file
from backend.validate import main

DATA_FILE = Path(__file__).resolve().parent.parent / "data" / "procedures.json"


def test_every_procedure_in_data_file_validates():
    procedures = load_procedures_file(DATA_FILE)
    assert procedures, "data file has no procedures"
    assert all(isinstance(p, Procedure) for p in procedures)


def test_ids_are_unique():
    ids = [p.id for p in load_procedures_file(DATA_FILE)]
    assert len(ids) == len(set(ids))


def test_validate_cli_reports_ok(capsys):
    assert main(["validate", str(DATA_FILE)]) == 0
    assert capsys.readouterr().out.startswith("OK: ")


@pytest.mark.parametrize(
    "content, expected",
    [("[{", "not valid JSON"), ('[{"id": "rb-01"}]', "Field required")],
)
def test_validate_cli_fails_on_bad_file(tmp_path, capsys, content, expected):
    bad = tmp_path / "bad.json"
    bad.write_text(content)
    assert main(["validate", str(bad)]) == 1
    assert expected in capsys.readouterr().err


def test_validate_cli_fails_on_missing_file(tmp_path, capsys):
    assert main(["validate", str(tmp_path / "nope.json")]) == 1
    assert "file not found" in capsys.readouterr().err
