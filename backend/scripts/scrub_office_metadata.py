#!/usr/bin/env python3
"""Scrub sensitive metadata from tracked Office (.docx/.xlsx) files.

Only modifies docProps/core.xml and docProps/app.xml:
  - core.xml: title, subject, creator, lastModifiedBy, keywords, description
  - app.xml: Company, Manager

Guarantees:
  - Every zip part outside docProps/* is byte-for-byte identical (SHA-256 verified).
  - Zip member order and compress_type are preserved, with [Content_Types].xml first.
  - Prints a full before/after SHA-256 comparison table and exits non-zero on any mismatch.
"""

from __future__ import annotations

import hashlib
import os
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]

CORE_CLEAR_TAGS = {"title", "subject", "lastModifiedBy", "keywords", "description"}
CORE_OPENLIMS_TAGS = {"creator"}
APP_CLEAR_TAGS = {"Manager"}
APP_OPENLIMS_TAGS = {"Company"}

# Preserve standard OOXML namespace prefixes so XML output stays clean and compatible.
XML_NAMESPACES = {
    "cp": "http://schemas.openxmlformats.org/package/2006/metadata/core-properties",
    "dc": "http://purl.org/dc/elements/1.1/",
    "dcterms": "http://purl.org/dc/terms/",
    "dcmitype": "http://purl.org/dc/dcmitype/",
    "xsi": "http://www.w3.org/2001/XMLSchema-instance",
    "ep": "http://schemas.openxmlformats.org/officeDocument/2006/extended-properties",
    "vt": "http://schemas.openxmlformats.org/officeDocument/2006/docPropsVTypes",
}
for _prefix, _uri in XML_NAMESPACES.items():
    if _prefix != "ep":
        ET.register_namespace(_prefix, _uri)


def _local_name(tag: str) -> str:
    return tag.rsplit("}", 1)[-1] if "}" in tag else tag


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _scrub_core_xml(raw: bytes) -> bytes:
    root = ET.fromstring(raw)
    for elem in list(root):
        name = _local_name(elem.tag)
        if name in CORE_CLEAR_TAGS:
            elem.text = ""
        elif name in CORE_OPENLIMS_TAGS:
            elem.text = "Open-LIMS"
    return ET.tostring(root, encoding="utf-8", xml_declaration=True)


def _scrub_app_xml(raw: bytes) -> bytes:
    # Register default namespace for extended-properties when serializing app.xml
    ET.register_namespace(
        "", "http://schemas.openxmlformats.org/officeDocument/2006/extended-properties"
    )
    root = ET.fromstring(raw)
    for elem in list(root):
        name = _local_name(elem.tag)
        if name in APP_CLEAR_TAGS:
            elem.text = ""
        elif name in APP_OPENLIMS_TAGS:
            elem.text = "Open-LIMS"
    return ET.tostring(root, encoding="utf-8", xml_declaration=True)


def _discover_office_files(repo_root: Path) -> list[Path]:
    result = subprocess.run(
        ["git", "ls-files"],
        cwd=repo_root,
        check=True,
        capture_output=True,
        text=True,
        encoding="utf-8",
    )
    files: list[Path] = []
    for rel in sorted(result.stdout.splitlines()):
        rel = rel.strip()
        if rel.lower().endswith((".docx", ".xlsx")):
            path = repo_root / rel
            if path.is_file():
                files.append(path)
    return files


def scrub_office_file(path: Path) -> tuple[int, str, str, bool]:
    """Scrub docProps/core.xml and docProps/app.xml in place.

    Returns (non_docprops_count, combined_before_sha, combined_after_sha, all_match).
    """
    before_hashes: dict[str, str] = {}
    entries: list[tuple[zipfile.ZipInfo, bytes]] = []

    with zipfile.ZipFile(path, "r") as zin:
        infos = zin.infolist()
        # Ensure [Content_Types].xml is first while preserving relative order of all other parts.
        ct_infos = [i for i in infos if i.filename == "[Content_Types].xml"]
        other_infos = [i for i in infos if i.filename != "[Content_Types].xml"]
        ordered_infos = ct_infos + other_infos

        for info in ordered_infos:
            data = zin.read(info.filename)
            if not info.filename.startswith("docProps/"):
                before_hashes[info.filename] = _sha256(data)
            if info.filename == "docProps/core.xml":
                data = _scrub_core_xml(data)
            elif info.filename == "docProps/app.xml":
                data = _scrub_app_xml(data)
            entries.append((info, data))

    fd, tmp_name = tempfile.mkstemp(prefix=".scrub_", suffix=path.suffix, dir=path.parent)
    os.close(fd)
    tmp_path = Path(tmp_name)
    try:
        with zipfile.ZipFile(tmp_path, "w") as zout:
            for orig_info, data in entries:
                new_info = zipfile.ZipInfo(
                    filename=orig_info.filename,
                    date_time=orig_info.date_time,
                )
                new_info.compress_type = orig_info.compress_type
                new_info.external_attr = orig_info.external_attr
                new_info.internal_attr = orig_info.internal_attr
                new_info.create_system = orig_info.create_system
                new_info.flag_bits = orig_info.flag_bits & ~0x08  # no data descriptor
                zout.writestr(new_info, data, compress_type=orig_info.compress_type)

        # Verify repacked file before replacing original
        after_hashes: dict[str, str] = {}
        with zipfile.ZipFile(tmp_path, "r") as zverify:
            verify_names = zverify.namelist()
            if not verify_names or verify_names[0] != "[Content_Types].xml":
                raise RuntimeError(
                    f"{path}: first zip entry is {verify_names[:1]}, expected [Content_Types].xml"
                )
            for name in verify_names:
                if not name.startswith("docProps/"):
                    after_hashes[name] = _sha256(zverify.read(name))

        if before_hashes != after_hashes:
            mismatches = [
                k
                for k in sorted(set(before_hashes) | set(after_hashes))
                if before_hashes.get(k) != after_hashes.get(k)
            ]
            raise RuntimeError(f"{path}: non-docProps SHA-256 mismatch: {mismatches}")

        os.replace(tmp_path, path)
    finally:
        if tmp_path.exists():
            tmp_path.unlink()

    before_combined = _sha256(
        "\n".join(f"{k}:{v}" for k, v in sorted(before_hashes.items())).encode("utf-8")
    )[:16]
    after_combined = _sha256(
        "\n".join(f"{k}:{v}" for k, v in sorted(after_hashes.items())).encode("utf-8")
    )[:16]
    return len(before_hashes), before_combined, after_combined, (before_hashes == after_hashes)


def main() -> int:
    files = _discover_office_files(REPO_ROOT)
    if not files:
        print("No Office files found.")
        return 1

    print("| 文件 | 非 docProps 部件数 | 改前聚合 SHA-256(前16位) | 改后聚合 SHA-256(前16位) | 校验 |")
    print("|---|---:|---|---|---|")
    all_ok = True
    for path in files:
        rel = path.relative_to(REPO_ROOT).as_posix()
        try:
            count, b_sha, a_sha, ok = scrub_office_file(path)
        except Exception as exc:
            print(f"| `{rel}` | - | - | - | FAIL: {exc} |")
            all_ok = False
            continue
        status = "MATCH" if ok else "MISMATCH"
        if not ok:
            all_ok = False
        print(f"| `{rel}` | {count} | `{b_sha}` | `{a_sha}` | {status} |")

    print(f"\nTotal Office files scrubbed: {len(files)} | Status: {'PASS' if all_ok else 'FAIL'}")
    return 0 if all_ok else 1


if __name__ == "__main__":
    sys.exit(main())
