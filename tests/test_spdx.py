"""The identifiers of the SPDX License List the package holds, and the script that derives
them (`tools/derive_spdx_ids.py`)."""

from __future__ import annotations

import hashlib
import importlib.util
import json
import os
from pathlib import Path

import pytest

from manuscript_guard import spdx

REPO = Path(__file__).resolve().parent.parent
SCRIPT = REPO / "tools" / "derive_spdx_ids.py"
DATA = REPO / "src" / "manuscript_guard" / "data" / "spdx_ids.txt"


@pytest.fixture(scope="module")
def derive():
    spec = importlib.util.spec_from_file_location("derive_spdx_ids", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _ids() -> list[str]:
    lines = DATA.read_text(encoding="utf-8").splitlines()
    return [line for line in lines if line and not line.startswith("#")]


def test_an_identifier_is_found_in_the_list_s_spelling_whatever_its_case() -> None:
    assert spdx.listed("mit") == spdx.listed("MIT") == spdx.listed(" Mit ") == "MIT"
    assert spdx.listed("cc-by-4.0") == "CC-BY-4.0"
    assert spdx.listed("gpl-3.0-OR-LATER") == "GPL-3.0-or-later"
    assert spdx.page("apache-2.0") == "https://spdx.org/licenses/Apache-2.0.html"
    # The other side: what the list does not hold is None, and its page is made as written.
    assert spdx.listed("LicenseRef-our-own") is None and spdx.listed("Mitt") is None
    assert spdx.page("Mitt") == "https://spdx.org/licenses/Mitt.html"


def test_the_committed_list_is_the_script_s(derive) -> None:
    """What can be held without the source: the file names its pinned source, is what
    `render` writes of its own identifiers, and holds no two that differ by case alone."""
    committed = DATA.read_text(encoding="utf-8")
    assert derive.SOURCE["sha256"] in committed and derive.SOURCE["tag"] in committed
    ids = _ids()
    assert derive.render(ids) == committed
    assert ids == sorted(set(ids), key=str.lower) and len(ids) > 600
    assert len({one.lower() for one in ids}) == len(ids)
    assert derive.TARGET.resolve() == DATA.resolve()


def test_the_list_is_what_the_script_derives_from_spdx_s_file(derive) -> None:
    """With the pinned licenses.json at hand, named in MANUSCRIPT_GUARD_SPDX: the committed
    list is the script's output, byte for byte. The source is not in the repository, so
    without it this is skipped, and the test above holds what can be held."""
    source = os.environ.get("MANUSCRIPT_GUARD_SPDX")
    if not source:
        pytest.skip("MANUSCRIPT_GUARD_SPDX does not name a copy of licenses.json")
    data = Path(source).read_bytes()
    assert hashlib.sha256(data).hexdigest() == derive.SOURCE["sha256"]
    derived = derive.render(derive.derive(json.loads(data.decode("utf-8"))))
    assert derived.encode("utf-8") == DATA.read_bytes()


def test_the_script_refuses_a_source_that_is_not_the_pinned_one(
    derive, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    source = tmp_path / "licenses.json"
    source.write_text(json.dumps({"licenses": [{"licenseId": "MIT"}]}), encoding="utf-8")
    target = tmp_path / "spdx_ids.txt"
    monkeypatch.setattr(derive, "TARGET", target)
    assert derive.main(["derive_spdx_ids.py", str(source)]) == 1
    assert "is not the pinned source" in capsys.readouterr().err and not target.exists()
    # The other side: the pinned one is written.
    digest = hashlib.sha256(source.read_bytes()).hexdigest()
    monkeypatch.setitem(derive.SOURCE, "sha256", digest)
    assert derive.main(["derive_spdx_ids.py", str(source)]) == 0
    assert target.read_text(encoding="utf-8").splitlines()[-1] == "MIT"


def test_two_identifiers_that_differ_by_case_alone_are_refused(derive) -> None:
    with pytest.raises(SystemExit, match="differ by case alone: mit"):
        derive.derive({"licenses": [{"licenseId": "MIT"}, {"licenseId": "mit"}]})
