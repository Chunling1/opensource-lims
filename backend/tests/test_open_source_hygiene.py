"""Tests for Plan Section 14 Item 1 (C1/C4 hygiene, M5 asset/keyword hygiene & configurable path derivation)."""
from __future__ import annotations

import json
import zipfile
from pathlib import Path
from flask import Flask

from app import _production_masterdata_is_protected, esign_production, preview_fingerprint
from scripts.check_open_source_hygiene import (
    check_hardcoded_paths,
    check_license_consistency,
    check_office_metadata,
    check_sensitive_keywords,
)


def test_open_source_hygiene_checks_pass():
    assert check_hardcoded_paths() == []
    assert check_license_consistency() == []
    assert check_office_metadata() == []
    failures, _skipped = check_sensitive_keywords()
    assert failures == []


def test_allowlisted_file_rejects_new_hardcoded_path(tmp_path):
    target = tmp_path / "backend" / "app" / "docx_pdf.py"
    target.parent.mkdir(parents=True)
    target.write_text(
        'ALLOWED = r"C:\\Program Files\\LibreOffice\\program\\soffice.exe"\n'
        'BAD = "/opt/unexpected/custom.py"\n',
        encoding="utf-8",
    )
    failures = check_hardcoded_paths(repo_root=tmp_path)
    assert len(failures) == 1
    assert "backend/app/docx_pdf.py:2" in failures[0]


def test_allowlist_prefix_bypass_is_rejected(tmp_path):
    target = tmp_path / "backend" / "app" / "docx_pdf.py"
    target.parent.mkdir(parents=True)
    target.write_text(
        'BYPASS_WIN = r"C:\\Program Files\\LibreOffice\\program\\soffice.exe.d\\payload"\n'
        'BYPASS_OPT = "/opt/kingsoft/wps-office/office6/wps/../../../../srv/x"\n',
        encoding="utf-8",
    )
    failures = check_hardcoded_paths(repo_root=tmp_path)
    assert len(failures) == 2
    assert "backend/app/docx_pdf.py:1" in failures[0]
    assert "backend/app/docx_pdf.py:2" in failures[1]


def test_unix_user_and_service_paths_are_rejected(tmp_path):
    target = tmp_path / "backend" / "app" / "sample_mod.py"
    target.parent.mkdir(parents=True)
    target.write_text(
        'A = "/home/devuser/data"\n'
        'B = "/Users/alice/lims"\n'
        'C = "/srv/lims/files"\n'
        'D = "/var/lib/lims/db"\n',
        encoding="utf-8",
    )
    failures = check_hardcoded_paths(repo_root=tmp_path)
    assert len(failures) == 4


def test_drive_letter_forward_slash_and_url_exclusion(tmp_path):
    script = tmp_path / "scripts" / "sample.py"
    script.parent.mkdir(parents=True)
    script.write_text(
        'URL_OK = "https://example.com/path"\n'
        'SQLITE_OK = "sqlite:///instance/demo.db"\n'
        'BAD_SLASH = "D:/secret/data"\n',
        encoding="utf-8",
    )
    failures = check_hardcoded_paths(repo_root=tmp_path)
    assert len(failures) == 1
    assert "scripts/sample.py:3" in failures[0]


def test_license_negative_rule_rejects_apache_variants_and_contributing(tmp_path):
    (tmp_path / "LICENSE").write_text("Open-LIMS 非商业使用许可协议 v1.0\n", encoding="utf-8")
    (tmp_path / "CONTRIBUTING.md").write_text("License: Apache License 2.0\n", encoding="utf-8")
    doc = tmp_path / "docs" / "guide.md"
    doc.parent.mkdir(parents=True)
    doc.write_text(
        "本软件以 Apache-2.0 许可发布。\n"
        "（历史）2026-11-27 之前的早期提交使用 Apache-2.0。\n",
        encoding="utf-8",
    )
    failures = check_license_consistency(repo_root=tmp_path)
    assert len(failures) == 2
    assert any("CONTRIBUTING.md:1" in item for item in failures)
    assert any("docs/guide.md:1" in item for item in failures)


def test_office_metadata_check_rejects_non_openlims_properties(tmp_path):
    docx_path = tmp_path / "sample.docx"
    core_xml = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<cp:coreProperties xmlns:cp="http://schemas.openxmlformats.org/package/2006/metadata/core-properties"'
        ' xmlns:dc="http://purl.org/dc/elements/1.1/">'
        "<dc:title>Internal Title</dc:title>"
        "<dc:creator>Someone</dc:creator>"
        "</cp:coreProperties>"
    )
    app_xml = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<Properties xmlns="http://schemas.openxmlformats.org/officeDocument/2006/extended-properties">'
        "<Company>PrivateOrg</Company>"
        "</Properties>"
    )
    with zipfile.ZipFile(docx_path, "w") as zf:
        zf.writestr("[Content_Types].xml", "<Types/>")
        zf.writestr("docProps/core.xml", core_xml)
        zf.writestr("docProps/app.xml", app_xml)

    failures = check_office_metadata(repo_root=tmp_path)
    assert len(failures) == 3
    assert any("title='Internal Title'" in item for item in failures)
    assert any("creator='Someone'" in item for item in failures)
    assert any("Company='PrivateOrg'" in item for item in failures)


def test_sensitive_keywords_text_office_and_case_insensitive(monkeypatch, tmp_path):
    monkeypatch.delenv("OPENLIMS_SENSITIVE_TERMS_FILE", raising=False)
    monkeypatch.setenv("OPENLIMS_SENSITIVE_TERMS", "FOOCORP|示例敏感词甲|BARBIZ")

    bad_py = tmp_path / "backend" / "app" / "leak.py"
    bad_py.parent.mkdir(parents=True)
    bad_py.write_text('ORG = "foocorp"\nCN = "包含示例敏感词甲内容"\n', encoding="utf-8")

    bad_docx = tmp_path / "template.docx"
    with zipfile.ZipFile(bad_docx, "w") as zf:
        zf.writestr("[Content_Types].xml", "<Types/>")
        zf.writestr("word/document.xml", "<w:document><w:body><w:t>barbiz-001</w:t></w:body></w:document>")

    failures, skipped = check_sensitive_keywords(repo_root=tmp_path)
    assert skipped is False
    assert len(failures) == 3
    assert any("backend/app/leak.py:1 命中第 1 个敏感词" in item for item in failures)
    assert any("backend/app/leak.py:2 命中第 2 个敏感词" in item for item in failures)
    assert any("template.docx (word/document.xml) 命中第 3 个敏感词" in item for item in failures)
    # Must never leak the sensitive terms themselves in output
    joined = "\n".join(failures)
    assert "FOOCORP" not in joined and "foocorp" not in joined
    assert "示例敏感词甲" not in joined
    assert "BARBIZ" not in joined and "barbiz" not in joined


def test_sensitive_keywords_from_file_ignores_comments_and_blanks(monkeypatch, tmp_path):
    terms_file = tmp_path / "terms.txt"
    terms_file.write_text("# comment line\n\nFOOCORP\n  示例敏感词甲  \n", encoding="utf-8")
    monkeypatch.setenv("OPENLIMS_SENSITIVE_TERMS_FILE", str(terms_file))
    monkeypatch.delenv("OPENLIMS_SENSITIVE_TERMS", raising=False)

    repo = tmp_path / "repo"
    repo.mkdir()
    sample = repo / "note.txt"
    sample.write_text("hello 示例敏感词甲\n", encoding="utf-8")
    failures, skipped = check_sensitive_keywords(repo_root=repo)
    assert skipped is False
    assert failures == ["note.txt:1 命中第 2 个敏感词"]


def test_sensitive_keywords_bom_file_matches_first_term(monkeypatch, tmp_path):
    terms_file = tmp_path / "terms_bom.txt"
    terms_file.write_bytes("\ufeffFIRSTTERM\nSECONDTERM\n".encode("utf-8"))
    monkeypatch.setenv("OPENLIMS_SENSITIVE_TERMS_FILE", str(terms_file))
    monkeypatch.delenv("OPENLIMS_SENSITIVE_TERMS", raising=False)

    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / "sample.txt").write_text("contains FIRSTTERM here\n", encoding="utf-8")

    failures, skipped = check_sensitive_keywords(repo_root=repo)
    assert skipped is False
    assert failures == ["sample.txt:1 命中第 1 个敏感词"]


def test_sensitive_keywords_empty_or_blank_terms_treated_as_unconfigured(monkeypatch, tmp_path):
    # Case 1: Term file with only BOM, comments, and whitespace
    blank_file = tmp_path / "blank_terms.txt"
    blank_file.write_bytes("\ufeff# only comment\n   \n\t\n".encode("utf-8"))
    monkeypatch.setenv("OPENLIMS_SENSITIVE_TERMS_FILE", str(blank_file))
    monkeypatch.delenv("OPENLIMS_SENSITIVE_TERMS", raising=False)
    monkeypatch.delenv("CI", raising=False)

    failures, skipped = check_sensitive_keywords(repo_root=tmp_path)
    assert failures == []
    assert skipped is True

    monkeypatch.setenv("CI", "true")
    monkeypatch.delenv("GITHUB_EVENT_NAME", raising=False)
    ci_failures, ci_skipped = check_sensitive_keywords(repo_root=tmp_path)
    assert ci_skipped is False
    assert len(ci_failures) == 1
    assert "CI=true" in ci_failures[0]

    # Case 2: Inline env var with only pipes and whitespace
    monkeypatch.delenv("OPENLIMS_SENSITIVE_TERMS_FILE", raising=False)
    monkeypatch.setenv("OPENLIMS_SENSITIVE_TERMS", " |  | \t ")
    monkeypatch.delenv("CI", raising=False)

    failures2, skipped2 = check_sensitive_keywords(repo_root=tmp_path)
    assert failures2 == []
    assert skipped2 is True

    monkeypatch.setenv("CI", "true")
    ci_failures2, ci_skipped2 = check_sensitive_keywords(repo_root=tmp_path)
    assert ci_skipped2 is False
    assert len(ci_failures2) == 1
    assert "CI=true" in ci_failures2[0]


def test_sensitive_keywords_local_unconfigured_skips(monkeypatch, tmp_path):
    monkeypatch.delenv("OPENLIMS_SENSITIVE_TERMS_FILE", raising=False)
    monkeypatch.delenv("OPENLIMS_SENSITIVE_TERMS", raising=False)
    monkeypatch.delenv("CI", raising=False)

    failures, skipped = check_sensitive_keywords(repo_root=tmp_path)
    assert failures == []
    assert skipped is True


def test_sensitive_keywords_ci_unconfigured_fails_and_fork_pr_skips(monkeypatch, tmp_path):
    monkeypatch.delenv("OPENLIMS_SENSITIVE_TERMS_FILE", raising=False)
    monkeypatch.delenv("OPENLIMS_SENSITIVE_TERMS", raising=False)
    monkeypatch.setenv("CI", "true")
    monkeypatch.delenv("GITHUB_EVENT_NAME", raising=False)

    failures, skipped = check_sensitive_keywords(repo_root=tmp_path)
    assert skipped is False
    assert len(failures) == 1
    assert "CI=true" in failures[0]

    # Fork PR in CI should skip gracefully
    event_file = tmp_path / "event.json"
    event_file.write_text(
        json.dumps({"pull_request": {"head": {"repo": {"full_name": "forker/opensource-lims"}}}}),
        encoding="utf-8",
    )
    monkeypatch.setenv("GITHUB_EVENT_NAME", "pull_request")
    monkeypatch.setenv("GITHUB_REPOSITORY", "Chunling1/opensource-lims")
    monkeypatch.setenv("GITHUB_EVENT_PATH", str(event_file))
    fork_failures, fork_skipped = check_sensitive_keywords(repo_root=tmp_path)
    assert fork_failures == []
    assert fork_skipped is True


def test_esign_production_root_derives_from_env(monkeypatch, tmp_path):
    monkeypatch.delenv("ESIGN_PRODUCTION_ROOT", raising=False)
    monkeypatch.setenv("LIMS_HOME", str(tmp_path))
    assert esign_production._default_root() == tmp_path / "esign-production"

    explicit = tmp_path / "custom-esign"
    monkeypatch.setenv("ESIGN_PRODUCTION_ROOT", str(explicit))
    assert esign_production._default_root() == explicit


def test_preview_fingerprint_runtime_derives_from_env(monkeypatch, tmp_path):
    monkeypatch.delenv("LIMS_WPS_RUNTIME_DIR", raising=False)
    monkeypatch.delenv("LIMS_HOME", raising=False)
    assert preview_fingerprint._default_runtime_files() == ()

    monkeypatch.setenv("LIMS_HOME", str(tmp_path))
    assert preview_fingerprint._default_runtime_files() == (
        str(tmp_path / "wps_server.py"),
        str(tmp_path / "wps_convert_once.py"),
    )


def test_protected_masterdata_uses_configured_data_dir(monkeypatch, tmp_path):
    monkeypatch.delenv("MASTER_DATA_PROTECTED", raising=False)
    monkeypatch.delenv("LIMS_PROTECTED_DATA_DIR", raising=False)
    monkeypatch.setenv("LIMS_HOME", str(tmp_path))
    data_db = Path(tmp_path) / "data" / "inspection.db"
    app = Flask(__name__)
    app.config["SQLALCHEMY_DATABASE_URI"] = f"sqlite:///{data_db.as_posix()}"
    assert _production_masterdata_is_protected(app) is True
