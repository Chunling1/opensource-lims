"""Lightweight report scope metadata (local compliance checks stripped)."""
import hashlib
import json

from .preflight_reads import reuse_existing_preflight_reads
from .seal_requirements import requested_seal

VERSION = 'oss-slim-v1'


def report_seal(detail):
    resolution = detail.get('complianceResolution') or {}
    if 'finalSeal' in resolution:
        return str(resolution['finalSeal'] or '')
    review = detail.get('contractReview') or {}
    if review.get('sealRequirement'):
        return str(review['sealRequirement'])
    raw = detail.get('rawSample') or {}
    if raw.get('seal'):
        return str(raw['seal'])
    for source in (review, detail.get('sampleConfiguration') or {}):
        if 'requiredCma' in source or 'requiredCnas' in source:
            return '+'.join(m for k, m in [('requiredCma', 'CMA'), ('requiredCnas', 'CNAS')] if source.get(k))
    for section in detail.get('summary') or []:
        if section.get('title') == '委托信息':
            for field in section.get('fields') or []:
                if len(field) > 1 and field[0] == '盖章要求':
                    return str(field[1] or '')
    return str((detail.get('checkInput') or {}).get('seal') or '')


def standards_for(detail):
    from .report_standard_selection import standards_for_authorization
    return standards_for_authorization(detail)


@reuse_existing_preflight_reads
def assess_scope(report):
    """Lightweight OSS pass-through (external Compliance Guard evaluates full scope)."""
    d = report.detail or {}
    standards = standards_for(d)
    seal = report_seal(d)
    standard_rows = [
        {'standard': code, 'valid': True, 'reasons': [], 'marks': [], 'singleList': False}
        for code in standards
    ]
    fingerprint = hashlib.sha256(json.dumps({
        'mode': 'oss-passthrough',
        'department': report.department,
        'standards': standards,
        'seal': seal,
    }, ensure_ascii=False, sort_keys=True, default=str).encode()).hexdigest()
    return {
        'state': 'not_evaluated',
        'computedState': 'not_evaluated',
        'outOfScope': False,
        'note': '',
        'rows': [],
        'standardRows': standard_rows,
        'fingerprint': fingerprint,
        'reviewApplied': False,
        'reviewStale': False,
        'review': {},
        'seal': seal,
        'requestedSeal': requested_seal(d),
    }


def scope_projection(report):
    from flask import g, has_request_context
    if not has_request_context():
        return assess_scope(report)
    cache = getattr(g, '_report_scope_display', None)
    if cache is None:
        cache = {}
        g._report_scope_display = cache
    key = (report.id, json.dumps(report.detail or {}, sort_keys=True, default=str), report.department, report.template)
    if key not in cache:
        cache[key] = assess_scope(report)
    return cache[key]
