"""Bounded customer directory search and local customer maintenance."""
import re
from flask import Blueprint, jsonify, request
from sqlalchemy import text
from ..extensions import db
from ..models import Entrust, Report
from ..security import require_auth

bp = Blueprint("customers", __name__, url_prefix="/api/customers")


def _ensure_local_customers_table():
    db.session.execute(text(
        """
        CREATE TABLE IF NOT EXISTS local_customers (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            code VARCHAR(64) UNIQUE,
            name VARCHAR(255) UNIQUE NOT NULL,
            customer_type VARCHAR(64) DEFAULT '本地客户',
            dept VARCHAR(120) DEFAULT '',
            addr VARCHAR(500) DEFAULT '',
            phone VARCHAR(64) DEFAULT '',
            created_at DATETIME DEFAULT CURRENT_TIMESTAMP
        )
        """
    ))


def remember_customers(*values, addr="", phone="", dept=""):
    """Upsert manually typed customer names into the local customer directory."""
    names = []
    for val in values:
        for part in re.split(r"[、,，;；]+", str(val or "")):
            cleaned = part.strip()
            if cleaned and cleaned not in ("—", "-") and cleaned not in names:
                names.append(cleaned[:255])
    if not names:
        return
    try:
        _ensure_local_customers_table()
        for name in names:
            exists = db.session.execute(
                text("SELECT id FROM local_customers WHERE name = :name"),
                {"name": name},
            ).first()
            if not exists:
                count = db.session.execute(text("SELECT COUNT(*) FROM local_customers")).scalar() or 0
                code = f"CUST-{count + 1:04d}"
                while db.session.execute(text("SELECT 1 FROM local_customers WHERE code = :c"), {"c": code}).first():
                    count += 1
                    code = f"CUST-{count + 1:04d}"
                db.session.execute(
                    text(
                        """
                        INSERT INTO local_customers (code, name, customer_type, dept, addr, phone)
                        VALUES (:code, :name, '本地客户', :dept, :addr, :phone)
                        """
                    ),
                    {"code": code, "name": name, "dept": str(dept or "")[:120], "addr": str(addr or "")[:500], "phone": str(phone or "")[:64]},
                )
        db.session.commit()
    except Exception:
        db.session.rollback()


def _local_customer_rows(kw: str):
    _ensure_local_customers_table()
    rows_by_name = {}
    for r in db.session.execute(
        text("SELECT code, name, customer_type, dept, addr, phone FROM local_customers ORDER BY id DESC")
    ).fetchall():
        name = (r[1] or "").strip()
        if name and name not in rows_by_name:
            rows_by_name[name] = {
                "code": r[0] or "",
                "name": name,
                "type": r[2] or "本地客户",
                "dept": r[3] or "",
                "addr": r[4] or "",
                "phone": r[5] or "",
            }
    # Merge historical entrust / report customer names so existing clients are always searchable
    for model_col in (Entrust.client, Report.client):
        for (raw_name,) in db.session.query(model_col).distinct().limit(500).all():
            for part in re.split(r"[、,，;；]+", str(raw_name or "")):
                name = part.strip()
                if name and name not in ("—", "-") and name not in rows_by_name:
                    rows_by_name[name] = {
                        "code": "",
                        "name": name,
                        "type": "历史委托单位",
                        "dept": "",
                        "addr": "",
                        "phone": "",
                    }
    items = list(rows_by_name.values())
    if kw:
        low = kw.lower()
        items = [x for x in items if low in (x["name"] or "").lower() or low in (x["code"] or "").lower()]
    return items


@bp.get("/search")
@require_auth
def search():
    from ..workflow_hooks import empty_customer_search as search_erp_customers
    kw = (request.args.get("keyword") or "").strip()
    paginated = "page" in request.args
    try:
        page = int(request.args.get("page", "1"))
        size = int(request.args.get("size", "20")) if paginated else min(max(int(request.args.get("limit") or 50), 1), 200)
        if page < 1 or not 1 <= size <= 200 or len(kw) > 200:
            raise ValueError()
    except ValueError:
        return jsonify({"code": 400, "message": "分页参数或查询关键词无效", "data": None}), 400
    try:
        hook_data = search_erp_customers(kw, page, size)
    except RuntimeError:
        return jsonify({"code": 503, "message": "客户库暂时不可用，请重试", "data": None}), 503
    if hook_data and hook_data.get("rows"):
        data = hook_data
    else:
        all_rows = _local_customer_rows(kw)
        start = (page - 1) * size
        data = {"rows": all_rows[start:start + size], "total": len(all_rows), "page": page, "size": size}
    return jsonify({"code": 0, "message": "ok", "data": data if paginated else {"rows": data["rows"]}})


@bp.post("")
@require_auth
def create_customer():
    body = request.get_json(silent=True) or {}
    name = str(body.get("name") or "").strip()[:255]
    if not name:
        return jsonify({"code": 1, "message": "客户名称不能为空", "data": None}), 200
    addr = str(body.get("addr") or "").strip()[:500]
    phone = str(body.get("phone") or "").strip()[:64]
    dept = str(body.get("dept") or "").strip()[:120]
    ctype = str(body.get("type") or "本地客户").strip()[:64] or "本地客户"
    _ensure_local_customers_table()
    existing = db.session.execute(
        text("SELECT code, name, customer_type, dept, addr, phone FROM local_customers WHERE name = :name"),
        {"name": name},
    ).first()
    if existing:
        if addr or phone or dept:
            db.session.execute(
                text(
                    """
                    UPDATE local_customers
                    SET addr = CASE WHEN :addr != '' THEN :addr ELSE addr END,
                        phone = CASE WHEN :phone != '' THEN :phone ELSE phone END,
                        dept = CASE WHEN :dept != '' THEN :dept ELSE dept END
                    WHERE name = :name
                    """
                ),
                {"name": name, "addr": addr, "phone": phone, "dept": dept},
            )
            db.session.commit()
        return jsonify({"code": 0, "message": "客户已存在并已选用", "data": {
            "code": existing[0] or "", "name": existing[1], "type": existing[2] or ctype,
            "dept": dept or existing[3] or "", "addr": addr or existing[4] or "", "phone": phone or existing[5] or "",
        }})
    count = db.session.execute(text("SELECT COUNT(*) FROM local_customers")).scalar() or 0
    code = f"CUST-{count + 1:04d}"
    while db.session.execute(text("SELECT 1 FROM local_customers WHERE code = :c"), {"c": code}).first():
        count += 1
        code = f"CUST-{count + 1:04d}"
    db.session.execute(
        text(
            """
            INSERT INTO local_customers (code, name, customer_type, dept, addr, phone)
            VALUES (:code, :name, :ctype, :dept, :addr, :phone)
            """
        ),
        {"code": code, "name": name, "ctype": ctype, "dept": dept, "addr": addr, "phone": phone},
    )
    db.session.commit()
    return jsonify({"code": 0, "message": "客户已新增至客户库", "data": {
        "code": code, "name": name, "type": ctype, "dept": dept, "addr": addr, "phone": phone,
    }})
