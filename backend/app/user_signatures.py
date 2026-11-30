"""Personal handwritten signature image store and PDF stamping helpers."""
from __future__ import annotations

import base64
import hashlib
import io
import os
import re
from datetime import datetime, timezone

from PIL import Image, ImageDraw, ImageFont
from sqlalchemy import text

from .extensions import db

MAX_UPLOAD_BYTES = 2 * 1024 * 1024
MAX_WIDTH = 400
MAX_HEIGHT = 160


def ensure_signature_table() -> None:
    db.session.execute(text(
        """
        CREATE TABLE IF NOT EXISTS user_signature_images (
            user_id INTEGER PRIMARY KEY,
            account VARCHAR(120) NOT NULL,
            user_name VARCHAR(120) NOT NULL DEFAULT '',
            mime VARCHAR(64) NOT NULL DEFAULT 'image/png',
            data_b64 TEXT NOT NULL,
            sha256 VARCHAR(64) NOT NULL,
            updated_at VARCHAR(40) NOT NULL
        )
        """
    ))


def _normalize_signature_bytes(raw: bytes) -> tuple[bytes, str]:
    if not raw or len(raw) > MAX_UPLOAD_BYTES:
        raise ValueError("签名图片不能为空且不能超过 2MB")
    try:
        with Image.open(io.BytesIO(raw)) as im:
            im.load()
            if im.format not in {"PNG", "JPEG", "WEBP", "BMP"}:
                raise ValueError("仅支持 PNG / JPG / WEBP / BMP 格式的签名图片")
            rgba = im.convert("RGBA")
    except ValueError:
        raise
    except Exception as exc:
        raise ValueError("无法读取签名图片，请确认文件未损坏") from exc

    # Convert near-white background pixels to transparent so handwritten scans/screenshots overlay cleanly.
    pixels = rgba.getdata()
    cleaned = []
    has_transparent = any(px[3] < 250 for px in pixels)
    for r, g, b, a in pixels:
        if a < 20:
            cleaned.append((0, 0, 0, 0))
        elif not has_transparent and r >= 232 and g >= 232 and b >= 232:
            cleaned.append((255, 255, 255, 0))
        else:
            # Darken faint anti-aliased strokes slightly while keeping ink color intact
            cleaned.append((r, g, b, a))
    rgba.putdata(cleaned)

    bbox = rgba.getbbox()
    if not bbox:
        raise ValueError("签名图片为空白内容，请上传包含签字笔迹的图片")
    cropped = rgba.crop(bbox)
    # Add small transparent breathing padding
    pad = 8
    padded = Image.new("RGBA", (cropped.width + pad * 2, cropped.height + pad * 2), (255, 255, 255, 0))
    padded.paste(cropped, (pad, pad), cropped)
    if padded.width > MAX_WIDTH or padded.height > MAX_HEIGHT:
        padded.thumbnail((MAX_WIDTH, MAX_HEIGHT), Image.LANCZOS)

    out = io.BytesIO()
    padded.save(out, format="PNG", optimize=True)
    png_bytes = out.getvalue()
    return png_bytes, hashlib.sha256(png_bytes).hexdigest()


def generate_demo_signature_png(name: str) -> bytes:
    """Render a crisp handwritten-style calligraphic demo PNG signature for seeded demo accounts."""
    label = (name or "Demo").strip()[:8] or "Demo"
    w, h = 280, 96
    im = Image.new("RGBA", (w, h), (255, 255, 255, 0))
    draw = ImageDraw.Draw(im)
    font = None
    for candidate in (
        r"C:\Windows\Fonts\simkai.ttf",
        r"C:\Windows\Fonts\STXINGKA.TTF",
        r"C:\Windows\Fonts\msyh.ttc",
        "/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc",
    ):
        if os.path.isfile(candidate):
            try:
                font = ImageFont.truetype(candidate, 44)
                break
            except Exception:
                continue
    if font is None:
        font = ImageFont.load_default()
    draw.text((22, 16), label, font=font, fill=(22, 34, 56, 245))
    # Subtle calligraphic underline flourish
    draw.line([(18, 74), (min(w - 18, 56 + len(label) * 42), 68)], fill=(22, 34, 56, 210), width=3)
    buf = io.BytesIO()
    im.save(buf, format="PNG", optimize=True)
    png_bytes, _ = _normalize_signature_bytes(buf.getvalue())
    return png_bytes


def _data_uri_from_b64(b64: str, mime: str = "image/png") -> str:
    return f"data:{mime};base64,{b64}" if b64 else ""


def save_user_signature(user, raw_bytes: bytes) -> dict:
    ensure_signature_table()
    png_bytes, digest = _normalize_signature_bytes(raw_bytes)
    b64 = base64.b64encode(png_bytes).decode("ascii")
    now = datetime.now(timezone.utc).isoformat()
    existing = db.session.execute(
        text("SELECT user_id FROM user_signature_images WHERE user_id = :uid"),
        {"uid": int(user.id)},
    ).first()
    params = {
        "uid": int(user.id),
        "account": str(user.account or ""),
        "user_name": str(user.name or ""),
        "mime": "image/png",
        "data_b64": b64,
        "sha256": digest,
        "updated_at": now,
    }
    if existing:
        db.session.execute(
            text(
                "UPDATE user_signature_images SET account=:account, user_name=:user_name, "
                "mime=:mime, data_b64=:data_b64, sha256=:sha256, updated_at=:updated_at WHERE user_id=:uid"
            ),
            params,
        )
    else:
        db.session.execute(
            text(
                "INSERT INTO user_signature_images (user_id, account, user_name, mime, data_b64, sha256, updated_at) "
                "VALUES (:uid, :account, :user_name, :mime, :data_b64, :sha256, :updated_at)"
            ),
            params,
        )
    db.session.commit()
    return {"dataUri": _data_uri_from_b64(b64), "sha256": digest, "updatedAt": now}


def delete_user_signature(user_id: int) -> None:
    ensure_signature_table()
    db.session.execute(text("DELETE FROM user_signature_images WHERE user_id = :uid"), {"uid": int(user_id)})
    db.session.commit()


def get_user_signature_info(user_id: int | None = None, *, account: str = "", user_name: str = "") -> dict | None:
    try:
        ensure_signature_table()
        row = None
        if user_id is not None:
            row = db.session.execute(
                text("SELECT data_b64, mime, sha256, updated_at FROM user_signature_images WHERE user_id = :uid"),
                {"uid": int(user_id)},
            ).first()
        elif account:
            row = db.session.execute(
                text(
                    "SELECT data_b64, mime, sha256, updated_at, user_name FROM user_signature_images "
                    "WHERE account = :acc"
                ),
                {"acc": str(account)},
            ).first()
            if row and user_name and row[4] and row[4] != user_name:
                return None
        if not row or not row[0]:
            return None
        return {
            "dataUri": _data_uri_from_b64(row[0], row[1] or "image/png"),
            "sha256": row[2] or "",
            "updatedAt": row[3] or "",
        }
    except Exception:
        return None


def get_user_signature_data_uri(account: str = "", user_name: str = "", *, user_id: int | None = None) -> str:
    info = get_user_signature_info(user_id=user_id, account=account, user_name=user_name)
    return (info or {}).get("dataUri") or ""


def ensure_demo_signatures_seeded() -> None:
    """Seed legible handwritten demo signatures for preset demo accounts if absent."""
    from .models import User
    ensure_signature_table()
    for account, display_name in (
        ("admin", "系统管理员"),
        ("sim_registrar", "张受理"),
        ("sim_tester", "李主检"),
        ("sim_approver", "王审签"),
    ):
        user = User.query.filter_by(account=account).first()
        if not user:
            continue
        existing = get_user_signature_info(user_id=user.id)
        if existing:
            continue
        png_bytes = generate_demo_signature_png(user.name or display_name)
        save_user_signature(user, png_bytes)


def _decode_data_uri(data_uri: str) -> bytes | None:
    if not isinstance(data_uri, str) or not data_uri.startswith("data:image/"):
        return None
    if "," not in data_uri:
        return None
    try:
        return base64.b64decode(data_uri.split(",", 1)[1], validate=True)
    except Exception:
        return None


def _find_role_anchor_rect(page, role: str):
    """Locate the Chinese+English signature label bounding box on a report/calibration page."""
    import fitz

    candidates = {
        "主检": [("主", "检"), ("主检：",), ("主检:",), ("Chief", "Tester"), ("校准员：",), ("校准员:",), ("Calibrated",)],
        "审核": [("审", "核"), ("审核：",), ("审核:",), ("Verification",), ("审核员：",), ("审核员:",), ("Checked",)],
        "批准": [("批", "准"), ("批准：",), ("批准:",), ("Approval",), ("批准人：",), ("批准人:",), ("Approved",)],
    }.get(role, [])

    words = page.get_text("words") or []
    # Filter out notice prose lines mentioning all three ("检测报告无主检、审核、批准签字无效")
    filtered = []
    # Group words into approximate lines by y0 bucket (4pt tolerance) to exclude prose lines containing "签字无效"
    by_line: dict[int, list] = {}
    for w in words:
        by_line.setdefault(round(w[1] / 5.0), []).append(w)
    prose_y = set()
    for bucket, line_words in by_line.items():
        joined = "".join(str(x[4]) for x in line_words)
        if (any(bad in joined for bad in ("无效", "仲裁", "无主检", "归档", "电子签章", "示例实验室", "书面批准", "未经"))
                or (len(joined) > 28 and "：" not in joined and ":" not in joined)):
            prose_y.add(bucket)
    for w in words:
        if round(w[1] / 5.0) not in prose_y:
            filtered.append(w)

    def match_pair(first_tok: str, second_tok: str):
        for i, w1 in enumerate(filtered):
            if first_tok not in str(w1[4]):
                continue
            for w2 in filtered[i : min(len(filtered), i + 6)]:
                if w2 is w1 and first_tok == second_tok:
                    continue
                if second_tok in str(w2[4]) and abs(w1[1] - w2[1]) < 14 and 0 <= w2[0] - w1[0] < 90:
                    return fitz.Rect(min(w1[0], w2[0]), min(w1[1], w2[1]), max(w1[2], w2[2]), max(w1[3], w2[3]))
        return None

    def match_single(tok: str):
        for w in filtered:
            if tok in str(w[4]):
                return fitz.Rect(w[0], w[1], w[2], w[3])
        return None

    cn_rect = None
    en_rect = None
    for spec in candidates:
        rect = match_pair(spec[0], spec[1]) if len(spec) == 2 else match_single(spec[0])
        if rect is None:
            continue
        is_ascii = all(ord(c) < 128 for tok in spec for c in tok)
        if is_ascii and en_rect is None:
            en_rect = rect
        elif not is_ascii and cn_rect is None:
            cn_rect = rect

    if cn_rect is not None and en_rect is not None and abs(cn_rect.y0 - en_rect.y0) < 30:
        return cn_rect | en_rect
    return cn_rect or en_rect


def stamp_report_signatures_on_pdf(pdf_bytes: bytes, signature_images: dict[str, str] | None) -> bytes:
    """Overlay uploaded handwritten signature PNGs at 主检/审核/批准 anchors across the PDF."""
    if not pdf_bytes or not isinstance(signature_images, dict):
        return pdf_bytes
    decoded: dict[str, bytes] = {}
    for role in ("主检", "审核", "批准"):
        raw = _decode_data_uri(signature_images.get(role) or "")
        if raw:
            decoded[role] = raw
    if not decoded:
        return pdf_bytes
    try:
        import fitz
        doc = fitz.open(stream=pdf_bytes, filetype="pdf")
    except Exception:
        return pdf_bytes

    modified = False
    try:
        for page in doc:
            compact_page = re.sub(r"\s+", "", page.get_text() or "")
            if ("注意事项" in compact_page and "NOTICE" in compact_page
                    and not any(tok in compact_page for tok in (
                        "ChiefTester", "Verification", "Approval",
                        "Calibratedby", "Checkedby", "Approvedby",
                    ))):
                continue
            pw, _ph = page.rect.width, page.rect.height
            for role, png_bytes in decoded.items():
                anchor = _find_role_anchor_rect(page, role)
                if anchor is None:
                    continue
                box_w = min(84.0, max(54.0, pw - anchor.x1 - 24.0))
                if box_w < 36.0:
                    continue
                x0 = anchor.x1 + 5.0
                y0 = max(12.0, anchor.y0 - 3.0)
                y1 = anchor.y1 + 2.0
                if y1 - y0 < 22.0:
                    cy = (y0 + y1) / 2.0
                    y0 = cy - 12.0
                    y1 = cy + 12.0
                target_rect = fitz.Rect(x0, y0, x0 + box_w, y1)
                page.insert_image(target_rect, stream=png_bytes, keep_proportion=True, overlay=True)
                modified = True
        if not modified:
            return pdf_bytes
        out = doc.tobytes(garbage=3, deflate=True)
        return out
    except Exception:
        return pdf_bytes
    finally:
        doc.close()
