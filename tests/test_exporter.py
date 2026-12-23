from __future__ import annotations

import io
import json
import zipfile
from datetime import datetime

import pytest

from app.models import Account
from app.security import SecurityManager
from app.services.exporter import ExportDelivery, _build_delivery_download, build_account_archive, build_delivery_archive_to_path
from app.time import CHINA_TIMEZONE


@pytest.fixture(params=[
    datetime(2026, 12, 23, 23, 10, 55, tzinfo=CHINA_TIMEZONE),
    datetime(2026, 12, 24, 0, 10, 54, tzinfo=CHINA_TIMEZONE),
])
def export_time(request, monkeypatch):
    timestamp = request.param
    monkeypatch.setattr(
        "app.services.exporter.china_now",
        lambda: timestamp,
    )
    return timestamp


def _assert_archive_timestamps(archive, timestamp):
    # ZIP modification times have two-second precision.
    expected = (*timestamp.timetuple()[:5], timestamp.second // 2 * 2)
    assert {entry.date_time for entry in archive.infolist()} == {expected}
    assert {entry.compress_type for entry in archive.infolist()} == {zipfile.ZIP_DEFLATED}


@pytest.mark.parametrize("streaming", [False, True])
def test_mixed_exports_include_one_credentials_summary_for_json_accounts(settings, tmp_path, export_time, streaming):
    security = SecurityManager(settings.credential_secret, settings.cdk_pepper)
    complete = Account(
        email="user+tag@example.com",
        password_encrypted=security.encrypt("测试!$password"),
        two_factor_encrypted=security.encrypt("JBSWY3DPEHPK3PXP"),
    )
    missing = Account(email="missing@example.com", password_encrypted=security.encrypt("password-only"))
    restricted = Account(
        email="restricted@example.com",
        password_encrypted=security.encrypt("restricted-password"),
        two_factor_encrypted=security.encrypt("restricted-2fa"),
    )
    deliveries = [
        ExportDelivery(complete, "json-2", "JSON2", "json", "[]", 2),
        ExportDelivery(restricted, "csv", "CSV", "csv", json.dumps(["email"]), 3),
        ExportDelivery(missing, "json-1", "JSON1", "json", "[]", 1),
        ExportDelivery(restricted, "txt", "TXT", "txt", json.dumps(["email"]), 4),
    ]
    if streaming:
        path = tmp_path / "accounts.zip"
        progress = []
        build_delivery_archive_to_path(
            deliveries, security, path, on_progress=lambda processed, total: progress.append((processed, total)),
        )
        assert progress == [(1, 4), (2, 4), (3, 4), (4, 4)]
        content = path.read_bytes()
    else:
        content, _, _ = _build_delivery_download(deliveries, security)

    with zipfile.ZipFile(io.BytesIO(content)) as archive:
        summaries = [name for name in archive.namelist() if name.endswith(".txt") and name.startswith("accounts_email_")]
        assert summaries == [f"accounts_email_password_2fa_{export_time.strftime('%Y%m%d_%H%M%S')}.txt"]
        assert archive.read(summaries[0]).decode("utf-8") == (
            "missing@example.com----password-only----\n"
            "user+tag@example.com----测试!$password----JBSWY3DPEHPK3PXP\n"
        )
        assert archive.read("accounts_CSV.csv").decode("utf-8-sig").splitlines() == [
            "email", "restricted@example.com",
        ]
        assert archive.read("accounts_TXT.txt") == b"restricted@example.com\n"
        _assert_archive_timestamps(archive, export_time)


@pytest.mark.parametrize("streaming", [False, True])
def test_non_json_exports_keep_configured_fields_without_credentials_summary(settings, tmp_path, export_time, streaming):
    security = SecurityManager(settings.credential_secret, settings.cdk_pepper)
    account = Account(
        email="person@example.com",
        password_encrypted=security.encrypt("password"),
        two_factor_encrypted=security.encrypt("two-factor"),
    )
    deliveries = [
        ExportDelivery(account, "csv", "CSV", "csv", json.dumps(["email"]), 0),
        ExportDelivery(account, "txt", "TXT", "txt", json.dumps(["email"]), 1),
    ]
    if streaming:
        path = tmp_path / "accounts.zip"
        build_delivery_archive_to_path(deliveries, security, path)
        content = path.read_bytes()
    else:
        content, _, _ = _build_delivery_download(deliveries, security)
    with zipfile.ZipFile(io.BytesIO(content)) as archive:
        assert archive.namelist() == ["accounts_CSV.csv", "accounts_TXT.txt"]
        _assert_archive_timestamps(archive, export_time)


def test_admin_archive_entries_use_china_time(settings, export_time):
    security = SecurityManager(settings.credential_secret, settings.cdk_pepper)
    content, filename, _ = build_account_archive([Account(email="person@example.com")], security)
    assert filename == f"accounts_{export_time.strftime('%Y%m%d_%H%M%S')}.zip"
    with zipfile.ZipFile(io.BytesIO(content)) as archive:
        assert len(archive.infolist()) == 3
        _assert_archive_timestamps(archive, export_time)
