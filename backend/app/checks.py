"""Minimal OSS report check projection.

Open-LIMS OSS does not execute local CNAS/CMA three-library compliance or
equipment calibration-validity blocking. Detailed compliance evaluation belongs
to the optional external Compliance Guard service (Service 3).
"""

from __future__ import annotations

from .compliance import compliance_service_enabled
from .seal_requirements import requested_seal


def _mk(group: str, status: str, ctype: str, items: list[list[str]]) -> dict:
    return {"group": group, "status": status, "type": ctype, "items": items}


def compute_report_checks(report):
    """Return non-blocking informational check summary (checks, out_of_scope, note)."""
    detail = report.detail or {}
    ci = detail.get("checkInput")
    if not ci:
        static = detail.get("checks", [])
        if static:
            return static, False, ""
        return [
            _mk(
                "检测信息校验",
                "待录入",
                "info",
                [
                    ["提示", "检测人员尚未录入检测信息（标准/仪器/检测日期）"],
                    ["模式", "开源精简版仅检查基础必填项；如需 CNAS 合规核查请接入合规服务"],
                ],
            )
        ], False, ""

    standard = str(ci.get("standard") or "").strip() or "未填写"
    instrument = str(ci.get("instrument") or "").strip() or "未填写"
    test_date = str(ci.get("testDate") or "").strip() or "未填写"
    seal = requested_seal(detail) or "未指定"
    guard_label = "已接入外部合规核查服务" if compliance_service_enabled() else "开源核心已跳过本地合规核查"
    return [
        _mk(
            "检测信息摘要",
            "已记录",
            "success",
            [
                ["检测依据", standard],
                ["试验设备", instrument],
                ["检测日期", test_date],
                ["盖章要求", seal],
                ["合规模式", guard_label],
            ],
        )
    ], False, ""
