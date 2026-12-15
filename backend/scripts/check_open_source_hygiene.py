"""Open-source hygiene and boundary checks for CI (Plan Section 2.3 C1/C4, M5 & Section 4.7).

Zero third-party dependencies so it can run directly in CI before or alongside pytest.
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]

# Per-file exact-string allowlist for OS default software/font install path probes
# (to be consolidated into platform_adapters/converter & platform_adapters/fonts in P1).
HARDCODED_PATH_ALLOWLIST: dict[str, set[str]] = {
    "backend/app/docx_pdf.py": {
        "/opt/kingsoft/wps-office/office6/wps",
        r"C:\Program Files\LibreOffice\program\soffice.exe",
        r"C:\Program Files (x86)\Kingsoft\WPS Office\ksolaunch.exe",
    },
    "backend/app/user_signatures.py": {
        r"C:\Windows\Fonts\simkai.ttf",
        r"C:\Windows\Fonts\STXINGKA.TTF",
        r"C:\Windows\Fonts\msyh.ttc",
    },
    "backend/app/vendor_docparser_20260911/pdf_helper.py": {
        r"C:\Windows\Fonts\simsun.ttc",
        r"C:\Windows\Fonts\msyh.ttc",
        r"C:\Windows\Fonts\times.ttf",
        r"C:\Windows\Fonts\arial.ttf",
    },
}

# Container-internal paths explicitly allowed in Dockerfiles (exact path match).
CONTAINER_PATH_ALLOWLIST: dict[str, set[str]] = {
    "backend/Dockerfile.dm": {
        "/opt/lims/app",
        "/opt/lims/app/",
    },
}

SELF_SCRIPT_REL = "backend/scripts/check_open_source_hygiene.py"
SELF_TEST_REL = "backend/tests/test_open_source_hygiene.py"

# Quoted strings (single or double) or whitespace-delimited tokens.
QUOTED_LITERAL_RE = re.compile(r"""(?:r|u|b|f|rf|fr|rb|br)?(['"])((?:\\.|(?!\1).)*)\1""", re.IGNORECASE)

# Path patterns: Unix system/user roots and Windows drive paths (excluding URLs like https:// or sqlite:///).
UNIX_HARDCODED_PATH_RE = re.compile(r"(?:^|(?<=[\s=(\[,:]))(?:/opt/|/home/|/Users/|/srv/|/var/lib/)[^\s\"'`,;)\]]*")
DRIVE_HARDCODED_PATH_RE = re.compile(r"(?<![A-Za-z0-9_:/])[A-Z]:(?:\\|/(?!/))[^\s\"'`,;)\]]*")

APACHE_MENTION_RE = re.compile(r"\bApache(?:-2\.0|\s+License(?:\s+2\.0)?)\b", re.IGNORECASE)
HISTORICAL_LICENSE_MARKER_RE = re.compile(
    r"（历史）|\(历史\)|2026-11-27\s*之前|2026-11-27\s*起已变更|早期(?:历史|初始)提交"
)

# M5: Office metadata fields that must be empty or "Open-LIMS"
OFFICE_CORE_FIELDS = {"title", "subject", "creator", "lastModifiedBy", "keywords", "description"}
OFFICE_APP_FIELDS = {"Company", "Manager"}
OFFICE_ALLOWED_META_VALUES = {"", "Open-LIMS"}

SENSITIVE_TERMS_FILE_ENV = "OPENLIMS_SENSITIVE_TERMS_FILE"
SENSITIVE_TERMS_ENV = "OPENLIMS_SENSITIVE_TERMS"

IGNORED_DIRS = {".git", ".venv", "venv", "node_modules", "dist", "test-results", "__pycache__", ".pytest_cache"}
BINARY_EXTENSIONS = {
    ".png", ".jpg", ".jpeg", ".gif", ".ico", ".webp", ".bmp",
    ".ttf", ".ttc", ".otf", ".woff", ".woff2", ".eot",
    ".pdf", ".zip", ".gz", ".tar", ".7z", ".exe", ".dll", ".so", ".pyc", ".db", ".sqlite",
}


def load_sensitive_terms() -> list[str]:
    """Load sensitive terms from external env sources (file first, then pipe-delimited env var).

    No real sensitive terms are stored in the repository.
    """
    file_env = os.environ.get(SENSITIVE_TERMS_FILE_ENV, "").strip()
    if file_env:
        terms_path = Path(file_env)
        if not terms_path.is_file():
            raise FileNotFoundError(f"{SENSITIVE_TERMS_FILE_ENV} does not exist")
        terms: list[str] = []
        for raw_line in terms_path.read_text(encoding="utf-8-sig").splitlines():
            line = raw_line.strip()
            if not line or line.startswith("#"):
                continue
            terms.append(line)
        return terms

    inline_env = os.environ.get(SENSITIVE_TERMS_ENV, "").strip()
    if inline_env:
        return [part.strip() for part in inline_env.split("|") if part.strip()]

    return []


def is_ci_environment() -> bool:
    return os.environ.get("CI", "").strip().lower() == "true"


def is_fork_pr() -> bool:
    """Return True when running in GitHub Actions on a pull_request from a fork repository."""
    if os.environ.get("GITHUB_EVENT_NAME", "").strip() != "pull_request":
        return False
    base_repo = os.environ.get("GITHUB_REPOSITORY", "").strip()
    event_path = os.environ.get("GITHUB_EVENT_PATH", "").strip()
    if event_path and base_repo:
        try:
            payload = json.loads(Path(event_path).read_text(encoding="utf-8"))
            head_repo = (
                ((payload.get("pull_request") or {}).get("head") or {}).get("repo") or {}
            ).get("full_name", "")
            if head_repo and head_repo.lower() != base_repo.lower():
                return True
        except Exception:
            return False
    return False


def _iter_repo_files(repo_root: Path) -> list[Path]:
    """Enumerate tracked files when inside a git repo, or walk non-ignored files in a temp fixture."""
    if (repo_root / ".git").exists():
        try:
            proc = subprocess.run(
                ["git", "ls-files"],
                cwd=repo_root,
                check=True,
                capture_output=True,
                text=True,
                encoding="utf-8",
            )
            paths = []
            for rel in sorted(proc.stdout.splitlines()):
                rel = rel.strip()
                if not rel:
                    continue
                p = repo_root / rel
                if p.is_file():
                    paths.append(p)
            return paths
        except Exception:
            pass
    results: list[Path] = []
    for p in sorted(repo_root.rglob("*")):
        if not p.is_file():
            continue
        rel_parts = p.relative_to(repo_root).parts
        if any(part in IGNORED_DIRS for part in rel_parts):
            continue
        results.append(p)
    return results


def _iter_path_scan_files(repo_root: Path) -> list[Path]:
    files: list[Path] = []
    for base in (
        repo_root / "backend" / "app",
        repo_root / "backend" / "scripts",
        repo_root / "scripts",
        repo_root / "backend" / "config_profiles",
    ):
        if base.is_dir():
            files.extend(sorted(base.rglob("*.py")))
    backend_dir = repo_root / "backend"
    if backend_dir.is_dir():
        files.extend(sorted(backend_dir.glob("config*.py")))
        dockerfile_dm = backend_dir / "Dockerfile.dm"
        if dockerfile_dm.is_file():
            files.append(dockerfile_dm)
    seen: set[Path] = set()
    unique: list[Path] = []
    for path in files:
        if path not in seen:
            seen.add(path)
            unique.append(path)
    return unique


def _extract_path_candidates(line: str) -> list[tuple[str, str]]:
    """Extract full path candidates from quoted literals first, then unquoted segments.

    Each returned item is (label, full_candidate_string) so allowlist comparison
    uses strict full-string equality rather than prefix stripping.
    """
    candidates: list[tuple[str, str]] = []
    covered_spans: list[tuple[int, int]] = []

    for m in QUOTED_LITERAL_RE.finditer(line):
        covered_spans.append(m.span())
        raw_value = m.group(2)
        # Normalize Python escaped backslashes (e.g. "C:\\Windows\\..." -> "C:\Windows\...")
        normalized = raw_value.replace("\\\\", "\\")
        if UNIX_HARDCODED_PATH_RE.search(normalized):
            candidates.append(("hardcoded Unix path", normalized))
        elif DRIVE_HARDCODED_PATH_RE.search(normalized):
            candidates.append(("hardcoded drive path", normalized))

    # Build unquoted text by blanking out quoted spans so we also catch Dockerfile/comment paths.
    chars = list(line)
    for start, end in covered_spans:
        for i in range(start, end):
            chars[i] = " "
    unquoted = "".join(chars)

    for m in UNIX_HARDCODED_PATH_RE.finditer(unquoted):
        candidates.append(("hardcoded Unix path", m.group(0)))
    for m in DRIVE_HARDCODED_PATH_RE.finditer(unquoted):
        candidates.append(("hardcoded drive path", m.group(0)))

    return candidates


def check_hardcoded_paths(repo_root: Path = REPO_ROOT) -> list[str]:
    failures: list[str] = []
    for path in _iter_path_scan_files(repo_root):
        rel = path.relative_to(repo_root).as_posix()
        if rel == SELF_SCRIPT_REL:
            continue
        allowed = set(HARDCODED_PATH_ALLOWLIST.get(rel, ())) | set(
            CONTAINER_PATH_ALLOWLIST.get(rel, ())
        )
        text = path.read_text(encoding="utf-8", errors="replace")
        for lineno, line in enumerate(text.splitlines(), start=1):
            for label, candidate in _extract_path_candidates(line):
                if candidate in allowed:
                    continue
                failures.append(
                    f"{rel}:{lineno} contains {label} ({candidate!r}): {line.strip()}"
                )
    return failures


def _iter_license_doc_files(repo_root: Path) -> list[Path]:
    docs: list[Path] = []
    for rel in ("README.md", "CHANGELOG.md", "CONTRIBUTING.md", "SECURITY.md"):
        p = repo_root / rel
        if p.is_file():
            docs.append(p)
    docs_dir = repo_root / "docs"
    if docs_dir.is_dir():
        docs.extend(sorted(docs_dir.rglob("*.md")))
    frontend_dir = repo_root / "frontend"
    if frontend_dir.is_dir():
        for md in sorted(frontend_dir.rglob("*.md")):
            rel_parts = md.relative_to(frontend_dir).parts
            if any(part in {"node_modules", "vendor", "dist", "test-results"} for part in rel_parts):
                continue
            docs.append(md)
    return docs


def check_license_consistency(repo_root: Path = REPO_ROOT) -> list[str]:
    failures: list[str] = []
    license_path = repo_root / "LICENSE"
    if not license_path.is_file():
        failures.append("LICENSE file is missing")
    else:
        license_text = license_path.read_text(encoding="utf-8")
        if "Open-LIMS 非商业使用许可协议 v1.0" not in license_text:
            failures.append("LICENSE missing expected license header")

    for rel in ("docs/implementation.md", "CHANGELOG.md"):
        doc_path = repo_root / rel
        if not doc_path.is_file():
            continue
        text = doc_path.read_text(encoding="utf-8")
        if "2026-11-27" not in text or "Open-LIMS 非商业使用许可协议" not in text:
            failures.append(
                f"{rel} must state the 2026-11-27 license transition to Open-LIMS 非商业使用许可协议"
            )

    for doc_path in _iter_license_doc_files(repo_root):
        rel = doc_path.relative_to(repo_root).as_posix()
        text = doc_path.read_text(encoding="utf-8", errors="replace")
        for lineno, line in enumerate(text.splitlines(), start=1):
            if not APACHE_MENTION_RE.search(line):
                continue
            if HISTORICAL_LICENSE_MARKER_RE.search(line):
                continue
            failures.append(
                f"{rel}:{lineno} mentions Apache license without explicit historical marker: {line.strip()}"
            )
    return failures


def _xml_local_name(tag: str) -> str:
    return tag.rsplit("}", 1)[-1] if "}" in tag else tag


def check_office_metadata(repo_root: Path = REPO_ROOT) -> list[str]:
    """Ensure all tracked .docx/.xlsx docProps metadata fields are empty or 'Open-LIMS'."""
    failures: list[str] = []
    for path in _iter_repo_files(repo_root):
        if path.suffix.lower() not in {".docx", ".xlsx"}:
            continue
        rel = path.relative_to(repo_root).as_posix()
        try:
            with zipfile.ZipFile(path, "r") as zf:
                for part_name, fields in (
                    ("docProps/core.xml", OFFICE_CORE_FIELDS),
                    ("docProps/app.xml", OFFICE_APP_FIELDS),
                ):
                    if part_name not in zf.namelist():
                        continue
                    root = ET.fromstring(zf.read(part_name))
                    for elem in list(root):
                        name = _xml_local_name(elem.tag)
                        if name not in fields:
                            continue
                        val = (elem.text or "").strip()
                        if val not in OFFICE_ALLOWED_META_VALUES:
                            failures.append(
                                f"{rel} ({part_name}) has disallowed metadata {name}={val!r} (must be empty or 'Open-LIMS')"
                            )
        except Exception as exc:
            failures.append(f"{rel}: failed to inspect Office metadata: {exc}")
    return failures


def check_sensitive_keywords(repo_root: Path = REPO_ROOT) -> tuple[list[str], bool]:
    """Check all text files and Office XML parts against externally supplied sensitive terms.

    Returns (failures, skipped). Never outputs term contents or matched line text.
    """
    try:
        terms = load_sensitive_terms()
    except FileNotFoundError as exc:
        return ([f"sensitive term file error: {exc}"], False)

    if not terms:
        if is_ci_environment() and not is_fork_pr():
            return (
                [
                    "CI=true requires OPENLIMS_SENSITIVE_TERMS_FILE or OPENLIMS_SENSITIVE_TERMS to be configured"
                ],
                False,
            )
        return ([], True)

    compiled = [(idx, re.compile(re.escape(term), re.IGNORECASE)) for idx, term in enumerate(terms, start=1)]
    failures: list[str] = []
    for path in _iter_repo_files(repo_root):
        rel = path.relative_to(repo_root).as_posix()
        ext = path.suffix.lower()
        if ext in {".docx", ".xlsx"}:
            try:
                with zipfile.ZipFile(path, "r") as zf:
                    for member in zf.namelist():
                        if not member.lower().endswith(".xml"):
                            continue
                        xml_text = zf.read(member).decode("utf-8", errors="ignore")
                        for idx, pat in compiled:
                            if pat.search(xml_text):
                                failures.append(f"{rel} ({member}) 命中第 {idx} 个敏感词")
            except Exception as exc:
                failures.append(f"{rel}: failed to scan Office XML: {exc}")
            continue
        if ext in BINARY_EXTENSIONS:
            continue
        text = path.read_text(encoding="utf-8", errors="replace")
        for lineno, line in enumerate(text.splitlines(), start=1):
            for idx, pat in compiled:
                if pat.search(line):
                    failures.append(f"{rel}:{lineno} 命中第 {idx} 个敏感词")
    return (failures, False)


def main() -> int:
    kw_failures, kw_skipped = check_sensitive_keywords()
    failures = [
        *check_hardcoded_paths(),
        *check_license_consistency(),
        *check_office_metadata(),
        *kw_failures,
    ]
    if failures:
        print("FAIL: Open-source hygiene check failed:", file=sys.stderr)
        for item in failures:
            print(f"  - {item}", file=sys.stderr)
        return 1
    if kw_skipped:
        print("SKIP: sensitive term list not configured")
        print(
            "PASS: Open-source hygiene check passed (paths, license, and office metadata verified; sensitive terms skipped)."
        )
        return 0
    print(
        "PASS: Open-source hygiene check passed (paths, license, office metadata, and sensitive keywords verified)."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
