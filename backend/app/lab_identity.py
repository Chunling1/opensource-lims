"""Centralized default example laboratory identity constants.

Deployment instances may override these via ``OPENLIMS_LAB_NAME_CN`` and
``OPENLIMS_LAB_NAME_EN``. Legacy aliases remain recognized for seal/header
layout matching and backward-compatible organization validation.
"""
import os

DEFAULT_LAB_NAME_CN = (os.environ.get("OPENLIMS_LAB_NAME_CN") or "").strip() or "开源示例检测实验室"
DEFAULT_LAB_NAME_EN = (os.environ.get("OPENLIMS_LAB_NAME_EN") or "").strip() or "Open-LIMS Example Testing Lab"

LEGACY_LAB_NAME_ALIASES_CN = ("示例检测机构", "示例检测科技有限公司")
LEGACY_LAB_NAME_ALIASES_EN = ("Example Testing Lab Co., Ltd.",)

VALID_LAB_NAMES_CN = (DEFAULT_LAB_NAME_CN, *LEGACY_LAB_NAME_ALIASES_CN)
ALL_LAB_NAMES = (
    DEFAULT_LAB_NAME_CN,
    *LEGACY_LAB_NAME_ALIASES_CN,
    DEFAULT_LAB_NAME_EN,
    *LEGACY_LAB_NAME_ALIASES_EN,
)
