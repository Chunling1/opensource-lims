"""Full platform authority follows enabled admin identity or direct company membership.

No grants are persisted: moving an ordinary account out of the company root
removes inherited authority on the next request.
"""

from .lab_identity import DEFAULT_LAB_NAME_CN, VALID_LAB_NAMES_CN

ROOT_DEPARTMENT_CODE = "ROOT"
ROOT_DEPARTMENT_NAME = DEFAULT_LAB_NAME_CN


def department_has_org_wide_scope(department):
    return bool(department and (
        department.code == ROOT_DEPARTMENT_CODE
        or department.name in VALID_LAB_NAMES_CN
    ))


def has_full_platform_authority(user):
    return bool(user and getattr(user, "enabled", False) and (
        str(getattr(user, "role_key", "") or "").strip() == "admin"
        or str(getattr(user, "account", "") or "").strip() == "admin"
        or department_has_org_wide_scope(getattr(user, "department", None))
    ))
