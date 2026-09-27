"""Development-only OpenML custody security regressions."""

from __future__ import annotations

import io
from pathlib import Path
from unittest.mock import patch

import pytest
import shutil


@pytest.fixture(autouse=True)
def cleanup_custody_security_scratch(tmp_path: Path):
    yield
    shutil.rmtree(tmp_path, ignore_errors=True)

from backend.automl.v6.gate6_custody import (
    OpenMLDevelopmentCustodyMaterializer,
    validate_openml_url,
)


@pytest.mark.parametrize("url", [
    "http://www.openml.org/data/1.arff",
    "https://example.org/data/1.arff",
    "https://www.openml.org.evil.test/data/1.arff",
    "https://user@www.openml.org/data/1.arff",
    "https://www.openml.org:444/data/1.arff",
    "https://www.openml.org/data/1.arff#fragment",
])
def test_untrusted_openml_url_refused(url: str) -> None:
    with pytest.raises(ValueError, match="OPENML_URL_FORBIDDEN"):
        validate_openml_url(url)


def test_off_host_metadata_url_refused_before_network(tmp_path: Path) -> None:
    custody = OpenMLDevelopmentCustodyMaterializer(tmp_path, min_free_disk_bytes=0)
    with patch("backend.automl.v6.gate6_custody.open_validated_openml_url") as opened:
        with pytest.raises(ValueError, match="OPENML_URL_FORBIDDEN"):
            custody.stream_download("https://attacker.test/data.arff", tmp_path / "data.arff", task_id=1)
        opened.assert_not_called()


def test_redirect_handler_refuses_redirect() -> None:
    from backend.automl.v6.gate6_custody import NoOpenMLRedirectHandler

    with pytest.raises(Exception):
        NoOpenMLRedirectHandler().redirect_request(
            request=None, fp=None, code=302, msg="Found", headers={},
            newurl="https://attacker.test/data.arff",
        )


def test_download_refuses_existing_file_and_symlink(tmp_path: Path) -> None:
    custody = OpenMLDevelopmentCustodyMaterializer(tmp_path, min_free_disk_bytes=0)
    target = tmp_path / "data.arff"
    target.write_bytes(b"old")
    with patch("backend.automl.v6.gate6_custody.open_validated_openml_url", return_value=io.BytesIO(b"new")) as opened:
        with pytest.raises(FileExistsError):
            custody.stream_download("https://www.openml.org/data.arff", target, task_id=1)
        opened.assert_not_called()
    assert target.read_bytes() == b"old"
    target.unlink()
    target.symlink_to(tmp_path / "elsewhere")
    with pytest.raises(ValueError, match="symlink"):
        custody.stream_download("https://www.openml.org/data.arff", target, task_id=1)


def test_corrupt_cache_is_preserved_and_refused(tmp_path: Path) -> None:
    custody = OpenMLDevelopmentCustodyMaterializer(tmp_path, min_free_disk_bytes=0)
    target = tmp_path / "data.arff"
    target.write_bytes(b"corrupt")
    with pytest.raises(ValueError, match="CUSTODY_CACHE_DIGEST_MISMATCH"):
        custody.get_or_download_file(
            "https://www.openml.org/data.arff", target, task_id=1,
            expected_md5="0" * 32,
        )
    assert target.read_bytes() == b"corrupt"
