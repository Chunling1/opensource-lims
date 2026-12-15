"""Minimal typed business values for document-form providers, independent of print defaults."""

from .docparser_field_only import entrust_context, report_context, section_field, text
from .document_field_projection import test_dates, test_items
from .report_date_display import report_date

SHARED = frozenset(
    """
    EntrustNo Client SampleName SampleNo Model Serial Manufacturer Quantity Basis Criteria
    ClientAddress Category Items EntrustDate SubmissionDate ManufacturingDate Remark
    ProjectName ProjectAddress TrademarkText
""".split()
)
ALLOWED = {
    "entrust": SHARED
    | frozenset(
        """
        Consignor ConsignorPhone ReportQuantity SampleHandling Appearance ReportDate
        ClientPhone ClientZip DeliveryMethod
    """.split()
    ),
    "report": SHARED
    | frozenset(
        """
        ReportNo EngineeringName InspectedUnit Place TestDate SampleArrivalDate SamplingDate
        SamplingUnit SamplingPlace Sampler SamplingQuantity SampleGrade SealingCondition
        TaskSource SampleCondition Conclusion Temperature Humidity Pressure CalibrationDate
        TestStartDate TestEndDate SamplingBase Instruments Result
    """.split()
    ),
}


def _items(report, detail, raw, *, order):
    from .blueprints.technical_subprojects import report_item_text

    saved = raw.get("commissionText")
    if order and isinstance(saved, dict) and isinstance(saved.get("items"), str):
        return text(saved["items"])
    check = detail.get("checkInput") or {}
    separator = check.get("itemsSeparator") if not order else None
    names = raw.get("projectList")
    if not isinstance(names, list) or not names:
        names = raw.get("testItems")
    if separator is not None and not isinstance(separator, str):
        raise ValueError("检测项目分隔符应为文本")
    parts = [text(item) for item in names] if isinstance(names, list) else None
    if parts is not None:
        names = "、".join(filter(None, parts))
    if names is None and report is not None:
        names = section_field(report, "实验信息", "检测项目", "检验项目")
    # Keep the existing order of certified and manual items. The catalogue's
    # project name is not evidence for which parameters were actually selected.
    if raw.get("testItemOrder"):
        values = test_items(detail, text(names), separator=separator)
    else:
        items = parts if parts is not None else [text(names)]
        manual = raw.get("manualCapabilityItems")
        if isinstance(manual, list):
            items.extend(text(v) for v in manual)
        values = ("、" if separator is None else separator).join(dict.fromkeys(filter(None, items)))
    return values if order else report_item_text(report, values)


def _source(record, key, fallback=""):
    return text(record[key]) if key in record else text(fallback)


def project(kind, target, sample, requested):
    from .sample_entrust import sample_entrust_object

    order = kind == "entrust"
    report = sample if order else target
    detail = (report.detail or {}) if report is not None else {}
    raw = detail.get("rawSample") or {}
    if order:
        form = sample_entrust_object(sample, target) if sample is not None else target
        values = entrust_context(form, sample, business_only=True)
        info = form.info or {}
        project_name = form.project_name
        values.update(
            ClientPhone=text(info.get("clientPhone")),
            ClientZip=text(info.get("clientZip")),
            DeliveryMethod=_source(raw, "deliverWay", info.get("reportDeliveryMethod")),
        )
    else:
        values = report_context(report, business_only=True)
        snapshot = detail.get("entrustSnapshot") or {}
        info = snapshot.get("info") or {}
        project_name = snapshot.get("projectName", report.project_name)

        def section(name, *labels):
            return section_field(report, name, *labels)

        def experiment(*labels):
            return section("实验信息", *labels)

        start, end, period = test_dates(
            detail,
            experiment("试验开始日期", "检测开始日期"),
            experiment("试验结束日期", "检测结束日期", "检测日期"),
            experiment("试验时间区间"),
        )
        values.update(
            SampleName=_source(
                raw, "sampleName", section("送样信息", "样品名称") or info.get("sampleName")
            ),
            EngineeringName=_source(
                raw,
                "engineeringName",
                section("送样信息", "工程名称", "工程名称（幕墙）")
                or section("委托信息", "工程名称"),
            ),
            SampleArrivalDate=report_date(
                _source(raw, "sampleArrivalDate", section("抽样信息", "样品到达日期", "收样日期"))
            ),
            Category=_source(
                raw,
                "testCategory",
                section("送样信息", "检测类别", "检验类别") or info.get("testCategory"),
            ),
            TestDate=report_date(period),
            TestStartDate=report_date(start),
            TestEndDate=report_date(end),
            Result=section("原始记录", "实测值", "检测结果", "检验结果"),
        )
    values.update(
        EntrustNo=target.entrust_no,
        ProjectName=text(project_name),
        ProjectAddress=text(info.get("projectAddr")),
        TrademarkText=_source(raw, "trademark", info.get("trademark")),
    )
    if "Items" in requested:
        values["Items"] = _items(report, detail, raw, order=order)
    if values.get("Criteria") == "/":
        values["Criteria"] = ""
    return {
        key: text(values.get(key)).replace("\r\n", "\n").replace("\r", "\n") for key in requested
    }
