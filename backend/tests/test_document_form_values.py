"""Business data exposed to a document form is scoped to the selected record."""

import pytest
from app.blueprints.document_forms import Denied, business_values
from app.models import Entrust, Report

pytest_plugins = ("testkit.fixtures",)


def requested(*keys):
    return [{"source": "standard", "key": k} for k in keys]


def example(raw, check=None, info=None, summary=None):
    return Report(
        report_no="SITE-R-3",
        sample_no="SITE-S-7",
        entrust_no="E-9",
        project="产品大类",
        project_name="登记项目",
        client="客户甲",
        detail={
            "rawSample": raw,
            "checkInput": check or {},
            "entrustSnapshot": {"info": info or {}, "projectName": "合同项目"},
            "summary": summary or [],
        },
    )


def test_distinct_item_sample_project_engineering_and_date_sources(isolated_app):
    record = example(
        {
            "sampleName": "部件甲",
            "testItems": "强度、外观",
            "engineeringName": "北区厂房",
            "sendDate": "2026-06-01",
            "sampleArrivalDate": "2026-06-03",
        },
        {"testStartDate": "2026-06-04", "testDate": "2026-06-08"},
    )
    fields = requested(
        "SampleName", "Items", "EngineeringName", "SampleArrivalDate", "SubmissionDate", "TestDate"
    )
    facts = business_values("report", record, None, fields)
    assert facts == {
        "Items": "强度、外观",
        "SampleName": "部件甲",
        "EngineeringName": "北区厂房",
        "SubmissionDate": "2026年6月1日",
        "SampleArrivalDate": "2026年6月3日",
        "TestDate": "2026年6月4日至2026年6月8日",
    }


def test_missing_and_explicitly_cleared_values_do_not_inherit_unrelated_defaults(isolated_app):
    for raw in [
        {"sampleName": "试件", "sendDate": "2026-03-08"},
        {"engineeringName": "", "sampleName": "", "testItems": ""},
    ]:
        record = example(raw)
        keys = ["Items", "EngineeringName", "SampleArrivalDate", "Criteria", "Category"]
        assert business_values("report", record, None, requested(*keys)) == dict.fromkeys(keys, "")
        if not raw.get("sampleName"):
            assert business_values("report", record, None, requested("SampleName")) == {
                "SampleName": ""
            }


def test_manual_parameters_and_zero_are_preserved_without_project_fallback(isolated_app):
    record = example(
        {"projectList": ["密度", "吸水率"], "manualCapabilityItems": ["尺寸"]},
        {"temperature": 0, "humidity": "0", "pressure": "99.5"},
    )
    assert business_values(
        "report", record, None, requested("Items", "Temperature", "Humidity", "Pressure")
    ) == {"Items": "密度、吸水率、尺寸", "Temperature": "0", "Humidity": "0", "Pressure": "99.5"}


def test_registered_names_and_saved_measurement_window_are_distinct_and_minimal(isolated_app):
    report = example(
        {
            "engineeringName": "原件所属工程",
            "sampleName": "试件 A",
            "entrustQty": "30套",
            "trademark": "文字商标",
            "trademarkImage": "",
        },
        {"testStartDate": "2026-07-01T08:30:00", "testDate": "2026-07-02T12:30:00"},
        {"projectAddr": "登记地址", "bank": "私有资料"},
    )
    desired = requested(
        "ProjectName",
        "ProjectAddress",
        "EngineeringName",
        "SamplingBase",
        "TestStartDate",
        "TestEndDate",
        "TrademarkText",
    )
    desired.append({"source": "extra", "key": "bank"})
    assert business_values("report", report, None, desired) == {
        "ProjectName": "合同项目",
        "ProjectAddress": "登记地址",
        "EngineeringName": "原件所属工程",
        "SamplingBase": "30套",
        "TestStartDate": "2026年7月1日",
        "TestEndDate": "2026年7月2日",
        "TrademarkText": "文字商标",
    }
    for key in ("ReportDate", "bank", "Signature", "ReportQRCode"):
        with pytest.raises(Denied):
            business_values("report", report, None, requested(key))


def test_entrust_values_only_come_from_the_authorized_order_or_sample(isolated_app):
    order = Entrust(
        entrust_no="E-9",
        client="客户甲",
        project_name="合同项目",
        info={
            "clientPhone": "总机",
            "consignorPhone": "经办人电话",
            "clientZip": "001010",
            "sampleName": "订单样品",
            "projectAddr": "场地",
            "sampleAmount": "0",
            "reportDeliveryMethod": "自取",
            "notes": "委托备注",
        },
    )
    assert business_values(
        "entrust",
        order,
        None,
        requested(
            "ClientPhone",
            "ClientZip",
            "ConsignorPhone",
            "ProjectAddress",
            "DeliveryMethod",
            "SampleName",
            "ProjectName",
            "Quantity",
            "Items",
        ),
    ) == {
        "ClientPhone": "总机",
        "ClientZip": "001010",
        "ConsignorPhone": "经办人电话",
        "ProjectAddress": "场地",
        "DeliveryMethod": "自取",
        "SampleName": "订单样品",
        "ProjectName": "合同项目",
        "Quantity": "0",
        "Items": "",
    }
    with pytest.raises(Denied):
        business_values("entrust", order, None, requested("ReportNo"))


def test_unconfirmed_proof_is_preview_only():
    from app.blueprints.document_forms import ADMIN, ENTRY

    assert "partial" in ADMIN["preview"]
    assert "partial" not in ADMIN["publish"]
    assert all("partial" not in options for options in ENTRY.values())


def test_typed_parameters_preserve_punctuation_and_use_saved_order(isolated_app):
    report = example(
        {"projectList": ["颜色、光泽", "密度"], "manualCapabilityItems": ["长度、厚度"]},
        {"itemsSeparator": "；"},
    )
    assert business_values("report", report, None, requested("Items")) == {
        "Items": "颜色、光泽；密度；长度、厚度"
    }
    report = example(
        {
            "testItems": "旧项目",
            "manualCapabilityItems": ["厚度"],
            "capabilityEntryIds": [2],
            "capabilitySnapshots": [{"id": 2, "itemName": "含水率"}],
            "testItemOrder": [{"kind": "manual", "name": "厚度"}, {"kind": "library", "id": 2}],
        }
    )
    assert business_values("report", report, None, requested("Items")) == {"Items": "厚度、含水率"}
