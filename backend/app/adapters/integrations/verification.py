"""Re-verify each selected item at the configured authority on each transition."""

from __future__ import annotations

import hashlib
import hmac
import urllib.request
from datetime import date

from .compliance_guard import ComplianceGuardError, _NoRedirectHandler
from .qualification_lookup import QualificationLookupClient, QualificationLookupError


def _reject(reason):
    raise ComplianceGuardError(422, "incomplete_verification", reason)


def _identifier(value):
    return "".join(str(value or "").upper().split())


def _items(ctx, raw):
    location = ctx["locationId"]
    marks = ctx["requestedSeal"].upper()
    selected = set(ctx["standards"])
    items = []
    for entry in ctx["qualificationMatches"]:
        snap = entry.get("complianceSnapshot") or {}
        site = str(entry.get("locationId") or snap.get("locationId") or "").strip()
        if location and site and site != location:
            _reject("能力库地点与当前业务地点不同，请重新选择")
        obj, name = (str(entry.get(k) or "").strip() for k in ("objectName", "itemName"))
        if not all([location or site, obj, name]):
            _reject("缺少能力复验所需的地点、检测对象或参数")
        for code in entry.get("standards") or [entry.get("code")]:
            if code not in selected:
                _reject("所选参数与本次检测依据不一致")
            items.append(
                dict(
                    location_id=location or site,
                    object_name=obj,
                    item_name=name,
                    standard_code=code,
                    require_cma_seal="CMA" in marks,
                    require_cnas_seal="CNAS" in marks,
                )
            )
    if not items or {i["standard_code"] for i in items} != selected:
        _reject("缺少检测依据的参数级复验记录，请从能力库重新选择")
    if set(raw.get("manualCapabilityItems") or []) - {i["item_name"] for i in items}:
        _reject("手工参数缺少对应的能力证据")
    return items


def _verified(ctx, items, result):
    rows = result["results"]
    if result["asOf"] != ctx["businessDate"] or len(rows) != len(items):
        _reject("能力复验日期或结果数量不一致")
    verified = []
    for index, (query, row) in enumerate(zip(items, rows, strict=True)):
        if (
            row["index"] != index
            or row["locationId"] != query["location_id"]
            or _identifier(row["standardCode"]) != _identifier(query["standard_code"])
            or _identifier(row["objectName"]) != _identifier(query["object_name"])
            or _identifier(row["itemName"]) != _identifier(query["item_name"])
        ):
            _reject("能力复验结果与请求不一致")
        marks, notes, refs = [], [], {}
        for scheme, key in (("cnas", "cnasSealEligible"), ("cma", "cmaSealEligible")):
            evidence = row["schemes"].get(scheme)
            if row.get(key) is not True:
                continue
            if (
                not row.get("matched")
                or not evidence
                or not evidence.get("active")
                or not evidence.get("libraryId")
            ):
                _reject("复验结果缺少有效能力库依据")
            if ctx["isOnsiteTesting"] and not evidence.get("onsiteAllowed"):
                _reject("所选能力缺少现场检测授权")
            marks.append(scheme.upper())
            refs[scheme] = evidence
            notes.extend(
                evidence.get(k) for k in ("restrictionText", "note", "clausesRaw") if evidence.get(k)
            )
        verified.append(
            dict(
                code=query["standard_code"],
                objectName=row["objectName"],
                itemName=row["itemName"],
                locationId=row["locationId"],
                marks=marks,
                active=bool(row["matched"]),
                restrictionText="；".join(dict.fromkeys(notes + row.get("warnings", []))),
                reasons=row.get("reasons", []),
                schemes=refs,
            )
        )
    ctx.update(
        qualificationMatches=verified, catalogMeta=result.get("catalogMeta"), evidenceSource="server"
    )


def prepare_evaluation(ctx, report, config):
    raw = (report.detail or {}).get("rawSample") or {}
    ctx["checkInput"] = {k: v for k, v in ctx["checkInput"].items() if k in ("testDate", "testStartDate")}
    ctx["equipmentSnapshots"] = [
        {
            k: v
            for k, v in row.items()
            if k in ("id", "archiveNo", "name", "status", "longTerm", "validUntil", "planCalDate")
        }
        for row in ctx["equipmentSnapshots"]
    ]
    secret = str(config.get("SECRET_KEY") or config.get("COMPLIANCE_API_KEY") or "").encode()

    def alias(value):
        return hmac.new(secret, str(value).encode(), hashlib.sha256).hexdigest() if value else ""

    source_actors = dict(ctx["actors"])
    ctx["actors"] = {k: alias(v) for k, v in source_actors.items()}
    ctx["businessVersion"] = alias((ctx["reportNo"], ctx.get("workflowRound") or 0))
    host = urllib.parse.urlparse(str(config.get("COMPLIANCE_API_BASE_URL") or "")).hostname
    external = host not in {"127.0.0.1", "localhost", "::1"}
    requested = [dict(row) for row in ctx["equipmentSnapshots"]]
    if external:
        for key in ("reportNo", "department", "project"):
            ctx[key] = alias(ctx[key])
        for row in ctx["equipmentSnapshots"]:
            row["archiveNo"] = alias(row.get("archiveNo") or row.get("id"))
            row.pop("name", None)
    ctx["entrustNo"] = alias(ctx["entrustNo"])
    ctx["testLocation"] = alias(ctx["testLocation"])
    ctx["requireQualificationMatch"] = True
    if not any(x in ctx["requestedSeal"].upper() for x in ("CMA", "CNAS")):
        ctx["qualificationMatches"] = []
        return
    try:
        from .evidence import attach_evidence
        if not config.get("QUALIFICATION_API_BASE_URL"):
            ctx["qualificationMatches"] = []
            attach_evidence(ctx, report, config, source_actors, requested=requested, mask=alias if external else None)
            return
        business_day = ctx["checkInput"].get("testDate") or raw.get("sendDate") or raw.get("entrustDate")
        if not business_day:
            _reject("缺少业务日期，不能进行资质复验")
        try:
            ctx["businessDate"] = date.fromisoformat(str(business_day).strip()[:10]).isoformat()
        except ValueError:
            _reject("业务日期无效，请按实际日期核验")
        items = _items(ctx, raw)
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), _NoRedirectHandler()).open
        client = QualificationLookupClient.from_flask_config(config, opener=opener)
        result = client.verify(
            items=items, as_of=ctx["businessDate"], business_version=ctx["businessVersion"]
        )
        _verified(ctx, items, result)
        attach_evidence(ctx, report, config, source_actors, requested=requested, mask=alias if external else None)
    except (QualificationLookupError, KeyError, TypeError, AttributeError, ValueError, OSError) as exc:
        raise ComplianceGuardError(
            503, "verification_failed", "资质服务复验失败，请检查配置或所选能力"
        ) from exc
