import os
import json
import random
import requests
from fastapi import UploadFile, File, Form
from datetime import datetime, timezone, timedelta
from typing import Optional, List, Dict, Any
from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse
from pydantic import BaseModel
from database import supabase
import re
import time
import hashlib
from concurrent.futures import ThreadPoolExecutor

# இந்திய நேர மண்டலம் (IST = UTC + 5 மணி 30 நிமிடங்கள் )
IST = timezone(timedelta(hours=5, minutes=30))

def _run_with_errno11_retry(fn, retries: int = 3, base_delay: float = 0.25):
    """தற்காலிக Errno 11 / EAGAIN பிழைகளுக்கு மட்டும் retry ('11' என்ற எண் தேடல் நீக்கப்பட்டது)."""
    last_err = None
    transient_tokens = (
        "errno 11",
        "eagain",
        "resource temporarily unavailable",
        "temporarily unavailable",
        "connection reset",
        "broken pipe",
        "remoteprotocolerror",
    )
    for attempt in range(retries):
        try:
            return fn()
        except Exception as e:
            last_err = e
            msg = str(e).lower()
            if any(tok in msg for tok in transient_tokens) and attempt < retries - 1:
                time.sleep(base_delay * (attempt + 1))
                continue
            raise
    raise last_err

_retry_db_call = _run_with_errno11_retry
_retry_db_read = _run_with_errno11_retry

def _send_telegram_error_alert(title: str, detail: str):
    """Render-ல் TELEGRAM_BOT_TOKEN & TELEGRAM_CHAT_ID இருந்தால் உடனடி எச்சரிக்கை அனுப்பும்."""
    try:
        bot_token = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
        chat_id = os.getenv("TELEGRAM_CHAT_ID", "").strip()
        if not bot_token or not chat_id:
            return
        now_ist = datetime.now(IST).strftime("%Y-%m-%d %H:%M:%S IST")
        text = f"🚨 {title}\n🕒 {now_ist}\n\n{str(detail)[:3000]}"
        requests.post(
            f"https://api.telegram.org/bot{bot_token}/sendMessage",
            json={"chat_id": chat_id, "text": text},
            timeout=5,
        )
    except Exception:
        pass

app = FastAPI(
    title="Muthusise Gold Loan Management - Enterprise Core",
    version="6.6.0"
)

import base64
import uuid

def upload_base64_to_storage(data_str: str, folder: str = "general") -> str:
    """Base64 படத்தை Supabase Storage (branch-photos)-ல் சேமித்து Link தரும்."""
    if not data_str or not isinstance(data_str, str):
        return data_str
    if data_str.startswith("http://") or data_str.startswith("https://"):
        return data_str
    if not data_str.startswith("data:image/"):
        return data_str
    try:
        header, encoded = data_str.split(",", 1)
        ext = "jpg"
        content_type = "image/jpeg"
        if "png" in header:
            ext = "png"
            content_type = "image/png"
        elif "webp" in header:
            ext = "webp"
            content_type = "image/webp"

        file_bytes = base64.b64decode(encoded)
        file_path = f"{folder}/{uuid.uuid4().hex}.{ext}"

        supabase.storage.from_("branch-photos").upload(
            path=file_path,
            file=file_bytes,
            file_options={"content-type": content_type}
        )
        return supabase.storage.from_("branch-photos").get_public_url(file_path)
    except Exception as e:
        print(f"Storage upload fallback error: {e}")
        return data_str

@app.middleware("http")
async def disable_api_cache_middleware(request: Request, call_next):
    response = await call_next(request)
    if request.url.path.startswith("/api/"):
        response.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
        response.headers["Pragma"] = "no-cache"
        response.headers["Expires"] = "0"
    return response

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

from fastapi import Request
from fastapi.responses import JSONResponse

# 🔒 மொபைல் சாதனத்தில் MD / Admin தவிர மற்ற பணியாளர்களுக்கு நகைக்கடன் & கணக்கு API-களைப் பூட்டுதல்
@app.middleware("http")
async def block_mobile_non_hrms_apis(request: Request, call_next):
    path = request.url.path or ""

    allowed_prefixes = (
        "/hrms",
        "/static",
        "/api/login",
        "/api/auth",
        "/api/otp/login",
        "/api/hrms",
        "/api/attendance",
        "/api/leave",
        "/api/staff/login",
    )
    if not path.startswith("/api/") or path.startswith(allowed_prefixes):
        return await call_next(request)

    ua = (request.headers.get("user-agent") or "").lower()
    ch_mobile = (request.headers.get("sec-ch-ua-mobile") or "").strip()
    x_mobile = (request.headers.get("x-device-mobile") or "").strip()

    is_mobile_ua = any(k in ua for k in ("android", "iphone", "ipad", "ipod", "mobile", "webos", "blackberry"))
    is_mobile = is_mobile_ua or (ch_mobile == "?1") or (x_mobile == "1")

    staff_role = (request.headers.get("x-staff-role") or "").strip().upper()
    can_manage = (request.headers.get("x-can-manage-users") or "").strip() == "1"
    is_admin_or_md = (staff_role in {"MD", "CEO", "HQ_ADMIN", "SUPER_ADMIN", "ADMIN"}) or can_manage

    if is_mobile and not is_admin_or_md:
        return JSONResponse(
            status_code=403,
            content={
                "detail": "🚫 மொபைலில் HRMS (வருகை/விடுப்பு) மட்டும் அனுமதிக்கப்படும். நகைக்கடன் மற்றும் கணக்குப் பக்கங்கள் கிளைக் கணினியில் மட்டுமே இயங்கும்."
            },
        )

    return await call_next(request)

if os.path.exists("static"):
    app.mount("/static", StaticFiles(directory="static"), name="static")

# 👇 புதிதாக இணைக்கப்படும் GZip வேகப்படுத்தி & Duplicate தடுப்பு 👇
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import JSONResponse

app.add_middleware(GZipMiddleware, minimum_size=800)

_RECENT_POST_LOCKS = {}

@app.middleware("http")
async def prevent_duplicate_post_middleware(request: Request, call_next):
    if request.method == "POST" and request.url.path.startswith("/api/"):
        # OTP சரிபார்ப்பு மற்றும் Login தவிர மற்ற அனைத்து POST கோரிக்கைகளுக்கும் Duplicate பாதுகாப்பு
        if not any(x in request.url.path for x in ["/auth/staff-login", "/api/agent/login", "/otp/verify", "/products/save"]):
            raw_body = await request.body()
            sig_raw = f"{request.url.path}:{raw_body.decode('utf-8', errors='ignore')}"
            sig_hash = hashlib.sha256(sig_raw.encode("utf-8")).hexdigest()
            now_t = time.time()

            # பழைய பதிவுகளைச் சுத்தம் செய்தல்
            expired_keys = [k for k, v in _RECENT_POST_LOCKS.items() if (now_t - v["ts"]) > 10.0]
            for k in expired_keys:
                _RECENT_POST_LOCKS.pop(k, None)

            if sig_hash in _RECENT_POST_LOCKS:
                cached = _RECENT_POST_LOCKS[sig_hash]
                if cached.get("response_body") is not None:
                    return JSONResponse(content=cached["response_body"], status_code=cached.get("status_code", 200))
                return JSONResponse(
                    status_code=409,
                    content={"detail": "⏳ உங்கள் முந்தைய கோரிக்கை ஏற்கனவே செயலாக்கப்படுகிறது. சற்றுப் பொறுத்திருக்கவும்!"}
                )

            _RECENT_POST_LOCKS[sig_hash] = {"ts": now_t, "response_body": None, "status_code": 200}

            async def receive():
                return {"type": "http.request", "body": raw_body}

            request = Request(request.scope, receive)
            try:
                response = await call_next(request)
            except Exception:
                _RECENT_POST_LOCKS.pop(sig_hash, None)
                raise

            # பதிலைப் பாதுகாப்பாகப் படித்துத் திருப்பித் தருதல் (2xx & non-gzipped பதில்கள் மட்டுமே cache செய்யப்படும்)
            from fastapi.responses import Response
            resp_chunks = [chunk async for chunk in response.body_iterator]
            full_resp_bytes = b"".join(resp_chunks)

            is_gzipped = "gzip" in str(response.headers.get("content-encoding", "")).lower()
            if 200 <= response.status_code < 300 and not is_gzipped:
                try:
                    parsed_json = json.loads(full_resp_bytes.decode("utf-8"))
                    _RECENT_POST_LOCKS[sig_hash] = {
                        "ts": now_t,
                        "response_body": parsed_json,
                        "status_code": response.status_code
                    }
                    return JSONResponse(content=parsed_json, status_code=response.status_code)
                except Exception:
                    _RECENT_POST_LOCKS.pop(sig_hash, None)
            else:
                _RECENT_POST_LOCKS.pop(sig_hash, None)

            return Response(
                content=full_resp_bytes,
                status_code=response.status_code,
                headers=dict(response.headers),
                media_type=response.media_type
            )
    return await call_next(request)

def send_fast2sms_otp(mobile_no: str, otp_code: str, customer_name: str, amount: float, txn_type: str = "receive"):
    try:
        api_key = os.getenv("FAST2SMS_API_KEY", "")
        clean_mobile = "".join(filter(str.isdigit, str(mobile_no)))[-10:]
        url = "https://www.fast2sms.com/dev/bulkV2"
        headers = {
            "authorization": api_key.strip(),
            "Content-Type": "application/x-www-form-urlencoded",
            "accept": "application/json",
        }
        var_values = f"{customer_name}|{abs(amount):,.2f}|{otp_code}"
        dlt_msg_id = "229683" if txn_type == "receive" else "229682"
        payload = {
            "route": "dlt",
            "sender_id": "MUTUSI",
            "message": dlt_msg_id,
            "variables_values": var_values,
            "numbers": clean_mobile,
            "flash": "0"
        }
        resp = requests.post(url, headers=headers, data=payload, timeout=15)
        try:
            res_json = resp.json()
        except Exception:
            return False, f"SMS சர்வர் பிழை (Status {resp.status_code})"

        if res_json.get("return") is True:
            return True, "SMS அனுப்பப்பட்டது!"
        return False, str(res_json.get("message") or res_json)
    except Exception as e:
        return False, f"SMS இணைப்புப் பிழை: {str(e)}"

def send_packet_handover_sms(mobile_no: str, otp_code: str, loan_no: str):
    """நகைக்கடன் பாக்கெட் ஒப்படைப்பிற்கான Fast2SMS DLT OTP (Sender: MUTUSI, Msg ID: 219832)"""
    try:
        api_key = os.getenv("FAST2SMS_API_KEY", "")
        clean_mobile = "".join(filter(str.isdigit, str(mobile_no)))[-10:]
        url = "https://www.fast2sms.com/dev/bulkV2"
        headers = {"authorization": api_key.strip()}
        payload = {
            "sender_id": "MUTUSI",
            "message": "219832",
            "route": "dlt",
            "numbers": clean_mobile,
            "variables_values": f"{otp_code}|{loan_no}"
        }
        resp = requests.post(url, data=payload, headers=headers, timeout=15)
        res_json = resp.json()
        if res_json.get("return") is True:
            return True, "பாக்கெட் ஒப்படைப்பு OTP SMS அனுப்பப்பட்டது!"
        return False, str(res_json.get("message") or res_json)
    except Exception as e:
        return False, f"SMS இணைப்புப் பிழை: {str(e)}"

# ==============================================================================
# 🏆 புள்ளி அடிப்படையிலான பணியாளர் இன்சென்டிவ் இயந்திரம் (STAFF INCENTIVE ENGINE)
# ==============================================================================
def get_active_incentive_settings():
    try:
        res = supabase.table("mg_incentive_settings").select("*").eq("id", 1).execute()
        if res.data:
            return res.data[0]
    except Exception:
        pass
    return {
        "point_value_inr": 10.0,
        "gl_new_per_10k": 1.0,
        "gl_close_per_10k": 1.0,
        "gold_sale_per_gram": 5.0,
        "old_gold_per_gram": 3.0,
        "gss_join_bonus_points": 5.0,
        "gss_per_1k_points": 1.0,
        "rd_join_bonus_points": 5.0,
        "rd_per_1k_points": 1.0,
        "fd_per_10k": 2.0,
    }

def calculate_branch_walkin_shares(branch_id: int):
    staff_res = (
        supabase.table("mg_staff_users")
        .select("id, full_name, role_key, is_active, is_branch_manager")
        .eq("branch_id", branch_id)
        .execute()
    )
    active_staff = [s for s in (staff_res.data or []) if s.get("is_active", True) is not False]
    if not active_staff:
        return []

    managers = [
        s for s in active_staff
        if s.get("is_branch_manager") is True or str(s.get("role_key") or "").upper() in ["BRANCH_MANAGER", "MANAGER"]
    ]
    regulars = [s for s in active_staff if s not in managers]

    shares = []
    if len(managers) == 1 and len(regulars) >= 1:
        mgr = managers[0]
        n = len(regulars)
        if n == 1:
            mgr_pct, reg_pct = 60.0, 40.0
        elif n == 2:
            mgr_pct, reg_pct = 50.0, 25.0
        elif n == 3:
            mgr_pct, reg_pct = 40.0, 20.0
        else:
            mgr_pct = 30.0
            reg_pct = round(70.0 / n, 4)

        shares.append({"staff_id": mgr["id"], "staff_name": mgr["full_name"], "pct": mgr_pct})
        for r in regulars:
            shares.append({"staff_id": r["id"], "staff_name": r["full_name"], "pct": reg_pct})
    else:
        equal_pct = round(100.0 / len(active_staff), 4)
        for s in active_staff:
            shares.append({"staff_id": s["id"], "staff_name": s["full_name"], "pct": equal_pct})

    return shares

def record_incentive_points(
    branch_id: int,
    txn_type: str,
    ref_no: str,
    amount_or_grams: float,
    source_staff_id: Optional[int] = None,
    txn_date: Optional[str] = None,
    scheme_id: Optional[int] = None,
    remarks: str = ""
):
    try:
        cfg = get_active_incentive_settings()
        pt_val = float(cfg.get("point_value_inr") or 10.0)
        val = float(amount_or_grams or 0.0)
        total_points = 0.0

        if txn_type == "GL_NEW":
            total_points = (val / 10000.0) * float(cfg.get("gl_new_per_10k") or 1.0)
        elif txn_type in ["GL_PART_PRINCIPAL", "GL_CLOSE"]:
            # கடன் முடிப்பு மற்றும் பகுதி அசல் எப்போதும் Walk-in ஆக மட்டுமே கணக்கிடப்படும்
            source_staff_id = None
            total_points = -1.0 * (val / 10000.0) * float(cfg.get("gl_close_per_10k") or 1.0)
        elif txn_type == "GOLD_SALE":
            total_points = val * float(cfg.get("gold_sale_per_gram") or 5.0)
        elif txn_type == "OLD_GOLD":
            total_points = val * float(cfg.get("old_gold_per_gram") or 3.0)
        elif txn_type == "GSS_JOIN":
            join_pts = float(cfg.get("gss_join_bonus_points") or 5.0)
            amt_pts = (val / 1000.0) * float(cfg.get("gss_per_1k_points") or 1.0)
            total_points = join_pts + amt_pts
        elif txn_type == "GSS_INST":
            total_points = (val / 1000.0) * float(cfg.get("gss_per_1k_points") or 1.0)
        elif txn_type in ["RD_JOIN", "RD_INST"]:
            # குறிப்பிட்ட RD திட்டத்தின் புள்ளிகளை எடுத்தல் (இல்லையெனில் பொது அமைப்பை எடுக்கும்)
            rd_join_pts = float(cfg.get("rd_join_bonus_points") or 5.0)
            rd_1k_pts = float(cfg.get("rd_per_1k_points") or 1.0)
            if scheme_id:
                try:
                    sch_res = supabase.table("mg_rd_schemes").select("join_bonus_points, per_1k_points").eq("id", int(scheme_id)).execute()
                    if sch_res.data:
                        if sch_res.data[0].get("join_bonus_points") is not None:
                            rd_join_pts = float(sch_res.data[0]["join_bonus_points"])
                        if sch_res.data[0].get("per_1k_points") is not None:
                            rd_1k_pts = float(sch_res.data[0]["per_1k_points"])
                except Exception:
                    pass

            amt_pts = (val / 1000.0) * rd_1k_pts
            total_points = (rd_join_pts + amt_pts) if txn_type == "RD_JOIN" else amt_pts
            
        elif txn_type == "FD_NEW":
            total_points = (val / 10000.0) * float(cfg.get("fd_per_10k") or 2.0)

        total_points = round(total_points, 4)
        if total_points == 0:
            return

        effective_date = txn_date or datetime.now(IST).strftime("%Y-%m-%d")
        rows_to_insert = []
        if source_staff_id and int(source_staff_id) > 0:
            inc_amt = round(total_points * pt_val, 2)
            rows_to_insert.append({
                "branch_id": branch_id,
                "staff_id": int(source_staff_id),
                "txn_date": effective_date,
                "txn_type": txn_type,
                "ref_no": str(ref_no),
                "source_type": "DIRECT",
                "share_percent": 100.0,
                "points": total_points,
                "point_value_inr": pt_val,
                "incentive_amount": inc_amt,
                "remarks": remarks or f"நேரடி வணிகம் ({txn_type})"
            })
        else:
            shares = calculate_branch_walkin_shares(branch_id)
            for sh in shares:
                staff_pts = round(total_points * (sh["pct"] / 100.0), 4)
                inc_amt = round(staff_pts * pt_val, 2)
                rows_to_insert.append({
                    "branch_id": branch_id,
                    "staff_id": sh["staff_id"],
                    "txn_date": effective_date,
                    "txn_type": txn_type,
                    "ref_no": str(ref_no),
                    "source_type": "WALKIN",
                    "share_percent": sh["pct"],
                    "points": staff_pts,
                    "point_value_inr": pt_val,
                    "incentive_amount": inc_amt,
                    "remarks": remarks or f"Walk-in பகிர்வு ({sh['pct']}%)"
                })

        if rows_to_insert:
            supabase.table("mg_staff_incentive_ledger").insert(rows_to_insert).execute()
    except Exception as e:
        print("Incentive Ledger Note:", e)
        
# Pydantic Schemas
class LoginRequest(BaseModel):
    username: str
    password: str

class BranchPayload(BaseModel):
    branch_code: str
    branch_name: str
    city: str
    phone: Optional[str] = None

class StaffPayload(BaseModel):
    username: str
    password: Optional[str] = None
    full_name: str
    mobile: str
    role_key: str = "BRANCH_STAFF"
    branch_id: int
    is_active: bool = True
    is_branch_manager: bool = False
    can_access_counter: bool = True
    can_approve_kyc: bool = False
    can_approve_updates: bool = False
    can_manage_users: bool = False
    can_approve_otp_exempt: bool = False
    can_approve_packet_otp_exempt: bool = False
    can_approve_expenses: bool = False  
    can_manage_treasury: bool = False
    can_manage_bank_transfers: bool = False
    can_approve_rebate: bool = False
    can_manage_gp_stock: bool = False
    can_approve_gss_benefit: bool = False
    can_access_hq_packets: bool = False
    can_approve_hq_packets: bool = False
    can_audit_documents: bool = False
    can_view_loan_reminders: bool = False
    can_view_360_search: bool = False
    can_view_bank_passbook: bool = False
    can_access_mis: bool = False
    can_access_mis_incentive: bool = False
    can_access_website_cms: bool = False
    can_manage_bullion: bool = False
    can_view_bullion_dashboard: bool = False
    can_bullion_melt: bool = False
    can_bullion_refine: bool = False
    can_bullion_vendor: bool = False
    can_bullion_stock: bool = False
    can_crm_upload: bool = False
    can_crm_telecaller: bool = False
    can_crm_branch: bool = False
    can_view_internal_audit_tab: bool = False
    can_audit_doc_hub: bool = False
    can_audit_branch_form: bool = False
    can_audit_hq_monitor: bool = False
    can_ams_hq_approve: bool = False
    can_ams_branch_view_req: bool = False
    can_ams_create_asset: bool = False
    can_ams_print: bool = False
    can_rms_admin: bool = False
    can_rms_quality: bool = False
    can_rms_notice: bool = False
    can_rms_branch: bool = False
    can_rms_set_auction_date: bool = False
    can_rms_purity_risk: bool = False
    can_rms_call_confirm: bool = False
    can_rms_rpad_entry: bool = False
    can_rms_hold_request: bool = False
    can_rms_hold_approve: bool = False
    can_rms_auction_mark: bool = False
    can_rms_release_request: bool = False
    can_rms_release_approve: bool = False
    can_rms_print_notice: bool = False
    can_access_director_branch: bool = False
    can_access_director_hq: bool = False

class CompanyBankPayload(BaseModel):
    bank_name: str
    branch_name: str
    account_type: str = "CURRENT"
    account_no: str
    ifsc_code: str
    upi_id: Optional[str] = None

class InterestSlab(BaseModel):
    from_days: int
    to_days: int
    rate_percent: float

class LoanSchemePayload(BaseModel):
    scheme_code: str
    scheme_name: str
    min_loan_amount: float = 1000.00
    max_loan_amount: float = 1500000.00
    tenure_months: int = 12
    min_interest_days: int = 7
    auction_grace_days: int = 30
    auction_charge_amount: float = 500.00
    processing_charge_type: str = "PLEDGE"
    processing_charge_calc: str = "AMOUNT"
    processing_charge_value: float = 0.00
    pledge_charge_calc: Optional[str] = "AMOUNT"
    pledge_charge_value: Optional[float] = 0.00
    release_charge_calc: Optional[str] = "AMOUNT"
    release_charge_value: Optional[float] = 0.00
    max_ltv_percentage: float = 75.00
    reminder_days: Optional[int] = 30
    interest_slabs: List[InterestSlab]
    purity_rate_multipliers: Optional[Dict[str, float]] = {
        "916": 0.75, "22CT": 0.75, "18CT": 0.60, "999": 0.85
    }

class DailyGoldRatePayload(BaseModel):
    rate_24k_per_gram: float
    rate_22k_per_gram: float
    rate_18k_per_gram: float

class FullCustomerKYCPayload(BaseModel):
    name: str
    mobile: str
    alt_mobile: Optional[str] = None
    guardian_name: Optional[str] = None
    relation_type: Optional[str] = "தந்தை"
    address: Optional[str] = None
    id_proof_type: Optional[str] = "Aadhaar Card"
    id_proof_no: Optional[str] = None
    nominee_name: Optional[str] = None
    nominee_relation: Optional[str] = None
    nominee_mobile: Optional[str] = None
    ref1_name: Optional[str] = None
    ref1_mobile: Optional[str] = None
    ref1_address: Optional[str] = None
    ref2_name: Optional[str] = None
    ref2_mobile: Optional[str] = None
    ref2_address: Optional[str] = None
    customer_photo: Optional[str] = None
    signature_photo: Optional[str] = None
    id_proof_photo: Optional[str] = None
    branch_id: int = 1

class CustomerVisitEntry(BaseModel):
    customer_id: int
    branch_id: int = 1
    purpose: Optional[str] = "REGULAR_TRANSACTION"
    transaction_date: Optional[str] = None

class CustomerUpdateRequest(BaseModel):
    customer_id: int
    branch_id: int = 1
    requested_changes: Dict[str, Any]

class ApprovalActionPayload(BaseModel):
    request_id: int
    action: str
    admin_id: int

class BankTransferPayload(BaseModel):
    customer_id: int
    branch_id: int = 1
    settlement_id: Optional[int] = None
    direction: str
    amount: float
    pay_mode: str
    beneficiary_name: Optional[str] = None
    account_no: Optional[str] = None
    ifsc_code: Optional[str] = None
    bank_name: Optional[str] = None
    upi_id: Optional[str] = None
    is_third_party: bool = False
    passbook_photo: Optional[str] = None
    consent_doc_photo: Optional[str] = None
    company_bank_name: Optional[str] = None
    receipt_ref_no: Optional[str] = None
    receipt_screenshot: Optional[str] = None

class DenominationCounts(BaseModel):
    c_500: int = 0
    c_200: int = 0
    c_100: int = 0
    c_50: int = 0
    c_20: int = 0
    c_10: int = 0
    c_coins: int = 0

class SendOtpPayload(BaseModel):
    customer_id: int
    mobile: str
    customer_name: str
    net_amount: float
    direction: str

class SettleWithOtpPayload(BaseModel):
    customer_id: int
    branch_id: int = 1
    visit_id: Optional[int] = None
    checkout_token: Optional[str] = None
    otp_code: Optional[str] = None
    is_exempted: bool = False
    net_amount: float
    direction: str
    settlement_type: str
    cash_amount: float = 0.0
    bank_amount: float = 0.0
    bank_ref_no: Optional[str] = None
    bank_name: Optional[str] = None
    denominations: Optional[DenominationCounts] = None
    transaction_date: Optional[str] = None
    actions_summary: Optional[str] = None
    business_source_staff_id: Optional[int] = None
    cart_items: Optional[List[Dict[str, Any]]] = []

class OtpExemptRequestPayload(BaseModel):
    visit_id: int
    branch_id: int
    reason: str
    staff_id: int

class OtpExemptApprovalPayload(BaseModel):
    visit_id: int
    action: str
    admin_id: int

class ExpenseApprovalPayload(BaseModel):
    expense_id: int
    action: str
    admin_id: int

class TreasuryApprovalPayload(BaseModel):
    transfer_id: int
    action: str
    admin_id: int

# ==========================================
# 🏆 இன்சென்டிவ் அமைப்புகள் & அறிக்கை API-கள்
# ==========================================
@app.get("/api/admin/incentive-settings")
def api_get_incentive_settings():
    return {"status": "success", "data": get_active_incentive_settings()}

@app.post("/api/admin/incentive-settings")
def api_save_incentive_settings(data: dict):
    try:
        payload = {
            "point_value_inr": float(data.get("point_value_inr", 10.0)),
            "gl_new_per_10k": float(data.get("gl_new_per_10k", 1.0)),
            "gl_close_per_10k": float(data.get("gl_close_per_10k", 1.0)),
            "gold_sale_per_gram": float(data.get("gold_sale_per_gram", 5.0)),
            "old_gold_per_gram": float(data.get("old_gold_per_gram", 3.0)),
            "gss_join_bonus_points": float(data.get("gss_join_bonus_points", 5.0)),
            "gss_per_1k_points": float(data.get("gss_per_1k_points", 1.0)),
            "rd_join_bonus_points": float(data.get("rd_join_bonus_points", 5.0)),
            "rd_per_1k_points": float(data.get("rd_per_1k_points", 1.0)),
            "fd_per_10k": float(data.get("fd_per_10k", 2.0)),
            "updated_at": datetime.now(timezone.utc).isoformat()
        }
        supabase.table("mg_incentive_settings").update(payload).eq("id", 1).execute()
        return {"status": "success", "message": "இன்சென்டிவ் புள்ளி விதிகள் வெற்றிகரமாகச் சேமிக்கப்பட்டன!"}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))
        
@app.get("/api/incentive/report")
def api_get_incentive_report(from_date: str = "", to_date: str = "", branch_id: int = 0, staff_id: int = 0):
    try:
        # 🔒 பயனர் கிளைப் பணியாளரா எனச் சரிபார்த்து, அவருடைய சொந்தக் கிளையை மட்டும் கட்டாயப்படுத்துதல்
        effective_branch_id = int(branch_id or 0)
        if staff_id and int(staff_id) > 0:
            u_chk = supabase.table("mg_staff_users").select("id, role_key, branch_id, can_manage_users").eq("id", int(staff_id)).limit(1).execute().data or []
            if u_chk:
                u_obj = u_chk[0]
                r_up = str(u_obj.get("role_key") or "").upper()
                is_hq_user = r_up in ["HQ_ADMIN", "SUPER_ADMIN", "ADMIN", "MD", "CEO"] or bool(u_obj.get("can_manage_users"))
                if not is_hq_user:
                    effective_branch_id = int(u_obj.get("branch_id") or 1)

        q = supabase.table("mg_staff_incentive_ledger").select("*").order("id", desc=True)
        if from_date:
            q = q.gte("txn_date", from_date)
        if to_date:
            q = q.lte("txn_date", to_date)
        if effective_branch_id > 0:
            q = q.eq("branch_id", effective_branch_id)
        res = q.limit(3000).execute()
        rows = res.data or []

        # ✅ ஆடிட் முடிந்த (audit_status == 'AUDITED') வருகைகளை மட்டுமே கண்டறிதல்
        visits_q = supabase.table("mg_customer_visits").select("id, customer_id, transaction_date, actions_summary, audit_status").eq("audit_status", "AUDITED")
        if from_date:
            visits_q = visits_q.gte("transaction_date", from_date)
        if to_date:
            visits_q = visits_q.lte("transaction_date", to_date)
        if effective_branch_id > 0:
            visits_q = visits_q.eq("branch_id", effective_branch_id)
        audited_visits = visits_q.limit(5000).execute().data or []

        audited_refs = set()
        for v in audited_visits:
            for act_item in extract_visit_action_items(v.get("actions_summary") or ""):
                ref_val = str(act_item.get("ref_no") or "").strip().upper()
                if ref_val and ref_val != "-":
                    audited_refs.add(ref_val)

        audited_visit_ids = {v["id"] for v in audited_visits if v.get("id")}
        if audited_visit_ids:
            v_id_list = list(audited_visit_ids)
            for tbl, col in [
                ("mg_gold_loans", "loan_no"),
                ("mg_gold_purchases", "gp_no"),
                ("mg_gold_sales", "gs_no"),
                ("mg_customer_savings_accounts", "gss_no"),
                ("mg_rd_accounts", "rd_no"),
                ("mg_si_accounts", "si_no"),
            ]:
                try:
                    t_rows = supabase.table(tbl).select(col).in_("visit_id", v_id_list).execute().data or []
                    for tr in t_rows:
                        val = str(tr.get(col) or "").strip().upper()
                        if val:
                            audited_refs.add(val)
                except Exception:
                    continue

        filtered_rows = []
        for r in rows:
            ref_no = str(r.get("ref_no") or "").strip().upper()
            matched_by_ref = bool(ref_no and ref_no in audited_refs)
            matched_by_remarks = any(ref_token and ref_token in str(r.get("remarks") or "").upper() for ref_token in audited_refs)
            if matched_by_ref or matched_by_remarks:
                filtered_rows.append(r)

        staff_res = supabase.table("mg_staff_users").select("id, full_name, username, role_key, is_active, is_branch_manager").execute().data or []
        s_map = {s["id"]: s for s in staff_res}

        br_res = supabase.table("mg_branches").select("id, branch_name").execute().data or []
        b_map = {b["id"]: b.get("branch_name", "-") for b in br_res}

        for r in filtered_rows:
            st_info = s_map.get(r.get("staff_id")) or {
                "full_name": f"Staff #{r.get('staff_id')}",
                "username": "-",
                "role_key": "BRANCH_STAFF",
                "is_active": True,
                "is_branch_manager": False
            }
            r["mg_staff_users"] = st_info
            r["branch_name"] = b_map.get(r.get("branch_id"), "-")

        return {"status": "success", "data": filtered_rows}
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"இன்சென்டிவ் அறிக்கை பிழை: {str(e)}")
        
# ==========================================
# 🧾 கிளை தினசரி செலவு மேலாண்மை (Branch Expenses)
# ==========================================
@app.post("/api/expense/request")
def create_branch_expense(data: dict):
    try:
        branch_id = data.get("branch_id") or 1
        trans_date = data.get("transaction_date") or datetime.now(IST).strftime("%Y-%m-%d")

        day_chk = (
            supabase.table("mg_branch_cash_days")
            .select("status")
            .eq("branch_id", branch_id)
            .eq("business_date", trans_date)
            .execute()
        )
        if day_chk.data and day_chk.data[0].get("status") == "CLOSED":
            raise HTTPException(
                status_code=400, 
                detail=f"⚠️ {trans_date} நாளுக்கான மாலை கணக்கு ஏற்கனவே பூட்டப்பட்டுவிட்டது! இந்தப் பழைய தேதியில் புதிய செலவுகளைப் பதிவு செய்ய முடியாது."
            )

        _validate_doc_memory_limit(data.get("bill_photo"), "செலவு பில் படம்")

        record = {
            "branch_id": branch_id,
            "category": data.get("category"),
            "amount": float(data.get("amount") or 0.0),
            "payment_mode": data.get("payment_mode", "CASH"),
            "reason": data.get("reason"),
            "bill_photo": data.get("bill_photo"),
            "status": "PENDING",
            "created_by": data.get("staff_id"),
            "transaction_date": trans_date,
            "created_at": datetime.now(IST).isoformat()
        }
        res = supabase.table("mg_branch_expenses").insert(record).execute()
        return {"status": "success", "message": "செலவுக் கோரிக்கை தலைமையக ஒப்புதலுக்கு அனுப்பப்பட்டது.", "data": res.data}
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"செலவு பதிவு பிழை: {str(e)}")
        
@app.get("/api/hq/pending-expenses")
def get_pending_expenses():
    try:
        branch_res = supabase.table("mg_branches").select("id, branch_name, branch_code").execute()
        b_map = {b["id"]: b for b in (branch_res.data or [])}

        exp_res = (
            supabase.table("mg_branch_expenses")
            .select("*")
            .eq("status", "PENDING")
            .order("id", desc=True)
            .execute()
        )
        data = exp_res.data or []
        for x in data:
            b = b_map.get(x.get("branch_id"), {})
            x["branch_name"] = b.get("branch_name", f"கிளை #{x.get('branch_id')}")

        return {"status": "success", "data": data}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@app.post("/api/hq/approve-expense")
def approve_branch_expense(data: ExpenseApprovalPayload):
    try:
        status = "APPROVED" if data.action == "APPROVE" else "REJECTED"
        supabase.table("mg_branch_expenses").update({
            "status": status,
            "approved_by": data.admin_id,
            "approved_at": "now()"
        }).eq("id", data.expense_id).execute()

        return {"status": "success", "message": f"செலவு வெற்றிகரமாக '{status}' செய்யப்பட்டது."}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

# API Endpoints
@app.get("/")
def serve_ui():
    if os.path.exists("static/index.html"):
        return FileResponse(
            "static/index.html",
            headers={
                "Cache-Control": "no-store, no-cache, must-revalidate, max-age=0",
                "Pragma": "no-cache",
                "Expires": "0",
            },
        )

@app.get("/hrms")
def serve_mobile_hrms():
    return FileResponse("static/hrms.html")

@app.get("/rms")
def serve_rms_page():
    from fastapi.responses import FileResponse
    return FileResponse("static/rms.html")

@app.get("/esm", include_in_schema=False)
def serve_esm_page():
    return FileResponse("static/esm.html")

@app.api_route("/health", methods=["GET", "HEAD"])
def health_check():
    return {"status": "active", "service": "Enterprise API v6.6"}

# 1. Staff Login (With Device Security Lock & Full Permissions)
@app.post("/api/auth/staff-login")
def staff_unified_login(data: dict):
    try:
        username = str(data.get("username") or "").strip()
        password = str(data.get("password") or "").strip()
        device_token = str(data.get("device_token") or "").strip()
        device_label = str(data.get("device_label") or "").strip()
        user_agent = str(data.get("user_agent") or "").strip()[:250]

        if not username or not password:
            raise HTTPException(status_code=400, detail="பயனர் பெயர் மற்றும் கடவுச்சொல் தேவை.")

        res = (
            supabase.table("mg_staff_users")
            .select("*, mg_branches(branch_name, branch_code)")
            .eq("username", username)
            .eq("password", password)
            .execute()
        )
        if not res.data:
            raise HTTPException(status_code=401, detail="பயனர் பெயர் அல்லது கடவுச்சொல் தவறானது!")

        user = res.data[0]
        if not user.get("is_active", True):
            raise HTTPException(status_code=403, detail="இந்தக் கணக்கு முடக்கப்பட்டுள்ளது.")

        branch_info = user.get("mg_branches") or {}
        role = user.get("role_key", "BRANCH_STAFF")
        is_admin_role = (role in ["HQ_ADMIN", "ADMIN"] or user.get("can_manage_users") is True)

        # 🔒 HQ_ADMIN தவிர மற்ற அனைத்துப் பணியாளர்களுக்கும் அங்கீகரிக்கப்பட்ட சிஸ்டம் (Device Lock) கட்டாயம்
        if not is_admin_role:
            if not device_token:
                raise HTTPException(status_code=403, detail="கணினி அடையாளம் (Device ID) கிடைக்கவில்லை. பக்கத்தை Refresh செய்து மீண்டும் முயலவும்.")

            dev_res = supabase.table("mg_approved_devices").select("*").eq("device_token", device_token).execute().data or []
            if not dev_res:
                b_name = branch_info.get("branch_name") or f"Branch #{user.get('branch_id')}"
                auto_label = device_label or f"{b_name} - PC ({username})"
                supabase.table("mg_approved_devices").insert({
                    "device_token": device_token,
                    "device_label": auto_label,
                    "branch_id": user.get("branch_id") or 1,
                    "requested_by_username": username,
                    "requested_by_name": user.get("full_name") or username,
                    "user_agent": user_agent,
                    "status": "PENDING"
                }).execute()
                raise HTTPException(
                    status_code=403,
                    detail=f"🔒 இந்தக் கணினிக்கு இன்னும் HQ Admin அனுமதி அளிக்கப்படவில்லை!\n\nDevice ID: {device_token[:12]}...\nதலைமையக அட்மின் Approve செய்த பிறகே இந்தக் கணினியில் உள்நுழைய முடியும்."
                )

            dev_row = dev_res[0]
            dev_status = str(dev_row.get("status") or "PENDING").upper()
            if dev_status == "PENDING":
                raise HTTPException(
                    status_code=403,
                    detail=f"⏳ இந்தக் கணினி ({dev_row.get('device_label')}) தலைமையக ஒப்புதலுக்காகக் காத்திருக்கிறது (Pending HQ Approval)."
                )
            elif dev_status != "APPROVED":
                raise HTTPException(
                    status_code=403,
                    detail="🚫 இந்தக் கணினிக்கான அனுமதி ரத்து செய்யப்பட்டுள்ளது (Blocked). நிர்வாகத்தைத் தொடர்பு கொள்ளவும்."
                )

        user_profile = {
            "id": user["id"],
            "username": user["username"],
            "full_name": user["full_name"],
            "role_key": role,
            "branch_id": user.get("branch_id") or 1,
            "branch_code": branch_info.get("branch_code", "BR"),
            "branch_name": branch_info.get("branch_name", "Branch"),
            "is_branch_manager": bool(user.get("is_branch_manager", False)),
            "permissions": {
                "can_access_counter": True if is_admin_role else bool(user.get("can_access_counter", True)),
                "can_approve_kyc": True if is_admin_role else bool(user.get("can_approve_kyc", False)),
                "can_approve_updates": True if is_admin_role else bool(user.get("can_approve_updates", False)),
                "can_manage_users": True if is_admin_role else bool(user.get("can_manage_users", False)),
                "can_approve_otp_exempt": True if is_admin_role else bool(user.get("can_approve_otp_exempt", False)),
                "can_approve_packet_otp_exempt": True if is_admin_role else bool(user.get("can_approve_packet_otp_exempt", False)),
                "can_approve_expenses": True if is_admin_role else bool(user.get("can_approve_expenses", False)),
                "can_manage_treasury": True if is_admin_role else bool(user.get("can_manage_treasury", False)),
                "can_manage_bank_transfers": bool(user.get("can_manage_bank_transfers", False)),
                "can_approve_rebate": True if is_admin_role else bool(user.get("can_approve_rebate", False)),
                "can_manage_gp_stock": True if is_admin_role else bool(user.get("can_manage_gp_stock", False)),
                "can_approve_gss_benefit": True if is_admin_role else bool(user.get("can_approve_gss_benefit", False)),
                "can_access_hq_packets": bool(user.get("can_access_hq_packets", False)),
                "can_approve_hq_packets": bool(user.get("can_approve_hq_packets", False)),
                "can_audit_documents": True if is_admin_role else bool(user.get("can_audit_documents", False)),
                "can_view_loan_reminders": bool(user.get("can_view_loan_reminders", False)),
                "can_view_360_search": bool(user.get("can_view_360_search", False)),
                "can_view_bank_passbook": bool(user.get("can_view_bank_passbook", False)),
                "can_access_mis": bool(user.get("can_access_mis", False)),
                "can_access_mis_incentive": bool(user.get("can_access_mis_incentive", False)),
                "can_access_website_cms": bool(user.get("can_access_website_cms", False)),
                "can_manage_bullion": bool(user.get("can_manage_bullion", False)),
                "can_view_bullion_dashboard": bool(user.get("can_view_bullion_dashboard", False) or user.get("can_manage_bullion", False)),
                "can_bullion_melt": bool(user.get("can_bullion_melt", False) or user.get("can_manage_bullion", False)),
                "can_bullion_refine": bool(user.get("can_bullion_refine", False) or user.get("can_manage_bullion", False)),
                "can_bullion_vendor": bool(user.get("can_bullion_vendor", False) or user.get("can_manage_bullion", False)),
                "can_bullion_stock": bool(user.get("can_bullion_stock", False) or user.get("can_manage_bullion", False)),
                "can_crm_upload": bool(user.get("can_crm_upload", False)),
                "can_crm_telecaller": bool(user.get("can_crm_telecaller", False)),
                "can_crm_branch": bool(user.get("can_crm_branch", False)),
                "can_view_internal_audit_tab": bool(
                    user.get("can_view_internal_audit_tab", False)
                    or user.get("can_audit_documents", False)
                    or user.get("can_audit_doc_hub", False)
                    or user.get("can_audit_branch_form", False)
                    or user.get("can_audit_hq_monitor", False)
                ),
                "can_audit_doc_hub": bool(user.get("can_audit_doc_hub", False) or user.get("can_audit_documents", False)),
                "can_audit_branch_form": bool(user.get("can_audit_branch_form", False) or user.get("can_audit_documents", False)),
                "can_audit_hq_monitor": bool(user.get("can_audit_hq_monitor", False) or user.get("can_audit_documents", False)),
                "can_ams_hq_approve": bool(user.get("can_ams_hq_approve", False)),
                "can_ams_branch_view_req": bool(user.get("can_ams_branch_view_req", False)),
                "can_ams_create_asset": bool(user.get("can_ams_create_asset", False)),
                "can_ams_print": bool(user.get("can_ams_print", False)),
                "can_rms_admin": bool(user.get("can_rms_admin", False)),
                "can_rms_quality": bool(user.get("can_rms_quality", False)),
                "can_rms_notice": bool(user.get("can_rms_notice", False)),
                "can_rms_branch": bool(user.get("can_rms_branch", False)),
                "can_rms_set_auction_date": True if is_admin_role else bool(user.get("can_rms_set_auction_date", False)),
                "can_rms_purity_risk": True if is_admin_role else bool(user.get("can_rms_purity_risk", False)),
                "can_rms_call_confirm": True if is_admin_role else bool(user.get("can_rms_call_confirm", False)),
                "can_rms_rpad_entry": True if is_admin_role else bool(user.get("can_rms_rpad_entry", False)),
                "can_rms_hold_request": True if is_admin_role else bool(user.get("can_rms_hold_request", False)),
                "can_rms_hold_approve": True if is_admin_role else bool(user.get("can_rms_hold_approve", False)),
                "can_rms_auction_mark": True if is_admin_role else bool(user.get("can_rms_auction_mark", False)),
                "can_rms_release_request": True if is_admin_role else bool(user.get("can_rms_release_request", False)),
                "can_rms_release_approve": True if is_admin_role else bool(user.get("can_rms_release_approve", False)),
                "can_rms_print_notice": True if is_admin_role else bool(user.get("can_rms_print_notice", False)),
                "can_rms_bulk_auction": True if is_admin_role else bool(user.get("can_rms_bulk_auction", False)),
                "can_access_director_branch": bool(user.get("can_access_director_branch", False)),
                "can_access_director_hq": True if is_admin_role else bool(user.get("can_access_director_hq", False)),
            }
        }
        return {"status": "success", "message": "உள்நுழைவு முடிந்தது!", "user": user_profile}
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"உள்நுழைவு பிழை: {str(e)}")


@app.get("/api/admin/devices")
def get_admin_registered_devices():
    try:
        rows = supabase.table("mg_approved_devices").select("*").order("id", desc=True).execute().data or []
        branches = supabase.table("mg_branches").select("id, branch_name").execute().data or []
        b_map = {b["id"]: b["branch_name"] for b in branches}
        for r in rows:
            r["branch_name"] = b_map.get(r.get("branch_id"), "Head Office")
        return {"status": "success", "data": rows}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/api/admin/device/{device_id}/action")
def admin_process_device_approval(device_id: int, data: dict):
    try:
        action = str(data.get("action") or "").upper()  # APPROVE | BLOCK | DELETE
        label = str(data.get("device_label") or "").strip()
        admin_id = int(data.get("admin_id") or 1)

        if action == "DELETE":
            supabase.table("mg_approved_devices").delete().eq("id", device_id).execute()
            return {"status": "success", "message": "🗑️ கணினிப் பதிவு நீக்கப்பட்டது."}

        upd = {
            "status": "APPROVED" if action == "APPROVE" else "BLOCKED",
            "approved_by": admin_id,
            "approved_at": datetime.now(IST).isoformat()
        }
        if label:
            upd["device_label"] = label

        supabase.table("mg_approved_devices").update(upd).eq("id", device_id).execute()
        return {
            "status": "success",
            "message": "✅ கணினிக்கு அனுமதி அளிக்கப்பட்டது!" if action == "APPROVE" else "🚫 கணினி முடக்கப்பட்டது!"
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

# 2. Customer Search
@app.get("/api/customer/search")
def search_customer(query: str = Query(..., min_length=1), branch_id: int = Query(...)):
    try:
        clean_query = query.strip()
        db_query = supabase.table("mg_customers").select("*").eq("branch_id", branch_id)
        if clean_query.isdigit():
            res = db_query.ilike("mobile", f"%{clean_query}%").limit(10).execute()
        else:
            res = db_query.ilike("name", f"%{clean_query}%").limit(10).execute()
        return {"status": "success", "count": len(res.data or []), "data": res.data or []}
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"தேடல் பிழை: {str(e)}")
        
# 3. Next Loan Number (நடப்புக் கடன்கள் + கூடை + நிறுத்திவைக்கப்பட்ட கடன்களில் பெரிய எண்ணுடன் +1 கூட்டுதல்)
@app.get("/api/loan/next-loan-no")
def get_next_loan_no(branch_id: int = Query(...)):
    try:
        branch_res = supabase.table("mg_branches").select("branch_code").eq("id", branch_id).execute()
        if not branch_res.data:
            raise HTTPException(status_code=404, detail="கிளை விபரம் கிடைக்கவில்லை.")
        branch_code = branch_res.data[0]["branch_code"].strip().upper()

        max_num = 0

        loans_rows = _fetch_all_rows_paginated("mg_gold_loans", "loan_no", eq_filters={"branch_id": branch_id})
        for row in loans_rows:
            lno = str(row.get("loan_no") or "").strip().upper()
            if "/" in lno:
                tail = lno.split("/")[-1]
                if tail.isdigit():
                    max_num = max(max_num, int(tail))

        dev_res = (
            supabase.table("mg_loan_deviation_approvals")
            .select("loan_no, status")
            .eq("branch_id", branch_id)
            .in_("status", ["PENDING", "APPROVED"])
            .execute()
        )
        for row in (dev_res.data or []):
            lno = str(row.get("loan_no") or "").strip().upper()
            if "/" in lno:
                tail = lno.split("/")[-1]
                if tail.isdigit():
                    max_num = max(max_num, int(tail))

        next_count = max_num + 1
        formatted_loan_no = f"{branch_code}/{next_count:04d}"
        return {
            "status": "success",
            "branch_code": branch_code,
            "next_loan_no": formatted_loan_no,
            "count": next_count
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"கடன் எண் பிழை: {str(e)}")

@app.get("/api/customer/{customer_id}/profile")
def get_customer_light_profile(customer_id: int):
    try:
        res = (
            supabase.table("mg_customers")
            .select(
                "id, name, mobile, alt_mobile, guardian_name, relation_type, "
                "address, id_proof_type, id_proof_no, nominee_name, nominee_relation, "
                "nominee_mobile, customer_photo, kyc_status, branch_id, is_active"
            )
            .eq("id", customer_id)
            .limit(1)
            .execute()
        )
        if not res.data:
            raise HTTPException(status_code=404, detail="வாடிக்கையாளர் விபரம் கிடைக்கவில்லை.")
        return {"status": "success", "data": res.data[0]}
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"வாடிக்கையாளர் விபரம் பெறும் பிழை: {str(e)}")
        
@app.get("/api/customer/{customer_id}/active-loans")
def get_customer_active_loans(customer_id: int):
    try:
        res = (
            supabase.table("mg_gold_loans")
            .select("*, mg_gold_loan_items(*)")
            .eq("customer_id", customer_id)
            .eq("status", "ACTIVE")
            .order("id", desc=False)
            .execute()
        )
        loans = res.data or []
        if not loans:
            return {"status": "success", "data": []}

        loan_ids = [ln["id"] for ln in loans if ln.get("id")]

        # ⚡ அனைத்து கடன்களின் வட்டி வரவுகளையும் ஒரே ஒரு Query-ல் எடுத்தல்
        rep_by_loan = {}
        try:
            all_reps = (
                supabase.table("mg_loan_repayments")
                .select("*")
                .in_("loan_id", loan_ids)
                .order("id", desc=False)
                .execute()
                .data or []
            )
            for r in all_reps:
                rep_by_loan.setdefault(r.get("loan_id"), []).append(r)
        except Exception:
            pass

        valid_active_loans = []
        for loan in loans:
            is_auctioned_loan = (
                str(loan.get("status") or "").upper() == "AUCTIONED"
                or str(loan.get("closed_reason") or "").upper() == "AUCTIONED"
            )
            if is_auctioned_loan:
                loan["status"] = "AUCTIONED"
                loan["repayment_history"] = []
                loan["mg_gold_loan_items"] = []
                loan["rms_info"] = {"stage": "AUCTIONED"}
                valid_active_loans.append(loan)
                continue

            history = rep_by_loan.get(loan["id"], [])
            total_prin_paid = sum(float(h.get("principal_paid") or 0) for h in history)
            orig_amt = float(loan.get("loan_amount") or 0)
            has_full_closure = any(str(h.get("action_type") or "").upper() == "FULL_CLOSURE" for h in history)

            if has_full_closure or (orig_amt > 0 and total_prin_paid >= orig_amt):
                last_dt = history[-1].get("transaction_date") if history else None
                supabase.table("mg_gold_loans").update({
                    "status": "CLOSED",
                    "outstanding_principal": 0,
                    "closed_date": last_dt
                }).eq("id", loan["id"]).execute()
                if loan.get("loan_no"):
                    supabase.table("mg_gold_packets").update({"is_loan_closed": True}).eq("loan_no", loan["loan_no"]).execute()
                continue

            loan["repayment_history"] = history
            valid_active_loans.append(loan)

        # ⚡ நடப்புக் கடன்களுக்கு மட்டும் RMS கட்டுப்பாடுகளை இணைத்தல்
        open_valid_ids = [
            ln["id"] for ln in valid_active_loans
            if ln.get("id") and str(ln.get("status") or "").upper() != "AUCTIONED"
        ]
        if open_valid_ids:
            try:
                ctrls = (
                    supabase.table("mg_rms_loan_controls")
                    .select("*")
                    .in_("loan_id", open_valid_ids)
                    .execute()
                    .data or []
                )
                ctrl_by_loan = {c.get("loan_id"): c for c in ctrls if c.get("loan_id")}
                now_ist = datetime.now(IST)
                today_str = now_ist.strftime("%Y-%m-%d")

                for loan in valid_active_loans:
                    if str(loan.get("status") or "").upper() == "AUCTIONED":
                        continue
                    c_row = ctrl_by_loan.get(loan["id"]) or {}
                    sched_dt = str(c_row.get("scheduled_auction_date") or "")[:10]
                    is_auction_now = bool(sched_dt and sched_dt <= today_str and c_row.get("current_stage") != "AUCTIONED")

                    raw_rel_status = str(c_row.get("release_req_status") or "NONE").upper()
                    penal_val = float(c_row.get("hq_penal_interest") or 0.0)
                    n_chg_val = float(c_row.get("hq_notice_charge") or 0.0)
                    app_at_raw = c_row.get("release_approved_at") or c_row.get("updated_at")

                    is_12h_valid = False
                    hours_left = 0.0
                    if raw_rel_status == "APPROVED" and app_at_raw:
                        try:
                            s_dt = str(app_at_raw).strip().replace("Z", "+00:00")
                            dt_parsed = datetime.fromisoformat(s_dt)
                            if dt_parsed.tzinfo is None:
                                dt_parsed = dt_parsed.replace(tzinfo=IST)
                            elapsed_hours = (now_ist - dt_parsed.astimezone(IST)).total_seconds() / 3600.0
                            if 0 <= elapsed_hours <= 12.0:
                                is_12h_valid = True
                                hours_left = round(12.0 - elapsed_hours, 1)
                            else:
                                raw_rel_status = "EXPIRED"
                                if c_row.get("id"):
                                    supabase.table("mg_rms_loan_controls").update({
                                        "release_req_status": "EXPIRED"
                                    }).eq("id", c_row["id"]).execute()
                        except Exception:
                            is_12h_valid = False

                    loan["rms_info"] = {
                        "stage": "AUCTION" if is_auction_now else (c_row.get("current_stage") or "NORMAL"),
                        "scheduled_auction_date": sched_dt or None,
                        "is_low_purity": bool(c_row.get("is_low_purity", False)),
                        "quality_remarks": c_row.get("quality_remarks") or "",
                        "hold_status": c_row.get("hold_status") or "NONE",
                        "hold_until_date": c_row.get("hold_until_date"),
                        "release_req_status": raw_rel_status,
                        "release_12h_valid": is_12h_valid,
                        "release_hours_left": hours_left,
                        "release_approved_at": app_at_raw,
                        "release_req_notes": c_row.get("release_req_notes") or "",
                        "hq_penal_interest": penal_val,
                        "hq_notice_charge": n_chg_val,
                        "auction_sale_amount": float(c_row.get("auction_sale_amount") or 0.0),
                        "auctioned_date": c_row.get("auctioned_date")
                    }
            except Exception as rms_link_err:
                print("RMS active loan attach note:", rms_link_err)

        return {"status": "success", "data": valid_active_loans}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

# 4. New Gold Loan
@app.post("/api/loan/new-pawn")
def create_new_pawn(data: dict):
    try:
        branch_id = data.get("branch_id") or 1
        trans_date = data.get("transaction_date") or datetime.now(IST).strftime("%Y-%m-%d")

        check_day = (
            supabase.table("mg_branch_cash_days")
            .select("status")
            .eq("branch_id", branch_id)
            .eq("business_date", trans_date)
            .execute()
        )
        if check_day.data and check_day.data[0].get("status") == "CLOSED":
            raise HTTPException(status_code=400, detail="இந்த நாளுக்கான கணக்கு ஏற்கனவே பூட்டப்பட்டுவிட்டது (CLOSED). புதிய அடகு வைக்க முடியாது!")

        items = data.get("items") or []
        if not items:
            raise HTTPException(status_code=400, detail="நகைகளைச் சேர்க்கவும்.")

        total_gross = sum(float(i.get("gross_weight") if isinstance(i, dict) else getattr(i, "gross_weight", 0) or 0) for i in items)
        total_net = sum(float(i.get("net_weight") if isinstance(i, dict) else getattr(i, "net_weight", 0) or 0) for i in items)
        
        loan_amt = float(data.get("loan_amount") or 0.0)
        charges_amt = float(data.get("charges_amount") or 0.0)
        net_payable = loan_amt - charges_amt
        ornament_img = upload_base64_to_storage(data.get("ornament_photo") or data.get("photo_url"), folder="loan_photos")
        loan_no_clean = str(data.get("loan_no") or "").strip()

        loan_record = {
            "loan_no": loan_no_clean,
            "customer_id": data.get("customer_id"),
            "scheme_name": data.get("scheme_name"),
            "total_gross_weight": round(total_gross, 3),
            "total_net_weight": round(total_net, 3),
            "loan_amount": loan_amt,
            "charges_amount": charges_amt,
            "net_payable_amount": net_payable,
            "photo_url": ornament_img,
            "ornament_photo": ornament_img,
            "branch_id": branch_id,
            "status": "ACTIVE",
            "visit_id": data.get("visit_id"),
            "transaction_date": trans_date,
            "outstanding_principal": loan_amt,
            "last_interest_paid_date": trans_date,
            "created_at": datetime.now(IST).isoformat()
        }
        res_loan = supabase.table("mg_gold_loans").insert(loan_record).execute()
        if not res_loan.data:
            raise HTTPException(status_code=500, detail="கடன் பதிவு தோல்வியடைந்தது.")
        new_loan_id = res_loan.data[0]["id"]

        items_payload = []
        for i in items:
            if isinstance(i, dict):
                items_payload.append({
                    "loan_id": new_loan_id,
                    "item_type": str(i.get("item_type") or "").strip(),
                    "item_count": int(i.get("item_count") or 1),
                    "gross_weight": float(i.get("gross_weight") or 0.0),
                    "net_weight": float(i.get("net_weight") or 0.0),
                    "purity": i.get("purity")
                })
            else:
                items_payload.append({
                    "loan_id": new_loan_id,
                    "item_type": str(getattr(i, "item_type", "")).strip(),
                    "item_count": int(getattr(i, "item_count", 1)),
                    "gross_weight": float(getattr(i, "gross_weight", 0.0)),
                    "net_weight": float(getattr(i, "net_weight", 0.0)),
                    "purity": getattr(i, "purity", None)
                })

        supabase.table("mg_gold_loan_items").insert(items_payload).execute()
        return {"status": "success", "message": "நகைக்கடன் கார்ட்டில் சேர்க்கப்பட்டது.", "loan_id": new_loan_id, "net_payable": net_payable}
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"கடன் உருவாக்கம் பிழை: {str(e)}")

# நாள் நிலையைச் சரிபார்த்தல்
@app.get("/api/cash-day/status")
def get_cash_day_status(branch_id: int, date: Optional[str] = None, date_str: Optional[str] = None):
    try:
        target_date = date or date_str or datetime.now(IST).strftime("%Y-%m-%d")

        res = (
            supabase.table("mg_branch_cash_days")
            .select("*")
            .eq("branch_id", branch_id)
            .eq("business_date", target_date)
            .execute()
        )

        if res.data and len(res.data) > 0:
            row = res.data[0]
            is_closed = (row.get("status") == "CLOSED")
            return {
                "status": "success",
                "business_date": target_date,
                "opening_balance": float(row.get("opening_balance") or 0.0),
                "is_closed": is_closed,
                "data": row
            }

        # 🔒 கடைசியாக CLOSED செய்யப்பட்ட தேதிக்கு முந்தைய பழைய தேதிகளையும் தானாகவே பூட்டுதல்
        latest_closed = (
            supabase.table("mg_branch_cash_days")
            .select("business_date, closing_balance")
            .eq("branch_id", branch_id)
            .eq("status", "CLOSED")
            .order("business_date", desc=True)
            .limit(1)
            .execute()
        )
        if latest_closed.data and target_date <= str(latest_closed.data[0]["business_date"]):
            c_bal = float(latest_closed.data[0].get("closing_balance") or 0.0)
            return {
                "status": "success",
                "business_date": target_date,
                "opening_balance": c_bal,
                "is_closed": True,
                "data": {"business_date": target_date, "status": "CLOSED", "closing_balance": c_bal}
            }

        prev_day = (
            supabase.table("mg_branch_cash_days")
            .select("*")
            .eq("branch_id", branch_id)
            .lt("business_date", target_date)
            .order("business_date", desc=True)
            .limit(1)
            .execute()
        )

        auto_opening = 0.0
        if prev_day.data:
            auto_opening = float(prev_day.data[0].get("closing_balance") or prev_day.data[0].get("opening_balance") or 0.0)

        ins_res = supabase.table("mg_branch_cash_days").insert({
            "branch_id": branch_id,
            "business_date": target_date,
            "opening_balance": auto_opening,
            "status": "OPEN",
            "created_at": datetime.now(IST).isoformat()
        }).execute()

        new_row = ins_res.data[0] if ins_res.data else None
        return {
            "status": "success",
            "business_date": target_date,
            "opening_balance": auto_opening,
            "is_closed": False,
            "data": new_row
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"நாள் நிலை அறியும் பிழை: {str(e)}")
        
def _to_ist_hhmm(dt_val):
    if not dt_val:
        return "--:--"
    try:
        s = str(dt_val).strip().replace("Z", "+00:00")
        dt = datetime.fromisoformat(s)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(IST).strftime("%H:%M")
    except Exception:
        s = str(dt_val)
        return s[11:16] if len(s) >= 16 else "--:--"
        
# 6. Day Report
@app.get("/api/cash-day/report")
def get_cash_day_report(branch_id: int, date_str: str):
    import re
    try:
        branch_name = "Branch"
        branch_code = "BR"
        try:
            br_res = supabase.table("mg_branches").select("branch_name, branch_code").eq("id", branch_id).execute()
            if br_res.data:
                if br_res.data[0].get("branch_name"):
                    branch_name = br_res.data[0].get("branch_name")
                if br_res.data[0].get("branch_code"):
                    branch_code = str(br_res.data[0].get("branch_code")).strip().upper()
        except Exception:
            pass

        opening_bal = 0.0
        try:
            prev_closed = (
                supabase.table("mg_branch_cash_days")
                .select("closing_balance")
                .eq("branch_id", branch_id)
                .lt("business_date", date_str)
                .eq("status", "CLOSED")
                .order("business_date", desc=True)
                .limit(1)
                .execute()
            )
            if prev_closed.data:
                opening_bal = float(prev_closed.data[0].get("closing_balance") or 0.0)
        except Exception as e:
            print("Opening balance fetch err:", e)

        unified_entries = []
        tot_cash_in = 0.0
        tot_cash_out = 0.0
        tot_bank_in = 0.0
        tot_bank_out = 0.0

        # ✅ குறிப்பிட்ட பரிவர்த்தனை தேதி (transaction_date == date_str) கொண்ட வருகைகளை மட்டுமே எடுத்தல்
        all_visits = []
        try:
            v_res = (
                supabase.table("mg_customer_visits")
                .select("*")
                .eq("branch_id", branch_id)
                .eq("transaction_date", date_str)
                .in_("status", ["VERIFIED", "PENDING_HQ"])
                .order("id", desc=False)
                .execute()
            )
            all_visits = v_res.data or []
        except Exception as v_err:
            print("Visits fetch error:", v_err)

        cust_ids = [v["customer_id"] for v in all_visits if v.get("customer_id")]
        cust_map = {}
        if cust_ids:
            try:
                c_res = supabase.table("mg_customers").select("id, name, mobile").in_("id", cust_ids).execute()
                for c in (c_res.data or []):
                    cust_map[c["id"]] = c
            except Exception:
                pass

        # ✅ அன்றைய தேதியில் உருவான உண்மையான நகைக்கடன் எண்களை (Loan No) எடுத்தல்
        visit_loans_map = {}
        cust_loans_map = {}
        try:
            l_res = (
                supabase.table("mg_gold_loans")
                .select("visit_id, customer_id, loan_no")
                .eq("branch_id", branch_id)
                .eq("transaction_date", date_str)
                .order("id", desc=False)
                .execute()
            )
            for ln in (l_res.data or []):
                lno = ln.get("loan_no")
                if not lno:
                    continue
                if ln.get("visit_id"):
                    visit_loans_map.setdefault(ln["visit_id"], []).append(lno)
                if ln.get("customer_id"):
                    cust_loans_map.setdefault(ln["customer_id"], []).append(lno)
        except Exception as l_err:
            print("Day report loans map err:", l_err)

        for idx_v, v in enumerate(all_visits, start=1):
            cid = v.get("customer_id")
            cust_info = cust_map.get(cid, {})
            c_name = cust_info.get("name") or "வாடிக்கையாளர்"
            v_id_val = v.get("id")
            v_code = f"VST/{branch_code}/{v_id_val}"

            net_amt = float(v.get("net_amount") or 0.0)
            cash_val = float(v.get("cash_amount") or 0.0)
            bank_val = float(v.get("bank_amount") or 0.0)
            direction = str(v.get("direction") or "OUTWARD").upper()

            if cash_val == 0.0 and bank_val == 0.0 and net_amt > 0.0:
                cash_val = net_amt

            c_in = c_out = b_in = b_out = 0.0
            if direction in ["OUTWARD", "COMPANY_PAYABLE"]:
                c_out = cash_val
                b_out = bank_val
                tot_cash_out += cash_val
                tot_bank_out += bank_val
            else:
                c_in = cash_val
                b_in = bank_val
                tot_cash_in += cash_val
                tot_bank_in += bank_val

            created_t = v.get("created_at")
            t_str = _to_ist_hhmm(created_t)

            # ✅ 'புதிய அடகு #1' என்பதற்குப் பதிலாக உண்மையான கடன் எண்ணை (KMK/xxxx) இணைத்தல்
            act_text = v.get("actions_summary") or "Pledge (புதிய நகைக் கடன்)"
            if "புதிய அடகு" in act_text:
                real_lnos = visit_loans_map.get(v_id_val) or cust_loans_map.get(cid) or []
                for real_lno in real_lnos:
                    act_text = re.sub(r"புதிய அடகு #\d+", real_lno, act_text, count=1)

            g_in_val = (c_in + b_in) if (c_in + b_in) > 0 else 0.0
            g_out_val = (c_out + b_out) if (c_out + b_out) > 0 else 0.0

            # ✅ ₹0 நிகரத் தொகை (Zero-Cash Adjustment / மறு-அடகு) வருகைக்கு வரவு/பற்று தொகையைக் கணக்கிடுதல்
            if g_in_val == 0.0 and g_out_val == 0.0 and v_id_val:
                adj_in = 0.0
                adj_out = 0.0
                try:
                    gl_rows = supabase.table("mg_gold_loans").select("loan_amount, charges_amount").eq("visit_id", v_id_val).execute().data or []
                    for r in gl_rows:
                        adj_out += float(r.get("loan_amount") or 0.0)
                        adj_in += float(r.get("charges_amount") or 0.0)
                except Exception:
                    pass
                try:
                    rp_rows = supabase.table("mg_loan_repayments").select("principal_paid, interest_paid, other_charges, auction_notice_charges, discount_amount").eq("visit_id", v_id_val).execute().data or []
                    for r in rp_rows:
                        adj_in += (
                            float(r.get("principal_paid") or 0.0)
                            + float(r.get("interest_paid") or 0.0)
                            + float(r.get("other_charges") or 0.0)
                            + float(r.get("auction_notice_charges") or 0.0)
                            - float(r.get("discount_amount") or 0.0)
                        )
                except Exception:
                    pass
                try:
                    rd_rows = supabase.table("mg_rd_transactions").select("amount_paid").eq("visit_id", v_id_val).execute().data or []
                    for r in rd_rows:
                        adj_in += float(r.get("amount_paid") or 0.0)
                except Exception:
                    pass
                try:
                    sb_rows = supabase.table("mg_sb_transactions").select("txn_type, amount").eq("visit_id", v_id_val).execute().data or []
                    for r in sb_rows:
                        amt_sb = float(r.get("amount") or 0.0)
                        if str(r.get("txn_type") or "").upper() in ("WITHDRAWAL", "WITHDRAW", "DEBIT", "DR"):
                            adj_out += amt_sb
                        else:
                            adj_in += amt_sb
                except Exception:
                    pass

                # வரவும் பற்றும் சமமாக உள்ள ₹0 வருகை என்பதால், இரு பக்கமும் துல்லியமாகக் காட்டுதல்
                eq_val = max(adj_in, adj_out)
                if eq_val > 0:
                    g_in_val = eq_val
                    g_out_val = eq_val

            unified_entries.append({
                "time": t_str,
                "visit_no": v_code,
                "entry_type": "வணிக வருகை",
                "party_name": c_name,
                "activity": act_text,
                "gross_in": g_in_val,
                "gross_out": g_out_val,
                "cash_change": (-c_out) if c_out > 0 else (c_in if c_in > 0 else 0.0),
                "bank_change": (-b_out) if b_out > 0 else (b_in if b_in > 0 else 0.0),
                "raw_time": created_t or str(v_id_val)
            })

        # ✅ குறிப்பிட்ட transaction_date == date_str கொண்ட செலவுகள் மட்டும்
        try:
            exp_res = (
                supabase.table("mg_branch_expenses")
                .select("*")
                .eq("branch_id", branch_id)
                .eq("transaction_date", date_str)
                .eq("status", "APPROVED")
                .execute()
            )
            for e in (exp_res.data or []):
                amt = float(e.get("amount") or 0.0)
                e_mode = str(e.get("payment_mode") or "CASH").upper()
                e_time = e.get("created_at")
                t_str = _to_ist_hhmm(e_time)
                if e_mode == "CASH":
                    tot_cash_out += amt
                    c_chg, b_chg = -amt, 0.0
                else:
                    tot_bank_out += amt
                    c_chg, b_chg = 0.0, -amt

                unified_entries.append({
                    "time": t_str,
                    "visit_no": "-",
                    "entry_type": "கிளை செலவு",
                    "party_name": e.get("category", "செலவு"),
                    "activity": e.get("reason") or "அங்கீகரிக்கப்பட்ட செலவு",
                    "gross_in": 0.0,
                    "gross_out": amt,
                    "cash_change": c_chg,
                    "bank_change": b_chg,
                    "raw_time": e_time
                })
        except Exception as e_err:
            print("Expenses report err:", e_err)

        # ✅ குறிப்பிட்ட transaction_date == date_str கொண்ட பணப் பரிமாற்றங்கள் மட்டும்
        try:
            tr_res = (
                supabase.table("mg_treasury_transfers")
                .select("*")
                .eq("branch_id", branch_id)
                .eq("transaction_date", date_str)
                .eq("status", "APPROVED")
                .execute()
            )
            type_names = {
                'BRANCH_TO_HQ': ('HQ பணப் பட்டுவாடா', 'கிளை ➔ தலைமை அலுவலகம்'),
                'HQ_TO_BRANCH': ('HQ நிதி ஒதுக்கீடு', 'தலைமையக நிதி வரவு'),
                'CASH_TO_BANK': ('வங்கி டெபாசிட்', 'ரொக்கம் ➔ வங்கி'),
                'BANK_TO_CASH': ('வங்கி வித்ராயல்', 'வங்கி ➔ கிளை ரொக்கம்')
            }
            for t in (tr_res.data or []):
                amt = float(t.get("amount") or 0.0)
                ttype = t.get("transfer_type")
                t_time = t.get("created_at")
                t_str = _to_ist_hhmm(t_time)
                t_title, t_desc = type_names.get(ttype, ('பணப் பரிமாற்றம்', ttype))

                if ttype in ['HQ_TO_BRANCH', 'BANK_TO_CASH']:
                    tot_cash_in += amt
                    c_chg, g_in, g_out = amt, amt, 0.0
                else:
                    tot_cash_out += amt
                    c_chg, g_in, g_out = -amt, 0.0, amt

                unified_entries.append({
                    "time": t_str,
                    "visit_no": "-",
                    "entry_type": t_title,
                    "party_name": t.get("carrier_person") or "பணப் பரிமாற்றம்",
                    "activity": t_desc,
                    "gross_in": g_in,
                    "gross_out": g_out,
                    "cash_change": c_chg,
                    "bank_change": 0.0,
                    "raw_time": t_time
                })
        except Exception as t_err:
            print("Treasury report err:", t_err)
        # ✅ குறிப்பிட்ட txn_date == date_str கொண்ட அங்கீகரிக்கப்பட்ட இதர வரவுகள் (Other Income - Cash)
        try:
            inc_res = (
                supabase.table("mg_other_incomes")
                .select("*")
                .eq("branch_id", branch_id)
                .eq("txn_date", date_str)
                .eq("status", "APPROVED")
                .execute()
            )
            for inc in (inc_res.data or []):
                amt = float(inc.get("amount") or 0.0)
                inc_time = inc.get("created_at")
                t_str = _to_ist_hhmm(inc_time)
                tot_cash_in += amt

                unified_entries.append({
                    "time": t_str,
                    "visit_no": "-",
                    "entry_type": "இதர வரவு",
                    "party_name": inc.get("income_head") or "இதர வரவு",
                    "activity": inc.get("remarks") or "அங்கீகரிக்கப்பட்ட இதர வரவு",
                    "gross_in": amt,
                    "gross_out": 0.0,
                    "cash_change": amt,
                    "bank_change": 0.0,
                    "raw_time": inc_time
                })
        except Exception as inc_err:
            print("Other income report err:", inc_err)

        # ✅ குறிப்பிட்ட txn_date == date_str கொண்ட அங்கீகரிக்கப்பட்ட உரிமையாளர் ரொக்க வரவு/பற்று (Director Cash In/Out)
        try:
            dir_res = (
                supabase.table("mg_director_transactions")
                .select("*")
                .eq("branch_id", branch_id)
                .eq("txn_date", date_str)
                .eq("status", "APPROVED")
                .in_("txn_type", ["OWNER_CASH_IN", "OWNER_CASH_OUT"])
                .execute()
            )
            for d_row in (dir_res.data or []):
                amt = float(d_row.get("amount") or 0.0)
                d_type = str(d_row.get("txn_type") or "").upper()
                d_time = d_row.get("created_at")
                t_str = _to_ist_hhmm(d_time)
                d_name = d_row.get("director_name") or "Director"
                d_note = d_row.get("remarks") or d_row.get("txn_no") or ""

                if d_type == "OWNER_CASH_IN":
                    tot_cash_in += amt
                    unified_entries.append({
                        "time": t_str,
                        "visit_no": d_row.get("txn_no") or "-",
                        "entry_type": "உரிமையாளர் வரவு",
                        "party_name": d_name,
                        "activity": f"உரிமையாளர் ரொக்க உள்ளீடு ({d_note})".strip(),
                        "gross_in": amt,
                        "gross_out": 0.0,
                        "cash_change": amt,
                        "bank_change": 0.0,
                        "raw_time": d_time
                    })
                else:
                    tot_cash_out += amt
                    unified_entries.append({
                        "time": t_str,
                        "visit_no": d_row.get("txn_no") or "-",
                        "entry_type": "உரிமையாளர் பற்று",
                        "party_name": d_name,
                        "activity": f"உரிமையாளர் ரொக்க எடுப்பு ({d_note})".strip(),
                        "gross_in": 0.0,
                        "gross_out": amt,
                        "cash_change": -amt,
                        "bank_change": 0.0,
                        "raw_time": d_time
                    })
        except Exception as dir_err:
            print("Director cash report err:", dir_err)

        unified_entries.sort(key=lambda x: str(x.get("raw_time") or ""))
        calc_closing = opening_bal + tot_cash_in - tot_cash_out

        return {
            "status": "success",
            "branch_name": branch_name,
            "opening_balance": opening_bal,
            "total_cash_in": tot_cash_in,
            "total_cash_out": tot_cash_out,
            "total_bank_in": tot_bank_in,
            "total_bank_out": tot_bank_out,
            "calculated_closing": calc_closing,
            "entries": unified_entries
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"அறிக்கை கணக்கீட்டுப் பிழை: {str(e)}")
        
@app.get("/api/cash-day/next-business-date")
def get_next_business_date(branch_id: int):
    try:
        last_closed = (
            supabase.table("mg_branch_cash_days")
            .select("business_date")
            .eq("branch_id", branch_id)
            .eq("status", "CLOSED")
            .order("business_date", desc=True)
            .limit(1)
            .execute()
        )
        if last_closed.data:
            last_date_str = last_closed.data[0]["business_date"]
            last_dt = datetime.strptime(last_date_str, "%Y-%m-%d")
            next_date = (last_dt + timedelta(days=1)).strftime("%Y-%m-%d")
            return {"status": "success", "suggested_date": next_date, "last_closed_date": last_date_str}
        else:
            today_str = datetime.now(IST).strftime("%Y-%m-%d")
            return {"status": "success", "suggested_date": today_str, "last_closed_date": None}
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"தேதி அறிவதில் பிழை: {str(e)}")

@app.get("/api/cash-day/validate-date-sequence")
def validate_date_sequence(branch_id: int, selected_date: str):
    try:
        last_closed = (
            supabase.table("mg_branch_cash_days")
            .select("business_date")
            .eq("branch_id", branch_id)
            .eq("status", "CLOSED")
            .order("business_date", desc=True)
            .limit(1)
            .execute()
        )
        if last_closed.data:
            last_date_str = last_closed.data[0]["business_date"]
            last_dt = datetime.strptime(last_date_str, "%Y-%m-%d")
            allowed_dt = last_dt + timedelta(days=1)
            allowed_date_str = allowed_dt.strftime("%Y-%m-%d")
            sel_dt = datetime.strptime(selected_date, "%Y-%m-%d")
            if sel_dt > allowed_dt:
                return {
                    "is_valid": False,
                    "allowed_date": allowed_date_str,
                    "message": f"⚠️ தொடர் நாள் விதிமீறல்: {last_date_str} நாளுக்குப் பிறகு அடுத்த வேலை நாளான {allowed_date_str}-ஐ மட்டுமே முடிக்க முடியும்."
                }
        return {"is_valid": True, "message": "அனுமதிக்கப்பட்டது"}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@app.post("/api/cash-day/close")
def close_cash_day(data: dict):
    try:
        branch_id = data.get("branch_id") or 1
        business_date = data.get("business_date") or datetime.now(IST).strftime("%Y-%m-%d")
        closing_balance = float(data.get("closing_balance") or 0.0)
        calc_sys_cash = float(data.get("calculated_system_cash") or 0.0)
        staff_id = data.get("staff_id") or 1
        denoms = data.get("denominations") or {}
        # 🔒 தலைமையக ஒப்புதல் நிலுவை (Pending) இருந்தால் மாலை கணக்கு முடிக்கத் தடை
        pend_v = supabase.table("mg_customer_visits").select("id").eq("branch_id", branch_id).eq("transaction_date", business_date).eq("status", "PENDING_HQ").execute().data or []
        pend_e = supabase.table("mg_branch_expenses").select("id").eq("branch_id", branch_id).eq("transaction_date", business_date).eq("status", "PENDING").execute().data or []
        pend_t = supabase.table("mg_treasury_transfers").select("id").eq("branch_id", branch_id).eq("transaction_date", business_date).eq("status", "PENDING").execute().data or []
        pend_i = supabase.table("mg_other_incomes").select("id").eq("branch_id", branch_id).eq("txn_date", business_date).eq("status", "PENDING").execute().data or []

        if pend_v or pend_e or pend_t or pend_i:
            raise HTTPException(
                status_code=400,
                detail=f"⚠️ {business_date} தேதியில் தலைமையக ஒப்புதல் நிலுவையில் உள்ளது! (வருகை: {len(pend_v)}, செலவு: {len(pend_e)}, பணப் பரிமாற்றம்: {len(pend_t)}, இதர வரவு: {len(pend_i)}). முதலில் பென்டிங்கைச் சரிசெய்த பின் மாலை கணக்கு முடிக்கவும்."
            )

        diff = round(closing_balance - calc_sys_cash, 2)
        if diff != 0.0:
            raise HTTPException(
                status_code=400, 
                detail=f"கணினியின்படி இருக்க வேண்டிய ரொக்கமும் (₹{calc_sys_cash:,.2f}) தாள்களின் தொகையும் (₹{closing_balance:,.2f}) சமமாக இல்லை!"
            )

        opening = 0.0
        try:
            prev_day_res = (
                supabase.table("mg_branch_cash_days")
                .select("closing_balance, opening_balance")
                .eq("branch_id", branch_id)
                .lt("business_date", business_date)
                .order("business_date", desc=True)
                .limit(1)
                .execute()
            )
            if prev_day_res.data:
                opening = float(prev_day_res.data[0].get("closing_balance") or prev_day_res.data[0].get("opening_balance") or 0.0)
        except Exception as pe:
            print("Previous closing balance fetch error:", pe)

        day_res = (
            supabase.table("mg_branch_cash_days")
            .select("id, status")
            .eq("branch_id", branch_id)
            .eq("business_date", business_date)
            .execute()
        )

        if day_res.data and day_res.data[0].get("status") == "CLOSED":
            raise HTTPException(status_code=400, detail=f"{business_date} நாளுக்கான கணக்கு ஏற்கனவே பூட்டப்பட்டுவிட்டது (CLOSED).")

        now_time = datetime.now(IST).isoformat()
        if day_res.data:
            day_id = day_res.data[0]["id"]
            supabase.table("mg_branch_cash_days").update({
                "closing_balance": closing_balance,
                "calculated_system_cash": calc_sys_cash,
                "status": "CLOSED",
                "closed_by": staff_id,
                "closed_at": now_time
            }).eq("id", day_id).execute()
        else:
            supabase.table("mg_branch_cash_days").insert({
                "branch_id": branch_id,
                "business_date": business_date,
                "opening_balance": opening,
                "closing_balance": closing_balance,
                "calculated_system_cash": calc_sys_cash,
                "status": "CLOSED",
                "opened_by": staff_id,
                "closed_by": staff_id,
                "created_at": now_time,
                "closed_at": now_time
            }).execute()

        if denoms:
            try:
                supabase.table("mg_cash_denominations").insert({
                    "branch_id": branch_id,
                    "business_date": business_date,
                    "record_type": "DAY_CLOSE",
                    "c_500": denoms.get("c_500", 0),
                    "c_200": denoms.get("c_200", 0),
                    "c_100": denoms.get("c_100", 0),
                    "c_50": denoms.get("c_50", 0),
                    "c_20": denoms.get("c_20", 0),
                    "c_10": denoms.get("c_10", 0),
                    "c_coins": denoms.get("c_coins", 0),
                    "total_amount": closing_balance
                }).execute()
            except Exception:
                pass

        return {
            "status": "success",
            "message": f"{business_date} மாலை கணக்கு வெற்றிகரமாக முடிக்கப்பட்டு லாக் செய்யப்பட்டது!",
            "closing_balance": closing_balance,
            "difference": 0.0
        }
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"மாலை கணக்கு முடிப்பதில் பிழை: {str(e)}")

# 8. Counter Live Visits Table
@app.get("/api/customer/branch-visits")
def get_branch_visits(branch_id: int = Query(...), date: str = Query(...)):
    try:
        visits_res = (
            supabase.table("mg_customer_visits")
            .select("*, mg_customers(name, mobile)")
            .eq("branch_id", branch_id)
            .order("id", desc=True)
            .limit(30)
            .execute()
        )
        return {"status": "success", "data": visits_res.data or []}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@app.post("/api/customer/visit")
def log_customer_visit(data: CustomerVisitEntry):
    try:
        selected_date = getattr(data, 'transaction_date', None) or datetime.now(IST).strftime("%Y-%m-%d")
        now_ist = datetime.now(IST).isoformat()

        day_check = (
            supabase.table("mg_branch_cash_days")
            .select("status")
            .eq("branch_id", data.branch_id)
            .eq("business_date", selected_date)
            .execute()
        )
        if day_check.data and day_check.data[0].get("status") == "CLOSED":
            raise HTTPException(
                status_code=400, 
                detail=f"தேதி {selected_date}-க்கான மாலை கணக்கு முடிக்கப்பட்டுவிட்டது (Day Closed)."
            )

        # ✅ ஏற்கனவே இந்த வாடிக்கையாளருக்கு அன்றைய தேதியில் காலி IN_PROGRESS வருகை இருந்தால் அதையே மீண்டும் பயன்படுத்துதல்
        existing_open = (
            supabase.table("mg_customer_visits")
            .select("*")
            .eq("customer_id", data.customer_id)
            .eq("branch_id", data.branch_id)
            .eq("transaction_date", selected_date)
            .eq("status", "IN_PROGRESS")
            .order("id", desc=True)
            .limit(1)
            .execute()
            .data or []
        )
        if existing_open:
            return {"status": "success", "message": "நடப்பு வருகை தொடர்கிறது.", "data": existing_open[0]}

        record = {
            "customer_id": data.customer_id,
            "branch_id": data.branch_id,
            "purpose": data.purpose,
            "transaction_date": selected_date,
            "created_at": now_ist,
            "status": "IN_PROGRESS",
            "audit_status": "PENDING",
            "otp_exemption_status": "NONE",
            "otp_exempted": False
        }
        res = supabase.table("mg_customer_visits").insert(record).execute()
        if not res.data:
            raise HTTPException(status_code=500, detail="வருகைப் பதிவு தோல்வியடைந்தது.")
        return {"status": "success", "message": "வருகை துவங்கியது.", "data": res.data[0]}
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"வருகைப் பதிவு பிழை: {str(e)}")
        
# 9. OTP Exemption System
@app.post("/api/otp/request-exemption")
def request_otp_exemption(data: OtpExemptRequestPayload):
    try:
        clean_reason = (data.reason or "").strip()
        if not clean_reason:
            raise HTTPException(status_code=400, detail="விலக்குக் கோருவதற்கான காரணத்தை உள்ளிடவும்.")

        _retry_db_call(
            lambda: supabase.table("mg_customer_visits").update({
                "otp_exemption_status": "REQUESTED",
                "purpose": f"OTP விலக்குக் கோரிக்கை: {clean_reason}"
            }).eq("id", data.visit_id).execute()
        )
        return {"status": "success", "message": "OTP விலக்குக் கோரிக்கை தலைமையகத்திற்கு அனுப்பப்பட்டது."}
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=503, detail=f"விலக்குக் கோரிக்கை பிழை: {str(e)}")

@app.get("/api/hq/pending-otp-exemptions")
def get_pending_otp_exemptions():
    try:
        cust_map = get_cached_customer_map()

        res = _run_with_errno11_retry(
            lambda: supabase.table("mg_customer_visits")
            .select("id, customer_id, branch_id, purpose, transaction_date, otp_exemption_status, status")
            .eq("otp_exemption_status", "REQUESTED")
            .order("id", desc=True)
            .execute()
        )
        visits_data = res.data or []
        for v in visits_data:
            c = cust_map.get(v.get("customer_id"), {})
            c_name = c.get("name") or f"வாடிக்கையாளர் #{v.get('customer_id')}"
            c_mobile = c.get("mobile") or "-"
            v["mg_customers"] = {"name": c_name, "mobile": c_mobile}
            v["customer_name"] = c_name
            v["customer_mobile"] = c_mobile

        return {"status": "success", "data": visits_data}
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"OTP விலக்கு பட்டியல் பிழை: {str(e)}")


@app.get("/api/hq/pending-treasury-transfers")
def get_pending_treasury_transfers():
    try:
        branch_res = _run_with_errno11_retry(
            lambda: supabase.table("mg_branches").select("id, branch_name").execute()
        )
        b_map = {b["id"]: b.get("branch_name") for b in (branch_res.data or [])}

        bank_res = _run_with_errno11_retry(
            lambda: supabase.table("mg_company_banks").select("id, bank_name, account_no").execute()
        )
        bk_map = {b["id"]: f"{b['bank_name']} ({b['account_no']})" for b in (bank_res.data or [])}

        # ⚡ வேகத்திற்காக பெரிய proof_doc படத்தைத் தவிர்த்து அத்தியாவசிய விவரங்களை மட்டும் எடுத்தல்
        res = _run_with_errno11_retry(
            lambda: supabase.table("mg_treasury_transfers")
            .select("id, transfer_type, from_source, to_destination, branch_id, company_bank_id, amount, carrier_person, reference_no, notes, status, transaction_date, created_at")
            .eq("status", "PENDING")
            .order("id", desc=True)
            .execute()
        )
        data = res.data or []
        for x in data:
            x["branch_name"] = b_map.get(x.get("branch_id"), f"கிளை #{x.get('branch_id')}")
            if x.get("company_bank_id"):
                x["company_bank_label"] = bk_map.get(x.get("company_bank_id"), "-")

        return {"status": "success", "data": data}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))
        
@app.get("/api/hq/visit-details/{visit_id}")
def get_visit_details_for_hq(visit_id: int):
    try:
        visit_res = supabase.table("mg_customer_visits").select("*").eq("id", visit_id).execute()
        if not visit_res.data:
            raise HTTPException(status_code=404, detail="வருகை விபரம் கிடைக்கவில்லை")
        visit = visit_res.data[0]

        cust_res = supabase.table("mg_customers").select("*").eq("id", visit["customer_id"]).execute()
        customer = cust_res.data[0] if cust_res.data else {}

        branch_res = supabase.table("mg_branches").select("branch_name, branch_code").eq("id", visit.get("branch_id", 1)).execute()
        branch = branch_res.data[0] if branch_res.data else {}

        # 1. இந்த வருகையில் உருவான அனைத்து நகைக்கடன்கள் & நகைப் படங்கள்
        loans = (
            supabase.table("mg_gold_loans")
            .select("*, mg_gold_loan_items(*)")
            .eq("visit_id", visit_id)
            .order("id", desc=False)
            .execute()
            .data or []
        )

        # 2. இந்த வருகையில் கட்டப்பட்ட வட்டி / பகுதி அசல் / கடன் முடிப்புகள்
        repayments = (
            supabase.table("mg_loan_repayments")
            .select("*")
            .eq("visit_id", visit_id)
            .order("id", desc=False)
            .execute()
            .data or []
        )
        if repayments:
            loan_ids = list({r.get("loan_id") for r in repayments if r.get("loan_id")})
            lno_map = {}
            if loan_ids:
                l_rows = supabase.table("mg_gold_loans").select("id, loan_no").in_("id", loan_ids).execute().data or []
                lno_map = {x["id"]: x.get("loan_no", "-") for x in l_rows}
            for r in repayments:
                r["loan_no"] = lno_map.get(r.get("loan_id"), f"Loan #{r.get('loan_id')}")

        # 3. பழைய தங்கம் வாங்குதல் (GP), நகை விற்பனை (GS), GSS, RD, SI விவரங்கள்
        gold_purchases = supabase.table("mg_gold_purchases").select("*").eq("visit_id", visit_id).execute().data or []
        gold_sales = supabase.table("mg_gold_sales").select("*").eq("visit_id", visit_id).execute().data or []
        gss_txns = supabase.table("mg_savings_transactions").select("*").eq("visit_id", visit_id).execute().data or []
        rd_txns = supabase.table("mg_rd_transactions").select("*").eq("visit_id", visit_id).execute().data or []
        si_payouts = supabase.table("mg_si_return_payouts").select("*").eq("visit_id", visit_id).execute().data or []

        # 4. பணப் பட்டுவாடா & ரொக்கத் தாள்கள் விபரம்
        settle_res = (
            supabase.table("mg_transaction_settlements")
            .select("*, mg_cash_denominations(*)")
            .eq("customer_id", visit["customer_id"])
            .eq("transaction_date", visit.get("transaction_date"))
            .order("id", desc=True)
            .limit(1)
            .execute()
        )
        settlement = settle_res.data[0] if settle_res.data else {}

        otp_res = (
            supabase.table("mg_transaction_otps")
            .select("*")
            .eq("customer_id", visit["customer_id"])
            .order("id", desc=True)
            .limit(1)
            .execute()
        )
        otp_info = otp_res.data[0] if otp_res.data else {}

        return {
            "status": "success",
            "visit": visit,
            "customer": customer,
            "branch": branch,
            "loans": loans,
            "repayments": repayments,
            "gold_purchases": gold_purchases,
            "gold_sales": gold_sales,
            "gss_txns": gss_txns,
            "rd_txns": rd_txns,
            "si_payouts": si_payouts,
            "settlement": settlement,
            "otp_info": otp_info
        }
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))
        
@app.post("/api/hq/approve-otp-exemption")
def approve_otp_exemption(data: OtpExemptApprovalPayload):
    try:
        status = "APPROVED" if data.action == "APPROVE" else "REJECTED"
        _retry_db_call(
            lambda: supabase.table("mg_customer_visits").update({
                "otp_exemption_status": status,
                "otp_exempted": (status == "APPROVED")
            }).eq("id", data.visit_id).execute()
        )
        return {"status": "success", "message": f"OTP விலக்கு '{status}' செய்யப்பட்டது."}
    except Exception as e:
        raise HTTPException(status_code=503, detail=str(e))

@app.get("/api/otp/exemption-status")
def check_otp_exemption_status(visit_id: int = Query(...)):
    try:
        res = supabase.table("mg_customer_visits").select("otp_exemption_status, otp_exempted").eq("id", visit_id).execute()
        if res.data:
            return {"status": "success", "data": res.data[0]}
        return {"status": "success", "data": {"otp_exemption_status": "NONE", "otp_exempted": False}}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

# 10. Settle with OTP (+ Automatic Gold Packet Lifecycle & Staff Incentive Integration)
@app.post("/api/otp/send")
def trigger_otp_sms(payload: SendOtpPayload):
    cust_chk = supabase.table("mg_customers").select("kyc_status").eq("id", payload.customer_id).execute()
    if not cust_chk.data or cust_chk.data[0].get("kyc_status") != "VERIFIED":
        raise HTTPException(status_code=403, detail="⚠️ வாடிக்கையாளரின் KYC சரிபார்ப்பு இன்னும் முடியவில்லை (PENDING)! தலைமையக ஒப்புதலுக்குப் பிறகே OTP அனுப்ப முடியும்.")
    otp_code = str(random.randint(100000, 999999))
    txn_type = "receive" if payload.direction == "COMPANY_PAYABLE" else "pay"
    success, msg = send_fast2sms_otp(payload.mobile, otp_code, payload.customer_name, payload.net_amount, txn_type)
    if not success:
        raise HTTPException(status_code=502, detail=f"SMS பிழை: {msg}")
    supabase.table("mg_transaction_otps").insert({
        "customer_id": payload.customer_id,
        "mobile": payload.mobile,
        "otp_code": otp_code,
        "net_amount": payload.net_amount,
        "txn_type": txn_type,
        "is_verified": False
    }).execute()
    return {"status": "success", "message": "OTP SMS அனுப்பப்பட்டது."}

def _extract_rpc_error_detail(err: Exception, marker: str) -> str:
    raw = getattr(err, "message", None) or str(err)
    if marker in raw:
        after = raw.split(marker, 1)[1].strip()
        return after.split("',", 1)[0].split('",', 1)[0].rstrip("'\"} ").strip()
    return raw


@app.post("/api/transaction/settle-with-otp")
def settle_with_otp(data: SettleWithOtpPayload):
    try:
        txn_date = data.transaction_date or datetime.now(IST).strftime("%Y-%m-%d")

        # பிரவுசர் checkout_token அனுப்பாவிட்டால் (பழைய cached tab), visit_id அடிப்படையில் fallback token உருவாக்குதல்
        raw_token = (data.checkout_token or "").strip()
        if not raw_token and data.visit_id:
            digest = hashlib.sha256(
                f"{data.customer_id}|{data.branch_id}|{txn_date}|{data.net_amount}|{data.direction}".encode("utf-8")
            ).hexdigest()[:16]
            raw_token = f"v{int(data.visit_id)}-{digest}"

        rpc_payload = {
            "customer_id": int(data.customer_id),
            "branch_id": int(data.branch_id or 1),
            "visit_id": int(data.visit_id) if data.visit_id else None,
            "checkout_token": raw_token or None,
            "otp_code": (data.otp_code or "").strip() or None,
            "is_exempted": bool(data.is_exempted),
            "net_amount": float(data.net_amount or 0),
            "direction": str(data.direction or "OUTWARD").strip().upper(),
            "settlement_type": str(data.settlement_type or "CASH").strip().upper(),
            "cash_amount": float(data.cash_amount or 0),
            "bank_amount": float(data.bank_amount or 0),
            "bank_ref_no": (data.bank_ref_no or "").strip() or None,
            "bank_name": (data.bank_name or "").strip() or None,
            "denominations": data.denominations.model_dump() if data.denominations else None,
            "transaction_date": txn_date,
            "actions_summary": data.actions_summary,
            "business_source_staff_id": int(data.business_source_staff_id) if data.business_source_staff_id else None,
            "cart_items": data.cart_items or [],
        }

        # checkout_token இருப்பதால் Errno 11 retry பாதுகாப்பானது
        res = _retry_db_read(
            lambda: supabase.rpc("settle_visit_atomic", {"p_payload": rpc_payload}).execute()
        )
        out = res.data or {}
        if isinstance(out, list):
            out = out[0] if out else {}

        if not out or out.get("status") != "success":
            raise RuntimeError(f"பரிவர்த்தனை முடிவு கிடைக்கவில்லை: {out}")

        settled_vid = out.get("visit_id")
        if settled_vid and not out.get("idempotent_replay"):
            try:
                supabase.table("mg_customer_visits").update({"draft_cart_json": None}).eq("id", int(settled_vid)).execute()
            except Exception:
                pass

        warnings_list = []
        if not out.get("idempotent_replay"):
            for inc_kw in (out.get("pending_incentives") or []):
                try:
                    record_incentive_points(**inc_kw)
                except Exception as inc_err:
                    warnings_list.append(f"Incentive note: {str(inc_err)}")

            # ✅ பரிவர்த்தனை முடிந்ததும், இந்த வாடிக்கையாளரின் APPROVED LTV Deviation-ஐ USED என மாற்றுதல்
            try:
                dev_rows = (
                    supabase.table("mg_loan_deviation_approvals")
                    .select("*")
                    .eq("customer_id", int(data.customer_id))
                    .eq("branch_id", int(data.branch_id or 1))
                    .execute()
                    .data or []
                )
                for dr in dev_rows:
                    st_col = "status" if "status" in dr else "approval_status"
                    if str(dr.get(st_col) or "").strip().upper() == "APPROVED":
                        supabase.table("mg_loan_deviation_approvals").update({
                            st_col: "USED"
                        }).eq("id", dr["id"]).execute()
            except Exception as dev_err:
                print("LTV Deviation USED update note:", dev_err)

        return {
            "status": "success",
            "idempotent_replay": bool(out.get("idempotent_replay", False)),
            "message": out.get("message") or "பரிவர்த்தனை வெற்றிகரமாக முடிந்தது!",
            "settlement_id": out.get("settlement_id"),
            "visit_id": out.get("visit_id"),
            "created_loan_nos": out.get("created_loan_nos") or [],
            "warnings": warnings_list,
        }
    except HTTPException:
        raise
    except Exception as e:
        err_msg = str(e)
        if "CONFLICT:" in err_msg:
            raise HTTPException(status_code=409, detail=_extract_rpc_error_detail(e, "CONFLICT:"))
        if "FORBIDDEN:" in err_msg:
            raise HTTPException(status_code=403, detail=_extract_rpc_error_detail(e, "FORBIDDEN:"))
        if "BAD_REQUEST:" in err_msg:
            raise HTTPException(status_code=400, detail=_extract_rpc_error_detail(e, "BAD_REQUEST:"))

        _send_telegram_error_alert(
            "settle-with-otp Atomic Rollback பிழை",
            f"Customer: {data.customer_id} | Branch: {data.branch_id} | Visit: {data.visit_id}\nError: {err_msg}"
        )
        raise HTTPException(
            status_code=500,
            detail=f"தீர்வுப் பிழை (அனைத்துப் பதிவுகளும் தானாக ரத்து செய்யப்பட்டன): {err_msg}"
        )
        
# =========================================================================
# 🔐 நகைக்கடன் பாக்கெட் & லாக்கர் மேலாண்மை (Gold Packet Lifecycle APIs)
# =========================================================================

PACKET_SAFE_COLS = (
    "id, loan_id, loan_no, previous_loan_no, customer_id, branch_id, "
    "packet_status, current_location, is_loan_closed, is_handed_over, handed_over_at, "
    "handover_otp, handover_otp_exempt_status, handover_otp_exempt_reason, "
    "bank_name, bank_locker_name, bank_loan_ref, bank_pledge_amount, bank_charges_amount, "
    "bank_verify_status, bank_initiated_by, pending_request_type, pending_request_status, "
    "pending_request_data, audit_notes, is_auctioned, auction_disposal_type, auction_details, "
    "is_partial_split, bank_pledged_net_wt, hq_remaining_net_wt, hq_vault_box_no, "
    "split_merge_status, split_merged_at, split_merged_by, created_at, updated_at"
)


@app.get("/api/hq/packets/{packet_id}/photos")
def get_single_gold_packet_photos(packet_id: int, loan_no: str = ""):
    try:
        q = supabase.table("mg_gold_packets").select(
            "id, loan_id, loan_no, bank_name, bank_locker_name, bank_loan_ref, pending_request_data, audit_notes, bank_token_photo, bank_redeem_receipt_photo"
        )
        if packet_id and int(packet_id) > 0:
            q = q.eq("id", int(packet_id))
        elif loan_no:
            q = q.eq("loan_no", loan_no.strip())
        else:
            raise HTTPException(status_code=400, detail="Packet ID அல்லது Loan No அவசியம்.")

        res = q.limit(1).execute()
        if not res.data:
            raise HTTPException(status_code=404, detail="பாக்கெட் புகைப்பட விபரம் கிடைக்கவில்லை.")

        pkt_data = dict(res.data[0])
        loan_details = {}
        ornament_items = []

        try:
            l_id = pkt_data.get("loan_id")
            l_no = str(pkt_data.get("loan_no") or loan_no or "").strip()
            l_rows = []
            if l_id:
                l_rows = (
                    supabase.table("mg_gold_loans")
                    .select("id, loan_no, scheme_name, total_gross_weight, total_net_weight, loan_amount, transaction_date, status")
                    .eq("id", int(l_id))
                    .limit(1)
                    .execute()
                    .data or []
                )
            if not l_rows and l_no:
                l_rows = (
                    supabase.table("mg_gold_loans")
                    .select("id, loan_no, scheme_name, total_gross_weight, total_net_weight, loan_amount, transaction_date, status")
                    .ilike("loan_no", l_no)
                    .limit(1)
                    .execute()
                    .data or []
                )

            if l_rows:
                loan_details = l_rows[0]
                ornament_items = (
                    supabase.table("mg_gold_loan_items")
                    .select("id, item_type, item_count, gross_weight, net_weight, purity")
                    .eq("loan_id", loan_details["id"])
                    .order("id", desc=False)
                    .execute()
                    .data or []
                )
        except Exception as loan_fetch_err:
            print("Packet loan ornament fetch note:", loan_fetch_err)

        pkt_data["loan_details"] = loan_details
        pkt_data["ornament_items"] = ornament_items
        return {"status": "success", "data": pkt_data}
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"பாக்கெட் படம் பெறும் பிழை: {str(e)}")


@app.get("/api/packets/list")
def get_gold_packets(branch_id: Optional[int] = None, role: str = "BRANCH"):
    try:
        # 1. அனைத்து வாடிக்கையாளர்களையும் (id, name, mobile மட்டும்) முழுமையாக எடுத்தல்
        c_map = get_cached_customer_map()

        br_res = supabase.table("mg_branches").select("id, branch_name, branch_code").execute()
        b_map = {b["id"]: b for b in (br_res.data or [])}

        # ரத்து செய்யப்பட்ட (CANCELLED) கடன்களின் எண்களைப் பெறுதல்
        cancelled_loan_nos = set()
        try:
            c_loans = _fetch_all_rows_paginated("mg_gold_loans", "loan_no, status", eq_filters={"status": "CANCELLED"})
            for cl in c_loans:
                if cl.get("loan_no"):
                    cancelled_loan_nos.add(str(cl["loan_no"]).strip().upper())
        except Exception:
            pass

        # 2. 1,000-க்கும் மேற்பட்ட அனைத்துப் பாக்கெட்டுகளையும் (2,000+) படங்கள் தவிர்த்து எடுத்தல்
        eq_flt = {}
        if role != "HQ" and branch_id:
            eq_flt["branch_id"] = branch_id

        all_pkts = _fetch_all_rows_paginated(
            "mg_gold_packets",
            PACKET_SAFE_COLS,
            eq_filters=eq_flt if eq_flt else None,
            order_col="id",
            desc=True
        )

        packets = []
        for p in all_pkts:
            if str(p.get("packet_status") or "").strip().upper() == "CANCELLED":
                continue
            lno_clean = str(p.get("loan_no") or "").strip().upper()
            if lno_clean in cancelled_loan_nos:
                continue
            c_info = c_map.get(p.get("customer_id"), {"name": "-", "mobile": "-"})
            p["mg_customers"] = c_info
            p["customer_name"] = c_info["name"]
            p["customer_mobile"] = c_info["mobile"]
            p["mg_branches"] = b_map.get(p.get("branch_id"), {"branch_name": "-", "branch_code": "BR"})
            p["has_token_photo"] = bool(
                p.get("bank_verify_status") in ("PENDING_PLEDGE_VERIFY", "VERIFIED", "PENDING_REDEEM_VERIFY")
                or p.get("current_location") in ("BANK_LOCKER", "BANK_AND_HQ")
                or p.get("bank_loan_ref")
            )
            p["has_redeem_photo"] = bool(
                p.get("bank_verify_status") == "PENDING_REDEEM_VERIFY"
                or (p.get("audit_notes") and "மீட்க" in str(p.get("audit_notes")))
            )
            packets.append(p)

        return {"status": "success", "data": packets}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))
        
@app.post("/api/packets/dispatch-to-hq")
def dispatch_packets_to_hq(data: dict):
    try:
        loan_nos = data.get("loan_nos") or []
        carrier = str(data.get("carrier_person") or "").strip()
        staff_id = data.get("staff_id") or 1
        if not loan_nos or not carrier:
            raise HTTPException(status_code=400, detail="பாக்கெட்டுகள் மற்றும் கொண்டு செல்பவர் பெயர் அவசியம்.")

        now_t = datetime.now(IST).isoformat()
        sent_count = 0
        for lno in loan_nos:
            pkt_res = supabase.table("mg_gold_packets").select("*").eq("loan_no", lno).execute()
            if not pkt_res.data:
                continue
            pkt = pkt_res.data[0]
            if pkt.get("is_handed_over") or pkt.get("packet_status") != "AT_BRANCH_NEW":
                continue

            supabase.table("mg_gold_packets").update({
                "packet_status": "IN_TRANSIT_TO_HQ",
                "current_location": "TRANSIT",
                "updated_at": now_t
            }).eq("id", pkt["id"]).execute()

            supabase.table("mg_gold_packet_movements").insert({
                "packet_id": pkt["id"],
                "loan_no": lno,
                "action_type": "DISPATCH_TO_HQ",
                "from_location": "BRANCH",
                "to_location": "HQ_VAULT",
                "carrier_person": carrier,
                "performed_by": staff_id,
                "remarks": f"கிளையிலிருந்து HQ-க்கு அனுப்பப்பட்டது (கொண்டு செல்பவர்: {carrier})"
            }).execute()
            sent_count += 1

        if sent_count == 0:
            raise HTTPException(status_code=400, detail="தேர்வு செய்த பாக்கெட்டுகள் அனுப்பும் நிலையில் இல்லை!")
        return {"status": "success", "message": f"{sent_count} பாக்கெட்டுகள் தலைமையகத்திற்கு அனுப்பப்பட்டன!"}
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@app.post("/api/hq/packets/receive-vault")
def receive_packets_hq_vault(data: dict):
    try:
        loan_nos = data.get("loan_nos") or []
        staff_id = data.get("staff_id") or 1
        now_t = datetime.now(IST).isoformat()
        for lno in loan_nos:
            pkt_res = supabase.table("mg_gold_packets").select("*").eq("loan_no", lno).execute()
            if not pkt_res.data:
                continue
            pkt = pkt_res.data[0]
            supabase.table("mg_gold_packets").update({
                "packet_status": "AT_HQ_VAULT",
                "current_location": "HQ_VAULT",
                "updated_at": now_t
            }).eq("id", pkt["id"]).execute()

            supabase.table("mg_gold_packet_movements").insert({
                "packet_id": pkt["id"],
                "loan_no": lno,
                "action_type": "HQ_VAULT_VERIFIED",
                "from_location": pkt.get("current_location") or "TRANSIT",
                "to_location": "HQ_VAULT",
                "verified_by_hq": True,
                "performed_by": staff_id,
                "remarks": "தலைமையக லாக்கரில் பாக்கெட் வாரியாகச் சரிபார்க்கப்பட்டு வைக்கப்பட்டது"
            }).execute()
            
            return {"status": "success", "message": f"{len(loan_nos)} பாக்கெட்டுகள் சரிபார்க்கப்பட்டு HQ லாக்கரில் வைக்கப்பட்டன."}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@app.post("/api/hq/packets/bank-pledge")
def pledge_packets_in_bank(data: dict):
    try:
        loan_nos = data.get("loan_nos") or []
        comp_bank_id = int(data.get("company_bank_id") or 0)
        locker_name = str(data.get("bank_locker_name") or "").strip()
        bank_loan_ref = str(data.get("bank_loan_ref") or "-").strip()
        pledge_date = str(data.get("bank_pledge_date") or datetime.now(IST).strftime("%Y-%m-%d")).strip()[:10]
        total_received = float(data.get("total_received_amount") or 0)
        bank_charges = float(data.get("bank_charges") or 0)
        token_photo = upload_base64_to_storage(data.get("token_photo"), folder="packet_photos")
        staff_id = int(data.get("staff_id") or 1)

        if not loan_nos or not comp_bank_id or total_received <= 0:
            raise HTTPException(status_code=400, detail="நிறுவன வங்கி, தொகை மற்றும் பாக்கெட்டுகளைச் சரியாக உள்ளிடவும்.")
        if not locker_name:
            raise HTTPException(status_code=400, detail="🔐 வங்கி லாக்கர் பெயரைக் (Locker Name) கட்டாயம் தேர்வு செய்யவும்!")
        if not token_photo:
            raise HTTPException(status_code=400, detail="📸 வங்கி அளித்த டோக்கன் படத்தைக் கட்டாயம் பதிவேற்றவும்!")

        bk_res = supabase.table("mg_company_banks").select("bank_name, account_no").eq("id", comp_bank_id).execute()
        bank_name = f"{bk_res.data[0]['bank_name']} ({bk_res.data[0]['account_no']})" if bk_res.data else "Company Bank"

        valid_packets = []
        for lno in loan_nos:
            pkt_res = supabase.table("mg_gold_packets").select(PACKET_SAFE_COLS).eq("loan_no", lno).execute()
            if not pkt_res.data:
                continue
            pkt = pkt_res.data[0]
            if pkt.get("current_location") != "HQ_VAULT" or pkt.get("packet_status") != "AT_HQ_VAULT":
                raise HTTPException(
                    status_code=400,
                    detail=f"❌ பாக்கெட் ({lno}) தலைமையக லாக்கரில் (HQ_VAULT) இல்லை! HQ லாக்கரில் உள்ள பாக்கெட்டுகளை மட்டுமே வங்கி லாக்கரில் வைக்க முடியும்."
                )
            valid_packets.append(pkt)

        now_t = datetime.now(IST).isoformat()
        for pkt in valid_packets:
            supabase.table("mg_gold_packets").update({
                "bank_verify_status": "PENDING_PLEDGE_VERIFY",
                "bank_initiated_by": staff_id,
                "bank_token_photo": token_photo,
                "pending_request_type": "BANK_PLEDGE_VERIFY",
                "pending_request_status": "PENDING",
                "pending_request_data": {
                    "bank_name": bank_name,
                    "bank_locker_name": locker_name,
                    "bank_loan_ref": bank_loan_ref,
                    "bank_pledge_date": pledge_date,
                    "total_received": total_received,
                    "bank_charges": bank_charges,
                    "company_bank_id": comp_bank_id,
                    "packet_count": len(valid_packets),
                    "is_partial_split": False
                },
                "audit_notes": f"வங்கி லாக்கர் வைப்பு ({bank_name} - {locker_name} | நாள்: {pledge_date}) - 2-வது HQ சரிபார்ப்பு நிலுவை",
                "updated_at": now_t
            }).eq("id", pkt["id"]).execute()

        return {"status": "success", "message": f"{len(valid_packets)} பாக்கெட்டுகள் [{locker_name}] லாக்கரில் ({pledge_date}) வைக்கப் பதியப்பட்டன! மற்றொரு HQ பணியாளர் சரிபார்த்த பின் உறுதி செய்யப்படும்."}
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@app.post("/api/hq/packets/bank-redeem")
def redeem_packets_from_bank(data: dict):
    try:
        loan_nos = data.get("loan_nos") or []
        prin_paid = float(data.get("principal_paid") or 0)
        int_paid = float(data.get("interest_paid") or 0)
        comp_bank_id = int(data.get("company_bank_id") or 1)
        receipt_photo = upload_base64_to_storage(data.get("receipt_photo"), folder="packet_photos")
        staff_id = int(data.get("staff_id") or 1)

        if not loan_nos:
            raise HTTPException(status_code=400, detail="மீட்க வேண்டிய பாக்கெட்டுகளைத் தேர்வு செய்யவும்.")
        if not receipt_photo:
            raise HTTPException(status_code=400, detail="📄 வங்கியிடம் பெற்ற ரசீதுப் படத்தைக் கட்டாயம் பதிவேற்றவும்!")

        valid_packets = []
        for lno in loan_nos:
            pkt_res = supabase.table("mg_gold_packets").select(PACKET_SAFE_COLS).eq("loan_no", lno).execute()
            if not pkt_res.data:
                continue
            pkt = pkt_res.data[0]
            if pkt.get("current_location") not in ("BANK_LOCKER", "BANK_AND_HQ") or pkt.get("packet_status") not in ("PLEDGED_IN_BANK", "REQUESTED_BY_BRANCH", "PARTIAL_BANK_PLEDGED", "GP_SOLD_IN_BANK_LOCKER"):
                raise HTTPException(
                    status_code=400,
                    detail=f"❌ பாக்கெட் ({lno}) வங்கி லாக்கரில் இல்லை! வங்கி லாக்கரில் உள்ள பாக்கெட்டுகளை மட்டுமே மீட்க முடியும்."
                )
            valid_packets.append(pkt)

        now_t = datetime.now(IST).isoformat()
        for pkt in valid_packets:
            supabase.table("mg_gold_packets").update({
                "bank_verify_status": "PENDING_REDEEM_VERIFY",
                "bank_initiated_by": staff_id,
                "bank_redeem_receipt_photo": receipt_photo,
                "pending_request_type": "BANK_REDEEM_VERIFY",
                "pending_request_status": "PENDING",
                "pending_request_data": {
                    "principal_paid": prin_paid,
                    "interest_paid": int_paid,
                    "company_bank_id": comp_bank_id,
                    "packet_count": len(valid_packets)
                },
                "audit_notes": "வங்கியிலிருந்து மீட்பு பதிவு செய்யப்பட்டது - 2-வது HQ சரிபார்ப்பு நிலுவை",
                "updated_at": now_t
            }).eq("id", pkt["id"]).execute()

        return {"status": "success", "message": f"{len(valid_packets)} பாக்கெட்டுகள் ரசீதுடன் மீட்கப் பதியப்பட்டன! மற்றொரு HQ பணியாளர் சரிபார்த்த பின் உறுதி செய்யப்படும்."}
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@app.post("/api/hq/packets/action")
def hq_packet_action(data: dict):
    try:
        lno = str(data.get("loan_no") or "").strip()
        act_type = str(data.get("action_type") or "").strip()
        carrier = str(data.get("carrier_person") or "").strip()
        admin_id = data.get("admin_id") or 1

        pkt_res = supabase.table("mg_gold_packets").select(PACKET_SAFE_COLS).eq("loan_no", lno).execute()
        if not pkt_res.data:
            raise HTTPException(status_code=404, detail="பாக்கெட் இல்லை")
        pkt = pkt_res.data[0]
        now_t = datetime.now(IST).isoformat()

        if act_type == "SEND_TO_BRANCH":
            if pkt.get("is_auctioned") or pkt.get("packet_status") in ("AUCTION_FOR_SALE", "HANDED_OVER"):
                raise HTTPException(status_code=400, detail="❌ ஏலம் விடப்பட்ட பாக்கெட்டை கிளைக்கு அனுப்ப முடியாது!")
            if pkt.get("current_location") in ("BANK_LOCKER", "BANK_AND_HQ"):
                raise HTTPException(status_code=400, detail="இந்தப் பாக்கெட் வங்கி லாக்கரில் உள்ளது! முதலில் வங்கியிலிருந்து மீட்டு HQ கொண்டு வந்த பின்னரே கிளைக்கு அனுப்ப முடியும்.")
            if pkt.get("packet_status") != "REQUESTED_BY_BRANCH":
                raise HTTPException(status_code=400, detail=f"❌ பாக்கெட் ({lno})-க்கு கிளையிலிருந்து கோரிக்கை வரவில்லை! கிளை கோரிக்கை வைத்த பாக்கெட்டுகளை மட்டுமே அனுப்ப முடியும்.")

            supabase.table("mg_gold_packets").update({
                "packet_status": "IN_TRANSIT_TO_BRANCH",
                "current_location": "TRANSIT",
                "updated_at": now_t
            }).eq("id", pkt["id"]).execute()
            supabase.table("mg_gold_packet_movements").insert({
                "packet_id": pkt["id"],
                "loan_no": lno,
                "action_type": "DISPATCH_TO_BRANCH",
                "from_location": "HQ_VAULT",
                "to_location": "BRANCH",
                "carrier_person": carrier,
                "performed_by": admin_id,
                "remarks": f"கிளை கோரிக்கையின் பேரில் தலைமையகத்திலிருந்து அனுப்பப்பட்டது (கொண்டு செல்பவர்: {carrier})"
            }).execute()
            return {"status": "success", "message": f"பாக்கெட் ({lno}) கிளைக்கு அனுப்பப்பட்டது."}

        staff_chk = supabase.table("mg_staff_users").select("can_approve_hq_packets").eq("id", admin_id).execute()
        if not staff_chk.data or not staff_chk.data[0].get("can_approve_hq_packets"):
            raise HTTPException(status_code=403, detail="❌ பாதுகாப்பு மறுப்பு: இந்த ஒப்புதலை வழங்க உங்களுக்கு நிர்வாக அனுமதி வழங்கப்படவில்லை!")

        if act_type == "APPROVE_SPECIAL":
            r_type = pkt.get("pending_request_type")
            r_data = pkt.get("pending_request_data") or {}
            if r_type == "DIRECT_RELEASE":
                supabase.table("mg_gold_packets").update({
                    "packet_status": "AT_BRANCH_FOR_RELEASE",
                    "pending_request_status": "APPROVED",
                    "audit_notes": "HQ அனுமதியுடன் கிளையிலேயே நேரடியாக விடுவிக்க அனுமதிக்கப்பட்டது",
                    "updated_at": now_t
                }).eq("id", pkt["id"]).execute()
            elif r_type == "RETURN_UNCLAIMED":
                supabase.table("mg_gold_packets").update({
                    "packet_status": "IN_TRANSIT_TO_HQ",
                    "current_location": "TRANSIT",
                    "pending_request_status": "APPROVED",
                    "audit_notes": "வாடிக்கையாளர் வராததால் HQ ஒப்புதலுடன் திரும்ப அனுப்பப்பட்டது",
                    "updated_at": now_t
                }).eq("id", pkt["id"]).execute()
            elif r_type == "REPLEDGE_TRANSFER":
                new_lno = str(r_data.get("new_loan_no") or "").strip()
                old_lno = pkt["loan_no"]

                dup_res = supabase.table("mg_gold_packets").select("id, current_location").eq("loan_no", new_lno).execute()
                for d in (dup_res.data or []):
                    if d["id"] != pkt["id"]:
                        supabase.table("mg_gold_packet_movements").delete().eq("packet_id", d["id"]).execute()
                        supabase.table("mg_gold_packets").delete().eq("id", d["id"]).execute()

                note = f"பழைய கடன் ({old_lno}) முடித்து, புதிய கடன் ({new_lno})-க்கு மறு-அடகு மாற்றப்பட்டது."
                supabase.table("mg_gold_packets").update({
                    "loan_no": new_lno,
                    "previous_loan_no": old_lno,
                    "is_loan_closed": False,
                    "is_handed_over": False,
                    "pending_request_status": "APPROVED",
                    "audit_notes": note,
                    "updated_at": now_t
                }).eq("id", pkt["id"]).execute()
                supabase.table("mg_gold_packet_movements").insert({
                    "packet_id": pkt["id"],
                    "loan_no": new_lno,
                    "action_type": "REPLEDGE_NUMBER_CHANGED",
                    "from_location": pkt["current_location"],
                    "to_location": pkt["current_location"],
                    "verified_by_hq": True,
                    "performed_by": admin_id,
                    "remarks": note
                }).execute()
            return {"status": "success", "message": "சிறப்பு ஒப்புதல் வெற்றிகரமாக வழங்கப்பட்டது!"}

        supabase.table("mg_gold_packets").update({"pending_request_status": "REJECTED", "updated_at": now_t}).eq("id", pkt["id"]).execute()
        return {"status": "success", "message": "கோரிக்கை நிராகரிக்கப்பட்டது."}
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@app.post("/api/hq/packets/verify-bank-action")
def verify_bank_locker_second_staff(data: dict):
    try:
        lno = str(data.get("loan_no") or "").strip()
        verifier_id = int(data.get("verifier_id") or 1)
        action = str(data.get("action") or "APPROVE")

        pkt_res = supabase.table("mg_gold_packets").select(PACKET_SAFE_COLS).eq("loan_no", lno).execute()
        if not pkt_res.data:
            raise HTTPException(status_code=404, detail="பாக்கெட் இல்லை")
        pkt = pkt_res.data[0]

        if pkt.get("bank_initiated_by") and int(pkt.get("bank_initiated_by")) == verifier_id:
            raise HTTPException(status_code=400, detail="❌ பாதுகாப்பு விதி: இந்தப் பதிவைச் செய்த அதே பணியாளர் சரிபார்க்க முடியாது! மற்றொரு தலைமையகப் பணியாளர் சரிபார்க்க வேண்டும்.")

        now_t = datetime.now(IST).isoformat()
        v_status = pkt.get("bank_verify_status")
        r_data = pkt.get("pending_request_data") or {}

        if action == "REJECT":
            supabase.table("mg_gold_packets").update({
                "bank_verify_status": "NONE",
                "pending_request_status": "REJECTED",
                "audit_notes": "2-வது HQ பணியாளரால் வங்கி நடவடிக்கை நிராகரிக்கப்பட்டது",
                "updated_at": now_t
            }).eq("id", pkt["id"]).execute()
            return {"status": "success", "message": "வங்கி நடவடிக்கை நிராகரிக்கப்பட்டது."}

        comp_bank_id = int(r_data.get("company_bank_id") or 1)
        cnt = max(1, int(r_data.get("packet_count") or 1))

        if v_status == "PENDING_PLEDGE_VERIFY":
            bank_name = r_data.get("bank_name", "-")
            locker_name = r_data.get("bank_locker_name", "-")
            bank_ref = r_data.get("bank_loan_ref", "-")
            pledge_date = str(r_data.get("bank_pledge_date") or datetime.now(IST).strftime("%Y-%m-%d")).strip()[:10]
            share_amt = float(r_data.get("total_received") or 0) / cnt
            share_chg = float(r_data.get("bank_charges") or 0) / cnt
            net_credit = share_amt - share_chg

            is_partial = bool(r_data.get("is_partial_split", False))
            bank_wt = round(float(r_data.get("bank_pledged_net_wt") or 0), 3)
            hq_rem_wt = round(float(r_data.get("hq_remaining_net_wt") or 0), 3)
            hq_box = (r_data.get("hq_vault_box_no") or "").strip() or None

            final_pkt_status = "PARTIAL_BANK_PLEDGED" if is_partial else "PLEDGED_IN_BANK"
            final_loc = "BANK_AND_HQ" if is_partial else "BANK_LOCKER"
            audit_msg = (
                f"2-வது HQ சரிபார்க்கப்பட்டு ✂️ பகுதி எடை ({bank_wt:.3f}g வங்கி / {hq_rem_wt:.3f}g HQ) லாக்கரில் வைக்கப்பட்டது ({bank_name} | லாக்கர்: {locker_name} | நாள்: {pledge_date})"
                if is_partial else
                f"2-வது HQ சரிபார்க்கப்பட்டு வங்கி லாக்கரில் வைக்கப்பட்டது ({bank_name} | லாக்கர்: {locker_name} | நாள்: {pledge_date})"
            )

            pledge_upd = {
                "packet_status": final_pkt_status,
                "current_location": final_loc,
                "bank_name": bank_name,
                "bank_locker_name": locker_name,
                "bank_loan_ref": bank_ref,
                "bank_pledge_amount": round(share_amt, 2),
                "bank_charges_amount": round(share_chg, 2),
                "bank_verify_status": "VERIFIED",
                "pending_request_status": "APPROVED",
                "audit_notes": audit_msg,
                "updated_at": now_t
            }
            if is_partial:
                pledge_upd["is_partial_split"] = True
                pledge_upd["bank_pledged_net_wt"] = bank_wt
                pledge_upd["hq_remaining_net_wt"] = hq_rem_wt
                pledge_upd["hq_vault_box_no"] = hq_box
                pledge_upd["split_merge_status"] = "SPLIT_ACTIVE"

            supabase.table("mg_gold_packets").update(pledge_upd).eq("id", pkt["id"]).execute()

            supabase.table("mg_gold_packet_movements").insert({
                "packet_id": pkt["id"], "loan_no": lno,
                "action_type": "PARTIAL_BANK_LOCKER_PLEDGE_VERIFIED" if is_partial else "BANK_LOCKER_PLEDGE_VERIFIED",
                "from_location": "HQ_VAULT", "to_location": final_loc,
                "company_bank_id": comp_bank_id, "amount_involved": round(share_amt, 2),
                "charges_or_interest": round(share_chg, 2), "verified_by_hq": True,
                "performed_by": verifier_id,
                "remarks": f"வங்கியில் வைக்கப்பட்டது ({bank_name} | லாக்கர்: {locker_name} | Ref: {bank_ref} | நாள்: {pledge_date})"
            }).execute()

            record_company_bank_ledger(
                company_bank_id=comp_bank_id,
                category="BANK_LOCKER_PLEDGE",
                credit_amount=round(net_credit, 2),
                debit_amount=0.0,
                reference_no=bank_ref,
                party_name=f"{bank_name} ({locker_name})",
                description=f"வங்கி லாக்கர் அடகு வரவு - பாக்கெட் {lno} (நாள்: {pledge_date})",
                branch_id=pkt.get("branch_id"),
                txn_date=pledge_date,
                created_by=verifier_id,
                update_bank_balance=True
            )
        elif v_status == "PENDING_REDEEM_VERIFY":
            share_prin = float(r_data.get("principal_paid") or 0) / cnt
            share_int = float(r_data.get("interest_paid") or 0) / cnt
            total_debit = share_prin + share_int

            redeem_upd = {
                "packet_status": "AT_HQ_VAULT",
                "current_location": "HQ_VAULT",
                "bank_verify_status": "VERIFIED",
                "pending_request_status": "APPROVED",
                "is_partial_split": False,
                "audit_notes": "2-வது HQ பணியாளரால் சரிபார்க்கப்பட்டு வங்கியிலிருந்து மீட்கப்பட்டது",
                "updated_at": now_t
            }
            if pkt.get("is_auctioned"):
                if pkt.get("auction_disposal_type") == "EXTERNAL_BIDDER":
                    redeem_upd["packet_status"] = "HANDED_OVER"
                    redeem_upd["current_location"] = "HANDED_OVER"
                    redeem_upd["is_handed_over"] = True
                    redeem_upd["audit_notes"] = "வங்கியிலிருந்து மீட்கப்பட்டு ஏலதாரருக்கு ஒப்படைக்கப்பட்டது"
                else:
                    redeem_upd["packet_status"] = "AUCTION_FOR_SALE"
                    redeem_upd["current_location"] = "HQ_VAULT"
                    redeem_upd["audit_notes"] = "வங்கியிலிருந்து மீட்கப்பட்டு விற்பனை / உருக்குவதற்கு எடுக்கப்பட்டது"

            supabase.table("mg_gold_packets").update(redeem_upd).eq("id", pkt["id"]).execute()

            supabase.table("mg_gold_packet_movements").insert({
                "packet_id": pkt["id"], "loan_no": lno, "action_type": "BANK_LOCKER_REDEEM_VERIFIED",
                "from_location": "BANK_LOCKER", "to_location": redeem_upd["current_location"],
                "company_bank_id": comp_bank_id, "amount_involved": round(share_prin, 2),
                "charges_or_interest": round(share_int, 2), "verified_by_hq": True,
                "performed_by": verifier_id, "remarks": redeem_upd["audit_notes"]
            }).execute()

            bk_res = supabase.table("mg_company_banks").select("*").eq("id", comp_bank_id).execute()
            if bk_res.data:
                for bal_col in ["current_balance", "balance", "opening_balance"]:
                    if bal_col in bk_res.data[0]:
                        old_bal = float(bk_res.data[0].get(bal_col) or 0)
                        supabase.table("mg_company_banks").update({bal_col: old_bal - total_debit}).eq("id", comp_bank_id).execute()
                        break

        return {"status": "success", "message": f"✅ பாக்கெட் ({lno}) 2-வது HQ பணியாளரால் சரிபார்க்கப்பட்டு உறுதி செய்யப்பட்டது!"}
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

# ==================== விரிவான ஏல முடிப்பு, கணக்கு & விற்பனை/உருக்கு API-கள் ====================

def _table_columns_safe(table_name: str) -> set:
    try:
        res = supabase.table(table_name).select("*").limit(1).execute().data
        if res:
            return set(res[0].keys())
    except Exception:
        pass
    return set()


@app.get("/api/rms/auction-calc-details")
def get_rms_auction_calc_details(loan_no: str):
    lno = str(loan_no or "").strip()
    l_res = supabase.table("mg_gold_loans").select("*").eq("loan_no", lno).execute().data or []
    if not l_res:
        raise HTTPException(status_code=404, detail="கடன் விவரம் கிடைக்கவில்லை.")
    loan = l_res[0]

    pkt_res = supabase.table("mg_gold_packets").select("*").eq("loan_no", lno).execute().data or []
    pkt = pkt_res[0] if pkt_res else {}

    banks = []
    try:
        banks = supabase.table("mg_company_banks").select("id, bank_name, account_no").execute().data or []
    except Exception:
        pass

    principal = float(loan.get("balance_principal") or loan.get("principal_amount") or loan.get("loan_amount") or 0)
    interest = float(loan.get("accrued_interest") or loan.get("pending_interest") or 0)
    charges = float(loan.get("notice_charges") or loan.get("penal_interest") or loan.get("other_charges") or 0)

    gross_wt = float(loan.get("gross_weight") or loan.get("total_gross_wt") or pkt.get("gross_wt") or 0)
    ded_wt = float(loan.get("stone_weight") or loan.get("deduction_wt") or 0)
    net_wt = float(loan.get("net_weight") or loan.get("total_net_wt") or pkt.get("net_wt") or max(0.0, gross_wt - ded_wt))
    purity = float(loan.get("purity") or 91.6)

    return {
        "status": "success",
        "loan_no": lno,
        "branch_id": loan.get("branch_id"),
        "principal_due": round(principal, 2),
        "interest_due": round(interest, 2),
        "charges_due": round(charges, 2),
        "gross_wt": round(gross_wt, 3),
        "deduction_wt": round(ded_wt, 3),
        "net_wt": round(net_wt, 3),
        "purity_pct": purity,
        "packet_location": pkt.get("current_location") or "BRANCH",
        "company_banks": banks
    }


@app.post("/api/rms/auction-complete-full")
def complete_rms_auction_full(data: dict):
    lno = str(data.get("loan_no") or "").strip()
    disposal_type = str(data.get("disposal_type") or "EXTERNAL_BIDDER").strip().upper()
    gross_wt = float(data.get("gross_wt") or 0)
    ded_wt = float(data.get("deduction_wt") or 0)
    net_wt = float(data.get("net_wt") or 0)
    rate_per_gram = float(data.get("rate_per_gram") or 0)

    prin_due = float(data.get("principal_due") or 0)
    int_due = float(data.get("interest_due") or 0)
    chg_due = float(data.get("charges_due") or 0)
    total_due = round(prin_due + int_due + chg_due, 2)

    auction_amt = float(data.get("auction_amount") or 0)
    surplus_shortfall = round(auction_amt - total_due, 2)

    bidder_name = str(data.get("bidder_name") or "").strip()
    bidder_mobile = str(data.get("bidder_mobile") or "").strip()
    payment_mode = str(data.get("payment_mode") or "HQ_CASH").strip().upper()
    comp_bank_id = int(data.get("company_bank_id") or 0)
    auction_date = str(data.get("auction_date") or datetime.now(IST).strftime("%Y-%m-%d")).strip()
    staff_id = int(data.get("staff_id") or 1)

    if not lno or auction_amt <= 0 or net_wt <= 0:
        raise HTTPException(status_code=400, detail="கடன் எண், நிகர எடை மற்றும் ஏலத் தொகையைச் சரியாக உள்ளிடவும்.")
    if disposal_type == "EXTERNAL_BIDDER" and not bidder_name:
        raise HTTPException(status_code=400, detail="வெளி ஏலதாரர் பெயரை உள்ளிடவும்.")
    if disposal_type == "EXTERNAL_BIDDER" and payment_mode == "HQ_BANK" and not comp_bank_id:
        raise HTTPException(status_code=400, detail="ஏலத் தொகை வரவு வைக்கப்பட்ட நிறுவன வங்கியைத் தேர்வு செய்யவும்.")

    l_res = supabase.table("mg_gold_loans").select("*").eq("loan_no", lno).execute().data or []
    if not l_res:
        raise HTTPException(status_code=404, detail="நகைக்கடன் கிடைக்கவில்லை.")
    loan = l_res[0]
    branch_id = loan.get("branch_id")
    now_t = datetime.now(IST).isoformat()

    # 1. Active Loan கடனை AUCTIONED என மூடுதல்
    loan_cols = _table_columns_safe("mg_gold_loans")
    loan_upd = {"status": "AUCTIONED"}
    if "is_closed" in loan_cols:
        loan_upd["is_closed"] = True
    if "balance_principal" in loan_cols:
        loan_upd["balance_principal"] = 0
    if "closed_date" in loan_cols:
        loan_upd["closed_date"] = auction_date
    if "closed_reason" in loan_cols:
        loan_upd["closed_reason"] = "AUCTIONED"
    if "updated_at" in loan_cols:
        loan_upd["updated_at"] = now_t
    supabase.table("mg_gold_loans").update(loan_upd).eq("id", loan["id"]).execute()

    try:
        ctrl_chk = supabase.table("mg_rms_loan_controls").select("id").eq("loan_id", loan["id"]).execute().data or []
        ctrl_upd = {
            "current_stage": "AUCTIONED",
            "auction_sale_amount": round(auction_amt, 2),
            "auctioned_date": auction_date,
            "updated_at": now_t
        }
        if ctrl_chk:
            supabase.table("mg_rms_loan_controls").update(ctrl_upd).eq("id", ctrl_chk[0]["id"]).execute()
        else:
            ctrl_upd["loan_id"] = loan["id"]
            ctrl_upd["loan_no"] = lno
            ctrl_upd["branch_id"] = branch_id
            supabase.table("mg_rms_loan_controls").insert(ctrl_upd).execute()
    except Exception:
        pass
    _RMS_PORTFOLIO_CACHE.clear()

    # 2. குறிப்பிட்ட நகைக்கடனுக்கு ஏலத் தொகை வசூலிக்கப்பட்டதாகப் பதிவு செய்தல்
    for col_tbl in ("mg_gold_loan_collections", "mg_loan_collections", "mg_loan_payments"):
        c_cols = _table_columns_safe(col_tbl)
        if c_cols:
            rec = {}
            if "loan_id" in c_cols:
                rec["loan_id"] = loan["id"]
            if "loan_no" in c_cols:
                rec["loan_no"] = lno
            if "branch_id" in c_cols:
                rec["branch_id"] = branch_id
            if "collection_date" in c_cols:
                rec["collection_date"] = auction_date
            if "payment_date" in c_cols:
                rec["payment_date"] = auction_date
            if "total_amount" in c_cols:
                rec["total_amount"] = auction_amt
            if "amount" in c_cols:
                rec["amount"] = auction_amt
            if "principal_paid" in c_cols:
                rec["principal_paid"] = min(prin_due, auction_amt)
            if "interest_paid" in c_cols:
                rec["interest_paid"] = max(0.0, auction_amt - prin_due)
            if "payment_mode" in c_cols:
                rec["payment_mode"] = "AUCTION_HQ_SETTLEMENT"
            if "remarks" in c_cols:
                rec["remarks"] = f"ஏலம் மூலம் வசூலிக்கப்பட்டு தலைமையகத்திற்குச் செலுத்தப்பட்டது ({lno})"
            if "created_by" in c_cols:
                rec["created_by"] = staff_id
            try:
                supabase.table(col_tbl).insert(rec).execute()
            except Exception:
                pass
            break

    # 3. கிளையிலிருந்து தலைமையகத்திற்குச் செலுத்தியதாகப் பதிவு (HQ Remittance) & HQ Cash/Bank வரவு
    for rem_tbl in ("mg_hq_remittances", "mg_branch_remittances", "mg_cash_transfers"):
        r_cols = _table_columns_safe(rem_tbl)
        if r_cols:
            rem_rec = {}
            if "branch_id" in r_cols:
                rem_rec["branch_id"] = branch_id
            if "amount" in r_cols:
                rem_rec["amount"] = auction_amt
            if "transfer_date" in r_cols:
                rem_rec["transfer_date"] = auction_date
            if "remittance_date" in r_cols:
                rem_rec["remittance_date"] = auction_date
            if "mode" in r_cols:
                rem_rec["mode"] = payment_mode
            if "status" in r_cols:
                rem_rec["status"] = "APPROVED"
            if "remarks" in r_cols:
                rem_rec["remarks"] = f"ஏல வசூல் HQ வரவு ({lno})"
            if "created_by" in r_cols:
                rem_rec["created_by"] = staff_id
            try:
                supabase.table(rem_tbl).insert(rem_rec).execute()
            except Exception:
                pass
            break

    if disposal_type == "EXTERNAL_BIDDER":
        if payment_mode == "HQ_BANK" and comp_bank_id:
            try:
                record_company_bank_ledger(
                    company_bank_id=comp_bank_id,
                    category="AUCTION_SALE_RECEIPT",
                    credit_amount=round(auction_amt, 2),
                    debit_amount=0.0,
                    reference_no=f"AUC-{lno}",
                    party_name=bidder_name,
                    description=f"ஏல விற்பனை வரவு - கடன் {lno} (HQ செலுத்துகை)",
                    branch_id=branch_id,
                    created_by=staff_id,
                    update_bank_balance=True
                )
            except Exception:
                pass
        else:
            cash_cols = _table_columns_safe("mg_hq_cash_ledger")
            if cash_cols:
                try:
                    supabase.table("mg_hq_cash_ledger").insert({
                        "txn_date": auction_date,
                        "category": "AUCTION_SALE_CASH",
                        "credit_amount": round(auction_amt, 2),
                        "debit_amount": 0.0,
                        "reference_no": f"AUC-{lno}",
                        "remarks": f"ஏல விற்பனை ரொக்க வரவு - {lno} ({bidder_name})",
                        "created_by": staff_id
                    }).execute()
                except Exception:
                    pass

    # 4. ESM பாக்கெட் நிலை புதுப்பித்தல்
    auction_meta = {
        "disposal_type": disposal_type,
        "gross_wt": gross_wt,
        "deduction_wt": ded_wt,
        "net_wt": net_wt,
        "rate_per_gram": rate_per_gram,
        "principal_due": prin_due,
        "interest_due": int_due,
        "charges_due": chg_due,
        "total_due": total_due,
        "auction_amount": auction_amt,
        "surplus_shortfall": surplus_shortfall,
        "bidder_name": bidder_name if disposal_type == "EXTERNAL_BIDDER" else "நிறுவன கையகப்படுத்தல்",
        "bidder_mobile": bidder_mobile,
        "payment_mode": payment_mode,
        "company_bank_id": comp_bank_id,
        "auction_date": auction_date,
        "auctioned_by": staff_id
    }

    pkt_res = supabase.table("mg_gold_packets").select("*").eq("loan_no", lno).execute().data or []
    if pkt_res:
        pkt = pkt_res[0]
        in_bank = (pkt.get("current_location") == "BANK_LOCKER")
        pkt_upd = {
            "is_auctioned": True,
            "auction_disposal_type": disposal_type,
            "is_loan_closed": True,
            "auction_details": auction_meta,
            "updated_at": now_t
        }
        if in_bank:
            pkt_upd["audit_notes"] = "🔨 ஏலம் விடப்பட்டது (வங்கி லாக்கரில் உள்ளது - மீட்டு எடுக்கவும்)"
        elif disposal_type == "EXTERNAL_BIDDER":
            pkt_upd["packet_status"] = "HANDED_OVER"
            pkt_upd["current_location"] = "HANDED_OVER"
            pkt_upd["is_handed_over"] = True
            pkt_upd["audit_notes"] = f"🔨 ஏலம் விற்கப்பட்டு ஒப்படைக்கப்பட்டது ({bidder_name})"
        else:
            pkt_upd["packet_status"] = "AUCTION_FOR_SALE"
            pkt_upd["current_location"] = "HQ_VAULT"
            pkt_upd["audit_notes"] = "🏷️ ஏலம் முடிந்து விற்பனை / உருக்குவதற்கு எடுக்கப்பட்டது"

        supabase.table("mg_gold_packets").update(pkt_upd).eq("id", pkt["id"]).execute()
        supabase.table("mg_gold_packet_movements").insert({
            "packet_id": pkt["id"],
            "loan_no": lno,
            "action_type": "AUCTION_SETTLED",
            "from_location": pkt.get("current_location") or "HQ_VAULT",
            "to_location": pkt_upd.get("current_location") or pkt.get("current_location") or "HQ_VAULT",
            "amount_involved": round(auction_amt, 2),
            "verified_by_hq": True,
            "performed_by": staff_id,
            "remarks": pkt_upd["audit_notes"]
        }).execute()

    return {
        "status": "success",
        "message": f"✅ கடன் ({lno}) ஏலம் முடிக்கப்பட்டு, வசூல் & தலைமையக வரவுப் பதிவு செய்யப்பட்டது!"
    }


@app.get("/api/hq/auction-resale/list")
def get_hq_auction_resale_list():
    pkts = supabase.table("mg_gold_packets").select("*, mg_branches(branch_name), mg_customers(name, mobile)").eq("is_auctioned", True).order("id", desc=True).execute().data or []
    resale_pkts = [
        p for p in pkts
        if p.get("auction_disposal_type") == "COMPANY_RESALE" and p.get("current_location") != "BANK_LOCKER"
    ]
    items = supabase.table("mg_auction_resale_items").select("*").order("id", desc=True).execute().data or []
    items_by_pkt = {}
    for it in items:
        items_by_pkt.setdefault(it["packet_id"], []).append(it)
    for p in resale_pkts:
        p["tagged_items"] = items_by_pkt.get(p["id"], [])
    return {"status": "success", "packets": resale_pkts, "items": items}


@app.post("/api/hq/auction-resale/save-items")
def save_hq_auction_resale_items(data: dict):
    packet_id = int(data.get("packet_id") or 0)
    loan_no = str(data.get("loan_no") or "").strip()
    branch_id = data.get("branch_id")
    items = data.get("items") or []
    staff_id = int(data.get("staff_id") or 1)

    if not packet_id or not loan_no or not items:
        raise HTTPException(status_code=400, detail="குறைந்தது ஒரு நகை விவரம், நிகர எடை மற்றும் படத்தை உள்ளிடவும்.")

    existing_cnt = len(supabase.table("mg_auction_resale_items").select("id").execute().data or [])
    ym = datetime.now(IST).strftime("%y%m")
    saved_tags = []

    for idx, it in enumerate(items, start=1):
        iname = str(it.get("item_name") or "").strip()
        gwt = float(it.get("gross_wt") or 0)
        nwt = float(it.get("net_wt") or 0)
        pur = float(it.get("purity_pct") or 91.6)
        photo = it.get("item_photo") or ""
        if not iname or nwt <= 0:
            raise HTTPException(status_code=400, detail="அனைத்து நகைகளுக்கும் பெயர் மற்றும் நிகர எடையை உள்ளிடவும்.")
        tag_no = f"AUC-TAG/{ym}/{existing_cnt + idx:04d}"
        supabase.table("mg_auction_resale_items").insert({
            "tag_no": tag_no,
            "packet_id": packet_id,
            "loan_no": loan_no,
            "branch_id": branch_id,
            "item_name": iname,
            "gross_wt": round(gwt, 3),
            "net_wt": round(nwt, 3),
            "purity_pct": round(pur, 2),
            "item_photo": photo,
            "status": "READY_FOR_MELTING",
            "created_by": staff_id
        }).execute()
        saved_tags.append(tag_no)

    return {
        "status": "success",
        "message": f"✅ {len(saved_tags)} நகைகள் தனித்தனி டேக் எண்ணுடன் சேமிக்கப்பட்டு Bullion Hub உருக்குப் பட்டியலில் இணைக்கப்பட்டன!"
    }

@app.post("/api/packets/special-request")
def create_packet_special_request(data: dict):
    try:
        lno = str(data.get("loan_no") or "").strip()
        req_type = str(data.get("request_type") or "").strip()
        new_lno = str(data.get("new_loan_no") or "").strip()
        remarks = str(data.get("remarks") or "").strip()

        pkt_res = supabase.table("mg_gold_packets").select("*").eq("loan_no", lno).execute()
        if not pkt_res.data:
            raise HTTPException(status_code=404, detail="பாக்கெட் விபரம் கிடைக்கவில்லை")
        pkt = pkt_res.data[0]
        now_t = datetime.now(IST).isoformat()

        if req_type in ["DIRECT_RELEASE", "REPLEDGE_TRANSFER"] and not pkt.get("is_loan_closed"):
            raise HTTPException(status_code=400, detail="❌ முதலில் கவுண்ட்டரில் நகைக்கடனை முழுமையாக முடித்த பின்னரே இந்தக் கோரிக்கையை அனுப்ப முடியும்!")

        if req_type == "REPLEDGE_TRANSFER":
            if not new_lno or new_lno.upper() == lno.upper():
                raise HTTPException(status_code=400, detail="❌ சரியான புதிய நகைக்கடன் எண்ணைத் தேர்வு செய்யவும்!")

            new_ln_res = supabase.table("mg_gold_loans").select("id, loan_no, customer_id, branch_id, status").eq("loan_no", new_lno).limit(1).execute()
            if not new_ln_res.data:
                raise HTTPException(status_code=404, detail=f"❌ புதிய கடன் எண் ({new_lno}) கணினியில் இல்லை!")
            new_ln = new_ln_res.data[0]

            if str(new_ln.get("status") or "").upper() != "ACTIVE":
                raise HTTPException(status_code=400, detail=f"❌ புதிய கடன் ({new_lno}) நடப்பு நிலையில் (ACTIVE) இல்லை!")
            if int(new_ln.get("customer_id") or 0) != int(pkt.get("customer_id") or 0):
                raise HTTPException(status_code=400, detail="❌ பாதுகாப்புத் தடை: வேறு வாடிக்கையாளரின் கடன் எண்ணை இந்தப் பாக்கெட்டுடன் இணைக்க முடியாது!")
            if int(new_ln.get("branch_id") or 0) != int(pkt.get("branch_id") or 0):
                raise HTTPException(status_code=400, detail="❌ பாதுகாப்புத் தடை: வேறு கிளையின் கடன் எண்ணை இணைக்க முடியாது!")

        if req_type == "REQUEST_FROM_HQ":
            supabase.table("mg_gold_packets").update({
                "packet_status": "REQUESTED_BY_BRANCH",
                "audit_notes": remarks or "கிளையிலிருந்து பாக்கெட் கோரப்பட்டுள்ளது",
                "updated_at": now_t
            }).eq("id", pkt["id"]).execute()
            return {"status": "success", "message": "பாக்கெட் கேட்டு தலைமையகத்திற்கு வேண்டுகோள் அனுப்பப்பட்டது."}

        supabase.table("mg_gold_packets").update({
            "pending_request_type": req_type,
            "pending_request_data": {"new_loan_no": new_lno, "remarks": remarks},
            "pending_request_status": "PENDING",
            "updated_at": now_t
        }).eq("id", pkt["id"]).execute()

        return {"status": "success", "message": "தலைமையக ஒப்புதலுக்குக் கோரிக்கை அனுப்பப்பட்டது."}
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@app.post("/api/packets/branch-receive")
def branch_receive_packet(loan_no: str = Query(...), staff_id: int = Query(1)):
    try:
        pkt_res = supabase.table("mg_gold_packets").select("*").eq("loan_no", loan_no.strip()).execute()
        if not pkt_res.data:
            raise HTTPException(status_code=404, detail="பாக்கெட் இல்லை")
        pkt = pkt_res.data[0]
        supabase.table("mg_gold_packets").update({
            "packet_status": "AT_BRANCH_FOR_RELEASE",
            "current_location": "BRANCH",
            "updated_at": datetime.now(IST).isoformat()
        }).eq("id", pkt["id"]).execute()
        return {"status": "success", "message": "பாக்கெட் கிளையில் பெறப்பட்டது."}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@app.post("/api/packets/send-handover-otp")
def trigger_packet_handover_otp(loan_no: str = Query(...)):
    try:
        pkt_res = supabase.table("mg_gold_packets").select("*").eq("loan_no", loan_no.strip()).execute()
        if not pkt_res.data:
            raise HTTPException(status_code=404, detail="பாக்கெட் இல்லை")
        pkt = pkt_res.data[0]

        if not pkt.get("is_loan_closed"):
            raise HTTPException(status_code=400, detail="❌ இந்த நகைக்கடன் இன்னும் முடிக்கப்படவில்லை! முதலில் கவுண்ட்டரில் கடனை முடிக்கவும்.")

        if pkt.get("is_handed_over"):
            raise HTTPException(status_code=400, detail="❌ இந்தப் பாக்கெட் ஏற்கனவே வாடிக்கையாளரிடம் ஒப்படைக்கப்பட்டுவிட்டது!")

        if pkt.get("packet_status") == "AT_BRANCH_NEW" and pkt.get("pending_request_status") != "APPROVED":
            raise HTTPException(status_code=400, detail="❌ HQ செல்லாமல் கிளையிலேயே வைத்துத் திருப்ப தலைமையக ஒப்புதல் அவசியம்!")

        if pkt.get("current_location") != "BRANCH" or pkt.get("packet_status") != "AT_BRANCH_FOR_RELEASE":
            raise HTTPException(status_code=400, detail="❌ பாக்கெட் இன்னும் கிளையில் ஒப்படைப்புக்குத் தயாராக இல்லை!")

        cust_res = supabase.table("mg_customers").select("name, mobile").eq("id", pkt["customer_id"]).execute()
        cust = cust_res.data[0] if cust_res.data else {}
        mobile = cust.get("mobile")
        if not mobile:
            raise HTTPException(status_code=400, detail="வாடிக்கையாளர் மொபைல் எண் இல்லை.")

        otp = str(random.randint(100000, 999999))
        supabase.table("mg_gold_packets").update({"handover_otp": otp}).eq("id", pkt["id"]).execute()
        ok, msg = send_packet_handover_sms(mobile, otp, loan_no.strip())
        if not ok:
            raise HTTPException(status_code=502, detail=f"SMS பிழை: {msg}")
        return {"status": "success", "message": f"வாடிக்கையாளர் மொபைலுக்கு ({mobile}) OTP அனுப்பப்பட்டது!"}
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))
        
@app.post("/api/packets/verify-handover-otp")
def verify_packet_handover_otp(data: dict):
    try:
        lno = str(data.get("loan_no") or "").strip()
        otp_code = str(data.get("otp_code") or "").strip()
        is_exempted = bool(data.get("is_exempted", False))
        staff_id = data.get("staff_id") or 1

        pkt_res = supabase.table("mg_gold_packets").select("*").eq("loan_no", lno).execute()
        if not pkt_res.data:
            raise HTTPException(status_code=404, detail="பாக்கெட் விபரம் கிடைக்கவில்லை.")
        pkt = pkt_res.data[0]

        if pkt.get("is_handed_over"):
            raise HTTPException(status_code=400, detail="இந்தப் பாக்கெட் ஏற்கனவே வாடிக்கையாளரிடம் ஒப்படைக்கப்பட்டுவிட்டது!")

        if is_exempted:
            if pkt.get("handover_otp_exempt_status") != "APPROVED":
                raise HTTPException(status_code=403, detail="❌ தலைமையகத்தின் OTP விலக்கு அனுமதி இன்னும் கிடைக்கவில்லை!")
            remark_txt = f"தலைமையக சிறப்பு அனுமதியுடன் OTP விலக்கு பெற்று ஒப்படைக்கப்பட்டது ({pkt.get('handover_otp_exempt_reason') or ''})"
        else:
            if str(pkt.get("handover_otp")) != otp_code:
                raise HTTPException(status_code=400, detail="தவறான OTP எண்! மீண்டும் சரிபார்க்கவும்.")
            remark_txt = "SMS OTP சரிபார்க்கப்பட்டு வாடிக்கையாளரிடம் பாக்கெட் ஒப்படைக்கப்பட்டது"

        now_t = datetime.now(IST).isoformat()
        supabase.table("mg_gold_packets").update({
            "packet_status": "HANDED_OVER_TO_CUSTOMER",
            "current_location": "CUSTOMER",
            "is_handed_over": True,
            "handed_over_at": now_t,
            "audit_notes": remark_txt,
            "updated_at": now_t
        }).eq("id", pkt["id"]).execute()

        supabase.table("mg_gold_packet_movements").insert({
            "packet_id": pkt["id"],
            "loan_no": lno,
            "action_type": "HANDED_OVER_OTP_EXEMPTED" if is_exempted else "HANDED_OVER_OTP_VERIFIED",
            "from_location": "BRANCH",
            "to_location": "CUSTOMER",
            "performed_by": staff_id,
            "remarks": remark_txt
        }).execute()
        return {"status": "success", "message": "🎉 நகை பாக்கெட் வாடிக்கையாளரிடம் வெற்றிகரமாக ஒப்படைக்கப்பட்டது!"}
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

# =========================================================================
# 💰 தொடர்வைப்புத் திட்டம் (RD) API-கள் — mg_rd_accounts மட்டும்
# =========================================================================
@app.get("/api/rd/next-no")
def get_next_rd_no(branch_id: int):
    try:
        br_res = supabase.table("mg_branches").select("branch_code").eq("id", branch_id).execute()
        b_code = br_res.data[0]["branch_code"].strip().upper() if br_res.data else "BR"

        max_num = 0
        res = supabase.table("mg_rd_accounts").select("rd_no").eq("branch_id", branch_id).execute()
        for row in (res.data or []):
            rno = str(row.get("rd_no") or "").strip().upper()
            if "/" in rno:
                tail = rno.split("/")[-1]
                if tail.isdigit():
                    max_num = max(max_num, int(tail))

        seq = max_num + 1
        return {"status": "success", "next_rd_no": f"{b_code}/RD/{seq:04d}"}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/api/admin/rd-schemes")
def get_rd_schemes():
    try:
        res = supabase.table("mg_rd_schemes").select("*").eq("is_active", True).order("id", desc=True).execute()
        return {"status": "success", "data": res.data or []}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.delete("/api/admin/rd-scheme/{scheme_id}")
def delete_rd_scheme(scheme_id: int):
    try:
        supabase.table("mg_rd_schemes").update({"is_active": False}).eq("id", scheme_id).execute()
        return {"status": "success", "message": "RD திட்டம் வெற்றிகரமாக நீக்கப்பட்டது."}
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"RD திட்டம் நீக்குவதில் பிழை: {str(e)}")


@app.get("/api/customer/{customer_id}/rd-accounts")
def get_customer_rd_accounts(customer_id: int):
    try:
        sch_map = {}
        try:
            sch_res = supabase.table("mg_rd_schemes").select("*").execute()
            sch_map = {s["id"]: s for s in (sch_res.data or [])}
        except Exception:
            sch_map = {}

        acc_res = (
            supabase.table("mg_rd_accounts")
            .select("*")
            .eq("customer_id", customer_id)
            .order("id", desc=False)
            .execute()
        )

        accounts = []
        seen_nos = set()
        for a in (acc_res.data or []):
            st_val = str(a.get("status") or "ACTIVE").strip().upper()
            if st_val in ["CLOSED", "CANCELLED", "INACTIVE", "MATURED"]:
                continue

            r_no = str(a.get("rd_no") or "").strip().upper()
            if r_no and r_no in seen_nos:
                continue
            if r_no:
                seen_nos.add(r_no)

            a["scheme_details"] = sch_map.get(a.get("scheme_id"), {})
            txns = []
            try:
                txn_res = (
                    supabase.table("mg_rd_transactions")
                    .select("*")
                    .eq("account_id", a["id"])
                    .order("id", desc=False)
                    .execute()
                )
                txns = txn_res.data or []
            except Exception:
                txns = []
            a["transactions"] = txns
            accounts.append(a)

        return {"status": "success", "data": accounts}
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"RD கணக்குகள் பிழை: {str(e)}")


@app.post("/api/admin/rd-scheme/create")
def create_rd_scheme(data: dict):
    try:
        code = str(data.get("scheme_code") or "").strip().upper()
        min_amt = float(data.get("min_installment_amount") or data.get("monthly_amount") or 1000)
        tenure = int(data.get("tenure_count") or data.get("tenure_months") or 12)

        rec = {
            "scheme_code": code,
            "scheme_name": str(data.get("scheme_name") or "").strip(),
            "frequency": str(data.get("frequency") or "MONTHLY"),
            "min_installment_amount": min_amt,
            "monthly_amount": min_amt,
            "tenure_count": tenure,
            "tenure_months": tenure,
            "locking_period_count": int(data.get("locking_period_count") if data.get("locking_period_count") is not None else 3),
            "grace_period_days": int(data.get("grace_period_days") if data.get("grace_period_days") is not None else 5),
            "penalty_per_thousand": float(data.get("penalty_per_thousand") if data.get("penalty_per_thousand") is not None else 2),
            "interest_calculation_type": str(data.get("interest_calculation_type") or "COMPOUND"),
            "interest_rate": float(data.get("interest_rate") or 0),
            "maturity_per_thousand": float(data.get("maturity_per_thousand") or 0),
            "join_bonus_points": float(data.get("join_bonus_points") if data.get("join_bonus_points") is not None else 5.0),
            "per_1k_points": float(data.get("per_1k_points") if data.get("per_1k_points") is not None else 1.0),
            "preclose_slabs": data.get("preclose_slabs") or [],
            "is_active": True
        }

        existing = supabase.table("mg_rd_schemes").select("id, is_active").eq("scheme_code", code).execute()
        if existing.data:
            if existing.data[0].get("is_active") is not False:
                raise HTTPException(status_code=400, detail=f"'{code}' என்ற திட்டக் குறியீடு ஏற்கனவே பயன்பாட்டில் உள்ளது.")
            res = supabase.table("mg_rd_schemes").update(rec).eq("id", existing.data[0]["id"]).execute()
            return {"status": "success", "message": f"'{code}' தொடர்வைப்பு (RD) திட்டம் புதிய விவரங்களுடன் புதுப்பிக்கப்பட்டது!", "data": res.data}

        res = supabase.table("mg_rd_schemes").insert(rec).execute()
        return {"status": "success", "message": "புதிய தொடர்வைப்பு (RD) திட்டம் வெற்றிகரமாக உருவாக்கப்பட்டது!", "data": res.data}
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@app.put("/api/admin/rd-scheme/{scheme_id}")
def update_rd_scheme_admin(scheme_id: int, data: dict):
    try:
        payload = {
            "scheme_code": str(data.get("scheme_code") or "").strip().upper(),
            "scheme_name": str(data.get("scheme_name") or "").strip(),
            "frequency": data.get("frequency", "MONTHLY"),
            "min_installment_amount": float(data.get("min_installment_amount") or 0),
            "monthly_amount": float(data.get("monthly_amount") or 0),
            "tenure_count": int(data.get("tenure_count") or 12),
            "tenure_months": int(data.get("tenure_months") or 12),
            "locking_period_count": int(data.get("locking_period_count") or 0),
            "grace_period_days": int(data.get("grace_period_days") or 0),
            "penalty_per_thousand": float(data.get("penalty_per_thousand") or 0),
            "interest_calculation_type": data.get("interest_calculation_type", "COMPOUND"),
            "interest_rate": float(data.get("interest_rate") or 0),
            "preclose_interest_rate": float(data.get("preclose_interest_rate") or 0),
            "maturity_per_thousand": float(data.get("maturity_per_thousand") or 0),
            "join_bonus_points": float(data.get("join_bonus_points") or 0),
            "per_1k_points": float(data.get("per_1k_points") or 0),
            "preclose_slabs": data.get("preclose_slabs") or []
        }
        supabase.table("mg_rd_schemes").update(payload).eq("id", scheme_id).execute()
        return {"status": "success", "message": "RD திட்டம் வெற்றிகரமாகப் புதுப்பிக்கப்பட்டது!"}
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"RD திட்டம் புதுப்பிப்பு பிழை: {str(e)}")


@app.patch("/api/admin/rd-scheme/{scheme_id}/toggle-active")
def toggle_rd_scheme_active(scheme_id: int):
    try:
        res = supabase.table("mg_rd_schemes").select("is_active").eq("id", scheme_id).execute()
        if not res.data:
            raise HTTPException(status_code=404, detail="RD திட்டம் கிடைக்கவில்லை")
        curr = res.data[0].get("is_active")
        new_state = False if curr is not False else True
        supabase.table("mg_rd_schemes").update({"is_active": new_state}).eq("id", scheme_id).execute()
        msg = "RD திட்டம் Active செய்யப்பட்டது!" if new_state else "RD திட்டம் Deactivate செய்யப்பட்டது!"
        return {"status": "success", "is_active": new_state, "message": msg}
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/api/rd/request-maturity-benefit")
def request_rd_maturity_benefit(data: dict):
    try:
        acc_id = int(data.get("account_id"))
        proposed = float(data.get("proposed_benefit") or 0)
        supabase.table("mg_rd_accounts").update({
            "benefit_approval_status": "PENDING",
            "proposed_benefit_amount": proposed
        }).eq("id", acc_id).execute()
        return {"status": "success", "message": "RD மெச்சியுரிட்டி பெனிபிட் கோரிக்கை தலைமையக ஒப்புதலுக்கு அனுப்பப்பட்டது!"}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/api/hq/pending-rd-benefits")
def get_pending_rd_benefits():
    try:
        res = (
            supabase.table("mg_rd_accounts")
            .select("*, mg_customers(name, mobile), mg_branches(branch_name), mg_rd_schemes(scheme_name)")
            .eq("benefit_approval_status", "PENDING")
            .execute()
        )
        out = []
        for r in (res.data or []):
            out.append({
                "id": r["id"],
                "rd_no": r.get("rd_no"),
                "branch_name": (r.get("mg_branches") or {}).get("branch_name", "-"),
                "customer_name": (r.get("mg_customers") or {}).get("name", "-"),
                "customer_mobile": (r.get("mg_customers") or {}).get("mobile", "-"),
                "scheme_name": (r.get("mg_rd_schemes") or {}).get("scheme_name", "RD"),
                "total_amount_paid": r.get("total_amount_paid", 0),
                "total_penalty_accrued": r.get("total_penalty_accrued", 0),
                "proposed_benefit_amount": r.get("proposed_benefit_amount", 0)
            })
        return {"status": "success", "data": out}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/api/hq/approve-rd-benefit")
def approve_rd_benefit(data: dict):
    try:
        acc_id = int(data.get("account_id"))
        action = data.get("action")
        approved_amt = float(data.get("approved_amount") or 0)
        if action == "APPROVE":
            supabase.table("mg_rd_accounts").update({
                "benefit_approval_status": "APPROVED",
                "approved_benefit_amount": approved_amt
            }).eq("id", acc_id).execute()
            return {"status": "success", "message": f"₹{approved_amt} RD பெனிபிட் தொகைக்கு ஒப்புதல் அளிக்கப்பட்டது!"}
        else:
            supabase.table("mg_rd_accounts").update({
                "benefit_approval_status": "REJECTED",
                "approved_benefit_amount": 0
            }).eq("id", acc_id).execute()
            return {"status": "success", "message": "RD பெனிபிட் கோரிக்கை நிராகரிக்கப்பட்டது."}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

# ==================== SB SCHEMES (SAVINGS A/C) ADMIN APIs ====================
@app.get("/api/admin/sb-schemes")
def get_sb_schemes_admin():
    try:
        res = supabase.table("mg_sb_schemes").select("*").order("id", desc=False).execute()
        return {"status": "success", "data": res.data or []}
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"SB திட்டப் பட்டியல் பிழை: {str(e)}")


@app.post("/api/admin/sb-scheme/create")
def create_sb_scheme_admin(data: dict):
    try:
        payload = {
            "scheme_code": str(data.get("scheme_code") or "").strip().upper(),
            "scheme_name": str(data.get("scheme_name") or "").strip(),
            "interest_rate": float(data.get("interest_rate") or 0),
            "interest_calc_mode": data.get("interest_calc_mode", "MONTHLY_MIN"),
            "interest_payout_freq": data.get("interest_payout_freq", "QUARTERLY"),
            "min_balance": float(data.get("min_balance") or 0),
            "min_deposit_amt": float(data.get("min_deposit_amt") or 100),
            "max_cash_withdrawal_limit": float(data.get("max_cash_withdrawal_limit") or 50000),
            "is_active": True
        }
        supabase.table("mg_sb_schemes").insert(payload).execute()
        return {"status": "success", "message": "புதிய SB திட்டம் வெற்றிகரமாக உருவாக்கப்பட்டது!"}
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"SB திட்ட உருவாக்கப் பிழை: {str(e)}")


@app.put("/api/admin/sb-scheme/{scheme_id}")
def update_sb_scheme_admin(scheme_id: int, data: dict):
    try:
        payload = {
            "scheme_code": str(data.get("scheme_code") or "").strip().upper(),
            "scheme_name": str(data.get("scheme_name") or "").strip(),
            "interest_rate": float(data.get("interest_rate") or 0),
            "interest_calc_mode": data.get("interest_calc_mode", "MONTHLY_MIN"),
            "interest_payout_freq": data.get("interest_payout_freq", "QUARTERLY"),
            "min_balance": float(data.get("min_balance") or 0),
            "min_deposit_amt": float(data.get("min_deposit_amt") or 100),
            "max_cash_withdrawal_limit": float(data.get("max_cash_withdrawal_limit") or 50000)
        }
        supabase.table("mg_sb_schemes").update(payload).eq("id", scheme_id).execute()
        return {"status": "success", "message": "SB திட்டம் வெற்றிகரமாகப் புதுப்பிக்கப்பட்டது!"}
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"SB திட்டப் புதுப்பிப்புப் பிழை: {str(e)}")


@app.patch("/api/admin/sb-scheme/{scheme_id}/toggle-active")
def toggle_sb_scheme_active(scheme_id: int):
    try:
        res = supabase.table("mg_sb_schemes").select("is_active").eq("id", scheme_id).execute()
        if not res.data:
            raise HTTPException(status_code=404, detail="SB திட்டம் கிடைக்கவில்லை")
        curr = res.data[0].get("is_active")
        new_state = False if curr is not False else True
        supabase.table("mg_sb_schemes").update({"is_active": new_state}).eq("id", scheme_id).execute()
        msg = "SB திட்டம் Active செய்யப்பட்டது!" if new_state else "SB திட்டம் Deactivate செய்யப்பட்டது!"
        return {"status": "success", "is_active": new_state, "message": msg}
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


# ==================== SB ACCOUNTS (COUNTER & HQ APPROVAL) APIs ====================

@app.get("/api/customer/{customer_id}/sb-accounts")
def get_customer_sb_accounts(customer_id: int):
    try:
        res = supabase.table("mg_sb_accounts").select("*, mg_sb_schemes(scheme_code, scheme_name, interest_rate, min_balance, min_deposit_amt, max_cash_withdrawal_limit)").eq("customer_id", customer_id).order("id", desc=False).execute()
        for a in (res.data or []):
            w_res = supabase.table("mg_sb_transactions").select("id, amount, remarks").eq("sb_account_id", a["id"]).eq("txn_type", "WITHDRAWAL").eq("status", "HQ_APPROVED").execute()
            a["hq_approved_withdrawals"] = w_res.data or []
        return {"status": "success", "data": res.data or []}
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"SB கணக்குப் பட்டியல் பிழை: {str(e)}")


@app.post("/api/sb/open-account")
def open_sb_account(data: dict):
    try:
        branch_id = int(data.get("branch_id") or 1)
        customer_id = int(data.get("customer_id") or 0)
        scheme_id = int(data.get("scheme_id") or 0)
        initial_deposit = float(data.get("initial_deposit") or 0)
        payment_mode = str(data.get("payment_mode") or "CASH").upper()
        nominee_name = str(data.get("nominee_name") or "").strip()
        nominee_relation = str(data.get("nominee_relation") or "").strip()
        staff_id = int(data.get("staff_id") or 1)

        if not customer_id or not scheme_id:
            raise HTTPException(status_code=400, detail="வாடிக்கையாளர் மற்றும் SB திட்டத்தைத் தேர்வு செய்யவும்.")

        # கிளை குறியீடு (Branch Code) எடுத்துத் தானியங்கி SB எண் உருவாக்குதல் (எ.கா: KMK/SB/0001)
        br_res = supabase.table("mg_branches").select("branch_code").eq("id", branch_id).execute()
        b_code = (br_res.data[0].get("branch_code") if br_res.data else "BR").upper()
        cnt_res = supabase.table("mg_sb_accounts").select("id", count="exact").eq("branch_id", branch_id).execute()
        next_num = (cnt_res.count or 0) + 1
        sb_no = f"{b_code}/SB/{str(next_num).zfill(4)}"

        acc_payload = {
            "sb_no": sb_no,
            "customer_id": customer_id,
            "branch_id": branch_id,
            "scheme_id": scheme_id,
            "current_balance": initial_deposit,
            "accrued_interest": 0,
            "nominee_name": nominee_name,
            "nominee_relation": nominee_relation,
            "status": "ACTIVE"
        }
        ins = supabase.table("mg_sb_accounts").insert(acc_payload).execute()
        new_acc = ins.data[0]

        if initial_deposit > 0:
            supabase.table("mg_sb_transactions").insert({
                "sb_account_id": new_acc["id"],
                "branch_id": branch_id,
                "txn_type": "DEPOSIT",
                "amount": initial_deposit,
                "balance_after": initial_deposit,
                "payment_mode": payment_mode,
                "remarks": "புதிய சேமிப்புக் கணக்குத் துவக்க டெப்பாசிட்",
                "status": "APPROVED",
                "requested_by": staff_id,
                "approved_by": staff_id
            }).execute()

        return {"status": "success", "message": f"புதிய சேமிப்புக் கணக்கு ({sb_no}) வெற்றிகரமாகத் தொடங்கப்பட்டது!", "data": new_acc}
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"SB கணக்கு தொடங்கும் பிழை: {str(e)}")


@app.post("/api/sb/deposit")
def deposit_sb_account(data: dict):
    try:
        sb_account_id = int(data.get("sb_account_id") or 0)
        amount = float(data.get("amount") or 0)
        branch_id = int(data.get("branch_id") or 1)
        payment_mode = str(data.get("payment_mode") or "CASH").upper()
        remarks = str(data.get("remarks") or "கவுண்டர் டெப்பாசிட்").strip()
        staff_id = int(data.get("staff_id") or 1)

        if not sb_account_id or amount <= 0:
            raise HTTPException(status_code=400, detail="சரியான SB கணக்கு மற்றும் டெப்பாசிட் தொகையை உள்ளிடவும்.")

        acc_res = supabase.table("mg_sb_accounts").select("id, sb_no, current_balance, status").eq("id", sb_account_id).execute()
        if not acc_res.data:
            raise HTTPException(status_code=404, detail="SB கணக்கு கிடைக்கவில்லை.")
        acc = acc_res.data[0]
        if acc.get("status") != "ACTIVE":
            raise HTTPException(status_code=400, detail="இந்த SB கணக்கு செயல்பாட்டில் இல்லை.")

        new_bal = float(acc.get("current_balance") or 0) + amount
        supabase.table("mg_sb_accounts").update({"current_balance": new_bal}).eq("id", sb_account_id).execute()
        supabase.table("mg_sb_transactions").insert({
            "sb_account_id": sb_account_id,
            "branch_id": branch_id,
            "txn_type": "DEPOSIT",
            "amount": amount,
            "balance_after": new_bal,
            "payment_mode": payment_mode,
            "remarks": remarks,
            "status": "APPROVED",
            "requested_by": staff_id,
            "approved_by": staff_id
        }).execute()

        return {"status": "success", "message": f"{acc['sb_no']}-ல் ₹{amount:,.2f} வரவு வைக்கப்பட்டது! புதிய இருப்பு: ₹{new_bal:,.2f}", "new_balance": new_bal}
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"SB டெப்பாசிட் பிழை: {str(e)}")


@app.post("/api/sb/request-withdrawal")
def request_sb_withdrawal(data: dict):
    try:
        sb_account_id = int(data.get("sb_account_id") or 0)
        amount = float(data.get("amount") or 0)
        branch_id = int(data.get("branch_id") or 1)
        payment_mode = str(data.get("payment_mode") or "CASH").upper()
        remarks = str(data.get("remarks") or "வாடிக்கையாளர் பணம் எடுப்புக் கோரிக்கை").strip()
        staff_id = int(data.get("staff_id") or 1)

        if not sb_account_id or amount <= 0:
            raise HTTPException(status_code=400, detail="சரியான SB கணக்கு மற்றும் எடுக்கும் தொகையை உள்ளிடவும்.")

        acc_res = supabase.table("mg_sb_accounts").select("id, sb_no, current_balance, status").eq("id", sb_account_id).execute()
        if not acc_res.data:
            raise HTTPException(status_code=404, detail="SB கணக்கு கிடைக்கவில்லை.")
        acc = acc_res.data[0]
        curr_bal = float(acc.get("current_balance") or 0)
        if amount > curr_bal:
            raise HTTPException(status_code=400, detail=f"போதுமான இருப்பு இல்லை! நடப்பு இருப்பு: ₹{curr_bal:,.2f}")

        supabase.table("mg_sb_transactions").insert({
            "sb_account_id": sb_account_id,
            "branch_id": branch_id,
            "txn_type": "WITHDRAWAL",
            "amount": amount,
            "balance_after": curr_bal,
            "payment_mode": payment_mode,
            "remarks": remarks,
            "status": "PENDING_HQ",
            "requested_by": staff_id
        }).execute()

        return {"status": "success", "message": f"{acc['sb_no']}-க்கு ₹{amount:,.2f} எடுப்புக் கோரிக்கை தலைமையக (HQ) ஒப்புதலுக்கு அனுப்பப்பட்டது!"}
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"SB எடுப்புக் கோரிக்கை பிழை: {str(e)}")


@app.get("/api/hq/pending-sb-withdrawals")
def get_pending_sb_withdrawals_hq():
    try:
        txns = (
            supabase.table("mg_sb_transactions")
            .select("*")
            .eq("txn_type", "WITHDRAWAL")
            .eq("status", "PENDING_HQ")
            .order("id", desc=False)
            .execute()
            .data or []
        )
        if not txns:
            return {"status": "success", "data": []}

        acc_ids = list({t["sb_account_id"] for t in txns if t.get("sb_account_id")})
        acc_map = {}
        cust_ids = set()
        if acc_ids:
            accs = (
                supabase.table("mg_sb_accounts")
                .select("id, sb_no, current_balance, customer_id")
                .in_("id", acc_ids)
                .execute()
                .data or []
            )
            for a in accs:
                acc_map[a["id"]] = a
                if a.get("customer_id"):
                    cust_ids.add(a["customer_id"])

        cust_map = {}
        if cust_ids:
            custs = (
                supabase.table("mg_customers")
                .select("id, name, mobile")
                .in_("id", list(cust_ids))
                .execute()
                .data or []
            )
            for c in custs:
                cust_map[c["id"]] = c

        br_res = supabase.table("mg_branches").select("id, branch_name").execute().data or []
        br_map = {b["id"]: b for b in br_res}

        for t in txns:
            acc = acc_map.get(t.get("sb_account_id"), {})
            cust = cust_map.get(acc.get("customer_id"), {})
            t["mg_sb_accounts"] = {
                "sb_no": acc.get("sb_no", "-"),
                "current_balance": acc.get("current_balance", 0),
                "customer_id": acc.get("customer_id"),
                "mg_customers": {
                    "name": cust.get("name", "-"),
                    "mobile": cust.get("mobile", "-")
                }
            }
            t["mg_branches"] = br_map.get(t.get("branch_id"), {"branch_name": f"Branch #{t.get('branch_id')}"})

        return {"status": "success", "data": txns}
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"HQ SB பட்டியல் பிழை: {str(e)}")


@app.post("/api/hq/approve-sb-withdrawal")
def approve_sb_withdrawal_hq(data: dict):
    try:
        txn_id = int(data.get("txn_id") or 0)
        action = str(data.get("action") or "APPROVE").upper()
        admin_id = int(data.get("admin_id") or 1)

        t_res = supabase.table("mg_sb_transactions").select("*").eq("id", txn_id).execute()
        if not t_res.data:
            raise HTTPException(status_code=404, detail="கோரிக்கை கிடைக்கவில்லை.")
        txn = t_res.data[0]
        if txn.get("status") != "PENDING_HQ":
            raise HTTPException(status_code=400, detail="இந்தக் கோரிக்கை ஏற்கனவே முடிவு செய்யப்பட்டுவிட்டது.")

        if action == "REJECT":
            supabase.table("mg_sb_transactions").update({
                "status": "REJECTED",
                "approved_by": admin_id
            }).eq("id", txn_id).execute()
            return {"status": "success", "message": "SB பணம் எடுப்புக் கோரிக்கை நிராகரிக்கப்பட்டது."}

        # பணத்தை உடனே கழிக்காமல், HQ_APPROVED நிலைக்கு மட்டும் மாற்றுதல்
        supabase.table("mg_sb_transactions").update({
            "status": "HQ_APPROVED",
            "approved_by": admin_id
        }).eq("id", txn_id).execute()

        return {
            "status": "success",
            "message": f"✅ ஒப்புதல் அளிக்கப்பட்டது! கிளை கவுண்ட்டரில் 'Savings (SB)' சென்று ₹{float(txn.get('amount') or 0):,.2f} தொகையைக் கூடையில் சேர்த்து Checkout செய்யலாம்."
        }
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"HQ SB ஒப்புதல் பிழை: {str(e)}")

@app.get("/api/sb/{sb_account_id}/passbook")
def get_sb_account_passbook(sb_account_id: int):
    try:
        acc_res = (
            supabase.table("mg_sb_accounts")
            .select("*, mg_sb_schemes(scheme_code, scheme_name, interest_rate)")
            .eq("id", sb_account_id)
            .limit(1)
            .execute()
        )
        if not acc_res.data:
            raise HTTPException(status_code=404, detail="SB கணக்கு கிடைக்கவில்லை.")
        acc = acc_res.data[0]

        cust_res = supabase.table("mg_customers").select("name, mobile, address").eq("id", acc["customer_id"]).limit(1).execute()
        cust = cust_res.data[0] if cust_res.data else {}

        br_res = supabase.table("mg_branches").select("branch_name, branch_code, city, phone").eq("id", acc["branch_id"]).limit(1).execute()
        br = br_res.data[0] if br_res.data else {}

        txns_res = (
            supabase.table("mg_sb_transactions")
            .select("id, txn_date, txn_type, amount, balance_after, payment_mode, remarks, status, created_at")
            .eq("sb_account_id", sb_account_id)
            .in_("status", ["APPROVED", "HQ_APPROVED", "PENDING_HQ"])
            .order("id", desc=False)
            .execute()
        )
        return {
            "status": "success",
            "account": acc,
            "customer": cust,
            "branch": br,
            "transactions": txns_res.data or []
        }
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"பாஸ்புக் அறிக்கை பிழை: {str(e)}")

@app.post("/api/admin/sb/credit-monthly-interest")
def credit_sb_monthly_interest(data: dict):
    try:
        target_month = str(data.get("target_month") or "").strip()[:7]  # எ.கா: "2026-12"
        admin_id = int(data.get("admin_id") or 1)
        if len(target_month) != 7 or "-" not in target_month:
            raise HTTPException(status_code=400, detail="மாதத்தைச் சரியாகத் தேர்வு செய்யவும் (YYYY-MM).")

        # 1. அனைத்து Active SB கணக்குகள் & திட்டங்களை எடுத்தல்
        acc_res = (
            supabase.table("mg_sb_accounts")
            .select("id, sb_no, branch_id, current_balance, scheme_id, mg_sb_schemes(interest_rate, min_balance)")
            .eq("status", "ACTIVE")
            .execute()
        )
        accounts = acc_res.data or []
        if not accounts:
            return {"status": "success", "message": "செயல்பாட்டில் உள்ள SB கணக்குகள் எதுவும் இல்லை.", "credited_count": 0}

        # 2. இந்த மாதத்திற்கு ஏற்கனவே வட்டி போடப்பட்ட கணக்குகளைக் கண்டறிதல் (Duplicate தடுப்பு)
        remark_tag = f"SB வட்டி வரவு ({target_month})"
        existing_res = (
            supabase.table("mg_sb_transactions")
            .select("sb_account_id")
            .eq("txn_type", "INTEREST_CREDIT")
            .eq("remarks", remark_tag)
            .execute()
        )
        already_credited_ids = {int(r["sb_account_id"]) for r in (existing_res.data or []) if r.get("sb_account_id")}

        today_str = datetime.now(IST).strftime("%Y-%m-%d")
        credited_count = 0
        skipped_count = 0
        total_interest_paid = 0.0

        for acc in accounts:
            acc_id = int(acc["id"])
            if acc_id in already_credited_ids:
                skipped_count += 1
                continue

            bal = float(acc.get("current_balance") or 0.0)
            sch = acc.get("mg_sb_schemes") or {}
            roi = float(sch.get("interest_rate") or 0.0)
            min_bal = float(sch.get("min_balance") or 0.0)

            # இருப்பு 0 அல்லது குறைந்தபட்ச இருப்புக்குக் கீழே இருந்தால் வட்டி இல்லை
            if bal <= 0 or roi <= 0 or bal < min_bal:
                skipped_count += 1
                continue

            # மாதாந்திர எளிய வட்டி கணக்கீடு: (இருப்பு * ஆண்டு வட்டி %) / 1200
            interest_amt = round((bal * roi) / 1200.0, 2)
            if interest_amt <= 0:
                skipped_count += 1
                continue

            new_bal = round(bal + interest_amt, 2)

            supabase.table("mg_sb_accounts").update({
                "current_balance": new_bal
            }).eq("id", acc_id).execute()

            supabase.table("mg_sb_transactions").insert({
                "sb_account_id": acc_id,
                "branch_id": int(acc.get("branch_id") or 1),
                "txn_date": today_str,
                "txn_type": "INTEREST_CREDIT",
                "amount": interest_amt,
                "balance_after": new_bal,
                "payment_mode": "SYSTEM",
                "remarks": remark_tag,
                "status": "APPROVED",
                "requested_by": admin_id,
                "approved_by": admin_id
            }).execute()

            credited_count += 1
            total_interest_paid = round(total_interest_paid + interest_amt, 2)

        return {
            "status": "success",
            "credited_count": credited_count,
            "skipped_count": skipped_count,
            "total_interest_paid": total_interest_paid,
            "message": (
                f"✅ {target_month} மாத SB வட்டி வரவு முடிந்தது!\n"
                f"வரவு வைக்கப்பட்ட கணக்குகள்: {credited_count}\n"
                f"மொத்த வட்டித் தொகை: ₹{total_interest_paid:,.2f}\n"
                f"தவிர்க்கப்பட்டவை (ஏற்கனவே போட்டவை / Min Bal): {skipped_count}"
            )
        }
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"SB வட்டி கணக்கீட்டுப் பிழை: {str(e)}")
        
# ==============================================================================
# ⚡ 5-MINUTE SERVER RAM CACHE FOR MASTER DATA (BRANCHES, SCHEMES, RATES, STAFF)
# ==============================================================================
_MASTER_RAM_CACHE = {}
_MASTER_CACHE_TTL = 300  # 5 நிமிடங்கள் (300 வினாடிகள்)


def _get_master_cache(key: str):
    entry = _MASTER_RAM_CACHE.get(key)
    if entry and (time.time() - entry["ts"]) < _MASTER_CACHE_TTL:
        return entry["data"]
    return None


def _set_master_cache(key: str, data: Any):
    _MASTER_RAM_CACHE[key] = {"ts": time.time(), "data": data}
    return data


def _clear_master_cache(*keys: str):
    if not keys:
        _MASTER_RAM_CACHE.clear()
        return
    for k in keys:
        _MASTER_RAM_CACHE.pop(k, None)


# Schemes, Banks, Gold Rate, Branches, Staff (With Instant Cache Invalidation)
@app.get("/api/admin/schemes")
def get_loan_schemes():
    cached = _get_master_cache("loan_schemes")
    if cached is not None:
        return cached
    res = supabase.table("mg_loan_schemes").select("*").order("id", desc=True).execute()
    return _set_master_cache("loan_schemes", {"status": "success", "data": res.data or []})


@app.post("/api/admin/scheme/create")
def create_loan_scheme(data: LoanSchemePayload):
    check = supabase.table("mg_loan_schemes").select("id").eq("scheme_code", data.scheme_code.strip()).execute()
    if check.data:
        raise HTTPException(status_code=400, detail="திட்டக் குறியீடு ஏற்கனவே உள்ளது.")
    res = supabase.table("mg_loan_schemes").insert(data.model_dump()).execute()
    _clear_master_cache("loan_schemes")
    return {"status": "success", "message": "புதிய நகைக்கடன் திட்டம் உருவாக்கப்பட்டது.", "data": res.data}


@app.delete("/api/admin/scheme/{scheme_id}")
def delete_loan_scheme(scheme_id: int):
    supabase.table("mg_loan_schemes").delete().eq("id", scheme_id).execute()
    _clear_master_cache("loan_schemes")
    return {"status": "success", "message": "திட்டம் நீக்கப்பட்டது."}


@app.put("/api/admin/scheme/{scheme_id}")
def update_loan_scheme(scheme_id: int, data: LoanSchemePayload):
    check = supabase.table("mg_loan_schemes").select("id").eq("scheme_code", data.scheme_code.strip()).neq("id", scheme_id).execute()
    if check.data:
        raise HTTPException(status_code=400, detail="இந்தத் திட்டக் குறியீடு ஏற்கனவே வேறொரு திட்டத்தில் உள்ளது.")
    res = supabase.table("mg_loan_schemes").update(data.model_dump()).eq("id", scheme_id).execute()
    if not res.data:
        raise HTTPException(status_code=404, detail="திட்டம் கண்டறியப்படவில்லை.")
    _clear_master_cache("loan_schemes")
    return {"status": "success", "message": "திட்ட விவரங்கள் வெற்றிகரமாகப் புதுப்பிக்கப்பட்டன!", "data": res.data}


@app.patch("/api/admin/scheme/{scheme_id}/toggle-active")
def toggle_loan_scheme_active(scheme_id: int):
    curr = supabase.table("mg_loan_schemes").select("is_active").eq("id", scheme_id).execute()
    if not curr.data:
        raise HTTPException(status_code=404, detail="திட்டம் கண்டறியப்படவில்லை.")
    current_status = curr.data[0].get("is_active")
    new_status = False if current_status is not False else True
    supabase.table("mg_loan_schemes").update({"is_active": new_status}).eq("id", scheme_id).execute()
    _clear_master_cache("loan_schemes")
    status_text = "Active (செயலில்)" if new_status else "Deactive (நிறுத்தப்பட்டது)"
    return {"status": "success", "message": f"திட்டத்தின் நிலை '{status_text}' என மாற்றப்பட்டது!", "is_active": new_status}


@app.get("/api/admin/company-banks")
def get_company_banks():
    cached = _get_master_cache("company_banks")
    if cached is not None:
        return cached
    res = supabase.table("mg_company_banks").select("*").eq("is_active", True).order("id", desc=True).execute()
    return _set_master_cache("company_banks", {"status": "success", "data": res.data or []})


@app.post("/api/admin/company-bank/create")
def create_company_bank(data: CompanyBankPayload):
    res = supabase.table("mg_company_banks").insert(data.model_dump()).execute()
    _clear_master_cache("company_banks")
    return {"status": "success", "message": "நிறுவன வங்கி கணக்கு சேர்க்கப்பட்டது.", "data": res.data}


@app.delete("/api/admin/company-bank/{bank_id}")
def delete_company_bank(bank_id: int):
    supabase.table("mg_company_banks").delete().eq("id", bank_id).execute()
    _clear_master_cache("company_banks")
    return {"status": "success", "message": "வங்கி கணக்கு நீக்கப்பட்டது."}


# ==============================================================================
# 💰 தங்கத் தரம் & விலை நிர்ணயம் (Admin Gold Purity & Rate Management APIs)
# ==============================================================================
class GoldPurityRatePayload(BaseModel):
    purity_code: str
    purity_label: str
    rate_per_gram: float
    sort_order: int = 1
    is_active: bool = True


@app.get("/api/admin/gold-purity-rates")
def get_all_gold_purity_rates(include_inactive: bool = False):
    try:
        cache_k = f"gold_purity_rates_{int(bool(include_inactive))}"
        cached = _get_master_cache(cache_k)
        if cached is not None:
            return cached
        q = supabase.table("mg_gold_purity_rates").select("*")
        if not include_inactive:
            q = q.eq("is_active", True)
        res = q.order("sort_order", desc=False).order("id", desc=False).execute()
        return _set_master_cache(cache_k, {"status": "success", "data": res.data or []})
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"தங்கத் தரம் பட்டியல் பிழை: {str(e)}")


@app.post("/api/admin/gold-purity-rate/save")
def save_gold_purity_rate(data: GoldPurityRatePayload):
    try:
        code = data.purity_code.strip().upper()
        label = data.purity_label.strip()
        rate = float(data.rate_per_gram or 0)
        if not code or not label or rate <= 0:
            raise HTTPException(status_code=400, detail="தரக் குறியீடு, பெயர் மற்றும் சரியான கிராம் விலையை உள்ளிடவும்.")

        existing = supabase.table("mg_gold_purity_rates").select("id").eq("purity_code", code).execute()
        now_t = datetime.now(IST).isoformat()
        payload = {
            "purity_code": code,
            "purity_label": label,
            "rate_per_gram": rate,
            "sort_order": int(data.sort_order or 1),
            "is_active": bool(data.is_active),
            "updated_at": now_t
        }

        if existing.data:
            res = supabase.table("mg_gold_purity_rates").update(payload).eq("id", existing.data[0]["id"]).execute()
            msg = f"'{label} ({code})' தரத்தின் விலை ₹{rate:,.2f}/g எனப் புதுப்பிக்கப்பட்டது!"
        else:
            res = supabase.table("mg_gold_purity_rates").insert(payload).execute()
            msg = f"புதிய தங்கத் தரம் '{label} ({code})' (₹{rate:,.2f}/g) சேர்க்கப்பட்டது!"

        _clear_master_cache("gold_purity_rates_0", "gold_purity_rates_1", "gold_rate_today")
        return {"status": "success", "message": msg, "data": res.data}
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"தங்க விலை சேமிப்பு பிழை: {str(e)}")


@app.delete("/api/admin/gold-purity-rate/{rate_id}")
def delete_gold_purity_rate(rate_id: int):
    try:
        supabase.table("mg_gold_purity_rates").delete().eq("id", rate_id).execute()
        _clear_master_cache("gold_purity_rates_0", "gold_purity_rates_1", "gold_rate_today")
        return {"status": "success", "message": "தங்கத் தரம் நீக்கப்பட்டது."}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


# பழைய /api/admin/gold-rate/today அழைப்புகளைப் புதிய அட்டவணையுடன் இணைத்தல்
@app.get("/api/admin/gold-rate/today")
def get_today_gold_rate():
    try:
        cached = _get_master_cache("gold_rate_today")
        if cached is not None:
            return cached
        res = supabase.table("mg_gold_purity_rates").select("*").eq("is_active", True).order("sort_order", desc=False).execute()
        rates_list = res.data or []
        rate_map = {r["purity_code"].upper(): float(r["rate_per_gram"]) for r in rates_list}
        r_24k = rate_map.get("24K", 0.0)
        r_22k = rate_map.get("916", rate_map.get("22CT", 0.0))
        r_18k = rate_map.get("18CT", 0.0)
        out = {
            "status": "success",
            "data": {
                "rate_24k_per_gram": r_24k,
                "rate_22k_per_gram": r_22k,
                "rate_18k_per_gram": r_18k,
                "purity_rates": rates_list
            }
        }
        return _set_master_cache("gold_rate_today", out)
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/api/admin/branches")
def get_branches():
    cached = _get_master_cache("branches")
    if cached is not None:
        return cached
    res = supabase.table("mg_branches").select("*").order("id", desc=True).execute()
    return _set_master_cache("branches", {"status": "success", "data": res.data or []})


@app.post("/api/admin/branch/create")
def create_branch(data: BranchPayload):
    res = supabase.table("mg_branches").insert(data.model_dump()).execute()
    _clear_master_cache("branches")
    return {"status": "success", "message": "கிளை உருவாக்கப்பட்டது.", "data": res.data}


@app.put("/api/admin/branch/{branch_id}")
def update_branch(branch_id: int, data: BranchPayload):
    supabase.table("mg_branches").update(data.model_dump()).eq("id", branch_id).execute()
    _clear_master_cache("branches")
    return {"status": "success", "message": "கிளை விபரங்கள் புதுப்பிக்கப்பட்டன."}


@app.delete("/api/admin/branch/{branch_id}")
def delete_branch(branch_id: int):
    supabase.table("mg_branches").delete().eq("id", branch_id).execute()
    _clear_master_cache("branches")
    return {"status": "success", "message": "கிளை நீக்கப்பட்டது."}


@app.get("/api/admin/staff")
@app.get("/api/admin/staff/list")
def get_staff_list():
    cached = _get_master_cache("staff_list")
    if cached is not None:
        return cached
    res = supabase.table("mg_staff_users").select("*, mg_branches(branch_name)").order("id", desc=True).execute()
    return _set_master_cache("staff_list", {"status": "success", "data": res.data or []})


@app.post("/api/admin/staff/create")
def create_staff(data: StaffPayload):
    check = supabase.table("mg_staff_users").select("id").eq("username", data.username.strip()).execute()
    if check.data:
        raise HTTPException(status_code=400, detail="இந்தப் பயனர் பெயர் ஏற்கனவே உள்ளது.")
    staff_record = data.model_dump()
    if not staff_record.get("password"):
        staff_record["password"] = "gold123"
    res = supabase.table("mg_staff_users").insert(staff_record).execute()
    _clear_master_cache("staff_list")
    return {"status": "success", "message": "பணியாளர் கணக்கு உருவாக்கப்பட்டது.", "data": res.data}


@app.put("/api/admin/staff/{staff_id}")
def update_staff(staff_id: int, data: dict):
    try:
        update_dict = {
            "full_name": data.get("full_name"),
            "mobile": data.get("mobile"),
            "role_key": data.get("role_key"),
            "branch_id": data.get("branch_id"),
            "is_active": bool(data.get("is_active", True)),
            "is_branch_manager": bool(data.get("is_branch_manager", False)),
            "can_access_counter": bool(data.get("can_access_counter", False)),
            "can_approve_kyc": bool(data.get("can_approve_kyc", False)),
            "can_approve_updates": bool(data.get("can_approve_updates", False)),
            "can_manage_users": bool(data.get("can_manage_users", False)),
            "can_approve_otp_exempt": bool(data.get("can_approve_otp_exempt", False)),
            "can_approve_packet_otp_exempt": bool(data.get("can_approve_packet_otp_exempt", False)),
            "can_approve_expenses": bool(data.get("can_approve_expenses", False)),
            "can_manage_treasury": bool(data.get("can_manage_treasury", False)),
            "can_manage_bank_transfers": bool(data.get("can_manage_bank_transfers", False)),
            "can_approve_rebate": bool(data.get("can_approve_rebate", False)),
            "can_manage_gp_stock": bool(data.get("can_manage_gp_stock", False)),
            "can_approve_gss_benefit": bool(data.get("can_approve_gss_benefit", False)),
            "can_access_hq_packets": bool(data.get("can_access_hq_packets", False)),
            "can_approve_hq_packets": bool(data.get("can_approve_hq_packets", False)),
            "can_audit_documents": bool(data.get("can_audit_documents", False)),
            "can_view_loan_reminders": bool(data.get("can_view_loan_reminders", False)),
            "can_view_360_search": bool(data.get("can_view_360_search", False)),
            "can_view_bank_passbook": bool(data.get("can_view_bank_passbook", False)),
            "can_access_mis": bool(data.get("can_access_mis", False)),
            "can_access_mis_incentive": bool(data.get("can_access_mis_incentive", False)),
            "can_access_website_cms": bool(data.get("can_access_website_cms", False)),
            "can_manage_bullion": bool(data.get("can_manage_bullion", False)),
            "can_view_bullion_dashboard": bool(data.get("can_view_bullion_dashboard", False)),
            "can_bullion_melt": bool(data.get("can_bullion_melt", False)),
            "can_bullion_refine": bool(data.get("can_bullion_refine", False)),
            "can_bullion_vendor": bool(data.get("can_bullion_vendor", False)),
            "can_bullion_stock": bool(data.get("can_bullion_stock", False)),
            "can_crm_upload": bool(data.get("can_crm_upload", False)),
            "can_crm_telecaller": bool(data.get("can_crm_telecaller", False)),
            "can_crm_branch": bool(data.get("can_crm_branch", False)),
            "can_view_internal_audit_tab": bool(data.get("can_view_internal_audit_tab", False)),
            "can_audit_doc_hub": bool(data.get("can_audit_doc_hub", False)),
            "can_audit_branch_form": bool(data.get("can_audit_branch_form", False)),
            "can_audit_hq_monitor": bool(data.get("can_audit_hq_monitor", False)),
            "can_ams_hq_approve": bool(data.get("can_ams_hq_approve", False)),
            "can_ams_branch_view_req": bool(data.get("can_ams_branch_view_req", False)),
            "can_ams_create_asset": bool(data.get("can_ams_create_asset", False)),
            "can_ams_print": bool(data.get("can_ams_print", False)),
            "can_rms_admin": bool(data.get("can_rms_admin", False)),
            "can_rms_quality": bool(data.get("can_rms_quality", False)),
            "can_rms_notice": bool(data.get("can_rms_notice", False)),
            "can_rms_branch": bool(data.get("can_rms_branch", False)),
            "can_rms_set_auction_date": bool(data.get("can_rms_set_auction_date", False)),
            "can_rms_purity_risk": bool(data.get("can_rms_purity_risk", False)),
            "can_rms_call_confirm": bool(data.get("can_rms_call_confirm", False)),
            "can_rms_rpad_entry": bool(data.get("can_rms_rpad_entry", False)),
            "can_rms_hold_request": bool(data.get("can_rms_hold_request", False)),
            "can_rms_hold_approve": bool(data.get("can_rms_hold_approve", False)),
            "can_rms_auction_mark": bool(data.get("can_rms_auction_mark", False)),
            "can_rms_release_request": bool(data.get("can_rms_release_request", False)),
            "can_rms_release_approve": bool(data.get("can_rms_release_approve", False)),
            "can_rms_print_notice": bool(data.get("can_rms_print_notice", False)),
            "can_access_director_branch": bool(data.get("can_access_director_branch", False)),
            "can_access_director_hq": bool(data.get("can_access_director_hq", False)),
        }
        if data.get("password"):
            update_dict["password"] = data.get("password")

        supabase.table("mg_staff_users").update(update_dict).eq("id", staff_id).execute()
        _clear_master_cache("staff_list")
        return {"status": "success", "message": "பணியாளர் விவரங்கள் வெற்றிகரமாகப் புதுப்பிக்கப்பட்டன!"}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.delete("/api/admin/staff/{staff_id}")
def delete_staff(staff_id: int):
    supabase.table("mg_staff_users").delete().eq("id", staff_id).execute()
    _clear_master_cache("staff_list")
    return {"status": "success", "message": "பணியாளர் நீக்கப்பட்டது."}


@app.patch("/api/admin/staff/{staff_id}/toggle-active")
def toggle_staff_active_status(staff_id: int):
    try:
        curr = supabase.table("mg_staff_users").select("full_name, is_active").eq("id", staff_id).execute()
        if not curr.data:
            raise HTTPException(status_code=404, detail="பணியாளர் விபரம் கிடைக்கவில்லை.")
        current_active = curr.data[0].get("is_active")
        new_active = False if current_active is not False else True
        supabase.table("mg_staff_users").update({"is_active": new_active}).eq("id", staff_id).execute()
        _clear_master_cache("staff_list")
        st_txt = "Active (பணியில் உள்ளார்)" if new_active else "Inactive (பணியிலிருந்து நீக்கப்பட்டார்)"
        return {"status": "success", "message": f"{curr.data[0]['full_name']} நிலை '{st_txt}' என மாற்றப்பட்டது!", "is_active": new_active}
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))
@app.post("/api/bank/request-transfer")
def create_bank_transfer(data: BankTransferPayload):
    record = data.model_dump()
    record["status"] = "PENDING"
    res = _retry_db_call(lambda: supabase.table("mg_bank_transfers").insert(record).execute())
    return {"status": "success", "message": "வங்கி பரிவர்த்தனை வேண்டுகோள் தலைமையகத்திற்கு அனுப்பப்பட்டது.", "data": res.data}

@app.get("/api/bank/transfer-status/{transfer_id}")
def get_single_bank_transfer_status(transfer_id: int):
    try:
        res = supabase.table("mg_bank_transfers").select("status, receipt_ref_no, company_bank_name").eq("id", transfer_id).execute()
        if res.data:
            return {"status": "success", "transfer_status": res.data[0].get("status", "PENDING"), "data": res.data[0]}
        return {"status": "success", "transfer_status": "PENDING"}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/api/bank/branch-status")
def get_branch_bank_status(branch_id: int = Query(...)):
    cust_res = supabase.table("mg_customers").select("id, name, mobile").execute()
    cust_map = {c["id"]: c for c in (cust_res.data or [])}
    trans_res = supabase.table("mg_bank_transfers").select("*").eq("branch_id", branch_id).order("id", desc=True).limit(20).execute()
    data = trans_res.data or []
    for t in data:
        c = cust_map.get(t.get("customer_id"), {})
        t["mg_customers"] = {"name": c.get("name", "வாடிக்கையாளர்"), "mobile": c.get("mobile", "-")}
    return {"status": "success", "data": data}

@app.post("/api/hq/process-bank-transfer")
def process_hq_bank_transfer(data: dict):
    try:
        transfer_id = data.get("transfer_id")
        action = data.get("action")
        admin_id = data.get("admin_id") or 1
        company_bank_id = data.get("company_bank_id")
        utr_ref_no = data.get("utr_ref_no")
        notes = data.get("notes") or ""

        company_bank_name = None
        if company_bank_id:
            try:
                b_res = supabase.table("mg_company_banks").select("bank_name, account_no").eq("id", company_bank_id).execute()
                if b_res.data:
                    b_row = b_res.data[0]
                    company_bank_name = f"{b_row.get('bank_name', '')} ({b_row.get('account_no', '')})"
            except Exception as be:
                print("Bank name fetch error:", be)

        now_time = datetime.now(IST).isoformat()
        if action == "REJECT":
            supabase.table("mg_bank_transfers").update({
                "status": "REJECTED",
                "hq_notes": notes,
                "approved_by": admin_id,
                "approved_at": now_time
            }).eq("id", transfer_id).execute()
            return {"status": "success", "message": "வங்கிப் பரிவர்த்தனை நிராகரிக்கப்பட்டது."}

        supabase.table("mg_bank_transfers").update({
            "status": "APPROVED",
            "company_bank_name": company_bank_name,
            "receipt_ref_no": utr_ref_no,
            "hq_notes": notes,
            "approved_by": admin_id,
            "approved_at": now_time
        }).eq("id", transfer_id).execute()

        if company_bank_id:
            tr_chk = supabase.table("mg_bank_transfers").select("*").eq("id", transfer_id).execute()
            if tr_chk.data:
                tr = tr_chk.data[0]
                amount = float(tr.get("amount") or 0.0)
                direction = tr.get("direction")
                c_name = tr.get("beneficiary_name") or f"Customer #{tr.get('customer_id')}"
                record_company_bank_ledger(
                    company_bank_id=int(company_bank_id),
                    category="CUSTOMER_PAYOUT" if direction == "PAYOUT" else "CUSTOMER_RECEIPT",
                    credit_amount=0.0 if direction == "PAYOUT" else amount,
                    debit_amount=amount if direction == "PAYOUT" else 0.0,
                    reference_no=utr_ref_no or "-",
                    party_name=c_name,
                    description=f"வாடிக்கையாளர் வங்கி {'பட்டுவாடா' if direction == 'PAYOUT' else 'வரவு'} ({tr.get('pay_mode', 'BANK')})",
                    branch_id=tr.get("branch_id"),
                    created_by=admin_id,
                    update_bank_balance=True
                )

        return {"status": "success", "message": "வங்கிப் பட்டுவாடா வெற்றிகரமாக உறுதி செய்யப்பட்டு வங்கிப் பேரேட்டில் பதியப்பட்டது!"}
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"வங்கி ஒப்புதல் பிழை: {str(e)}")
@app.get("/api/hq/kyc-docs/{customer_id}")
def get_single_kyc_docs_for_hq(customer_id: int):
    try:
        res = supabase.table("mg_customers").select("*").eq("id", customer_id).limit(1).execute()
        if not res.data:
            raise HTTPException(status_code=404, detail="வாடிக்கையாளர் விபரம் கிடைக்கவில்லை.")
        return {"status": "success", "data": res.data[0]}
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/api/hq/bank-transfer-docs/{transfer_id}")
def get_single_bank_transfer_docs_for_hq(transfer_id: int):
    try:
        res = (
            supabase.table("mg_bank_transfers")
            .select("id, passbook_photo, consent_doc_photo, receipt_screenshot")
            .eq("id", transfer_id)
            .limit(1)
            .execute()
        )
        if not res.data:
            raise HTTPException(status_code=404, detail="வங்கிப் பரிவர்த்தனை விபரம் கிடைக்கவில்லை.")
        return {"status": "success", "data": res.data[0]}
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))
        
@app.get("/api/hq/all-pending-approvals")
def get_all_pending_approvals():
    def _safe_q(fn):
        try:
            return _run_with_errno11_retry(fn).data or []
        except Exception:
            return []

    with ThreadPoolExecutor(max_workers=6) as ex:
        f_br = ex.submit(lambda: _safe_q(lambda: supabase.table("mg_branches").select("id, branch_name, branch_code").execute()))
        f_pay = ex.submit(lambda: _safe_q(lambda: supabase.table("mg_bank_transfers").select("id, customer_id, branch_id, direction, amount, pay_mode, beneficiary_name, account_no, ifsc_code, bank_name, upi_id, is_third_party, status, created_at").eq("direction", "PAYOUT").eq("status", "PENDING").order("id", desc=True).execute()))
        f_rec = ex.submit(lambda: _safe_q(lambda: supabase.table("mg_bank_transfers").select("id, customer_id, branch_id, direction, amount, pay_mode, beneficiary_name, company_bank_name, receipt_ref_no, status, created_at").eq("direction", "RECEIPT").eq("status", "PENDING").order("id", desc=True).execute()))
        f_vis = ex.submit(lambda: _safe_q(lambda: supabase.table("mg_customer_visits").select("id, customer_id, branch_id, transaction_date, net_amount, cash_amount, bank_amount, direction, actions_summary, status, otp_exempted, created_at").eq("status", "PENDING_HQ").order("id", desc=True).limit(100).execute()))
        f_kyc = ex.submit(lambda: _safe_q(lambda: supabase.table("mg_customers").select("id, name, mobile, branch_id, id_proof_type, id_proof_no, kyc_status, created_at").eq("kyc_status", "PENDING").order("id", desc=True).execute()))
        f_upd = ex.submit(lambda: _safe_q(lambda: supabase.table("mg_customer_update_requests").select("*").eq("status", "PENDING").order("id", desc=True).execute()))

        branch_map = {b["id"]: b for b in f_br.result()}
        payouts_data = f_pay.result()
        receipts_data = f_rec.result()
        visits_data = f_vis.result()
        kyc_data = f_kyc.result()
        updates_data = f_upd.result()

    # 1,000-க்கும் மேற்பட்ட அனைத்து வாடிக்கையாளர்களையும் பெறுதல்
    cust_map = dict(get_cached_customer_map())
    needed_cids = {
        row.get("customer_id")
        for row in (payouts_data + receipts_data + visits_data + updates_data)
        if row.get("customer_id") and row.get("customer_id") not in cust_map
    }
    if needed_cids:
        extra_c = _safe_q(lambda: supabase.table("mg_customers").select("id, name, mobile").in_("id", list(needed_cids)).execute())
        for c in extra_c:
            cust_map[c["id"]] = c

    for p in payouts_data:
        c = cust_map.get(p.get("customer_id"), {})
        p_name = c.get("name") or f"வாடிக்கையாளர் #{p.get('customer_id')}"
        p_mob = c.get("mobile") or "-"
        p["mg_customers"] = {"name": p_name, "mobile": p_mob}
        p["customer_name"] = p_name
        p["customer_mobile"] = p_mob

    for r in receipts_data:
        c = cust_map.get(r.get("customer_id"), {})
        r_name = c.get("name") or f"வாடிக்கையாளர் #{r.get('customer_id')}"
        r_mob = c.get("mobile") or "-"
        r["mg_customers"] = {"name": r_name, "mobile": r_mob}
        r["customer_name"] = r_name
        r["customer_mobile"] = r_mob

    for v in visits_data:
        c = cust_map.get(v.get("customer_id"), {})
        b = branch_map.get(v.get("branch_id"), {})
        c_name = c.get("name") or f"வாடிக்கையாளர் #{v.get('customer_id')}"
        c_mob = c.get("mobile") or "-"
        v["mg_customers"] = {"name": c_name, "mobile": c_mob}
        v["customer_name"] = c_name
        v["customer_mobile"] = c_mob
        v["mg_branches"] = {"branch_name": b.get("branch_name", f"கிளை #{v.get('branch_id')}"), "branch_code": b.get("branch_code", "BR")}

    for u in updates_data:
        c = cust_map.get(u.get("customer_id"), {})
        b = branch_map.get(u.get("branch_id"), {})
        u_name = c.get("name") or f"வாடிக்கையாளர் #{u.get('customer_id')}"
        u_mob = c.get("mobile") or "-"
        u["mg_customers"] = {"name": u_name, "mobile": u_mob}
        u["customer_name"] = u_name
        u["customer_mobile"] = u_mob
        u["mg_branches"] = {"branch_name": b.get("branch_name", f"கிளை #{u.get('branch_id')}"), "branch_code": b.get("branch_code", "BR")}

    return {
        "status": "success",
        "pending_kyc": kyc_data,
        "pending_updates": updates_data,
        "pending_visits": visits_data,
        "pending_payouts": payouts_data,
        "pending_receipts": receipts_data
    }
    
@app.post("/api/hq/approve-kyc")
def process_kyc_approval(data: ApprovalActionPayload):
    try:
        status = "VERIFIED" if data.action == "APPROVE" else "REJECTED"
        supabase.table("mg_customers").update({"kyc_status": status}).eq("id", data.request_id).execute()
        clear_cached_customer_map()
        return {"status": "success", "message": f"KYC நிலை '{status}' என மாற்றப்பட்டது."}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@app.post("/api/hq/approve-update")
def process_update_approval(data: ApprovalActionPayload):
    try:
        req_res = supabase.table("mg_customer_update_requests").select("*").eq("id", data.request_id).execute()
        if not req_res.data:
            raise HTTPException(status_code=404, detail="கோரிக்கை கிடைக்கவில்லை.")
        req = req_res.data[0]
        new_status = "APPROVED" if data.action == "APPROVE" else "REJECTED"

        if data.action == "APPROVE":
            changes = req.get("requested_changes", {})
            if changes:
                supabase.table("mg_customers").update(changes).eq("id", req["customer_id"]).execute()

        try:
            supabase.table("mg_customer_update_requests").update({
                "status": new_status,
                "approved_by": data.admin_id,
                "approved_at": "now()"
            }).eq("id", data.request_id).execute()
        except Exception:
            supabase.table("mg_customer_update_requests").update({
                "status": new_status
            }).eq("id", data.request_id).execute()

        msg = "சுயவிவர மாற்றம் வெற்றிகரமாக அங்கீகரிக்கப்பட்டது!" if new_status == "APPROVED" else "சுயவிவர மாற்றக் கோரிக்கை நிராகரிக்கப்பட்டது."
        clear_cached_customer_map()
        return {"status": "success", "message": msg}
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"சுயவிவர ஒப்புதல் பிழை: {str(e)}")

@app.post("/api/customer/new-full-kyc")
def create_full_kyc(data: FullCustomerKYCPayload):
    _validate_doc_memory_limit(data.customer_photo, "வாடிக்கையாளர் புகைப்படம்")
    _validate_doc_memory_limit(data.signature_photo, "கையொப்பப் படம்")
    _validate_doc_memory_limit(data.id_proof_photo, "அடையாள அட்டை படம்")
    try:
        clean_mobile = data.mobile.strip()
        existing = supabase.table("mg_customers").select("id, name, kyc_status").eq("mobile", clean_mobile).execute()
        existing_rows = existing.data or []

        non_rejected = [
            r for r in existing_rows
            if str(r.get("kyc_status") or "").strip().upper() != "REJECTED"
        ]
        if non_rejected:
            st_up = str(non_rejected[0].get("kyc_status") or "").strip().upper()
            st_lbl = "அங்கீகரிக்கப்பட்டது (VERIFIED)" if st_up == "VERIFIED" else "தலைமை ஒப்புதலில் உள்ளது (PENDING)"
            raise HTTPException(
                status_code=400,
                detail=f"இந்த மொபைல் எண் ஏற்கனவே உள்ளது ({non_rejected[0]['name']} - {st_lbl})."
            )

        record = data.model_dump()
        record["mobile"] = clean_mobile
        record["kyc_status"] = "PENDING"
        record["is_active"] = True

        # முன்பு REJECTED செய்யப்பட்ட வாடிக்கையாளர் அதே மொபைல் எண்ணில் மீண்டும் வந்தால், அதே பதிவைப் புதுப்பித்தல்
        if existing_rows:
            rejected_id = existing_rows[0]["id"]
            res = supabase.table("mg_customers").update(record).eq("id", rejected_id).execute()
            clear_cached_customer_map()
            return {
                "status": "success",
                "message": "முன்பு நிராகரிக்கப்பட்ட (REJECTED) வாடிக்கையாளர் விவரங்கள் புதிய முகவரி/ஆவணங்களுடன் புதுப்பிக்கப்பட்டு மீண்டும் தலைமை ஒப்புதலுக்கு அனுப்பப்பட்டது!",
                "data": res.data or []
            }

        res = supabase.table("mg_customers").insert(record).execute()
        clear_cached_customer_map()
        return {"status": "success", "message": "முழு KYC சமர்ப்பிக்கப்பட்டது! தலைமை ஒப்புதலுக்குக் காத்திருக்கிறது.", "data": res.data or []}
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"KYC பதிவு பிழை: {str(e)}")

@app.post("/api/customer/request-update")
def request_customer_update(data: CustomerUpdateRequest):
    try:
        record = {
            "customer_id": data.customer_id,
            "branch_id": data.branch_id,
            "requested_changes": data.requested_changes,
            "status": "PENDING"
        }
        res = supabase.table("mg_customer_update_requests").insert(record).execute()
        return {"status": "success", "message": "விபர மாற்றக் கோரிக்கை தலைமையக ஒப்புதலுக்கு அனுப்பப்பட்டது.", "data": res.data or []}
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"கோரிக்கை பதிவு பிழை: {str(e)}")

# ==========================================
# 🔄 உள்-பணப் பரிமாற்றம் & கருவூல மேலாண்மை (Treasury Transfers)
# ==========================================
@app.post("/api/treasury/transfer-request")
def create_treasury_transfer(data: dict):
    try:
        branch_id = data.get("branch_id") or 1
        trans_date = data.get("transaction_date") or datetime.now(IST).strftime("%Y-%m-%d")

        day_chk = (
            supabase.table("mg_branch_cash_days")
            .select("status")
            .eq("branch_id", branch_id)
            .eq("business_date", trans_date)
            .execute()
        )
        if day_chk.data and day_chk.data[0].get("status") == "CLOSED":
            raise HTTPException(
                status_code=400, 
                detail=f"⚠️ {trans_date} நாளுக்கான மாலை கணக்கு ஏற்கனவே பூட்டப்பட்டுவிட்டது!"
            )

        from_src, to_dest = "BRANCH_CASH", "HQ_VAULT"
        transfer_type = data.get("transfer_type")

        if transfer_type == "HQ_TO_BRANCH":
            from_src, to_dest = "HQ_VAULT", "BRANCH_CASH"
        elif transfer_type == "CASH_TO_BANK":
            from_src, to_dest = "BRANCH_CASH", "COMPANY_BANK"
        elif transfer_type == "BANK_TO_CASH":
            from_src, to_dest = "COMPANY_BANK", "BRANCH_CASH"

        rec = {
            "transfer_type": transfer_type,
            "from_source": from_src,
            "to_destination": to_dest,
            "branch_id": branch_id,
            "company_bank_id": data.get("company_bank_id"),
            "amount": float(data.get("amount") or 0.0),
            "carrier_person": data.get("carrier_person"),
            "reference_no": data.get("reference_no"),
            "proof_doc": data.get("proof_doc"),
            "notes": data.get("notes"),
            "status": "PENDING",
            "created_by": data.get("staff_id"),
            "transaction_date": trans_date,
            "created_at": datetime.now(IST).isoformat()
        }
        res = supabase.table("mg_treasury_transfers").insert(rec).execute()
        return {"status": "success", "message": "பணப் பரிமாற்றக் கோரிக்கை தலைமையக ஒப்புதலுக்கு அனுப்பப்பட்டது.", "data": res.data}
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"பரிமாற்றப் பதிவு பிழை: {str(e)}")

@app.post("/api/hq/approve-treasury-transfer")
def approve_treasury_transfer(data: TreasuryApprovalPayload):
    try:
        status = "APPROVED" if data.action == "APPROVE" else "REJECTED"
        t_res = supabase.table("mg_treasury_transfers").select("*").eq("id", data.transfer_id).execute()
        if not t_res.data:
            raise HTTPException(status_code=404, detail="பரிமாற்ற விபரம் கிடைக்கவில்லை")
        transfer = t_res.data[0]

        if status == "APPROVED" and transfer.get("company_bank_id"):
            amt = float(transfer.get("amount") or 0.0)
            ttype = transfer.get("transfer_type")
            if ttype in ["CASH_TO_BANK", "BANK_TO_CASH"]:
                record_company_bank_ledger(
                    company_bank_id=int(transfer["company_bank_id"]),
                    category="BRANCH_DEPOSIT" if ttype == "CASH_TO_BANK" else "BRANCH_WITHDRAWAL",
                    credit_amount=amt if ttype == "CASH_TO_BANK" else 0.0,
                    debit_amount=amt if ttype == "BANK_TO_CASH" else 0.0,
                    reference_no=transfer.get("reference_no") or f"TRS-{data.transfer_id}",
                    party_name=transfer.get("carrier_person") or "கிளைப் பரிமாற்றம்",
                    description="கிளை ரொக்கம் வங்கியில் டெபாசிட்" if ttype == "CASH_TO_BANK" else "வங்கியிலிருந்து கிளைக்குப் பணம் எடுத்தல்",
                    branch_id=transfer.get("branch_id"),
                    txn_date=transfer.get("transaction_date"),
                    created_by=data.admin_id,
                    update_bank_balance=True
                )

        supabase.table("mg_treasury_transfers").update({
            "status": status,
            "approved_by": data.admin_id,
            "approved_at": "now()"
        }).eq("id", data.transfer_id).execute()

        return {"status": "success", "message": f"பரிமாற்றம் வெற்றிகரமாக '{status}' செய்யப்பட்டது."}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

# ==========================================
# 🏷️ வட்டி தள்ளுபடி (Interest Rebate) ஒப்புதல் மையம்
# ==========================================
@app.post("/api/rebate/request")
def request_interest_rebate(data: dict):
    try:
        rec = {
            "visit_id": data.get("visit_id"),
            "loan_id": data.get("loan_id"),
            "loan_no": data.get("loan_no"),
            "customer_id": data.get("customer_id"),
            "branch_id": data.get("branch_id") or 1,
            "calculated_interest": float(data.get("calculated_interest") or 0),
            "requested_rebate": float(data.get("requested_rebate") or 0),
            "reason": data.get("reason") or "வட்டி தள்ளுபடி கோரிக்கை",
            "status": "PENDING",
            "requested_by": data.get("staff_id") or 1
        }
        res = supabase.table("mg_rebate_approvals").insert(rec).execute()
        req_id = res.data[0]["id"] if res.data else None
        return {"status": "success", "request_id": req_id, "message": "வட்டி தள்ளுபடி ஒப்புதலுக்கு அனுப்பப்பட்டது."}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/api/rebate/status/{req_id}")
def check_rebate_status(req_id: int):
    try:
        res = supabase.table("mg_rebate_approvals").select("status").eq("id", req_id).execute()
        status = res.data[0]["status"] if res.data else "PENDING"
        return {"status": "success", "approval_status": status}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/api/hq/pending-rebates")
def get_pending_rebates():
    try:
        c_map = get_cached_customer_map()
        
        br_res = supabase.table("mg_branches").select("id, branch_name").execute()
        b_map = {b["id"]: b.get("branch_name") for b in (br_res.data or [])}

        res = supabase.table("mg_rebate_approvals").select("*").eq("status", "PENDING").order("id", desc=True).execute()
        data = res.data or []
        for r in data:
            c = c_map.get(r.get("customer_id"), {})
            r["customer_name"] = c.get("name", "-")
            r["customer_mobile"] = c.get("mobile", "-")
            r["branch_name"] = b_map.get(r.get("branch_id"), f"கிளை #{r.get('branch_id')}")
        return {"status": "success", "data": data}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@app.post("/api/hq/approve-rebate")
def approve_rebate_request(data: dict):
    try:
        req_id = data.get("request_id")
        action = data.get("action")
        admin_id = data.get("admin_id") or 1
        new_status = "APPROVED" if action == "APPROVE" else "REJECTED"

        supabase.table("mg_rebate_approvals").update({
            "status": new_status,
            "approved_by": admin_id,
            "approved_at": datetime.now(IST).isoformat()
        }).eq("id", req_id).execute()

        # 🔓 தள்ளுபடி ஒப்புதல் முடிந்ததும் கிளை Held பட்டையில் உள்ள WAITING_HQ பூட்டை தானாகத் திறத்தல் (OTP விலக்கு மாற்றாமல்)
        try:
            reb_res = supabase.table("mg_rebate_approvals").select("id, visit_id, customer_id, branch_id").eq("id", req_id).limit(1).execute()
            if reb_res.data:
                reb = reb_res.data[0]
                target_vid = reb.get("visit_id")
                visit_row = None

                if target_vid:
                    v_res = supabase.table("mg_customer_visits").select("id, otp_exemption_status, draft_cart_json").eq("id", int(target_vid)).limit(1).execute()
                    if v_res.data:
                        visit_row = v_res.data[0]
                elif reb.get("customer_id") and reb.get("branch_id"):
                    v_res = (
                        supabase.table("mg_customer_visits")
                        .select("id, otp_exemption_status, draft_cart_json")
                        .eq("customer_id", int(reb["customer_id"]))
                        .eq("branch_id", int(reb["branch_id"]))
                        .in_("status", ["IN_PROGRESS", "HOLD", "WAITING_HQ"])
                        .order("id", desc=True)
                        .limit(1)
                        .execute()
                    )
                    if v_res.data:
                        visit_row = v_res.data[0]
                        supabase.table("mg_rebate_approvals").update({"visit_id": visit_row["id"]}).eq("id", req_id).execute()

                if visit_row and str(visit_row.get("otp_exemption_status") or "").upper() != "REQUESTED":
                    draft = visit_row.get("draft_cart_json") or {}
                    if isinstance(draft, str):
                        try:
                            draft = json.loads(draft)
                        except Exception:
                            draft = {}
                    if isinstance(draft, dict) and str(draft.get("exemption_status") or "").upper() == "WAITING_HQ":
                        draft["exemption_status"] = "NONE"
                        supabase.table("mg_customer_visits").update({"draft_cart_json": draft}).eq("id", visit_row["id"]).execute()
        except Exception as unlock_err:
            print("Rebate auto-unlock note:", unlock_err)

        return {"status": "success", "message": f"வட்டி தள்ளுபடி கோரிக்கை '{new_status}' செய்யப்பட்டது."}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

# ==========================================
# 🪙 நகை வாங்குதல் (GP) & நகை விற்பனை (GS) API-கள்
# ==========================================
@app.get("/api/gp/next-no")
def get_next_gp_no(branch_id: int = Query(...)):
    try:
        branch_res = supabase.table("mg_branches").select("branch_code").eq("id", branch_id).execute()
        branch_code = branch_res.data[0]["branch_code"].strip().upper() if branch_res.data else "BR"
        count_res = supabase.table("mg_gold_purchases").select("id", count="exact").eq("branch_id", branch_id).execute()
        next_count = (count_res.count or len(count_res.data or [])) + 1
        return {"status": "success", "branch_code": branch_code, "next_gp_no": f"{branch_code}/GP/{next_count:04d}"}
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"GP எண் பிழை: {str(e)}")

@app.get("/api/gs/next-no")
def get_next_gs_no(branch_id: int = Query(...)):
    try:
        branch_res = supabase.table("mg_branches").select("branch_code").eq("id", branch_id).execute()
        branch_code = branch_res.data[0]["branch_code"].strip().upper() if branch_res.data else "BR"
        count_res = supabase.table("mg_gold_sales").select("id", count="exact").eq("branch_id", branch_id).execute()
        next_count = (count_res.count or len(count_res.data or [])) + 1
        return {"status": "success", "branch_code": branch_code, "next_gs_no": f"{branch_code}/GS/{next_count:04d}"}
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"GS எண் பிழை: {str(e)}")

@app.get("/api/gs/branch-stock")
def get_branch_sale_stock(branch_id: int = Query(...)):
    try:
        res = (
            supabase.table("mg_gold_purchase_items")
            .select("*")
            .eq("stock_status", "ALLOCATED_FOR_SALE")
            .eq("allocated_branch_id", branch_id)
            .order("id", desc=False)
            .execute()
        )
        return {"status": "success", "data": res.data or []}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/api/gss/next-no")
def get_next_gss_no(branch_id: int = Query(...)):
    try:
        branch_res = supabase.table("mg_branches").select("branch_code").eq("id", branch_id).execute()
        branch_code = branch_res.data[0]["branch_code"].strip().upper() if branch_res.data else "BR"
        count_res = supabase.table("mg_customer_savings_accounts").select("id", count="exact").eq("branch_id", branch_id).execute()
        next_count = (count_res.count or len(count_res.data or [])) + 1
        return {"status": "success", "branch_code": branch_code, "next_gss_no": f"{branch_code}/GSS/{next_count:04d}"}
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"GSS எண் பிழை: {str(e)}")

@app.get("/api/customer/{customer_id}/gss-accounts")
def get_customer_gss_accounts(customer_id: int):
    try:
        sch_res = supabase.table("mg_savings_schemes").select("*").execute()
        sch_map = {s["id"]: s for s in (sch_res.data or [])}

        acc_res = (
            supabase.table("mg_customer_savings_accounts")
            .select("*")
            .eq("customer_id", customer_id)
            .eq("status", "ACTIVE")
            .order("id", desc=False)
            .execute()
        )
        accounts = acc_res.data or []
        for acc in accounts:
            acc["scheme_details"] = sch_map.get(acc.get("scheme_id"), {})
            txn_res = (
                supabase.table("mg_savings_transactions")
                .select("*")
                .eq("account_id", acc["id"])
                .order("id", desc=False)
                .execute()
            )
            acc["transactions"] = txn_res.data or []

        return {"status": "success", "data": accounts}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@app.post("/api/gss/request-maturity-benefit")
def request_gss_maturity_benefit(data: dict):
    try:
        acc_id = int(data.get("account_id"))
        proposed_amt = float(data.get("proposed_benefit") or 0)
        supabase.table("mg_customer_savings_accounts").update({
            "proposed_benefit_amount": proposed_amt,
            "benefit_approval_status": "PENDING"
        }).eq("id", acc_id).execute()
        return {"status": "success", "message": "மெச்சியுரிட்டி பெனிபிட் கோரிக்கை தலைமையக ஒப்புதலுக்கு அனுப்பப்பட்டது!"}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/api/hq/pending-gss-benefits")
def get_pending_gss_benefits():
    try:
        acc_res = supabase.table("mg_customer_savings_accounts").select("*").eq("benefit_approval_status", "PENDING").execute()
        accounts = acc_res.data or []
        cust_res = supabase.table("mg_customers").select("id, name, mobile").execute()
        cust_map = {c["id"]: c for c in (cust_res.data or [])}
        br_res = supabase.table("mg_branches").select("id, branch_name").execute()
        br_map = {b["id"]: b["branch_name"] for b in (br_res.data or [])}
        sch_res = supabase.table("mg_savings_schemes").select("id, scheme_name").execute()
        sch_map = {s["id"]: s["scheme_name"] for s in (sch_res.data or [])}

        for a in accounts:
            c = cust_map.get(a.get("customer_id"), {})
            a["customer_name"] = c.get("name", "-")
            a["customer_mobile"] = c.get("mobile", "-")
            a["branch_name"] = br_map.get(a.get("branch_id"), "-")
            a["scheme_name"] = sch_map.get(a.get("scheme_id"), "GSS")
        return {"status": "success", "data": accounts}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@app.post("/api/hq/approve-gss-benefit")
def approve_gss_benefit(data: dict):
    try:
        acc_id = int(data.get("account_id"))
        action = data.get("action")
        edited_amt = float(data.get("approved_amount") or 0)
        if action == "APPROVE":
            supabase.table("mg_customer_savings_accounts").update({
                "approved_benefit_amount": edited_amt,
                "benefit_approval_status": "APPROVED"
            }).eq("id", acc_id).execute()
            return {"status": "success", "message": f"₹{edited_amt} மெச்சியுரிட்டி பெனிபிட் அங்கீகரிக்கப்பட்டது!"}
        else:
            supabase.table("mg_customer_savings_accounts").update({
                "benefit_approval_status": "REJECTED"
            }).eq("id", acc_id).execute()
            return {"status": "success", "message": "பெனிபிட் கோரிக்கை நிராகரிக்கப்பட்டது."}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/api/admin/gss-schemes")
def get_gss_schemes():
    try:
        res = supabase.table("mg_savings_schemes").select("*").eq("is_active", True).order("id", desc=True).execute()
        return {"status": "success", "data": res.data or []}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@app.post("/api/admin/gss-scheme/create")
def create_gss_scheme(data: dict):
    try:
        code = str(data.get("scheme_code") or "").strip().upper()
        check = supabase.table("mg_savings_schemes").select("id").eq("scheme_code", code).execute()
        if check.data:
            raise HTTPException(status_code=400, detail="இந்தத் திட்டக் குறியீடு ஏற்கனவே உள்ளது.")

        rec = {
            "scheme_code": code,
            "scheme_name": str(data.get("scheme_name") or "").strip(),
            "calculation_type": data.get("calculation_type", "FIXED_AMOUNT"),
            "frequency": data.get("frequency", "MONTHLY"),
            "installment_amount": float(data.get("installment_amount") or 0),
            "tenure_limit_type": data.get("tenure_limit_type", "LIMITED"),
            "tenure_count": int(data.get("tenure_count") or 12),
            "grace_period_days": int(data.get("grace_period_days") or 5),
            "penalty_per_thousand": float(data.get("penalty_per_thousand") if data.get("penalty_per_thousand") is not None else 1.0),
            "is_active": True
        }
        res = supabase.table("mg_savings_schemes").insert(rec).execute()
        return {"status": "success", "message": "புதிய நகை சேமிப்புத் திட்டம் உருவாக்கப்பட்டது!", "data": res.data}
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@app.delete("/api/admin/gss-scheme/{scheme_id}")
def delete_gss_scheme(scheme_id: int):
    try:
        supabase.table("mg_savings_schemes").delete().eq("id", scheme_id).execute()
        return {"status": "success", "message": "திட்டம் நீக்கப்பட்டது."}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

# ==========================================
# 📦 GP நகை இருப்பு & தலைமையக ஒதுக்கீடு (Stock Flow APIs)
# ==========================================
@app.get("/api/gp/branch-purchased-stock")
def get_branch_purchased_stock(branch_id: int = Query(...)):
    try:
        p_res = supabase.table("mg_gold_purchases").select("id, gp_no, transaction_date").eq("branch_id", branch_id).execute()
        p_map = {p["id"]: p for p in (p_res.data or [])}
        if not p_map:
            return {"status": "success", "data": []}

        items_res = (
            supabase.table("mg_gold_purchase_items")
            .select("*")
            .in_("purchase_id", list(p_map.keys()))
            .eq("stock_status", "AT_BRANCH")
            .order("id", desc=False)
            .execute()
        )
        data = items_res.data or []
        for x in data:
            p = p_map.get(x.get("purchase_id"), {})
            x["gp_no"] = p.get("gp_no", "-")
            x["purchase_date"] = p.get("transaction_date", "-")
        return {"status": "success", "data": data}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@app.post("/api/gp/send-to-hq")
def send_gp_items_to_hq(data: dict):
    try:
        item_ids = data.get("item_ids") or []
        if not item_ids:
            raise HTTPException(status_code=400, detail="அனுப்ப வேண்டிய நகைகளைத் தேர்வு செய்யவும்.")
        supabase.table("mg_gold_purchase_items").update({"stock_status": "SENT_TO_HQ"}).in_("id", item_ids).execute()
        return {"status": "success", "message": f"{len(item_ids)} நகைகள் தலைமையகத்திற்கு வெற்றிகரமாக அனுப்பப்பட்டன!"}
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/api/hq/gp-stock-list")
def get_hq_gp_stock_list():
    try:
        br_res = supabase.table("mg_branches").select("id, branch_name, branch_code").execute()
        b_map = {b["id"]: b for b in (br_res.data or [])}

        p_res = supabase.table("mg_gold_purchases").select("id, gp_no, branch_id, transaction_date").execute()
        p_map = {p["id"]: p for p in (p_res.data or [])}

        items_res = (
            supabase.table("mg_gold_purchase_items")
            .select("*")
            .in_("stock_status", ["SENT_TO_HQ", "ALLOCATED_FOR_SALE"])
            .order("id", desc=True)
            .execute()
        )
        data = items_res.data or []
        for x in data:
            p = p_map.get(x.get("purchase_id"), {})
            b = b_map.get(p.get("branch_id"), {})
            alloc_b = b_map.get(x.get("allocated_branch_id"), {})
            x["gp_no"] = p.get("gp_no", "-")
            x["purchase_date"] = p.get("transaction_date", "-")
            x["from_branch_name"] = b.get("branch_name", "-")
            x["allocated_branch_name"] = alloc_b.get("branch_name", "-")
        return {"status": "success", "data": data}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@app.post("/api/hq/allocate-stock-for-sale")
def allocate_stock_for_sale(data: dict):
    try:
        item_id = data.get("item_id")
        target_branch_id = data.get("allocated_branch_id")
        sell_rate = float(data.get("selling_rate_per_gram") or 0)
        making_chg = float(data.get("making_charge") or 0)
        gst_pct = float(data.get("gst_percent") if data.get("gst_percent") is not None else 3.0)

        if not item_id or not target_branch_id or sell_rate <= 0:
            raise HTTPException(status_code=400, detail="கிளை மற்றும் விற்பனை கிராம் விலையைச் சரியாக உள்ளிடவும்.")

        supabase.table("mg_gold_purchase_items").update({
            "stock_status": "ALLOCATED_FOR_SALE",
            "allocated_branch_id": int(target_branch_id),
            "selling_rate_per_gram": sell_rate,
            "making_charge": making_chg,
            "gst_percent": gst_pct
        }).eq("id", item_id).execute()

        return {"status": "success", "message": "நகை விற்பனைக்காகக் கிளைக்கு வெற்றிகரமாக ஒதுக்கப்பட்டது!"}
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

# கூடையில் இருந்து நகைக்கடனை நீக்கும் API (Undo Cart Item)
@app.delete("/api/loan/{loan_id}")
def delete_pawn_loan_from_cart(loan_id: int):
    try:
        supabase.table("mg_gold_packets").delete().eq("loan_id", loan_id).execute()
        supabase.table("mg_gold_loan_items").delete().eq("loan_id", loan_id).execute()
        supabase.table("mg_gold_loans").delete().eq("id", loan_id).execute()
        return {"status": "success", "message": "கடன் நீக்கப்பட்டது."}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

# =========================================================================
# 💎 STANDARD INVESTMENT (SI / FD) API ENDPOINTS
# =========================================================================
@app.get("/api/admin/si-schemes")
def get_si_schemes():
    try:
        res = supabase.table("mg_si_schemes").select("*").eq("is_active", True).order("id", desc=True).execute()
        return {"status": "success", "data": res.data or []}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@app.post("/api/admin/si-scheme/create")
def create_si_scheme(data: dict):
    try:
        rec = {
            "scheme_code": str(data.get("scheme_code") or "").strip().upper(),
            "scheme_name": str(data.get("scheme_name") or "").strip(),
            "tenure_value": int(data.get("tenure_value") or 12),
            "tenure_unit": str(data.get("tenure_unit") or "MONTH"),
            "locking_period_months": int(data.get("locking_period_months") or 0),
            "min_amount": float(data.get("min_amount") or 10000),
            "return_calc_type": str(data.get("return_calc_type") or "SIMPLE"),
            "return_calc_period": str(data.get("return_calc_period") or "MONTH"),
            "payout_frequency": str(data.get("payout_frequency") or "MONTHLY"),
            "return_rate": float(data.get("return_rate") or 0),
            "preclose_slabs": data.get("preclose_slabs") or [],
            "periodic_return_per_lakh": float(data.get("periodic_return_per_lakh") or 0),
            "maturity_amount_per_lakh": float(data.get("maturity_amount_per_lakh") or 0),
            "is_active": True
        }
        res = supabase.table("mg_si_schemes").insert(rec).execute()
        return {"status": "success", "message": "புதிய Standard Investment (SI) திட்டம் உருவாக்கப்பட்டது!", "data": res.data}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@app.delete("/api/admin/si-scheme/{scheme_id}")
def delete_si_scheme(scheme_id: int):
    try:
        supabase.table("mg_si_schemes").update({"is_active": False}).eq("id", scheme_id).execute()
        return {"status": "success", "message": "SI திட்டம் நீக்கப்பட்டது."}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/api/si/next-no")
def get_next_si_no(branch_id: int = 1):
    try:
        br = supabase.table("mg_branches").select("branch_code").eq("id", branch_id).execute()
        b_code = br.data[0]["branch_code"].strip().upper() if br.data else "BR"

        max_num = 0
        res = supabase.table("mg_si_accounts").select("si_no").eq("branch_id", branch_id).execute()
        for row in (res.data or []):
            sno = str(row.get("si_no") or "").strip().upper()
            if "/" in sno:
                tail = sno.split("/")[-1]
                if tail.isdigit():
                    max_num = max(max_num, int(tail))

        next_num = max_num + 1
        return {"status": "success", "next_si_no": f"{b_code}/SI/{next_num:04d}"}
    except Exception:
        return {"status": "success", "next_si_no": "BR/SI/0001"}

@app.get("/api/customer/{customer_id}/si-accounts")
def get_customer_si_accounts(customer_id: int):
    try:
        res = supabase.table("mg_si_accounts").select("*, mg_si_schemes(*)").eq("customer_id", customer_id).eq("status", "ACTIVE").order("id", desc=True).execute()
        accounts = res.data or []
        for acc in accounts:
            acc["scheme_details"] = acc.get("mg_si_schemes") or {}
            p_res = supabase.table("mg_si_return_payouts").select("*").eq("si_account_id", acc["id"]).order("id", desc=False).execute()
            acc["payouts"] = p_res.data or []
        return {"status": "success", "data": accounts}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@app.post("/api/si/request-closure")
def request_si_closure(data: dict):
    try:
        acc_id = int(data.get("account_id"))
        closure_type = str(data.get("closure_type") or "MATURITY")
        prop_prin = float(data.get("proposed_principal") or 0)
        prop_ben = float(data.get("proposed_benefit") or 0)
        supabase.table("mg_si_accounts").update({
            "closure_type": closure_type,
            "approval_status": "PENDING",
            "proposed_principal": prop_prin,
            "proposed_benefit": prop_ben
        }).eq("id", acc_id).execute()
        return {"status": "success", "message": "SI கணக்கு முடிப்பு / ப்ரீ-குளோஸ் கோரிக்கை தலைமையக ஒப்புதலுக்கு அனுப்பப்பட்டது!"}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/api/hq/pending-si-approvals")
def get_pending_si_approvals():
    try:
        res = supabase.table("mg_si_accounts").select("*, mg_customers(name, mobile), mg_branches(branch_name), mg_si_schemes(scheme_name)").eq("approval_status", "PENDING").execute()
        out = []
        for r in (res.data or []):
            out.append({
                "id": r["id"],
                "si_no": r.get("si_no"),
                "closure_type": r.get("closure_type", "MATURITY"),
                "branch_name": (r.get("mg_branches") or {}).get("branch_name", "-"),
                "customer_name": (r.get("mg_customers") or {}).get("name", "-"),
                "customer_mobile": (r.get("mg_customers") or {}).get("mobile", "-"),
                "scheme_name": (r.get("mg_si_schemes") or {}).get("scheme_name", "SI"),
                "principal_amount": r.get("principal_amount", 0),
                "total_return_paid": r.get("total_return_paid", 0),
                "proposed_principal": r.get("proposed_principal", 0),
                "proposed_benefit": r.get("proposed_benefit", 0)
            })
        return {"status": "success", "data": out}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@app.post("/api/hq/approve-si-closure")
def approve_si_closure(data: dict):
    try:
        acc_id = int(data.get("account_id"))
        action = data.get("action")
        app_prin = float(data.get("approved_principal") or 0)
        app_ben = float(data.get("approved_benefit") or 0)
        if action == "APPROVE":
            supabase.table("mg_si_accounts").update({
                "approval_status": "APPROVED",
                "approved_principal": app_prin,
                "approved_benefit": app_ben
            }).eq("id", acc_id).execute()
            return {"status": "success", "message": f"SI அனுமதி வழங்கப்பட்டது! (அசல்: ₹{app_prin}, பெனிபிட்: ₹{app_ben})"}
        else:
            supabase.table("mg_si_accounts").update({
                "approval_status": "REJECTED"
            }).eq("id", acc_id).execute()
            return {"status": "success", "message": "SI கோரிக்கை நிராகரிக்கப்பட்டது."}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

# ==============================================================================
# 📋 DOCUMENT CHECKLIST MASTER (SCHEME-WISE) & FAST AUDIT APIs (50-50 Pagination)
# ==============================================================================

def extract_visit_action_items(actions_summary: str):
    """
    வருகை சுருக்கத்திலிருந்து தனித்தனி நடவடிக்கைகளையும் அவற்றின் எண்களையும் (GL No, GP No, RD No...) பிரித்தெடுத்தல்
    """
    summary = actions_summary or ""
    parts = [p.strip() for p in summary.split(",") if p.strip()]
    extracted = []

    for p in parts:
        low = p.lower()
        # அடைப்புக்குறிக்குள் உள்ள எண் எடுத்தல்: எ.கா: நகைக்கடன் (AVL/0050) -> AVL/0050
        m = re.search(r'\(([^)]+)\)', p)
        ref_val = m.group(1).strip() if m else "-"

        if "நகைக்கடன் (" in low or "new loan" in low or "pledge" in low:
            extracted.append({"activity_type": "GL_NEW", "ref_no": ref_val})
        elif "முழு கடன் முடிப்பு" in low or "closure" in low:
            extracted.append({"activity_type": "GL_CLOSE", "ref_no": ref_val})
        elif "வட்டி வரவு" in low or "பகுதி அசல்" in low:
            extracted.append({"activity_type": "GL_PART_PRINCIPAL", "ref_no": ref_val})
        elif "நகை வாங்குதல்" in low or "/gp/" in low:
            extracted.append({"activity_type": "OLD_GOLD", "ref_no": ref_val})
        elif "நகை விற்பனை" in low or "/gs/" in low:
            extracted.append({"activity_type": "GOLD_SALE", "ref_no": ref_val})
        elif "gss" in low:
            extracted.append({"activity_type": "GSS", "ref_no": ref_val})
        elif "rd" in low:
            extracted.append({"activity_type": "RD", "ref_no": ref_val})
        elif "si " in low or "/si/" in low:
            extracted.append({"activity_type": "SI", "ref_no": ref_val})

    if not extracted:
        extracted.append({"activity_type": "GL_NEW", "ref_no": "-"})
    return extracted

@app.post("/api/hq/approve-visit")
def process_visit_approval(data: ApprovalActionPayload):
    try:
        if data.action != "APPROVE":
            v_chk = supabase.table("mg_customer_visits").select("*").eq("id", data.request_id).execute()
            visit_row = v_chk.data[0] if v_chk.data else {}
            v_date = visit_row.get("transaction_date")
            v_cust_id = visit_row.get("customer_id")

            supabase.table("mg_customer_visits").update({
                "status": "REJECTED",
                "audit_status": "REJECTED"
            }).eq("id", data.request_id).execute()

            # 1. இந்த வருகையில் உருவான புதிய நகைக்கடன்கள் & பாக்கெட்டுகளை CANCELLED ஆக்குதல்
            try:
                rej_loans = supabase.table("mg_gold_loans").select("id, loan_no").eq("visit_id", data.request_id).execute().data or []
                if rej_loans:
                    loan_ids = [l["id"] for l in rej_loans]
                    loan_nos_rej = [str(l.get("loan_no") or "").strip() for l in rej_loans if l.get("loan_no")]
                    supabase.table("mg_gold_loans").update({"status": "CANCELLED"}).in_("id", loan_ids).execute()
                    supabase.table("mg_gold_packets").update({"packet_status": "CANCELLED"}).in_("loan_id", loan_ids).execute()
                    for r_no in loan_nos_rej:
                        try:
                            supabase.table("mg_staff_incentive_ledger").delete().eq("ref_no", r_no).execute()
                        except Exception:
                            pass
            except Exception as cancel_err:
                print("Auto-cancel loans note:", cancel_err)

            # 2. இந்த வருகையில் கட்டப்பட்ட வட்டி / பகுதி அசல் / கடன் முடிப்பைத் தலைகீழாக மாற்றுதல் (Rollback)
            try:
                reps = supabase.table("mg_loan_repayments").select("*").eq("visit_id", data.request_id).execute().data or []
                for rp in reps:
                    lid = rp.get("loan_id")
                    prin_paid = float(rp.get("principal_paid") or 0.0)
                    if lid:
                        l_res = supabase.table("mg_gold_loans").select("*").eq("id", lid).execute().data or []
                        if l_res:
                            l_row = l_res[0]
                            curr_prin = float(l_row.get("outstanding_principal") or l_row.get("loan_amount") or 0.0)
                            restored_prin = round(curr_prin + prin_paid, 2)

                            # முந்தைய வட்டி வரவுத் தேதியை (அல்லது கடன் தொடங்கிய தேதியை) மீட்டெடுத்தல்
                            prev_reps = (
                                supabase.table("mg_loan_repayments")
                                .select("transaction_date")
                                .eq("loan_id", lid)
                                .neq("visit_id", data.request_id)
                                .order("id", desc=True)
                                .limit(1)
                                .execute()
                                .data or []
                            )
                            restored_int_date = (
                                prev_reps[0].get("transaction_date")
                                if prev_reps
                                else l_row.get("transaction_date")
                            )

                            supabase.table("mg_gold_loans").update({
                                "outstanding_principal": restored_prin,
                                "last_interest_paid_date": restored_int_date,
                                "status": "ACTIVE",
                                "closed_date": None
                            }).eq("id", lid).execute()
                            if l_row.get("loan_no"):
                                supabase.table("mg_gold_packets").update({
                                    "is_loan_closed": False,
                                    "updated_at": datetime.now(IST).isoformat()
                                }).eq("loan_no", l_row["loan_no"]).execute()
                                try:
                                    supabase.table("mg_staff_incentive_ledger").delete().eq("ref_no", l_row["loan_no"]).eq("txn_date", rp.get("transaction_date")).in_("txn_type", ["GL_CLOSE", "GL_PART_PRINCIPAL"]).execute()
                                except Exception:
                                    pass
                if reps:
                    supabase.table("mg_loan_repayments").delete().eq("visit_id", data.request_id).execute()
            except Exception as rep_err:
                print("Rollback repayment note:", rep_err)

            # 3. இந்த வருகையில் நடந்த GP, GS, GSS, RD, SI பதிவுகளை CANCELLED / நீக்குதல்
            try:
                gps = supabase.table("mg_gold_purchases").select("id, gp_no").eq("visit_id", data.request_id).execute().data or []
                for gp in gps:
                    supabase.table("mg_gold_purchase_items").delete().eq("purchase_id", gp["id"]).execute()
                    if gp.get("gp_no"):
                        try:
                            supabase.table("mg_staff_incentive_ledger").delete().eq("ref_no", gp["gp_no"]).execute()
                        except Exception:
                            pass
                supabase.table("mg_gold_purchases").update({"status": "CANCELLED"}).eq("visit_id", data.request_id).execute()

                gss_list = supabase.table("mg_savings_transactions").select("*").eq("visit_id", data.request_id).execute().data or []
                for gt in gss_list:
                    if gt.get("receipt_no") and str(gt["receipt_no"]).endswith("/NEW") and gt.get("account_id"):
                        supabase.table("mg_customer_savings_accounts").update({"status": "CANCELLED"}).eq("id", gt["account_id"]).execute()
                if gss_list:
                    supabase.table("mg_savings_transactions").delete().eq("visit_id", data.request_id).execute()

                rd_list = supabase.table("mg_rd_transactions").select("*").eq("visit_id", data.request_id).execute().data or []
                for rt in rd_list:
                    if rt.get("receipt_no") and str(rt["receipt_no"]).endswith("/NEW") and rt.get("account_id"):
                        supabase.table("mg_rd_accounts").update({"status": "CANCELLED"}).eq("id", rt["account_id"]).execute()
                if rd_list:
                    supabase.table("mg_rd_transactions").delete().eq("visit_id", data.request_id).execute()

                if v_cust_id and v_date:
                    v_sum_txt = str(visit_row.get("actions_summary") or "")
                    si_refs = [m.strip().upper() for m in re.findall(r"\b(?:SI|FD)\s*\(([^)]+)\)", v_sum_txt, flags=re.IGNORECASE)]
                    if si_refs:
                        supabase.table("mg_si_accounts").update({"status": "CANCELLED"}).eq("customer_id", v_cust_id).in_("si_no", si_refs).execute()
            except Exception as sub_err:
                print("Rollback sub-items note:", sub_err)

            return {"status": "success", "message": "வருகை நிராகரிக்கப்பட்டு, தொடர்புடைய கடன்/பாக்கெட்/வரவுகள் பாதுகாப்பாக ரத்து செய்யப்பட்டன."}

        v_res = supabase.table("mg_customer_visits").select("*").eq("id", data.request_id).execute()
        if not v_res.data:
            raise HTTPException(status_code=404, detail="வருகை விபரம் கிடைக்கவில்லை.")
            
        visit = v_res.data[0]

        all_rules = supabase.table("mg_audit_document_rules").select("*").execute().data or []
        sch_res = supabase.table("mg_loan_schemes").select("scheme_name, scheme_code").execute().data or []
        scheme_name_to_code = {s["scheme_name"]: s["scheme_code"] for s in sch_res}

        loans_res = supabase.table("mg_gold_loans").select("loan_no, scheme_name").eq("visit_id", visit["id"]).execute().data or []
        loan_no_to_scheme_code = {l["loan_no"]: scheme_name_to_code.get(l.get("scheme_name"), "ALL") for l in loans_res}

        action_items = extract_visit_action_items(visit.get("actions_summary") or "")
        docs_payload = []

        for item in action_items:
            act = item["activity_type"]
            ref = item["ref_no"]
            target_scheme_code = loan_no_to_scheme_code.get(ref, "ALL") if act == "GL_NEW" else "ALL"

            for r in all_rules:
                if r["activity_type"] != act:
                    continue
                rule_sch = str(r.get("scheme_code") or "ALL").strip().upper()
                if rule_sch == "ALL" or rule_sch == str(target_scheme_code).upper():
                    docs_payload.append({
                        "visit_id": visit["id"],
                        "branch_id": visit.get("branch_id") or 1,
                        "customer_id": visit.get("customer_id"),
                        "transaction_date": visit.get("transaction_date"),
                        "activity_type": act,
                        "ref_no": ref,
                        "document_name": r["document_name"],
                        "doc_status": "PENDING_UPLOAD"
                    })

        # 🛡️ ஏற்கனவே இந்த வருகைக்கு ஆவணங்கள் உருவாக்கப்பட்டிருந்தால் மீண்டும் சேர்க்காமல் தடுத்தல்
        existing_docs = (
            supabase.table("mg_visit_audit_documents")
            .select("activity_type, ref_no, document_name")
            .eq("visit_id", visit["id"])
            .execute()
            .data or []
        )
        existing_keys = {
            (
                str(d.get("activity_type") or "").strip().upper(),
                str(d.get("ref_no") or "-").strip().upper(),
                str(d.get("document_name") or "").strip().upper(),
            )
            for d in existing_docs
        }

        unique_docs_payload = []
        seen_new = set()
        for dp in docs_payload:
            key = (
                str(dp.get("activity_type") or "").strip().upper(),
                str(dp.get("ref_no") or "-").strip().upper(),
                str(dp.get("document_name") or "").strip().upper(),
            )
            if key not in existing_keys and key not in seen_new:
                seen_new.add(key)
                unique_docs_payload.append(dp)

        if unique_docs_payload:
            supabase.table("mg_visit_audit_documents").insert(unique_docs_payload).execute()
            new_audit_st = "DOCS_PENDING"
            msg = f"வருகை அங்கீகரிக்கப்பட்டது! கிளை இணைக்க வேண்டிய {len(unique_docs_payload)} ஆவணங்கள் பட்டியலிடப்பட்டன."
        elif existing_docs:
            new_audit_st = visit.get("audit_status") or "DOCS_PENDING"
            msg = f"வருகை ஏற்கனவே அங்கீகரிக்கப்பட்டு {len(existing_docs)} ஆவணங்கள் பட்டியலில் உள்ளன."
        else:
            new_audit_st = "AUDITED"
            msg = "வருகை அங்கீகரிக்கப்பட்டு தணிக்கை நிறைவடைந்தது."

        supabase.table("mg_customer_visits").update({
            "status": "VERIFIED",
            "audit_status": new_audit_st
        }).eq("id", data.request_id).execute()

        try:
            approved_loans = (
                supabase.table("mg_gold_loans")
                .select("id, loan_no, customer_id, branch_id, status")
                .eq("visit_id", visit["id"])
                .eq("status", "ACTIVE")
                .execute()
                .data or []
            )

            existing_lno_set = {str(x.get("loan_no") or "").strip().upper() for x in approved_loans}
            gl_refs = [
                str(it.get("ref_no") or "").strip()
                for it in action_items
                if it.get("activity_type") == "GL_NEW" and it.get("ref_no") and it.get("ref_no") != "-"
            ]
            for ref_lno in gl_refs:
                if ref_lno.upper() not in existing_lno_set:
                    l_fallback = (
                        supabase.table("mg_gold_loans")
                        .select("id, loan_no, customer_id, branch_id, status")
                        .eq("loan_no", ref_lno)
                        .eq("status", "ACTIVE")
                        .execute()
                        .data or []
                    )
                    if l_fallback:
                        approved_loans.extend(l_fallback)
                        existing_lno_set.add(ref_lno.upper())

            for ln in approved_loans:
                l_no = str(ln.get("loan_no") or "").strip()
                if not l_no:
                    continue
                exist_pkt = supabase.table("mg_gold_packets").select("id").eq("loan_no", l_no).execute().data or []
                if not exist_pkt:
                    pkt_ins = supabase.table("mg_gold_packets").insert({
                        "loan_id": ln["id"],
                        "loan_no": l_no,
                        "customer_id": ln.get("customer_id") or visit.get("customer_id"),
                        "branch_id": ln.get("branch_id") or visit.get("branch_id") or 1,
                        "packet_status": "AT_BRANCH_NEW",
                        "current_location": "BRANCH",
                        "is_loan_closed": False,
                        "is_handed_over": False,
                        "audit_notes": "தலைமையக வருகை ஒப்புதலுக்குப் பிறகு பாக்கெட் உருவாக்கப்பட்டது"
                    }).execute()
                    if pkt_ins.data:
                        supabase.table("mg_gold_packet_movements").insert({
                            "packet_id": pkt_ins.data[0]["id"],
                            "loan_no": l_no,
                            "action_type": "PACKET_CREATED_AFTER_HQ_APPROVAL",
                            "from_location": "CUSTOMER",
                            "to_location": "BRANCH",
                            "verified_by_hq": True,
                            "performed_by": data.admin_id,
                            "remarks": "தலைமையகம் வருகைக்கு ஒப்புதல் அளித்த பின் பாக்கெட் உருவாக்கப்பட்டது"
                        }).execute()
        except Exception as pkt_app_err:
            print("Post-approval packet creation note:", pkt_app_err)

        return {"status": "success", "message": msg}
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/api/admin/audit-doc-rules")
def get_audit_doc_rules():
    res = supabase.table("mg_audit_document_rules").select("*").order("activity_type").order("id").execute()
    rows = res.data or []
    for r in rows:
        if "is_mandatory" not in r or r.get("is_mandatory") is None:
            r["is_mandatory"] = True
    return {"status": "success", "data": rows}

@app.post("/api/admin/audit-doc-rule/create")
def create_audit_doc_rule(data: dict):
    act = str(data.get("activity_type") or "").strip()
    doc_name = str(data.get("document_name") or "").strip()
    sch_code = str(data.get("scheme_code") or "ALL").strip().upper()
    is_mand = bool(data.get("is_mandatory", True))
    if not act or not doc_name:
        raise HTTPException(status_code=400, detail="நடவடிக்கை மற்றும் ஆவணத்தின் பெயரை உள்ளிடவும்.")
    rec = {
        "activity_type": act,
        "scheme_code": sch_code if act == "GL_NEW" else "ALL",
        "document_name": doc_name,
        "is_mandatory": is_mand
    }
    try:
        supabase.table("mg_audit_document_rules").insert(rec).execute()
    except Exception:
        rec.pop("is_mandatory", None)
        supabase.table("mg_audit_document_rules").insert(rec).execute()
    return {"status": "success", "message": "புதிய ஆவண விதி சேர்க்கப்பட்டது!"}

@app.put("/api/admin/audit-doc-rule/{rule_id}")
def update_audit_doc_rule(rule_id: int, data: dict):
    act = str(data.get("activity_type") or "").strip()
    doc_name = str(data.get("document_name") or "").strip()
    sch_code = str(data.get("scheme_code") or "ALL").strip().upper()
    is_mand = bool(data.get("is_mandatory", True))
    if not act or not doc_name:
        raise HTTPException(status_code=400, detail="நடவடிக்கை மற்றும் ஆவணத்தின் பெயரை உள்ளிடவும்.")
    rec = {
        "activity_type": act,
        "scheme_code": sch_code if act == "GL_NEW" else "ALL",
        "document_name": doc_name,
        "is_mandatory": is_mand
    }
    try:
        supabase.table("mg_audit_document_rules").update(rec).eq("id", rule_id).execute()
    except Exception:
        rec.pop("is_mandatory", None)
        supabase.table("mg_audit_document_rules").update(rec).eq("id", rule_id).execute()
    return {"status": "success", "message": "ஆவண விதி வெற்றிகரமாகப் புதுப்பிக்கப்பட்டது!"}

@app.delete("/api/admin/audit-doc-rule/{rule_id}")
def delete_audit_doc_rule(rule_id: int):
    supabase.table("mg_audit_document_rules").delete().eq("id", rule_id).execute()
    return {"status": "success", "message": "ஆவண விதி நீக்கப்பட்டது."}
    
@app.get("/api/audit/visits")
def get_audit_visits_list(
    branch_id: int = 0,
    txn_date: str = "",
    audit_status: str = "ALL",
    search: str = "",
    page: int = 1,
    page_size: int = 50
):
    """
    ⚡ அதிவேக API: படங்களை (doc_file_url) தவிர்த்து 50-50 வருகைகளாகப் பிரித்துக் கொடுக்கும்
    """
    try:
        # 1. நிலை வாரியான எண்ணிக்கை (Summary Counts)
        cnt_q = supabase.table("mg_customer_visits").select("id, audit_status").eq("status", "VERIFIED")
        if branch_id and branch_id > 0:
            cnt_q = cnt_q.eq("branch_id", branch_id)
        if txn_date:
            cnt_q = cnt_q.eq("transaction_date", txn_date)
        all_status_rows = cnt_q.limit(5000).execute().data or []

        counts = {
            "DOCS_PENDING": sum(1 for r in all_status_rows if r.get("audit_status") == "DOCS_PENDING"),
            "AUDIT_PENDING": sum(1 for r in all_status_rows if r.get("audit_status") == "AUDIT_PENDING"),
            "QUERY_RAISED": sum(1 for r in all_status_rows if r.get("audit_status") == "QUERY_RAISED"),
            "AUDITED": sum(1 for r in all_status_rows if r.get("audit_status") == "AUDITED"),
        }

        # 2. தேடல் & நிலை வடிகட்டி
        q = supabase.table("mg_customer_visits").select("*", count="exact").eq("status", "VERIFIED")
        if branch_id and branch_id > 0:
            q = q.eq("branch_id", branch_id)
        if txn_date:
            q = q.eq("transaction_date", txn_date)
        if audit_status and audit_status != "ALL":
            q = q.eq("audit_status", audit_status)

        clean_search = search.strip()
        if clean_search:
            if clean_search.isdigit():
                q = q.eq("id", int(clean_search))
            else:
                q = q.ilike("actions_summary", f"%{clean_search}%")

        offset = max(0, (page - 1) * page_size)
        res = q.order("id", desc=True).range(offset, offset + page_size - 1).execute()
        visits = res.data or []
        total_count = res.count or len(visits)

        if not visits:
            return {"status": "success", "data": [], "total": 0, "counts": counts}

        cust_ids = list({v["customer_id"] for v in visits if v.get("customer_id")})
        c_map = {}
        if cust_ids:
            c_res = supabase.table("mg_customers").select("id, name, mobile").in_("id", cust_ids).execute().data or []
            c_map = {c["id"]: c for c in c_res}

        br_res = supabase.table("mg_branches").select("id, branch_name").execute().data or []
        b_map = {b["id"]: b.get("branch_name") for b in br_res}

        visit_ids = [v["id"] for v in visits]
        # ⚡ வேகத்திற்காக இங்கே doc_file_url (கனமான படம்) எடுக்கப்படவில்லை!
        d_res = supabase.table("mg_visit_audit_documents").select("id, visit_id, doc_status").in_("visit_id", visit_ids).execute().data or []
        doc_count_map = {}
        for d in d_res:
            doc_count_map[d["visit_id"]] = doc_count_map.get(d["visit_id"], 0) + 1

        for v in visits:
            v["customer_name"] = c_map.get(v.get("customer_id"), {}).get("name", "-")
            v["customer_mobile"] = c_map.get(v.get("customer_id"), {}).get("mobile", "-")
            v["branch_name"] = b_map.get(v.get("branch_id"), f"கிளை #{v.get('branch_id')}")
            v["doc_count"] = doc_count_map.get(v["id"], 0)

        return {"status": "success", "data": visits, "total": total_count, "counts": counts}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

# 🛡️ ஆவண அளவு வரம்பு சரிபார்ப்பு (Max 1.5 MB Server Memory Guard)
MAX_AUDIT_DOC_BYTES = 1_572_864  # 1.5 MB


def _validate_doc_memory_limit(file_str: Optional[str], label: str = "ஆவணம்"):
    if not file_str:
        return
    s = str(file_str).strip()
    if len(s) > int(MAX_AUDIT_DOC_BYTES * 1.38):
        raise HTTPException(
            status_code=413,
            detail=f"⚠️ '{label}' அளவு மிக அதிகமாக உள்ளது (அதிகபட்ச வரம்பு: 1.5 MB). படத்தைச் சுருக்கி மீண்டும் பதிவேற்றவும்!"
        )


@app.get("/api/audit/single-doc/{source}/{record_id}")
def get_single_audit_document_on_demand(source: str, record_id: int, field: str = "main"):
    """
    🔗 லிங்க் மூலம் தேவையான ஒரு ஆவணத்தை மட்டும் எடுத்து வரும் On-Demand API (RAM பாதுகாப்பு)
    source: VISIT_DOC | LOAN_PHOTO | EXPENSE_BILL | KYC_PHOTO | KYC_ID | GP_ITEM_PHOTO
    """
    src = str(source or "").strip().upper()
    try:
        file_data = None
        title = "ஆவணம்"

        if src == "VISIT_DOC":
            r = supabase.table("mg_visit_audit_documents").select("document_name, ref_no, doc_file_url").eq("id", record_id).limit(1).execute().data or []
            if r:
                file_data = r[0].get("doc_file_url")
                title = f"{r[0].get('document_name')} ({r[0].get('ref_no') or '-'})"
        elif src == "LOAN_PHOTO":
            r = supabase.table("mg_gold_loans").select("loan_no, ornament_photo, photo_url").eq("id", record_id).limit(1).execute().data or []
            if r:
                file_data = r[0].get("ornament_photo") or r[0].get("photo_url")
                title = f"நகைப் படம் — {r[0].get('loan_no')}"
        elif src == "EXPENSE_BILL":
            r = supabase.table("mg_branch_expenses").select("category, bill_photo").eq("id", record_id).limit(1).execute().data or []
            if r:
                file_data = r[0].get("bill_photo")
                title = f"செலவு பில் — {r[0].get('category')}"
        elif src == "KYC_PHOTO":
            r = supabase.table("mg_customers").select("name, customer_photo").eq("id", record_id).limit(1).execute().data or []
            if r:
                file_data = r[0].get("customer_photo")
                title = f"வாடிக்கையாளர் புகைப்படம் — {r[0].get('name')}"
        elif src == "KYC_ID":
            r = supabase.table("mg_customers").select("name, id_proof_type, id_proof_photo").eq("id", record_id).limit(1).execute().data or []
            if r:
                file_data = r[0].get("id_proof_photo")
                title = f"{r[0].get('id_proof_type') or 'ID Proof'} — {r[0].get('name')}"
        elif src == "GP_ITEM_PHOTO":
            r = supabase.table("mg_gold_purchase_items").select("item_tag_no, item_type, item_photo_url").eq("id", record_id).limit(1).execute().data or []
            if r:
                file_data = r[0].get("item_photo_url")
                title = f"GP நகைப் படம் — {r[0].get('item_tag_no')} ({r[0].get('item_type')})"

        if not file_data:
            raise HTTPException(status_code=404, detail="இந்தப் பதிவிற்கு ஆவணப் படம் இணைக்கப்படவில்லை.")

        return {"status": "success", "title": title, "file_url": file_data}
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"ஆவணம் பெறும் பிழை: {str(e)}")

@app.get("/api/audit/visit/{visit_id}/documents")
def get_single_visit_audit_documents(visit_id: int):
    """
    ⚡ வேகத்திற்காக ஆவணப் படங்களைத் தவிர்த்து லிங்க் குறிப்பை மட்டும் தரும் API
    """
    try:
        v_res = supabase.table("mg_customer_visits").select("*").eq("id", visit_id).execute()
        if not v_res.data:
            raise HTTPException(status_code=404, detail="வருகை இல்லை")
        visit = v_res.data[0]

        c_res = supabase.table("mg_customers").select("name, mobile").eq("id", visit["customer_id"]).execute()
        cust = c_res.data[0] if c_res.data else {}

        b_res = supabase.table("mg_branches").select("branch_name").eq("id", visit["branch_id"]).execute()
        br = b_res.data[0] if b_res.data else {}

        raw_docs = (
            supabase.table("mg_visit_audit_documents")
            .select("id, visit_id, branch_id, customer_id, transaction_date, activity_type, ref_no, document_name, doc_status, auditor_query, branch_reply, uploaded_by, audited_by, updated_at, doc_file_url")
            .eq("visit_id", visit_id)
            .order("id")
            .execute()
            .data or []
        )
        docs = []
        for d in raw_docs:
            has_f = bool(d.get("doc_file_url"))
            d.pop("doc_file_url", None)
            d["has_file"] = has_f
            d["doc_view_link"] = f"/api/audit/single-doc/VISIT_DOC/{d['id']}" if has_f else None
            docs.append(d)

        return {
            "status": "success",
            "visit": {
                **visit,
                "customer_name": cust.get("name", "-"),
                "customer_mobile": cust.get("mobile", "-"),
                "branch_name": br.get("branch_name", "-")
            },
            "documents": docs
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/api/audit/branch-upload-docs")
def branch_upload_audit_docs(data: dict):
    try:
        visit_id = int(data.get("visit_id"))
        updates = data.get("docs") or []
        staff_id = int(data.get("staff_id") or 1)
        now_t = datetime.now(IST).isoformat()

        # சேமிக்கும் முன்பே அனைத்து கோப்புகளின் Memory Limit சரிபார்த்தல்
        for item in updates:
            if item.get("doc_file_url"):
                _validate_doc_memory_limit(item.get("doc_file_url"), f"ஆவணம் #{item.get('id')}")

        for item in updates:
            upd = {"updated_at": now_t, "uploaded_by": staff_id}
            if item.get("doc_file_url"):
                upd["doc_file_url"] = upload_base64_to_storage(item["doc_file_url"], folder="audit_docs")
                upd["doc_status"] = "UPLOADED"
            if item.get("branch_reply") is not None:
                upd["branch_reply"] = item["branch_reply"]
                if not item.get("doc_file_url"):
                    upd["doc_status"] = "UPLOADED"
            supabase.table("mg_visit_audit_documents").update(upd).eq("id", item["id"]).execute()

        chk = supabase.table("mg_visit_audit_documents").select("doc_status").eq("visit_id", visit_id).execute()
        all_docs = chk.data or []
        if all(d.get("doc_status") in ["UPLOADED", "APPROVED"] for d in all_docs):
            supabase.table("mg_customer_visits").update({"audit_status": "AUDIT_PENDING"}).eq("id", visit_id).execute()
            return {"status": "success", "message": "✅ அனைத்து ஆவணங்களும் அகத்தணிக்கையருக்கு அனுப்பப்பட்டன!"}

        return {"status": "success", "message": "பதிவேற்றிய ஆவணங்கள் சேமிக்கப்பட்டன. மீதமுள்ள ஆவணங்களையும் இணைக்கவும்."}
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/api/audit/auditor-review")
def auditor_review_visit_docs(data: dict):
    try:
        visit_id = int(data.get("visit_id"))
        reviews = data.get("reviews") or []
        auditor_id = int(data.get("auditor_id") or 1)
        now_t = datetime.now(IST).isoformat()

        has_query = False
        for r in reviews:
            if r.get("action") == "QUERY":
                has_query = True
                supabase.table("mg_visit_audit_documents").update({
                    "doc_status": "QUERY",
                    "auditor_query": r.get("query_text") or "ஆவணம் தெளிவாக இல்லை / சரிபார்க்கவும்",
                    "audited_by": auditor_id,
                    "updated_at": now_t
                }).eq("id", r["id"]).execute()
            else:
                supabase.table("mg_visit_audit_documents").update({
                    "doc_status": "APPROVED",
                    "audited_by": auditor_id,
                    "updated_at": now_t
                }).eq("id", r["id"]).execute()

        new_status = "QUERY_RAISED" if has_query else "AUDITED"
        supabase.table("mg_customer_visits").update({"audit_status": new_status}).eq("id", visit_id).execute()
        msg = "❓ தணிக்கை கேள்வி (Query) கிளைக்கு அனுப்பப்பட்டது!" if has_query else "✅ தணிக்கை அனுமதி வழங்கப்பட்டு நடவடிக்கை முடிவு செய்யப்பட்டது!"
        return {"status": "success", "message": msg}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@app.post("/api/audit/branch-upload-docs")
def branch_upload_audit_docs(data: dict):
    try:
        visit_id = int(data.get("visit_id"))
        updates = data.get("docs") or []
        staff_id = int(data.get("staff_id") or 1)
        now_t = datetime.now(IST).isoformat()

        for item in updates:
            upd = {"updated_at": now_t, "uploaded_by": staff_id}
            if item.get("doc_file_url"):
                upd["doc_file_url"] = upload_base64_to_storage(item["doc_file_url"], folder="audit_docs")
                upd["doc_status"] = "UPLOADED"
            if item.get("branch_reply") is not None:
                upd["branch_reply"] = item["branch_reply"]
                if not item.get("doc_file_url"):
                    upd["doc_status"] = "UPLOADED"
            supabase.table("mg_visit_audit_documents").update(upd).eq("id", item["id"]).execute()

        chk = supabase.table("mg_visit_audit_documents").select("doc_status").eq("visit_id", visit_id).execute()
        all_docs = chk.data or []
        if all(d.get("doc_status") in ["UPLOADED", "APPROVED"] for d in all_docs):
            supabase.table("mg_customer_visits").update({"audit_status": "AUDIT_PENDING"}).eq("id", visit_id).execute()
            return {"status": "success", "message": "✅ அனைத்து ஆவணங்களும் அகத்தணிக்கையருக்கு அனுப்பப்பட்டன!"}

        return {"status": "success", "message": "பதிவேற்றிய ஆவணங்கள் சேமிக்கப்பட்டன. மீதமுள்ள ஆவணங்களையும் இணைக்கவும்."}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@app.post("/api/audit/auditor-review")
def auditor_review_visit_docs(data: dict):
    try:
        visit_id = int(data.get("visit_id"))
        reviews = data.get("reviews") or []
        auditor_id = int(data.get("auditor_id") or 1)
        now_t = datetime.now(IST).isoformat()

        has_query = False
        for r in reviews:
            if r.get("action") == "QUERY":
                has_query = True
                supabase.table("mg_visit_audit_documents").update({
                    "doc_status": "QUERY",
                    "auditor_query": r.get("query_text") or "ஆவணம் தெளிவாக இல்லை / சரிபார்க்கவும்",
                    "audited_by": auditor_id,
                    "updated_at": now_t
                }).eq("id", r["id"]).execute()
            else:
                supabase.table("mg_visit_audit_documents").update({
                    "doc_status": "APPROVED",
                    "audited_by": auditor_id,
                    "updated_at": now_t
                }).eq("id", r["id"]).execute()

        new_status = "QUERY_RAISED" if has_query else "AUDITED"
        supabase.table("mg_customer_visits").update({"audit_status": new_status}).eq("id", visit_id).execute()
        msg = "❓ தணிக்கை கேள்வி (Query) கிளைக்கு அனுப்பப்பட்டது!" if has_query else "✅ தணிக்கை அனுமதி வழங்கப்பட்டு நடவடிக்கை முடிவு செய்யப்பட்டது!"
        return {"status": "success", "message": msg}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))
# ==============================================================================
# 🔎 தலைமையகத்தின் 360° முழு பரிவர்த்தனை வரலாற்றுத் தேடல் API (HQ 360° Master Audit Search)
# ==============================================================================
@app.get("/api/hq/master-audit-search")
def hq_master_audit_search(query: str = Query(..., min_length=1)):
    """
    கடன் எண் (AVL/0050), GP/GS/GSS/RD/SI எண், வருகை எண் (#VIS-186) அல்லது மொபைல் எண் மூலம்
    ஆரம்பம் முதல் இன்று வரையிலான 360° முழு வரலாற்றையும் திரட்டிக் கொடுக்கும் API.
    """
    try:
        q = query.strip()
        q_upper = q.upper()

        # 1. பணியாளர்கள் & கிளைகள் பெயர் அகராதி (Staff & Branch Map)
        staff_res = supabase.table("mg_staff_users").select("id, full_name, role_key").execute().data or []
        s_map = {s["id"]: f"{s['full_name']} ({s.get('role_key', '')})" for s in staff_res}

        br_res = supabase.table("mg_branches").select("id, branch_name, branch_code").execute().data or []
        b_map = {b["id"]: b.get("branch_name", "-") for b in br_res}

        customer = None
        customer_id = None
        visit = None
        matched_loan = None
        matched_packet = None
        extra_record = None
        record_category = "GENERAL"

        # A. நகைக்கடன் எண் (Loan No) மூலம் தேடுதல்
        loan_chk = supabase.table("mg_gold_loans").select("*, mg_gold_loan_items(*)").ilike("loan_no", f"%{q_upper}%").limit(1).execute().data or []
        if loan_chk:
            matched_loan = loan_chk[0]
            record_category = "GOLD_LOAN"
            customer_id = matched_loan.get("customer_id")
            if matched_loan.get("visit_id"):
                v_r = supabase.table("mg_customer_visits").select("*").eq("id", matched_loan["visit_id"]).execute().data
                if v_r:
                    visit = v_r[0]
        else:
            # B. நகை வாங்குதல் (GP), விற்பனை (GS), GSS, RD, SI எண் மூலம் தேடுதல்
            for tbl, col, cat in [
                ("mg_gold_purchases", "gp_no", "GOLD_PURCHASE"),
                ("mg_gold_sales", "gs_no", "GOLD_SALE"),
                ("mg_customer_savings_accounts", "gss_no", "GSS"),
                ("mg_rd_accounts", "rd_no", "RD"),
                ("mg_si_accounts", "si_no", "SI"),
            ]:
                try:
                    r_chk = supabase.table(tbl).select("*").ilike(col, f"%{q_upper}%").limit(1).execute().data or []
                    if r_chk:
                        extra_record = r_chk[0]
                        record_category = cat
                        customer_id = extra_record.get("customer_id")
                        if extra_record.get("visit_id"):
                            v_r = supabase.table("mg_customer_visits").select("*").eq("id", extra_record["visit_id"]).execute().data
                            if v_r:
                                visit = v_r[0]
                        break
                except Exception:
                    continue

        # C. வருகை எண் (Visit ID) அல்லது மொபைல் எண் மூலம் தேடுதல்
        if not matched_loan and not extra_record:
            clean_num = q_upper.replace("#VIS-", "").replace("VIS-", "").strip()
            if clean_num.isdigit() and len(clean_num) < 10:
                v_r = supabase.table("mg_customer_visits").select("*").eq("id", int(clean_num)).execute().data
                if v_r:
                    visit = v_r[0]
                    customer_id = visit.get("customer_id")
            if not visit:
                c_r = supabase.table("mg_customers").select("*").or_(f"mobile.ilike.%{q}%,name.ilike.%{q}%").limit(1).execute().data
                if c_r:
                    customer = c_r[0]
                    customer_id = customer["id"]
                    v_last = supabase.table("mg_customer_visits").select("*").eq("customer_id", customer_id).order("id", desc=True).limit(1).execute().data
                    if v_last:
                        visit = v_last[0]

        if not matched_loan and not extra_record and not visit and not customer:
            raise HTTPException(status_code=404, detail=f"'{query}' என்ற எண்ணில் எந்தப் பதிவும் கிடைக்கவில்லை.")

        # வாடிக்கையாளர் முழு KYC விவரம்
        if not customer and customer_id:
            c_res = supabase.table("mg_customers").select("*").eq("id", customer_id).execute().data
            customer = c_res[0] if c_res else {}

        # வருகை கிடைக்கவில்லை எனில் வாடிக்கையாளரின் சமீபத்திய வருகை எடுத்தல்
        if not visit and customer_id:
            v_q = supabase.table("mg_customer_visits").select("*").eq("customer_id", customer_id).ilike("actions_summary", f"%{q_upper}%").limit(1).execute().data
            if v_q:
                visit = v_q[0]

        # 2. கடன் தொடர்பான பாக்கெட் வரலாறு, வட்டி வரவுகள் & தள்ளுபடி விவரங்கள்
        packet_movements = []
        repayments = []
        rebates = []
        if matched_loan:
            lno = matched_loan["loan_no"]
            pkt_r = supabase.table("mg_gold_packets").select("*").eq("loan_no", lno).execute().data
            if pkt_r:
                matched_packet = pkt_r[0]
                mov_r = supabase.table("mg_gold_packet_movements").select("*").eq("packet_id", matched_packet["id"]).order("id").execute().data or []
                for m in mov_r:
                    m["performed_by_name"] = s_map.get(m.get("performed_by"), "-")
                packet_movements = mov_r

            repayments = supabase.table("mg_loan_repayments").select("*").eq("loan_id", matched_loan["id"]).order("id").execute().data or []
            reb_r = supabase.table("mg_rebate_approvals").select("*").eq("loan_id", matched_loan["id"]).execute().data or []
            for rb in reb_r:
                rb["requested_by_name"] = s_map.get(rb.get("requested_by"), "-")
                rb["approved_by_name"] = s_map.get(rb.get("approved_by"), "-")
            rebates = reb_r

        # 3. தீர்வு (Settlement), OTP & வங்கிப் பரிமாற்ற விவரங்கள்
        settlement = {}
        denominations = {}
        otp_info = {}
        bank_transfers = []
        audit_docs = []
        incentive_entries = []

        if visit:
            vid = visit["id"]
            visit["branch_name"] = b_map.get(visit.get("branch_id"), f"கிளை #{visit.get('branch_id')}")

            if customer and customer.get("id"):
                s_res = supabase.table("mg_transaction_settlements").select("*, mg_cash_denominations(*)").eq("customer_id", customer.get("id")).eq("transaction_date", visit.get("transaction_date")).order("id", desc=True).limit(1).execute().data
                if s_res:
                    settlement = s_res[0]
                    if settlement.get("mg_cash_denominations"):
                        denominations = settlement["mg_cash_denominations"][0]
                    bt_r = supabase.table("mg_bank_transfers").select("*").eq("settlement_id", settlement["id"]).execute().data or []
                    for bt in bt_r:
                        bt["approved_by_name"] = s_map.get(bt.get("approved_by"), "-")
                    bank_transfers = bt_r

                o_res = supabase.table("mg_transaction_otps").select("*").eq("customer_id", customer.get("id")).order("id", desc=True).limit(1).execute().data
                if o_res:
                    otp_info = o_res[0]

            d_res = supabase.table("mg_visit_audit_documents").select("*").eq("visit_id", vid).order("id").execute().data or []
            for d in d_res:
                d["uploaded_by_name"] = s_map.get(d.get("uploaded_by"), "-")
                d["audited_by_name"] = s_map.get(d.get("audited_by"), "-")
            audit_docs = d_res

        # இன்சென்டிவ் லெட்ஜரில் உள்ள வணிக ஆதார விவரம்
        ref_search = matched_loan["loan_no"] if matched_loan else (q_upper)
        inc_r = supabase.table("mg_staff_incentive_ledger").select("*").ilike("ref_no", f"%{ref_search}%").execute().data or []
        for ir in inc_r:
            ir["staff_name"] = s_map.get(ir.get("staff_id"), "-")
        incentive_entries = inc_r

        return {
            "status": "success",
            "category": record_category,
            "customer": customer,
            "visit": visit,
            "loan": matched_loan,
            "extra_record": extra_record,
            "packet": matched_packet,
            "packet_movements": packet_movements,
            "repayments": repayments,
            "rebates": rebates,
            "settlement": settlement,
            "denominations": denominations,
            "otp_info": otp_info,
            "bank_transfers": bank_transfers,
            "audit_docs": audit_docs,
            "incentive_entries": incentive_entries
        }
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"360° தேடல் பிழை: {str(e)}")

# ==============================================================================
# ⚡ பாக்கெட் ஒப்படைப்பு OTP விலக்கு (Packet Handover OTP Exemption APIs)
# ==============================================================================
@app.post("/api/packets/request-handover-otp-exempt")
def request_packet_handover_otp_exempt(data: dict):
    try:
        lno = str(data.get("loan_no") or "").strip()
        reason = str(data.get("reason") or "").strip()
        if not lno or not reason:
            raise HTTPException(status_code=400, detail="கடன் எண் மற்றும் காரணத்தை உள்ளிடவும்.")

        pkt_res = supabase.table("mg_gold_packets").select("*").eq("loan_no", lno).execute()
        if not pkt_res.data:
            raise HTTPException(status_code=404, detail="பாக்கெட் கிடைக்கவில்லை.")
        pkt = pkt_res.data[0]

        if not pkt.get("is_loan_closed"):
            raise HTTPException(status_code=400, detail="❌ முதலில் கவுண்ட்டரில் நகைக்கடனை முழுமையாக முடிக்கவும்!")

        supabase.table("mg_gold_packets").update({
            "handover_otp_exempt_status": "REQUESTED",
            "handover_otp_exempt_reason": reason,
            "updated_at": datetime.now(IST).isoformat()
        }).eq("id", pkt["id"]).execute()

        return {"status": "success", "message": "பாக்கெட் ஒப்படைப்பு OTP விலக்குக் கோரிக்கை தலைமையகத்திற்கு அனுப்பப்பட்டது!"}
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/api/hq/pending-packet-otp-exemptions")
def get_pending_packet_otp_exemptions():
    try:
        c_map = get_cached_customer_map()
        br_res = supabase.table("mg_branches").select("id, branch_name").execute()
        b_map = {b["id"]: b.get("branch_name") for b in (br_res.data or [])}

        res = supabase.table("mg_gold_packets").select("*").eq("handover_otp_exempt_status", "REQUESTED").order("updated_at", desc=True).execute()
        list_data = res.data or []
        for p in list_data:
            c = c_map.get(p.get("customer_id"), {})
            p["customer_name"] = c.get("name", "-")
            p["customer_mobile"] = c.get("mobile", "-")
            p["branch_name"] = b_map.get(p.get("branch_id"), f"கிளை #{p.get('branch_id')}")
        return {"status": "success", "data": list_data}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@app.post("/api/hq/approve-packet-otp-exemption")
def approve_packet_handover_otp_exemption(data: dict):
    try:
        lno = str(data.get("loan_no") or "").strip()
        action = str(data.get("action") or "APPROVE")
        new_st = "APPROVED" if action == "APPROVE" else "REJECTED"

        supabase.table("mg_gold_packets").update({
            "handover_otp_exempt_status": new_st,
            "updated_at": datetime.now(IST).isoformat()
        }).eq("loan_no", lno).execute()

        msg = f"✅ பாக்கெட் ({lno}) ஒப்படைப்பு OTP விலக்கு அனுமதிக்கப்பட்டது!" if new_st == "APPROVED" else "❌ OTP விலக்கு நிராகரிக்கப்பட்டது."
        return {"status": "success", "message": msg}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

# ==============================================================================
# 🔔 கவுண்டர் முகப்பு: தலைமையக ஒப்புதல் நிலுவை & நிராகரிக்கப்பட்டவை (Counter Status Bar)
# ==============================================================================
@app.get("/api/counter/hq-approval-status")
def get_counter_hq_approval_status(branch_id: int = 1, date_str: Optional[str] = None):
    try:
        target_date = (date_str or datetime.now(IST).strftime("%Y-%m-%d")).strip()[:10]
        pending = []
        rejected = []

        c_map = get_cached_customer_map()

        def row_matches_date(row):
            for k in ["transaction_date", "created_at"]:
                val = str(row.get(k) or "").strip()
                if val.startswith(target_date):
                    return True
            return False

        # 1. பென்டிங் & நிராகரிக்கப்பட்ட வருகைகள் (அத்தியாவசிய விவரங்கள் மட்டும்)
        try:
            v_res = (
                supabase.table("mg_customer_visits")
                .select("id, customer_id, status, actions_summary, transaction_date, created_at")
                .eq("branch_id", branch_id)
                .in_("status", ["PENDING_HQ", "PENDING", "PENDING_APPROVAL", "REJECTED"])
                .execute()
                .data or []
            )
            for v in v_res:
                st = str(v.get("status") or "").strip().upper()
                if st == "REJECTED" and not row_matches_date(v):
                    continue
                c_name = c_map.get(v.get("customer_id"), {}).get("name") or f"வாடிக்கையாளர் #{v.get('customer_id')}"
                summary = (v.get("actions_summary") or "வாடிக்கையாளர் வருகை").strip()
                item_obj = {
                    "type": "VISIT",
                    "title": f"வருகை #{v.get('id')} ({c_name})",
                    "detail": summary
                }
                if st == "REJECTED":
                    rejected.append(item_obj)
                else:
                    pending.append(item_obj)
        except Exception as e:
            print("Counter pending visits error:", e)

        # 2. பென்டிங் & நிராகரிக்கப்பட்ட செலவுகள் (பில் படம் தவிர்த்து)
        try:
            e_res = (
                supabase.table("mg_branch_expenses")
                .select("id, category, amount, status, transaction_date, created_at")
                .eq("branch_id", branch_id)
                .eq("transaction_date", target_date)
                .in_("status", ["PENDING", "PENDING_HQ", "PENDING_APPROVAL", "REJECTED"])
                .execute()
                .data or []
            )
            for ex in e_res:
                st = str(ex.get("status") or "").strip().upper()
                amt = float(ex.get("amount") or 0)
                cat = ex.get("category") or "இதர செலவு"
                item_obj = {
                    "type": "EXPENSE",
                    "title": f"செலவு — {cat}",
                    "detail": f"₹{amt:,.0f}"
                }
                if st == "REJECTED":
                    rejected.append(item_obj)
                else:
                    pending.append(item_obj)
        except Exception as e:
            print("Counter pending expenses error:", e)

        # 3. பென்டிங் & நிராகரிக்கப்பட்ட பணப் பரிமாற்றங்கள் (ஆவணப் படம் தவிர்த்து)
        try:
            t_res = (
                supabase.table("mg_treasury_transfers")
                .select("id, transfer_type, amount, carrier_person, notes, status, transaction_date, created_at")
                .eq("branch_id", branch_id)
                .eq("transaction_date", target_date)
                .in_("status", ["PENDING", "PENDING_HQ", "PENDING_APPROVAL", "REJECTED"])
                .execute()
                .data or []
            )
            for tr in t_res:
                st = str(tr.get("status") or "").strip().upper()
                amt = float(tr.get("amount") or 0)
                t_type = tr.get("transfer_type") or "பணப் பரிமாற்றம்"
                staff = tr.get("carrier_person") or tr.get("notes") or "-"
                item_obj = {
                    "type": "TREASURY",
                    "title": t_type,
                    "detail": f"{staff} (₹{amt:,.0f})"
                }
                if st == "REJECTED":
                    rejected.append(item_obj)
                else:
                    pending.append(item_obj)
        except Exception as e:
            print("Counter pending treasury error:", e)

        # 4. பென்டிங் & நிராகரிக்கப்பட்ட இதர வரவுகள் (Other Incomes)
        try:
            i_res = (
                supabase.table("mg_other_incomes")
                .select("id, income_head, amount, remarks, status, txn_date, created_at")
                .eq("branch_id", branch_id)
                .eq("txn_date", target_date)
                .in_("status", ["PENDING", "REJECTED"])
                .execute()
                .data or []
            )
            for inc in i_res:
                st = str(inc.get("status") or "").strip().upper()
                amt = float(inc.get("amount") or 0)
                head = inc.get("income_head") or "இதர வரவு"
                item_obj = {
                    "type": "OTHER_INCOME",
                    "title": f"வரவு — {head}",
                    "detail": f"₹{amt:,.0f}"
                }
                if st == "REJECTED":
                    rejected.append(item_obj)
                else:
                    pending.append(item_obj)
        except Exception as e:
            print("Counter pending other incomes error:", e)

        return {"status": "success", "pending": pending, "rejected": rejected}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

# ==============================================================================
# 🪙 கூடுதல் கடன் தொகை ஒப்புதல் (LTV Deviation Approval) APIs
# ==============================================================================
class LoanDeviationRequestPayload(BaseModel):
    customer_id: int
    branch_id: int = 1
    visit_id: Optional[int] = None
    loan_no: Optional[str] = None
    scheme_name: Optional[str] = None
    total_gross_weight: float = 0.0
    total_net_weight: float = 0.0
    gold_market_value: float = 0.0
    eligible_loan_amount: float = 0.0
    requested_loan_amount: float = 0.0
    extra_per_gram: float = 0.0
    ornaments: Optional[List[Dict[str, Any]]] = []
    ornament_photo: Optional[str] = None
    reason: str
    requested_by: Optional[int] = 1


class LoanDeviationDecisionPayload(BaseModel):
    deviation_id: int
    action: str  # "APPROVE" or "REJECT"
    approved_loan_amount: Optional[float] = None
    admin_id: int = 1
    hq_notes: Optional[str] = None


@app.post("/api/loan/request-deviation")
def request_loan_deviation(payload: LoanDeviationRequestPayload):
    try:
        req_amt = float(payload.requested_loan_amount or 0)
        elig_amt = float(payload.eligible_loan_amount or 0)
        if req_amt <= 0:
            raise HTTPException(status_code=400, detail="சரியான கடன் தொகையை உள்ளிடவும்.")
        if not payload.reason or not payload.reason.strip():
            raise HTTPException(status_code=400, detail="கூடுதல் கடன் கோருவதற்கான காரணத்தை உள்ளிடவும்.")

        # 🛡️ 1. ஏற்கனவே இதே வாடிக்கையாளருக்கு PENDING நிலையில் கோரிக்கை இருந்தால் மீண்டும் உருவாக்காமல் தடுத்தல்
        dup_q = (
            supabase.table("mg_loan_deviation_approvals")
            .select("*")
            .eq("customer_id", payload.customer_id)
            .eq("branch_id", payload.branch_id or 1)
            .eq("status", "PENDING")
            .order("id", desc=True)
            .limit(1)
        )
        existing_pending = dup_q.execute().data or []
        if existing_pending:
            return {
                "status": "success",
                "message": "⏳ இந்த வாடிக்கையாளருக்கு ஏற்கனவே கூடுதல் கடன் ஒப்புதல் கோரிக்கை நிலுவையில் உள்ளது!",
                "data": existing_pending[0],
            }

        net_wt = float(payload.total_net_weight or 0)
        extra_diff = max(0.0, req_amt - elig_amt)
        calc_extra_per_g = float(payload.extra_per_gram or 0)
        if calc_extra_per_g <= 0 and net_wt > 0 and extra_diff > 0:
            calc_extra_per_g = round(extra_diff / net_wt, 2)

        now_ist = datetime.now(IST).isoformat()
        rec = {
            "customer_id": payload.customer_id,
            "branch_id": payload.branch_id or 1,
            "visit_id": payload.visit_id,
            "loan_no": (payload.loan_no or "").strip(),
            "scheme_name": (payload.scheme_name or "").strip(),
            "total_gross_weight": round(float(payload.total_gross_weight or 0), 3),
            "total_net_weight": round(net_wt, 3),
            "gold_market_value": round(float(payload.gold_market_value or 0), 2),
            "eligible_loan_amount": round(elig_amt, 2),
            "requested_loan_amount": round(req_amt, 2),
            "extra_per_gram": calc_extra_per_g,
            "approved_loan_amount": 0.0,
            "ornaments_json": payload.ornaments or [],
            "ornament_photo": payload.ornament_photo,
            "reason": payload.reason.strip(),
            "status": "PENDING",
            "requested_by": payload.requested_by or 1,
            "created_at": now_ist,
        }

        last_err = None
        dev_row = {}
        for attempt in range(3):
            try:
                res = supabase.table("mg_loan_deviation_approvals").insert(rec).execute()
                dev_row = res.data[0] if res.data else {}
                last_err = None
                break
            except Exception as db_err:
                last_err = db_err
                if "11" in str(db_err) or "temporarily unavailable" in str(db_err).lower():
                    time.sleep(0.4 * (attempt + 1))
                    continue
                raise

        if last_err is not None:
            raise HTTPException(
                status_code=503,
                detail="சர்வர் தற்காலிகமாக பிஸியாக உள்ளது; சில வினாடிகள் கழித்து மீண்டும் முயற்சிக்கவும்."
            )

        return {
            "status": "success",
            "message": "கூடுதல் கடன் ஒப்புதல் கோரிக்கை தலைமையகத்திற்கு அனுப்பப்பட்டது!",
            "data": dev_row,
        }
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"கூடுதல் கடன் கோரிக்கை பிழை: {str(e)}")

@app.get("/api/hq/pending-loan-deviations")
def get_pending_loan_deviations():
    try:
        c_map = get_cached_customer_map()

        br_res = supabase.table("mg_branches").select("id, branch_name, branch_code").execute().data or []
        b_map = {b["id"]: b for b in br_res}

        st_res = supabase.table("mg_staff_users").select("id, full_name").execute().data or []
        s_map = {s["id"]: s.get("full_name", "-") for s in st_res}

        rows = (
            supabase.table("mg_loan_deviation_approvals")
            .select("*")
            .eq("status", "PENDING")
            .order("id", desc=True)
            .execute()
            .data
            or []
        )

        for r in rows:
            c = c_map.get(r.get("customer_id"), {})
            b = b_map.get(r.get("branch_id"), {})
            r["customer_name"] = c.get("name", f"வாடிக்கையாளர் #{r.get('customer_id')}")
            r["customer_mobile"] = c.get("mobile", "-")
            r["customer_proof_no"] = c.get("id_proof_no", "-")
            r["branch_name"] = b.get("branch_name", f"கிளை #{r.get('branch_id')}")
            r["requested_by_name"] = s_map.get(r.get("requested_by"), "-")

        return {"status": "success", "data": rows}
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"கூடுதல் கடன் பட்டியல் பிழை: {str(e)}")


@app.get("/api/loan/deviation-status/{deviation_id}")
def get_loan_deviation_status(deviation_id: int):
    try:
        res = supabase.table("mg_loan_deviation_approvals").select("*").eq("id", deviation_id).execute()
        if not res.data:
            raise HTTPException(status_code=404, detail="கோரிக்கை விபரம் கிடைக்கவில்லை.")
        return {"status": "success", "data": res.data[0]}
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/api/hq/approve-loan-deviation")
def approve_loan_deviation(payload: LoanDeviationDecisionPayload):
    try:
        res = supabase.table("mg_loan_deviation_approvals").select("*").eq("id", payload.deviation_id).execute()
        if not res.data:
            raise HTTPException(status_code=404, detail="கூடுதல் கடன் கோரிக்கை கிடைக்கவில்லை.")
        dev_row = res.data[0]
        now_ist = datetime.now(IST).isoformat()

        if payload.action != "APPROVE":
            supabase.table("mg_loan_deviation_approvals").update({
                "status": "REJECTED",
                "approved_loan_amount": 0.0,
                "approved_by": payload.admin_id,
                "hq_notes": payload.hq_notes or "தலைமையகத்தால் நிராகரிக்கப்பட்டது",
                "approved_at": now_ist,
            }).eq("id", payload.deviation_id).execute()
            return {"status": "success", "message": "கூடுதல் கடன் கோரிக்கை நிராகரிக்கப்பட்டது."}

        edited_amt = float(payload.approved_loan_amount if payload.approved_loan_amount is not None else dev_row.get("requested_loan_amount") or 0)
        if edited_amt <= 0:
            raise HTTPException(status_code=400, detail="அனுமதிக்கும் கடன் தொகை ₹0-க்கு மேல் இருக்க வேண்டும்.")

        supabase.table("mg_loan_deviation_approvals").update({
            "status": "APPROVED",
            "approved_loan_amount": round(edited_amt, 2),
            "approved_by": payload.admin_id,
            "hq_notes": payload.hq_notes or "தலைமையகத்தால் தொகை சரிபார்க்கப்பட்டு அனுமதிக்கப்பட்டது",
            "approved_at": now_ist,
        }).eq("id", payload.deviation_id).execute()

        return {
            "status": "success",
            "message": f"✅ ₹{edited_amt:,.2f} கடன் தொகைக்குத் தலைமையக ஒப்புதல் வழங்கப்பட்டது!",
            "approved_loan_amount": round(edited_amt, 2),
        }
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"கூடுதல் கடன் ஒப்புதல் பிழை: {str(e)}")

# ==============================================================================
# 🏦 ஒருங்கிணைந்த வங்கிப் பேரேடு & பாஸ்புக் மேலாண்மை (Unified Company Bank Ledger)
# ==============================================================================
def record_company_bank_ledger(
    company_bank_id: int,
    category: str,
    credit_amount: float = 0.0,
    debit_amount: float = 0.0,
    reference_no: str = "-",
    party_name: str = "-",
    description: str = "",
    branch_id: Optional[int] = None,
    txn_date: Optional[str] = None,
    created_by: Optional[int] = 1,
    update_bank_balance: bool = True
):
    try:
        if not company_bank_id:
            return
        bk_res = supabase.table("mg_company_banks").select("*").eq("id", int(company_bank_id)).execute()
        if not bk_res.data:
            return
        bk_row = bk_res.data[0]
        old_bal = float(bk_row.get("current_balance") or 0.0)
        c_amt = round(float(credit_amount or 0.0), 2)
        d_amt = round(float(debit_amount or 0.0), 2)
        new_bal = round(old_bal + c_amt - d_amt, 2)

        if update_bank_balance:
            supabase.table("mg_company_banks").update({"current_balance": new_bal}).eq("id", int(company_bank_id)).execute()

        eff_date = (txn_date or datetime.now(IST).strftime("%Y-%m-%d"))[:10]
        supabase.table("mg_company_bank_ledger").insert({
            "company_bank_id": int(company_bank_id),
            "branch_id": branch_id,
            "txn_date": eff_date,
            "category": category,
            "reference_no": str(reference_no or "-").strip(),
            "party_name": str(party_name or "-").strip(),
            "description": str(description or "").strip(),
            "credit_amount": c_amt,
            "debit_amount": d_amt,
            "balance_after": new_bal,
            "is_reconciled": False,
            "created_by": created_by,
            "created_at": datetime.now(IST).isoformat()
        }).execute()
    except Exception as e:
        print("Company bank ledger log note:", e)


@app.get("/api/hq/bank-ledger")
def get_company_bank_ledger(
    company_bank_id: int = 0,
    from_date: str = "",
    to_date: str = "",
    search: str = ""
):
    try:
        banks = supabase.table("mg_company_banks").select("*").eq("is_active", True).order("id").execute().data or []
        b_map = {b["id"]: f"{b['bank_name']} ({b['account_no']})" for b in banks}

        br_res = supabase.table("mg_branches").select("id, branch_name").execute().data or []
        br_map = {br["id"]: br["branch_name"] for br in br_res}

        q = supabase.table("mg_company_bank_ledger").select("*").order("txn_date", desc=True).order("id", desc=True)
        if company_bank_id and int(company_bank_id) > 0:
            q = q.eq("company_bank_id", int(company_bank_id))
        if from_date:
            q = q.gte("txn_date", from_date)
        if to_date:
            q = q.lte("txn_date", to_date)

        rows = q.limit(1000).execute().data or []
        clean_q = search.strip().lower()
        filtered = []
        for r in rows:
            r["bank_label"] = b_map.get(r.get("company_bank_id"), "-")
            r["branch_name"] = br_map.get(r.get("branch_id"), "Head Office")
            if clean_q:
                hay = f"{r.get('reference_no','')} {r.get('party_name','')} {r.get('description','')} {r.get('category','')}".lower()
                if clean_q not in hay:
                    continue
            filtered.append(r)

        tot_credit = round(sum(float(x.get("credit_amount") or 0) for x in filtered), 2)
        tot_debit = round(sum(float(x.get("debit_amount") or 0) for x in filtered), 2)

        return {
            "status": "success",
            "banks": banks,
            "entries": filtered,
            "total_credit": tot_credit,
            "total_debit": tot_debit
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"வங்கிப் பேரேடு அறிக்கை பிழை: {str(e)}")


@app.post("/api/hq/bank-ledger/manual-entry")
def add_manual_bank_ledger_entry(data: dict):
    try:
        bank_id = int(data.get("company_bank_id") or 0)
        entry_type = str(data.get("entry_type") or "CREDIT").upper()
        amt = float(data.get("amount") or 0)
        if not bank_id or amt <= 0:
            raise HTTPException(status_code=400, detail="வங்கி மற்றும் சரியான தொகையை உள்ளிடவும்.")

        c_amt = amt if entry_type == "CREDIT" else 0.0
        d_amt = amt if entry_type == "DEBIT" else 0.0
        cat = "OPENING_BALANCE" if data.get("is_opening") else ("DIRECT_CREDIT" if entry_type == "CREDIT" else "DIRECT_DEBIT")

        record_company_bank_ledger(
            company_bank_id=bank_id,
            category=cat,
            credit_amount=c_amt,
            debit_amount=d_amt,
            reference_no=data.get("reference_no") or "-",
            party_name=data.get("party_name") or "Head Office",
            description=data.get("description") or "நேரடி வங்கிப் பதிவு",
            branch_id=data.get("branch_id") or 1,
            txn_date=data.get("txn_date"),
            created_by=data.get("admin_id") or 1,
            update_bank_balance=True
        )
        return {"status": "success", "message": "வங்கிப் பேரேட்டில் பதிவு சேர்க்கப்பட்டது!"}
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/api/hq/bank-ledger/{entry_id}/toggle-reconcile")
def toggle_bank_ledger_reconcile(entry_id: int):
    try:
        chk = supabase.table("mg_company_bank_ledger").select("is_reconciled").eq("id", entry_id).execute()
        if not chk.data:
            raise HTTPException(status_code=404, detail="பதிவு கிடைக்கவில்லை.")
        new_val = not bool(chk.data[0].get("is_reconciled"))
        supabase.table("mg_company_bank_ledger").update({
            "is_reconciled": new_val,
            "reconciled_at": datetime.now(IST).isoformat() if new_val else None
        }).eq("id", entry_id).execute()
        return {"status": "success", "is_reconciled": new_val}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

# ==============================================================================
# 🔐 வங்கி வாரியான லாக்கர் மேலாண்மை API-கள் (Admin Bank Lockers - Cached)
# ==============================================================================
@app.get("/api/admin/bank-lockers")
def get_admin_bank_lockers(company_bank_id: int = 0, include_inactive: bool = False):
    try:
        cache_k = f"bank_lockers_{int(company_bank_id or 0)}_{int(bool(include_inactive))}"
        cached = _get_master_cache(cache_k)
        if cached is not None:
            return cached

        bk_res = supabase.table("mg_company_banks").select("id, bank_name, account_no, branch_name").execute().data or []
        b_map = {b["id"]: f"{b['bank_name']} - {b['account_no']} ({b.get('branch_name','')})" for b in bk_res}

        q = supabase.table("mg_bank_lockers").select("*").order("id", desc=True)
        if not include_inactive:
            q = q.eq("is_active", True)
        if company_bank_id and int(company_bank_id) > 0:
            q = q.eq("company_bank_id", int(company_bank_id))
        rows = q.execute().data or []
        for r in rows:
            r["bank_label"] = b_map.get(r.get("company_bank_id"), "-")
        return _set_master_cache(cache_k, {"status": "success", "data": rows})
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


def _clear_bank_locker_cache():
    for k in list(_MASTER_RAM_CACHE.keys()):
        if k.startswith("bank_lockers_"):
            _MASTER_RAM_CACHE.pop(k, None)

_CUSTOMER_DIR_CACHE = {"ts": 0.0, "map": {}}


def get_cached_customer_map() -> dict:
    now_t = time.time()
    if _CUSTOMER_DIR_CACHE["map"] and (now_t - _CUSTOMER_DIR_CACHE["ts"]) < 60.0:
        return _CUSTOMER_DIR_CACHE["map"]
    rows = _fetch_all_rows_paginated("mg_customers", "id, name, mobile")
    c_map = {c["id"]: {"id": c["id"], "name": c.get("name") or "-", "mobile": c.get("mobile") or "-"} for c in rows}
    _CUSTOMER_DIR_CACHE["ts"] = now_t
    _CUSTOMER_DIR_CACHE["map"] = c_map
    return c_map


def clear_cached_customer_map():
    _CUSTOMER_DIR_CACHE["ts"] = 0.0
    _CUSTOMER_DIR_CACHE["map"] = {}


@app.post("/api/admin/bank-locker/create")
def create_admin_bank_locker(data: dict):
    try:
        bank_id = int(data.get("company_bank_id") or 0)
        locker_name = str(data.get("locker_name") or "").strip()
        locker_no = str(data.get("locker_no") or "").strip()
        if not bank_id or not locker_name:
            raise HTTPException(status_code=400, detail="நிறுவன வங்கி மற்றும் லாக்கர் பெயரை உள்ளிடவும்.")

        res = supabase.table("mg_bank_lockers").insert({
            "company_bank_id": bank_id,
            "locker_name": locker_name,
            "locker_no": locker_no or None,
            "is_active": True
        }).execute()
        _clear_bank_locker_cache()
        return {"status": "success", "message": f"'{locker_name}' லாக்கர் வெற்றிகரமாகச் சேர்க்கப்பட்டது!", "data": res.data}
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.put("/api/admin/bank-locker/{locker_id}")
def update_admin_bank_locker(locker_id: int, data: dict):
    try:
        bank_id = int(data.get("company_bank_id") or 0)
        locker_name = str(data.get("locker_name") or "").strip()
        locker_no = str(data.get("locker_no") or "").strip()
        if not bank_id or not locker_name:
            raise HTTPException(status_code=400, detail="நிறுவன வங்கி மற்றும் லாக்கர் பெயரை உள்ளிடவும்.")

        supabase.table("mg_bank_lockers").update({
            "company_bank_id": bank_id,
            "locker_name": locker_name,
            "locker_no": locker_no or None
        }).eq("id", locker_id).execute()
        _clear_bank_locker_cache()
        return {"status": "success", "message": f"'{locker_name}' லாக்கர் விபரங்கள் புதுப்பிக்கப்பட்டன!"}
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.patch("/api/admin/bank-locker/{locker_id}/toggle-active")
def toggle_admin_bank_locker_active(locker_id: int):
    try:
        curr = supabase.table("mg_bank_lockers").select("locker_name, is_active").eq("id", locker_id).execute()
        if not curr.data:
            raise HTTPException(status_code=404, detail="லாக்கர் விபரம் கிடைக்கவில்லை.")
        new_status = False if curr.data[0].get("is_active") is not False else True
        supabase.table("mg_bank_lockers").update({"is_active": new_status}).eq("id", locker_id).execute()
        _clear_bank_locker_cache()
        st_txt = "Active (செயலில்)" if new_status else "Deactive (நிறுத்தப்பட்டது)"
        return {"status": "success", "message": f"'{curr.data[0]['locker_name']}' நிலை '{st_txt}' என மாற்றப்பட்டது!", "is_active": new_status}
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.delete("/api/admin/bank-locker/{locker_id}")
def delete_admin_bank_locker(locker_id: int):
    try:
        supabase.table("mg_bank_lockers").delete().eq("id", locker_id).execute()
        _clear_bank_locker_cache()
        return {"status": "success", "message": "வங்கி லாக்கர் நிரந்தரமாக நீக்கப்பட்டது."}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@app.post("/api/audit/master-check-and-sync")
def master_audit_check_and_sync(payload: dict | None = None):
    """
    mg_customer_visits மற்றும் அனைத்து முக்கிய அட்டவணைகளையும் ஒப்பிட்டு
    விடுபட்டவற்றைக் காட்டும் (auto_sync=False) மற்றும் பாதுகாப்பானவற்றை
    (குறிப்பாக mg_gold_packets) சரிசெய்யும் (auto_sync=True) Admin API.
    """
    data = payload or {}
    auto_sync = bool(data.get("auto_sync", False))
    branch_id = data.get("branch_id")
    user_role = str(data.get("role") or data.get("user_role") or "").strip().upper()
    if user_role and user_role not in ["ADMIN", "SUPER_ADMIN", "HQ", "HQ_ADMIN", "DIRECTOR"]:
        raise HTTPException(status_code=403, detail="❌ அனுமதி மறுக்கப்பட்டது: அட்மின் மட்டுமே இதைப் பயன்படுத்த முடியும்!")

    try:
        # 1. Visits எடுத்தல்
        vq = supabase.table("mg_customer_visits").select(
            "id, customer_id, branch_id, transaction_date, visit_status, status, net_amount, actions_summary"
        )
        if branch_id is not None:
            vq = vq.eq("branch_id", branch_id)
        visits = vq.order("id", desc=False).limit(2000).execute().data or []

        # 2. தொடர்புடைய அட்டவணைகளை எடுத்தல்
        loans = supabase.table("mg_gold_loans").select("id, loan_no, customer_id, branch_id, visit_id, status").execute().data or []
        packets = supabase.table("mg_gold_packets").select("id, loan_id, loan_no, branch_id, is_loan_closed").execute().data or []
        purchases = supabase.table("mg_gold_purchases").select("id, gp_no, visit_id, branch_id, customer_id, status").execute().data or []
        sales = supabase.table("mg_gold_sales").select("id, gs_no, visit_id, branch_id, customer_id").execute().data or []
        rds = supabase.table("mg_rd_accounts").select("id, rd_no, customer_id, branch_id, status").execute().data or []
        sis = supabase.table("mg_si_accounts").select("id, si_no, customer_id, branch_id, status").execute().data or []
        sav_txns = supabase.table("mg_savings_transactions").select("id, account_id, visit_id, receipt_no").execute().data or []

        loan_nos = {str(r.get("loan_no") or "").strip().upper() for r in loans if r.get("loan_no")}
        loan_visit_ids = {r.get("visit_id") for r in loans if r.get("visit_id") is not None}

        pkt_loan_ids = {r.get("loan_id") for r in packets if r.get("loan_id") is not None}
        pkt_loan_nos = {str(r.get("loan_no") or "").strip().upper() for r in packets if r.get("loan_no")}

        gp_nos = {str(r.get("gp_no") or "").strip().upper() for r in purchases if r.get("gp_no")}
        gp_visit_ids = {r.get("visit_id") for r in purchases if r.get("visit_id") is not None}

        gs_nos = {str(r.get("gs_no") or "").strip().upper() for r in sales if r.get("gs_no")}
        gs_visit_ids = {r.get("visit_id") for r in sales if r.get("visit_id") is not None}

        rd_nos = {str(r.get("rd_no") or "").strip().upper() for r in rds if r.get("rd_no")}
        si_nos = {str(r.get("si_no") or "").strip().upper() for r in sis if r.get("si_no")}
        sav_visit_ids = {r.get("visit_id") for r in sav_txns if r.get("visit_id") is not None}

        discrepancies = []

        # 3. Visits அடிப்படையில் ஒப்பீடு
        for v in visits:
            vid = v.get("id")
            summary = str(v.get("actions_summary") or "")
            if not summary:
                continue

            # புதிய நகைக்கடன்: 'நகைக்கடன் (KMK/1405)'
            for ref in re.findall(r"(?<!முடிப்பு\s)நகைக்கடன்\s*\(([^)]+)\)", summary):
                c_ref = ref.strip().upper()
                if c_ref and c_ref not in loan_nos:
                    discrepancies.append({
                        "category": "GOLD_LOAN",
                        "visit_id": vid,
                        "branch_id": v.get("branch_id"),
                        "ref_no": c_ref,
                        "status": v.get("status"),
                        "message": f"Visit #{vid} - புதிய நகைக்கடன் {c_ref} mg_gold_loans அட்டவணையில் இல்லை"
                    })

            # நகை வாங்குதல் (GP)
            for ref in re.findall(r"(?:GP|நகை\s*வாங்குதல்)\s*\(([^)]+)\)", summary, flags=re.IGNORECASE):
                c_ref = ref.strip().upper()
                if c_ref and (c_ref not in gp_nos) and (vid not in gp_visit_ids):
                    discrepancies.append({
                        "category": "GOLD_PURCHASE",
                        "visit_id": vid,
                        "branch_id": v.get("branch_id"),
                        "ref_no": c_ref,
                        "status": v.get("status"),
                        "message": f"Visit #{vid} - நகை வாங்குதல் {c_ref} mg_gold_purchases அட்டவணையில் இல்லை"
                    })

            # நகை விற்பனை (GS)
            for ref in re.findall(r"(?:GS|நகை\s*விற்பனை)\s*\(([^)]+)\)", summary, flags=re.IGNORECASE):
                c_ref = ref.strip().upper()
                if c_ref and (c_ref not in gs_nos) and (vid not in gs_visit_ids):
                    discrepancies.append({
                        "category": "GOLD_SALE",
                        "visit_id": vid,
                        "branch_id": v.get("branch_id"),
                        "ref_no": c_ref,
                        "status": v.get("status"),
                        "message": f"Visit #{vid} - நகை விற்பனை {c_ref} mg_gold_sales அட்டவணையில் இல்லை"
                    })

            # RD கணக்கு
            for ref in re.findall(r"\(([^)]*/RD/[^)]+)\)", summary, flags=re.IGNORECASE):
                c_ref = ref.strip().upper()
                if c_ref and c_ref not in rd_nos:
                    discrepancies.append({
                        "category": "RD_ACCOUNT",
                        "visit_id": vid,
                        "branch_id": v.get("branch_id"),
                        "ref_no": c_ref,
                        "status": v.get("status"),
                        "message": f"Visit #{vid} - RD கணக்கு {c_ref} mg_rd_accounts அட்டவணையில் இல்லை"
                    })

            # SI / FD கணக்கு
            for ref in re.findall(r"\b(?:SI|FD)\s*\(([^)]+)\)", summary, flags=re.IGNORECASE):
                c_ref = ref.strip().upper()
                if c_ref and c_ref not in si_nos:
                    discrepancies.append({
                        "category": "SI_ACCOUNT",
                        "visit_id": vid,
                        "branch_id": v.get("branch_id"),
                        "ref_no": c_ref,
                        "status": v.get("status"),
                        "message": f"Visit #{vid} - SI/FD கணக்கு {c_ref} mg_si_accounts அட்டவணையில் இல்லை"
                    })

            # GSS / சேமிப்பு வரவு
            if ("GSS" in summary.upper() or "சேமிப்பு" in summary) and (vid not in sav_visit_ids):
                discrepancies.append({
                    "category": "SAVINGS_TXN",
                    "visit_id": vid,
                    "branch_id": v.get("branch_id"),
                    "ref_no": f"VISIT-{vid}",
                    "status": v.get("status"),
                    "message": f"Visit #{vid} - சேமிப்பு/GSS பரிவர்த்தனை mg_savings_transactions அட்டவணையில் இல்லை"
                })

        # 4. mg_gold_loans vs mg_gold_packets ஒப்பீடு & பாதுகாப்பான Auto-Sync
        missing_packets_synced = []
        for loan in loans:
            lid = loan.get("id")
            lno = str(loan.get("loan_no") or "").strip().upper()
            if not lno:
                continue
            if (lid not in pkt_loan_ids) and (lno not in pkt_loan_nos):
                discrepancies.append({
                    "category": "GOLD_PACKET",
                    "visit_id": loan.get("visit_id"),
                    "branch_id": loan.get("branch_id"),
                    "ref_no": lno,
                    "status": loan.get("status"),
                    "message": f"Loan {lno} - mg_gold_packets அட்டவணையில் பாக்கெட் விடுபட்டுள்ளது"
                })
                if auto_sync:
                    is_closed = str(loan.get("status") or "").upper() in ["CLOSED", "SETTLED", "AUCTIONED"]
                    ins = supabase.table("mg_gold_packets").insert({
                        "loan_id": lid,
                        "loan_no": lno,
                        "customer_id": loan.get("customer_id"),
                        "branch_id": loan.get("branch_id") or 1,
                        "packet_status": "CLOSED" if is_closed else "AT_BRANCH_NEW",
                        "current_location": "BRANCH",
                        "is_loan_closed": is_closed
                    }).execute()
                    if ins.data:
                        missing_packets_synced.append(lno)
                        pkt_loan_ids.add(lid)
                        pkt_loan_nos.add(lno)

        return {
            "status": "success",
            "auto_sync_enabled": auto_sync,
            "total_visits_checked": len(visits),
            "discrepancy_count": len(discrepancies),
            "synced_packets_count": len(missing_packets_synced),
            "synced_packets": missing_packets_synced,
            "discrepancies": discrepancies
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Master Audit பிழை: {str(e)}")

@app.get("/api/hq/print-service/rd-list")
def get_hq_approved_rd_print_list(branch_id: int | None = None):
    """
    தலைமையகத்தால் (HQ) ஒப்புதல் (VERIFIED / APPROVED) பெற்ற வருகைகளில் உள்ள RD கணக்குகள்
    மற்றும் ஏற்கனவே அச்சிடப்பட்ட RD கணக்குகளைப் பட்டியலிடும் API.
    """
    try:
        # 1. HQ ஒப்புதல் பெற்ற (VERIFIED / APPROVED) வருகைகளை எடுத்தல்
        vq = (
            supabase.table("mg_customer_visits")
            .select("id, customer_id, branch_id, status, actions_summary, transaction_date")
            .in_("status", ["VERIFIED", "APPROVED"])
        )
        if branch_id is not None:
            vq = vq.eq("branch_id", branch_id)
        approved_visits = vq.order("id", desc=True).limit(2000).execute().data or []

        approved_rd_nos = set()
        approved_cust_ids = set()
        for v in approved_visits:
            summary = str(v.get("actions_summary") or "")
            if "RD" in summary.upper() or "ஆர்டி" in summary:
                if v.get("customer_id"):
                    approved_cust_ids.add(v.get("customer_id"))
                for ref in re.findall(r"\(([^)]*/RD/[^)]+)\)", summary, flags=re.IGNORECASE):
                    approved_rd_nos.add(ref.strip().upper())

        # 2. mg_rd_accounts எடுத்தல்
        rq = supabase.table("mg_rd_accounts").select("*")
        if branch_id is not None:
            rq = rq.eq("branch_id", branch_id)
        all_rds = rq.order("id", desc=True).limit(2000).execute().data or []

        # 3. வாடிக்கையாளர்கள், கிளைகள், திட்டங்கள் விவரங்கள் (இல்லாத full_name / phone நீக்கப்பட்டது)
        cust_rows = supabase.table("mg_customers").select("id, name, mobile, address").execute().data or []
        cust_map = {c["id"]: c for c in cust_rows}

        br_rows = supabase.table("mg_branches").select("id, branch_name, branch_code").execute().data or []
        br_map = {b["id"]: b for b in br_rows}

        sch_rows = supabase.table("mg_rd_schemes").select("*").execute().data or []
        sch_map = {s["id"]: s for s in sch_rows}

        result_list = []
        for acc in all_rds:
            r_no = str(acc.get("rd_no") or "").strip().upper()
            p_cnt = int(acc.get("certificate_print_count") or 0)
            is_hq_approved = (r_no in approved_rd_nos) or (acc.get("customer_id") in approved_cust_ids) or (p_cnt > 0)
            if not is_hq_approved:
                continue

            c_info = cust_map.get(acc.get("customer_id"), {})
            b_info = br_map.get(acc.get("branch_id"), {})
            s_info = sch_map.get(acc.get("scheme_id"), {})

            result_list.append({
                "id": acc.get("id"),
                "rd_no": acc.get("rd_no"),
                "customer_id": acc.get("customer_id"),
                "customer_name": c_info.get("name") or "-",
                "customer_mobile": c_info.get("mobile") or "-",
                "branch_id": acc.get("branch_id"),
                "branch_name": f"{b_info.get('branch_name', '-')} ({b_info.get('branch_code', '-')})",
                "scheme_name": s_info.get("scheme_name") or "-",
                "installment_amount": acc.get("installment_amount") or acc.get("monthly_amount") or s_info.get("monthly_amount") or 0,
                "start_date": acc.get("start_date") or str(acc.get("created_at") or "")[:10],
                "status": acc.get("status") or "ACTIVE",
                "certificate_print_count": p_cnt,
                "certificate_issued_at": acc.get("certificate_issued_at"),
                "is_dispatched_to_branch": bool(acc.get("is_dispatched_to_branch", False))
            })

        return {
            "status": "success",
            "branches": br_rows,
            "records": result_list
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Print Service பட்டியல் பிழை: {str(e)}")


@app.post("/api/hq/rd-certificate/{rd_id}")
def generate_hq_rd_certificate(rd_id: int, payload: dict | None = None):
    """
    தலைமையகத்தால் (HQ) மட்டுமே RD Certificate உருவாக்கும் API.
    1-வது முறை Original (count=1), 2-வது முறையிலிருந்து DUPLICATE / நகல் + காரணம் பதிவு.
    """
    data = payload or {}
    user_role = str(data.get("role") or data.get("user_role") or "").strip().upper()
    issued_by = str(data.get("issued_by") or "HQ_ADMIN").strip()
    dup_reason = str(data.get("duplicate_reason") or "").strip()

    if user_role and user_role not in ["HQ", "ADMIN", "SUPER_ADMIN", "DIRECTOR"]:
        raise HTTPException(status_code=403, detail="❌ அனுமதி மறுக்கப்பட்டது: RD சான்றிதழ் தலைமையகத்தால் (HQ) மட்டுமே உருவாக்க முடியும்!")

    try:
        acc_res = supabase.table("mg_rd_accounts").select("*").eq("id", rd_id).execute()
        if not acc_res.data:
            raise HTTPException(status_code=404, detail="RD கணக்கு விவரம் காணப்படவில்லை.")
        acc = acc_res.data[0]

        prev_count = int(acc.get("certificate_print_count") or 0)
        new_count = prev_count + 1
        is_duplicate = prev_count >= 1
        now_iso = datetime.now(IST).isoformat()

        if is_duplicate and not dup_reason:
            raise HTTPException(status_code=400, detail="நகல் (Duplicate) சான்றிதழ் எடுப்பதற்கான காரணத்தை உள்ளிடவும்!")

        upd = {"certificate_print_count": new_count}
        if prev_count == 0:
            upd["certificate_issued_at"] = now_iso
            upd["certificate_issued_by"] = issued_by
        else:
            existing_logs = acc.get("duplicate_print_logs") or []
            if not isinstance(existing_logs, list):
                existing_logs = []
            existing_logs.append({
                "copy_no": new_count,
                "printed_at": now_iso,
                "printed_by": issued_by,
                "reason": dup_reason
            })
            upd["duplicate_print_logs"] = existing_logs

        supabase.table("mg_rd_accounts").update(upd).eq("id", rd_id).execute()

        cust = {}
        if acc.get("customer_id"):
            c_res = supabase.table("mg_customers").select("*").eq("id", acc["customer_id"]).execute()
            if c_res.data:
                cust = c_res.data[0]

        branch = {}
        if acc.get("branch_id"):
            b_res = supabase.table("mg_branches").select("*").eq("id", acc["branch_id"]).execute()
            if b_res.data:
                branch = b_res.data[0]

        scheme = {}
        if acc.get("scheme_id"):
            s_res = supabase.table("mg_rd_schemes").select("*").eq("id", acc["scheme_id"]).execute()
            if s_res.data:
                scheme = s_res.data[0]

        return {
            "status": "success",
            "is_duplicate": is_duplicate,
            "print_count": new_count,
            "issued_at": acc.get("certificate_issued_at") or now_iso,
            "account": acc,
            "customer": cust,
            "branch": branch,
            "scheme": scheme
        }
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"RD Certificate உருவாக்கப் பிழை: {str(e)}")


@app.post("/api/hq/rd-certificate/{rd_id}/dispatch")
def mark_rd_certificate_dispatched(rd_id: int):
    """சான்றிதழ் கிளைக்கு அனுப்பப்பட்டதாகக் குறிக்கும் API."""
    try:
        supabase.table("mg_rd_accounts").update({"is_dispatched_to_branch": True}).eq("id", rd_id).execute()
        return {"status": "success"}
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Dispatch பிழை: {str(e)}")

class LoanFollowupCreatePayload(BaseModel):
    branch_id: int
    loan_id: int
    loan_no: str
    customer_id: int
    followup_category: str
    outcome_status: str
    promised_date: Optional[str] = None
    letter_ref_no: Optional[str] = None
    remarks: Optional[str] = None
    staff_id: Optional[int] = 1


@app.get("/api/branch/daily-reminders")
def get_branch_daily_reminders(branch_id: int, date_str: Optional[str] = None):
    try:
        today_str = date_str or datetime.now(IST).strftime("%Y-%m-%d")
        today_dt = datetime.strptime(today_str, "%Y-%m-%d").date()

        # 1. திட்டங்கள் & அவற்றின் Reminder Days + Tenure Months எடுத்தல்
        sch_res = supabase.table("mg_loan_schemes").select("scheme_name, tenure_months, reminder_days").execute()
        scheme_map = {}
        for s in (sch_res.data or []):
            scheme_map[s["scheme_name"]] = {
                "tenure_months": int(s.get("tenure_months") or 12),
                "reminder_days": int(s.get("reminder_days") or 30),
            }

        # 2. கிளையின் நடப்பு (ACTIVE) கடன்கள் எடுத்தல்
        loans_res = (
            supabase.table("mg_gold_loans")
            .select("*")
            .eq("branch_id", branch_id)
            .eq("status", "ACTIVE")
            .execute()
        )
        active_loans = loans_res.data or []
        if not active_loans:
            return {"status": "success", "reminders": [], "counts": {"INTEREST_DUE": 0, "TENURE_EXPIRING": 0, "LETTER_NOTICE": 0}}

        cust_ids = list({l["customer_id"] for l in active_loans if l.get("customer_id")})
        cust_map = {}
        if cust_ids:
            c_res = supabase.table("mg_customers").select("id, name, mobile, address").in_("id", cust_ids).execute()
            for c in (c_res.data or []):
                cust_map[c["id"]] = c

        # 3. முந்தைய அழைப்பு / கடிதப் பதிவுகள் எடுத்தல்
        f_res = (
            supabase.table("mg_loan_followups")
            .select("*")
            .eq("branch_id", branch_id)
            .order("created_at", desc=True)
            .execute()
        )
        followups_by_loan = {}
        for f in (f_res.data or []):
            lid = f.get("loan_id")
            followups_by_loan.setdefault(lid, []).append(f)

        reminders = []
        counts = {"INTEREST_DUE": 0, "TENURE_EXPIRING": 0, "LETTER_NOTICE": 0}

        for loan in active_loans:
            lid = loan["id"]
            sch_info = scheme_map.get(loan.get("scheme_name"), {"tenure_months": 12, "reminder_days": 30})
            rem_days_rule = sch_info["reminder_days"]
            tenure_months = sch_info["tenure_months"]

            orig_date_str = str(loan.get("transaction_date") or (loan.get("created_at") or today_str)[:10])
            last_int_str = str(loan.get("last_interest_paid_date") or orig_date_str)[:10]

            try:
                orig_dt = datetime.strptime(orig_date_str, "%Y-%m-%d").date()
            except Exception:
                orig_dt = today_dt

            try:
                last_int_dt = datetime.strptime(last_int_str, "%Y-%m-%d").date()
            except Exception:
                last_int_dt = orig_dt

            days_since_interest = max(0, (today_dt - last_int_dt).days)
            maturity_dt = orig_dt + timedelta(days=tenure_months * 30)
            days_to_maturity = (maturity_dt - today_dt).days

            # முந்தைய follow-up நிலை சரிபார்த்தல்
            loan_fups = followups_by_loan.get(lid, [])
            latest_fup = loan_fups[0] if loan_fups else None
            no_answer_streak = 0
            for item in loan_fups:
                if item.get("outcome_status") == "NO_ANSWER":
                    no_answer_streak += 1
                else:
                    break

            # வாடிக்கையாளர் வருவதாகச் சொன்ன தேதி (Promised Date) இன்னும் வரவில்லை என்றால் தற்காலிகமாக மறைத்தல்
            if latest_fup:
                out_st = latest_fup.get("outcome_status")
                p_date_str = latest_fup.get("promised_date")
                f_created_str = str(latest_fup.get("created_at") or "")[:10]

                if out_st in ["PROMISED", "RENEWAL_AGREED"] and p_date_str and p_date_str > today_str:
                    continue
                if out_st == "LETTER_SENT" and p_date_str and p_date_str > today_str:
                    continue
                if out_st == "NO_ANSWER" and f_created_str == today_str:
                    continue

            is_tenure_due = days_to_maturity <= 10
            is_interest_due = days_since_interest >= rem_days_rule

            if not is_tenure_due and not is_interest_due:
                continue

            if no_answer_streak >= 3:
                category = "LETTER_NOTICE"
            elif is_tenure_due:
                category = "TENURE_EXPIRING"
            else:
                category = "INTEREST_DUE"

            counts[category] += 1
            cust = cust_map.get(loan.get("customer_id"), {})
            principal = float(loan.get("outstanding_principal") or loan.get("loan_amount") or 0)

            reminders.append({
                "loan_id": lid,
                "loan_no": loan.get("loan_no"),
                "customer_id": loan.get("customer_id"),
                "customer_name": cust.get("name") or "வாடிக்கையாளர்",
                "customer_mobile": cust.get("mobile") or "-",
                "customer_address": cust.get("address") or "-",
                "guardian_name": g_name,
                "relation_type": rel_raw,
                "guardian_display": guardian_line,
                "customer_address": formatted_addr,
                "scheme_name": loan.get("scheme_name"),
                "principal": principal,
                "orig_date": orig_date_str,
                "last_interest_date": last_int_str,
                "days_since_interest": days_since_interest,
                "reminder_days_rule": rem_days_rule,
                "maturity_date": maturity_dt.strftime("%Y-%m-%d"),
                "days_to_maturity": days_to_maturity,
                "category": category,
                "no_answer_count": no_answer_streak,
                "last_remark": latest_fup.get("remarks") if latest_fup else "",
                "last_outcome": latest_fup.get("outcome_status") if latest_fup else "NONE",
            })

        # அதிக நாட்கள் நிலுவை உள்ளவர்கள் முதலில் வருமாறு வரிசைப்படுத்துதல்
        reminders.sort(key=lambda x: (0 if x["category"] == "LETTER_NOTICE" else (1 if x["category"] == "TENURE_EXPIRING" else 2), -x["days_since_interest"]))

        return {"status": "success", "reminders": reminders, "counts": counts}
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"நினைவூட்டல் பட்டியல் பிழை: {str(e)}")


@app.post("/api/branch/log-reminder-followup")
def log_branch_reminder_followup(payload: LoanFollowupCreatePayload):
    try:
        today_dt = datetime.now(IST).date()
        promised = payload.promised_date
        if not promised:
            if payload.outcome_status == "LETTER_SENT":
                promised = (today_dt + timedelta(days=7)).strftime("%Y-%m-%d")
            elif payload.outcome_status == "NO_ANSWER":
                promised = (today_dt + timedelta(days=1)).strftime("%Y-%m-%d")

        row = {
            "branch_id": payload.branch_id,
            "loan_id": payload.loan_id,
            "loan_no": payload.loan_no,
            "customer_id": payload.customer_id,
            "followup_category": payload.followup_category,
            "outcome_status": payload.outcome_status,
            "promised_date": promised,
            "letter_ref_no": payload.letter_ref_no,
            "remarks": payload.remarks,
            "staff_id": payload.staff_id,
            "created_at": datetime.now(IST).isoformat(),
        }
        supabase.table("mg_loan_followups").insert(row).execute()
        return {"status": "success", "message": "✅ வாடிக்கையாளர் தொடர்பு விவரம் பதிவு செய்யப்பட்டது!"}
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"பதிவு பிழை: {str(e)}")

@app.get("/api/hq/reminder-monitoring")
def get_hq_reminder_monitoring(date_str: Optional[str] = None):
    try:
        target_date = (date_str or datetime.now(IST).strftime("%Y-%m-%d")).strip()[:10]
        target_dt = datetime.strptime(target_date, "%Y-%m-%d").date()

        branches = supabase.table("mg_branches").select("id, branch_name, branch_code").order("id").execute().data or []
        schemes = supabase.table("mg_loan_schemes").select("scheme_name, tenure_months, reminder_days").execute().data or []
        scheme_map = {
            s["scheme_name"]: {
                "tenure_months": int(s.get("tenure_months") or 12),
                "reminder_days": int(s.get("reminder_days") or 30),
            }
            for s in schemes
        }

        active_loans = (
            supabase.table("mg_gold_loans")
            .select("id, loan_no, customer_id, branch_id, scheme_name, transaction_date, last_interest_paid_date, status")
            .eq("status", "ACTIVE")
            .execute()
            .data
            or []
        )

        all_followups = (
            supabase.table("mg_loan_followups")
            .select("*")
            .order("created_at", desc=True)
            .execute()
            .data
            or []
        )

        followups_by_loan = {}
        today_followups_by_branch = {}

        for f in all_followups:
            lid = f.get("loan_id")
            followups_by_loan.setdefault(lid, []).append(f)

            f_date = str(f.get("created_at") or "")[:10]
            if f_date == target_date:
                bid = f.get("branch_id")
                today_followups_by_branch.setdefault(bid, []).append(f)

        branch_rows = []
        totals = {
            "due_loans": 0,
            "completed_today": 0,
            "promised_count": 0,
            "renewal_count": 0,
            "no_answer_count": 0,
            "letter_sent_count": 0,
        }

        for br in branches:
            bid = br["id"]
            br_loans = [l for l in active_loans if l.get("branch_id") == bid]

            due_loan_ids = set()
            for loan in br_loans:
                lid = loan["id"]
                sch_info = scheme_map.get(loan.get("scheme_name"), {"tenure_months": 12, "reminder_days": 30})
                rem_days_rule = sch_info["reminder_days"]
                tenure_months = sch_info["tenure_months"]

                orig_str = str(loan.get("transaction_date") or target_date)[:10]
                last_int_str = str(loan.get("last_interest_paid_date") or orig_str)[:10]

                try:
                    orig_dt = datetime.strptime(orig_str, "%Y-%m-%d").date()
                except Exception:
                    orig_dt = target_dt

                try:
                    last_int_dt = datetime.strptime(last_int_str, "%Y-%m-%d").date()
                except Exception:
                    last_int_dt = orig_dt

                days_since_interest = max(0, (target_dt - last_int_dt).days)
                maturity_dt = orig_dt + timedelta(days=tenure_months * 30)
                days_to_maturity = (maturity_dt - target_dt).days

                if days_to_maturity <= 10 or days_since_interest >= rem_days_rule:
                    due_loan_ids.add(lid)

            t_fups = today_followups_by_branch.get(bid, [])
            handled_loan_ids = {f.get("loan_id") for f in t_fups if f.get("loan_id")}

            # இன்று நடவடிக்கை எடுக்கப்பட்ட கடன்கள் (நிலுவையில் இருந்தவை + இன்று அழைக்கப்பட்டவை)
            total_target = max(len(due_loan_ids) + len(handled_loan_ids - due_loan_ids), len(handled_loan_ids))
            completed_cnt = len(handled_loan_ids)
            completion_pct = round((completed_cnt / total_target) * 100, 1) if total_target > 0 else 100.0

            promised_cnt = sum(1 for f in t_fups if f.get("outcome_status") == "PROMISED")
            renewal_cnt = sum(1 for f in t_fups if f.get("outcome_status") == "RENEWAL_AGREED")
            no_ans_cnt = sum(1 for f in t_fups if f.get("outcome_status") == "NO_ANSWER")
            letter_cnt = sum(1 for f in t_fups if f.get("outcome_status") == "LETTER_SENT")

            totals["due_loans"] += total_target
            totals["completed_today"] += completed_cnt
            totals["promised_count"] += promised_cnt
            totals["renewal_count"] += renewal_cnt
            totals["no_answer_count"] += no_ans_cnt
            totals["letter_sent_count"] += letter_cnt

            branch_rows.append({
                "branch_id": bid,
                "branch_name": br.get("branch_name") or f"கிளை #{bid}",
                "branch_code": br.get("branch_code") or "BR",
                "total_due": total_target,
                "completed_count": completed_cnt,
                "completion_pct": completion_pct,
                "promised_count": promised_cnt,
                "renewal_count": renewal_cnt,
                "no_answer_count": no_ans_cnt,
                "letter_sent_count": letter_cnt,
            })

        overall_pct = round((totals["completed_today"] / totals["due_loans"]) * 100, 1) if totals["due_loans"] > 0 else 100.0

        return {
            "status": "success",
            "date": target_date,
            "overall_pct": overall_pct,
            "totals": totals,
            "branches": branch_rows,
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"HQ நினைவூட்டல் கண்காணிப்பு பிழை: {str(e)}")

# ==============================================================================
# 🏆 HEADQUARTERS BULLION, MELTING, REFINING, VENDOR & RETAIL STOCK APIs (V2)
# ==============================================================================

def _next_seq_code(table_name: str, col_name: str, prefix: str) -> str:
    try:
        rows = supabase.table(table_name).select(col_name).execute().data or []
        max_n = 0
        for r in rows:
            val = str(r.get(col_name) or "").strip().upper()
            m = re.search(r"(\d+)$", val)
            if m:
                max_n = max(max_n, int(m.group(1)))
        return f"{prefix}{max_n + 1:04d}"
    except Exception:
        return f"{prefix}0001"


# ------------------------------------------------------------------------------
# 1. வியாபாரிகள் & ஆசாரிகள் மேலாண்மை (Bullion Vendors & Goldsmiths)
# ------------------------------------------------------------------------------
@app.get("/api/hq/bullion/vendors")
def get_bullion_vendors():
    try:
        res = supabase.table("mg_bullion_vendors").select("*").eq("is_active", True).order("id", desc=True).execute()
        return {"status": "success", "data": res.data or []}
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"வியாபாரிகள் பட்டியல் பிழை: {str(e)}")


@app.post("/api/hq/bullion/vendor/create")
def create_bullion_vendor(data: dict):
    try:
        name = str(data.get("vendor_name") or "").strip()
        if not name:
            raise HTTPException(status_code=400, detail="வியாபாரி / ஆசாரி பெயரை உள்ளிடவும்.")

        v_code = _next_seq_code("mg_bullion_vendors", "vendor_code", "VND/")
        rec = {
            "vendor_code": v_code,
            "vendor_name": name,
            "vendor_type": str(data.get("vendor_type") or "BOTH").upper(),
            "mobile": str(data.get("mobile") or "").strip() or None,
            "gst_no": str(data.get("gst_no") or "").strip().upper() or None,
            "address": str(data.get("address") or "").strip() or None,
            "cash_balance": float(data.get("opening_cash_balance") or 0.0),
            "gold_balance_grams": float(data.get("opening_gold_grams") or 0.0),
            "is_active": True
        }
        res = supabase.table("mg_bullion_vendors").insert(rec).execute()
        return {"status": "success", "message": f"வியாபாரி '{name}' ({v_code}) உருவாக்கப்பட்டார்!", "data": res.data}
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/api/hq/bullion/vendor/{vendor_id}/ledger")
def get_bullion_vendor_ledger(vendor_id: int):
    try:
        v_res = supabase.table("mg_bullion_vendors").select("*").eq("id", vendor_id).execute()
        if not v_res.data:
            raise HTTPException(status_code=404, detail="வியாபாரி விபரம் கிடைக்கவில்லை.")
        txns = (
            supabase.table("mg_vendor_transactions")
            .select("*")
            .eq("vendor_id", vendor_id)
            .order("id", desc=True)
            .limit(500)
            .execute()
            .data or []
        )
        return {"status": "success", "vendor": v_res.data[0], "transactions": txns}
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


# ------------------------------------------------------------------------------
# 2. தலைமையக தங்க இருப்பு சுருக்கம் (HQ Gold Reconciliation & Dashboard)
# ------------------------------------------------------------------------------
@app.get("/api/hq/bullion/summary")
def get_hq_bullion_summary():
    try:
        # A1. உருக்கப்படாத GP பழைய நகை இருப்பு (SENT_TO_HQ)
        raw_items = (
            supabase.table("mg_gold_purchase_items")
            .select("id, item_tag_no, item_type, quantity, gross_weight, net_weight, purity, item_amount, stock_status")
            .eq("stock_status", "SENT_TO_HQ")
            .order("id", desc=False)
            .execute()
            .data or []
        )

        # A2. ESM 'விற்பனைக்கு எடுக்கப்பட்டது' பிரிவில் Tag செய்யப்பட்ட ஏல நகைகள்
        auc_items = []
        try:
            auc_rows = (
                supabase.table("mg_auction_resale_items")
                .select("*")
                .eq("status", "READY_FOR_MELTING")
                .order("id", desc=False)
                .execute()
                .data or []
            )
            for a in auc_rows:
                auc_items.append({
                    "id": -int(a["id"]),
                    "item_tag_no": a.get("tag_no") or f"AUC-TAG-{a['id']}",
                    "item_type": f"{a.get('item_name') or 'Auction Gold'} [கடன்: {a.get('loan_no') or '-'}]",
                    "quantity": 1,
                    "gross_weight": float(a.get("gross_wt") or a.get("net_wt") or 0),
                    "net_weight": float(a.get("net_wt") or 0),
                    "purity": f"{a.get('purity_pct') or 91.6}%",
                    "item_amount": 0,
                    "stock_status": "SENT_TO_HQ",
                    "is_auction_item": True,
                    "item_photo": a.get("item_photo") or ""
                })
        except Exception:
            pass

        combined_raw_items = raw_items + auc_items
        raw_net_grams = round(sum(float(x.get("net_weight") or 0) for x in combined_raw_items), 3)

        # B. உருக்கிய கட்டித் தங்க இருப்பு (MELTED_BAR) & Testing Bits
        melted_batches = (
            supabase.table("mg_gold_melting_batches")
            .select("*")
            .order("id", desc=True)
            .limit(200)
            .execute()
            .data or []
        )
        avail_melted = [m for m in melted_batches if m.get("status") == "MELTED_BAR"]
        trade_bar_grams = round(sum(float(x.get("trade_bar_weight") or x.get("melted_bar_weight") or 0) for x in avail_melted), 3)
        melted_fine_grams = round(sum(float(x.get("fine_gold_grams") or 0) for x in avail_melted), 3)

        avail_testing_bits = [
            m for m in melted_batches
            if m.get("testing_bit_status") == "AVAILABLE" and float(m.get("testing_bit_weight") or 0) > 0
        ]
        testing_bits_grams = round(sum(float(x.get("testing_bit_weight") or 0) for x in avail_testing_bits), 3)

        # C. சுத்திகரித்த 100% தூய தங்க இருப்பு (AVAILABLE)
        refined_batches = (
            supabase.table("mg_gold_refining_batches")
            .select("*")
            .order("id", desc=True)
            .limit(200)
            .execute()
            .data or []
        )
        avail_refined = [r for r in refined_batches if r.get("status") == "AVAILABLE"]
        pure_100_grams = round(sum(float(x.get("refined_pure_grams") or 0) for x in avail_refined), 3)

        # D. விற்பனைக்கான புதிய நகை இருப்பு
        retail_stock = (
            supabase.table("mg_retail_ornament_stock")
            .select("*")
            .order("id", desc=True)
            .limit(500)
            .execute()
            .data or []
        )
        hq_retail_grams = round(sum(float(x.get("net_weight") or 0) for x in retail_stock if x.get("stock_status") == "AT_HQ_STOCK"), 3)
        branch_retail_grams = round(sum(float(x.get("net_weight") or 0) for x in retail_stock if x.get("stock_status") == "ALLOCATED_FOR_SALE"), 3)

        return {
            "status": "success",
            "cards": {
                "raw_old_gold_grams": raw_net_grams,
                "raw_old_gold_count": len(combined_raw_items),
                "testing_bits_grams": testing_bits_grams,
                "testing_bits_count": len(avail_testing_bits),
                "melted_bar_grams": trade_bar_grams,
                "melted_fine_equivalent_grams": melted_fine_grams,
                "pure_100_gold_grams": pure_100_grams,
                "hq_retail_stock_grams": hq_retail_grams,
                "branch_allocated_stock_grams": branch_retail_grams
            },
            "raw_items": combined_raw_items,
            "available_testing_bits": avail_testing_bits,
            "melted_batches": melted_batches,
            "refined_batches": refined_batches,
            "retail_stock": retail_stock
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"தங்க இருப்பு சுருக்கப் பிழை: {str(e)}")


# ------------------------------------------------------------------------------
# 3. பழைய நகைகள் + ஏல நகைகள் + பழைய Testing கட்டிகளை உருக்குதல்
# ------------------------------------------------------------------------------
@app.post("/api/hq/bullion/melt")
def create_gold_melting_batch(data: dict):
    try:
        item_ids = data.get("item_ids") or []
        testing_batch_ids = data.get("testing_batch_ids") or []
        testing_bit_wt = float(data.get("testing_bit_weight") or 0)
        trade_bar_wt = float(data.get("trade_bar_weight") or 0)
        avg_purity = float(data.get("average_purity_pct") or 0)
        melt_date = (data.get("melt_date") or datetime.now(IST).strftime("%Y-%m-%d"))[:10]
        remarks = str(data.get("remarks") or "").strip()
        staff_id = int(data.get("staff_id") or 1)

        if not item_ids and not testing_batch_ids:
            raise HTTPException(status_code=400, detail="உருக்க வேண்டிய பழைய நகைகள் அல்லது Testing கட்டிகளைத் தேர்வு செய்யவும்.")
        if trade_bar_wt <= 0:
            raise HTTPException(status_code=400, detail="வியாபார கட்டி எடையை (Trade Bar Weight) சரியாக உள்ளிடவும்.")
        if testing_bit_wt < 0:
            raise HTTPException(status_code=400, detail="டெஸ்டிங் கட்டி எடை 0 அல்லது அதற்கு மேல் இருக்க வேண்டும்.")
        if avg_purity < 0 or avg_purity > 100:
            raise HTTPException(status_code=400, detail="சராசரி தரம் (%) 0 முதல் 100-க்குள் இருக்க வேண்டும்.")

        gp_ids = [int(i) for i in item_ids if int(i) > 0]
        auc_ids = [abs(int(i)) for i in item_ids if int(i) < 0]

        valid_items = []
        if gp_ids:
            items_res = supabase.table("mg_gold_purchase_items").select("id, net_weight, stock_status").in_("id", gp_ids).execute()
            valid_items = [x for x in (items_res.data or []) if x.get("stock_status") == "SENT_TO_HQ"]

        valid_auc_items = []
        if auc_ids:
            auc_res = supabase.table("mg_auction_resale_items").select("id, net_wt, status").in_("id", auc_ids).execute()
            valid_auc_items = [x for x in (auc_res.data or []) if x.get("status") == "READY_FOR_MELTING"]

        valid_tbits = []
        if testing_batch_ids:
            tb_res = supabase.table("mg_gold_melting_batches").select("id, batch_no, testing_bit_weight, testing_bit_status").in_("id", testing_batch_ids).execute()
            valid_tbits = [
                x for x in (tb_res.data or [])
                if x.get("testing_bit_status") == "AVAILABLE" and float(x.get("testing_bit_weight") or 0) > 0
            ]

        if not valid_items and not valid_auc_items and not valid_tbits:
            raise HTTPException(status_code=400, detail="தேர்வு செய்த நகைகள் / கட்டிகள் உருக்கும் நிலையில் இல்லை.")

        in_items_wt = sum(float(x.get("net_weight") or 0) for x in valid_items)
        in_auc_wt = sum(float(x.get("net_wt") or 0) for x in valid_auc_items)
        in_tbits_wt = sum(float(x.get("testing_bit_weight") or 0) for x in valid_tbits)
        input_net = round(in_items_wt + in_auc_wt + in_tbits_wt, 3)

        total_output_wt = round(testing_bit_wt + trade_bar_wt, 3)
        if total_output_wt > input_net + 0.05:
            raise HTTPException(
                status_code=400,
                detail=f"வெளியீட்டு எடை (Testing {testing_bit_wt}g + வியாபார கட்டி {trade_bar_wt}g = {total_output_wt}g) உள்ளீட்டு எடையை ({input_net}g) விட அதிகமாக இருக்க முடியாது!"
            )

        melting_loss = round(max(0.0, input_net - total_output_wt), 3)
        fine_gold = round((trade_bar_wt * avg_purity) / 100.0, 3) if avg_purity > 0 else 0.0
        batch_no = _next_seq_code("mg_gold_melting_batches", "batch_no", "MELT/")

        ins = supabase.table("mg_gold_melting_batches").insert({
            "batch_no": batch_no,
            "melt_date": melt_date,
            "input_item_ids": [x["id"] for x in valid_items] + [-int(x["id"]) for x in valid_auc_items],
            "input_testing_batch_ids": [x["id"] for x in valid_tbits],
            "input_total_net_weight": input_net,
            "testing_bit_weight": round(testing_bit_wt, 3),
            "trade_bar_weight": round(trade_bar_wt, 3),
            "melted_bar_weight": round(trade_bar_wt, 3),
            "testing_bit_status": "AVAILABLE" if testing_bit_wt > 0 else "NONE",
            "melting_loss_grams": melting_loss,
            "average_purity_pct": round(avg_purity, 2),
            "fine_gold_grams": fine_gold,
            "status": "MELTED_BAR",
            "remarks": remarks,
            "created_by": staff_id
        }).execute()

        if valid_items:
            supabase.table("mg_gold_purchase_items").update({"stock_status": "MELTED"}).in_("id", [x["id"] for x in valid_items]).execute()
        if valid_auc_items:
            batch_id_created = ins.data[0]["id"] if ins.data else None
            supabase.table("mg_auction_resale_items").update({
                "status": "MELTED",
                "melting_batch_id": batch_id_created
            }).in_("id", [x["id"] for x in valid_auc_items]).execute()
        if valid_tbits:
            supabase.table("mg_gold_melting_batches").update({"testing_bit_status": "REMELTED"}).in_("id", [x["id"] for x in valid_tbits]).execute()

        return {
            "status": "success",
            "message": f"✅ உருக்குதல் ({batch_no}) முடிந்தது! வியாபார கட்டி: {trade_bar_wt}g | Testing கட்டி: {testing_bit_wt}g | கழிவு: {melting_loss}g",
            "data": ins.data[0] if ins.data else {}
        }
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"உருக்குதல் பதிவுப் பிழை: {str(e)}")


# ------------------------------------------------------------------------------
# 3B. விரைவு டச் பியூரிட்டி புதுப்பித்தல் (Optional Quick Touch Purity Update)
# ------------------------------------------------------------------------------
@app.post("/api/hq/bullion/melt/{batch_id}/update-purity")
def update_melting_batch_purity(batch_id: int, data: dict):
    try:
        purity = float(data.get("testing_purity_pct") or 0)
        if purity <= 0 or purity > 100:
            raise HTTPException(status_code=400, detail="சரியான Testing Purity % (0.01 - 100) உள்ளிடவும்.")

        m_res = supabase.table("mg_gold_melting_batches").select("*").eq("id", batch_id).execute()
        if not m_res.data:
            raise HTTPException(status_code=404, detail="Melting Batch கிடைக்கவில்லை.")
        mb = m_res.data[0]
        t_bar = float(mb.get("trade_bar_weight") or mb.get("melted_bar_weight") or 0)
        fine_gold = round((t_bar * purity) / 100.0, 3)

        supabase.table("mg_gold_melting_batches").update({
            "average_purity_pct": round(purity, 2),
            "fine_gold_grams": fine_gold
        }).eq("id", batch_id).execute()

        return {
            "status": "success",
            "message": f"✅ {mb['batch_no']} தரம் {purity}% எனப் புதுப்பிக்கப்பட்டது! (வியாபார கட்டி Fine: {fine_gold}g | Testing கட்டிக்கும் இதே தரம் இணைக்கப்பட்டது)"
        }
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


# ------------------------------------------------------------------------------
# 4. வியாபார கட்டியை 100% தூய தங்கமாக சுத்திகரித்தல் (Refining to 100% Pure Gold)
# ------------------------------------------------------------------------------
@app.post("/api/hq/bullion/refine")
def create_gold_refining_batch(data: dict):
    try:
        melting_ids = data.get("melting_batch_ids") or []
        refined_pure_wt = float(data.get("refined_pure_grams") or 0)
        refining_chg = float(data.get("refining_charge_inr") or 0)
        refine_date = (data.get("refine_date") or datetime.now(IST).strftime("%Y-%m-%d"))[:10]
        remarks = str(data.get("remarks") or "").strip()
        staff_id = int(data.get("staff_id") or 1)

        if not melting_ids:
            raise HTTPException(status_code=400, detail="சுத்திகரிக்க வேண்டிய Melting Batch-ஐத் தேர்வு செய்யவும்.")
        if refined_pure_wt <= 0:
            raise HTTPException(status_code=400, detail="சுத்திகரிப்புக்குப் பின் கிடைத்த 100% தங்க எடையை உள்ளிடவும்.")

        m_res = supabase.table("mg_gold_melting_batches").select("*").in_("id", melting_ids).execute()
        valid_batches = [m for m in (m_res.data or []) if m.get("status") == "MELTED_BAR"]
        if not valid_batches:
            raise HTTPException(status_code=400, detail="தேர்வு செய்த Batch சுத்திகரிப்புக்குத் தயாராக இல்லை.")

        in_bar_wt = round(sum(float(m.get("trade_bar_weight") or m.get("melted_bar_weight") or 0) for m in valid_batches), 3)
        exp_fine = round(sum(float(m.get("fine_gold_grams") or 0) for m in valid_batches), 3)
        ref_loss = round(max(0.0, exp_fine - refined_pure_wt), 3) if exp_fine > 0 else round(max(0.0, in_bar_wt - refined_pure_wt), 3)
        refine_no = _next_seq_code("mg_gold_refining_batches", "refine_no", "REF/")

        ins = supabase.table("mg_gold_refining_batches").insert({
            "refine_no": refine_no,
            "refine_date": refine_date,
            "melting_batch_ids": [m["id"] for m in valid_batches],
            "input_bar_weight": in_bar_wt,
            "expected_fine_grams": exp_fine,
            "refined_pure_grams": round(refined_pure_wt, 3),
            "refining_loss_grams": ref_loss,
            "refining_charge_inr": round(refining_chg, 2),
            "status": "AVAILABLE",
            "remarks": remarks,
            "created_by": staff_id
        }).execute()

        supabase.table("mg_gold_melting_batches").update({"status": "SENT_TO_REFINING"}).in_("id", [m["id"] for m in valid_batches]).execute()

        return {
            "status": "success",
            "message": f"✅ சுத்திகரிப்பு ({refine_no}) முடிந்தது! 100% தூய தங்க இருப்பு: {refined_pure_wt}g",
            "data": ins.data[0] if ins.data else {}
        }
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"சுத்திகரிப்புப் பிழை: {str(e)}")


# ------------------------------------------------------------------------------
# 5. வியாபாரிகளுடனான பரிவர்த்தனைகள் (Advance, Bullion Sale + Testing Purity, Gold Issue, Ornament Purchase, Settlement)
# ------------------------------------------------------------------------------
@app.post("/api/hq/bullion/vendor-transaction")
def record_bullion_vendor_transaction(data: dict):
    try:
        vendor_id = int(data.get("vendor_id") or 0)
        txn_type = str(data.get("txn_type") or "").strip().upper()
        txn_date = (data.get("txn_date") or datetime.now(IST).strftime("%Y-%m-%d"))[:10]
        pay_mode = str(data.get("payment_mode") or "NONE").strip().upper()
        comp_bank_id = int(data.get("company_bank_id") or 0)
        bank_ref = str(data.get("bank_ref_no") or "-").strip()
        remarks = str(data.get("remarks") or "").strip()
        staff_id = int(data.get("staff_id") or 1)

        if not vendor_id or not txn_type:
            raise HTTPException(status_code=400, detail="வியாபாரி மற்றும் பரிவர்த்தனை வகையைத் தேர்வு செய்யவும்.")

        v_res = supabase.table("mg_bullion_vendors").select("*").eq("id", vendor_id).execute()
        if not v_res.data:
            raise HTTPException(status_code=404, detail="வியாபாரி கிடைக்கவில்லை.")
        vendor = v_res.data[0]
        cur_cash_bal = float(vendor.get("cash_balance") or 0.0)
        cur_gold_bal = float(vendor.get("gold_balance_grams") or 0.0)

        txn_no = _next_seq_code("mg_vendor_transactions", "txn_no", "VTX/")
        bar_grams = 0.0
        purity_pct = 100.0
        fine_grams = 0.0
        rate_100 = float(data.get("rate_per_gram_100") or 0.0)
        making_chg = float(data.get("making_charges_inr") or 0.0)
        total_amt = 0.0
        adv_adjusted = 0.0
        net_cash_bank = float(data.get("net_cash_or_bank_inr") or 0.0)
        melting_batch_id = data.get("melting_batch_id")
        refining_batch_id = data.get("refining_batch_id")

        # வகை 1: வியாபாரியிடம் முன்பணம் பெறுதல் (Advance Received)
        if txn_type == "ADVANCE_RECEIVED":
            if net_cash_bank <= 0:
                raise HTTPException(status_code=400, detail="முன்பணத் தொகையை உள்ளிடவும்.")
            total_amt = net_cash_bank
            cur_cash_bal = round(cur_cash_bal - net_cash_bank, 2)
            if pay_mode == "BANK" and comp_bank_id:
                record_company_bank_ledger(
                    company_bank_id=comp_bank_id, category="BULLION_ADVANCE_IN",
                    credit_amount=net_cash_bank, debit_amount=0.0, reference_no=bank_ref,
                    party_name=vendor["vendor_name"], description=f"வியாபாரி முன்பணம் வரவு ({txn_no})",
                    txn_date=txn_date, created_by=staff_id, update_bank_balance=True
                )

        # வகை 2: வியாபார கட்டியை விற்பனை செய்தல் + Testing Purity பதிவு
        elif txn_type == "MELTED_GOLD_SALE":
            testing_purity_input = float(data.get("testing_purity_pct") or 0.0)
            if not melting_batch_id or rate_100 <= 0 or testing_purity_input <= 0 or testing_purity_input > 100:
                raise HTTPException(status_code=400, detail="Melting Batch, Testing Purity (%) மற்றும் 100% கோல்டு விலையைச் சரியாக உள்ளிடவும்.")
            m_res = supabase.table("mg_gold_melting_batches").select("*").eq("id", int(melting_batch_id)).execute()
            if not m_res.data or m_res.data[0].get("status") != "MELTED_BAR":
                raise HTTPException(status_code=400, detail="இந்த Melting Batch விற்பனைக்கு இல்லை.")
            mb = m_res.data[0]
            bar_grams = float(mb.get("trade_bar_weight") or mb.get("melted_bar_weight") or 0)
            purity_pct = round(testing_purity_input, 2)
            fine_grams = round((bar_grams * purity_pct) / 100.0, 3)
            total_amt = round(fine_grams * rate_100, 2)

            if cur_cash_bal < 0:
                avail_adv = abs(cur_cash_bal)
                adv_adjusted = round(min(avail_adv, total_amt), 2)

            cur_cash_bal = round(cur_cash_bal + total_amt - net_cash_bank, 2)

            # இந்த Melting Batch-க்கும் அதன் Testing கட்டிக்கும் இதே Testing Purity %-ஐப் பதிதல்
            supabase.table("mg_gold_melting_batches").update({
                "status": "SOLD",
                "average_purity_pct": purity_pct,
                "fine_gold_grams": fine_grams
            }).eq("id", int(melting_batch_id)).execute()

            if net_cash_bank > 0 and pay_mode == "BANK" and comp_bank_id:
                record_company_bank_ledger(
                    company_bank_id=comp_bank_id, category="BULLION_SALE_IN",
                    credit_amount=net_cash_bank, debit_amount=0.0, reference_no=bank_ref,
                    party_name=vendor["vendor_name"], description=f"வியாபார கட்டி விற்பனை ({mb['batch_no']} @ {purity_pct}% = {fine_grams}g Fine)",
                    txn_date=txn_date, created_by=staff_id, update_bank_balance=True
                )

        # வகை 3: 100% தூய தங்கத்தை நகை செய்பவரிடம் (Goldsmith) ஒப்படைத்தல்
        elif txn_type == "PURE_GOLD_ISSUED":
            if not refining_batch_id:
                raise HTTPException(status_code=400, detail="சுத்திகரித்த 100% தங்க Batch-ஐத் தேர்வு செய்யவும்.")
            r_res = supabase.table("mg_gold_refining_batches").select("*").eq("id", int(refining_batch_id)).execute()
            if not r_res.data or r_res.data[0].get("status") != "AVAILABLE":
                raise HTTPException(status_code=400, detail="இந்த 100% தங்க Batch கையிருப்பில் இல்லை.")
            rb = r_res.data[0]
            fine_grams = float(rb.get("refined_pure_grams") or 0)
            bar_grams = fine_grams
            purity_pct = 100.0
            cur_gold_bal = round(cur_gold_bal + fine_grams, 3)

            supabase.table("mg_gold_refining_batches").update({"status": "ISSUED_TO_SMITH"}).eq("id", int(refining_batch_id)).execute()

        # வகை 4: கொடுத்த 100% தங்கத்திற்குப் பதிலாக புதிய நகை வாங்குதல் + செய்கூலி
        elif txn_type == "ORNAMENT_PURCHASE_GOLD":
            ornaments = data.get("ornaments") or []
            if not ornaments:
                raise HTTPException(status_code=400, detail="வாங்கிய புதிய நகைகளின் விவரங்களை உள்ளிடவும்.")

            total_fine_used = 0.0
            for o in ornaments:
                n_wt = float(o.get("net_weight") or 0)
                p_str = str(o.get("purity") or "916").upper()
                p_pct = 91.6 if "916" in p_str or "22" in p_str else (75.0 if "18" in p_str else 99.9)
                total_fine_used += (n_wt * p_pct) / 100.0

            fine_grams = round(total_fine_used, 3)
            bar_grams = round(sum(float(o.get("net_weight") or 0) for o in ornaments), 3)
            total_amt = round(making_chg, 2)

            cur_gold_bal = round(cur_gold_bal - fine_grams, 3)
            cur_cash_bal = round(cur_cash_bal - total_amt + net_cash_bank, 2)

            if net_cash_bank > 0 and pay_mode == "BANK" and comp_bank_id:
                record_company_bank_ledger(
                    company_bank_id=comp_bank_id, category="ORNAMENT_MAKING_OUT",
                    credit_amount=0.0, debit_amount=net_cash_bank, reference_no=bank_ref,
                    party_name=vendor["vendor_name"], description=f"புதிய நகை செய்கூலி பட்டுவாடா ({txn_no})",
                    txn_date=txn_date, created_by=staff_id, update_bank_balance=True
                )

        # வகை 5: பணம் / வங்கி கொடுத்து நேரடியாகப் புதிய நகை வாங்குதல்
        elif txn_type == "ORNAMENT_PURCHASE_CASH":
            ornaments = data.get("ornaments") or []
            total_amt = float(data.get("total_amount_inr") or 0.0)
            if not ornaments or total_amt <= 0:
                raise HTTPException(status_code=400, detail="புதிய நகைகள் மற்றும் மொத்த விலையை உள்ளிடவும்.")

            bar_grams = round(sum(float(o.get("net_weight") or 0) for o in ornaments), 3)
            cur_cash_bal = round(cur_cash_bal - total_amt + net_cash_bank, 2)

            if net_cash_bank > 0 and pay_mode == "BANK" and comp_bank_id:
                record_company_bank_ledger(
                    company_bank_id=comp_bank_id, category="ORNAMENT_PURCHASE_OUT",
                    credit_amount=0.0, debit_amount=net_cash_bank, reference_no=bank_ref,
                    party_name=vendor["vendor_name"], description=f"புதிய நகை கொள்முதல் ({txn_no})",
                    txn_date=txn_date, created_by=staff_id, update_bank_balance=True
                )

        # வகை 6: வியாபாரியுடன் பணம் / வங்கி நிலுவைத் தீர்வு
        elif txn_type == "PAYMENT_SETTLEMENT":
            settle_dir = str(data.get("settlement_direction") or "PAID_TO_VENDOR").upper()
            if net_cash_bank <= 0:
                raise HTTPException(status_code=400, detail="தீர்வுத் தொகையை உள்ளிடவும்.")
            total_amt = net_cash_bank
            if settle_dir == "PAID_TO_VENDOR":
                cur_cash_bal = round(cur_cash_bal + net_cash_bank, 2)
                if pay_mode == "BANK" and comp_bank_id:
                    record_company_bank_ledger(
                        company_bank_id=comp_bank_id, category="VENDOR_PAYMENT_OUT",
                        credit_amount=0.0, debit_amount=net_cash_bank, reference_no=bank_ref,
                        party_name=vendor["vendor_name"], description=f"வியாபாரி நிலுவை பட்டுவாடா ({txn_no})",
                        txn_date=txn_date, created_by=staff_id, update_bank_balance=True
                    )
            else:
                cur_cash_bal = round(cur_cash_bal - net_cash_bank, 2)
                if pay_mode == "BANK" and comp_bank_id:
                    record_company_bank_ledger(
                        company_bank_id=comp_bank_id, category="VENDOR_RECEIPT_IN",
                        credit_amount=net_cash_bank, debit_amount=0.0, reference_no=bank_ref,
                        party_name=vendor["vendor_name"], description=f"வியாபாரி நிலுவை வரவு ({txn_no})",
                        txn_date=txn_date, created_by=staff_id, update_bank_balance=True
                    )

        txn_ins = supabase.table("mg_vendor_transactions").insert({
            "txn_no": txn_no,
            "txn_date": txn_date,
            "vendor_id": vendor_id,
            "txn_type": txn_type,
            "melting_batch_id": int(melting_batch_id) if melting_batch_id else None,
            "refining_batch_id": int(refining_batch_id) if refining_batch_id else None,
            "gross_or_bar_grams": bar_grams,
            "purity_pct": purity_pct,
            "fine_gold_grams": fine_grams,
            "rate_per_gram_100": rate_100,
            "making_charges_inr": making_chg,
            "total_amount_inr": total_amt,
            "advance_adjusted_inr": adv_adjusted,
            "net_cash_or_bank_inr": net_cash_bank,
            "payment_mode": pay_mode,
            "company_bank_id": comp_bank_id if comp_bank_id else None,
            "bank_ref_no": bank_ref,
            "remarks": remarks,
            "created_by": staff_id
        }).execute()

        new_txn_id = txn_ins.data[0]["id"] if txn_ins.data else None

        if txn_type in ["ORNAMENT_PURCHASE_GOLD", "ORNAMENT_PURCHASE_CASH"]:
            for o in (data.get("ornaments") or []):
                tag_no = _next_seq_code("mg_retail_ornament_stock", "tag_no", "HQ/STK/")
                supabase.table("mg_retail_ornament_stock").insert({
                    "tag_no": tag_no,
                    "vendor_txn_id": new_txn_id,
                    "vendor_id": vendor_id,
                    "item_type": str(o.get("item_type") or "Gold Ornament").strip(),
                    "quantity": int(o.get("quantity") or 1),
                    "gross_weight": float(o.get("gross_weight") or 0),
                    "net_weight": float(o.get("net_weight") or 0),
                    "purity": str(o.get("purity") or "916").upper(),
                    "making_charge_pct": float(o.get("making_charge_pct") or 0),
                    "making_charge_inr": float(o.get("making_charge_inr") or 0),
                    "selling_rate_per_gram": float(o.get("selling_rate_per_gram") or 0),
                    "item_photo_url": o.get("item_photo_url"),
                    "stock_status": "AT_HQ_STOCK"
                }).execute()

        supabase.table("mg_bullion_vendors").update({
            "cash_balance": cur_cash_bal,
            "gold_balance_grams": cur_gold_bal
        }).eq("id", vendor_id).execute()

        return {
            "status": "success",
            "message": f"✅ பரிவர்த்தனை ({txn_no}) வெற்றிகரமாகப் பதியப்பட்டது!",
            "txn_no": txn_no,
            "updated_cash_balance": cur_cash_bal,
            "updated_gold_balance_grams": cur_gold_bal
        }
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"வியாபாரி பரிவர்த்தனைப் பிழை: {str(e)}")


# ------------------------------------------------------------------------------
# 6. HQ புதிய நகை கையிருப்பை கிளைக்கு விற்பனைக்காக ஒதுக்குதல்
# ------------------------------------------------------------------------------
@app.post("/api/hq/bullion/allocate-retail-stock")
def allocate_hq_retail_stock_to_branch(data: dict):
    try:
        stock_id = int(data.get("stock_id") or 0)
        branch_id = int(data.get("allocated_branch_id") or 0)
        sell_rate = float(data.get("selling_rate_per_gram") or 0)
        mc_inr = float(data.get("making_charge_inr") or 0)

        if not stock_id or not branch_id or sell_rate <= 0:
            raise HTTPException(status_code=400, detail="நகை, கிளை மற்றும் விற்பனை கிராம் விலையை உள்ளிடவும்.")

        stk_res = supabase.table("mg_retail_ornament_stock").select("*").eq("id", stock_id).execute()
        if not stk_res.data:
            raise HTTPException(status_code=404, detail="நகை இருப்பு கிடைக்கவில்லை.")
        stk = stk_res.data[0]

        supabase.table("mg_gold_purchase_items").insert({
            "purchase_id": None,
            "item_tag_no": stk["tag_no"],
            "item_type": stk["item_type"],
            "quantity": int(stk.get("quantity") or 1),
            "gross_weight": float(stk.get("gross_weight") or 0),
            "net_weight": float(stk.get("net_weight") or 0),
            "purity": stk.get("purity") or "916",
            "rate_per_gram": sell_rate,
            "item_amount": round(float(stk.get("net_weight") or 0) * sell_rate, 2),
            "item_photo_url": stk.get("item_photo_url"),
            "stock_status": "ALLOCATED_FOR_SALE",
            "allocated_branch_id": branch_id,
            "selling_rate_per_gram": sell_rate,
            "making_charge": mc_inr,
            "gst_percent": 3.0
        }).execute()

        supabase.table("mg_retail_ornament_stock").update({
            "stock_status": "ALLOCATED_FOR_SALE",
            "allocated_branch_id": branch_id,
            "selling_rate_per_gram": sell_rate,
            "making_charge_inr": mc_inr
        }).eq("id", stock_id).execute()

        return {"status": "success", "message": f"✅ நகை ({stk['tag_no']}) கிளை விற்பனைக்காக ஒதுக்கப்பட்டது!"}
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"ஒதுக்கீட்டுப் பிழை: {str(e)}")

# ==============================================================================
# 🎯 ENTERPRISE CRM & LEAD CONVERSION ENGINE (SHARED QUEUE + BRANCH FLOATING HUB)
# ==============================================================================

def _write_crm_log(lead_id: int, action_type: str, stage_after: str, staff_id: Optional[int] = None, branch_id: Optional[int] = None, notes: str = ""):
    try:
        supabase.table("mg_crm_lead_logs").insert({
            "lead_id": lead_id,
            "action_type": action_type,
            "stage_after": stage_after,
            "staff_id": staff_id,
            "branch_id": branch_id,
            "notes": notes
        }).execute()
    except Exception as e:
        print("CRM log note:", e)


# 1. மொத்தமாக எக்ஸல் / CSV தரவுகளைப் பதிவேற்றுதல் (Bulk Upload - பொது வரிசை)
@app.post("/api/crm/bulk-upload")
def crm_bulk_upload_leads(data: dict):
    try:
        rows = data.get("leads") or []
        batch_tag = str(data.get("batch_tag") or f"BATCH-{datetime.now(IST).strftime('%d%b%Y')}").strip()
        staff_id = int(data.get("staff_id") or 1)

        if not rows:
            raise HTTPException(status_code=400, detail="பதிவேற்ற வேண்டிய வாடிக்கையாளர் பட்டியல் காலியாக உள்ளது.")

        existing_res = supabase.table("mg_crm_leads").select("mobile").execute().data or []
        existing_mobiles = {re.sub(r"\D", "", str(x.get("mobile") or ""))[-10:] for x in existing_res if x.get("mobile")}

        inserted_count = 0
        duplicate_count = 0
        invalid_count = 0

        cur_all = supabase.table("mg_crm_leads").select("id").execute().data or []
        seq_base = len(cur_all) + 1

        to_insert = []
        for idx, r in enumerate(rows):
            raw_mob = re.sub(r"\D", "", str(r.get("mobile") or ""))
            mob10 = raw_mob[-10:] if len(raw_mob) >= 10 else ""
            if len(mob10) != 10:
                invalid_count += 1
                continue
            if mob10 in existing_mobiles:
                duplicate_count += 1
                continue

            existing_mobiles.add(mob10)
            c_name = str(r.get("customer_name") or "வாடிக்கையாளர்").strip() or "வாடிக்கையாளர்"
            area = str(r.get("area_or_city") or "").strip() or None
            source = str(r.get("lead_source") or "MARKETING").strip().upper()
            prod = str(r.get("product_interest") or "GOLD_LOAN").strip().upper()
            rem = str(r.get("remarks") or "").strip() or None

            lead_code = f"LD/{datetime.now(IST).strftime('%y%m')}/{seq_base + inserted_count:05d}"
            to_insert.append({
                "lead_code": lead_code,
                "customer_name": c_name,
                "mobile": mob10,
                "area_or_city": area,
                "lead_source": source,
                "product_interest": prod,
                "batch_tag": batch_tag,
                "remarks": rem,
                "lead_stage": "UNASSIGNED_QUEUE",
                "created_by": staff_id
            })
            inserted_count += 1

        if to_insert:
            for chunk_i in range(0, len(to_insert), 200):
                supabase.table("mg_crm_leads").insert(to_insert[chunk_i:chunk_i + 200]).execute()

        return {
            "status": "success",
            "message": f"✅ பதிவேற்றம் முடிந்தது! புதிதாகச் சேர்ந்தவை: {inserted_count} | ஏற்கனவே இருந்தவை (Duplicate): {duplicate_count} | தவறான எண்கள்: {invalid_count}",
            "inserted": inserted_count,
            "duplicates": duplicate_count,
            "invalid": invalid_count
        }
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"CRM பதிவேற்றப் பிழை: {str(e)}")


# 2. டெலிகாலர் 1-by-1 அடுத்த எண்ணை எடுத்தல் (Shared Queue - யாருக்கும் முன்கூட்டியே ஒதுக்கப்படாதது)
@app.post("/api/crm/telecaller/next-lead")
def crm_telecaller_get_next_lead(data: dict):
    try:
        telecaller_id = int(data.get("telecaller_id") or 0)
        if not telecaller_id:
            raise HTTPException(status_code=400, detail="டெலிகாலர் விபரம் இல்லை.")

        # A. ஏற்கனவே இந்த டெலிகாலருக்கு Lock ஆகி இன்னும் முடிக்கப்படாமல் இருக்கும் எண் இருந்தால் அதையே முதலில் தருதல்
        locked_res = (
            supabase.table("mg_crm_leads")
            .select("*")
            .eq("lead_stage", "LOCKED_BY_TELECALLER")
            .eq("locked_by_telecaller_id", telecaller_id)
            .order("id", desc=False)
            .limit(1)
            .execute()
            .data or []
        )
        if locked_res:
            return {"status": "success", "lead": locked_res[0], "queue_type": "ACTIVE_LOCKED"}

        # B. Follow-up நேரம் வந்த அழைப்புகள் இருந்தால் முன்னுரிமை தருதல்
        now_iso = datetime.now(IST).isoformat()
        fup_res = (
            supabase.table("mg_crm_leads")
            .select("*")
            .eq("lead_stage", "FOLLOW_UP")
            .lte("next_followup_at", now_iso)
            .order("next_followup_at", desc=False)
            .limit(1)
            .execute()
            .data or []
        )
        if fup_res:
            lead = fup_res[0]
            supabase.table("mg_crm_leads").update({
                "lead_stage": "LOCKED_BY_TELECALLER",
                "locked_by_telecaller_id": telecaller_id,
                "locked_at": now_iso
            }).eq("id", lead["id"]).execute()
            lead["lead_stage"] = "LOCKED_BY_TELECALLER"
            return {"status": "success", "lead": lead, "queue_type": "FOLLOW_UP_DUE"}

        # C. பொது வரிசையிலிருந்து (UNASSIGNED_QUEUE) அடுத்த புதிய எண்ணை எடுத்து இந்த டெலிகாலருக்கு Lock செய்தல்
        next_res = (
            supabase.table("mg_crm_leads")
            .select("*")
            .eq("lead_stage", "UNASSIGNED_QUEUE")
            .order("id", desc=False)
            .limit(1)
            .execute()
            .data or []
        )
        if not next_res:
            return {"status": "empty", "message": "🎉 தற்போதைய வரிசையில் உள்ள அனைத்து எண்களும் பேசி முடிக்கப்பட்டுவிட்டன!"}

        lead = next_res[0]
        supabase.table("mg_crm_leads").update({
            "lead_stage": "LOCKED_BY_TELECALLER",
            "locked_by_telecaller_id": telecaller_id,
            "locked_at": now_iso
        }).eq("id", lead["id"]).execute()

        lead["lead_stage"] = "LOCKED_BY_TELECALLER"
        return {"status": "success", "lead": lead, "queue_type": "NEW_QUEUE"}
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"அடுத்த எண் பெறுவதில் பிழை: {str(e)}")


# 3. டெலிகாலர் பேசிய விபரத்தைப் பதிவு செய்தல் & Hot Lead எனில் குறிப்பிட்ட கிளைக்கு அனுப்புதல்
@app.post("/api/crm/telecaller/update-call")
def crm_telecaller_update_call(data: dict):
    try:
        lead_id = int(data.get("lead_id") or 0)
        telecaller_id = int(data.get("telecaller_id") or 0)
        outcome = str(data.get("outcome") or "").strip().upper() # HOT_LEAD | FOLLOW_UP | NOT_INTERESTED | NO_RESPONSE
        product_interest = str(data.get("product_interest") or "GOLD_LOAN").strip().upper()
        assigned_branch_id = int(data.get("assigned_branch_id") or 0)
        notes = str(data.get("notes") or "").strip()
        followup_hours = float(data.get("followup_hours") or 24)

        if not lead_id or not outcome:
            raise HTTPException(status_code=400, detail="லீடு மற்றும் அழைப்பு முடிவைத் தேர்வு செய்யவும்.")

        upd = {
            "telecaller_id": telecaller_id,
            "telecaller_notes": notes,
            "product_interest": product_interest,
            "locked_by_telecaller_id": None,
            "locked_at": None
        }

        if outcome == "HOT_LEAD":
            if not assigned_branch_id:
                raise HTTPException(status_code=400, detail="Hot Lead-ஐ எந்தக் கிளைக்கு அனுப்ப வேண்டும் என்பதைத் தேர்வு செய்யவும்!")
            upd["lead_stage"] = "ASSIGNED_TO_BRANCH"
            upd["assigned_branch_id"] = assigned_branch_id
            upd["assigned_by_staff_id"] = telecaller_id
            upd["assigned_at"] = datetime.now(IST).isoformat()
        elif outcome == "FOLLOW_UP":
            upd["lead_stage"] = "FOLLOW_UP"
            upd["next_followup_at"] = (datetime.now(IST) + timedelta(hours=followup_hours)).isoformat()
        else:
            upd["lead_stage"] = "CLOSED_LOST"
            upd["closed_at"] = datetime.now(IST).isoformat()

        supabase.table("mg_crm_leads").update(upd).eq("id", lead_id).execute()
        _write_crm_log(
            lead_id=lead_id,
            action_type=f"TELECALLER_{outcome}",
            stage_after=upd["lead_stage"],
            staff_id=telecaller_id,
            branch_id=assigned_branch_id if assigned_branch_id else None,
            notes=f"[{product_interest}] {notes}"
        )

        return {"status": "success", "message": "✅ அழைப்பு விவரம் சேமிக்கப்பட்டது! அடுத்த எண் தயாராகிறது..."}
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"அழைப்புப் பதிவுப் பிழை: {str(e)}")


# 4. நேரடி உள்வரும் கால் பதிவு (Inbound Call) OR கிளை-க்கு-கிளை லீடு உருவாக்கம் & ஒதுக்கீடு
@app.post("/api/crm/create-and-assign")
def crm_create_and_assign_lead(data: dict):
    try:
        c_name = str(data.get("customer_name") or "").strip()
        raw_mob = re.sub(r"\D", "", str(data.get("mobile") or ""))
        mob10 = raw_mob[-10:] if len(raw_mob) >= 10 else ""
        area = str(data.get("area_or_city") or "").strip() or None
        source = str(data.get("lead_source") or "INBOUND_CALL").strip().upper()
        product_interest = str(data.get("product_interest") or "GOLD_LOAN").strip().upper()
        assigned_branch_id = int(data.get("assigned_branch_id") or 0)
        notes = str(data.get("notes") or "").strip()
        staff_id = int(data.get("staff_id") or 1)

        if not c_name or len(mob10) != 10 or not assigned_branch_id:
            raise HTTPException(status_code=400, detail="வாடிக்கையாளர் பெயர், 10 இலக்க மொபைல் எண் மற்றும் ஒதுக்க வேண்டிய கிளை அவசியம்.")

        cur_all = supabase.table("mg_crm_leads").select("id").execute().data or []
        lead_code = f"LD/{datetime.now(IST).strftime('%y%m')}/{len(cur_all) + 1:05d}"

        ins = supabase.table("mg_crm_leads").insert({
            "lead_code": lead_code,
            "customer_name": c_name,
            "mobile": mob10,
            "area_or_city": area,
            "lead_source": source,
            "product_interest": product_interest,
            "lead_stage": "ASSIGNED_TO_BRANCH",
            "telecaller_id": staff_id,
            "telecaller_notes": notes,
            "assigned_branch_id": assigned_branch_id,
            "assigned_by_staff_id": staff_id,
            "assigned_at": datetime.now(IST).isoformat(),
            "created_by": staff_id
        }).execute()

        new_id = ins.data[0]["id"] if ins.data else None
        if new_id:
            _write_crm_log(
                lead_id=new_id,
                action_type="DIRECT_ASSIGN_TO_BRANCH",
                stage_after="ASSIGNED_TO_BRANCH",
                staff_id=staff_id,
                branch_id=assigned_branch_id,
                notes=f"[{source} | {product_interest}] {notes}"
            )

        return {"status": "success", "message": f"✅ லீடு ({lead_code}) குறிப்பிட்ட கிளைக்கு உடனடியாக அனுப்பப்பட்டது!"}
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"லீடு ஒதுக்கீட்டுப் பிழை: {str(e)}")


# 5. கிளைக்கு வந்த லீடுகளைப் பெறுதல் (மிதக்கும் துடிப்புச் சாரளத்திற்கு - Floating Pulsing Widget)
@app.get("/api/crm/branch/{branch_id}/leads")
def get_branch_assigned_crm_leads(branch_id: int):
    try:
        res = (
            supabase.table("mg_crm_leads")
            .select("*")
            .eq("assigned_branch_id", branch_id)
            .in_("lead_stage", ["ASSIGNED_TO_BRANCH", "CONVERTED", "CLOSED_LOST"])
            .order("id", desc=True)
            .limit(150)
            .execute()
            .data or []
        )
        pending = [x for x in res if x.get("lead_stage") == "ASSIGNED_TO_BRANCH"]
        return {"status": "success", "pending_count": len(pending), "leads": res}
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"கிளை லீடுகள் பிழை: {str(e)}")


# 6. கிளையினர் லீடை பிசினஸாக மாற்றுதல் (Converted + Business Ref No) அல்லது காரணம் பதிந்து மூடுதல்
@app.post("/api/crm/branch/update-outcome")
def crm_branch_update_lead_outcome(data: dict):
    try:
        lead_id = int(data.get("lead_id") or 0)
        staff_id = int(data.get("staff_id") or 1)
        branch_id = int(data.get("branch_id") or 0)
        action = str(data.get("action") or "").strip().upper() # CONVERTED | NOT_CONVERTED | TRANSFER_BRANCH
        biz_type = str(data.get("converted_business_type") or "").strip().upper()
        ref_no = str(data.get("converted_ref_no") or "").strip().upper()
        remarks = str(data.get("remarks") or "").strip()
        transfer_branch_id = int(data.get("transfer_branch_id") or 0)

        if not lead_id or not action:
            raise HTTPException(status_code=400, detail="லீடு மற்றும் நடவடிக்கையைத் தேர்வு செய்யவும்.")

        if action == "CONVERTED":
            if not biz_type or not ref_no:
                raise HTTPException(status_code=400, detail="பிசினஸ் வகை (GL/GP/GSS/GS) மற்றும் பிசினஸ் எண்ணை (Receipt/Loan No) கட்டாயம் உள்ளிடவும்!")
            upd = {
                "lead_stage": "CONVERTED",
                "converted_business_type": biz_type,
                "converted_ref_no": ref_no,
                "branch_action_by": staff_id,
                "branch_remarks": remarks,
                "closed_at": datetime.now(IST).isoformat()
            }
            supabase.table("mg_crm_leads").update(upd).eq("id", lead_id).execute()
            _write_crm_log(lead_id, "BRANCH_CONVERTED", "CONVERTED", staff_id, branch_id, f"{biz_type} #{ref_no} - {remarks}")
            return {"status": "success", "message": f"🎉 வாழ்த்துகள்! பிசினஸ் எண் {ref_no} உடன் லீடு வெற்றிகரமாகப் பதியப்பட்டது!"}

        elif action == "TRANSFER_BRANCH":
            if not transfer_branch_id:
                raise HTTPException(status_code=400, detail="மாற்ற வேண்டிய கிளையைத் தேர்வு செய்யவும்.")
            upd = {
                "assigned_branch_id": transfer_branch_id,
                "assigned_by_staff_id": staff_id,
                "assigned_at": datetime.now(IST).isoformat(),
                "branch_remarks": f"Transferred from Branch {branch_id}: {remarks}"
            }
            supabase.table("mg_crm_leads").update(upd).eq("id", lead_id).execute()
            _write_crm_log(lead_id, "BRANCH_TRANSFERRED", "ASSIGNED_TO_BRANCH", staff_id, transfer_branch_id, remarks)
            return {"status": "success", "message": "✅ லீடு மற்றொரு கிளைக்கு மாற்றப்பட்டது!"}

        else:
            if not remarks:
                raise HTTPException(status_code=400, detail="பிசினஸ் ஆகாததற்கான காரணத்தைத் தெளிவாகப் பதிவிடவும்.")
            upd = {
                "lead_stage": "CLOSED_LOST",
                "branch_action_by": staff_id,
                "branch_remarks": remarks,
                "closed_at": datetime.now(IST).isoformat()
            }
            supabase.table("mg_crm_leads").update(upd).eq("id", lead_id).execute()
            _write_crm_log(lead_id, "BRANCH_NOT_CONVERTED", "CLOSED_LOST", staff_id, branch_id, remarks)
            return {"status": "success", "message": "✅ காரணம் பதிவிடப்பட்டு லீடு புதுப்பிக்கப்பட்டது."}
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"கிளை லீடு அப்டேட் பிழை: {str(e)}")


# 7. அட்மின் & மேலாண்மை முழு கண்காணிப்பு டேஷ்போர்டு (Admin CRM Command Center)
@app.get("/api/crm/admin/overview")
def get_crm_admin_overview():
    try:
        leads = supabase.table("mg_crm_leads").select("*").order("id", desc=True).limit(1000).execute().data or []
        branches = supabase.table("mg_branches").select("id, branch_name, branch_code").execute().data or []
        staffs = supabase.table("mg_staff_users").select("id, full_name, username").execute().data or []

        br_map = {b["id"]: b["branch_name"] for b in branches}
        st_map = {s["id"]: (s.get("full_name") or s.get("username")) for s in staffs}

        total = len(leads)
        in_queue = sum(1 for x in leads if x.get("lead_stage") in ["UNASSIGNED_QUEUE", "LOCKED_BY_TELECALLER", "FOLLOW_UP"])
        at_branch = sum(1 for x in leads if x.get("lead_stage") == "ASSIGNED_TO_BRANCH")
        converted = sum(1 for x in leads if x.get("lead_stage") == "CONVERTED")
        lost = sum(1 for x in leads if x.get("lead_stage") == "CLOSED_LOST")

        for x in leads:
            x["assigned_branch_name"] = br_map.get(x.get("assigned_branch_id"), "-")
            x["telecaller_name"] = st_map.get(x.get("telecaller_id"), "-")

        return {
            "status": "success",
            "kpis": {
                "total_leads": total,
                "in_telecaller_queue": in_queue,
                "pending_at_branches": at_branch,
                "converted_business": converted,
                "closed_lost": lost,
                "conversion_rate_pct": round((converted / total * 100), 1) if total > 0 else 0.0
            },
            "recent_leads": leads[:250]
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"CRM அட்மின் அறிக்கை பிழை: {str(e)}")

# ==============================================================================
# 📋 ENTERPRISE BRANCH AUDIT MODULE (HQ GATE + 9-SECTION AUDIT + BRANCH SIGN-OFF)
# ==============================================================================
# 1. கிளைக்கான அடுத்த தணிக்கை தொடக்கத் தேதி (Previous To Date + 1) & அனுமதி கோருதல்
@app.get("/api/audit/branch/{branch_id}/init-info")
def get_branch_audit_init_info(branch_id: int, auditor_id: int = 0):
    try:
        # கடைசியாக முடிந்த அல்லது சமர்ப்பிக்கப்பட்ட தணிக்கையின் period_to தேதியைக் கண்டறிதல்
        prev_audits = (
            supabase.table("mg_branch_audits")
            .select("id, audit_no, period_from, period_to, hq_permission_status, check_in_time")
            .eq("branch_id", branch_id)
            .in_("hq_permission_status", ["SUBMITTED_TO_BRANCH", "BRANCH_SIGNED_OFF"])
            .order("period_to", desc=True)
            .limit(1)
            .execute()
            .data or []
        )

        suggested_from = None
        last_audit_info = None
        if prev_audits and prev_audits[0].get("period_to"):
            last_audit_info = prev_audits[0]
            try:
                last_to = datetime.strptime(str(prev_audits[0]["period_to"])[:10], "%Y-%m-%d").date()
                suggested_from = (last_to + timedelta(days=1)).strftime("%Y-%m-%d")
            except Exception:
                suggested_from = None

        # தற்போது இந்தக் கிளையில் நிலுவையில் அல்லது அனுமதியில் உள்ள தணிக்கை உள்ளதா?
        active_res = (
            supabase.table("mg_branch_audits")
            .select("*")
            .eq("branch_id", branch_id)
            .in_("hq_permission_status", ["PENDING_HQ_APPROVAL", "APPROVED_IN_PROGRESS"])
            .order("id", desc=True)
            .limit(1)
            .execute()
            .data or []
        )

        # கடைசி Day Close Denomination தானாக எடுத்தல் (mg_branch_cash_days)
        sys_denom = {}
        last_dc_date = None
        try:
            last_dc = (
                supabase.table("mg_branch_cash_days")
                .select("business_date, closing_denominations, closing_balance, status")
                .eq("branch_id", branch_id)
                .eq("status", "CLOSED")
                .order("business_date", desc=True)
                .limit(1)
                .execute()
                .data or []
            )
            if last_dc:
                dc = last_dc[0]
                last_dc_date = dc.get("business_date")
                raw_d = dc.get("closing_denominations") or {}
                if isinstance(raw_d, str):
                    try:
                        raw_d = json.loads(raw_d)
                    except Exception:
                        raw_d = {}
                if isinstance(raw_d, dict):
                    sys_denom = raw_d
        except Exception as dc_err:
            print("Day close denom fetch note:", dc_err)

        return {
            "status": "success",
            "suggested_from_date": suggested_from,
            "last_audit": last_audit_info,
            "active_session": active_res[0] if active_res else None,
            "last_day_close_date": last_dc_date,
            "system_denomination": sys_denom
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"தணிக்கை ஆரம்பத் தகவல் பிழை: {str(e)}")

# 2. தலைமையக தணிக்கை அனுமதி கோருதல் (Request HQ Audit Permission)
@app.post("/api/audit/branch/request-permission")
def request_branch_audit_permission(data: dict):
    try:
        branch_id = int(data.get("branch_id") or 0)
        auditor_id = int(data.get("auditor_id") or 0)
        audit_date = (data.get("audit_date") or datetime.now(IST).strftime("%Y-%m-%d"))[:10]
        p_from = (data.get("period_from") or audit_date)[:10]
        p_to = (data.get("period_to") or audit_date)[:10]

        if not branch_id or not auditor_id:
            raise HTTPException(status_code=400, detail="கிளை மற்றும் ஆடிட்டர் விபரம் அவசியம்.")

        st_res = supabase.table("mg_staff_users").select("id, full_name, username").eq("id", auditor_id).execute().data or []
        st = st_res[0] if st_res else {}
        aud_name = st.get("full_name") or st.get("username") or f"Auditor-{auditor_id}"
        aud_code = st.get("username") or f"EMP-{auditor_id}"

        cur_cnt = len(supabase.table("mg_branch_audits").select("id").execute().data or [])
        audit_no = f"AUD/{datetime.now(IST).strftime('%y%m')}/{cur_cnt + 1:04d}"

        ins = supabase.table("mg_branch_audits").insert({
            "audit_no": audit_no,
            "audit_date": audit_date,
            "branch_id": branch_id,
            "auditor_id": auditor_id,
            "auditor_name": aud_name,
            "auditor_emp_code": aud_code,
            "hq_permission_status": "PENDING_HQ_APPROVAL",
            "period_from": p_from,
            "period_to": p_to
        }).execute()

        return {
            "status": "success",
            "message": f"✅ தலைமையக தணிக்கை அனுமதிக் கோரிக்கை ({audit_no}) அனுப்பப்பட்டது! HQ ஒப்புதல் அளித்ததும் படிவம் திறக்கும்.",
            "audit": ins.data[0] if ins.data else {}
        }
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"அனுமதிக் கோரிக்கைப் பிழை: {str(e)}")


# 3. தலைமையகம் தணிக்கை அனுமதி அளித்தல் / நிராகரித்தல் (HQ Approve / Reject Audit Check-In)
@app.post("/api/audit/branch/{audit_id}/hq-decision")
def hq_decide_branch_audit_permission(audit_id: int, data: dict):
    try:
        decision = str(data.get("decision") or "APPROVE").upper()
        approver_id = int(data.get("approver_id") or 1)
        now_iso = datetime.now(IST).isoformat()

        if decision == "APPROVE":
            upd = {
                "hq_permission_status": "APPROVED_IN_PROGRESS",
                "hq_approved_by": approver_id,
                "hq_approved_at": now_iso,
                "check_in_time": now_iso
            }
            msg = "✅ கிளை தணிக்கைக்கு அனுமதி வழங்கப்பட்டது! Check-In நேரம் பதிவானது."
        else:
            upd = {
                "hq_permission_status": "REJECTED",
                "hq_approved_by": approver_id,
                "hq_approved_at": now_iso
            }
            msg = "❌ கிளை தணிக்கைக் கோரிக்கை நிராகரிக்கப்பட்டது."

        supabase.table("mg_branch_audits").update(upd).eq("id", audit_id).execute()
        return {"status": "success", "message": msg}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


# 4. தணிக்கை காலத்திற்கான கிளை பாக்கெட்டுகள், நடவடிக்கைகள், KYC, சொத்துக்கள் & பணியாளர்கள் தொகுப்பு
@app.get("/api/audit/branch/{branch_id}/workspace-data")
def get_branch_audit_workspace_data(branch_id: int, period_from: str, period_to: str):
    """
    ⚡ RAM-Safe Workspace Data: படங்களை ஒரே நேரத்தில் இழுக்காமல், View Link மட்டும் கொடுக்கும் API
    """
    try:
        p_from = period_from[:10]
        p_to = period_to[:10]

        # A. கிளை கையில் உள்ள நடப்பு (GL) பாக்கெட்டுகள் (படம் தவிர்த்து)
        gl_packets = (
            supabase.table("mg_gold_loans")
            .select("id, loan_no, customer_id, total_net_weight, total_gross_weight, loan_amount, status")
            .eq("branch_id", branch_id)
            .in_("status", ["ACTIVE", "OVERDUE", "NPA"])
            .order("id", desc=False)
            .execute()
            .data or []
        )
        for g in gl_packets:
            g["net_weight"] = g.get("total_net_weight") or 0
            g["gross_weight"] = g.get("total_gross_weight") or 0
            g["doc_view_link"] = f"/api/audit/single-doc/LOAN_PHOTO/{g['id']}"

        # B. கிளை கையில் உள்ள GP பாக்கெட்டுகள் (படம் தவிர்த்து)
        gp_purchases = (
            supabase.table("mg_gold_purchases")
            .select("id, gp_no, transaction_date, customer_id, total_net_weight, total_purchase_amount, status")
            .eq("branch_id", branch_id)
            .execute()
            .data or []
        )
        gp_ids = [x["id"] for x in gp_purchases]
        gp_packets = []
        if gp_ids:
            gp_packets = (
                supabase.table("mg_gold_purchase_items")
                .select("id, purchase_id, item_tag_no, item_type, quantity, gross_weight, net_weight, purity, stock_status")
                .in_("purchase_id", gp_ids)
                .eq("stock_status", "AT_BRANCH")
                .execute()
                .data or []
            )
            for gp_it in gp_packets:
                gp_it["doc_view_link"] = f"/api/audit/single-doc/GP_ITEM_PHOTO/{gp_it['id']}"

        # C. தேர்வு செய்த நாட்களில் நடந்த அனைத்து கிளை நடவடிக்கைகள் (படம் தவிர்த்து லிங்க் மட்டும்)
        txns = []
        gl_period = (
            supabase.table("mg_gold_loans")
            .select("id, loan_no, transaction_date, loan_amount, total_net_weight, status")
            .eq("branch_id", branch_id)
            .gte("transaction_date", p_from)
            .lte("transaction_date", p_to)
            .execute()
            .data or []
        )
        for g in gl_period:
            txns.append({
                "date": g.get("transaction_date"),
                "type": "GOLD_LOAN",
                "ref_no": g.get("loan_no"),
                "amount": g.get("loan_amount"),
                "details": f"Net Wt: {g.get('total_net_weight')}g | Status: {g.get('status')}",
                "doc_view_link": f"/api/audit/single-doc/LOAN_PHOTO/{g['id']}"
            })

        c_map = get_cached_customer_map()
        gp_period = [x for x in gp_purchases if p_from <= str(x.get("transaction_date") or "")[:10] <= p_to]
        for p in gp_period:
            c_name = c_map.get(p.get("customer_id"), {}).get("name", "-")
            txns.append({
                "date": p.get("transaction_date"),
                "type": "GOLD_PURCHASE",
                "ref_no": p.get("gp_no"),
                "amount": p.get("total_purchase_amount"),
                "details": f"{c_name} | Net Wt: {p.get('total_net_weight')}g",
                "doc_view_link": None
            })

        exp_period = (
            supabase.table("mg_branch_expenses")
            .select("id, transaction_date, category, amount, reason, status")
            .eq("branch_id", branch_id)
            .gte("transaction_date", p_from)
            .lte("transaction_date", p_to)
            .execute()
            .data or []
        )
        for ex in exp_period:
            txns.append({
                "date": ex.get("transaction_date"),
                "type": "EXPENSE",
                "ref_no": f"EXP-{ex.get('id')}",
                "amount": ex.get("amount"),
                "details": f"{ex.get('category')} - {ex.get('reason') or ''}",
                "doc_view_link": f"/api/audit/single-doc/EXPENSE_BILL/{ex['id']}"
            })

        txns.sort(key=lambda x: str(x.get("date") or ""))

        # D. தேர்வு செய்த நாட்களில் பதிவான புதிய வாடிக்கையாளர் KYC (படம் தவிர்த்து லிங்க் மட்டும்)
        kyc_list = (
            supabase.table("mg_customers")
            .select("id, name, mobile, id_proof_type, id_proof_no, created_at")
            .eq("branch_id", branch_id)
            .gte("created_at", f"{p_from}T00:00:00")
            .lte("created_at", f"{p_to}T23:59:59")
            .order("id", desc=False)
            .execute()
            .data or []
        )
        for k in kyc_list:
            k["full_name"] = k.get("name") or "-"
            k["customer_code"] = f"CUST-{k.get('id')}"
            k["photo_view_link"] = f"/api/audit/single-doc/KYC_PHOTO/{k['id']}"
            k["kyc_doc_view_link"] = f"/api/audit/single-doc/KYC_ID/{k['id']}"

        # E. கிளை பணியாளர்கள் பட்டியல்
        staff_list = (
            supabase.table("mg_staff_users")
            .select("id, full_name, username, role_key, is_branch_manager")
            .eq("branch_id", branch_id)
            .eq("is_active", True)
            .execute()
            .data or []
        )

        return {
            "status": "success",
            "gl_packets": gl_packets,
            "gp_packets": gp_packets,
            "period_transactions": txns,
            "period_kycs": kyc_list,
            "branch_staffs": staff_list
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"தணிக்கைத் தரவு தொகுப்புப் பிழை: {str(e)}")
        
# 5. கிளை தணிக்கை முழுப் படிவத்தையும் சமர்ப்பித்தல் (Submit Audit -> Blink on Branch Desk)
@app.post("/api/audit/branch/{audit_id}/submit")
def submit_branch_audit_report(audit_id: int, data: dict):
    try:
        aud_res = supabase.table("mg_branch_audits").select("*").eq("id", audit_id).execute().data or []
        if not aud_res:
            raise HTTPException(status_code=404, detail="தணிக்கைப் பதிவு கிடைக்கவில்லை.")
        aud = aud_res[0]

        tot_sys = float(data.get("total_system_cash") or 0)
        tot_db = float(data.get("total_daybook_cash") or 0)
        tot_man = float(data.get("total_manual_cash") or 0)
        cash_reason = str(data.get("cash_diff_reason") or "").strip()

        if (round(tot_sys, 2) != round(tot_db, 2) or round(tot_db, 2) != round(tot_man, 2)) and not cash_reason:
            raise HTTPException(status_code=400, detail="System, Daybook மற்றும் Manual பண எண்ணிக்கையில் வித்தியாசம் உள்ளது! காரணத்தைக் கட்டாயம் உள்ளிடவும்.")

        upd = {
            "hq_permission_status": "SUBMITTED_TO_BRANCH",
            "period_from": (data.get("period_from") or aud.get("period_from"))[:10],
            "period_to": (data.get("period_to") or aud.get("period_to"))[:10],
            "key_holder_movement": data.get("key_holder_movement"),
            "key_holder_actual": data.get("key_holder_actual"),
            "key_movement_remarks": data.get("key_movement_remarks"),
            "denom_system_json": data.get("denom_system_json") or {},
            "denom_daybook_json": data.get("denom_daybook_json") or {},
            "denom_manual_json": data.get("denom_manual_json") or {},
            "total_system_cash": tot_sys,
            "total_daybook_cash": tot_db,
            "total_manual_cash": tot_man,
            "cash_diff_reason": cash_reason,
            "packet_audit_json": data.get("packet_audit_json") or [],
            "tools_audit_json": data.get("tools_audit_json") or {},
            "txn_reports_json": data.get("txn_reports_json") or [],
            "kyc_reports_json": data.get("kyc_reports_json") or [],
            "assets_audit_json": data.get("assets_audit_json") or {},
            "registers_audit_json": data.get("registers_audit_json") or {},
            "files_audit_json": data.get("files_audit_json") or {},
            "overall_observations": data.get("overall_observations"),
            "branch_staff_list_json": data.get("branch_staff_list_json") or [],
            "branch_acceptance_status": "PENDING"
        }
        supabase.table("mg_branch_audits").update(upd).eq("id", audit_id).execute()

        # Admin கண்காணிப்பிற்காகக் குறைகளை (Flags) தனியாகப் பதிதல்
        flags = []
        if round(tot_sys, 2) != round(tot_man, 2) or round(tot_db, 2) != round(tot_man, 2):
            flags.append({
                "audit_id": audit_id, "audit_no": aud["audit_no"], "branch_id": aud["branch_id"],
                "flag_category": "CASH_DIFF", "ref_code": "CASH-3WAY",
                "issue_type": f"Sys:₹{tot_sys} | DB:₹{tot_db} | Phy:₹{tot_man}", "remarks": cash_reason
            })
        for pkt in (data.get("packet_audit_json") or []):
            if pkt.get("status") == "QUERY":
                flags.append({
                    "audit_id": audit_id, "audit_no": aud["audit_no"], "branch_id": aud["branch_id"],
                    "flag_category": "PACKET_QUERY", "ref_code": pkt.get("ref_no"),
                    "issue_type": pkt.get("packet_type"), "remarks": pkt.get("reason")
                })
        for tr in (data.get("txn_reports_json") or []):
            if tr.get("status") == "REPORT":
                flags.append({
                    "audit_id": audit_id, "audit_no": aud["audit_no"], "branch_id": aud["branch_id"],
                    "flag_category": "TXN_REPORT", "ref_code": tr.get("ref_no"),
                    "issue_type": tr.get("reason_type"), "remarks": tr.get("remarks")
                })
        for kr in (data.get("kyc_reports_json") or []):
            if kr.get("status") == "REPORT":
                flags.append({
                    "audit_id": audit_id, "audit_no": aud["audit_no"], "branch_id": aud["branch_id"],
                    "flag_category": "KYC_REPORT", "ref_code": kr.get("customer_code"),
                    "issue_type": "KYC_DISCREPANCY", "remarks": kr.get("remarks")
                })
        if flags:
            supabase.table("mg_branch_audit_flags").insert(flags).execute()

        return {"status": "success", "message": f"✅ தணிக்கை அறிக்கை ({aud['audit_no']}) சமர்ப்பிக்கப்பட்டது! கிளை டெஸ்கில் ஒப்புதல் சாரளம் அனுப்பப்பட்டுள்ளது."}
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"தணிக்கை சமர்ப்பிப்புப் பிழை: {str(e)}")


# 6. கிளை டெஸ்கில் தணிக்கை அறிக்கையைப் பெறுதல் & பணியாளர்கள் கருத்து பதிந்து Sign-Off செய்தல்
@app.get("/api/audit/branch/{branch_id}/pending-signoff")
def get_branch_pending_audit_signoffs(branch_id: int):
    try:
        res = (
            supabase.table("mg_branch_audits")
            .select("*")
            .eq("branch_id", branch_id)
            .in_("hq_permission_status", ["SUBMITTED_TO_BRANCH", "BRANCH_SIGNED_OFF"])
            .order("id", desc=True)
            .limit(20)
            .execute()
            .data or []
        )
        pending = [x for x in res if x.get("hq_permission_status") == "SUBMITTED_TO_BRANCH"]
        return {"status": "success", "pending_count": len(pending), "audits": res}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/api/audit/branch/{audit_id}/signoff")
def branch_signoff_audit_report(audit_id: int, data: dict):
    try:
        acc_status = str(data.get("branch_acceptance_status") or "ACCEPTED").upper()
        mgr_rem = str(data.get("branch_incharge_remarks") or "").strip()
        staff_rems = data.get("branch_staff_remarks_json") or []

        supabase.table("mg_branch_audits").update({
            "hq_permission_status": "BRANCH_SIGNED_OFF",
            "branch_acceptance_status": acc_status,
            "branch_incharge_remarks": mgr_rem,
            "branch_staff_remarks_json": staff_rems,
            "branch_signed_at": datetime.now(IST).isoformat()
        }).eq("id", audit_id).execute()

        return {"status": "success", "message": "✅ கிளை தணிக்கை ஒப்புதல் & கருத்துக்கள் வெற்றிகரமாகப் பதியப்பட்டன! இப்போது பிரிண்ட் எடுத்துக் கொள்ளலாம்."}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


# 7. அட்மின் முழு தணிக்கை கண்காணிப்பு & HQ அனுமதிப் பட்டியல் (Admin Audit Command Center)
@app.get("/api/audit/admin/overview")
def get_admin_branch_audit_overview():
    try:
        audits = (
            supabase.table("mg_branch_audits")
            .select(
                "id, audit_no, audit_date, branch_id, auditor_id, auditor_name, auditor_emp_code, "
                "hq_permission_status, period_from, period_to, check_in_time, "
                "total_system_cash, total_daybook_cash, total_manual_cash, cash_diff_reason, "
                "branch_acceptance_status, branch_signed_at, created_at"
            )
            .order("id", desc=True)
            .limit(200)
            .execute()
            .data or []
        )
        flags = supabase.table("mg_branch_audit_flags").select("*").order("id", desc=True).limit(300).execute().data or []
        branches = supabase.table("mg_branches").select("id, branch_name, branch_code").execute().data or []
        br_map = {b["id"]: b["branch_name"] for b in branches}

        for a in audits:
            a["branch_name"] = br_map.get(a.get("branch_id"), f"Branch #{a.get('branch_id')}")
        for f in flags:
            f["branch_name"] = br_map.get(f.get("branch_id"), f"Branch #{f.get('branch_id')}")

        return {
            "status": "success",
            "pending_hq_approvals": [a for a in audits if a.get("hq_permission_status") == "PENDING_HQ_APPROVAL"],
            "all_audits": audits,
            "open_flags": [f for f in flags if f.get("admin_status") == "OPEN"],
            "all_flags": flags
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

# ==============================================================================
# 🏢 ENTERPRISE AMS - ASSET MANAGEMENT SYSTEM V2 (PHOTO, BILL, BRAND/MODEL/SERIAL & 5-TYPE APPROVAL)
# ==============================================================================

# 1. புதிய சொத்து பதிவு (தனித்தனி Brand, Model, Serial No + Asset Photo & Bill Image)
@app.post("/api/assets/create")
def create_fixed_asset_v2(data: dict):
    try:
        branch_id = int(data.get("branch_id") or 0)
        cat_code = str(data.get("category_code") or "ITE").strip().upper()
        asset_name = str(data.get("asset_name") or "").strip()
        brand = str(data.get("brand") or "").strip() or None
        model = str(data.get("model") or "").strip() or None
        serial_no = str(data.get("serial_no") or "").strip() or None
        p_date = (data.get("purchase_date") or "").strip()[:10] or None
        p_cost = float(data.get("purchase_cost") or 0)
        ren_date = (data.get("warranty_or_renewal_date") or "").strip()[:10] or None
        cond = str(data.get("asset_condition") or "WORKING").strip().upper()
        photo_url = str(data.get("photo_url") or "").strip() or None
        bill_url = str(data.get("bill_url") or "").strip() or None
        remarks = str(data.get("remarks") or "").strip() or None
        staff_id = int(data.get("staff_id") or 1)

        if not branch_id or not asset_name:
            raise HTTPException(status_code=400, detail="கிளை மற்றும் சொத்தின் பெயர் அவசியம்.")

        br_res = supabase.table("mg_branches").select("branch_code, branch_name").eq("id", branch_id).execute().data or []
        br_code = (br_res[0].get("branch_code") if br_res else f"BR{branch_id}").strip().upper()

        existing = (
            supabase.table("mg_fixed_assets")
            .select("id")
            .eq("branch_id", branch_id)
            .eq("category_code", cat_code)
            .execute()
            .data or []
        )
        seq = len(existing) + 1
        asset_tag = f"MG-{br_code}-{cat_code}-{seq:03d}"
        combined_bm = " | ".join([x for x in [brand, model, serial_no] if x]) or None

        ins = supabase.table("mg_fixed_assets").insert({
            "asset_tag": asset_tag,
            "branch_id": branch_id,
            "category_code": cat_code,
            "asset_name": asset_name,
            "brand": brand,
            "model": model,
            "brand_model": combined_bm,
            "serial_no": serial_no,
            "purchase_date": p_date,
            "purchase_cost": p_cost,
            "warranty_or_renewal_date": ren_date,
            "asset_condition": cond,
            "approval_status": "APPROVED",
            "photo_url": photo_url,
            "bill_url": bill_url,
            "remarks": remarks,
            "created_by": staff_id
        }).execute()

        return {
            "status": "success",
            "message": f"✅ சொத்து வெற்றிகரமாகப் பதிவு செய்யப்பட்டது! Asset Tag ID: {asset_tag}",
            "asset": ins.data[0] if ins.data else {}
        }
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"சொத்து பதிவுப் பிழை: {str(e)}")


# 2. சொத்துக்கள் பட்டியல், 30-நாள் Renewal எச்சரிக்கைகள் & நிலுவைக் கோரிக்கைகள்
@app.get("/api/assets/list")
def list_fixed_assets_v2(branch_id: int = 0):
    try:
        q = supabase.table("mg_fixed_assets").select("*").order("id", desc=True)
        if branch_id:
            q = q.eq("branch_id", branch_id)
        assets = q.limit(1000).execute().data or []

        branches = supabase.table("mg_branches").select("id, branch_name, branch_code").execute().data or []
        br_map = {b["id"]: b["branch_name"] for b in branches}

        today_dt = datetime.now(IST).date()
        due_30_dt = today_dt + timedelta(days=30)
        renewal_alerts = 0

        for a in assets:
            a["branch_name"] = br_map.get(a.get("branch_id"), f"Branch #{a.get('branch_id')}")
            r_str = str(a.get("warranty_or_renewal_date") or "")[:10]
            if r_str:
                try:
                    rd = datetime.strptime(r_str, "%Y-%m-%d").date()
                    if rd <= due_30_dt:
                        renewal_alerts += 1
                        a["renewal_due_soon"] = True
                except Exception:
                    pass

        mov_q = supabase.table("mg_asset_movements").select("*").eq("status", "PENDING_APPROVAL").order("id", desc=True)
        if branch_id:
            mov_q = mov_q.eq("from_branch_id", branch_id)
        movs = mov_q.execute().data or []

        for m in movs:
            m["from_branch_name"] = br_map.get(m.get("from_branch_id"), "-")
            m["to_branch_name"] = br_map.get(m.get("to_branch_id"), "-")

        return {
            "status": "success",
            "summary": {
                "total_count": len(assets),
                "working_count": sum(1 for x in assets if x.get("asset_condition") == "WORKING"),
                "issue_count": sum(1 for x in assets if x.get("asset_condition") in ["UNDER_REPAIR", "NON_WORKING", "DAMAGED"]),
                "renewal_alerts": renewal_alerts,
                "total_value": round(sum(float(x.get("purchase_cost") or 0) for x in assets), 2)
            },
            "assets": assets,
            "pending_movements": movs
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"சொத்துக்கள் பட்டியல் பிழை: {str(e)}")


# 3. 5 வகை கோரிக்கைகள் (REPAIR | NON_WORKING | DAMAGED | TRANSFER | SCRAP) & HQ ஒப்புதல்
@app.post("/api/assets/movement/request")
def request_asset_movement_v2(data: dict):
    try:
        asset_id = int(data.get("asset_id") or 0)
        m_type = str(data.get("movement_type") or "REPAIR").strip().upper()
        to_br = int(data.get("to_branch_id") or 0)
        reason = str(data.get("reason") or "").strip()
        staff_id = int(data.get("staff_id") or 1)

        a_res = supabase.table("mg_fixed_assets").select("*").eq("id", asset_id).execute().data or []
        if not a_res:
            raise HTTPException(status_code=404, detail="சொத்து விபரம் கிடைக்கவில்லை.")
        asset = a_res[0]

        if m_type == "TRANSFER" and not to_br:
            raise HTTPException(status_code=400, detail="மாற்ற வேண்டிய கிளையைத் தேர்வு செய்யவும்.")
        if not reason:
            raise HTTPException(status_code=400, detail="கோரிக்கைக்கான காரணத்தைக் கட்டாயம் உள்ளிடவும்.")

        supabase.table("mg_asset_movements").insert({
            "asset_id": asset_id,
            "asset_tag": asset["asset_tag"],
            "movement_type": m_type,
            "from_branch_id": asset["branch_id"],
            "to_branch_id": to_br if m_type == "TRANSFER" else None,
            "reason": reason,
            "status": "PENDING_APPROVAL",
            "requested_by": staff_id
        }).execute()

        return {"status": "success", "message": f"✅ {asset['asset_tag']} ({m_type}) கோரிக்கை HQ ஒப்புதலுக்கு அனுப்பப்பட்டது!"}
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/api/assets/movement/{mov_id}/decide")
def decide_asset_movement_v2(mov_id: int, data: dict):
    try:
        decision = str(data.get("decision") or "APPROVE").upper()
        approver_id = int(data.get("approver_id") or 1)

        m_res = supabase.table("mg_asset_movements").select("*").eq("id", mov_id).execute().data or []
        if not m_res:
            raise HTTPException(status_code=404, detail="கோரிக்கை கிடைக்கவில்லை.")
        mov = m_res[0]

        if decision == "APPROVE":
            mt = mov["movement_type"]
            if mt == "TRANSFER" and mov.get("to_branch_id"):
                supabase.table("mg_fixed_assets").update({"branch_id": mov["to_branch_id"]}).eq("id", mov["asset_id"]).execute()
            elif mt == "SCRAP":
                supabase.table("mg_fixed_assets").update({"asset_condition": "SCRAPPED"}).eq("id", mov["asset_id"]).execute()
            elif mt == "REPAIR":
                supabase.table("mg_fixed_assets").update({"asset_condition": "UNDER_REPAIR"}).eq("id", mov["asset_id"]).execute()
            elif mt == "NON_WORKING":
                supabase.table("mg_fixed_assets").update({"asset_condition": "NON_WORKING"}).eq("id", mov["asset_id"]).execute()
            elif mt == "DAMAGED":
                supabase.table("mg_fixed_assets").update({"asset_condition": "DAMAGED"}).eq("id", mov["asset_id"]).execute()

            supabase.table("mg_asset_movements").update({
                "status": "APPROVED", "approved_by": approver_id, "approved_at": datetime.now(IST).isoformat()
            }).eq("id", mov_id).execute()
            return {"status": "success", "message": f"✅ {mov['asset_tag']} ({mt}) கோரிக்கைக்கு HQ அனுமதி அளிக்கப்பட்டது!"}
        else:
            supabase.table("mg_asset_movements").update({
                "status": "REJECTED", "approved_by": approver_id, "approved_at": datetime.now(IST).isoformat()
            }).eq("id", mov_id).execute()
            return {"status": "success", "message": "❌ கோரிக்கை நிராகரிக்கப்பட்டது."}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

# ==============================================================================
# 🛡️ ENTERPRISE RMS - GOLD LOAN RISK MANAGEMENT SYSTEM (REAL-TIME LTV & 10-STAGE ENGINE)
# ==============================================================================

def _purity_to_factor(purity_str: str) -> float:
    p = str(purity_str or "22CT").strip().upper()
    if "24" in p or "999" in p or "100" in p:
        return 1.00
    if "20" in p or "833" in p:
        return 20.0 / 22.0
    if "18" in p or "750" in p:
        return 18.0 / 22.0
    return 1.00  # 22CT / 916 சந்தை விலைக்கு 100% இணை


def _resolve_due_days_stage(due_days: int, reminder_days: int, slabs: list, active_slab_idx: int) -> str:
    # 1. Reminder Days வரை -> ZERO_BUCKET
    if due_days <= reminder_days:
        return "ZERO_BUCKET"

    slab1_to = int(slabs[0].get("to_days") or slabs[0].get("max_days") or 9999) if len(slabs) >= 1 else 9999
    slab2_to = int(slabs[1].get("to_days") or slabs[1].get("max_days") or 9999) if len(slabs) >= 2 else 9999

    # 2. Reminder Days முதல் 1-வது வட்டி ஸ்லேப் வரை -> 1ST_CALL
    if due_days <= slab1_to:
        return "1ST_CALL"

    # 3. 1-வது வட்டி ஸ்லேப் முடிந்தது முதல் 2-வது வட்டி ஸ்லேப் முடியும் வரை -> 2ND_CALL
    if len(slabs) >= 2 and due_days <= slab2_to:
        return "2ND_CALL"

    # 4. 2-வது ஸ்லேப்பிற்கு மேல் (LTV கருத்தில் கொள்ளாமல் ஸ்லேப் வரிசையின் அடிப்படையில்)
    eff_idx = active_slab_idx if active_slab_idx >= 3 else 3
    if eff_idx == 3:
        return "INTEREST_REMINDER"
    if eff_idx == 4:
        return "AUCTION_REMINDER"
    return "READY_FOR_AUCTION"

def _fetch_all_rows_paginated(table_name: str, select_cols: str = "*", eq_filters: dict = None, order_col: str = "id", desc: bool = False):
    all_rows = []
    step = 1000
    offset = 0
    while True:
        q = supabase.table(table_name).select(select_cols)
        if eq_filters:
            for k, v in eq_filters.items():
                q = q.eq(k, v)
        res = q.order(order_col, desc=desc).range(offset, offset + step - 1).execute()
        chunk = res.data or []
        all_rows.extend(chunk)
        if len(chunk) < step:
            break
        offset += step
    return all_rows


def _compute_rms_stage_with_hold_and_auction(ctrl: dict, today_dt, ltv_pct: float, due_days: int, tenure_days: int, reminder_days: int, slabs: list, active_slab_idx: int) -> str:
    if ctrl.get("current_stage") == "AUCTIONED":
        return "AUCTIONED"

    # 1. Auction Hold (அனுமதிக்கப்பட்ட தேதி வரை AUCTION_HOLD; தேதி முடிந்தபின் இயல்பான நிலைக்குச் செல்லும்)
    if ctrl.get("hold_status") == "APPROVED" and ctrl.get("hold_until_date"):
        try:
            h_end = datetime.strptime(str(ctrl["hold_until_date"])[:10], "%Y-%m-%d").date()
            if today_dt <= h_end:
                return "AUCTION_HOLD"
        except Exception:
            pass

    # 2. ஏலத் தேதி (scheduled_auction_date) பதியப்பட்டிருந்தால்:
    #    இன்றைய தேதிக்குப் பின்பு (> today) எனில் READY_FOR_AUCTION;
    #    இன்றைய தேதி அல்லது குறைவாக (<= today) எனில் AUCTION
    auct_raw = str(ctrl.get("scheduled_auction_date") or "").strip()[:10]
    if auct_raw:
        try:
            auct_dt = datetime.strptime(auct_raw, "%Y-%m-%d").date()
            return "AUCTION" if auct_dt <= today_dt else "READY_FOR_AUCTION"
        except Exception:
            return "AUCTION"

    if ctrl.get("current_stage") == "AUCTION":
        return "AUCTION"
    if ctrl.get("is_low_purity"):
        return "RISK_PACKET"
    if ltv_pct > 95.0:
        return "MARGIN_CALL"
    if ctrl.get("final_notice_sent_date") or due_days >= tenure_days:
        return "READY_FOR_AUCTION"

    return _resolve_due_days_stage(due_days, reminder_days, slabs, active_slab_idx)


_RMS_PORTFOLIO_CACHE = {}
_RMS_CACHE_TTL_SECONDS = 45


def _clear_rms_portfolio_cache():
    _RMS_PORTFOLIO_CACHE.clear()


@app.get("/api/rms/portfolio")
def get_rms_live_portfolio(branch_id: int = 0, rate_drop_per_gram: float = 0.0, force_refresh: int = 0, include_auctioned: int = 1):
    try:
        inc_auc = 1 if int(include_auctioned or 0) == 1 else 0
        cache_key = (int(branch_id or 0), round(float(rate_drop_per_gram or 0.0), 2), inc_auc)
        now_ts = time.time()
        if not force_refresh and cache_key in _RMS_PORTFOLIO_CACHE:
            cached_ts, cached_payload = _RMS_PORTFOLIO_CACHE[cache_key]
            if (now_ts - cached_ts) < _RMS_CACHE_TTL_SECONDS:
                return cached_payload

        today_dt = datetime.now(IST).date()
        today_str = str(today_dt)
        drop_val = float(rate_drop_per_gram or 0.0)

        def load_purity():
            try:
                return supabase.table("mg_gold_purity_rates").select("purity_code, rate_per_gram, is_active").execute().data or []
            except Exception:
                return []

        def load_branches():
            return supabase.table("mg_branches").select("id, branch_name, branch_code").order("id", desc=False).execute().data or []

        def load_schemes():
            return supabase.table("mg_loan_schemes").select("scheme_name, interest_slabs, min_interest_days, reminder_days, tenure_months").execute().data or []

        def load_loans():
            flt = {"status": "ACTIVE"}
            if branch_id and int(branch_id) > 0:
                flt["branch_id"] = int(branch_id)
            cols = "id, loan_no, branch_id, customer_id, scheme_name, status, transaction_date, last_interest_paid_date, loan_amount, outstanding_principal, total_net_weight"
            active_rows = _fetch_all_rows_paginated("mg_gold_loans", cols, eq_filters=flt, order_col="id", desc=True)
            if inc_auc == 1:
                flt_auc = {"status": "AUCTIONED"}
                if branch_id and int(branch_id) > 0:
                    flt_auc["branch_id"] = int(branch_id)
                auc_rows = _fetch_all_rows_paginated("mg_gold_loans", cols, eq_filters=flt_auc, order_col="id", desc=True)
                return active_rows + auc_rows
            return active_rows

        def load_ctrls():
            try:
                return _fetch_all_rows_paginated("mg_rms_loan_controls", "*", order_col="id", desc=False)
            except Exception:
                return []

        with ThreadPoolExecutor(max_workers=5) as ex:
            f_pur = ex.submit(load_purity)
            f_br = ex.submit(load_branches)
            f_sch = ex.submit(load_schemes)
            f_ln = ex.submit(load_loans)
            f_ct = ex.submit(load_ctrls)

            purity_rates_rows = f_pur.result()
            branches = f_br.result()
            schemes = f_sch.result()
            loans = f_ln.result()
            ctrls = f_ct.result()

        # கட்டம் 2: நடப்பு (ACTIVE) கடன்களுக்குத் தேவையான வாடிக்கையாளர்கள் & நகை உருப்படிகளை மட்டும் இழுத்தல்!
        active_loan_ids = [ln["id"] for ln in loans if ln.get("id")]
        active_cust_ids = list({ln["customer_id"] for ln in loans if ln.get("customer_id")})

        def load_needed_customers():
            if not active_cust_ids:
                return []
            out_c = []
            for i in range(0, len(active_cust_ids), 500):
                chunk_ids = active_cust_ids[i:i + 500]
                res = supabase.table("mg_customers").select("id, name, mobile, address, guardian_name, relation_type, nominee_name, nominee_relation").in_("id", chunk_ids).execute().data or []
                out_c.extend(res)
            return out_c

        def load_needed_items():
            if not active_loan_ids:
                return []
            out_i = []
            cols = "id, loan_id, item_type, item_count, gross_weight, net_weight, purity, audited_net_weight, audited_purity, item_remarks"
            for i in range(0, len(active_loan_ids), 400):
                chunk_ids = active_loan_ids[i:i + 400]
                res = supabase.table("mg_gold_loan_items").select(cols).in_("loan_id", chunk_ids).execute().data or []
                out_i.extend(res)
            return out_i

        with ThreadPoolExecutor(max_workers=2) as ex2:
            custs = ex2.submit(load_needed_customers).result()
            all_items = ex2.submit(load_needed_items).result()

        # தங்க விலை வரைபடம்
        purity_rate_map = {}
        rate_916 = 0.0
        rate_22ct = 0.0
        for pr in purity_rates_rows:
            if pr.get("is_active") is False:
                continue
            p_code = str(pr.get("purity_code") or "").strip().upper()
            r_val = float(pr.get("rate_per_gram") or 0)
            if p_code and r_val > 0:
                purity_rate_map[p_code] = r_val
                if p_code == "916" and rate_916 == 0.0:
                    rate_916 = r_val
                elif p_code in ["22CT", "22K"] and rate_22ct == 0.0:
                    rate_22ct = r_val

        base_22ct_rate = rate_916 if rate_916 > 0 else (rate_22ct if rate_22ct > 0 else 7200.0)
        if rate_916 > 0 and "916" not in purity_rate_map:
            purity_rate_map["916"] = rate_916
        if rate_22ct > 0 and "22CT" not in purity_rate_map:
            purity_rate_map["22CT"] = rate_22ct
        sim_rate = max(base_22ct_rate - drop_val, 100.0)

        br_map = {}
        br_summary = {}
        for b in branches:
            bid_val = b["id"]
            bname_val = b.get("branch_name", f"Branch #{bid_val}")
            br_map[bid_val] = bname_val
            if not branch_id or int(branch_id) == int(bid_val):
                br_summary[bid_val] = {
                    "branch_id": bid_val,
                    "branch_name": bname_val,
                    "branch_code": b.get("branch_code", ""),
                    "loan_count": 0,
                    "total_dues": 0.0,
                    "total_market_val": 0.0,
                    "total_melt_val": 0.0,
                    "critical_count": 0,
                    "high_risk_count": 0,
                    "risk_packet_count": 0
                }

        cust_map = {c["id"]: c for c in custs}
        sch_map = {s.get("scheme_name"): s for s in schemes}
        items_by_loan = {}
        for it in all_items:
            items_by_loan.setdefault(it.get("loan_id"), []).append(it)

        ctrl_map = {c["loan_id"]: c for c in ctrls}

        # காலாவதியான Auction Hold-களை ஒரே Bulk Update மூலம் மாற்றுதல் (N+1 தவிர்ப்பு)
        # காலாவதியான Auction Hold-களை ஒரே Bulk Update மூலம் EXPIRED ஆக்கி இயல்பான நிலைக்கு விடுவித்தல்
        expired_hold_ids = []
        for c in ctrls:
            if c.get("hold_status") == "APPROVED" and c.get("hold_until_date"):
                try:
                    h_end = datetime.strptime(str(c["hold_until_date"])[:10], "%Y-%m-%d").date()
                    if h_end < today_dt:
                        expired_hold_ids.append(c["id"])
                        c["hold_status"] = "EXPIRED"
                        if c.get("current_stage") == "AUCTION_HOLD":
                            c["current_stage"] = None
                except Exception:
                    pass
        if expired_hold_ids:
            try:
                supabase.table("mg_rms_loan_controls").update({
                    "hold_status": "EXPIRED",
                    "current_stage": None
                }).in_("id", expired_hold_ids).execute()
            except Exception:
                pass

        loan_rows = []
        for ln in loans:
            lid = ln["id"]
            bid = ln.get("branch_id") or 1
            bname = br_map.get(bid, f"Branch #{bid}")
            cust = cust_map.get(ln.get("customer_id"), {})
            sch = sch_map.get(ln.get("scheme_name"), {})
            ctrl = ctrl_map.get(lid, {})
            loan_items = items_by_loan.get(lid, [])

            principal = float(ln.get("outstanding_principal") if ln.get("outstanding_principal") is not None else ln.get("loan_amount") or 0)
            ref_date_str = str(ln.get("last_interest_paid_date") or ln.get("transaction_date") or today_str)[:10]
            try:
                ref_dt = datetime.strptime(ref_date_str, "%Y-%m-%d").date()
            except Exception:
                ref_dt = today_dt
            due_days = max((today_dt - ref_dt).days, 1)

            slabs = sch.get("interest_slabs") or []
            if isinstance(slabs, str):
                try:
                    slabs = json.loads(slabs)
                except Exception:
                    slabs = []

            applied_rate = 36.0
            active_slab_idx = 1
            for idx, sl in enumerate(slabs, start=1):
                d_from = int(sl.get("from_days") or sl.get("min_days") or 0)
                d_to = int(sl.get("to_days") or sl.get("max_days") or 9999)
                r_val = float(sl.get("rate_percent") or sl.get("interest_rate") or sl.get("rate") or 18.0)
                if d_from <= due_days <= d_to:
                    applied_rate = r_val
                    active_slab_idx = idx
                    break
                if due_days > d_to:
                    applied_rate = r_val
                    active_slab_idx = idx

            min_int_days = int(sch.get("min_interest_days") or 7)
            calc_days = max(due_days, min_int_days)
            accrued_int = round((principal * (applied_rate / 100.0) * calc_days) / 365.0)
            notice_chg = float(ctrl.get("hq_notice_charge") or 0.0)
            penal_int = float(ctrl.get("hq_penal_interest") or 0.0)
            total_dues = round(principal + accrued_int + notice_chg + penal_int, 2)

            purity_wt_map = {}
            item_market_total = 0.0
            total_eff_net_wt = 0.0
            ornaments_display_parts = []
            enriched_items = []

            if loan_items:
                for it in loan_items:
                    it_purity = str(it.get("audited_purity") or it.get("purity") or "22CT").strip().upper()
                    it_net_wt = float(it.get("audited_net_weight") if it.get("audited_net_weight") is not None else it.get("net_weight") or 0)
                    it_count = int(it.get("item_count") or 1)
                    it_type = str(it.get("item_type") or "Gold").strip()

                    if it_purity == "916" and "916" in purity_rate_map:
                        it_rate = max(purity_rate_map["916"] - drop_val, 100.0)
                    elif it_purity in purity_rate_map:
                        it_rate = max(purity_rate_map[it_purity] - drop_val, 100.0)
                    elif it_purity in ["22CT", "22K"] and "22CT" in purity_rate_map:
                        it_rate = max(purity_rate_map["22CT"] - drop_val, 100.0)
                    else:
                        it_rate = round(sim_rate * _purity_to_factor(it_purity), 2)

                    it_val = round(it_net_wt * it_rate, 2)
                    item_market_total += it_val
                    total_eff_net_wt += it_net_wt
                    purity_wt_map[it_purity] = round(purity_wt_map.get(it_purity, 0.0) + it_net_wt, 3)

                    ornaments_display_parts.append(f"{it_type} ({it_count}) - {it_net_wt:.3f}g [{it_purity}]")
                    enriched_items.append({
                        "id": it.get("id"),
                        "item_type": it_type,
                        "item_count": it_count,
                        "gross_weight": float(it.get("gross_weight") or 0),
                        "orig_net_weight": float(it.get("net_weight") or 0),
                        "orig_purity": str(it.get("purity") or "22CT").strip().upper(),
                        "net_weight": it_net_wt,
                        "purity": it_purity,
                        "rate_per_gram": it_rate,
                        "item_market_value": it_val,
                        "item_remarks": it.get("item_remarks") or ""
                    })
                market_val = round(item_market_total, 2)
                eff_net_wt = round(total_eff_net_wt, 3)
                purity_summary_str = " | ".join([f"{k}: {v:.3f}g" for k, v in purity_wt_map.items()])
                ornaments_text = ", ".join(ornaments_display_parts)
            else:
                eff_net_wt = float(ctrl.get("audited_net_weight") or ln.get("total_net_weight") or 0)
                eff_purity = str(ctrl.get("audited_purity") or "22CT").strip().upper()
                if eff_purity in purity_rate_map:
                    eff_gram_rate = max(purity_rate_map[eff_purity] - drop_val, 100.0)
                else:
                    eff_gram_rate = round(sim_rate * _purity_to_factor(eff_purity), 2)
                market_val = round(eff_net_wt * eff_gram_rate, 2)
                purity_summary_str = f"{eff_purity}: {eff_net_wt:.3f}g"
                ornaments_text = "-"

            melt_val = round(market_val * 0.97, 2)
            safety_margin = round(melt_val - total_dues, 2)
            safety_margin_pct = round((safety_margin / market_val) * 100.0, 2) if market_val > 0 else 0.0
            ltv_pct = round((total_dues / market_val) * 100.0, 2) if market_val > 0 else 999.0

            if ltv_pct > 95.0 or total_dues > market_val:
                risk_zone = "CRITICAL"
            elif ltv_pct >= 85.0 or due_days > 90:
                risk_zone = "HIGH_RISK"
            elif ltv_pct >= 75.0 or due_days >= 60:
                risk_zone = "WATCHLIST"
            else:
                risk_zone = "SAFE"

            reminder_days = int(sch.get("reminder_days") or 30)
            tenure_days = int(sch.get("tenure_months") or 12) * 30

            is_auctioned_row = (
                str(ln.get("status") or "").upper() == "AUCTIONED"
                or str(ctrl.get("current_stage") or "").upper() == "AUCTIONED"
            )

            if is_auctioned_row:
                stage = "AUCTIONED"
                principal = float(ln.get("loan_amount") or 0)
                accrued_int = 0
                auc_sold_amt = float(ctrl.get("auction_sale_amount") or 0)
                total_dues = auc_sold_amt if auc_sold_amt > 0 else principal
                safety_margin = 0.0
                safety_margin_pct = 0.0
                ltv_pct = 0.0
                risk_zone = "SAFE"
            else:
                stage = _compute_rms_stage_with_hold_and_auction(
                    ctrl, today_dt, ltv_pct, due_days, tenure_days, reminder_days, slabs, active_slab_idx
                )

                if bid not in br_summary:
                    br_summary[bid] = {
                        "branch_id": bid, "branch_name": bname, "loan_count": 0,
                        "total_dues": 0.0, "total_market_val": 0.0, "total_melt_val": 0.0,
                        "critical_count": 0, "high_risk_count": 0, "risk_packet_count": 0
                    }
                bs = br_summary[bid]
                bs["loan_count"] += 1
                bs["total_dues"] = round(bs["total_dues"] + total_dues, 2)
                bs["total_market_val"] = round(bs["total_market_val"] + market_val, 2)
                bs["total_melt_val"] = round(bs["total_melt_val"] + melt_val, 2)
                if risk_zone == "CRITICAL":
                    bs["critical_count"] += 1
                if risk_zone == "HIGH_RISK":
                    bs["high_risk_count"] += 1
                if stage == "RISK_PACKET":
                    bs["risk_packet_count"] += 1

            g_name = str(cust.get("guardian_name") or cust.get("nominee_name") or "").strip()
            rel_raw = str(cust.get("relation_type") or cust.get("nominee_relation") or "").strip().upper()
            raw_addr = str(cust.get("address") or "-").strip()

            if rel_raw in ("W/O", "HUSBAND", "SPOUSE", "கணவர்"):
                rel_prefix = "W/O"
            elif rel_raw in ("D/O", "DAUGHTER", "மகள்"):
                rel_prefix = "D/O"
            elif rel_raw in ("S/O", "FATHER", "SON", "தந்தை", "மகன்"):
                rel_prefix = "S/O"
            elif rel_raw in ("C/O", "MOTHER", "தாய்", "GUARDIAN"):
                rel_prefix = "C/O"
            else:
                rel_prefix = "S/O" if g_name else ""

            guardian_line = f"{rel_prefix} {g_name}".strip() if g_name else ""
            already_has_prefix = bool(re.match(r"^(S/O|D/O|W/O|C/O)\b", raw_addr, flags=re.IGNORECASE))
            if guardian_line and not already_has_prefix:
                formatted_addr = f"{guardian_line}, {raw_addr}" if raw_addr and raw_addr != "-" else guardian_line
            else:
                formatted_addr = raw_addr

            loan_rows.append({
                "loan_id": lid,
                "loan_no": ln.get("loan_no"),
                "branch_id": bid,
                "branch_name": bname,
                "customer_name": cust.get("name") or "-",
                "customer_mobile": cust.get("mobile") or "-",
                "guardian_name": g_name,
                "relation_type": rel_raw,
                "guardian_display": guardian_line,
                "customer_address": formatted_addr,                "applied_interest_rate": applied_rate,
                "scheme_name": ln.get("scheme_name"),
                "due_days": due_days,
                "principal": principal,
                "accrued_interest": accrued_int,
                "total_dues": total_dues,
                "net_weight": eff_net_wt,
                "purity": purity_summary_str,
                "purity_breakdown": purity_wt_map,
                "ornaments_text": ornaments_text,
                "items": enriched_items,
                "market_value": market_val,
                "melt_value": melt_val,
                "safety_margin": safety_margin,
                "safety_margin_pct": safety_margin_pct,
                "ltv_pct": ltv_pct,
                "risk_zone": risk_zone,
                "stage": stage,
                "is_low_purity": bool(ctrl.get("is_low_purity", False)),
                "quality_remarks": ctrl.get("quality_remarks") or "",
                "call_1_done": bool(ctrl.get("call_1_done", False)),
                "call_1_notes": ctrl.get("call_1_notes") or "",
                "call_2_done": bool(ctrl.get("call_2_done", False)),
                "call_2_notes": ctrl.get("call_2_notes") or "",
                "notice_history": ctrl.get("notice_history_json") or [],
                "hold_status": ctrl.get("hold_status") or "NONE",
                "hold_until_date": ctrl.get("hold_until_date"),
                "hold_reason": ctrl.get("hold_reason") or "",
                "hold_letter_url": ctrl.get("hold_letter_url") or "",
                "release_req_status": ctrl.get("release_req_status") or "NONE",
                "release_req_notes": ctrl.get("release_req_notes") or "",
                "hq_penal_interest": penal_int,
                "hq_notice_charge": notice_chg,
                "scheduled_auction_date": ctrl.get("scheduled_auction_date")
            })

        for b_item in br_summary.values():
            b_item["avg_ltv"] = round((b_item["total_dues"] / b_item["total_market_val"]) * 100.0, 2) if b_item["total_market_val"] > 0 else 0.0
            b_item["net_margin"] = round(b_item["total_melt_val"] - b_item["total_dues"], 2)

        result_payload = {
            "status": "success",
            "live_22ct_rate": base_22ct_rate,
            "simulated_22ct_rate": sim_rate,
            "purity_rates": purity_rate_map,
            "branch_summary": list(br_summary.values()),
            "loans": loan_rows
        }
        _RMS_PORTFOLIO_CACHE[cache_key] = (now_ts, result_payload)
        return result_payload
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"RMS கணக்கீட்டுப் பிழை: {str(e)}")

def _ensure_rms_ctrl_row(loan_id: int):
    ex = supabase.table("mg_rms_loan_controls").select("*").eq("loan_id", loan_id).execute().data or []
    if ex:
        return ex[0]
    ln = supabase.table("mg_gold_loans").select("id, loan_no, branch_id").eq("id", loan_id).execute().data or []
    if not ln:
        raise HTTPException(status_code=404, detail="கடன் விபரம் கிடைக்கவில்லை.")
    ins = supabase.table("mg_rms_loan_controls").insert({
        "loan_id": loan_id, "loan_no": ln[0]["loan_no"], "branch_id": ln[0].get("branch_id") or 1
    }).execute()
    return ins.data[0]


# Appraiser: தரம் குறைந்த நகையை மட்டும் தேர்வு செய்து விபரம் உள்ளிடுதல்
@app.post("/api/rms/loan/{loan_id}/quality-update")
def rms_quality_update(loan_id: int, data: dict):
    try:
        ctrl = _ensure_rms_ctrl_row(loan_id)
        is_low = bool(data.get("is_low_purity", True))
        aud_purity = str(data.get("audited_purity") or "").strip() or None
        aud_wt = float(data.get("audited_net_weight") or 0) or None
        rem = str(data.get("quality_remarks") or "").strip()
        staff_id = int(data.get("staff_id") or 1)

        if is_low and not rem:
            raise HTTPException(status_code=400, detail="தரம் குறைந்த விவரத்தைக் கட்டாயம் உள்ளிடவும்.")

        supabase.table("mg_rms_loan_controls").update({
            "is_low_purity": is_low,
            "audited_purity": aud_purity,
            "audited_net_weight": aud_wt,
            "quality_remarks": rem,
            "current_stage": "RISK_PACKET" if is_low else "NORMAL",
            "quality_checked_by": staff_id,
            "quality_checked_at": datetime.now(IST).isoformat(),
            "updated_at": datetime.now(IST).isoformat()
        }).eq("id", ctrl["id"]).execute()

        _clear_rms_portfolio_cache()
        return {"status": "success", "message": "🚨 தரம் குறைந்த நகை Risk Packet-ஆகப் பதிவு செய்யப்பட்டது!" if is_low else "✅ நகை தரம் சரிபார்க்கப்பட்டது."}
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


# ஒவ்வொரு நிலையிலும் (1st Call / 2nd Call / Notice / RPAD / Ack) ஆதாரம் பதிவு செய்தல்
@app.post("/api/rms/loan/{loan_id}/stage-action")
def rms_record_stage_action(loan_id: int, data: dict):
    try:
        ctrl = _ensure_rms_ctrl_row(loan_id)
        act = str(data.get("action_stage") or "").upper()
        notes = str(data.get("notes") or "").strip()
        rpad_no = str(data.get("rpad_no") or "").strip()
        call_dt = (data.get("call_date") or data.get("sent_date") or str(datetime.now(IST).date()))[:10]
        sent_date = (data.get("sent_date") or call_dt)[:10]
        deliv_status = str(data.get("delivery_status") or "SENT").upper()
        proof_url = str(data.get("proof_url") or "").strip() or None
        call_ss_url = str(data.get("call_screenshot_url") or "").strip() or None
        msg_ss_url = str(data.get("message_screenshot_url") or "").strip() or None
        auct_date = (data.get("scheduled_auction_date") or "").strip()[:10] or None

        upd = {"updated_at": datetime.now(IST).isoformat()}

        hist = ctrl.get("notice_history_json") or []
        if isinstance(hist, str):
            try:
                hist = json.loads(hist)
            except Exception:
                hist = []
        if not isinstance(hist, list):
            hist = []

        if act == "1ST_CALL":
            upd.update({
                "call_1_done": True,
                "call_1_notes": f"[{call_dt}] {notes}".strip(),
                "call_1_at": datetime.now(IST).isoformat()
            })
            hist.append({
                "stage": "1ST_CALL",
                "call_date": call_dt,
                "sent_date": call_dt,
                "notes": notes,
                "call_screenshot_url": call_ss_url,
                "message_screenshot_url": msg_ss_url
            })
            upd["notice_history_json"] = hist
        elif act == "2ND_CALL":
            upd.update({
                "call_2_done": True,
                "call_2_notes": f"[{call_dt}] {notes}".strip(),
                "call_2_at": datetime.now(IST).isoformat()
            })
            hist.append({
                "stage": "2ND_CALL",
                "call_date": call_dt,
                "sent_date": call_dt,
                "notes": notes,
                "call_screenshot_url": call_ss_url,
                "message_screenshot_url": msg_ss_url
            })
            upd["notice_history_json"] = hist
        else:
            hist.append({
                "stage": act,
                "sent_date": sent_date,
                "rpad_no": rpad_no,
                "delivery_status": deliv_status,
                "notes": notes,
                "proof_url": proof_url
            })
            upd["notice_history_json"] = hist
            if act in ["READY_FOR_AUCTION", "FINAL_AUCTION"]:
                upd["final_notice_sent_date"] = sent_date
                if auct_date:
                    upd["scheduled_auction_date"] = auct_date

        supabase.table("mg_rms_loan_controls").update(upd).eq("id", ctrl["id"]).execute()
        _clear_rms_portfolio_cache()
        return {"status": "success", "message": f"✅ {act} செயல்பாடு & ஆதாரங்கள் ({call_dt}) சேமிக்கப்பட்டன!"}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


# Auction Hold (அதிகபட்சம் 15 நாட்கள்) கோரிக்கை & HQ ஒப்புதல்
@app.post("/api/rms/loan/{loan_id}/hold")
def rms_auction_hold_flow(loan_id: int, data: dict):
    try:
        ctrl = _ensure_rms_ctrl_row(loan_id)
        mode = str(data.get("mode") or "REQUEST").upper()  # REQUEST | APPROVE | REJECT
        if mode == "REQUEST":
            days = min(max(int(data.get("hold_days") or 7), 1), 15)
            until_dt = (datetime.now(IST).date() + timedelta(days=days)).strftime("%Y-%m-%d")
            supabase.table("mg_rms_loan_controls").update({
                "hold_status": "PENDING_HQ",
                "hold_until_date": until_dt,
                "hold_reason": str(data.get("reason") or "").strip(),
                "hold_letter_url": str(data.get("letter_url") or "").strip() or None
            }).eq("id", ctrl["id"]).execute()
            _clear_rms_portfolio_cache()
            return {"status": "success", "message": f"✅ {days} நாட்கள் Auction Hold கோரிக்கை HQ ஒப்புதலுக்கு அனுப்பப்பட்டது!"}
        elif mode == "APPROVE":
            supabase.table("mg_rms_loan_controls").update({
                "hold_status": "APPROVED", "current_stage": "AUCTION_HOLD"
            }).eq("id", ctrl["id"]).execute()
            _clear_rms_portfolio_cache()
            return {"status": "success", "message": "✅ Auction Hold அனுமதிக்கப்பட்டது!"}
        else:
            supabase.table("mg_rms_loan_controls").update({"hold_status": "NONE"}).eq("id", ctrl["id"]).execute()
            _clear_rms_portfolio_cache()
            return {"status": "success", "message": "❌ Hold கோரிக்கை நிராகரிக்கப்பட்டது."}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

# Ready For Auction / Auction பாக்கெட் திருப்ப கிளை வேண்டுகோள் & HQ Penal Interest ஒப்புதல்
@app.post("/api/rms/loan/{loan_id}/release-approval")
def rms_release_approval_flow(loan_id: int, data: dict):
    try:
        ctrl = _ensure_rms_ctrl_row(loan_id)
        mode = str(data.get("mode") or "REQUEST").upper()  # REQUEST | APPROVE | REJECT
        now_dt = datetime.now(IST)
        if mode == "REQUEST":
            supabase.table("mg_rms_loan_controls").update({
                "release_req_status": "PENDING_HQ",
                "release_req_notes": str(data.get("notes") or "").strip(),
                "updated_at": now_dt.isoformat()
            }).eq("id", ctrl["id"]).execute()
            _clear_rms_portfolio_cache()
            return {"status": "success", "message": "✅ ஏல பாக்கெட் திருப்ப HQ அனுமதிக் கோரிக்கை அனுப்பப்பட்டது!"}
        elif mode == "APPROVE":
            penal = float(data.get("penal_interest") or 0)
            n_chg = float(data.get("notice_charge") or 0)
            approver_id = int(data.get("approver_id") or 1)
            supabase.table("mg_rms_loan_controls").update({
                "release_req_status": "APPROVED",
                "hq_penal_interest": penal,
                "hq_notice_charge": n_chg,
                "release_approved_by": approver_id,
                "release_approved_at": now_dt.isoformat(),
                "updated_at": now_dt.isoformat()
            }).eq("id", ctrl["id"]).execute()
            _clear_rms_portfolio_cache()
            return {"status": "success", "message": f"✅ 12 மணி நேரத்திற்கு திருப்ப அனுமதி அளிக்கப்பட்டது! (Penal: ₹{penal}, கட்டணம்: ₹{n_chg})"}
        else:
            supabase.table("mg_rms_loan_controls").update({
                "release_req_status": "REJECTED",
                "updated_at": now_dt.isoformat()
            }).eq("id", ctrl["id"]).execute()
            _clear_rms_portfolio_cache()
            return {"status": "success", "message": "❌ திருப்ப அனுமதி நிராகரிக்கப்பட்டது."}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

# ஏலம் முடிந்த கணக்கு பதிவு (Auctioned Settlement)
@app.post("/api/rms/loan/{loan_id}/settle-auctioned")
def rms_settle_auctioned(loan_id: int, data: dict):
    try:
        ctrl = _ensure_rms_ctrl_row(loan_id)
        sale_amt = float(data.get("auction_sale_amount") or 0)
        buyer = str(data.get("buyer_name") or "").strip()
        a_date = (data.get("auctioned_date") or str(datetime.now(IST).date()))[:10]

        supabase.table("mg_rms_loan_controls").update({
            "current_stage": "AUCTIONED",
            "auction_sale_amount": sale_amt,
            "auction_buyer_name": buyer,
            "auctioned_date": a_date
        }).eq("id", ctrl["id"]).execute()

        supabase.table("mg_gold_loans").update({
            "status": "AUCTIONED", "closed_date": a_date
        }).eq("id", loan_id).execute()

        _clear_rms_portfolio_cache()
        return {"status": "success", "message": "✅ நகைக்கடன் ஏலம் (AUCTIONED) கணக்கு முடிக்கப்பட்டது!"}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@app.post("/api/rms/customer/update-address")
def rms_quick_update_customer_address(data: dict):
    try:
        loan_id = data.get("loan_id")
        cust_id = data.get("customer_id")
        new_address = str(data.get("address") or "").strip()

        if not new_address:
            raise HTTPException(status_code=400, detail="முகவரியை உள்ளிடவும்.")

        if not cust_id and loan_id:
            l_res = supabase.table("mg_gold_loans").select("customer_id").eq("id", int(loan_id)).limit(1).execute()
            if l_res.data:
                cust_id = l_res.data[0].get("customer_id")

        if not cust_id:
            raise HTTPException(status_code=404, detail="வாடிக்கையாளர் விவரம் கிடைக்கவில்லை.")

        supabase.table("mg_customers").update({"address": new_address}).eq("id", int(cust_id)).execute()

        # RMS Cache இருந்தால் புதுப்பித்தல்
        if "_RMS_PORTFOLIO_CACHE" in globals() and isinstance(globals()["_RMS_PORTFOLIO_CACHE"], dict):
            globals()["_RMS_PORTFOLIO_CACHE"].clear()

        return {
            "status": "success",
            "customer_id": int(cust_id),
            "address": new_address,
            "message": "✅ வாடிக்கையாளர் முகவரி நிரந்தரமாகப் புதுப்பிக்கப்பட்டது!"
        }
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"முகவரி புதுப்பிப்புப் பிழை: {str(e)}")

# ==============================================================================
# 📜 வாடிக்கையாளரின் மூடிய நகைக்கடன்கள் பட்டியல் (Customer Closed Gold Loans API)
# ==============================================================================
@app.get("/api/customer/{customer_id}/closed-loans")
def get_customer_closed_loans_history(customer_id: int):
    try:
        res = (
            supabase.table("mg_gold_loans")
            .select("*, mg_gold_loan_items(*)")
            .eq("customer_id", customer_id)
            .in_("status", ["CLOSED", "AUCTIONED"])
            .order("id", desc=True)
            .limit(100)
            .execute()
        )
        loans = res.data or []
        for ln in loans:
            try:
                h_res = (
                    supabase.table("mg_loan_repayments")
                    .select("*")
                    .eq("loan_id", ln["id"])
                    .order("id", desc=False)
                    .execute()
                )
                ln["repayment_history"] = h_res.data or []
            except Exception:
                ln["repayment_history"] = []
        return {"status": "success", "data": loans}
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"மூடிய கடன்கள் பட்டியல் பிழை: {str(e)}")

# ==============================================================================
# ⚡ வாடிக்கையாளரின் ஒப்புதல் பெற்ற LTV Deviation கடன்களை உடனே கார்ட்டில் சேர்க்கும் API
# ==============================================================================
@app.get("/api/customer/{customer_id}/approved-deviations")
def get_customer_approved_deviations(customer_id: int, branch_id: int = 0):
    try:
        q = (
            supabase.table("mg_loan_deviation_approvals")
            .select("*")
            .eq("customer_id", customer_id)
            .in_("status", ["PENDING", "APPROVED"])
            .order("id", desc=True)
            .limit(10)
        )
        if branch_id:
            q = q.eq("branch_id", branch_id)
        rows = q.execute().data or []

        existing_loans = (
            supabase.table("mg_gold_loans")
            .select("loan_no, visit_id")
            .eq("customer_id", customer_id)
            .neq("status", "CANCELLED")
            .execute()
            .data or []
        )
        used_nos = {str(x.get("loan_no") or "").strip().upper() for x in existing_loans if x.get("loan_no")}
        used_visit_ids = {x.get("visit_id") for x in existing_loans if x.get("visit_id")}

        # முடிந்த / தலைமையகத்திற்குச் சென்ற வருகைகளையும் சரிபார்த்தல்
        done_visits = (
            supabase.table("mg_customer_visits")
            .select("id")
            .eq("customer_id", customer_id)
            .in_("status", ["PENDING_HQ", "VERIFIED"])
            .execute()
            .data or []
        )
        for dv in done_visits:
            if dv.get("id"):
                used_visit_ids.add(dv["id"])

        unused = [
            r for r in rows
            if str(r.get("loan_no") or "").strip().upper() not in used_nos
            and (not r.get("visit_id") or r.get("visit_id") not in used_visit_ids)
        ]
        return {"status": "success", "data": unused[:1]}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@app.post("/api/loan/deviation/{deviation_id}/mark-used")
def mark_loan_deviation_used(deviation_id: int):
    try:
        supabase.table("mg_loan_deviation_approvals").update({
            "status": "USED",
            "updated_at": datetime.now(IST).isoformat()
        }).eq("id", deviation_id).execute()
        return {"status": "success", "message": "Deviation marked as USED"}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

# ==============================================================================
# 🔬 Appraiser: ஒவ்வொரு நகை உருப்படியின் தரம் & நிகர எடையைத் தனித்தனியாகத் திருத்தும் API
# ==============================================================================
@app.post("/api/rms/loan/{loan_id}/items-quality-update")
def rms_update_individual_items_quality(loan_id: int, data: dict):
    try:
        ctrl = _ensure_rms_ctrl_row(loan_id)
        is_low = bool(data.get("is_low_purity", False))
        rem = str(data.get("quality_remarks") or "").strip()
        staff_id = int(data.get("staff_id") or 1)
        items_updates = data.get("items") or []

        if is_low and not rem:
            raise HTTPException(status_code=400, detail="தரம் குறைந்த விவரத்தைக் கட்டாயம் உள்ளிடவும்.")

        for it in items_updates:
            item_id = int(it.get("id") or 0)
            if not item_id:
                continue
            upd_it = {}
            if it.get("audited_purity"):
                upd_it["audited_purity"] = str(it["audited_purity"]).strip().upper()
            if it.get("audited_net_weight") is not None and float(it["audited_net_weight"]) > 0:
                upd_it["audited_net_weight"] = round(float(it["audited_net_weight"]), 3)
            if "item_remarks" in it:
                upd_it["item_remarks"] = str(it.get("item_remarks") or "").strip()
            if upd_it:
                supabase.table("mg_gold_loan_items").update(upd_it).eq("id", item_id).execute()

        supabase.table("mg_rms_loan_controls").update({
            "is_low_purity": is_low,
            "quality_remarks": rem,
            "current_stage": "RISK_PACKET" if is_low else "NORMAL",
            "quality_checked_by": staff_id,
            "quality_checked_at": datetime.now(IST).isoformat(),
            "updated_at": datetime.now(IST).isoformat()
        }).eq("id", ctrl["id"]).execute()

        return {
            "status": "success",
            "message": "🚨 நகை உருப்படிகள் திருத்தப்பட்டு Risk Packet-ஆகப் பதிவு செய்யப்பட்டது!" if is_low else "✅ நகை உருப்படிகளின் தரம் & எடை புதுப்பிக்கப்பட்டது!"
        }
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@app.post("/api/rms/loan/{loan_id}/set-auction-date")
def rms_set_scheduled_auction_date(loan_id: int, data: dict):
    try:
        auct_dt_raw = str(data.get("scheduled_auction_date") or "").strip()[:10]
        if not auct_dt_raw:
            raise HTTPException(status_code=400, detail="ஏலத் தேதியை உள்ளிடவும்.")

        today_str = datetime.now(IST).strftime("%Y-%m-%d")
        ctrl = _run_with_errno11_retry(lambda: _ensure_rms_ctrl_row(loan_id))
        now_iso = datetime.now(IST).isoformat()
        new_stage = "AUCTION" if auct_dt_raw <= today_str else "READY_FOR_AUCTION"

        _run_with_errno11_retry(
            lambda: supabase.table("mg_rms_loan_controls").update({
                "scheduled_auction_date": auct_dt_raw,
                "current_stage": new_stage,
                "updated_at": now_iso
            }).eq("id", ctrl["id"]).execute()
        )

        _clear_rms_portfolio_cache()
        return {
            "status": "success",
            "message": f"🔥 ஏலத் தேதி ({auct_dt_raw}) பதியப்பட்டு கடன் '{new_stage}' நிலைக்கு மாற்றப்பட்டது!",
            "stage": new_stage
        }
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=503, detail=f"[Errno 11 / DB] ஏலத் தேதி சேமிப்புப் பிழை: {str(e)}")


@app.post("/api/rms/loans/bulk-set-auction-date")
def rms_bulk_set_scheduled_auction_date(data: dict):
    try:
        staff_id = data.get("staff_id")
        if staff_id:
            st_res = _run_with_errno11_retry(
                lambda: supabase.table("mg_staff_users")
                .select("id, role_key, can_rms_bulk_auction, can_rms_admin")
                .eq("id", int(staff_id))
                .limit(1)
                .execute()
                .data or []
            )
            if st_res:
                st_user = st_res[0]
                role_up = str(st_user.get("role_key") or "").upper()
                has_perm = (
                    bool(st_user.get("can_rms_bulk_auction"))
                    or bool(st_user.get("can_rms_admin"))
                    or role_up in ("HQ_ADMIN", "SUPER_ADMIN", "ADMIN", "MD", "CEO")
                )
                if not has_perm:
                    raise HTTPException(status_code=403, detail="⛔ உங்களுக்கு மொத்த ஏல நடவடிக்கை & A4 பிரிண்ட் அனுமதி இல்லை!")
        else:
            raise HTTPException(status_code=403, detail="⛔ அங்கீகரிக்கப்பட்ட பயனர் விவரம் தேவை!")

        loan_ids = [int(x) for x in (data.get("loan_ids") or []) if str(x).strip().isdigit()]
        auct_dt_raw = str(data.get("scheduled_auction_date") or "").strip()[:10]
        auct_venue = str(data.get("auction_venue") or "தலைமையகம் / கிளை அலுவலகம்").strip()
        mark_notice = bool(data.get("record_notice_history", True))

        if not loan_ids or not auct_dt_raw:
            raise HTTPException(status_code=400, detail="கடன்கள் மற்றும் ஏலத் தேதியை உள்ளிடவும்.")

        today_str = datetime.now(IST).strftime("%Y-%m-%d")
        now_iso = datetime.now(IST).isoformat()

        existing_ctrls = _run_with_errno11_retry(
            lambda: supabase.table("mg_rms_loan_controls").select("id, loan_id, notice_history_json").in_("loan_id", loan_ids).execute().data or []
        )
        ctrl_by_loan = {int(c["loan_id"]): c for c in existing_ctrls if c.get("loan_id") is not None}

        missing_ids = [lid for lid in loan_ids if lid not in ctrl_by_loan]
        if missing_ids:
            ln_rows = _run_with_errno11_retry(
                lambda: supabase.table("mg_gold_loans").select("id, loan_no, branch_id").in_("id", missing_ids).execute().data or []
            )
            for lr in ln_rows:
                lid_val = int(lr["id"])
                ins = _run_with_errno11_retry(
                    lambda lr=lr: supabase.table("mg_rms_loan_controls").insert({
                        "loan_id": lr["id"],
                        "loan_no": lr.get("loan_no") or "",
                        "branch_id": lr.get("branch_id") or 1
                    }).execute()
                )
                if ins.data:
                    ctrl_by_loan[lid_val] = ins.data[0]

        updated_count = 0
        for lid in loan_ids:
            c_obj = ctrl_by_loan.get(lid)
            if not c_obj:
                continue
            cid = c_obj["id"]
            hist = c_obj.get("notice_history_json") or []
            if isinstance(hist, str):
                try:
                    hist = json.loads(hist)
                except Exception:
                    hist = []
            if not isinstance(hist, list):
                hist = []

            if mark_notice:
                hist.append({
                    "stage": "AUCTION",
                    "sent_date": today_str,
                    "rpad_no": "",
                    "delivery_status": "PRINTED",
                    "notes": f"Bulk Auction Notice Printed | ஏலத் தேதி: {auct_dt_raw} ({auct_venue})"
                })

            _run_with_errno11_retry(
                lambda cid=cid, hist=hist: supabase.table("mg_rms_loan_controls").update({
                    "scheduled_auction_date": auct_dt_raw,
                    "current_stage": "AUCTION",
                    "final_notice_sent_date": today_str,
                    "notice_history_json": hist,
                    "updated_at": now_iso
                }).eq("id", cid).execute()
            )
            updated_count += 1
            time.sleep(0.05)

        _clear_rms_portfolio_cache()
        return {
            "status": "success",
            "message": f"🔥 {updated_count} நகைக்கடன்களுக்கும் ஏலத் தேதி ({auct_dt_raw}) பதியப்பட்டு 'AUCTION' நிலைக்கு மாற்றப்பட்டது!",
            "updated_count": updated_count,
            "stage": "AUCTION"
        }
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=503, detail=f"[Errno 11 / DB] Bulk ஏலத் தேதி பிழை: {str(e)}")


@app.get("/api/admin/rms-auction-permissions")
def get_rms_bulk_auction_permissions():
    rows = _run_with_errno11_retry(
        lambda: supabase.table("mg_staff_users")
        .select("id, full_name, username, role_key, branch_id, is_active, can_rms_bulk_auction")
        .eq("is_active", True)
        .order("full_name")
        .execute()
        .data or []
    )
    branches = _run_with_errno11_retry(
        lambda: supabase.table("mg_branches").select("id, branch_name").execute().data or []
    )
    b_map = {b["id"]: b.get("branch_name", "-") for b in branches}
    for r in rows:
        r["branch_name"] = b_map.get(r.get("branch_id"), "Head Office")
    return {"status": "success", "data": rows}


@app.post("/api/admin/rms-auction-permissions/{target_staff_id}")
def toggle_rms_bulk_auction_permission(target_staff_id: int, data: dict):
    allowed = bool(data.get("can_rms_bulk_auction", False))
    _run_with_errno11_retry(
        lambda: supabase.table("mg_staff_users").update({"can_rms_bulk_auction": allowed}).eq("id", target_staff_id).execute()
    )
    return {
        "status": "success",
        "message": "✅ மொத்த ஏல நடவடிக்கை & A4 பிரிண்ட் அனுமதி வழங்கப்பட்டது!" if allowed else "🚫 மொத்த ஏல நடவடிக்கை அனுமதி நீக்கப்பட்டது!"
    }

# ==============================================================================
# ⚡ 15 HEADQUARTERS APPROVAL QUEUES - INSTANT REALTIME PULSE API
# ==============================================================================
@app.get("/api/hq/live-pending-pulse")
def get_hq_live_pending_pulse():
    """15 வகை HQ ஒப்புதல் வேண்டுகோள்களையும் ஒரே நொடியில் Parallel-ஆகச் சரிபார்க்கும் API"""
    def _count_rows(tbl: str, filters: dict):
        try:
            q = supabase.table(tbl).select("id", count="exact")
            for col, val in filters.items():
                if isinstance(val, list):
                    q = q.in_(col, val)
                else:
                    q = q.eq(col, val)
            res = q.limit(1).execute()
            return int(res.count or len(res.data or []))
        except Exception:
            return 0

    specs = [
        ("1. கூடுதல் கடன் தொகை (LTV Deviation)", "mg_loan_deviation_approvals", {"status": "PENDING"}),
        ("2. வட்டி தள்ளுபடி (Interest Rebate)", "mg_rebate_approvals", {"status": "PENDING"}),
        ("3. அவசர OTP விலக்கு (Counter OTP)", "mg_customer_visits", {"otp_exemption_status": "REQUESTED"}),
        ("4. பாக்கெட் OTP விலக்கு (Packet Handover)", "mg_gold_packets", {"handover_otp_exempt_status": "REQUESTED"}),
        ("5. வங்கி மூலம் பணம் அளிப்பு (Bank Payout)", "mg_bank_transfers", {"direction": "PAYOUT", "status": "PENDING"}),
        ("6. வாடிக்கையாளர் வங்கி வரவு (Bank Receipt)", "mg_bank_transfers", {"direction": "RECEIPT", "status": "PENDING"}),
        ("7. கிளை கவுண்டர் வருகை (Counter Visits)", "mg_customer_visits", {"status": "PENDING_HQ"}),
        ("8. புதிய வாடிக்கையாளர் KYC", "mg_customers", {"kyc_status": "PENDING"}),
        ("9. சுயவிவர மாற்றம் (Profile Update)", "mg_customer_update_requests", {"status": "PENDING"}),
        ("10. தினசரி செலவுகள் (Expenses Hub)", "mg_branch_expenses", {"status": "PENDING"}),
        ("11. உள்-பணப் பரிமாற்றம் (Treasury Hub)", "mg_treasury_transfers", {"status": "PENDING"}),
        ("12. HQ நகை இருப்பு & ஒதுக்கீடு (GP Stock)", "mg_gold_purchase_items", {"stock_status": "SENT_TO_HQ"}),
        ("13. GSS மெச்சியுரிட்டி பெனிபிட்", "mg_customer_savings_accounts", {"benefit_approval_status": "PENDING"}),
        ("14. RD மெச்சியுரிட்டி பெனிபிட்", "mg_rd_accounts", {"benefit_approval_status": "PENDING"}),
        ("15. SI முதிர்வு / ப்ரீ-குளோஸ்", "mg_si_accounts", {"approval_status": "PENDING"}),
    ]

    queues = {}
    with ThreadPoolExecutor(max_workers=8) as ex:
        futures = {label: ex.submit(_count_rows, tbl, flt) for label, tbl, flt in specs}
        for label, fut in futures.items():
            queues[label] = fut.result()

    active_queues = {k: v for k, v in queues.items() if v > 0}
    total_pending = sum(queues.values())

    return {
        "status": "success",
        "server_time": datetime.now(IST).strftime("%I:%M:%S %p"),
        "total_pending": total_pending,
        "active_queues": active_queues
    }
# =========================================================================
# 🌐 WEBSITE CMS (DAILY RATES + JEWELLERY CATALOGUE + WEBSITE LEADS)
# =========================================================================

@app.get("/api/website/daily-rates")
def api_get_website_daily_rates():
    try:
        res = supabase.table("daily_rates").select("*").eq("id", 1).limit(1).execute()
        data = res.data[0] if (res and res.data) else {}
        return {"status": "success", "data": data}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@app.post("/api/website/daily-rates")
def api_update_website_daily_rates(payload: dict):
    try:
        upsert_data = {
            "id": 1,
            "gold_22k_1g": int(payload.get("gold_22k_1g", 7150)),
            "gold_22k_8g": int(payload.get("gold_22k_8g", 57200)),
            "gold_24k_1g": int(payload.get("gold_24k_1g", 7790)),
            "silver_1g": float(payload.get("silver_1g", 99.0)),
            "silver_1kg": int(payload.get("silver_1kg", 99000)),
            "jewel_loan_max": int(payload.get("jewel_loan_max", 5600)),
            "updated_at": datetime.now().isoformat(),
            "updated_by": str(payload.get("updated_by") or "HQ Admin")
        }
        supabase.table("daily_rates").upsert(upsert_data).execute()
        return {"status": "success", "message": "புதிய தங்க/வெள்ளி விலைகள் www.muthusisegold.com இணையதளத்தில் நேரலையாகிவிட்டன!"}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/api/website/categories")
def api_get_jewellery_categories():
    try:
        res = supabase.table("jewellery_categories").select("*").order("id").execute()
        return {"status": "success", "data": res.data or []}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@app.post("/api/website/categories")
def api_add_jewellery_category(payload: dict):
    try:
        name_ta = str(payload.get("name_ta") or "").strip()
        slug = str(payload.get("slug") or "").strip().lower()
        if not name_ta or not slug:
            raise HTTPException(status_code=400, detail="தமிழ் பெயர் மற்றும் ஆங்கில Slug இரண்டும் அவசியம்")
        supabase.table("jewellery_categories").insert({"slug": slug, "name_ta": name_ta}).execute()
        return {"status": "success", "message": "புதிய கேட்டகிரி சேர்க்கப்பட்டது!"}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@app.delete("/api/website/categories/{cat_id}")
def api_delete_jewellery_category(cat_id: int):
    try:
        supabase.table("jewellery_categories").delete().eq("id", cat_id).execute()
        return {"status": "success", "message": "கேட்டகிரி நீக்கப்பட்டது!"}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/api/website/products")
def api_get_jewellery_products():
    try:
        res = supabase.table("jewellery_products").select("*").order("created_at", desc=True).execute()
        return {"status": "success", "data": res.data or []}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@app.post("/api/website/products/save")
async def api_save_jewellery_product(
    product_id: Optional[int] = Form(None),
    product_code: str = Form(""),
    title: str = Form(...),
    category: str = Form("general"),
    who_can_wear: str = Form("பெண்கள்"),
    size: str = Form(""),
    gross_weight: float = Form(0.0),
    net_weight: float = Form(0.0),
    wastage_pct: float = Form(0.0),
    making_pct: float = Form(0.0),
    other_cost: float = Form(45.0),
    description: str = Form(""),
    existing_images_json: str = Form("[]"),
    files: List[UploadFile] = File(default=[])
):
    try:
        try:
            img_urls = json.loads(existing_images_json) if existing_images_json else []
        except Exception:
            img_urls = []

        valid_files = [f for f in (files or []) if f and f.filename]
        if valid_files:
            img_urls = []
            ts = int(datetime.now().timestamp())
            code_clean = (product_code or "MGS").strip().replace(" ", "_")
            for idx, f in enumerate(valid_files[:4]):
                ext = f.filename.split(".")[-1] if "." in f.filename else "jpg"
                fpath = f"products/{code_clean}_{idx+1}_{ts}.{ext}"
                content = await f.read()
                supabase.storage.from_("jewellery-images").upload(
                    fpath, content, {"content-type": f.content_type or "image/jpeg"}
                )
                pub_url = supabase.storage.from_("jewellery-images").get_public_url(fpath)
                img_urls.append(pub_url)

        if product_id and int(product_id) > 0:
            payload = {
                "title": title.strip(),
                "category": category.strip(),
                "gross_weight": float(gross_weight),
                "net_weight": float(net_weight),
                "size": size.strip(),
                "wastage_pct": float(wastage_pct),
                "making_pct": float(making_pct),
                "other_cost": float(other_cost),
                "who_can_wear": who_can_wear.strip(),
                "description": description.strip(),
                "images": img_urls,
                "updated_at": datetime.now().isoformat()
            }
            supabase.table("jewellery_products").update(payload).eq("id", int(product_id)).execute()
            return {"status": "success", "message": "நகை விவரங்கள் வெற்றிகரமாகப் புதுப்பிக்கப்பட்டன!"}
        else:
            if not product_code.strip() or not img_urls:
                raise HTTPException(status_code=400, detail="நகை குறியீட்டு எண் மற்றும் குறைந்தது 1 புகைப்படம் கட்டாயம்!")
            payload = {
                "product_code": product_code.strip(),
                "title": title.strip(),
                "category": category.strip(),
                "who_can_wear": who_can_wear.strip(),
                "size": size.strip(),
                "gross_weight": float(gross_weight),
                "net_weight": float(net_weight),
                "wastage_pct": float(wastage_pct),
                "making_pct": float(making_pct),
                "other_cost": float(other_cost),
                "description": description.strip(),
                "images": img_urls,
                "is_active": True
            }
            supabase.table("jewellery_products").insert(payload).execute()
            return {"status": "success", "message": "புதிய நகை வெற்றிகரமாக வெளியிடப்பட்டது!"}
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@app.delete("/api/website/products/{prod_id}")
def api_delete_jewellery_product(prod_id: int):
    try:
        supabase.table("jewellery_products").delete().eq("id", prod_id).execute()
        return {"status": "success", "message": "நகை நீக்கப்பட்டது!"}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/api/website/leads")
def api_get_website_leads():
    try:
        res = supabase.table("website_leads").select("*").order("created_at", desc=True).limit(200).execute()
        return {"status": "success", "data": res.data or []}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

# ==============================================================================
# ⚖️ PARTIAL PACKET WEIGHT SPLIT (BANK LOCKER + HQ VAULT) & MERGE APIS
# ==============================================================================
class PartialBankPledgePayload(BaseModel):
    packet_id: int
    company_bank_id: int
    bank_locker_id: Optional[int] = None
    bank_loan_ref_no: str
    bank_sanction_amount: float = 0.0
    bank_charges: float = 0.0
    bank_pledged_net_wt: float
    hq_vault_box_no: Optional[str] = ""
    bank_token_photo: Optional[str] = ""
    staff_id: Optional[int] = 1


class PartialBankPledgePayload(BaseModel):
    packet_id: int
    company_bank_id: int
    bank_locker_id: Optional[int] = None
    bank_locker_name: Optional[str] = ""
    bank_pledge_date: Optional[str] = ""
    bank_loan_ref_no: str
    bank_sanction_amount: float = 0.0
    bank_charges: float = 0.0
    bank_pledged_net_wt: float
    hq_vault_box_no: Optional[str] = ""
    bank_token_photo: Optional[str] = ""
    staff_id: Optional[int] = 1


@app.post("/api/hq/packet/partial-bank-pledge")
def submit_partial_bank_pledge(data: PartialBankPledgePayload):
    try:
        pkt_res = supabase.table("mg_gold_packets").select(PACKET_SAFE_COLS).eq("id", data.packet_id).execute()
        if not pkt_res.data:
            raise HTTPException(status_code=404, detail="பாக்கெட் விவரம் கிடைக்கவில்லை.")
        pkt = pkt_res.data[0]
        lno_label = pkt.get("loan_no") or f"#{pkt.get('id')}"

        if pkt.get("current_location") != "HQ_VAULT" or pkt.get("packet_status") != "AT_HQ_VAULT":
            raise HTTPException(
                status_code=400,
                detail=f"❌ பாக்கெட் ({lno_label}) தலைமையக லாக்கரில் (HQ_VAULT) இல்லை!"
            )

        if not data.company_bank_id or float(data.bank_sanction_amount or 0) <= 0:
            raise HTTPException(status_code=400, detail="நிறுவன வங்கி மற்றும் வங்கியில் பெற்ற தொகையைச் சரியாக உள்ளிடவும்.")
        if not data.bank_token_photo:
            raise HTTPException(status_code=400, detail="📸 வங்கி அளித்த டோக்கன் படத்தைக் கட்டாயம் பதிவேற்றவும்!")

        bk_res = supabase.table("mg_company_banks").select("bank_name, account_no").eq("id", int(data.company_bank_id)).execute()
        bank_name = f"{bk_res.data[0]['bank_name']} ({bk_res.data[0]['account_no']})" if bk_res.data else "Company Bank"

        locker_name = str(data.bank_locker_name or "").strip()
        if not locker_name and data.bank_locker_id:
            lk_res = supabase.table("mg_bank_lockers").select("locker_name, locker_no").eq("id", int(data.bank_locker_id)).execute()
            if lk_res.data:
                lk = lk_res.data[0]
                locker_name = lk.get("locker_name") or lk.get("locker_no") or ""
        if not locker_name:
            raise HTTPException(status_code=400, detail="🔐 வங்கி லாக்கர் பெயரைக் (Locker Name) கட்டாயம் தேர்வு செய்யவும்!")

        pledge_date = str(data.bank_pledge_date or datetime.now(IST).strftime("%Y-%m-%d")).strip()[:10]

        loan_id = pkt.get("loan_id")
        total_net_wt = float(pkt.get("net_weight") or 0)
        if total_net_wt <= 0 and loan_id:
            ln_res = supabase.table("mg_gold_loans").select("total_net_weight").eq("id", loan_id).execute()
            if ln_res.data:
                total_net_wt = float(ln_res.data[0].get("total_net_weight") or 0)

        bank_wt = round(float(data.bank_pledged_net_wt or 0), 3)
        if bank_wt <= 0:
            raise HTTPException(status_code=400, detail="வங்கி லாக்கருக்கு மாற்றும் நிகர எடையை (0-க்கு மேல்) உள்ளிடவும்.")
        if total_net_wt > 0 and bank_wt > total_net_wt:
            raise HTTPException(
                status_code=400,
                detail=f"வங்கி எடை ({bank_wt:.3f}g) பாக்கெட்டின் மொத்த நிகர எடையை ({total_net_wt:.3f}g) விட அதிகமாக இருக்கக் கூடாது."
            )

        hq_rem_wt = round(max(0.0, total_net_wt - bank_wt), 3) if total_net_wt > 0 else 0.0
        is_split = hq_rem_wt > 0.0009
        hq_box_clean = (data.hq_vault_box_no or "").strip() or None
        now_iso = datetime.now(IST).isoformat()

        split_note = (
            f"✂️ பகுதி எடை வங்கி லாக்கர் வைப்பு (வங்கி: {bank_wt:.3f}g | HQ மீதி: {hq_rem_wt:.3f}g | பெட்டி: {hq_box_clean or '-'})"
            if is_split else
            f"முழுப் பாக்கெட் வங்கி லாக்கர் வைப்பு ({bank_wt:.3f}g)"
        )

        # 2-வது HQ பணியாளர் சரிபார்ப்பிற்கு (PENDING_PLEDGE_VERIFY) அனுப்புதல்
        update_payload = {
            "bank_verify_status": "PENDING_PLEDGE_VERIFY",
            "bank_initiated_by": int(data.staff_id or 1),
            "bank_token_photo": data.bank_token_photo,
            "pending_request_type": "BANK_PLEDGE_VERIFY",
            "pending_request_status": "PENDING",
            "pending_request_data": {
                "bank_name": bank_name,
                "bank_locker_name": locker_name,
                "bank_loan_ref": data.bank_loan_ref_no.strip(),
                "bank_pledge_date": pledge_date,
                "total_received": float(data.bank_sanction_amount or 0),
                "bank_charges": float(data.bank_charges or 0),
                "company_bank_id": int(data.company_bank_id),
                "packet_count": 1,
                "is_partial_split": is_split,
                "total_net_wt": total_net_wt,
                "bank_pledged_net_wt": bank_wt,
                "hq_remaining_net_wt": hq_rem_wt,
                "hq_vault_box_no": hq_box_clean,
            },
            "audit_notes": f"{split_note} ({bank_name} - {locker_name} | நாள்: {pledge_date}) - 2-வது HQ சரிபார்ப்பு நிலுவை",
            "updated_at": now_iso,
        }

        supabase.table("mg_gold_packets").update(update_payload).eq("id", data.packet_id).execute()

        msg = (
            f"✅ பாக்கெட் {lno_label} (வங்கி: {bank_wt:.3f}g | HQ மீதி: {hq_rem_wt:.3f}g | நாள்: {pledge_date}) 2-வது HQ சரிபார்ப்பிற்கு அனுப்பப்பட்டது!"
            if is_split else
            f"✅ பாக்கெட் {lno_label} ({bank_wt:.3f}g | நாள்: {pledge_date}) 2-வது HQ சரிபார்ப்பிற்கு அனுப்பப்பட்டது!"
        )
        return {
            "status": "success",
            "message": msg,
            "data": {
                "total_net_wt": total_net_wt,
                "bank_pledged_net_wt": bank_wt,
                "hq_remaining_net_wt": hq_rem_wt,
                "is_partial_split": is_split,
            },
        }
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"பகுதிப் பாக்கெட் பதிவுப் பிழை: {str(e)}")


class MergeSplitPacketPayload(BaseModel):
    packet_id: int
    verified_total_net_wt: float
    staff_id: Optional[int] = 1
    remarks: Optional[str] = ""


@app.post("/api/hq/packet/merge-split")
def merge_split_packet_for_branch(data: MergeSplitPacketPayload):
    try:
        pkt_res = supabase.table("mg_gold_packets").select("*").eq("id", data.packet_id).execute()
        if not pkt_res.data:
            raise HTTPException(status_code=404, detail="பாக்கெட் விவரம் கிடைக்கவில்லை.")
        pkt = pkt_res.data[0]

        bank_wt = round(float(pkt.get("bank_pledged_net_wt") or 0), 3)
        hq_wt = round(float(pkt.get("hq_remaining_net_wt") or 0), 3)
        expected_total = round(bank_wt + hq_wt, 3)
        verified_wt = round(float(data.verified_total_net_wt or 0), 3)

        if abs(verified_wt - expected_total) > 0.005:
            raise HTTPException(
                status_code=400,
                detail=f"எடை பொருந்தவில்லை! எதிர்பார்க்கப்படும் மொத்த எடை: {expected_total:.3f}g (Bank {bank_wt:.3f}g + HQ {hq_wt:.3f}g), ஆனால் நீங்கள் உள்ளிட்டது: {verified_wt:.3f}g."
            )

        now_iso = datetime.now(IST).isoformat()
        supabase.table("mg_gold_packets").update({
            "packet_status": "AT_HQ_VAULT",
            "current_location": "HQ_VAULT",
            "is_partial_split": False,
            "split_merge_status": "MERGED_READY_FOR_BRANCH",
            "split_merged_at": now_iso,
            "split_merged_by": data.staff_id or 1,
            "updated_at": now_iso,
        }).eq("id", data.packet_id).execute()

        return {
            "status": "success",
            "message": f"✅ வங்கி லாக்கர் ({bank_wt:.3f}g) + HQ லாக்கர் ({hq_wt:.3f}g) = {verified_wt:.3f}g ஒன்றிணைக்கப்பட்டு கிளைக்கு அனுப்பத் தயாராக உள்ளது!"
        }
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"பாக்கெட் இணைப்புப் பிழை: {str(e)}")

# ==================== 💵 OTHER INCOME / RECEIPT (CASH + HQ APPROVAL) ====================

@app.post("/api/branch/income/create")
def create_branch_other_income(payload: dict):
    branch_id = int(payload.get("branch_id") or 0)
    txn_date = str(payload.get("txn_date") or datetime.now().strftime("%Y-%m-%d")).strip()
    income_head = str(payload.get("income_head") or "").strip()
    amount = float(payload.get("amount") or 0)
    remarks = str(payload.get("remarks") or "").strip()
    staff_id = int(payload.get("staff_id") or 1)

    if not branch_id or not income_head or amount <= 0:
        raise HTTPException(status_code=400, detail="கிளை, வருமானத் தலைப்பு மற்றும் சரியான தொகையை உள்ளிடவும்.")

    day_chk = supabase.table("mg_branch_cash_days").select("status").eq("branch_id", branch_id).eq("business_date", txn_date).execute()
    if day_chk.data and day_chk.data[0].get("status") == "CLOSED":
        raise HTTPException(status_code=400, detail=f"⚠️ {txn_date} நாளுக்கான மாலை கணக்கு ஏற்கனவே பூட்டப்பட்டுவிட்டது!")

    res = supabase.table("mg_other_incomes").insert({
        "branch_id": branch_id,
        "txn_date": txn_date,
        "income_head": income_head,
        "amount": amount,
        "payment_mode": "CASH",
        "remarks": remarks,
        "status": "PENDING",
        "created_by": staff_id,
    }).execute()

    return {
        "status": "success",
        "message": f"₹{amount:,.2f} ({income_head}) வரவுப் பதிவு HQ ஒப்புதலுக்கு அனுப்பப்பட்டது!",
        "data": res.data[0] if res.data else {}
    }
@app.get("/api/branch/incomes")
def get_branch_other_incomes(branch_id: int, date_str: str = ""):
    q = supabase.table("mg_other_incomes").select("*").eq("branch_id", branch_id)
    if date_str:
        q = q.eq("txn_date", date_str)
    rows = q.order("id", desc=True).limit(50).execute().data or []
    return {"status": "success", "data": rows}


@app.get("/api/hq/pending-incomes")
def get_hq_pending_other_incomes():
    rows = (
        supabase.table("mg_other_incomes")
        .select("*")
        .eq("status", "PENDING")
        .order("id", desc=True)
        .execute()
        .data or []
    )
    branches = supabase.table("mg_branches").select("id, branch_name").execute().data or []
    b_map = {b["id"]: b["branch_name"] for b in branches}
    for r in rows:
        r["branch_name"] = b_map.get(r.get("branch_id"), f"Branch #{r.get('branch_id')}")
    return {"status": "success", "data": rows}


@app.post("/api/hq/approve-income")
def approve_or_reject_other_income(payload: dict):
    income_id = int(payload.get("income_id") or 0)
    action = str(payload.get("action") or "").upper()
    admin_id = int(payload.get("admin_id") or 1)

    if not income_id or action not in ("APPROVE", "REJECT"):
        raise HTTPException(status_code=400, detail="தவறான கோரிக்கை.")

    new_status = "APPROVED" if action == "APPROVE" else "REJECTED"
    supabase.table("mg_other_incomes").update({
        "status": new_status,
        "approved_by": admin_id,
        "approved_at": datetime.now().isoformat(),
    }).eq("id", income_id).execute()

    msg = "✅ இதர வரவு HQ ஒப்புதல் வழங்கப்பட்டது!" if action == "APPROVE" else "❌ இதர வரவு நிராகரிக்கப்பட்டது."
    return {"status": "success", "message": msg}

# ==============================================================================
# 🤝 AGENT REFERRAL, 4-LEVEL HIERARCHY & 50/50 ROLLING PAYOUT ENGINE (/agent)
# ==============================================================================

@app.get("/agent", include_in_schema=False)
def serve_agent_portal():
    if os.path.exists("static/agent.html"):
        return FileResponse(
            "static/agent.html",
            headers={"Cache-Control": "no-store, no-cache, must-revalidate, max-age=0"},
        )
    raise HTTPException(status_code=404, detail="Agent portal page not found.")


def _norm_mobile_10(mob: str) -> str:
    digits = re.sub(r"\D", "", str(mob or ""))
    return digits[-10:] if len(digits) >= 10 else digits


def _norm_id_str(val: str) -> str:
    return re.sub(r"[\s\-]", "", str(val or "")).upper()


def _check_existing_customer_by_mobile_or_id(mobile: str, id_no: str):
    """மொபைல் எண் அல்லது ஆதார்/அடையாள எண் இரண்டில் ஏதேனும் ஒன்று பொருந்தினாலும் பழைய வாடிக்கையாளராகக் கண்டறிதல்"""
    m10 = _norm_mobile_10(mobile)
    id_clean = _norm_id_str(id_no)

    if len(m10) == 10:
        c_mob = supabase.table("mg_customers").select("id, name, mobile, id_proof_no").ilike("mobile", f"%{m10}%").limit(1).execute().data or []
        if c_mob:
            return True, c_mob[0]["id"], c_mob[0].get("name") or "Existing Customer"

    if id_clean and len(id_clean) >= 6:
        c_id = supabase.table("mg_customers").select("id, name, mobile, id_proof_no").ilike("id_proof_no", f"%{id_clean}%").limit(1).execute().data or []
        if c_id:
            return True, c_id[0]["id"], c_id[0].get("name") or "Existing Customer"

    return False, None, None


def _recalculate_agent_level(agent_id: int):
    """வணிக அளவு & இணைத்த ஏஜென்ட்கள் எண்ணிக்கை அடிப்படையில் 4 நிலைப் பதவி உயர்வு"""
    try:
        ag_res = supabase.table("mg_agents").select("*").eq("id", agent_id).execute().data or []
        if not ag_res:
            return
        ag = ag_res[0]
        cur_lvl = int(ag.get("agent_level") or 1)

        leads = supabase.table("mg_agent_leads").select("actual_business_value").eq("agent_id", agent_id).eq("status", "CONVERTED").execute().data or []
        conv_count = len(leads)
        total_biz = sum(float(x.get("actual_business_value") or 0) for x in leads)

        sub_agents = supabase.table("mg_agents").select("id").eq("parent_agent_id", agent_id).eq("status", "APPROVED").execute().data or []
        sub_cnt = len(sub_agents)

        new_lvl, new_title = 1, "Business Associate"
        if sub_cnt >= 15 and total_biz >= 5000000:
            new_lvl, new_title = 4, "Chief Business Partner"
        elif sub_cnt >= 5 and total_biz >= 1500000:
            new_lvl, new_title = 3, "Team Leader"
        elif conv_count >= 10 or total_biz >= 500000:
            new_lvl, new_title = 2, "Senior Associate"

        if new_lvl > cur_lvl:
            supabase.table("mg_agents").update({
                "agent_level": new_lvl,
                "level_title": new_title
            }).eq("id", agent_id).execute()
    except Exception as e:
        print("Agent level calc note:", e)


@app.post("/api/agent/register")
def register_new_agent(data: dict):
    try:
        full_name = str(data.get("full_name") or "").strip()
        mobile = _norm_mobile_10(data.get("mobile") or "")
        password = str(data.get("password") or "").strip()
        address = str(data.get("address") or "").strip()
        id_no = _norm_id_str(data.get("id_proof_no") or "")
        pan_no = _norm_id_str(data.get("pan_no") or "")
        parent_code = str(data.get("parent_agent_code") or "").strip().upper()

        if not full_name or len(mobile) != 10 or not password or not address or not id_no or not pan_no:
            raise HTTPException(status_code=400, detail="பெயர், 10 இலக்க மொபைல், கடவுச்சொல், முகவரி, ஆதார்/ID எண் மற்றும் PAN எண் கட்டாயம்.")

        dup = supabase.table("mg_agents").select("id").eq("mobile", mobile).execute().data or []
        if dup:
            raise HTTPException(status_code=400, detail="இந்த மொபைல் எண்ணில் ஏற்கனவே ஏஜென்ட் பதிவு உள்ளது!")

        parent_id = None
        if parent_code:
            p_res = supabase.table("mg_agents").select("id").eq("agent_code", parent_code).eq("status", "APPROVED").execute().data or []
            if p_res:
                parent_id = p_res[0]["id"]

        cnt = len(supabase.table("mg_agents").select("id").execute().data or []) + 1
        agent_code = f"AGT/{cnt:04d}"

        ins = supabase.table("mg_agents").insert({
            "agent_code": agent_code,
            "full_name": full_name,
            "mobile": mobile,
            "password": password,
            "address": address,
            "id_proof_type": str(data.get("id_proof_type") or "Aadhaar").strip(),
            "id_proof_no": id_no,
            "pan_no": pan_no,
            "bank_account_name": str(data.get("bank_account_name") or full_name).strip(),
            "bank_account_no": str(data.get("bank_account_no") or "").strip(),
            "bank_ifsc": str(data.get("bank_ifsc") or "").strip().upper(),
            "bank_name": str(data.get("bank_name") or "").strip(),
            "agent_photo": data.get("agent_photo"),
            "id_proof_photo": data.get("id_proof_photo"),
            "pan_photo": data.get("pan_photo"),
            "payment_ref_no": str(data.get("payment_ref_no") or "").strip(),
            "payment_proof_photo": data.get("payment_proof_photo"),
            "reg_fee_base": 500.00,
            "reg_gst_amount": 90.00,
            "reg_total_paid": 590.00,
            "parent_agent_id": parent_id,
            "preferred_branch_id": int(data.get("preferred_branch_id") or 1),
            "agent_level": 1,
            "level_title": "Business Associate",
            "status": "PENDING",
        }).execute()

        return {
            "status": "success",
            "message": f"✅ ஏஜென்ட் விண்ணப்பம் ({agent_code}) சமர்ப்பிக்கப்பட்டது! ₹500 + GST (₹590) சரிபார்த்து HQ ஒப்புதல் அளித்ததும் உள்நுழையலாம்.",
            "agent_code": agent_code,
            "data": ins.data[0] if ins.data else {}
        }
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"ஏஜென்ட் பதிவுப் பிழை: {str(e)}")


@app.post("/api/agent/login")
def agent_portal_login(data: dict):
    try:
        login_id = str(data.get("login_id") or "").strip()
        password = str(data.get("password") or "").strip()
        if not login_id or not password:
            raise HTTPException(status_code=400, detail="Agent ID / Mobile மற்றும் கடவுச்சொல் உள்ளிடவும்.")

        # முதலில் Agent Code மூலம் தேடுதல், இல்லையெனில் 10 இலக்க மொபைல் எண் மூலம் தேடுதல்
        res = supabase.table("mg_agents").select("*").eq("agent_code", login_id.upper()).limit(1).execute().data or []
        if not res:
            m10 = _norm_mobile_10(login_id)
            if m10:
                res = supabase.table("mg_agents").select("*").eq("mobile", m10).limit(1).execute().data or []

        if not res:
            raise HTTPException(status_code=404, detail="இந்த Agent ID அல்லது மொபைல் எண்ணில் பதிவு ஏதுமில்லை. முதலில் புதிய ஏஜென்ட் பதிவு செய்யவும்.")

        ag = res[0]
        if str(ag.get("password") or "").strip() != password:
            raise HTTPException(status_code=401, detail="கடவுச்சொல் (Password) தவறானது! சரியான கடவுச்சொல்லை உள்ளிடவும்.")

        st = str(ag.get("status") or "PENDING").upper()
        if st == "PENDING":
            raise HTTPException(status_code=403, detail="⏳ உங்கள் ஏஜென்ட் கணக்கு & ₹590 கட்டணம் இன்னும் HQ ஒப்புதலுக்குக் காத்திருக்கிறது. HQ Approvals பக்கத்தில் Approve செய்த பின் உள்நுழையவும்.")
        if st != "APPROVED":
            raise HTTPException(status_code=403, detail="🚫 உங்கள் ஏஜென்ட் கணக்கு முடக்கப்பட்டுள்ளது / நிராகரிக்கப்பட்டுள்ளது.")

        heavy_cols = {"password", "agent_photo", "id_proof_photo", "pan_photo", "payment_proof_photo"}
        ag_safe = {k: v for k, v in ag.items() if k not in heavy_cols}
        return {"status": "success", "agent": ag_safe}
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"உள்நுழைவு சர்வர் பிழை: {str(e)}")


@app.get("/api/agent/{agent_id}/dashboard")
def get_agent_dashboard(agent_id: int):
    ag_res = supabase.table("mg_agents").select("*").eq("id", agent_id).execute().data or []
    if not ag_res:
        raise HTTPException(status_code=404, detail="ஏஜென்ட் கிடைக்கவில்லை.")
    ag = {k: v for k, v in ag_res[0].items() if k != "password"}

    branches = supabase.table("mg_branches").select("id, branch_name, branch_code").execute().data or []
    b_map = {b["id"]: b["branch_name"] for b in branches}

    rules = supabase.table("mg_agent_commission_rules").select("*").eq("is_active", True).order("id").execute().data or []
    leads = supabase.table("mg_agent_leads").select("*").eq("agent_id", agent_id).order("id", desc=True).limit(200).execute().data or []
    for l in leads:
        l["branch_name"] = b_map.get(l.get("branch_id"), f"Branch #{l.get('branch_id')}")

    comms = supabase.table("mg_agent_commission_ledger").select("*").eq("agent_id", agent_id).order("id", desc=True).limit(300).execute().data or []
    payouts = supabase.table("mg_agent_payouts").select("*").eq("agent_id", agent_id).order("id", desc=True).limit(50).execute().data or []
    sub_agents = supabase.table("mg_agents").select("id, agent_code, full_name, mobile, agent_level, level_title, status, created_at").eq("parent_agent_id", agent_id).execute().data or []

    unpaid_half_1 = sum(float(c.get("half_1_amount") or 0) for c in comms if not c.get("half_1_paid"))
    unpaid_half_2 = sum(float(c.get("half_2_amount") or 0) for c in comms if not c.get("half_2_paid"))
    total_earned = sum(float(c.get("gross_commission") or 0) for c in comms)

    return {
        "status": "success",
        "agent": ag,
        "branches": branches,
        "rules": rules,
        "summary": {
            "total_leads": len(leads),
            "converted_leads": sum(1 for x in leads if x.get("status") == "CONVERTED"),
            "sub_agents_count": len(sub_agents),
            "total_earned": round(total_earned, 2),
            "unpaid_half_1": round(unpaid_half_1, 2),
            "unpaid_half_2": round(unpaid_half_2, 2),
        },
        "leads": leads,
        "commissions": comms,
        "payouts": payouts,
        "sub_agents": sub_agents
    }


@app.get("/api/agent/check-customer")
def api_agent_check_customer(mobile: str = "", id_no: str = ""):
    is_old, cid, cname = _check_existing_customer_by_mobile_or_id(mobile, id_no)
    return {
        "status": "success",
        "is_existing_customer": is_old,
        "customer_name": cname if is_old else None,
        "message": f"⚠️ பழைய வாடிக்கையாளர் ({cname}) — பிசினஸ் கமிஷன் உண்டு (புதிய வாடிக்கையாளர் போனஸ் இல்லை)." if is_old else "✅ புதிய வாடிக்கையாளர் — பிசினஸ் கமிஷன் + புதிய வாடிக்கையாளர் போனஸ் இரண்டும் கிடைக்கும்!"
    }


def _get_gss_and_rd_schemes_list():
    gss_list, rd_list = [], []
    for tbl in ("mg_savings_schemes", "mg_gss_schemes"):
        try:
            rows = supabase.table(tbl).select("*").order("id").execute().data or []
            if rows:
                for r in rows:
                    if r.get("is_active") is False:
                        continue
                    sname = r.get("scheme_name") or r.get("name") or r.get("title") or f"GSS Scheme #{r['id']}"
                    gss_list.append({"id": int(r["id"]), "scheme_name": sname})
                break
        except Exception:
            pass

    for tbl in ("mg_rd_schemes",):
        try:
            rows = supabase.table(tbl).select("*").order("id").execute().data or []
            if rows:
                for r in rows:
                    if r.get("is_active") is False:
                        continue
                    sname = r.get("scheme_name") or r.get("name") or r.get("title") or f"RD Scheme #{r['id']}"
                    rd_list.append({"id": int(r["id"]), "scheme_name": sname})
                break
        except Exception:
            pass

    # கமிஷன் விதிகளில் கூடுதலாகச் சேர்க்கப்பட்ட திட்டங்களையும் இணைத்தல்
    try:
        rule_rows = supabase.table("mg_agent_commission_rules").select("product_code, scheme_id, scheme_name").eq("is_active", True).execute().data or []
        gss_ids = {x["id"] for x in gss_list}
        rd_ids = {x["id"] for x in rd_list}
        for rr in rule_rows:
            sid = rr.get("scheme_id")
            if not sid:
                continue
            sid = int(sid)
            sname = rr.get("scheme_name") or f"Scheme #{sid}"
            if rr.get("product_code") == "GSS_JOIN" and sid not in gss_ids:
                gss_list.append({"id": sid, "scheme_name": sname})
                gss_ids.add(sid)
            elif rr.get("product_code") == "RD_JOIN" and sid not in rd_ids:
                rd_list.append({"id": sid, "scheme_name": sname})
                rd_ids.add(sid)
    except Exception:
        pass

    return gss_list, rd_list

@app.get("/api/agent/schemes")
def get_agent_product_schemes():
    gss_list, rd_list = _get_gss_and_rd_schemes_list()
    return {"status": "success", "gss_schemes": gss_list, "rd_schemes": rd_list}


@app.post("/api/agent/leads/create")
def create_agent_customer_lead(data: dict):
    agent_id = int(data.get("agent_id") or 0)
    branch_id = int(data.get("branch_id") or 0)
    cust_name = str(data.get("customer_name") or "").strip()
    mobile = _norm_mobile_10(data.get("mobile") or "")
    id_no = _norm_id_str(data.get("aadhaar_or_id_no") or "")
    address = str(data.get("customer_address") or "").strip()
    product_code = str(data.get("product_code") or "GL_NEW").strip().upper()
    exp_val = float(data.get("expected_amount_or_grams") or 0)

    raw_scheme_id = data.get("scheme_id")
    scheme_id = int(raw_scheme_id) if raw_scheme_id not in (None, "", 0, "0") else None
    scheme_name = str(data.get("scheme_name") or "").strip() or None

    if not agent_id or not branch_id or not cust_name or len(mobile) != 10 or not address:
        raise HTTPException(status_code=400, detail="வாடிக்கையாளர் பெயர், 10 இலக்க மொபைல், முகவரி மற்றும் கிளையை உள்ளிடவும்.")

    if product_code in ("GSS_JOIN", "RD_JOIN"):
        gss_list, rd_list = _get_gss_and_rd_schemes_list()
        avail = gss_list if product_code == "GSS_JOIN" else rd_list
        if avail and not scheme_id:
            raise HTTPException(status_code=400, detail="GSS / RD சேமிப்புத் திட்டத்திற்கு குறிப்பிட்ட திட்டத்தை (Scheme) கட்டாயம் தேர்வு செய்யவும்.")
        if scheme_id and not scheme_name:
            found = next((s for s in avail if int(s["id"]) == scheme_id), None)
            if found:
                scheme_name = found["scheme_name"]
    else:
        scheme_id = None
        scheme_name = None

    is_old, matched_cid, _ = _check_existing_customer_by_mobile_or_id(mobile, id_no)
    cnt = len(supabase.table("mg_agent_leads").select("id").execute().data or []) + 1
    lead_code = f"AGL/{datetime.now(IST).strftime('%y%m')}/{cnt:05d}"

    ins = supabase.table("mg_agent_leads").insert({
        "lead_code": lead_code,
        "agent_id": agent_id,
        "branch_id": branch_id,
        "customer_name": cust_name,
        "mobile": mobile,
        "aadhaar_or_id_no": id_no or None,
        "customer_address": address,
        "product_code": product_code,
        "scheme_id": scheme_id,
        "scheme_name": scheme_name,
        "expected_amount_or_grams": exp_val,
        "is_existing_customer": is_old,
        "matched_customer_id": matched_cid,
        "status": "NEW_LEAD",
    }).execute()

    tag_txt = "பழைய வாடிக்கையாளர்" if is_old else "புதிய வாடிக்கையாளர்"
    sch_txt = f" | {scheme_name}" if scheme_name else ""
    return {
        "status": "success",
        "message": f"✅ வாடிக்கையாளர் விவரம் ({lead_code} | {tag_txt}{sch_txt}) தேர்வு செய்த கிளைக்கு அனுப்பப்பட்டது!",
        "data": ins.data[0] if ins.data else {}
    }


# ==================== கிளை & தலைமையக API-கள் ====================

@app.get("/api/branch/agent-leads")
def get_branch_agent_leads(branch_id: int):
    leads = supabase.table("mg_agent_leads").select("*").eq("branch_id", branch_id).order("id", desc=True).limit(100).execute().data or []
    agents = supabase.table("mg_agents").select("id, agent_code, full_name, mobile, level_title").execute().data or []
    a_map = {a["id"]: a for a in agents}
    for l in leads:
        ag = a_map.get(l.get("agent_id"), {})
        l["agent_code"] = ag.get("agent_code", "-")
        l["agent_name"] = ag.get("full_name", "-")
        l["agent_mobile"] = ag.get("mobile", "-")
    return {"status": "success", "data": leads}


@app.post("/api/branch/agent-lead/convert")
def convert_branch_agent_lead(data: dict):
    lead_id = int(data.get("lead_id") or 0)
    action = str(data.get("action") or "CONVERT").upper()
    biz_ref = str(data.get("business_ref_no") or "").strip().upper()
    biz_val = float(data.get("actual_business_value") or 0)
    remarks = str(data.get("branch_remarks") or "").strip()
    staff_id = int(data.get("staff_id") or 1)

    l_res = supabase.table("mg_agent_leads").select("*").eq("id", lead_id).execute().data or []
    if not l_res:
        raise HTTPException(status_code=404, detail="லீடு கிடைக்கவில்லை.")
    lead = l_res[0]
    if lead.get("status") == "CONVERTED":
        raise HTTPException(status_code=400, detail="இந்த லீடு ஏற்கனவே பிசினஸாக மாற்றப்பட்டுவிட்டது!")

    if action == "REJECT":
        supabase.table("mg_agent_leads").update({
            "status": "REJECTED",
            "branch_remarks": remarks or "கிளையால் நிராகரிக்கப்பட்டது",
            "converted_by_staff_id": staff_id,
            "converted_at": datetime.now(IST).isoformat()
        }).eq("id", lead_id).execute()
        return {"status": "success", "message": "லீடு நிராகரிக்கப்பட்டது."}

    if not biz_ref or biz_val <= 0:
        raise HTTPException(status_code=400, detail="பிசினஸ் ரசீது/கடன் எண் மற்றும் பிசினஸ் தொகை/கிராம் அளவை உள்ளிடவும்.")

    ag_res = supabase.table("mg_agents").select("*").eq("id", lead["agent_id"]).execute().data or []
    if not ag_res:
        raise HTTPException(status_code=404, detail="ஏஜென்ட் கிடைக்கவில்லை.")
    agent = ag_res[0]
    lvl = int(agent.get("agent_level") or 1)

    p_code = str(lead["product_code"] or "").upper()
    raw_sid = data.get("scheme_id") if data.get("scheme_id") not in (None, "", 0, "0") else lead.get("scheme_id")
    final_scheme_id = int(raw_sid) if raw_sid not in (None, "", 0, "0") else None
    final_scheme_name = lead.get("scheme_name")

    if p_code in ("GSS_JOIN", "RD_JOIN") and final_scheme_id:
        gss_list, rd_list = _get_gss_and_rd_schemes_list()
        avail = gss_list if p_code == "GSS_JOIN" else rd_list
        found = next((s for s in avail if int(s["id"]) == final_scheme_id), None)
        if found:
            final_scheme_name = found["scheme_name"]

    rules = supabase.table("mg_agent_commission_rules").select("*").execute().data or []
    rule = None
    # RD மற்றும் GSS-க்கு மட்டும் திட்டத்தின் (scheme_id) அடிப்படையில் விதியைத் தேடுதல்
    if p_code in ("GSS_JOIN", "RD_JOIN") and final_scheme_id:
        rule = next(
            (r for r in rules if r["product_code"] == p_code and r.get("scheme_id") is not None and int(r["scheme_id"]) == final_scheme_id),
            None
        )
    if not rule:
        rule = next((r for r in rules if r["product_code"] == p_code and r.get("scheme_id") is None), None)
    if not rule:
        rule = next((r for r in rules if r["product_code"] == p_code), {})

    rate_key = f"l{min(4, max(1, lvl))}_rate"
    rate_val = float(rule.get(rate_key) or 0)
    calc_type = str(rule.get("calc_type") or "PERCENT").upper()

    if calc_type == "PERCENT":
        comm_amt = round((biz_val * rate_val) / 100.0, 2)
    elif calc_type == "PER_GRAM":
        comm_amt = round(biz_val * rate_val, 2)
    else:
        comm_amt = round(rate_val, 2)

    biz_month = datetime.now(IST).strftime("%Y-%m")
    today_str = datetime.now(IST).strftime("%Y-%m-%d")
    sch_label = f" [{final_scheme_name}]" if final_scheme_name else ""

    def _credit_50_50(target_agent_id: int, c_type: str, gross: float, note: str):
        if gross <= 0:
            return
        h1 = round(gross / 2.0, 2)
        h2 = round(gross - h1, 2)
        supabase.table("mg_agent_commission_ledger").insert({
            "agent_id": target_agent_id,
            "lead_id": lead_id,
            "biz_month": biz_month,
            "commission_type": c_type,
            "ref_no": biz_ref,
            "gross_commission": gross,
            "half_1_amount": h1,
            "half_2_amount": h2,
            "remarks": note
        }).execute()

    _credit_50_50(agent["id"], "DIRECT_BIZ", comm_amt, f"{p_code}{sch_label} ({biz_ref})")

    if not lead.get("is_existing_customer"):
        nc_rule = next((r for r in rules if r["product_code"] == "NEW_CUSTOMER_BONUS"), {})
        nc_bonus = float(nc_rule.get(rate_key) or 0)
        _credit_50_50(agent["id"], "NEW_CUST_BONUS", nc_bonus, f"புதிய வாடிக்கையாளர் போனஸ் ({lead['customer_name']})")

    if agent.get("parent_agent_id"):
        p_res = supabase.table("mg_agents").select("*").eq("id", agent["parent_agent_id"]).execute().data or []
        if p_res and int(p_res[0].get("agent_level") or 1) >= 3:
            ov_pct = float(rule.get("team_override_pct") or 0)
            ov_amt = round((comm_amt * ov_pct) / 100.0, 2)
            _credit_50_50(p_res[0]["id"], "TEAM_OVERRIDE", ov_amt, f"குழு கமிஷன்: {agent['agent_code']} ({biz_ref})")

    branch_pts = float(rule.get("branch_incentive_points") or 0)
    if branch_pts > 0:
        cfg = get_active_incentive_settings()
        pt_val = float(cfg.get("point_value_inr") or 10.0)
        supabase.table("mg_staff_incentive_ledger").insert({
            "branch_id": lead["branch_id"],
            "staff_id": staff_id,
            "txn_date": today_str,
            "txn_type": "AGENT_LEAD",
            "ref_no": biz_ref,
            "source_type": "DIRECT",
            "share_percent": 100.0,
            "points": branch_pts,
            "point_value_inr": pt_val,
            "incentive_amount": round(branch_pts * pt_val, 2),
            "remarks": f"ஏஜென்ட் ({agent['agent_code']}) லீடு மாற்றம்{sch_label} ({lead['lead_code']})"
        }).execute()

    supabase.table("mg_agent_leads").update({
        "status": "CONVERTED",
        "scheme_id": final_scheme_id,
        "scheme_name": final_scheme_name,
        "business_ref_no": biz_ref,
        "actual_business_value": biz_val,
        "branch_remarks": remarks,
        "converted_by_staff_id": staff_id,
        "converted_at": datetime.now(IST).isoformat()
    }).eq("id", lead_id).execute()

    _recalculate_agent_level(agent["id"])
    return {
        "status": "success",
        "message": f"✅ பிசினஸ் உறுதி செய்யப்பட்டது!{sch_label} ஏஜென்ட் கமிஷன் ₹{comm_amt:,.2f} (50/50 சுழற்சி) மற்றும் கிளைப் புள்ளிகள் ({branch_pts} pts) வழங்கப்பட்டன."
    }


@app.get("/api/hq/agents-overview") # உங்கள் existing route decorator அப்படியே இருக்கட்டும்
def get_hq_agents_overview():
    try:
        res = _retry_db_read(
            lambda: supabase.table("mg_agents")
            .select("id,name,mobile,branch_id,status,created_at")
            .order("id", desc=True)
            .execute()
        )
        agents = (res.data if res else None) or []
        return {"status": "success", "agents": agents}
    except Exception as e:
        err_msg = str(e)
        if "522" in err_msg or "timed out" in err_msg.lower() or "connection terminated" in err_msg.lower():
            raise HTTPException(
                status_code=503,
                detail="Supabase தரவுத்தளம் தற்காலிகமாக தாமதமாகிறது (522). சிறிது நேரம் கழித்து மீண்டும் முயற்சிக்கவும்."
            )
        raise HTTPException(status_code=500, detail=f"Agents overview பிழை: {err_msg}")


@app.post("/api/hq/agent/decide")
def hq_approve_or_reject_agent(data: dict):
    agent_id = int(data.get("agent_id") or 0)
    action = str(data.get("action") or "").upper()
    admin_id = int(data.get("admin_id") or 1)
    ag_res = supabase.table("mg_agents").select("*").eq("id", agent_id).execute().data or []
    if not ag_res:
        raise HTTPException(status_code=404, detail="ஏஜென்ட் கிடைக்கவில்லை.")
    ag = ag_res[0]

    new_st = "APPROVED" if action == "APPROVE" else "REJECTED"
    supabase.table("mg_agents").update({
        "status": new_st,
        "approved_by": admin_id,
        "approved_at": datetime.now(IST).isoformat()
    }).eq("id", agent_id).execute()

    # புதிய ஏஜென்ட் இணைப்பு போனஸ் (Parent Agent இருந்தால்)
    if new_st == "APPROVED" and ag.get("parent_agent_id"):
        r_res = supabase.table("mg_agent_commission_rules").select("*").eq("product_code", "NEW_AGENT_BONUS").execute().data or []
        p_res = supabase.table("mg_agents").select("agent_level").eq("id", ag["parent_agent_id"]).execute().data or []
        if r_res and p_res:
            p_lvl = min(4, max(1, int(p_res[0].get("agent_level") or 1)))
            bonus = float(r_res[0].get(f"l{p_lvl}_rate") or 0)
            if bonus > 0:
                h1 = round(bonus / 2.0, 2)
                h2 = round(bonus - h1, 2)
                supabase.table("mg_agent_commission_ledger").insert({
                    "agent_id": ag["parent_agent_id"],
                    "biz_month": datetime.now(IST).strftime("%Y-%m"),
                    "commission_type": "NEW_AGENT_BONUS",
                    "ref_no": ag["agent_code"],
                    "gross_commission": bonus,
                    "half_1_amount": h1,
                    "half_2_amount": h2,
                    "remarks": f"புதிய ஏஜென்ட் இணைப்பு போனஸ் ({ag['agent_code']} - {ag['full_name']})"
                }).execute()
        _recalculate_agent_level(ag["parent_agent_id"])

    return {"status": "success", "message": f"✅ ஏஜென்ட் {ag['agent_code']} நிலை '{new_st}' என மாற்றப்பட்டது!"}


@app.post("/api/hq/agent-rules/save")
def hq_save_agent_commission_rule(data: dict):
    rule_id = int(data.get("id") or 0)
    supabase.table("mg_agent_commission_rules").update({
        "calc_type": str(data.get("calc_type") or "PERCENT").upper(),
        "l1_rate": float(data.get("l1_rate") or 0),
        "l2_rate": float(data.get("l2_rate") or 0),
        "l3_rate": float(data.get("l3_rate") or 0),
        "l4_rate": float(data.get("l4_rate") or 0),
        "team_override_pct": float(data.get("team_override_pct") or 0),
        "branch_incentive_points": float(data.get("branch_incentive_points") or 0),
        "updated_at": datetime.now(IST).isoformat()
    }).eq("id", rule_id).execute()
    return {"status": "success", "message": "✅ புராடக்ட் கமிஷன் & கிளைப் புள்ளி விதிகள் புதுப்பிக்கப்பட்டன!"}

@app.post("/api/hq/agent-rules/add-scheme")
def hq_add_scheme_commission_rule(data: dict):
    p_code = str(data.get("product_code") or "").strip().upper()
    scheme_id = int(data.get("scheme_id") or 0)
    scheme_name = str(data.get("scheme_name") or "").strip()
    if p_code not in ("GSS_JOIN", "RD_JOIN") or not scheme_id or not scheme_name:
        raise HTTPException(status_code=400, detail="GSS_JOIN அல்லது RD_JOIN, திட்ட எண் (Scheme ID) மற்றும் திட்டப் பெயரை உள்ளிடவும்.")

    prefix = "GSS" if p_code == "GSS_JOIN" else "RD"
    dup = supabase.table("mg_agent_commission_rules").select("id").eq("product_code", p_code).eq("scheme_id", scheme_id).execute().data or []
    if dup:
        raise HTTPException(status_code=400, detail=f"{scheme_name} திட்டம் ஏற்கனவே பட்டியலில் உள்ளது!")

    supabase.table("mg_agent_commission_rules").insert({
        "product_code": p_code,
        "product_name": f"{prefix} — {scheme_name}",
        "scheme_id": scheme_id,
        "scheme_name": scheme_name,
        "calc_type": "FLAT",
        "l1_rate": 150.0,
        "l2_rate": 200.0,
        "l3_rate": 250.0,
        "l4_rate": 300.0,
        "team_override_pct": 10.0,
        "branch_incentive_points": 3.0,
        "is_active": True
    }).execute()
    return {"status": "success", "message": f"✅ '{prefix} — {scheme_name}' கமிஷன் விதி சேர்க்கப்பட்டது!"}


@app.get("/api/hq/agent-payouts/preview")
def preview_5th_date_agent_payouts(target_month: str):
    """
    target_month (YYYY-MM): அந்த மாத 5-ம் தேதி பட்டுவாடா கணக்கு
    = முந்தைய மாதத்தின் மீதி 50% (half_2) + நடப்பு மாதத்தின் முதல் 50% (half_1)
    """
    dt_curr = datetime.strptime(f"{target_month}-01", "%Y-%m-%d")
    prev_month = (dt_curr - timedelta(days=1)).strftime("%Y-%m")

    agents = supabase.table("mg_agents").select("id, agent_code, full_name, mobile, bank_name, bank_account_no, bank_ifsc, pan_no").eq("status", "APPROVED").execute().data or []
    comms = supabase.table("mg_agent_commission_ledger").select("*").execute().data or []

    rows = []
    for ag in agents:
        aid = ag["id"]
        prev_half2 = sum(float(c.get("half_2_amount") or 0) for c in comms if c["agent_id"] == aid and c["biz_month"] == prev_month and not c.get("half_2_paid"))
        curr_half1 = sum(float(c.get("half_1_amount") or 0) for c in comms if c["agent_id"] == aid and c["biz_month"] == target_month and not c.get("half_1_paid"))
        total_pay = round(prev_half2 + curr_half1, 2)
        if total_pay > 0:
            rows.append({
                **ag,
                "prev_month": prev_month,
                "curr_month": target_month,
                "prev_month_half_2": round(prev_half2, 2),
                "curr_month_half_1": round(curr_half1, 2),
                "total_payout": total_pay
            })
    return {"status": "success", "prev_month": prev_month, "curr_month": target_month, "data": rows}


@app.post("/api/hq/agent-payouts/mark-paid")
def execute_5th_date_agent_payout(data: dict):
    agent_id = int(data.get("agent_id") or 0)
    target_month = str(data.get("curr_month") or "").strip()
    prev_month = str(data.get("prev_month") or "").strip()
    prev_amt = float(data.get("prev_month_half_2") or 0)
    curr_amt = float(data.get("curr_month_half_1") or 0)
    tot_amt = round(prev_amt + curr_amt, 2)
    utr = str(data.get("utr_ref_no") or "").strip()
    admin_id = int(data.get("admin_id") or 1)

    if tot_amt <= 0 or not utr:
        raise HTTPException(status_code=400, detail="சரியான பட்டுவாடா தொகை மற்றும் வங்கி UTR எண்ணை உள்ளிடவும்.")

    p_ins = supabase.table("mg_agent_payouts").insert({
        "payout_month": target_month,
        "payout_date": datetime.now(IST).strftime("%Y-%m-%d"),
        "agent_id": agent_id,
        "prev_month_half_amount": prev_amt,
        "curr_month_half_amount": curr_amt,
        "total_payout_amount": tot_amt,
        "utr_ref_no": utr,
        "paid_by": admin_id
    }).execute()
    pid = p_ins.data[0]["id"] if p_ins.data else None

    supabase.table("mg_agent_commission_ledger").update({"half_2_paid": True, "half_2_payout_id": pid}).eq("agent_id", agent_id).eq("biz_month", prev_month).eq("half_2_paid", False).execute()
    supabase.table("mg_agent_commission_ledger").update({"half_1_paid": True, "half_1_payout_id": pid}).eq("agent_id", agent_id).eq("biz_month", target_month).eq("half_1_paid", False).execute()

    return {"status": "success", "message": f"✅ ₹{tot_amt:,.2f} (முந்தைய 50%: ₹{prev_amt:,.2f} + நடப்பு 50%: ₹{curr_amt:,.2f}) பட்டுவாடா பதிவு செய்யப்பட்டது!"}

# ==============================================================================
# 👑 DIRECTOR / OWNER CAPITAL & DRAWINGS LEDGER APIs (ROLE-BASED PERMISSIONS)
# ==============================================================================

def _get_director_staff_perms(staff_id: Optional[int]) -> dict:
    if not staff_id:
        return {"branch": False, "hq": False}
    try:
        res = (
            supabase.table("mg_staff_users")
            .select("role_key, can_manage_users, can_access_director_branch, can_access_director_hq")
            .eq("id", int(staff_id))
            .limit(1)
            .execute()
            .data or []
        )
        if res:
            u = res[0]
            r_up = str(u.get("role_key") or "").upper()
            is_super = r_up in ("HQ_ADMIN", "SUPER_ADMIN", "ADMIN", "MD", "CEO") or bool(u.get("can_manage_users"))
            has_hq = is_super or bool(u.get("can_access_director_hq"))
            has_branch = has_hq or bool(u.get("can_access_director_branch"))
            return {"branch": has_branch, "hq": has_hq}
    except Exception:
        pass
    return {"branch": False, "hq": False}


@app.post("/api/director/transaction/create")
def create_director_transaction(data: dict):
    try:
        director_name = str(data.get("director_name") or "").strip()
        txn_type = str(data.get("txn_type") or "").strip().upper()
        txn_date = str(data.get("txn_date") or datetime.now(IST).strftime("%Y-%m-%d")).strip()[:10]
        amount = round(float(data.get("amount") or 0), 2)
        branch_id = int(data.get("branch_id") or 0) or None
        company_bank_id = int(data.get("company_bank_id") or 0) or None
        ref_no = str(data.get("reference_no") or "").strip() or None
        remarks = str(data.get("remarks") or "").strip() or None
        staff_id = int(data.get("staff_id") or 0)

        perms = _get_director_staff_perms(staff_id)
        if not perms["branch"] and not perms["hq"]:
            raise HTTPException(status_code=403, detail="❌ உங்களுக்கு Director A/C பயன்படுத்தும் அனுமதி வழங்கப்படவில்லை!")

        if not director_name or amount <= 0:
            raise HTTPException(status_code=400, detail="உரிமையாளர் பெயர் மற்றும் சரியான தொகையை உள்ளிடவும்.")
        if txn_type not in ("OWNER_CASH_IN", "OWNER_CASH_OUT", "OWNER_BANK_IN", "OWNER_BANK_OUT"):
            raise HTTPException(status_code=400, detail="தவறான பரிவர்த்தனை வகை.")

        is_cash_txn = txn_type in ("OWNER_CASH_IN", "OWNER_CASH_OUT")
        if not is_cash_txn and not perms["hq"]:
            raise HTTPException(status_code=403, detail="❌ வங்கிப் பரிவர்த்தனை செய்ய 'Director A/C - HQ' அனுமதி அவசியம்!")

        if is_cash_txn:
            if not branch_id:
                raise HTTPException(status_code=400, detail="ரொக்கப் பரிவர்த்தனைக்குக் கிளையைத் தேர்வு செய்யவும்.")
            day_chk = supabase.table("mg_branch_cash_days").select("status").eq("branch_id", branch_id).eq("business_date", txn_date).execute().data or []
            if day_chk and day_chk[0].get("status") == "CLOSED":
                raise HTTPException(status_code=400, detail=f"⚠️ {txn_date} நாளுக்கான கிளை மாலை கணக்கு ஏற்கனவே பூட்டப்பட்டுவிட்டது (CLOSED)!")
        else:
            if not company_bank_id:
                raise HTTPException(status_code=400, detail="வங்கிப் பரிவர்த்தனைக்கு நிறுவன வங்கியைத் தேர்வு செய்யவும்.")

        is_hq_user = perms["hq"]
        init_status = "APPROVED" if is_hq_user else "PENDING"
        now_iso = datetime.now(IST).isoformat()
        txn_no = _next_seq_code("mg_director_transactions", "txn_no", f"DIR/{datetime.now(IST).strftime('%y%m')}/")

        rec = {
            "txn_no": txn_no,
            "txn_date": txn_date,
            "director_name": director_name,
            "txn_type": txn_type,
            "branch_id": branch_id if is_cash_txn else None,
            "company_bank_id": company_bank_id if not is_cash_txn else None,
            "amount": amount,
            "reference_no": ref_no,
            "remarks": remarks,
            "status": init_status,
            "created_by": staff_id,
            "approved_by": staff_id if is_hq_user else None,
            "approved_at": now_iso if is_hq_user else None,
            "created_at": now_iso
        }
        ins = supabase.table("mg_director_transactions").insert(rec).execute()

        if init_status == "APPROVED" and not is_cash_txn and company_bank_id:
            is_in = (txn_type == "OWNER_BANK_IN")
            record_company_bank_ledger(
                company_bank_id=company_bank_id,
                category="DIRECTOR_CAPITAL_IN" if is_in else "DIRECTOR_DRAWINGS_OUT",
                credit_amount=amount if is_in else 0.0,
                debit_amount=0.0 if is_in else amount,
                reference_no=ref_no or txn_no,
                party_name=director_name,
                description=f"உரிமையாளர் வங்கி {'வரவு' if is_in else 'பற்று'} ({remarks or txn_no})",
                branch_id=1,
                txn_date=txn_date,
                created_by=staff_id,
                update_bank_balance=True
            )

        msg = (
            f"✅ பதிவு ({txn_no}) உடனடியாக அங்கீகரிக்கப்பட்டு கணக்கில் இணைக்கப்பட்டது!"
            if init_status == "APPROVED"
            else f"⏳ பதிவு ({txn_no}) தலைமையக ஒப்புதலுக்கு (Director A/C - HQ) அனுப்பப்பட்டது!"
        )
        return {"status": "success", "message": msg, "data": ins.data[0] if ins.data else {}}
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"உரிமையாளர் கணக்குப் பதிவுப் பிழை: {str(e)}")


@app.get("/api/director/transactions")
def list_director_transactions(
    director_name: str = "",
    branch_id: int = 0,
    from_date: str = "",
    to_date: str = "",
    status: str = "",
    staff_id: int = 0
):
    try:
        if staff_id:
            perms = _get_director_staff_perms(staff_id)
            if not perms["hq"]:
                raise HTTPException(status_code=403, detail="❌ Director A/C - HQ அனுமதி உள்ளவர்கள் மட்டுமே முழுப் பேரேட்டைப் பார்க்க முடியும்.")

        q = supabase.table("mg_director_transactions").select("*").order("txn_date", desc=True).order("id", desc=True)
        if director_name:
            q = q.ilike("director_name", f"%{director_name.strip()}%")
        if branch_id and int(branch_id) > 0:
            q = q.eq("branch_id", int(branch_id))
        if from_date:
            q = q.gte("txn_date", from_date[:10])
        if to_date:
            q = q.lte("txn_date", to_date[:10])
        if status and status != "ALL":
            q = q.eq("status", status.upper())

        rows = q.limit(1000).execute().data or []
        branches = supabase.table("mg_branches").select("id, branch_name").execute().data or []
        b_map = {b["id"]: b["branch_name"] for b in branches}
        banks = supabase.table("mg_company_banks").select("id, bank_name, account_no").execute().data or []
        bk_map = {bk["id"]: f"{bk['bank_name']} ({bk['account_no']})" for bk in banks}

        total_in = 0.0
        total_out = 0.0
        pending_cnt = 0
        for r in rows:
            r["branch_name"] = b_map.get(r.get("branch_id"), "-")
            r["bank_label"] = bk_map.get(r.get("company_bank_id"), "-")
            st = str(r.get("status") or "").upper()
            amt = float(r.get("amount") or 0)
            if st == "PENDING":
                pending_cnt += 1
            elif st == "APPROVED":
                if r.get("txn_type") in ("OWNER_CASH_IN", "OWNER_BANK_IN"):
                    total_in += amt
                else:
                    total_out += amt

        return {
            "status": "success",
            "summary": {
                "total_invested": round(total_in, 2),
                "total_withdrawn": round(total_out, 2),
                "net_balance": round(total_in - total_out, 2),
                "pending_count": pending_cnt
            },
            "data": rows
        }
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"உரிமையாளர் பேரேடு பிழை: {str(e)}")


@app.post("/api/director/transaction/{txn_id}/decide")
def decide_director_transaction(txn_id: int, data: dict):
    try:
        action = str(data.get("action") or "").upper()
        admin_id = int(data.get("admin_id") or 0)

        perms = _get_director_staff_perms(admin_id)
        if not perms["hq"]:
            raise HTTPException(status_code=403, detail="❌ ஒப்புதல் அளிக்க 'Director A/C - HQ' அனுமதி அவசியம்!")

        if action not in ("APPROVE", "REJECT"):
            raise HTTPException(status_code=400, detail="தவறான நடவடிக்கை.")

        res = supabase.table("mg_director_transactions").select("*").eq("id", txn_id).limit(1).execute().data or []
        if not res:
            raise HTTPException(status_code=404, detail="பதிவு கிடைக்கவில்லை.")
        row = res[0]
        if row.get("status") != "PENDING":
            raise HTTPException(status_code=400, detail="இந்தப் பதிவு ஏற்கனவே பரிசீலிக்கப்பட்டுவிட்டது.")

        now_iso = datetime.now(IST).isoformat()
        if action == "REJECT":
            supabase.table("mg_director_transactions").update({
                "status": "REJECTED",
                "approved_by": admin_id,
                "approved_at": now_iso
            }).eq("id", txn_id).execute()
            return {"status": "success", "message": "❌ பதிவு நிராகரிக்கப்பட்டது."}

        t_type = str(row.get("txn_type") or "").upper()
        amt = float(row.get("amount") or 0)
        if t_type in ("OWNER_CASH_IN", "OWNER_CASH_OUT") and row.get("branch_id"):
            day_chk = supabase.table("mg_branch_cash_days").select("status").eq("branch_id", row["branch_id"]).eq("business_date", row["txn_date"]).execute().data or []
            if day_chk and day_chk[0].get("status") == "CLOSED":
                raise HTTPException(status_code=400, detail=f"⚠️ {row['txn_date']} நாளுக்கான கிளை மாலை கணக்கு பூட்டப்பட்டுவிட்டது! முதலில் நாள் திறந்த பின் Approve செய்யவும்.")

        supabase.table("mg_director_transactions").update({
            "status": "APPROVED",
            "approved_by": admin_id,
            "approved_at": now_iso
        }).eq("id", txn_id).execute()

        if t_type in ("OWNER_BANK_IN", "OWNER_BANK_OUT") and row.get("company_bank_id"):
            is_in = (t_type == "OWNER_BANK_IN")
            record_company_bank_ledger(
                company_bank_id=int(row["company_bank_id"]),
                category="DIRECTOR_CAPITAL_IN" if is_in else "DIRECTOR_DRAWINGS_OUT",
                credit_amount=amt if is_in else 0.0,
                debit_amount=0.0 if is_in else amt,
                reference_no=row.get("reference_no") or row.get("txn_no") or "-",
                party_name=row.get("director_name") or "Director",
                description=f"உரிமையாளர் வங்கி {'வரவு' if is_in else 'பற்று'} ({row.get('remarks') or row.get('txn_no')})",
                branch_id=1,
                txn_date=str(row.get("txn_date"))[:10],
                created_by=admin_id,
                update_bank_balance=True
            )

        return {"status": "success", "message": f"✅ {row.get('txn_no')} அங்கீகரிக்கப்பட்டு கணக்கில் சேர்க்கப்பட்டது!"}
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

# ==============================================================================
# 📊 ENTERPRISE FINANCIAL STATEMENTS: TRADING, P&L & BALANCE SHEET (/accounts)
# ==============================================================================

_ACCOUNTS_REPORT_CACHE = {}
_ACCOUNTS_CACHE_TTL = 60.0


def _clear_accounts_cache():
    import gc
    _ACCOUNTS_REPORT_CACHE.clear()
    gc.collect()


def _verify_accounts_access(staff_id: Optional[int]) -> bool:
    if not staff_id or int(staff_id) <= 0:
        return False
    try:
        res = (
            supabase.table("mg_staff_users")
            .select("role_key, is_active, can_manage_users")
            .eq("id", int(staff_id))
            .limit(1)
            .execute()
            .data or []
        )
        if not res:
            return False
        u = res[0]
        if u.get("is_active") is False:
            return False
        r_up = str(u.get("role_key") or "").strip().upper()
        return bool(
            r_up in ("HQ_ADMIN", "SUPER_ADMIN", "ADMIN", "MD", "CEO")
            or u.get("can_manage_users") is True
        )
    except Exception:
        return False


@app.get("/accounts", include_in_schema=False)
def serve_accounts_page():
    if os.path.exists("static/accounts.html"):
        return FileResponse(
            "static/accounts.html",
            headers={
                "Cache-Control": "no-store, no-cache, must-revalidate, max-age=0",
                "Pragma": "no-cache",
                "Expires": "0",
            },
        )
    raise HTTPException(status_code=404, detail="Accounts page not found.")


@app.post("/api/accounts/opening-balance/save")
def save_account_opening_balance(data: dict):
    staff_id = int(data.get("staff_id") or 0)
    if staff_id and not _verify_accounts_access(staff_id):
        raise HTTPException(status_code=403, detail="⛔ நிதி அறிக்கை அமைப்புகளை மாற்ற உங்களுக்கு அனுமதி இல்லை.")

    scope_type = str(data.get("scope_type") or "CONSOLIDATED").strip().upper()
    branch_id = int(data.get("branch_id") or 0)
    if scope_type == "BRANCH" and branch_id <= 0:
        raise HTTPException(status_code=400, detail="குறிப்பிட்ட கிளையைத் தேர்வு செய்யவும்.")
    if scope_type in ("CONSOLIDATED", "HEAD_OFFICE"):
        branch_id = 0

    payload = {
        "scope_type": scope_type,
        "branch_id": branch_id,
        "cutoff_date": str(data.get("cutoff_date") or "2026-04-01")[:10],
        "opening_capital": round(float(data.get("opening_capital") or 0), 2),
        "opening_reserves_surplus": round(float(data.get("opening_reserves_surplus") or 0), 2),
        "opening_cash_balance": round(float(data.get("opening_cash_balance") or 0), 2),
        "opening_bank_balance": round(float(data.get("opening_bank_balance") or 0), 2),
        "opening_gold_stock_grams": round(float(data.get("opening_gold_stock_grams") or 0), 3),
        "opening_gold_stock_value": round(float(data.get("opening_gold_stock_value") or 0), 2),
        "opening_loan_principal": round(float(data.get("opening_loan_principal") or 0), 2),
        "opening_fixed_assets": round(float(data.get("opening_fixed_assets") or 0), 2),
        "opening_bank_loan_liability": round(float(data.get("opening_bank_loan_liability") or 0), 2),
        "opening_customer_deposits": round(float(data.get("opening_customer_deposits") or 0), 2),
        "depreciation_rate_pct": round(float(data.get("depreciation_rate_pct") if data.get("depreciation_rate_pct") is not None else 10.0), 2),
        "notes": str(data.get("notes") or "").strip() or None,
        "updated_by": staff_id or 1,
        "updated_at": datetime.now(IST).isoformat(),
    }

    try:
        supabase.table("mg_account_opening_balances").upsert(payload, on_conflict="scope_type,branch_id").execute()
        _clear_accounts_cache()
        return {"status": "success", "message": "✅ ஆரம்ப இருப்பு & தேய்மான விவரங்கள் வெற்றிகரமாகச் சேமிக்கப்பட்டன!", "data": payload}
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"ஆரம்ப இருப்பு சேமிப்புப் பிழை: {str(e)}")


@app.get("/api/accounts/financial-statements")
def get_financial_statements(
    scope: str = "CONSOLIDATED",   # CONSOLIDATED | HEAD_OFFICE | BRANCH
    branch_id: int = 0,
    from_date: str = "",
    to_date: str = "",
    basis: str = "CASH",           # CASH | ACCRUAL
    staff_id: int = 0,
    force_refresh: int = 0
):
    if staff_id and not _verify_accounts_access(staff_id):
        raise HTTPException(status_code=403, detail="⛔ நிதி அறிக்கைகளைப் பார்க்க உங்களுக்கு அனுமதி இல்லை.")

    today_ist = datetime.now(IST).date()
    today_str = today_ist.strftime("%Y-%m-%d")
    default_fy_start = f"{today_ist.year if today_ist.month >= 4 else today_ist.year - 1}-04-01"

    f_date = (from_date or default_fy_start)[:10]
    t_date = (to_date or today_str)[:10]
    scope_up = str(scope or "CONSOLIDATED").strip().upper()
    basis_up = str(basis or "CASH").strip().upper()
    b_id = int(branch_id or 0)

    if scope_up == "BRANCH" and b_id <= 0:
        scope_up = "CONSOLIDATED"
    if scope_up in ("CONSOLIDATED", "HEAD_OFFICE"):
        b_id = 0

    cache_k = (scope_up, b_id, f_date, t_date, basis_up)
    now_ts = time.time()
    if not force_refresh and cache_k in _ACCOUNTS_REPORT_CACHE:
        c_ts, c_data = _ACCOUNTS_REPORT_CACHE[cache_k]
        if (now_ts - c_ts) < _ACCOUNTS_CACHE_TTL:
            return c_data

    def _safe_select(tbl: str, cols: str, paginated: bool = False):
        try:
            if paginated:
                return _fetch_all_rows_paginated(tbl, cols, order_col="id", desc=False)
            return supabase.table(tbl).select(cols).limit(5000).execute().data or []
        except Exception:
            return []

    # அனைத்து அட்டவணைகளிலிருந்தும் தேவையான எண் நெடுவரிசைகளை மட்டும் Parallel-ஆக எடுத்தல்
    with ThreadPoolExecutor(max_workers=8) as ex:
        f_branches = ex.submit(lambda: _safe_select("mg_branches", "id, branch_name, branch_code"))
        f_openings = ex.submit(lambda: _safe_select("mg_account_opening_balances", "*"))
        f_rates = ex.submit(lambda: _safe_select("mg_gold_purity_rates", "purity_code, rate_per_gram, is_active"))
        f_schemes = ex.submit(lambda: _safe_select("mg_loan_schemes", "scheme_name, interest_slabs, min_interest_days"))
        f_loans = ex.submit(lambda: _safe_select(
            "mg_gold_loans",
            "id, branch_id, scheme_name, status, transaction_date, last_interest_paid_date, closed_date, loan_amount, outstanding_principal, charges_amount, total_net_weight",
            paginated=True
        ))
        f_reps = ex.submit(lambda: _safe_select(
            "mg_loan_repayments",
            "id, loan_id, branch_id, action_type, interest_paid, principal_paid, discount_amount, other_charges, auction_notice_charges, transaction_date",
            paginated=True
        ))
        f_gp = ex.submit(lambda: _safe_select(
            "mg_gold_purchases",
            "id, branch_id, transaction_date, total_net_weight, total_purchase_amount, status"
        ))
        f_gp_items = ex.submit(lambda: _safe_select(
            "mg_gold_purchase_items",
            "id, purchase_id, net_weight, purity, rate_per_gram, item_amount, stock_status, allocated_branch_id",
            paginated=True
        ))
        f_gs = ex.submit(lambda: _safe_select(
            "mg_gold_sales",
            "id, branch_id, transaction_date, net_weight, gold_value, making_charge, gst_amount, total_sale_amount"
        ))
        f_exp = ex.submit(lambda: _safe_select(
            "mg_branch_expenses",
            "id, branch_id, category, amount, status, transaction_date"
        ))
        f_inc = ex.submit(lambda: _safe_select(
            "mg_other_incomes",
            "id, branch_id, txn_date, income_head, amount, status"
        ))
        f_trs = ex.submit(lambda: _safe_select(
            "mg_treasury_transfers",
            "id, transfer_type, branch_id, company_bank_id, amount, status, transaction_date"
        ))
        f_cash_days = ex.submit(lambda: _safe_select(
            "mg_branch_cash_days",
            "id, branch_id, business_date, opening_balance, closing_balance, status"
        ))
        f_banks = ex.submit(lambda: _safe_select(
            "mg_company_banks",
            "id, bank_name, account_no, branch_name, current_balance, is_active"
        ))
        f_dir = ex.submit(lambda: _safe_select(
            "mg_director_transactions",
            "id, txn_date, director_name, txn_type, branch_id, company_bank_id, amount, status"
        ))
        f_pkts = ex.submit(lambda: _safe_select(
            "mg_gold_packets",
            "id, loan_id, branch_id, packet_status, current_location, is_loan_closed, bank_pledge_amount, bank_charges_amount",
            paginated=True
        ))
        f_pkt_movs = ex.submit(lambda: _safe_select(
            "mg_gold_packet_movements",
            "id, packet_id, action_type, amount_involved, charges_or_interest, created_at"
        ))
        f_gss = ex.submit(lambda: _safe_select(
            "mg_customer_savings_accounts",
            "id, branch_id, total_amount_paid, total_penalty_accrued, approved_benefit_amount, status"
        ))
        f_gss_tx = ex.submit(lambda: _safe_select(
            "mg_savings_transactions",
            "id, account_id, transaction_date, amount_paid, penalty_amount"
        ))
        f_rd = ex.submit(lambda: _safe_select(
            "mg_rd_accounts",
            "id, branch_id, total_amount_paid, approved_benefit_amount, status"
        ))
        f_si = ex.submit(lambda: _safe_select(
            "mg_si_accounts",
            "id, branch_id, principal_amount, total_return_paid, approved_benefit, status"
        ))
        f_si_pay = ex.submit(lambda: _safe_select(
            "mg_si_return_payouts",
            "id, si_account_id, payout_date, return_amount"
        ))
        f_staff_inc = ex.submit(lambda: _safe_select(
            "mg_staff_incentive_ledger",
            "id, branch_id, txn_date, incentive_amount"
        ))
        f_ag_comm = ex.submit(lambda: _safe_select(
            "mg_agent_commission_ledger",
            "id, lead_id, gross_commission, half_1_amount, half_1_paid, half_2_amount, half_2_paid, created_at"
        ))
        f_ag_leads = ex.submit(lambda: _safe_select(
            "mg_agent_leads",
            "id, branch_id"
        ))
        f_assets = ex.submit(lambda: _safe_select(
            "mg_fixed_assets",
            "id, branch_id, purchase_date, purchase_cost, asset_condition"
        ))
        f_vendors = ex.submit(lambda: _safe_select(
            "mg_bullion_vendors",
            "id, cash_balance, gold_balance_grams, is_active"
        ))
        f_vtxns = ex.submit(lambda: _safe_select(
            "mg_vendor_transactions",
            "id, txn_date, txn_type, making_charges_inr, total_amount_inr"
        ))
        f_melt = ex.submit(lambda: _safe_select(
            "mg_gold_melting_batches",
            "id, testing_bit_weight, trade_bar_weight, testing_bit_status, average_purity_pct, fine_gold_grams, status"
        ))
        f_ref = ex.submit(lambda: _safe_select(
            "mg_gold_refining_batches",
            "id, refine_date, refined_pure_grams, refining_charge_inr, status"
        ))
        f_ret = ex.submit(lambda: _safe_select(
            "mg_retail_ornament_stock",
            "id, net_weight, purity, selling_rate_per_gram, stock_status, allocated_branch_id"
        ))

        branches = f_branches.result()
        openings = f_openings.result()
        rates_rows = f_rates.result()
        schemes = f_schemes.result()
        loans = f_loans.result()
        reps = f_reps.result()
        gps = f_gp.result()
        gp_items = f_gp_items.result()
        gss_sales = f_gs.result()
        expenses = f_exp.result()
        other_incomes = f_inc.result()
        treasury_trs = f_trs.result()
        cash_days = f_cash_days.result()
        banks = f_banks.result()
        dir_txns = f_dir.result()
        packets = f_pkts.result()
        pkt_movs = f_pkt_movs.result()
        gss_accs = f_gss.result()
        gss_txns = f_gss_tx.result()
        rd_accs = f_rd.result()
        si_accs = f_si.result()
        si_payouts = f_si_pay.result()
        staff_incs = f_staff_inc.result()
        ag_comms = f_ag_comm.result()
        ag_leads = f_ag_leads.result()
        fixed_assets = f_assets.result()
        vendors = f_vendors.result()
        vendor_txns = f_vtxns.result()
        melt_batches = f_melt.result()
        ref_batches = f_ref.result()
        retail_stock = f_ret.result()

    # தங்க சந்தை விலை அகராதி
    rate_map = {}
    for r in rates_rows:
        if r.get("is_active") is not False:
            rate_map[str(r.get("purity_code") or "").strip().upper()] = float(r.get("rate_per_gram") or 0)
    rate_22k = rate_map.get("916") or rate_map.get("22CT") or 7200.0
    rate_24k = rate_map.get("24K") or rate_map.get("999") or round(rate_22k * (24.0 / 22.0), 2)

    def _gram_val(wt: float, purity_str: str) -> float:
        p = str(purity_str or "916").strip().upper()
        if p in rate_map and rate_map[p] > 0:
            return wt * rate_map[p]
        if "24" in p or "999" in p:
            return wt * rate_24k
        if "18" in p or "750" in p:
            return wt * (rate_map.get("18CT") or rate_22k * 0.75)
        return wt * rate_22k

    # ஆரம்ப இருப்பு (Opening Balance) எடுத்தல்
    ob_row = next(
        (o for o in openings if str(o.get("scope_type") or "").upper() == scope_up and int(o.get("branch_id") or 0) == b_id),
        {}
    )
    dep_rate_pct = float(ob_row.get("depreciation_rate_pct") if ob_row.get("depreciation_rate_pct") is not None else 10.0)

    # உதவி வரைபடங்கள்
    gp_branch_map = {g["id"]: g.get("branch_id") for g in gps if g.get("id")}
    gss_branch_map = {a["id"]: a.get("branch_id") for a in gss_accs if a.get("id")}
    si_branch_map = {a["id"]: a.get("branch_id") for a in si_accs if a.get("id")}
    lead_branch_map = {l["id"]: l.get("branch_id") for l in ag_leads if l.get("id")}
    pkt_branch_map = {p["id"]: p.get("branch_id") for p in packets if p.get("id")}
    sch_map = {s.get("scheme_name"): s for s in schemes}

    def _in_period(d_val: Any) -> bool:
        ds = str(d_val or "").strip()[:10]
        if not ds:
            return False
        return f_date <= ds <= t_date

    def _on_or_before_to(d_val: Any) -> bool:
        ds = str(d_val or "").strip()[:10]
        if not ds:
            return True
        return ds <= t_date

    def _match_branch(row_bid: Any) -> bool:
        if scope_up == "CONSOLIDATED":
            return True
        if scope_up == "HEAD_OFFICE":
            return int(row_bid or 0) == 0
        return int(row_bid or 0) == b_id

    # --------------------------------------------------------------------------
    # 1. வியாபார கணக்கு (TRADING ACCOUNT)
    # --------------------------------------------------------------------------
    opening_gold_stock_val = float(ob_row.get("opening_gold_stock_value") or 0.0)

    gold_purchases_amt = sum(
        float(g.get("total_purchase_amount") or 0)
        for g in gps
        if str(g.get("status") or "").upper() != "CANCELLED"
        and _in_period(g.get("transaction_date"))
        and _match_branch(g.get("branch_id"))
    )

    bullion_ornament_purchase_amt = 0.0
    bullion_making_charges = 0.0
    bullion_bar_sales_amt = 0.0
    if scope_up in ("CONSOLIDATED", "HEAD_OFFICE"):
        for vt in vendor_txns:
            if not _in_period(vt.get("txn_date")):
                continue
            tt = str(vt.get("txn_type") or "").upper()
            if tt == "ORNAMENT_PURCHASE_CASH":
                bullion_ornament_purchase_amt += float(vt.get("total_amount_inr") or 0)
            elif tt == "ORNAMENT_PURCHASE_GOLD":
                bullion_making_charges += float(vt.get("making_charges_inr") or 0)
            elif tt == "MELTED_GOLD_SALE":
                bullion_bar_sales_amt += float(vt.get("total_amount_inr") or 0)

    refining_charges = sum(
        float(rb.get("refining_charge_inr") or 0)
        for rb in ref_batches
        if _in_period(rb.get("refine_date"))
    ) if scope_up in ("CONSOLIDATED", "HEAD_OFFICE") else 0.0

    gold_sales_value = sum(
        float(s.get("gold_value") or 0)
        for s in gss_sales
        if _in_period(s.get("transaction_date")) and _match_branch(s.get("branch_id"))
    )
    gold_sales_making_charge = sum(
        float(s.get("making_charge") or 0)
        for s in gss_sales
        if _in_period(s.get("transaction_date")) and _match_branch(s.get("branch_id"))
    )

    # இறுதித் தங்க இருப்பு (Closing Gold Stock Valuation)
    closing_gold_grams = 0.0
    closing_gold_value = 0.0
    for it in gp_items:
        st = str(it.get("stock_status") or "").upper()
        n_wt = float(it.get("net_weight") or 0)
        pur = str(it.get("purity") or "916")
        if st == "AT_BRANCH":
            br_owner = gp_branch_map.get(it.get("purchase_id"))
            if _match_branch(br_owner):
                closing_gold_grams += n_wt
                closing_gold_value += _gram_val(n_wt, pur)
        elif st == "ALLOCATED_FOR_SALE":
            alloc_br = it.get("allocated_branch_id")
            if _match_branch(alloc_br):
                closing_gold_grams += n_wt
                closing_gold_value += _gram_val(n_wt, pur)
        elif st == "SENT_TO_HQ" and scope_up in ("CONSOLIDATED", "HEAD_OFFICE"):
            closing_gold_grams += n_wt
            closing_gold_value += _gram_val(n_wt, pur)

    if scope_up in ("CONSOLIDATED", "HEAD_OFFICE"):
        for mb in melt_batches:
            if mb.get("status") == "MELTED_BAR":
                t_wt = float(mb.get("trade_bar_weight") or 0)
                f_wt = float(mb.get("fine_gold_grams") or 0)
                closing_gold_grams += t_wt
                closing_gold_value += (f_wt * rate_24k) if f_wt > 0 else (t_wt * rate_22k)
            if mb.get("testing_bit_status") == "AVAILABLE" and float(mb.get("testing_bit_weight") or 0) > 0:
                tb_wt = float(mb.get("testing_bit_weight") or 0)
                closing_gold_grams += tb_wt
                closing_gold_value += tb_wt * rate_22k
        for rb in ref_batches:
            if rb.get("status") == "AVAILABLE":
                p_wt = float(rb.get("refined_pure_grams") or 0)
                closing_gold_grams += p_wt
                closing_gold_value += p_wt * rate_24k
        for rs in retail_stock:
            if rs.get("stock_status") == "AT_HQ_STOCK":
                r_wt = float(rs.get("net_weight") or 0)
                closing_gold_grams += r_wt
                closing_gold_value += _gram_val(r_wt, rs.get("purity") or "916")

    trading_debit_total = round(opening_gold_stock_val + gold_purchases_amt + bullion_ornament_purchase_amt + bullion_making_charges + refining_charges, 2)
    trading_credit_total = round(gold_sales_value + gold_sales_making_charge + bullion_bar_sales_amt + closing_gold_value, 2)
    gross_profit = round(trading_credit_total - trading_debit_total, 2)

    # --------------------------------------------------------------------------
    # 2. லாப-நஷ்ட கணக்கு (PROFIT & LOSS ACCOUNT)
    # --------------------------------------------------------------------------
    # A. வருமானங்கள் (Incomes)
    interest_collected_net = 0.0
    loan_repay_charges_collected = 0.0
    for rp in reps:
        if not _in_period(rp.get("transaction_date")) or not _match_branch(rp.get("branch_id")):
            continue
        interest_collected_net += max(0.0, float(rp.get("interest_paid") or 0) - float(rp.get("discount_amount") or 0))
        loan_repay_charges_collected += float(rp.get("other_charges") or 0) + float(rp.get("auction_notice_charges") or 0)

    pledge_processing_charges = sum(
        float(ln.get("charges_amount") or 0)
        for ln in loans
        if str(ln.get("status") or "").upper() != "CANCELLED"
        and _in_period(ln.get("transaction_date"))
        and _match_branch(ln.get("branch_id"))
    )

    gss_penalty_income = sum(
        float(st.get("penalty_amount") or 0)
        for st in gss_txns
        if _in_period(st.get("transaction_date"))
        and _match_branch(gss_branch_map.get(st.get("account_id")))
    )

    approved_other_incomes = sum(
        float(oi.get("amount") or 0)
        for oi in other_incomes
        if str(oi.get("status") or "").upper() == "APPROVED"
        and _in_period(oi.get("txn_date"))
        and _match_branch(oi.get("branch_id"))
    )

    # நிலுவை வட்டி கணக்கீடு (Accrual Basis-க்கும், Balance Sheet தகவல் காட்டவும்)
    to_dt_obj = datetime.strptime(t_date, "%Y-%m-%d").date()
    accrued_interest_receivable = 0.0
    for ln in loans:
        if str(ln.get("status") or "").upper() != "ACTIVE" or not _match_branch(ln.get("branch_id")):
            continue
        prin = float(ln.get("outstanding_principal") if ln.get("outstanding_principal") is not None else ln.get("loan_amount") or 0)
        if prin <= 0:
            continue
        ref_s = str(ln.get("last_interest_paid_date") or ln.get("transaction_date") or t_date)[:10]
        try:
            ref_d = datetime.strptime(ref_s, "%Y-%m-%d").date()
        except Exception:
            ref_d = to_dt_obj
        days_due = max(0, (to_dt_obj - ref_d).days)
        if days_due <= 0:
            continue
        sch = sch_map.get(ln.get("scheme_name"), {})
        slabs = sch.get("interest_slabs") or []
        rate_ann = 24.0
        for sl in slabs:
            df = int(sl.get("from_days") or 0)
            dt = int(sl.get("to_days") or 9999)
            rv = float(sl.get("rate_percent") or 24.0)
            if df <= days_due <= dt:
                rate_ann = rv
                break
            if days_due > dt:
                rate_ann = rv
        accrued_interest_receivable += round((prin * (rate_ann / 100.0) * days_due) / 365.0, 2)

    accrued_int_in_pl = round(accrued_interest_receivable, 2) if basis_up == "ACCRUAL" else 0.0

    # B. செலவுகள் (Expenses)
    expense_by_category = {}
    total_operating_expenses = 0.0
    for ex_row in expenses:
        if str(ex_row.get("status") or "").upper() != "APPROVED":
            continue
        if not _in_period(ex_row.get("transaction_date")) or not _match_branch(ex_row.get("branch_id")):
            continue
        cat = str(ex_row.get("category") or "இதர அலுவலகச் செலவு").strip()
        amt = float(ex_row.get("amount") or 0)
        expense_by_category[cat] = round(expense_by_category.get(cat, 0.0) + amt, 2)
        total_operating_expenses += amt

    staff_incentive_exp = sum(
        float(si.get("incentive_amount") or 0)
        for si in staff_incs
        if _in_period(si.get("txn_date")) and _match_branch(si.get("branch_id"))
    )

    agent_commission_exp = 0.0
    for ac in ag_comms:
        if not _in_period(ac.get("created_at")):
            continue
        l_bid = lead_branch_map.get(ac.get("lead_id"))
        if scope_up == "CONSOLIDATED" or (scope_up == "HEAD_OFFICE" and not l_bid) or (scope_up == "BRANCH" and int(l_bid or 0) == b_id):
            agent_commission_exp += float(ac.get("gross_commission") or 0)

    bank_locker_finance_cost = 0.0
    for pm in pkt_movs:
        if not _in_period(pm.get("created_at")):
            continue
        act = str(pm.get("action_type") or "").upper()
        if act in ("BANK_LOCKER_PLEDGE_VERIFIED", "PARTIAL_BANK_LOCKER_PLEDGE_VERIFIED", "BANK_LOCKER_REDEEM_VERIFIED"):
            p_bid = pkt_branch_map.get(pm.get("packet_id"))
            if scope_up == "CONSOLIDATED" or scope_up == "HEAD_OFFICE":
                bank_locker_finance_cost += float(pm.get("charges_or_interest") or 0)

    si_returns_exp = sum(
        float(sp.get("return_amount") or 0)
        for sp in si_payouts
        if _in_period(sp.get("payout_date"))
        and _match_branch(si_branch_map.get(sp.get("si_account_id")))
    )

    # நிலைச் சொத்துக்களின் மதிப்பு & தேய்மானம் (Fixed Assets & Depreciation)
    gross_fixed_assets = float(ob_row.get("opening_fixed_assets") or 0.0)
    for fa in fixed_assets:
        if str(fa.get("asset_condition") or "").upper() == "SCRAPPED":
            continue
        if not _on_or_before_to(fa.get("purchase_date")) or not _match_branch(fa.get("branch_id")):
            continue
        gross_fixed_assets += float(fa.get("purchase_cost") or 0)

    from_dt_obj = datetime.strptime(f_date, "%Y-%m-%d").date()
    period_days = max(1, (to_dt_obj - from_dt_obj).days + 1)
    depreciation_expense = round(gross_fixed_assets * (dep_rate_pct / 100.0) * (period_days / 365.0), 2)
    net_fixed_assets = round(max(0.0, gross_fixed_assets - depreciation_expense), 2)

    total_pl_income = round(
        max(0.0, gross_profit)
        + interest_collected_net
        + accrued_int_in_pl
        + pledge_processing_charges
        + loan_repay_charges_collected
        + gss_penalty_income
        + approved_other_incomes,
        2
    )
    total_pl_expense = round(
        max(0.0, -gross_profit)
        + total_operating_expenses
        + staff_incentive_exp
        + agent_commission_exp
        + bank_locker_finance_cost
        + si_returns_exp
        + depreciation_expense,
        2
    )
    net_profit = round(total_pl_income - total_pl_expense, 2)

    # --------------------------------------------------------------------------
    # 3. ஐந்தொகை (BALANCE SHEET AS ON to_date)
    # --------------------------------------------------------------------------
    # A. சொத்துக்கள் (Assets)
    active_loan_principal = sum(
        float(ln.get("outstanding_principal") if ln.get("outstanding_principal") is not None else ln.get("loan_amount") or 0)
        for ln in loans
        if str(ln.get("status") or "").upper() == "ACTIVE"
        and _on_or_before_to(ln.get("transaction_date"))
        and _match_branch(ln.get("branch_id"))
    )

    # கிளை ரொக்க இருப்பு (Branch Cash Balance)
    branch_cash_total = 0.0
    target_branch_ids = [b["id"] for b in branches] if scope_up == "CONSOLIDATED" else ([b_id] if scope_up == "BRANCH" else [])
    for bid_item in target_branch_ids:
        b_days = [
            cd for cd in cash_days
            if int(cd.get("branch_id") or 0) == bid_item and _on_or_before_to(cd.get("business_date"))
        ]
        b_days.sort(key=lambda x: str(x.get("business_date") or ""))
        if b_days:
            last_cd = b_days[-1]
            bal = last_cd.get("closing_balance") if last_cd.get("status") == "CLOSED" and last_cd.get("closing_balance") is not None else last_cd.get("opening_balance")
            branch_cash_total += float(bal or 0)
    if scope_up in ("BRANCH", "HEAD_OFFICE") and branch_cash_total == 0.0:
        branch_cash_total = float(ob_row.get("opening_cash_balance") or 0.0)

    # நிறுவன வங்கி இருப்பு (Company Bank Balances - HQ / Consolidated)
    company_bank_total = 0.0
    if scope_up in ("CONSOLIDATED", "HEAD_OFFICE"):
        company_bank_total = sum(
            float(bk.get("current_balance") or 0)
            for bk in banks
            if bk.get("is_active") is not False
        )

    # வியாபாரிகள் முன்பணம் / தங்கம் வரவேண்டியது (Vendor Receivables)
    vendor_receivable_val = 0.0
    if scope_up in ("CONSOLIDATED", "HEAD_OFFICE"):
        for v in vendors:
            if v.get("is_active") is False:
                continue
            c_bal = float(v.get("cash_balance") or 0)
            g_bal = float(v.get("gold_balance_grams") or 0)
            if c_bal > 0:
                vendor_receivable_val += c_bal
            if g_bal > 0:
                vendor_receivable_val += g_bal * rate_24k

    total_assets = round(
        net_fixed_assets
        + active_loan_principal
        + accrued_int_in_pl
        + closing_gold_value
        + branch_cash_total
        + company_bank_total
        + vendor_receivable_val,
        2
    )

    # B. பொறுப்புகள் & மூலதனம் (Liabilities & Capital)
    opening_capital = float(ob_row.get("opening_capital") or 0.0) + float(ob_row.get("opening_reserves_surplus") or 0.0)

    director_net_capital = 0.0
    for dt_row in dir_txns:
        if str(dt_row.get("status") or "").upper() != "APPROVED" or not _on_or_before_to(dt_row.get("txn_date")):
            continue
        tt = str(dt_row.get("txn_type") or "").upper()
        amt = float(dt_row.get("amount") or 0)
        if scope_up == "CONSOLIDATED":
            director_net_capital += amt if tt in ("OWNER_CASH_IN", "OWNER_BANK_IN") else -amt
        elif scope_up == "HEAD_OFFICE":
            if tt in ("OWNER_BANK_IN", "OWNER_BANK_OUT"):
                director_net_capital += amt if tt == "OWNER_BANK_IN" else -amt
        elif scope_up == "BRANCH":
            if tt in ("OWNER_CASH_IN", "OWNER_CASH_OUT") and int(dt_row.get("branch_id") or 0) == b_id:
                director_net_capital += amt if tt == "OWNER_CASH_IN" else -amt

    # வங்கி லாக்கர் அடகுக் கடன் பொறுப்பு (Bank Locker Borrowings)
    bank_locker_liability = 0.0
    if scope_up in ("CONSOLIDATED", "HEAD_OFFICE"):
        bank_locker_liability = sum(
            float(pk.get("bank_pledge_amount") or 0)
            for pk in packets
            if not pk.get("is_loan_closed")
            and str(pk.get("packet_status") or "").upper() in ("PLEDGED_IN_BANK", "PARTIAL_BANK_PLEDGED")
        )

    # வாடிக்கையாளர் சேமிப்புப் பொறுப்புகள் (GSS + RD + SI/FD Active Deposits)
    gss_deposit_liability = sum(
        float(a.get("total_amount_paid") or 0)
        for a in gss_accs
        if str(a.get("status") or "").upper() == "ACTIVE" and _match_branch(a.get("branch_id"))
    )
    rd_deposit_liability = sum(
        float(a.get("total_amount_paid") or 0)
        for a in rd_accs
        if str(a.get("status") or "").upper() == "ACTIVE" and _match_branch(a.get("branch_id"))
    )
    si_deposit_liability = sum(
        float(a.get("principal_amount") or 0)
        for a in si_accs
        if str(a.get("status") or "").upper() == "ACTIVE" and _match_branch(a.get("branch_id"))
    )
    customer_deposits_total = round(gss_deposit_liability + rd_deposit_liability + si_deposit_liability, 2)

    # ஏஜென்ட் நிலுவை கமிஷன் (Unpaid Agent Commission Liability)
    unpaid_agent_comm = 0.0
    if scope_up in ("CONSOLIDATED", "HEAD_OFFICE"):
        for ac in ag_comms:
            if not ac.get("half_1_paid"):
                unpaid_agent_comm += float(ac.get("half_1_amount") or 0)
            if not ac.get("half_2_paid"):
                unpaid_agent_comm += float(ac.get("half_2_amount") or 0)

    # தனி கிளைக்கான தலைமை அலுவலக நடப்புக் கணக்கு (Inter-Branch / HO Current Account)
    ho_current_account_net = 0.0
    ho_current_breakdown = {"cash_sent_to_hq": 0.0, "hq_funded_to_branch": 0.0, "gold_sent_to_hq_val": 0.0}
    if scope_up == "BRANCH":
        for tr in treasury_trs:
            if str(tr.get("status") or "").upper() != "APPROVED" or int(tr.get("branch_id") or 0) != b_id:
                continue
            if not _on_or_before_to(tr.get("transaction_date")):
                continue
            tt = str(tr.get("transfer_type") or "").upper()
            amt = float(tr.get("amount") or 0)
            if tt in ("BRANCH_TO_HQ", "CASH_TO_BANK"):
                ho_current_breakdown["cash_sent_to_hq"] += amt
            elif tt in ("HQ_TO_BRANCH", "BANK_TO_CASH"):
                ho_current_breakdown["hq_funded_to_branch"] += amt
        ho_current_account_net = round(
            ho_current_breakdown["hq_funded_to_branch"] - ho_current_breakdown["cash_sent_to_hq"],
            2
        )

    liabilities_before_recon = round(
        opening_capital
        + director_net_capital
        + net_profit
        + bank_locker_liability
        + customer_deposits_total
        + unpaid_agent_comm
        + (ho_current_account_net if scope_up == "BRANCH" else 0.0),
        2
    )

    # Migration Opening / Inter-Branch Balancing Difference
    balancing_adjustment = round(total_assets - liabilities_before_recon, 2)
    total_liabilities = round(liabilities_before_recon + balancing_adjustment, 2)

    # --------------------------------------------------------------------------
    # 4. அனைத்து கிளைகளின் ஒப்பீட்டு அட்டவணை (Branch-wise Comparison Matrix)
    # --------------------------------------------------------------------------
    branch_matrix = []
    for br in branches:
        bid_i = br["id"]
        b_sales = sum(float(s.get("total_sale_amount") or 0) for s in gss_sales if _in_period(s.get("transaction_date")) and int(s.get("branch_id") or 0) == bid_i)
        b_new_loans = sum(float(l.get("loan_amount") or 0) for l in loans if str(l.get("status") or "").upper() != "CANCELLED" and _in_period(l.get("transaction_date")) and int(l.get("branch_id") or 0) == bid_i)
        b_active_prin = sum(float(l.get("outstanding_principal") if l.get("outstanding_principal") is not None else l.get("loan_amount") or 0) for l in loans if str(l.get("status") or "").upper() == "ACTIVE" and int(l.get("branch_id") or 0) == bid_i)
        b_int_inc = sum(max(0.0, float(r.get("interest_paid") or 0) - float(r.get("discount_amount") or 0)) for r in reps if _in_period(r.get("transaction_date")) and int(r.get("branch_id") or 0) == bid_i)
        b_fee_inc = (
            sum(float(l.get("charges_amount") or 0) for l in loans if str(l.get("status") or "").upper() != "CANCELLED" and _in_period(l.get("transaction_date")) and int(l.get("branch_id") or 0) == bid_i)
            + sum(float(r.get("other_charges") or 0) + float(r.get("auction_notice_charges") or 0) for r in reps if _in_period(r.get("transaction_date")) and int(r.get("branch_id") or 0) == bid_i)
            + sum(float(oi.get("amount") or 0) for oi in other_incomes if str(oi.get("status") or "").upper() == "APPROVED" and _in_period(oi.get("txn_date")) and int(oi.get("branch_id") or 0) == bid_i)
        )
        b_exp = (
            sum(float(e.get("amount") or 0) for e in expenses if str(e.get("status") or "").upper() == "APPROVED" and _in_period(e.get("transaction_date")) and int(e.get("branch_id") or 0) == bid_i)
            + sum(float(si.get("incentive_amount") or 0) for si in staff_incs if _in_period(si.get("txn_date")) and int(si.get("branch_id") or 0) == bid_i)
        )
        b_days = [cd for cd in cash_days if int(cd.get("branch_id") or 0) == bid_i and _on_or_before_to(cd.get("business_date"))]
        b_days.sort(key=lambda x: str(x.get("business_date") or ""))
        b_cash = float((b_days[-1].get("closing_balance") if b_days[-1].get("status") == "CLOSED" and b_days[-1].get("closing_balance") is not None else b_days[-1].get("opening_balance")) or 0) if b_days else 0.0

        b_net = round((b_int_inc + b_fee_inc) - b_exp, 2)
        branch_matrix.append({
            "branch_id": bid_i,
            "branch_code": br.get("branch_code") or "BR",
            "branch_name": br.get("branch_name") or f"Branch #{bid_i}",
            "new_loan_disbursed": round(b_new_loans, 2),
            "gold_sales": round(b_sales, 2),
            "active_loan_portfolio": round(b_active_prin, 2),
            "interest_income": round(b_int_inc, 2),
            "fee_other_income": round(b_fee_inc, 2),
            "total_expenses": round(b_exp, 2),
            "net_profit": b_net,
            "closing_cash": round(b_cash, 2),
        })

    result = {
        "status": "success",
        "meta": {
            "scope": scope_up,
            "branch_id": b_id,
            "from_date": f_date,
            "to_date": t_date,
            "basis": basis_up,
            "rate_22k": rate_22k,
            "rate_24k": rate_24k,
            "depreciation_rate_pct": dep_rate_pct,
        },
        "branches": branches,
        "opening_balance": ob_row,
        "kpis": {
            "total_turnover": round(gold_sales_value + gold_sales_making_charge + bullion_bar_sales_amt + sum(x["new_loan_disbursed"] for x in branch_matrix if scope_up == "CONSOLIDATED" or x["branch_id"] == b_id), 2),
            "gross_profit": gross_profit,
            "total_income": total_pl_income,
            "total_expense": total_pl_expense,
            "net_profit": net_profit,
            "total_assets": total_assets,
            "total_liabilities": total_liabilities,
        },
        "trading_account": {
            "debit": {
                "opening_gold_stock": round(opening_gold_stock_val, 2),
                "old_gold_purchases": round(gold_purchases_amt, 2),
                "bullion_ornament_purchases": round(bullion_ornament_purchase_amt, 2),
                "bullion_making_charges": round(bullion_making_charges, 2),
                "refining_charges": round(refining_charges, 2),
                "gross_profit_cd": round(max(0.0, gross_profit), 2),
                "total": round(max(trading_debit_total, trading_credit_total), 2),
            },
            "credit": {
                "gold_sales_value": round(gold_sales_value, 2),
                "making_charges_collected": round(gold_sales_making_charge, 2),
                "bullion_bar_sales": round(bullion_bar_sales_amt, 2),
                "closing_gold_stock_grams": round(closing_gold_grams, 3),
                "closing_gold_stock_value": round(closing_gold_value, 2),
                "gross_loss_cd": round(max(0.0, -gross_profit), 2),
                "total": round(max(trading_debit_total, trading_credit_total), 2),
            },
        },
        "profit_and_loss": {
            "expenses": {
                "gross_loss_bd": round(max(0.0, -gross_profit), 2),
                "category_breakdown": expense_by_category,
                "total_operating_expenses": round(total_operating_expenses, 2),
                "staff_incentives": round(staff_incentive_exp, 2),
                "agent_commissions": round(agent_commission_exp, 2),
                "bank_locker_finance_cost": round(bank_locker_finance_cost, 2),
                "si_fd_returns_paid": round(si_returns_exp, 2),
                "depreciation": round(depreciation_expense, 2),
                "net_profit": round(max(0.0, net_profit), 2),
                "total": round(max(total_pl_income, total_pl_expense), 2),
            },
            "incomes": {
                "gross_profit_bd": round(max(0.0, gross_profit), 2),
                "loan_interest_collected": round(interest_collected_net, 2),
                "accrued_interest_included": round(accrued_int_in_pl, 2),
                "accrued_interest_memo": round(accrued_interest_receivable, 2),
                "pledge_processing_charges": round(pledge_processing_charges, 2),
                "notice_and_other_loan_charges": round(loan_repay_charges_collected, 2),
                "gss_penalty_income": round(gss_penalty_income, 2),
                "other_approved_incomes": round(approved_other_incomes, 2),
                "net_loss": round(max(0.0, -net_profit), 2),
                "total": round(max(total_pl_income, total_pl_expense), 2),
            },
        },
        "balance_sheet": {
            "liabilities": {
                "opening_capital": round(opening_capital, 2),
                "director_net_capital": round(director_net_capital, 2),
                "current_period_net_profit": round(net_profit, 2),
                "bank_locker_borrowings": round(bank_locker_liability, 2),
                "gss_deposits": round(gss_deposit_liability, 2),
                "rd_deposits": round(rd_deposit_liability, 2),
                "si_fd_deposits": round(si_deposit_liability, 2),
                "unpaid_agent_commissions": round(unpaid_agent_comm, 2),
                "ho_current_account": round(ho_current_account_net, 2),
                "ho_current_breakdown": ho_current_breakdown,
                "migration_or_interbranch_diff": round(balancing_adjustment, 2),
                "total": total_liabilities,
            },
            "assets": {
                "gross_fixed_assets": round(gross_fixed_assets, 2),
                "less_depreciation": round(depreciation_expense, 2),
                "net_fixed_assets": round(net_fixed_assets, 2),
                "active_gold_loan_principal": round(active_loan_principal, 2),
                "accrued_interest_receivable": round(accrued_int_in_pl, 2),
                "closing_gold_stock_grams": round(closing_gold_grams, 3),
                "closing_gold_stock_value": round(closing_gold_value, 2),
                "branch_cash_in_hand": round(branch_cash_total, 2),
                "company_bank_balances": round(company_bank_total, 2),
                "vendor_advances_receivable": round(vendor_receivable_val, 2),
                "total": total_assets,
            },
        },
        "branch_matrix": branch_matrix,
    }

    if len(_ACCOUNTS_REPORT_CACHE) >= 4:
        _ACCOUNTS_REPORT_CACHE.clear()

    _ACCOUNTS_REPORT_CACHE[cache_k] = (now_ts, result)
    return result

# ==============================================================================
# 🎯 SALES TEAM HUB: DAILY & MONTHLY TARGETS, ACHIEVEMENTS & CASH CLOSE STATUS (/sales)
# ==============================================================================

_SALES_DASHBOARD_CACHE = {}
_SALES_CACHE_TTL = 45.0


def _clear_sales_cache():
    import gc
    _SALES_DASHBOARD_CACHE.clear()
    gc.collect()


def _get_sales_user_permissions(staff_id: Optional[int]) -> dict:
    import json as _py_json

    if not staff_id or int(staff_id) <= 0:
        return {"allowed": False}
    try:
        try:
            res = (
                supabase.table("mg_staff_users")
                .select(
                    "id, full_name, username, role_key, branch_id, is_active, can_manage_users, "
                    "can_access_sales_hub, can_set_sales_targets, can_view_all_sales_branches, sales_allowed_branches"
                )
                .eq("id", int(staff_id))
                .limit(1)
                .execute()
                .data or []
            )
        except Exception:
            res = (
                supabase.table("mg_staff_users")
                .select("id, full_name, username, role_key, branch_id, is_active, can_manage_users")
                .eq("id", int(staff_id))
                .limit(1)
                .execute()
                .data or []
            )

        if not res:
            return {"allowed": False}
        u = res[0]
        if u.get("is_active") is False:
            return {"allowed": False}

        r_up = str(u.get("role_key") or "").strip().upper()
        is_admin = bool(
            r_up in ("HQ_ADMIN", "SUPER_ADMIN", "ADMIN", "MD", "CEO")
            or u.get("can_manage_users") is True
        )
        is_sales_head = (r_up == "SALES_HEAD")
        has_sales_access = bool(is_admin or is_sales_head or u.get("can_access_sales_hub") is True)
        if not has_sales_access:
            return {"allowed": False}

        can_set_targets = bool(is_admin or is_sales_head or u.get("can_set_sales_targets") is True)
        view_all = bool(is_admin or is_sales_head or u.get("can_view_all_sales_branches") is True)

        raw_brs = u.get("sales_allowed_branches") or []
        if isinstance(raw_brs, str):
            try:
                raw_brs = _py_json.loads(raw_brs)
            except Exception:
                raw_brs = []

        allowed_branch_ids = []
        for x in raw_brs:
            try:
                if int(x) > 0:
                    allowed_branch_ids.append(int(x))
            except Exception:
                pass

        if not view_all and not allowed_branch_ids and u.get("branch_id"):
            allowed_branch_ids = [int(u["branch_id"])]

        return {
            "allowed": True,
            "staff_id": int(u["id"]),
            "full_name": u.get("full_name") or u.get("username") or "Staff",
            "role_key": r_up,
            "is_admin": is_admin,
            "can_set_targets": can_set_targets,
            "view_all_branches": view_all,
            "allowed_branch_ids": sorted(list(set(allowed_branch_ids))),
        }
    except Exception:
        return {"allowed": False}


@app.get("/sales", include_in_schema=False)
def serve_sales_page():
    if os.path.exists("static/sales.html"):
        return FileResponse(
            "static/sales.html",
            headers={
                "Cache-Control": "no-store, no-cache, must-revalidate, max-age=0",
                "Pragma": "no-cache",
                "Expires": "0",
            },
        )
    raise HTTPException(status_code=404, detail="Sales page not found.")

@app.get("/audit", include_in_schema=False)
def serve_audit_page():
    if os.path.exists("static/audit.html"):
        return FileResponse(
            "static/audit.html",
            headers={
                "Cache-Control": "no-store, no-cache, must-revalidate, max-age=0",
                "Pragma": "no-cache",
                "Expires": "0",
            },
        )
    raise HTTPException(status_code=404, detail="Audit page not found.")


@app.get("/api/sales/my-access")
def check_my_sales_access(staff_id: int = 0):
    perm = _get_sales_user_permissions(staff_id)
    return {"status": "success", "access": perm}


@app.get("/api/sales/staff-access-list")
def get_sales_staff_access_list(staff_id: int = 0):
    perm = _get_sales_user_permissions(staff_id)
    if not perm.get("allowed") or not perm.get("is_admin"):
        raise HTTPException(status_code=403, detail="⛔ அட்மின் மட்டுமே யூசர் அனுமதிகளை மாற்ற முடியும்.")

    try:
        try:
            users = (
                supabase.table("mg_staff_users")
                .select(
                    "id, full_name, username, role_key, branch_id, is_active, "
                    "can_access_sales_hub, can_set_sales_targets, can_view_all_sales_branches, sales_allowed_branches"
                )
                .eq("is_active", True)
                .order("full_name", desc=False)
                .execute()
                .data or []
            )
        except Exception:
            users = (
                supabase.table("mg_staff_users")
                .select("id, full_name, username, role_key, branch_id, is_active")
                .eq("is_active", True)
                .order("full_name", desc=False)
                .execute()
                .data or []
            )
        branches = supabase.table("mg_branches").select("id, branch_name, branch_code").order("id", desc=False).execute().data or []
        return {"status": "success", "users": users, "branches": branches}
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"பணியாளர் பட்டியல் பிழை: {str(e)}")


@app.post("/api/sales/staff-access/save")
def save_sales_staff_access(data: dict):
    admin_id = int(data.get("admin_id") or 0)
    perm = _get_sales_user_permissions(admin_id)
    if not perm.get("allowed") or not perm.get("is_admin"):
        raise HTTPException(status_code=403, detail="⛔ அட்மின் மட்டுமே யூசர் அனுமதிகளைச் சேமிக்க முடியும்.")

    target_user_id = int(data.get("target_user_id") or 0)
    if target_user_id <= 0:
        raise HTTPException(status_code=400, detail="பணியாளரைத் தேர்வு செய்யவும்.")

    can_access = bool(data.get("can_access_sales_hub", False))
    can_set_tgt = bool(data.get("can_set_sales_targets", False)) if can_access else False
    view_all = bool(data.get("can_view_all_sales_branches", False)) if can_access else False
    raw_ids = data.get("sales_allowed_branches") or []
    clean_ids = sorted(list(set(int(x) for x in raw_ids if str(x).isdigit() and int(x) > 0))) if can_access else []

    try:
        supabase.table("mg_staff_users").update({
            "can_access_sales_hub": can_access,
            "can_set_sales_targets": can_set_tgt,
            "can_view_all_sales_branches": view_all,
            "sales_allowed_branches": clean_ids,
        }).eq("id", target_user_id).execute()
        _clear_sales_cache()
        return {"status": "success", "message": "✅ பணியாளரின் Sales & கிளை அனுமதிகள் வெற்றிகரமாகச் சேமிக்கப்பட்டன!"}
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"அனுமதி சேமிப்புப் பிழை: {str(e)}")


@app.post("/api/sales/targets/save")
def save_sales_targets(data: dict):
    staff_id = int(data.get("staff_id") or 0)
    perm = _get_sales_user_permissions(staff_id)
    if not perm.get("allowed") or not perm.get("can_set_targets"):
        raise HTTPException(status_code=403, detail="⛔ விற்பனை இலக்குகளை (Targets) நிர்ணயிக்க உங்களுக்கு அனுமதி இல்லை.")

    target_month = str(data.get("target_month") or "").strip()[:7]
    if len(target_month) != 7 or "-" not in target_month:
        raise HTTPException(status_code=400, detail="மாதத்தைச் சரியாகத் தேர்வு செய்யவும் (YYYY-MM).")

    rows = data.get("targets") or []
    if not rows:
        raise HTTPException(status_code=400, detail="சேமிக்க இலக்கு விவரங்கள் இல்லை.")

    now_iso = datetime.now(IST).isoformat()
    upsert_list = []
    for r in rows:
        bid = int(r.get("branch_id") or 0)
        if bid <= 0:
            continue
        if not perm.get("view_all_branches") and bid not in perm.get("allowed_branch_ids", []):
            continue
        upsert_list.append({
            "target_month": target_month,
            "branch_id": bid,
            "new_gold_loan_target": round(float(r.get("new_gold_loan_target") or 0), 2),
            "regular_interest_target": round(float(r.get("regular_interest_target") or 0), 2),
            "loan_portfolio_growth_target": round(float(r.get("loan_portfolio_growth_target") or 0), 2),
            "gold_purchase_target": round(float(r.get("gold_purchase_target") or 0), 2),
            "gold_sales_target": round(float(r.get("gold_sales_target") or 0), 2),
            "gss_scheme_target": round(float(r.get("gss_scheme_target") or 0), 2),
            "rd_scheme_target": round(float(r.get("rd_scheme_target") or 0), 2),
            "si_scheme_target": round(float(r.get("si_scheme_target") or 0), 2),
            "new_customers_target": int(float(r.get("new_customers_target") or 0)),
            "updated_by": staff_id,
            "updated_at": now_iso,
        })

    if not upsert_list:
        raise HTTPException(status_code=403, detail="உங்களுக்கு அனுமதிக்கப்பட்ட கிளைகள் எதுவும் இல்லை.")

    try:
        supabase.table("mg_sales_targets").upsert(upsert_list, on_conflict="target_month,branch_id").execute()
        _clear_sales_cache()
        return {"status": "success", "message": f"✅ {target_month} மாதத்திற்கான {len(upsert_list)} கிளைகளின் இலக்குகள் சேமிக்கப்பட்டன!"}
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"இலக்கு சேமிப்புப் பிழை: {str(e)}")


@app.post("/api/sales/targets/copy-previous")
def copy_previous_month_sales_targets(data: dict):
    staff_id = int(data.get("staff_id") or 0)
    perm = _get_sales_user_permissions(staff_id)
    if not perm.get("allowed") or not perm.get("can_set_targets"):
        raise HTTPException(status_code=403, detail="⛔ இலக்குகளை நகலெடுக்க உங்களுக்கு அனுமதி இல்லை.")

    target_month = str(data.get("target_month") or "").strip()[:7]
    if len(target_month) != 7 or "-" not in target_month:
        raise HTTPException(status_code=400, detail="மாதம் தவறானது.")

    try:
        y, m = map(int, target_month.split("-"))
        prev_y, prev_m = (y - 1, 12) if m == 1 else (y, m - 1)
        prev_month = f"{prev_y:04d}-{prev_m:02d}"

        prev_rows = supabase.table("mg_sales_targets").select("*").eq("target_month", prev_month).execute().data or []
        if not prev_rows:
            raise HTTPException(status_code=404, detail=f"முந்தைய மாதத்தில் ({prev_month}) பதிவு செய்யப்பட்ட இலக்குகள் எதுவும் இல்லை.")

        now_iso = datetime.now(IST).isoformat()
        copy_list = []
        for r in prev_rows:
            bid = int(r.get("branch_id") or 0)
            if not perm.get("view_all_branches") and bid not in perm.get("allowed_branch_ids", []):
                continue
            copy_list.append({
                "target_month": target_month,
                "branch_id": bid,
                "new_gold_loan_target": float(r.get("new_gold_loan_target") or 0),
                "regular_interest_target": float(r.get("regular_interest_target") or 0),
                "loan_portfolio_growth_target": float(r.get("loan_portfolio_growth_target") or 0),
                "gold_purchase_target": float(r.get("gold_purchase_target") or 0),
                "gold_sales_target": float(r.get("gold_sales_target") or 0),
                "gss_scheme_target": float(r.get("gss_scheme_target") or 0),
                "rd_scheme_target": float(r.get("rd_scheme_target") or 0),
                "si_scheme_target": float(r.get("si_scheme_target") or 0),
                "new_customers_target": int(r.get("new_customers_target") or 0),
                "updated_by": staff_id,
                "updated_at": now_iso,
            })

        supabase.table("mg_sales_targets").upsert(copy_list, on_conflict="target_month,branch_id").execute()
        _clear_sales_cache()
        return {"status": "success", "message": f"✅ {prev_month} மாத இலக்குகள் {target_month} மாதத்திற்கு நகலெடுக்கப்பட்டன!"}
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"நகலெடுக்கும் பிழை: {str(e)}")


@app.get("/api/sales/dashboard")
def get_sales_dashboard(
    staff_id: int = 0,
    target_month: str = "",
    selected_date: str = "",
    branch_id: int = 0,
    force_refresh: int = 0
):
    import calendar as _py_cal

    try:
        perm = _get_sales_user_permissions(staff_id)
        if not perm.get("allowed"):
            raise HTTPException(status_code=403, detail="⛔ Sales பக்கத்தைப் பார்க்க உங்களுக்கு அனுமதி இல்லை.")

        now_ist = datetime.now(IST)
        today_str = now_ist.strftime("%Y-%m-%d")
        d_date = (selected_date or today_str).strip()[:10]
        if len(d_date) != 10:
            d_date = today_str

        t_month = (target_month or d_date[:7]).strip()[:7]
        try:
            y, m = map(int, t_month.split("-"))
        except Exception:
            y, m = now_ist.year, now_ist.month
            t_month = f"{y:04d}-{m:02d}"

        last_day = _py_cal.monthrange(y, m)[1]
        m_start = f"{y:04d}-{m:02d}-01"
        m_end = f"{y:04d}-{m:02d}-{last_day:02d}"

        selected_bid = int(branch_id or 0)
        view_all = perm.get("view_all_branches", False)
        allowed_ids = perm.get("allowed_branch_ids", [])

        if selected_bid > 0 and not view_all and selected_bid not in allowed_ids:
            raise HTTPException(status_code=403, detail="⛔ இந்தக் கிளையின் விவரங்களைப் பார்க்க உங்களுக்கு அனுமதி இல்லை.")

        cache_key = (perm["staff_id"], t_month, d_date, selected_bid, tuple(allowed_ids), view_all)
        now_ts = time.time()
        if not force_refresh and cache_key in _SALES_DASHBOARD_CACHE:
            c_ts, c_val = _SALES_DASHBOARD_CACHE[cache_key]
            if (now_ts - c_ts) < _SALES_CACHE_TTL:
                return c_val

        def _safe_q(tbl: str, cols: str, fallback_cols: str = "", paginated: bool = False):
            try:
                if paginated:
                    return _fetch_all_rows_paginated(tbl, cols, order_col="id", desc=False)
                return supabase.table(tbl).select(cols).limit(5000).execute().data or []
            except Exception:
                if fallback_cols:
                    try:
                        if paginated:
                            return _fetch_all_rows_paginated(tbl, fallback_cols, order_col="id", desc=False)
                        return supabase.table(tbl).select(fallback_cols).limit(5000).execute().data or []
                    except Exception:
                        return []
                return []

        def _fetch_targets_safe():
            try:
                return supabase.table("mg_sales_targets").select("*").eq("target_month", t_month).execute().data or []
            except Exception:
                return []

        with ThreadPoolExecutor(max_workers=8) as ex:
            f_branches = ex.submit(lambda: _safe_q("mg_branches", "id, branch_name, branch_code"))
            f_targets = ex.submit(_fetch_targets_safe)
            f_cash_days = ex.submit(lambda: _safe_q(
                "mg_branch_cash_days",
                "id, branch_id, business_date, opening_balance, closing_balance, status"
            ))
            f_loans = ex.submit(lambda: _safe_q(
                "mg_gold_loans",
                "id, branch_id, customer_id, status, transaction_date, closed_date, loan_amount, outstanding_principal, total_net_weight",
                paginated=True
            ))
            f_reps = ex.submit(lambda: _safe_q(
                "mg_loan_repayments",
                "id, loan_id, branch_id, action_type, interest_paid, principal_paid, discount_amount, transaction_date",
                paginated=True
            ))
            f_gp = ex.submit(lambda: _safe_q(
                "mg_gold_purchases",
                "id, branch_id, customer_id, transaction_date, total_net_weight, total_purchase_amount, status"
            ))
            f_gs = ex.submit(lambda: _safe_q(
                "mg_gold_sales",
                "id, branch_id, customer_id, transaction_date, net_weight, total_sale_amount"
            ))
            f_gss_acc = ex.submit(lambda: _safe_q(
                "mg_customer_savings_accounts",
                "id, branch_id, customer_id, monthly_amount, total_amount_paid, status, created_at",
                fallback_cols="id, branch_id, customer_id, total_amount_paid, status, created_at"
            ))
            f_gss_tx = ex.submit(lambda: _safe_q(
                "mg_savings_transactions",
                "id, account_id, transaction_date, amount_paid"
            ))
            f_rd_acc = ex.submit(lambda: _safe_q(
                "mg_rd_accounts",
                "id, branch_id, customer_id, monthly_amount, total_amount_paid, status, created_at",
                fallback_cols="id, branch_id, customer_id, total_amount_paid, status, created_at"
            ))
            f_rd_tx = ex.submit(lambda: _safe_q(
                "mg_rd_transactions",
                "id, rd_account_id, transaction_date, amount_paid"
            ))
            f_si_acc = ex.submit(lambda: _safe_q(
                "mg_si_accounts",
                "id, branch_id, customer_id, principal_amount, status, created_at"
            ))
            f_custs = ex.submit(lambda: _safe_q(
                "mg_customers",
                "id, branch_id, created_at",
                fallback_cols="id, created_at",
                paginated=True
            ))

            all_branches = f_branches.result()
            target_rows = f_targets.result()
            cash_days = f_cash_days.result()
            loans = f_loans.result()
            reps = f_reps.result()
            gps = f_gp.result()
            gs_sales = f_gs.result()
            gss_accs = f_gss_acc.result()
            gss_txns = f_gss_tx.result()
            rd_accs = f_rd_acc.result()
            rd_txns = f_rd_tx.result()
            si_accs = f_si_acc.result()
            customers = f_custs.result()

        visible_branches = [
            b for b in all_branches
            if view_all or int(b["id"]) in allowed_ids
        ]
        target_map = {int(t["branch_id"]): t for t in target_rows}

        loan_info_map = {}
        cust_branch_fallback = {}
        for ln in loans:
            if ln.get("id"):
                loan_info_map[int(ln["id"])] = ln
            if ln.get("customer_id") and ln.get("branch_id") and int(ln["customer_id"]) not in cust_branch_fallback:
                cust_branch_fallback[int(ln["customer_id"])] = int(ln["branch_id"])

        for gp in gps:
            if gp.get("customer_id") and gp.get("branch_id") and int(gp["customer_id"]) not in cust_branch_fallback:
                cust_branch_fallback[int(gp["customer_id"])] = int(gp["branch_id"])

        gss_branch_map = {int(a["id"]): int(a.get("branch_id") or 0) for a in gss_accs if a.get("id")}
        rd_branch_map = {int(a["id"]): int(a.get("branch_id") or 0) for a in rd_accs if a.get("id")}

        for a in gss_accs + rd_accs + si_accs:
            if a.get("customer_id") and a.get("branch_id") and int(a["customer_id"]) not in cust_branch_fallback:
                cust_branch_fallback[int(a["customer_id"])] = int(a["branch_id"])

        def _is_day(d_val: Any) -> bool:
            return str(d_val or "").strip()[:10] == d_date

        def _in_m(d_val: Any) -> bool:
            ds = str(d_val or "").strip()[:10]
            return bool(ds) and (m_start <= ds <= m_end)

        def _before_m(d_val: Any) -> bool:
            ds = str(d_val or "").strip()[:10]
            return bool(ds) and (ds < m_start)

        def _is_regular_interest(rp: dict) -> bool:
            act_up = str(rp.get("action_type") or "").strip().upper()
            if "CLOSE" in act_up or "CLOSURE" in act_up:
                return False
            ln_obj = loan_info_map.get(int(rp.get("loan_id") or 0))
            if ln_obj and str(ln_obj.get("status") or "").upper() == "CLOSED":
                c_dt = str(ln_obj.get("closed_date") or "")[:10]
                t_dt = str(rp.get("transaction_date") or "")[:10]
                if c_dt and t_dt and c_dt == t_dt and float(rp.get("principal_paid") or 0) > 0:
                    return False
            return True

        today_d_obj = now_ist.date()

        branch_rows = []
        daily_branch_rows = []

        for br in visible_branches:
            bid = int(br["id"])
            t_rec = target_map.get(bid, {})

            # --- A. கிளை கல்லா முடித்த தேதி (Cash / Day Close Status) ---
            br_cd_list = [cd for cd in cash_days if int(cd.get("branch_id") or 0) == bid and str(cd.get("business_date") or "").strip()]
            br_cd_list.sort(key=lambda x: str(x.get("business_date") or "")[:10])

            closed_recs = [cd for cd in br_cd_list if str(cd.get("status") or "").strip().upper() == "CLOSED"]
            open_recs = [cd for cd in br_cd_list if str(cd.get("status") or "").strip().upper() == "OPEN"]

            last_closed_rec = closed_recs[-1] if closed_recs else None
            last_closed_date = str(last_closed_rec.get("business_date") or "")[:10] if last_closed_rec else ""
            last_closing_cash = round(float(last_closed_rec.get("closing_balance") or 0), 2) if last_closed_rec else 0.0
            latest_open_date = str(open_recs[-1].get("business_date") or "")[:10] if open_recs else ""

            sel_day_rec = next((cd for cd in br_cd_list if str(cd.get("business_date") or "")[:10] == d_date), None)
            sel_day_status = str(sel_day_rec.get("status") or "NOT_OPENED").strip().upper() if sel_day_rec else "NOT_OPENED"

            days_behind = 999
            if last_closed_date:
                try:
                    lcd_obj = datetime.strptime(last_closed_date, "%Y-%m-%d").date()
                    days_behind = max(0, (today_d_obj - lcd_obj).days)
                except Exception:
                    days_behind = 999

            cash_close_info = {
                "last_closed_date": last_closed_date,
                "last_closing_cash": last_closing_cash,
                "latest_open_date": latest_open_date,
                "selected_day_status": sel_day_status,
                "days_behind": days_behind,
            }

            # --- B. மாதாந்திர கணக்கீடுகள் (Monthly Target vs Achieved) ---
            new_loans_m = [
                l for l in loans
                if int(l.get("branch_id") or 0) == bid and str(l.get("status") or "").upper() != "CANCELLED" and _in_m(l.get("transaction_date"))
            ]
            ach_new_loan = round(sum(float(l.get("loan_amount") or 0) for l in new_loans_m), 2)
            ach_new_loan_wt = round(sum(float(l.get("total_net_weight") or 0) for l in new_loans_m), 3)
            ach_new_loan_cnt = len(new_loans_m)

            ach_reg_interest = round(sum(
                max(0.0, float(rp.get("interest_paid") or 0) - float(rp.get("discount_amount") or 0))
                for rp in reps
                if int(rp.get("branch_id") or 0) == bid and _in_m(rp.get("transaction_date")) and _is_regular_interest(rp)
            ), 2)

            disb_before = sum(
                float(l.get("loan_amount") or 0) for l in loans
                if int(l.get("branch_id") or 0) == bid and str(l.get("status") or "").upper() != "CANCELLED" and _before_m(l.get("transaction_date"))
            )
            prin_rep_before = sum(
                float(r.get("principal_paid") or 0) for r in reps
                if int(r.get("branch_id") or 0) == bid and _before_m(r.get("transaction_date"))
            )
            opening_aum = round(max(0.0, disb_before - prin_rep_before), 2)
            prin_rep_in_m = sum(
                float(r.get("principal_paid") or 0) for r in reps
                if int(r.get("branch_id") or 0) == bid and _in_m(r.get("transaction_date"))
            )
            closing_aum = round(max(0.0, opening_aum + ach_new_loan - prin_rep_in_m), 2)
            ach_aum_growth = round(closing_aum - opening_aum, 2)

            gp_m = [
                g for g in gps
                if int(g.get("branch_id") or 0) == bid and str(g.get("status") or "").upper() != "CANCELLED" and _in_m(g.get("transaction_date"))
            ]
            ach_gold_purchase = round(sum(float(g.get("total_purchase_amount") or 0) for g in gp_m), 2)
            ach_gp_wt = round(sum(float(g.get("total_net_weight") or 0) for g in gp_m), 3)

            gs_m = [s for s in gs_sales if int(s.get("branch_id") or 0) == bid and _in_m(s.get("transaction_date"))]
            ach_gold_sales = round(sum(float(s.get("total_sale_amount") or 0) for s in gs_m), 2)
            ach_gs_wt = round(sum(float(s.get("net_weight") or 0) for s in gs_m), 3)

            gss_tx_m = [tx for tx in gss_txns if gss_branch_map.get(int(tx.get("account_id") or 0)) == bid and _in_m(tx.get("transaction_date"))]
            gss_tx_acc_ids_m = {int(tx.get("account_id") or 0) for tx in gss_tx_m}
            gss_new_m = [a for a in gss_accs if int(a.get("branch_id") or 0) == bid and _in_m(a.get("created_at"))]
            ach_gss = round(
                sum(float(tx.get("amount_paid") or 0) for tx in gss_tx_m)
                + sum(float(a.get("monthly_amount") or a.get("total_amount_paid") or 0) for a in gss_new_m if int(a.get("id") or 0) not in gss_tx_acc_ids_m),
                2
            )

            rd_tx_m = [tx for tx in rd_txns if rd_branch_map.get(int(tx.get("rd_account_id") or 0)) == bid and _in_m(tx.get("transaction_date"))]
            rd_tx_acc_ids_m = {int(tx.get("rd_account_id") or 0) for tx in rd_tx_m}
            rd_new_m = [a for a in rd_accs if int(a.get("branch_id") or 0) == bid and _in_m(a.get("created_at"))]
            ach_rd = round(
                sum(float(tx.get("amount_paid") or 0) for tx in rd_tx_m)
                + sum(float(a.get("monthly_amount") or a.get("total_amount_paid") or 0) for a in rd_new_m if int(a.get("id") or 0) not in rd_tx_acc_ids_m),
                2
            )

            si_new_m = [a for a in si_accs if int(a.get("branch_id") or 0) == bid and _in_m(a.get("created_at"))]
            ach_si = round(sum(float(a.get("principal_amount") or 0) for a in si_new_m), 2)

            new_cust_cnt = sum(
                1 for c in customers
                if _in_m(c.get("created_at"))
                and (int(c.get("branch_id") or 0) or cust_branch_fallback.get(int(c.get("id") or 0), 0)) == bid
            )

            t_new_loan = float(t_rec.get("new_gold_loan_target") or 0)
            t_reg_int = float(t_rec.get("regular_interest_target") or 0)
            t_aum_grw = float(t_rec.get("loan_portfolio_growth_target") or 0)
            t_gp = float(t_rec.get("gold_purchase_target") or 0)
            t_gs = float(t_rec.get("gold_sales_target") or 0)
            t_gss = float(t_rec.get("gss_scheme_target") or 0)
            t_rd = float(t_rec.get("rd_scheme_target") or 0)
            t_si = float(t_rec.get("si_scheme_target") or 0)
            t_cust = int(t_rec.get("new_customers_target") or 0)

            pcts = []
            for a_v, t_v in [
                (ach_new_loan, t_new_loan),
                (ach_reg_interest, t_reg_int),
                (max(0.0, ach_aum_growth), t_aum_grw),
                (ach_gold_purchase, t_gp),
                (ach_gold_sales, t_gs),
                (ach_gss, t_gss),
                (ach_rd, t_rd),
                (ach_si, t_si),
                (float(new_cust_cnt), float(t_cust)),
            ]:
                if t_v > 0:
                    pcts.append(min(150.0, (a_v / t_v) * 100.0))
            overall_pct = round(sum(pcts) / len(pcts), 1) if pcts else 0.0

            branch_rows.append({
                "branch_id": bid,
                "branch_code": br.get("branch_code") or "BR",
                "branch_name": br.get("branch_name") or f"Branch #{bid}",
                "overall_pct": overall_pct,
                "cash_close_info": cash_close_info,
                "metrics": {
                    "new_gold_loan": {"target": t_new_loan, "achieved": ach_new_loan, "extra": f"{ach_new_loan_cnt} கடன் | {ach_new_loan_wt:.2f}g"},
                    "regular_interest": {"target": t_reg_int, "achieved": ach_reg_interest, "extra": "முடிப்பு வட்டி தவிர்த்து"},
                    "loan_portfolio_growth": {"target": t_aum_grw, "achieved": ach_aum_growth, "extra": f"ஆரம்பம்: ₹{opening_aum:,.0f} ➔ ₹{closing_aum:,.0f}"},
                    "gold_purchase": {"target": t_gp, "achieved": ach_gold_purchase, "extra": f"{ach_gp_wt:.2f}g"},
                    "gold_sales": {"target": t_gs, "achieved": ach_gold_sales, "extra": f"{ach_gs_wt:.2f}g"},
                    "gss_scheme": {"target": t_gss, "achieved": ach_gss, "extra": f"{len(gss_new_m)} புதிய கணக்கு"},
                    "rd_scheme": {"target": t_rd, "achieved": ach_rd, "extra": f"{len(rd_new_m)} புதிய கணக்கு"},
                    "si_scheme": {"target": t_si, "achieved": ach_si, "extra": f"{len(si_new_m)} புதிய வைப்பு"},
                    "new_customers": {"target": t_cust, "achieved": new_cust_cnt, "extra": "நபர்கள்"},
                }
            })

            # --- C. குறிப்பிட்ட நாளின் பிசினஸ் (Selected Date Daily Business) ---
            new_loans_d = [
                l for l in loans
                if int(l.get("branch_id") or 0) == bid and str(l.get("status") or "").upper() != "CANCELLED" and _is_day(l.get("transaction_date"))
            ]
            d_new_loan = round(sum(float(l.get("loan_amount") or 0) for l in new_loans_d), 2)
            d_new_loan_wt = round(sum(float(l.get("total_net_weight") or 0) for l in new_loans_d), 3)
            d_new_loan_cnt = len(new_loans_d)

            d_reg_interest = round(sum(
                max(0.0, float(rp.get("interest_paid") or 0) - float(rp.get("discount_amount") or 0))
                for rp in reps
                if int(rp.get("branch_id") or 0) == bid and _is_day(rp.get("transaction_date")) and _is_regular_interest(rp)
            ), 2)

            d_prin_repaid = round(sum(
                float(r.get("principal_paid") or 0) for r in reps
                if int(r.get("branch_id") or 0) == bid and _is_day(r.get("transaction_date"))
            ), 2)
            d_aum_growth = round(d_new_loan - d_prin_repaid, 2)

            gp_d = [
                g for g in gps
                if int(g.get("branch_id") or 0) == bid and str(g.get("status") or "").upper() != "CANCELLED" and _is_day(g.get("transaction_date"))
            ]
            d_gold_purchase = round(sum(float(g.get("total_purchase_amount") or 0) for g in gp_d), 2)
            d_gp_wt = round(sum(float(g.get("total_net_weight") or 0) for g in gp_d), 3)

            gs_d = [s for s in gs_sales if int(s.get("branch_id") or 0) == bid and _is_day(s.get("transaction_date"))]
            d_gold_sales = round(sum(float(s.get("total_sale_amount") or 0) for s in gs_d), 2)
            d_gs_wt = round(sum(float(s.get("net_weight") or 0) for s in gs_d), 3)

            gss_tx_d = [tx for tx in gss_txns if gss_branch_map.get(int(tx.get("account_id") or 0)) == bid and _is_day(tx.get("transaction_date"))]
            gss_tx_acc_ids_d = {int(tx.get("account_id") or 0) for tx in gss_tx_d}
            gss_new_d = [a for a in gss_accs if int(a.get("branch_id") or 0) == bid and _is_day(a.get("created_at"))]
            d_gss = round(
                sum(float(tx.get("amount_paid") or 0) for tx in gss_tx_d)
                + sum(float(a.get("monthly_amount") or a.get("total_amount_paid") or 0) for a in gss_new_d if int(a.get("id") or 0) not in gss_tx_acc_ids_d),
                2
            )

            rd_tx_d = [tx for tx in rd_txns if rd_branch_map.get(int(tx.get("rd_account_id") or 0)) == bid and _is_day(tx.get("transaction_date"))]
            rd_tx_acc_ids_d = {int(tx.get("rd_account_id") or 0) for tx in rd_tx_d}
            rd_new_d = [a for a in rd_accs if int(a.get("branch_id") or 0) == bid and _is_day(a.get("created_at"))]
            d_rd = round(
                sum(float(tx.get("amount_paid") or 0) for tx in rd_tx_d)
                + sum(float(a.get("monthly_amount") or a.get("total_amount_paid") or 0) for a in rd_new_d if int(a.get("id") or 0) not in rd_tx_acc_ids_d),
                2
            )

            si_new_d = [a for a in si_accs if int(a.get("branch_id") or 0) == bid and _is_day(a.get("created_at"))]
            d_si = round(sum(float(a.get("principal_amount") or 0) for a in si_new_d), 2)

            d_new_cust = sum(
                1 for c in customers
                if _is_day(c.get("created_at"))
                and (int(c.get("branch_id") or 0) or cust_branch_fallback.get(int(c.get("id") or 0), 0)) == bid
            )

            daily_branch_rows.append({
                "branch_id": bid,
                "branch_code": br.get("branch_code") or "BR",
                "branch_name": br.get("branch_name") or f"Branch #{bid}",
                "cash_close_info": cash_close_info,
                "metrics": {
                    "new_gold_loan": {"value": d_new_loan, "extra": f"{d_new_loan_cnt} கடன் | {d_new_loan_wt:.2f}g"},
                    "regular_interest": {"value": d_reg_interest, "extra": "முடிப்பு வட்டி தவிர்த்து"},
                    "loan_portfolio_growth": {"value": d_aum_growth, "extra": f"பட்டுவாடா ₹{d_new_loan:,.0f} - அசல் ₹{d_prin_repaid:,.0f}"},
                    "gold_purchase": {"value": d_gold_purchase, "extra": f"{d_gp_wt:.2f}g"},
                    "gold_sales": {"value": d_gold_sales, "extra": f"{d_gs_wt:.2f}g"},
                    "gss_scheme": {"value": d_gss, "extra": f"{len(gss_new_d)} புதிய கணக்கு"},
                    "rd_scheme": {"value": d_rd, "extra": f"{len(rd_new_d)} புதிய கணக்கு"},
                    "si_scheme": {"value": d_si, "extra": f"{len(si_new_d)} புதிய வைப்பு"},
                    "new_customers": {"value": d_new_cust, "extra": "நபர்கள்"},
                }
            })

        ranked_branches = sorted(branch_rows, key=lambda x: (x["overall_pct"], x["metrics"]["new_gold_loan"]["achieved"]), reverse=True)
        daily_sorted = sorted(daily_branch_rows, key=lambda x: x["metrics"]["new_gold_loan"]["value"], reverse=True)

        metric_keys = [
            "new_gold_loan", "regular_interest", "loan_portfolio_growth",
            "gold_purchase", "gold_sales", "gss_scheme", "rd_scheme", "si_scheme", "new_customers"
        ]

        # மாதாந்திர சுருக்கம்
        scope_rows = [r for r in branch_rows if selected_bid == 0 or r["branch_id"] == selected_bid]
        summary = {}
        for mk in metric_keys:
            t_sum = round(sum(float(r["metrics"][mk]["target"] or 0) for r in scope_rows), 2)
            a_sum = round(sum(float(r["metrics"][mk]["achieved"] or 0) for r in scope_rows), 2)
            pct = round((a_sum / t_sum) * 100.0, 1) if t_sum > 0 else 0.0
            summary[mk] = {
                "target": int(t_sum) if mk == "new_customers" else t_sum,
                "achieved": int(a_sum) if mk == "new_customers" else a_sum,
                "pct": pct,
                "shortfall": round(max(0.0, t_sum - a_sum), 2),
            }

        # தினசரி சுருக்கம்
        daily_scope_rows = [r for r in daily_branch_rows if selected_bid == 0 or r["branch_id"] == selected_bid]
        daily_summary = {}
        for mk in metric_keys:
            d_sum = round(sum(float(r["metrics"][mk]["value"] or 0) for r in daily_scope_rows), 2)
            daily_summary[mk] = int(d_sum) if mk == "new_customers" else d_sum

        m_end_d = datetime.strptime(m_end, "%Y-%m-%d").date()
        remaining_days = max(1, (m_end_d - today_d_obj).days + 1) if today_d_obj <= m_end_d else 0

        out = {
            "status": "success",
            "permissions": perm,
            "meta": {
                "target_month": t_month,
                "selected_date": d_date,
                "today_date": today_str,
                "month_start": m_start,
                "month_end": m_end,
                "selected_branch_id": selected_bid,
                "remaining_days": remaining_days,
            },
            "branches": visible_branches,
            "daily_summary": daily_summary,
            "daily_branch_rows": daily_sorted,
            "summary": summary,
            "branch_rows": ranked_branches,
        }
        if len(_SALES_DASHBOARD_CACHE) >= 4:
            _SALES_DASHBOARD_CACHE.clear()
        _SALES_DASHBOARD_CACHE[cache_key] = (now_ts, out)
        return out
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Sales Dashboard பிழை: {str(e)}")

# ==============================================================================
# 🔄 LOAN-TO-GP CONVERSION (அடகு நகையைக் கிளைக்கு எடுக்காமலேயே GP செய்தல்)
# ==============================================================================

@app.post("/api/loan/request-gp-conversion")
def request_loan_to_gp_conversion(data: dict):
    try:
        loan_id = int(data.get("loan_id") or 0)
        visit_id = int(data.get("visit_id") or 0) or None
        branch_id = int(data.get("branch_id") or 1)
        customer_id = int(data.get("customer_id") or 0)
        closure_amount = float(data.get("closure_amount") or 0)
        staff_id = int(data.get("staff_id") or 1)

        ln_res = supabase.table("mg_gold_loans").select("id, loan_no, status").eq("id", loan_id).execute().data or []
        if not ln_res or ln_res[0].get("status") != "ACTIVE":
            raise HTTPException(status_code=400, detail="இந்த நகைக்கடன் நடப்பு நிலையில் (ACTIVE) இல்லை.")
        loan_no = ln_res[0]["loan_no"]

        # ஏற்கனவே PENDING அல்லது APPROVED கோரிக்கை இருந்தால் மீண்டும் உருவாக்காமல் தடுத்தல்
        dup = (
            supabase.table("mg_loan_to_gp_requests")
            .select("*")
            .eq("loan_id", loan_id)
            .in_("status", ["PENDING", "APPROVED"])
            .execute()
            .data or []
        )
        if dup:
            return {
                "status": "success",
                "message": f"⏳ {loan_no} கடனுக்கு ஏற்கனவே GP மாற்றக் கோரிக்கை ({dup[0]['status']}) உள்ளது!",
                "data": dup[0]
            }

        pkt_res = supabase.table("mg_gold_packets").select("current_location, packet_status").eq("loan_no", loan_no).execute().data or []
        pkt_loc = pkt_res[0].get("current_location") if pkt_res else "BRANCH"

        ins = supabase.table("mg_loan_to_gp_requests").insert({
            "loan_id": loan_id,
            "loan_no": loan_no,
            "customer_id": customer_id,
            "branch_id": branch_id,
            "visit_id": visit_id,
            "closure_amount": round(closure_amount, 2),
            "packet_location": pkt_loc,
            "status": "PENDING",
            "requested_by": staff_id,
            "created_at": datetime.now(IST).isoformat()
        }).execute()

        return {
            "status": "success",
            "message": f"✅ கடன் ({loan_no}) GP-க்கு மாற்ற தலைமையக ஒப்புதலுக்கு அனுப்பப்பட்டது!",
            "data": ins.data[0] if ins.data else {}
        }
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Loan-to-GP கோரிக்கை பிழை: {str(e)}")


@app.get("/api/hq/pending-loan-to-gp")
def get_hq_pending_loan_to_gp():
    try:
        rows = (
            supabase.table("mg_loan_to_gp_requests")
            .select("*")
            .eq("status", "PENDING")
            .order("id", desc=True)
            .execute()
            .data or []
        )
        if not rows:
            return {"status": "success", "data": []}

        c_map = get_cached_customer_map()
        br_rows = supabase.table("mg_branches").select("id, branch_name").execute().data or []
        b_map = {b["id"]: b["branch_name"] for b in br_rows}

        for r in rows:
            c = c_map.get(r.get("customer_id"), {})
            r["customer_name"] = c.get("name", "-")
            r["customer_mobile"] = c.get("mobile", "-")
            r["branch_name"] = b_map.get(r.get("branch_id"), f"Branch #{r.get('branch_id')}")
            ln = supabase.table("mg_gold_loans").select("total_net_weight, loan_amount, ornament_photo").eq("id", r["loan_id"]).execute().data or []
            if ln:
                r["net_weight"] = ln[0].get("total_net_weight", 0)
                r["loan_amount"] = ln[0].get("loan_amount", 0)
                r["ornament_photo"] = ln[0].get("ornament_photo")
        return {"status": "success", "data": rows}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/api/hq/approve-loan-to-gp")
def hq_approve_loan_to_gp(data: dict):
    try:
        req_id = int(data.get("request_id") or 0)
        action = str(data.get("action") or "APPROVE").upper()
        admin_id = int(data.get("admin_id") or 1)
        new_st = "APPROVED" if action == "APPROVE" else "REJECTED"

        supabase.table("mg_loan_to_gp_requests").update({
            "status": new_st,
            "approved_by": admin_id,
            "approved_at": datetime.now(IST).isoformat()
        }).eq("id", req_id).execute()

        msg = "✅ Loan-to-GP மாற்றத்திற்கு அனுமதி வழங்கப்பட்டது! கிளை GP பக்கத்தில் நகை விபரங்கள் தோன்றும்." if new_st == "APPROVED" else "❌ Loan-to-GP கோரிக்கை நிராகரிக்கப்பட்டது."
        return {"status": "success", "message": msg}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/api/gp/approved-loan-conversions/{customer_id}")
def get_approved_loan_to_gp_for_customer(customer_id: int, branch_id: int = 0):
    try:
        q = (
            supabase.table("mg_loan_to_gp_requests")
            .select("*")
            .eq("customer_id", customer_id)
            .eq("status", "APPROVED")
            .order("id", desc=True)
        )
        if branch_id:
            q = q.eq("branch_id", branch_id)
        reqs = q.execute().data or []

        enriched = []
        for r in reqs:
            ln = (
                supabase.table("mg_gold_loans")
                .select("*, mg_gold_loan_items(*)")
                .eq("id", r["loan_id"])
                .limit(1)
                .execute()
                .data or []
            )
            if ln:
                r["loan_details"] = ln[0]
                enriched.append(r)
        return {"status": "success", "data": enriched}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@app.post("/api/visit/{visit_id}/save-draft")
def save_visit_draft_cart(visit_id: int, data: dict):
    try:
        v_res = (
            supabase.table("mg_customer_visits")
            .select("id, status")
            .eq("id", visit_id)
            .limit(1)
            .execute()
        )
        if not v_res.data:
            raise HTTPException(status_code=404, detail="வருகைப் பதிவு கிடைக்கவில்லை.")
        curr_st = str(v_res.data[0].get("status") or "").upper()
        if curr_st in ("PENDING_HQ", "VERIFIED", "CANCELLED"):
            raise HTTPException(status_code=409, detail="இந்த வருகை ஏற்கனவே முடிந்துவிட்டது அல்லது ரத்து செய்யப்பட்டுள்ளது.")

        draft_obj = {
            "cart": data.get("cart") or [],
            "ornaments": data.get("ornaments") or [],
            "exemption_status": str(data.get("exemption_status") or "NONE").strip().upper(),
            "bank_transfer_id": data.get("bank_transfer_id"),
            "bank_status": str(data.get("bank_status") or "NONE").strip().upper(),
            "pay_cash": float(data.get("pay_cash") or 0),
            "pay_bank": float(data.get("pay_bank") or 0),
            "denominations": data.get("denominations") or None,
            "selected_mode": str(data.get("selected_mode") or "FULL_CASH").strip().upper(),
            "saved_at": str(data.get("saved_at") or "").strip(),
            "updated_at": datetime.now(IST).isoformat()
        }

        supabase.table("mg_customer_visits").update({
            "draft_cart_json": draft_obj
        }).eq("id", visit_id).execute()

        return {"status": "success", "message": "கூடை விவரங்கள் பாதுகாப்பாகச் சேமிக்கப்பட்டன."}
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Draft சேமிப்புப் பிழை: {str(e)}")


@app.get("/api/visit/{visit_id}/draft")
def get_visit_draft_cart(visit_id: int):
    try:
        v_res = (
            supabase.table("mg_customer_visits")
            .select("id, customer_id, branch_id, status, otp_exemption_status, otp_exempted, draft_cart_json")
            .eq("id", visit_id)
            .limit(1)
            .execute()
        )
        if not v_res.data:
            raise HTTPException(status_code=404, detail="வருகைப் பதிவு கிடைக்கவில்லை.")
        row = v_res.data[0]
        draft = row.get("draft_cart_json") or {}
        if isinstance(draft, str):
            try:
                draft = json.loads(draft)
            except Exception:
                draft = {}
        if not isinstance(draft, dict):
            draft = {}

        # mg_bank_transfers அட்டவணையில் உள்ள நேரடி ஒப்புதல் நிலையை எடுத்தல்
        live_bank_status = None
        bt_id = draft.get("bank_transfer_id")
        if bt_id:
            try:
                bt_res = (
                    supabase.table("mg_bank_transfers")
                    .select("status")
                    .eq("id", int(bt_id))
                    .limit(1)
                    .execute()
                )
                if bt_res.data:
                    live_bank_status = str(bt_res.data[0].get("status") or "").strip().upper()
                    draft["bank_status"] = live_bank_status
                    if live_bank_status == "APPROVED" and draft.get("exemption_status") == "WAITING_BANK_HQ":
                        draft["exemption_status"] = "BANK_APPROVED"
                    elif live_bank_status == "REJECTED" and draft.get("exemption_status") == "WAITING_BANK_HQ":
                        draft["exemption_status"] = "NONE"
            except Exception:
                pass

        # 🔓 வட்டி தள்ளுபடி (Rebate) ஒப்புதல் முடிந்திருந்தால் WAITING_HQ பூட்டைத் திறந்து OTP பக்கம் வரவைத்தல்
        if str(draft.get("exemption_status") or "").upper() == "WAITING_HQ" and str(row.get("otp_exemption_status") or "").upper() != "REQUESTED":
            try:
                draft_cart = draft.get("cart") if isinstance(draft.get("cart"), list) else []
                reb_ids = [int(it["rebate_req_id"]) for it in draft_cart if isinstance(it, dict) and it.get("rebate_req_id")]
                reb_rows = []
                if reb_ids:
                    reb_rows = supabase.table("mg_rebate_approvals").select("id, status").in_("id", reb_ids).execute().data or []
                elif row.get("customer_id") and row.get("branch_id"):
                    reb_rows = (
                        supabase.table("mg_rebate_approvals")
                        .select("id, status")
                        .eq("customer_id", int(row["customer_id"]))
                        .eq("branch_id", int(row["branch_id"]))
                        .order("id", desc=True)
                        .limit(1)
                        .execute()
                        .data or []
                    )
                if reb_rows:
                    reb_sts = [str(x.get("status") or "").strip().upper() for x in reb_rows]
                    if "PENDING" not in reb_sts and any(s in ("APPROVED", "REJECTED") for s in reb_sts):
                        draft["exemption_status"] = "NONE"
            except Exception:
                pass

        return {
            "status": "success",
            "visit_status": row.get("status"),
            "otp_exemption_status": row.get("otp_exemption_status"),
            "otp_exempted": bool(row.get("otp_exempted")),
            "bank_status": live_bank_status,
            "draft": draft
        }
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Draft மீட்டெடுப்புப் பிழை: {str(e)}")


@app.get("/api/branch/{branch_id}/pending-holds")
def get_branch_pending_holds(branch_id: int):
    try:
        rows = (
            supabase.table("mg_customer_visits")
            .select("id, customer_id, branch_id, status, audit_status, purpose, otp_exemption_status, otp_exempted, draft_cart_json, created_at")
            .eq("branch_id", branch_id)
            .in_("status", ["IN_PROGRESS", "HOLD", "WAITING_HQ"])
            .order("id", desc=True)
            .limit(20)
            .execute()
            .data or []
        )
        if not rows:
            return {"status": "success", "data": []}

        parsed_drafts = {}
        bt_ids = []
        for r in rows:
            draft = r.pop("draft_cart_json", None) or {}
            if isinstance(draft, str):
                try:
                    draft = json.loads(draft)
                except Exception:
                    draft = {}
            if not isinstance(draft, dict):
                draft = {}
            parsed_drafts[r["id"]] = draft
            if draft.get("bank_transfer_id"):
                try:
                    bt_ids.append(int(draft["bank_transfer_id"]))
                except Exception:
                    pass

        # அனைத்து ஹோல்டு வங்கி ஒப்புதல்களின் நேரடி நிலையை ஒரே குவெரியில் எடுத்தல்
        bt_status_map = {}
        if bt_ids:
            try:
                bt_rows = (
                    supabase.table("mg_bank_transfers")
                    .select("id, status")
                    .in_("id", list(set(bt_ids)))
                    .execute()
                    .data or []
                )
                for btr in bt_rows:
                    bt_status_map[int(btr["id"])] = str(btr.get("status") or "").strip().upper()
            except Exception:
                pass

        c_map = get_cached_customer_map()
        for r in rows:
            c = c_map.get(r.get("customer_id"), {})
            r["customer_name"] = c.get("name", f"Customer #{r.get('customer_id')}")
            r["customer_mobile"] = c.get("mobile", "-")

            draft = parsed_drafts.get(r["id"], {})
            draft_cart = draft.get("cart") if isinstance(draft, dict) else []
            if not isinstance(draft_cart, list):
                draft_cart = []

            bt_id = draft.get("bank_transfer_id")
            live_bt_st = None
            if bt_id is not None:
                try:
                    live_bt_st = bt_status_map.get(int(bt_id))
                except Exception:
                    live_bt_st = None

            final_bt_st = live_bt_st or draft.get("bank_status")
            final_ex_st = draft.get("exemption_status")
            if live_bt_st == "APPROVED" and final_ex_st == "WAITING_BANK_HQ":
                final_ex_st = "BANK_APPROVED"
            elif live_bt_st == "REJECTED" and final_ex_st in ("WAITING_BANK_HQ", "BANK_APPROVED"):
                final_ex_st = "NONE"

            r["has_draft_cart"] = len(draft_cart) > 0
            r["draft_item_count"] = len(draft_cart)
            r["draft_exemption_status"] = final_ex_st
            r["draft_bank_transfer_id"] = bt_id
            r["draft_bank_status"] = final_bt_st
            r["draft_selected_mode"] = draft.get("selected_mode")
            r["draft_pay_cash"] = float(draft.get("pay_cash") or 0)
            r["draft_pay_bank"] = float(draft.get("pay_bank") or 0)
            r["draft_saved_at"] = draft.get("saved_at")

            # Loan-to-GP கோரிக்கை உள்ளதா எனச் சரிபார்த்தல்
            gp_req = (
                supabase.table("mg_loan_to_gp_requests")
                .select("id, loan_no, status")
                .eq("visit_id", r["id"])
                .in_("status", ["PENDING", "APPROVED"])
                .limit(1)
                .execute()
                .data or []
            )
            r["gp_req_status"] = gp_req[0]["status"] if gp_req else None
            r["gp_loan_no"] = gp_req[0]["loan_no"] if gp_req else None

            # 🔓 LTV Deviation அப்ரூவல் ஆனதா எனச் சரிபார்த்து WAITING_HQ பூட்டை ரீலீஸ் செய்தல்
            r["ltv_status"] = None
            try:
                ltv_req = (
                    supabase.table("mg_loan_deviation_approvals")
                    .select("*")
                    .eq("customer_id", r.get("customer_id"))
                    .eq("branch_id", branch_id)
                    .order("id", desc=True)
                    .limit(1)
                    .execute()
                    .data or []
                )
                if ltv_req:
                    ltv_st = str(ltv_req[0].get("status") or ltv_req[0].get("approval_status") or "").strip().upper()
                    r["ltv_status"] = ltv_st
                    if ltv_st in ("APPROVED", "REJECTED") and final_ex_st == "WAITING_HQ":
                        if r.get("otp_exemption_status") != "REQUESTED" and r.get("gp_req_status") != "PENDING":
                            r["draft_exemption_status"] = "NONE"
            except Exception:
                pass

            # 🔓 வட்டி தள்ளுபடி (Rebate) அப்ரூவல் ஆனதா எனச் சரிபார்த்து WAITING_HQ பூட்டை ரீலீஸ் செய்தல்
            r["rebate_status"] = None
            try:
                reb_ids = [int(it["rebate_req_id"]) for it in draft_cart if isinstance(it, dict) and it.get("rebate_req_id")]
                reb_rows = []
                if reb_ids:
                    reb_rows = (
                        supabase.table("mg_rebate_approvals")
                        .select("id, status")
                        .in_("id", reb_ids)
                        .execute()
                        .data or []
                    )
                else:
                    reb_rows = (
                        supabase.table("mg_rebate_approvals")
                        .select("id, status")
                        .eq("customer_id", r.get("customer_id"))
                        .eq("branch_id", branch_id)
                        .order("id", desc=True)
                        .limit(1)
                        .execute()
                        .data or []
                    )
                if reb_rows:
                    reb_sts = [str(x.get("status") or "").strip().upper() for x in reb_rows]
                    if "PENDING" in reb_sts:
                        r["rebate_status"] = "PENDING"
                    elif "APPROVED" in reb_sts:
                        r["rebate_status"] = "APPROVED"
                    elif "REJECTED" in reb_sts:
                        r["rebate_status"] = "REJECTED"

                    if r["rebate_status"] in ("APPROVED", "REJECTED") and r.get("draft_exemption_status") == "WAITING_HQ":
                        if (
                            str(r.get("otp_exemption_status") or "").upper() != "REQUESTED"
                            and r.get("gp_req_status") != "PENDING"
                            and r.get("ltv_status") != "PENDING"
                        ):
                            r["draft_exemption_status"] = "NONE"
            except Exception:
                pass

        return {"status": "success", "data": rows}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

# ==============================================================================
# 🧑‍💼 HRMS MODULE — PHASE 1 (ATTENDANCE GPS+SELFIE, STAFF HR PROFILE, BRANCH GPS)
# ==============================================================================
import math
from fastapi.responses import FileResponse

def _haversine_meters(lat1, lon1, lat2, lon2):
    """இரு GPS புள்ளிகளுக்கு இடையிலான தூரத்தை மீட்டரில் கணக்கிடும்."""
    R = 6371000
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlam = math.radians(lon2 - lon1)
    a = math.sin(dphi / 2) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(dlam / 2) ** 2
    return int(round(2 * R * math.atan2(math.sqrt(a), math.sqrt(1 - a))))

@app.get("/hrms")
def serve_hrms_page():
    return FileResponse("static/hrms.html")

@app.get("/api/hrms/attendance/report")
def hrms_attendance_report(
    date: str = "",
    branch_id: str = "ALL",
    staff_id: str = "ALL",
):
    """நாள், கிளை, பணியாளர் வாரியாக விரிவான வருகை அறிக்கை."""
    try:
        q = supabase.table("hr_attendance").select("*")
        if date:
            q = q.eq("att_date", date.strip()[:10])
        rows = q.order("id", desc=True).limit(500).execute().data or []

        staff_rows = supabase.table("mg_staff_users").select("id, full_name, emp_code, branch_id").execute().data or []
        br_rows = supabase.table("mg_branches").select("id, branch_name").execute().data or []

        s_map = {int(s["id"]): s for s in staff_rows if s.get("id") is not None}
        b_map = {int(b["id"]): b.get("branch_name") or "-" for b in br_rows if b.get("id") is not None}

        result = []
        for r in rows:
            sid = int(r["staff_id"]) if r.get("staff_id") is not None else 0
            st = s_map.get(sid, {})
            bid = int(r.get("branch_id") or st.get("branch_id") or 0)

            if branch_id and branch_id != "ALL" and str(bid) != str(branch_id):
                continue
            if staff_id and staff_id != "ALL" and str(sid) != str(staff_id):
                continue

            result.append({
                "att_date": r.get("att_date"),
                "branch_name": b_map.get(bid, "-"),
                "staff_name": st.get("full_name") or f"Staff #{sid}",
                "check_in_time": r.get("check_in_time"),
                "check_out_time": r.get("check_out_time"),
                "is_late": r.get("is_late"),
                "late_minutes": r.get("late_minutes"),
                "check_in_distance_m": r.get("check_in_distance_m"),
                "check_in_photo_url": r.get("check_in_photo_url"),
                "check_in_inside_fence": r.get("check_in_inside_fence"),
            })

        return {"status": "success", "data": result}
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"வருகை அறிக்கை பிழை: {str(e)}")

@app.get("/api/hrms/init-data")
def hrms_get_init_data():
    """பணியாளர்கள், கிளைகள் மற்றும் இன்றைய வருகை நிலவரத்தை எடுக்கும்."""
    try:
        branches = supabase.table("mg_branches").select("*").order("id").execute().data or []
        staff = supabase.table("mg_staff_users").select("*").order("id").execute().data or []
        today_str = datetime.now(IST).strftime("%Y-%m-%d")
        today_att = supabase.table("hr_attendance").select("*").eq("att_date", today_str).execute().data or []
        return {
            "status": "success",
            "today": today_str,
            "branches": branches,
            "staff": staff,
            "today_attendance": today_att
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"HRMS தரவு எடுக்கும் பிழை: {str(e)}")

@app.put("/api/hrms/branch/{branch_id}/gps")
def hrms_update_branch_gps(branch_id: int, data: dict):
    """கிளையின் GPS எல்லை (Geofence) அமைத்தல்."""
    try:
        lat = float(data.get("latitude"))
        lng = float(data.get("longitude"))
        radius = int(data.get("geofence_radius_m") or 100)
        supabase.table("mg_branches").update({
            "latitude": lat,
            "longitude": lng,
            "geofence_radius_m": radius
        }).eq("id", branch_id).execute()
        return {"status": "success", "message": "✅ கிளையின் GPS எல்லை வெற்றிகரமாகச் சேமிக்கப்பட்டது!"}
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"GPS சேமிப்புப் பிழை: {str(e)}")

@app.put("/api/hrms/staff/{staff_id}/hr-profile")
def hrms_update_staff_hr_profile(staff_id: int, data: dict):
    """பணியாளரின் Shift நேரம், Week Off, சம்பளம் & சுயவிபரம் புதுப்பித்தல்."""
    try:
        basic = float(data.get("basic_salary") or 0)
        hra = float(data.get("hra_allowance") or 0)
        other = float(data.get("other_allowance") or 0)
        gross = basic + hra + other

        upd = {
            "emp_code": str(data.get("emp_code") or "").strip() or None,
            "designation": str(data.get("designation") or "Staff").strip(),
            "joining_date": data.get("joining_date") or None,
            "shift_start_time": str(data.get("shift_start_time") or "09:30").strip(),
            "shift_end_time": str(data.get("shift_end_time") or "18:30").strip(),
            "grace_minutes": int(data.get("grace_minutes") if data.get("grace_minutes") is not None else 5),
            "week_off_type": str(data.get("week_off_type") or "EVERY_SUNDAY").strip(),
            "alt_week_off_day": str(data.get("alt_week_off_day") or "TUESDAY").strip(),
            "probation_months": int(data.get("probation_months") if data.get("probation_months") is not None else 3),
            "basic_salary": basic,
            "hra_allowance": hra,
            "other_allowance": other,
            "gross_salary": gross,
            "bank_name": str(data.get("bank_name") or "").strip() or None,
            "bank_account_no": str(data.get("bank_account_no") or "").strip() or None,
            "bank_ifsc": str(data.get("bank_ifsc") or "").strip().upper() or None,
            "pan_no": str(data.get("pan_no") or "").strip().upper() or None,
            "blood_group": str(data.get("blood_group") or "").strip() or None,
            "emergency_contact": str(data.get("emergency_contact") or "").strip() or None,
            "address": str(data.get("address") or "").strip() or None,
            "is_active": bool(data.get("is_active", True)),
            "can_access_hrms_admin": bool(data.get("can_access_hrms_admin", False))
        }
        supabase.table("mg_staff_users").update(upd).eq("id", staff_id).execute()
        return {"status": "success", "message": "✅ பணியாளர் HR விபரங்கள் வெற்றிகரமாகப் புதுப்பிக்கப்பட்டன!"}
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"பணியாளர் விபரம் சேமிப்புப் பிழை: {str(e)}")

@app.post("/api/hrms/attendance/punch")
def hrms_attendance_punch(data: dict):
    """தினசரி Live Camera செல்ஃபி + GPS Check-In / Check-Out பதிவு."""
    try:
        staff_id = int(data.get("staff_id"))
        punch_type = str(data.get("punch_type") or "IN").upper()  # IN | OUT
        lat = data.get("latitude")
        lng = data.get("longitude")
        photo_b64 = data.get("photo_base64")

        if not photo_b64:
            raise HTTPException(status_code=400, detail="📸 வருகைப் பதிவிற்கு நேரடி செல்ஃபி படம் கட்டாயம்!")
        if lat is None or lng is None:
            raise HTTPException(status_code=400, detail="📍 GPS இருப்பிடம் (Location) அனுமதி தேவை!")

        st_res = supabase.table("mg_staff_users").select("*").eq("id", staff_id).limit(1).execute().data
        if not st_res:
            raise HTTPException(status_code=404, detail="பணியாளர் விபரம் கிடைக்கவில்லை.")
        staff = st_res[0]
        branch_id = int(staff.get("branch_id") or 1)

        br_res = supabase.table("mg_branches").select("*").eq("id", branch_id).limit(1).execute().data
        branch = br_res[0] if br_res else {}

        # 1. கிளை GPS தூரம் கணக்கிடுதல்
        dist_m = 0
        inside_fence = True
        if branch.get("latitude") is not None and branch.get("longitude") is not None:
            dist_m = _haversine_meters(float(lat), float(lng), float(branch["latitude"]), float(branch["longitude"]))
            max_r = int(branch.get("geofence_radius_m") or 100)
            inside_fence = dist_m <= max_r

        # 2. செல்ஃபி படத்தை Supabase Storage-ல் சேமித்தல்
        photo_url = upload_base64_to_storage(photo_b64, folder="hr_attendance") if "upload_base64_to_storage" in globals() else photo_b64

        now_ist = datetime.now(IST)
        today_str = now_ist.strftime("%Y-%m-%d")
        now_iso = now_ist.isoformat()

        existing = supabase.table("hr_attendance").select("*").eq("staff_id", staff_id).eq("att_date", today_str).limit(1).execute().data

        if punch_type == "IN":
            if existing and existing[0].get("check_in_time"):
                raise HTTPException(status_code=400, detail="⚠️ இன்றைய வருகை (Check-In) ஏற்கனவே பதிவு செய்யப்பட்டுவிட்டது!")

            # Late கணக்கீடு (Shift Start + 5 நிமிட கிரேஸ்)
            s_start = str(staff.get("shift_start_time") or "09:30")
            sh, sm = [int(x) for x in s_start.split(":")[:2]]
            grace = int(staff.get("grace_minutes") if staff.get("grace_minutes") is not None else 5)
            sched_in = now_ist.replace(hour=sh, minute=sm, second=0, microsecond=0)
            diff_min = int((now_ist - sched_in).total_seconds() // 60)
            is_late = diff_min > grace
            late_mins = max(0, diff_min) if is_late else 0

            # பகிர்வு விடுமுறை (Shared Holiday) நாளில் வேலை பார்த்தால் நிலை குறித்தல்
            hol = supabase.table("hr_holidays").select("*").eq("holiday_date", today_str).limit(1).execute().data
            att_status = "SHARED_HOLIDAY_WORK" if (hol and hol[0].get("holiday_type") == "SHARED_HOLIDAY") else "PRESENT"

            rec = {
                "staff_id": staff_id,
                "branch_id": branch_id,
                "att_date": today_str,
                "check_in_time": now_iso,
                "check_in_photo_url": photo_url,
                "check_in_lat": float(lat),
                "check_in_lng": float(lng),
                "check_in_distance_m": dist_m,
                "check_in_inside_fence": inside_fence,
                "is_late": is_late,
                "late_minutes": late_mins,
                "status": att_status,
                "updated_at": now_iso
            }
            if existing:
                supabase.table("hr_attendance").update(rec).eq("id", existing[0]["id"]).execute()
            else:
                supabase.table("hr_attendance").insert(rec).execute()

            msg = f"✅ காலை வருகை (Check-In) பதிவானது! ({now_ist.strftime('%I:%M %p')})"
            if is_late:
                msg += f" — ⚠️ {late_mins} நிமிடம் தாமதம் (Late)"
            if not inside_fence:
                msg += f" | 📍 கிளைக்கு வெளியே ({dist_m}m)"
            return {"status": "success", "message": msg}

        else:  # OUT
            if not existing or not existing[0].get("check_in_time"):
                raise HTTPException(status_code=400, detail="⚠️ முதலில் காலை வருகை (Check-In) பதிவு செய்யவும்!")
            if existing[0].get("check_out_time"):
                raise HTTPException(status_code=400, detail="⚠️ இன்றைய மாலை வெளியேற்றம் (Check-Out) ஏற்கனவே பதிவாகிவிட்டது!")

            s_end = str(staff.get("shift_end_time") or "18:30")
            eh, em = [int(x) for x in s_end.split(":")[:2]]
            sched_out = now_ist.replace(hour=eh, minute=em, second=0, microsecond=0)
            early_diff = int((sched_out - now_ist).total_seconds() // 60)
            is_early = early_diff > 0
            early_mins = max(0, early_diff)

            supabase.table("hr_attendance").update({
                "check_out_time": now_iso,
                "check_out_photo_url": photo_url,
                "check_out_lat": float(lat),
                "check_out_lng": float(lng),
                "check_out_distance_m": dist_m,
                "check_out_inside_fence": inside_fence,
                "is_early_exit": is_early,
                "early_exit_minutes": early_mins,
                "updated_at": now_iso
            }).eq("id", existing[0]["id"]).execute()

            msg = f"✅ மாலை வெளியேற்றம் (Check-Out) பதிவானது! ({now_ist.strftime('%I:%M %p')})"
            if is_early:
                msg += f" — ⚠️ {early_mins} நிமிடம் முன்கூட்டியே வெளியேற்றம் (Early Exit)"
            return {"status": "success", "message": msg}
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"வருகைப் பதிவு பிழை: {str(e)}")


# ==============================================================================
# 📅 HRMS MODULE — PHASE 2 (HOLIDAYS, LEAVE/PERMISSION/LATE REQUESTS & HQ APPROVAL)
# ==============================================================================

@app.get("/api/hrms/holidays")
def hrms_get_holidays():
    """முழு விடுமுறை & பகிர்வு விடுமுறைப் பட்டியல்."""
    try:
        rows = supabase.table("hr_holidays").select("*").order("holiday_date").execute().data or []
        return {"status": "success", "data": rows}
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"விடுமுறைப் பட்டியல் பிழை: {str(e)}")

@app.post("/api/hrms/holiday/create")
def hrms_create_holiday(data: dict):
    """புதிய முழு விடுமுறை (FULL_HOLIDAY) அல்லது பகிர்வு விடுமுறை (SHARED_HOLIDAY) சேர்த்தல்."""
    try:
        h_date = str(data.get("holiday_date") or "").strip()[:10]
        h_name = str(data.get("holiday_name") or "").strip()
        h_type = str(data.get("holiday_type") or "FULL_HOLIDAY").strip().upper()
        remarks = str(data.get("remarks") or "").strip()
        created_by = int(data.get("created_by") or 1)

        if not h_date or not h_name:
            raise HTTPException(status_code=400, detail="தேதி மற்றும் விடுமுறையின் பெயரை உள்ளிடவும்.")

        supabase.table("hr_holidays").insert({
            "holiday_date": h_date,
            "holiday_name": h_name,
            "holiday_type": h_type,
            "remarks": remarks,
            "created_by": created_by
        }).execute()
        return {"status": "success", "message": f"✅ '{h_name}' ({h_date}) விடுமுறைப் பட்டியலில் சேர்க்கப்பட்டது!"}
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"விடுமுறை சேமிப்புப் பிழை: {str(e)}")

@app.delete("/api/hrms/holiday/{holiday_id}")
def hrms_delete_holiday(holiday_id: int):
    try:
        supabase.table("hr_holidays").delete().eq("id", holiday_id).execute()
        return {"status": "success", "message": "விடுமுறை நீக்கப்பட்டது."}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

def _ensure_lop_yearly_credit(staff_id: int, cur_year: int) -> float:
    """ஒவ்வொரு ஆண்டும் ஜனவரி 1 அன்று முந்தைய ஆண்டின் LOP இருப்புடன் +12 நாட்கள் தானாகச் சேர்க்கும்."""
    ex = (
        supabase.table("hr_leave_balances")
        .select("*")
        .eq("staff_id", staff_id)
        .eq("leave_type_code", "LOP")
        .eq("year", cur_year)
        .limit(1)
        .execute()
        .data or []
    )
    if ex:
        return float(ex[0].get("balance_days") or 0)

    # முந்தைய ஆண்டின் மீதி LOP இருப்பு இருந்தால் அதனுடன் 12 சேர்த்தல்
    prev = (
        supabase.table("hr_leave_balances")
        .select("balance_days")
        .eq("staff_id", staff_id)
        .eq("leave_type_code", "LOP")
        .eq("year", cur_year - 1)
        .limit(1)
        .execute()
        .data or []
    )
    prev_bal = float(prev[0].get("balance_days") or 0) if prev else 0.0
    new_cred = prev_bal + 12.0

    supabase.table("hr_leave_balances").insert({
        "staff_id": staff_id,
        "leave_type_code": "LOP",
        "year": cur_year,
        "credited_days": new_cred,
        "used_days": 0.0,
        "balance_days": new_cred,
        "updated_at": datetime.now(IST).isoformat()
    }).execute()
    return new_cred

def _sync_shared_holiday_comp_off(staff_id: int, cur_year: int) -> float:
    """பகிர்வு விடுமுறை (SHARED_HOLIDAY) அன்று வருகை புரிந்தால் மட்டுமே +1 Comp-Off தானாகக் கணக்கிடும்."""
    hols = (
        supabase.table("hr_holidays")
        .select("holiday_date")
        .eq("holiday_type", "SHARED_HOLIDAY")
        .gte("holiday_date", f"{cur_year}-01-01")
        .lte("holiday_date", f"{cur_year}-12-31")
        .execute()
        .data or []
    )
    sh_dates = [h["holiday_date"] for h in hols if h.get("holiday_date")]
    earned = 0.0
    if sh_dates:
        att = (
            supabase.table("hr_attendance")
            .select("att_date, check_in_time")
            .eq("staff_id", staff_id)
            .in_("att_date", sh_dates)
            .execute()
            .data or []
        )
        earned = float(sum(1 for a in att if a.get("check_in_time")))

    ex = (
        supabase.table("hr_leave_balances")
        .select("*")
        .eq("staff_id", staff_id)
        .eq("leave_type_code", "COMP_OFF")
        .eq("year", cur_year)
        .limit(1)
        .execute()
        .data or []
    )
    if ex:
        used = float(ex[0].get("used_days") or 0)
        cred = max(float(ex[0].get("credited_days") or 0), earned)
        bal = max(0.0, cred - used)
        if cred != float(ex[0].get("credited_days") or 0) or bal != float(ex[0].get("balance_days") or 0):
            supabase.table("hr_leave_balances").update({
                "credited_days": cred,
                "balance_days": bal,
                "updated_at": datetime.now(IST).isoformat()
            }).eq("id", ex[0]["id"]).execute()
        return bal
    else:
        if earned > 0:
            supabase.table("hr_leave_balances").insert({
                "staff_id": staff_id,
                "leave_type_code": "COMP_OFF",
                "year": cur_year,
                "credited_days": earned,
                "used_days": 0.0,
                "balance_days": earned,
                "updated_at": datetime.now(IST).isoformat()
            }).execute()
        return earned

@app.get("/api/hrms/leave/summary/{staff_id}")
def hrms_get_leave_summary(staff_id: int):
    """பணியாளரின் PL, Comp-Off, LOP இருப்பு, Probation நிலை & இந்த மாத பெர்மிசன் எண்ணிக்கை."""
    try:
        now_ist = datetime.now(IST)
        cur_year = now_ist.year
        month_prefix = now_ist.strftime("%Y-%m")

        st_res = supabase.table("mg_staff_users").select("id, full_name, joining_date, probation_months").eq("id", staff_id).limit(1).execute().data
        staff = st_res[0] if st_res else {}

        in_probation = False
        prob_months = int(staff.get("probation_months") if staff.get("probation_months") is not None else 3)
        j_date = staff.get("joining_date")
        if j_date and prob_months > 0:
            try:
                jd = datetime.strptime(str(j_date)[:10], "%Y-%m-%d")
                months_worked = (now_ist.year - jd.year) * 12 + (now_ist.month - jd.month)
                if months_worked < prob_months:
                    in_probation = True
            except Exception:
                pass

        # தானியங்கி Comp-Off (Shared Holiday வருகை) & LOP (+12/ஆண்டு) ஒத்திசைவு
        comp_bal = _sync_shared_holiday_comp_off(staff_id, cur_year)
        lop_bal = _ensure_lop_yearly_credit(staff_id, cur_year)

        bal_rows = supabase.table("hr_leave_balances").select("*").eq("staff_id", staff_id).eq("year", cur_year).execute().data or []
        balances = {r["leave_type_code"]: float(r.get("balance_days") or 0) for r in bal_rows}

        req_rows = (
            supabase.table("hr_leave_requests")
            .select("*")
            .eq("staff_id", staff_id)
            .eq("status", "APPROVED")
            .gte("from_date", f"{month_prefix}-01")
            .lte("from_date", f"{month_prefix}-31")
            .execute()
            .data or []
        )
        perm_used = sum(int(r.get("permission_units") or 0) for r in req_rows)

        return {
            "status": "success",
            "in_probation": in_probation,
            "probation_months": prob_months,
            "pl_balance": 0.0 if in_probation else balances.get("PL", 0.0),
            "comp_off_balance": comp_bal,
            "lop_balance": lop_bal,
            "month_permissions_used": perm_used,
            "month_permissions_limit": 3
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"விடுப்பு சுருக்கம் பிழை: {str(e)}")

@app.post("/api/hrms/leave/request")
def hrms_create_leave_request(data: dict):
    """விடுப்பு / பெர்மிசன் / லேட் / ஏர்லி எக்சிட் விண்ணப்பம் (PL & Comp-Off Balance சரிபார்ப்புடன்)."""
    try:
        staff_id = int(data.get("staff_id"))
        branch_id = int(data.get("branch_id") or 1)
        req_cat = str(data.get("request_category") or "LEAVE").strip().upper()
        leave_code = str(data.get("leave_type_code") or "PL").strip().upper()
        from_date = str(data.get("from_date") or "").strip()[:10]
        to_date = str(data.get("to_date") or from_date).strip()[:10]
        duration_min = int(data.get("duration_minutes") or 0)
        reason = str(data.get("reason") or "").strip()

        if not from_date or not reason:
            raise HTTPException(status_code=400, detail="தேதி மற்றும் காரணத்தைக் கட்டாயம் உள்ளிடவும்!")

        total_days = 0.0
        perm_units = 0

        if req_cat == "LEAVE":
            d1 = datetime.strptime(from_date, "%Y-%m-%d")
            d2 = datetime.strptime(to_date, "%Y-%m-%d")
            if d2 < d1:
                raise HTTPException(status_code=400, detail="முடிவுத் தேதி தொடக்கத் தேதிக்கு முன் இருக்க முடியாது!")
            is_half = bool(data.get("is_half_day", False))
            total_days = 0.5 if is_half else float((d2 - d1).days + 1)

            # 🔒 Paid Leave (PL) & Comp-Off இருப்பு சரிபார்ப்பு
            if leave_code in ("PL", "COMP_OFF"):
                req_year = d1.year
                if leave_code == "PL":
                    st_res = supabase.table("mg_staff_users").select("joining_date, probation_months").eq("id", staff_id).limit(1).execute().data
                    st = st_res[0] if st_res else {}
                    prob_m = int(st.get("probation_months") if st.get("probation_months") is not None else 3)
                    j_dt = st.get("joining_date")
                    if j_dt and prob_m > 0:
                        try:
                            jd = datetime.strptime(str(j_dt)[:10], "%Y-%m-%d")
                            now_ist = datetime.now(IST)
                            months_worked = (now_ist.year - jd.year) * 12 + (now_ist.month - jd.month)
                            if months_worked < prob_m:
                                raise HTTPException(status_code=400, detail=f"⚠️ முதல் {prob_m} மாத Probation காலத்தில் சம்பள விடுப்பு (PL) எடுக்க முடியாது! LOP விடுப்பாக விண்ணப்பிக்கவும்.")
                        except HTTPException:
                            raise
                        except Exception:
                            pass

                bal_rows = (
                    supabase.table("hr_leave_balances")
                    .select("balance_days")
                    .eq("staff_id", staff_id)
                    .eq("leave_type_code", leave_code)
                    .eq("year", req_year)
                    .limit(1)
                    .execute()
                    .data or []
                )
                cur_bal = float(bal_rows[0].get("balance_days") or 0) if bal_rows else 0.0

                # ஏற்கனவே PENDING-ல் உள்ள அதே வகை விடுப்பு நாட்களையும் கழித்துப் பார்த்தல்
                pend_rows = (
                    supabase.table("hr_leave_requests")
                    .select("total_days")
                    .eq("staff_id", staff_id)
                    .eq("request_category", "LEAVE")
                    .eq("leave_type_code", leave_code)
                    .eq("status", "PENDING")
                    .execute()
                    .data or []
                )
                pend_days = sum(float(p.get("total_days") or 0) for p in pend_rows)
                avail_bal = max(0.0, cur_bal - pend_days)

                if avail_bal < total_days:
                    lbl = "சம்பள விடுப்பு (PL)" if leave_code == "PL" else "Comp-Off"
                    raise HTTPException(
                        status_code=400,
                        detail=f"❌ உங்கள் {lbl} இருப்பு ({avail_bal} நாட்கள்) போதவில்லை! நீங்கள் கேட்டது: {total_days} நாட்கள். LOP விடுப்பாக விண்ணப்பிக்கவும்."
                    )

        elif req_cat == "PERMISSION":
            if duration_min <= 0:
                raise HTTPException(status_code=400, detail="பெர்மிசன் நேரத்தை (நிமிடங்களில்) உள்ளிடவும்.")
            if duration_min <= 60:
                perm_units = 1
            elif duration_min <= 120:
                perm_units = 2
            elif duration_min <= 180:
                perm_units = 3
            else:
                perm_units = 0
                total_days = 0.5
                req_cat = "LEAVE"
                leave_code = "LOP"
        elif req_cat in ("LATE_EXCUSE", "EARLY_EXIT"):
            perm_units = 1

        supabase.table("hr_leave_requests").insert({
            "staff_id": staff_id,
            "branch_id": branch_id,
            "request_category": req_cat,
            "leave_type_code": leave_code,
            "from_date": from_date,
            "to_date": to_date,
            "total_days": total_days,
            "duration_minutes": duration_min,
            "permission_units": perm_units,
            "reason": reason,
            "status": "PENDING"
        }).execute()

        note = f" ({perm_units} பெர்மிசன் யூனிட்)" if perm_units > 0 else (f" ({total_days} நாள்)" if total_days > 0 else "")
        return {"status": "success", "message": f"✅ விண்ணப்பம்{note} HQ ஒப்புதலுக்கு அனுப்பப்பட்டது!"}
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"விண்ணப்பப் பிழை: {str(e)}")
        
@app.get("/api/hrms/leave/requests")
def hrms_list_leave_requests(staff_id: int = 0, status: str = "ALL"):
    """விண்ணப்பங்கள் பட்டியல் (பணியாளர் அல்லது HQ Admin)."""
    try:
        q = supabase.table("hr_leave_requests").select("*")
        if staff_id and staff_id > 0:
            q = q.eq("staff_id", staff_id)
        if status and status != "ALL":
            q = q.eq("status", status)
        rows = q.order("id", desc=True).limit(200).execute().data or []

        staff_rows = supabase.table("mg_staff_users").select("id, full_name, branch_id").execute().data or []
        s_map = {s["id"]: s for s in staff_rows}
        br_rows = supabase.table("mg_branches").select("id, branch_name").execute().data or []
        b_map = {b["id"]: b["branch_name"] for b in br_rows}

        for r in rows:
            st = s_map.get(r["staff_id"], {})
            r["staff_name"] = st.get("full_name", f"Staff #{r['staff_id']}")
            r["branch_name"] = b_map.get(r.get("branch_id") or st.get("branch_id"), "-")

        return {"status": "success", "data": rows}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@app.post("/api/hrms/leave/decide")
def hrms_decide_leave_request(data: dict):
    """HQ / HR Admin ஒப்புதல் (APPROVE) அல்லது நிராகரிப்பு (REJECT)."""
    try:
        req_id = int(data.get("request_id"))
        action = str(data.get("action") or "APPROVE").strip().upper()
        approver_id = int(data.get("approver_id") or 1)
        hq_remarks = str(data.get("hq_remarks") or "").strip()

        res = supabase.table("hr_leave_requests").select("*").eq("id", req_id).limit(1).execute().data
        if not res:
            raise HTTPException(status_code=404, detail="விண்ணப்பம் கிடைக்கவில்லை.")
        req = res[0]

        new_status = "APPROVED" if action == "APPROVE" else "REJECTED"
        supabase.table("hr_leave_requests").update({
            "status": new_status,
            "approved_by": approver_id,
            "approved_at": datetime.now(IST).isoformat(),
            "hq_remarks": hq_remarks
        }).eq("id", req_id).execute()

        # ஒப்புதல் அளிக்கப்பட்ட PL / Comp-Off / LOP என்றால் இருப்பில் இருந்து கழித்தல் (LOP நெகட்டிவ் போகலாம்)
        lcode = str(req.get("leave_type_code") or "").upper()
        if new_status == "APPROVED" and req.get("request_category") == "LEAVE" and lcode in ("PL", "COMP_OFF", "LOP"):
            yr = int(str(req["from_date"])[:4])
            days = float(req.get("total_days") or 0)
            if lcode == "LOP":
                _ensure_lop_yearly_credit(req["staff_id"], yr)
            bal = supabase.table("hr_leave_balances").select("*").eq("staff_id", req["staff_id"]).eq("leave_type_code", lcode).eq("year", yr).limit(1).execute().data
            if bal:
                used = float(bal[0].get("used_days") or 0) + days
                cred = float(bal[0].get("credited_days") or 0)
                new_bal = (cred - used) if lcode == "LOP" else max(0.0, cred - used)
                supabase.table("hr_leave_balances").update({
                    "used_days": used,
                    "balance_days": new_bal,
                    "updated_at": datetime.now(IST).isoformat()
                }).eq("id", bal[0]["id"]).execute()
                 
        msg = "✅ விண்ணப்பம் அங்கீகரிக்கப்பட்டது (APPROVED)!" if new_status == "APPROVED" else "❌ விண்ணப்பம் நிராகரிக்கப்பட்டது (REJECTED)."
        return {"status": "success", "message": msg}
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"ஒப்புதல் பிழை: {str(e)}")

# ==============================================================================
# 💰 HRMS MODULE — PHASE 3 (SALARY ADVANCES & 1-CLICK AUTO MONTHLY PAYROLL)
# ==============================================================================
import calendar

def _is_week_off_date(dt_obj, week_off_type: str, alt_day_name: str) -> bool:
    """பணியாளரின் வார விடுமுறை (ஞாயிறு / சுழற்சி A / சுழற்சி B) நாளா எனச் சரிபார்க்கும்."""
    wd_map = {"MONDAY": 0, "TUESDAY": 1, "WEDNESDAY": 2, "THURSDAY": 3, "FRIDAY": 4, "SATURDAY": 5, "SUNDAY": 6}
    wd = dt_obj.weekday()
    wo_type = str(week_off_type or "EVERY_SUNDAY").upper()

    if wo_type == "EVERY_SUNDAY":
        return wd == 6

    # அந்த மாதத்தின் எத்தனையாவது ஞாயிறு / வாரம் (1..5)
    week_num = ((dt_obj.day - 1) // 7) + 1
    alt_wd = wd_map.get(str(alt_day_name or "TUESDAY").upper(), 1)

    if wo_type == "ALT_SUNDAY_ODD":
        # 1, 3, 5-வது ஞாயிறு வேலை -> அந்த வாரத்தின் மாற்று நாள் விடுமுறை; 2, 4-வது ஞாயிறு விடுமுறை
        if wd == 6:
            return week_num in (2, 4)
        if wd == alt_wd:
            return week_num in (1, 3, 5)
        return False

    if wo_type == "ALT_SUNDAY_EVEN":
        # 2, 4-வது ஞாயிறு வேலை -> அந்த வாரத்தின் மாற்று நாள் விடுமுறை; 1, 3, 5-வது ஞாயிறு விடுமுறை
        if wd == 6:
            return week_num in (1, 3, 5)
        if wd == alt_wd:
            return week_num in (2, 4)
        return False

    return wd == 6

@app.get("/api/hrms/advances")
def hrms_list_advances(deduct_month: str = ""):
    try:
        q = supabase.table("hr_salary_advances").select("*")
        if deduct_month:
            q = q.eq("deduct_month", deduct_month)
        rows = q.order("id", desc=True).limit(200).execute().data or []
        staff_rows = supabase.table("mg_staff_users").select("id, full_name").execute().data or []
        s_map = {s["id"]: s["full_name"] for s in staff_rows}
        for r in rows:
            r["staff_name"] = s_map.get(r["staff_id"], f"Staff #{r['staff_id']}")
        return {"status": "success", "data": rows}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@app.post("/api/hrms/advance/create")
def hrms_create_advance(data: dict):
    try:
        staff_id = int(data.get("staff_id"))
        amount = float(data.get("amount") or 0)
        deduct_month = str(data.get("deduct_month") or "").strip()[:7]
        remarks = str(data.get("remarks") or "").strip()
        created_by = int(data.get("created_by") or 1)

        if amount <= 0 or len(deduct_month) != 7:
            raise HTTPException(status_code=400, detail="சரியான தொகை மற்றும் கழிக்கும் மாதத்தை (YYYY-MM) உள்ளிடவும்.")

        st = supabase.table("mg_staff_users").select("branch_id").eq("id", staff_id).limit(1).execute().data
        branch_id = st[0]["branch_id"] if st else 1

        supabase.table("hr_salary_advances").insert({
            "staff_id": staff_id,
            "branch_id": branch_id,
            "advance_date": datetime.now(IST).strftime("%Y-%m-%d"),
            "amount": amount,
            "deduct_month": deduct_month,
            "remarks": remarks,
            "status": "PENDING_DEDUCTION",
            "created_by": created_by
        }).execute()
        return {"status": "success", "message": f"✅ ₹{amount:,.0f} சம்பள முன்பணம் ({deduct_month}) பதிவு செய்யப்பட்டது!"}
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/api/hrms/payroll/list")
def hrms_list_payroll(pay_month: str):
    try:
        rows = supabase.table("hr_payroll_runs").select("*").eq("pay_month", pay_month).order("staff_id").execute().data or []
        staff_rows = supabase.table("mg_staff_users").select("id, full_name, emp_code, designation, bank_name, bank_account_no, bank_ifsc").execute().data or []
        br_rows = supabase.table("mg_branches").select("id, branch_name").execute().data or []
        s_map = {s["id"]: s for s in staff_rows}
        b_map = {b["id"]: b["branch_name"] for b in br_rows}

        for r in rows:
            st = s_map.get(r["staff_id"], {})
            r["staff_name"] = st.get("full_name", f"Staff #{r['staff_id']}")
            r["emp_code"] = st.get("emp_code") or f"EMP{r['staff_id']}"
            r["designation"] = st.get("designation") or "Staff"
            r["bank_name"] = st.get("bank_name") or "-"
            r["bank_account_no"] = st.get("bank_account_no") or "-"
            r["bank_ifsc"] = st.get("bank_ifsc") or "-"
            r["branch_name"] = b_map.get(r.get("branch_id"), "-")
        return {"status": "success", "data": rows}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@app.post("/api/hrms/payroll/generate")
def hrms_generate_monthly_payroll(data: dict):
    """ஒவ்வொரு பணியாளருக்கும் தனிப்பட்ட வேலைநாள் (Week-Off + Full/Shared Holiday நீங்கலாக) அடிப்படையில் மாதச் சம்பளக் கணக்கீடு."""
    try:
        pay_month = str(data.get("pay_month") or "").strip()[:7]  # எ.கா: '2027-01'
        admin_id = int(data.get("admin_id") or 1)
        if len(pay_month) != 7 or "-" not in pay_month:
            raise HTTPException(status_code=400, detail="சரியான மாதத்தைத் (YYYY-MM) தேர்வு செய்யவும்.")

        # ஏற்கனவே Lock செய்யப்பட்டிருந்தால் மாற்ற அனுமதிக்காது
        locked_chk = supabase.table("hr_payroll_runs").select("id").eq("pay_month", pay_month).eq("is_locked", True).limit(1).execute().data
        if locked_chk:
            raise HTTPException(status_code=400, detail=f"🔒 {pay_month} மாதச் சம்பளம் ஏற்கனவே பூட்டப்பட்டுவிட்டது (LOCKED)!")

        yr, mo = [int(x) for x in pay_month.split("-")]
        days_in_month = calendar.monthrange(yr, mo)[1]
        start_str = f"{pay_month}-01"
        end_str = f"{pay_month}-{days_in_month:02d}"

        staff_list = supabase.table("mg_staff_users").select("*").eq("is_active", True).execute().data or []
        att_rows = supabase.table("hr_attendance").select("*").gte("att_date", start_str).lte("att_date", end_str).execute().data or []
        hol_rows = supabase.table("hr_holidays").select("*").gte("holiday_date", start_str).lte("holiday_date", end_str).execute().data or []
        req_rows = supabase.table("hr_leave_requests").select("*").eq("status", "APPROVED").gte("from_date", start_str).lte("from_date", end_str).execute().data or []
        adv_rows = supabase.table("hr_salary_advances").select("*").eq("deduct_month", pay_month).execute().data or []

        # இன்சென்டிவ் லெட்ஜரில் இருந்து அந்த மாத இன்சென்டிவ் தொகை எடுத்தல்
        inc_map = {}
        try:
            inc_rows = supabase.table("mg_staff_incentive_ledger").select("staff_id, incentive_amount").gte("txn_date", start_str).lte("txn_date", end_str).execute().data or []
            for ir in inc_rows:
                sid = int(ir["staff_id"])
                inc_map[sid] = inc_map.get(sid, 0.0) + float(ir.get("incentive_amount") or 0)
        except Exception:
            pass

        hol_map = {h["holiday_date"]: h["holiday_type"] for h in hol_rows}
        generated_count = 0

        for st in staff_list:
            sid = int(st["id"])
            gross = float(st.get("gross_salary") or 0)
            s_att = {a["att_date"]: a for a in att_rows if int(a["staff_id"]) == sid}
            s_reqs = [r for r in req_rows if int(r["staff_id"]) == sid]

            # அங்கீகரிக்கப்பட்ட சம்பள விடுப்பு (PL / COMP_OFF) & பெர்மிசன் யூனிட்கள்
            paid_leave_dates = {}
            approved_perm_units = 0
            approved_late_dates = set()
            approved_early_dates = set()

            for r in s_reqs:
                rcat = r.get("request_category")
                if rcat == "LEAVE" and r.get("leave_type_code") in ("PL", "COMP_OFF"):
                    d_cur = datetime.strptime(r["from_date"][:10], "%Y-%m-%d")
                    d_end = datetime.strptime(r["to_date"][:10], "%Y-%m-%d")
                    day_wt = 0.5 if r.get("is_half_day") else 1.0
                    while d_cur <= d_end:
                        paid_leave_dates[d_cur.strftime("%Y-%m-%d")] = day_wt
                        d_cur = d_cur + timedelta(days=1)
                elif rcat == "PERMISSION":
                    approved_perm_units += int(r.get("permission_units") or 1)
                elif rcat == "LATE_EXCUSE":
                    approved_perm_units += 1
                    approved_late_dates.add(r["from_date"][:10])
                elif rcat == "EARLY_EXIT":
                    approved_perm_units += 1
                    approved_early_dates.add(r["from_date"][:10])

            working_days = 0.0
            present_days = 0.0
            week_off_days = 0.0
            holiday_days = 0.0
            paid_leave_cnt = 0.0
            unapproved_violations = 0

            for day_i in range(1, days_in_month + 1):
                dt_obj = datetime(yr, mo, day_i)
                d_str = dt_obj.strftime("%Y-%m-%d")
                att = s_att.get(d_str)
                is_hol = d_str in hol_map  # FULL_HOLIDAY & SHARED_HOLIDAY இரண்டும் கழியும்
                is_wo = _is_week_off_date(dt_obj, st.get("week_off_type"), st.get("alt_week_off_day"))

                if is_hol:
                    holiday_days += 1.0
                    continue
                if is_wo:
                    week_off_days += 1.0
                    continue

                # இது அந்தப் பணியாளரின் தனிப்பட்ட வேலைநாள்
                working_days += 1.0

                if att and att.get("check_in_time"):
                    present_days += 1.0
                    # அனுமதி பெறாத & Admin விலக்கு அளிக்காத Late / Early Exit -> LOP கணக்கில் சேரும்
                    if att.get("is_late") and not att.get("late_exempted") and d_str not in approved_late_dates:
                        unapproved_violations += 1
                    if att.get("is_early_exit") and not att.get("early_exempted") and d_str not in approved_early_dates:
                        unapproved_violations += 1
                elif d_str in paid_leave_dates:
                    paid_leave_cnt += paid_leave_dates[d_str]

            # 3 பெர்மிசன் விதி: 3 வரை இலவசம் | 4-வது = 1 முழு நாள் LOP | 5-வது முதல் ஒவ்வொன்றிற்கும் 0.25 நாள் LOP
            perm_lop_days = 0.0
            if approved_perm_units >= 4:
                perm_lop_days = 1.0 + ((approved_perm_units - 4) * 0.25)

            # அனுமதி பெறாத Late / Early Exit ஒவ்வொன்றிற்கும் 0.25 நாள் LOP
            unapproved_lop_days = unapproved_violations * 0.25

            # ஒரு நாள் சம்பளம் = மொத்த சம்பளம் / தனிப்பட்ட மொத்த வேலைநாள்
            per_day_sal = (gross / working_days) if working_days > 0 else 0.0

            # சம்பள நாட்கள் = (வந்த நாட்கள் + சம்பள விடுமுறை) - பெர்மிசன்/லேட் LOP
            payable_days = max(0.0, min(working_days, (present_days + paid_leave_cnt) - perm_lop_days - unapproved_lop_days))
            earned_salary = round(payable_days * per_day_sal, 2)

            total_lop = round(max(0.0, working_days - payable_days), 2)
            lop_deduction = round(max(0.0, gross - earned_salary), 2)

            incentive_amt = round(max(0.0, inc_map.get(sid, 0.0)), 2)
            adv_ded = round(sum(float(a.get("amount") or 0) for a in adv_rows if int(a["staff_id"]) == sid), 2)
            net_sal = round(max(0.0, earned_salary + incentive_amt - adv_ded), 2)

            rec = {
                "pay_month": pay_month,
                "staff_id": sid,
                "branch_id": st.get("branch_id"),
                "total_days": days_in_month,
                "present_days": present_days,
                "paid_leave_days": paid_leave_cnt,
                "week_off_days": week_off_days,
                "holiday_days": holiday_days,
                "permission_units_used": approved_perm_units,
                "lop_days": total_lop,
                "gross_salary": gross,
                "lop_deduction": lop_deduction,
                "incentive_amount": incentive_amt,
                "advance_deduction": adv_ded,
                "other_deduction": 0.0,
                "net_salary": net_sal,
                "is_locked": False,
                "generated_by": admin_id
            }

            ex = supabase.table("hr_payroll_runs").select("id").eq("pay_month", pay_month).eq("staff_id", sid).limit(1).execute().data
            if ex:
                supabase.table("hr_payroll_runs").update(rec).eq("id", ex[0]["id"]).execute()
            else:
                supabase.table("hr_payroll_runs").insert(rec).execute()
            generated_count += 1

        return {"status": "success", "message": f"✅ {pay_month} மாதச் சம்பளப் பட்டியல் ({generated_count} பணியாளர்கள் — தனிப்பட்ட வேலைநாள் முறை) வெற்றிகரமாகத் தயாரானது!"}
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"சம்பளக் கணக்கீட்டுப் பிழை: {str(e)}")

@app.post("/api/hrms/payroll/lock")
def hrms_lock_payroll(data: dict):
    try:
        pay_month = str(data.get("pay_month") or "").strip()[:7]
        supabase.table("hr_payroll_runs").update({"is_locked": True}).eq("pay_month", pay_month).execute()
        supabase.table("hr_salary_advances").update({"status": "DEDUCTED"}).eq("deduct_month", pay_month).execute()
        return {"status": "success", "message": f"🔒 {pay_month} மாதச் சம்பளம் நிரந்தரமாகப் பூட்டப்பட்டது (LOCKED)!"}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

# ==============================================================================
# 🔐 HRMS MODULE — PHASE 4 (3-TIER ACCESS, MY PAYSLIPS & ADMIN APP PERMISSIONS)
# ==============================================================================

def _is_super_admin_staff(staff_id: int) -> bool:
    """அட்மின் / MD தானா என்பதைச் சரிபார்க்கும்."""
    try:
        res = supabase.table("mg_staff_users").select("role_key, can_manage_users").eq("id", staff_id).limit(1).execute().data
        if not res:
            return False
        role = str(res[0].get("role_key") or "").upper()
        return role in ("HQ_ADMIN", "ADMIN", "SUPER_ADMIN", "MD", "CEO") or bool(res[0].get("can_manage_users"))
    except Exception:
        return False

@app.get("/api/hrms/my-payslips/{staff_id}")
def hrms_get_my_payslips(staff_id: int):
    """பணியாளர் தனது சொந்த மாத Payslip-களை மட்டும் பார்க்கும் வசதி."""
    try:
        rows = (
            supabase.table("hr_payroll_runs")
            .select("*")
            .eq("staff_id", staff_id)
            .order("pay_month", desc=True)
            .limit(24)
            .execute()
            .data or []
        )
        st_res = supabase.table("mg_staff_users").select("id, full_name, emp_code, designation, bank_name, bank_account_no, branch_id").eq("id", staff_id).limit(1).execute().data
        st = st_res[0] if st_res else {}
        br_name = "-"
        if st.get("branch_id"):
            br = supabase.table("mg_branches").select("branch_name").eq("id", st["branch_id"]).limit(1).execute().data
            if br:
                br_name = br[0].get("branch_name") or "-"

        for r in rows:
            r["staff_name"] = st.get("full_name") or f"Staff #{staff_id}"
            r["emp_code"] = st.get("emp_code") or f"EMP{staff_id}"
            r["designation"] = st.get("designation") or "Staff"
            r["bank_name"] = st.get("bank_name") or "-"
            r["bank_account_no"] = st.get("bank_account_no") or "-"
            r["branch_name"] = br_name

        return {"status": "success", "data": rows}
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Payslip எடுக்கும் பிழை: {str(e)}")

@app.put("/api/hrms/staff/{staff_id}/app-permissions")
def hrms_update_staff_app_permissions(staff_id: int, data: dict):
    """சாப்ட்வேர் அணுகல் அனுமதிகள் (App Permissions) — Admin (MD) மட்டுமே மாற்ற முடியும்."""
    try:
        admin_id = int(data.get("admin_id") or 0)
        if not _is_super_admin_staff(admin_id):
            raise HTTPException(status_code=403, detail="⛔ அட்மின் (Admin / MD) மட்டுமே சாப்ட்வேர் அனுமதிகளை மாற்ற முடியும்!")

        allowed_keys = [
            "can_access_counter", "can_approve_kyc", "can_approve_updates",
            "can_manage_users", "can_approve_expenses", "can_manage_treasury",
            "can_manage_bank_transfers", "can_approve_otp_exempt", "can_approve_rebate",
            "can_manage_gp_stock", "can_approve_gss_benefit", "can_access_hq_packets",
            "can_approve_hq_packets", "can_audit_documents", "can_access_mis",
            "can_access_hrms_admin", "is_active"
        ]
        upd = {k: bool(data[k]) for k in allowed_keys if k in data}
        if not upd:
            raise HTTPException(status_code=400, detail="மாற்ற வேண்டிய அனுமதிகள் எதுவும் இல்லை.")

        supabase.table("mg_staff_users").update(upd).eq("id", staff_id).execute()
        return {"status": "success", "message": "✅ பணியாளரின் சாப்ட்வேர் அணுகல் அனுமதிகள் வெற்றிகரமாகப் புதுப்பிக்கப்பட்டன!"}
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"அனுமதி சேமிப்புப் பிழை: {str(e)}")

# ==============================================================================
# 👥 HRMS MODULE — PHASE 5 (NEW STAFF CREATE & FULL 50+ APP PERMISSIONS)
# ==============================================================================

FULL_APP_PERMISSION_KEYS = [
    "is_active", "is_branch_manager", "can_access_hrms_admin",
    "can_access_counter", "can_approve_kyc", "can_approve_updates",
    "can_manage_users", "can_approve_expenses", "can_manage_treasury",
    "can_manage_bank_transfers", "can_approve_otp_exempt", "can_approve_packet_otp_exempt",
    "can_approve_rebate", "can_manage_gp_stock", "can_approve_gss_benefit",
    "can_access_hq_packets", "can_approve_hq_packets",
    "can_audit_documents", "can_view_internal_audit_tab", "can_audit_doc_hub",
    "can_audit_branch_form", "can_audit_hq_monitor",
    "can_ams_hq_approve", "can_ams_branch_view_req", "can_ams_create_asset", "can_ams_print",
    "can_rms_set_auction_date", "can_rms_purity_risk", "can_rms_call_confirm",
    "can_rms_rpad_entry", "can_rms_hold_request", "can_rms_hold_approve",
    "can_rms_auction_mark", "can_rms_release_request", "can_rms_release_approve",
    "can_rms_print_notice", "can_rms_admin", "can_rms_quality", "can_rms_notice", "can_rms_branch",
    "can_view_loan_reminders", "can_view_360_search", "can_view_bank_passbook",
    "can_access_mis", "can_access_mis_incentive", "can_access_website_cms",
    "can_view_bullion_dashboard", "can_bullion_melt", "can_bullion_refine",
    "can_bullion_vendor", "can_bullion_stock",
    "can_crm_upload", "can_crm_telecaller", "can_crm_branch",
    "can_access_director_branch", "can_access_director_hq"
]

@app.post("/api/hrms/staff/create")
def hrms_create_new_staff(data: dict):
    """HRMS-லேயே புதிய பணியாளர் கணக்கு உருவாக்கம் (Admin / HR Staff)."""
    try:
        username = str(data.get("username") or "").strip()
        password = str(data.get("password") or "").strip() or "gold123"
        full_name = str(data.get("full_name") or "").strip()
        mobile = str(data.get("mobile") or "").strip()
        role_key = str(data.get("role_key") or "BRANCH_STAFF").strip().upper()
        branch_id = int(data.get("branch_id") or 1)

        if not username or not full_name or not mobile:
            raise HTTPException(status_code=400, detail="Username, பெயர் மற்றும் மொபைல் எண் கட்டாயம்!")

        ex = supabase.table("mg_staff_users").select("id").eq("username", username).limit(1).execute().data
        if ex:
            raise HTTPException(status_code=400, detail=f"⚠️ '{username}' என்ற Username ஏற்கனவே உள்ளது!")

        basic = float(data.get("basic_salary") or 0)
        hra = float(data.get("hra_allowance") or 0)
        other = float(data.get("other_allowance") or 0)

        new_rec = {
            "username": username,
            "password": password,
            "full_name": full_name,
            "mobile": mobile,
            "role_key": role_key,
            "branch_id": branch_id,
            "emp_code": str(data.get("emp_code") or "").strip() or None,
            "designation": str(data.get("designation") or role_key).strip(),
            "joining_date": data.get("joining_date") or datetime.now(IST).strftime("%Y-%m-%d"),
            "shift_start_time": str(data.get("shift_start_time") or "09:30").strip(),
            "shift_end_time": str(data.get("shift_end_time") or "18:30").strip(),
            "grace_minutes": 5,
            "week_off_type": str(data.get("week_off_type") or "EVERY_SUNDAY").strip(),
            "alt_week_off_day": str(data.get("alt_week_off_day") or "TUESDAY").strip(),
            "probation_months": 3,
            "basic_salary": basic,
            "hra_allowance": hra,
            "other_allowance": other,
            "gross_salary": basic + hra + other,
            "is_active": True,
            "is_branch_manager": bool(data.get("is_branch_manager", False)),
            "can_access_counter": True
        }

        supabase.table("mg_staff_users").insert(new_rec).execute()
        return {"status": "success", "message": f"✅ புதிய பணியாளர் '{full_name}' ({username}) வெற்றிகரமாக உருவாக்கப்பட்டார்!"}
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"புதிய பணியாளர் உருவாக்கப் பிழை: {str(e)}")

@app.put("/api/hrms/staff/{staff_id}/full-permissions")
def hrms_update_staff_full_permissions(staff_id: int, data: dict):
    """அனைத்து 50+ சாப்ட்வேர் அணுகல் உரிமைகளையும் சேமித்தல் (Admin Only)."""
    try:
        admin_id = int(data.get("admin_id") or 0)
        if not _is_super_admin_staff(admin_id):
            raise HTTPException(status_code=403, detail="⛔ அட்மின் (Admin / MD) மட்டுமே சாப்ட்வேர் அனுமதிகளை மாற்ற முடியும்!")

        upd = {k: bool(data[k]) for k in FULL_APP_PERMISSION_KEYS if k in data}

        # Password மாற்றம் அல்லது கிளை/பதவி மாற்றம் இருந்தால் சேர்த்தல்
        if data.get("role_key"):
            upd["role_key"] = str(data["role_key"]).strip().upper()
        if data.get("branch_id"):
            upd["branch_id"] = int(data["branch_id"])
        if data.get("new_password") and str(data["new_password"]).strip():
            upd["password"] = str(data["new_password"]).strip()

        # RMS பழைய 4 குறியீடுகளைத் தானாகவே ஒத்திசைத்தல்
        upd["can_rms_admin"] = bool(upd.get("can_rms_set_auction_date") or upd.get("can_rms_hold_approve") or upd.get("can_rms_release_approve"))
        upd["can_rms_quality"] = bool(upd.get("can_rms_purity_risk"))
        upd["can_rms_notice"] = bool(upd.get("can_rms_call_confirm") or upd.get("can_rms_rpad_entry") or upd.get("can_rms_hold_request") or upd.get("can_rms_auction_mark") or upd.get("can_rms_print_notice"))
        upd["can_rms_branch"] = bool(upd.get("can_rms_release_request"))

        # Audit பிரதான குறியீடு ஒத்திசைவு
        if upd.get("can_view_internal_audit_tab") or upd.get("can_audit_doc_hub") or upd.get("can_audit_branch_form") or upd.get("can_audit_hq_monitor"):
            upd["can_audit_documents"] = True

        supabase.table("mg_staff_users").update(upd).eq("id", staff_id).execute()
        return {"status": "success", "message": "✅ அனைத்து 50+ சாப்ட்வேர் அணுகல் உரிமைகளும் வெற்றிகரமாகச் சேமிக்கப்பட்டன!"}
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"அனுமதி சேமிப்புப் பிழை: {str(e)}")

# ==============================================================================
# 🗓️ HRMS MODULE — PHASE 6 (MONTHLY ATTENDANCE & LEAVE CALENDAR API)
# ==============================================================================
from datetime import timedelta

@app.get("/api/hrms/monthly-calendar")
def hrms_get_monthly_calendar(staff_id: int, month: str):
    """குறிப்பிட்ட பணியாளரின் மாத வருகை, பெர்மிசன், Late/Early அனுமதி, விடுமுறை & சுருக்கப் பட்டை."""
    try:
        pay_month = str(month or "").strip()[:7]
        if len(pay_month) != 7 or "-" not in pay_month:
            raise HTTPException(status_code=400, detail="சரியான மாதத்தைத் (YYYY-MM) தேர்வு செய்யவும்.")

        yr, mo = [int(x) for x in pay_month.split("-")]
        days_in_month = calendar.monthrange(yr, mo)[1]
        start_str = f"{pay_month}-01"
        end_str = f"{pay_month}-{days_in_month:02d}"
        today_str = datetime.now(IST).strftime("%Y-%m-%d")

        st_res = supabase.table("mg_staff_users").select("id, full_name, emp_code, week_off_type, alt_week_off_day").eq("id", staff_id).limit(1).execute().data
        if not st_res:
            raise HTTPException(status_code=404, detail="பணியாளர் விபரம் கிடைக்கவில்லை.")
        st = st_res[0]

        att_rows = supabase.table("hr_attendance").select("*").eq("staff_id", staff_id).gte("att_date", start_str).lte("att_date", end_str).execute().data or []
        hol_rows = supabase.table("hr_holidays").select("*").gte("holiday_date", start_str).lte("holiday_date", end_str).execute().data or []
        req_rows = supabase.table("hr_leave_requests").select("*").eq("staff_id", staff_id).lte("from_date", end_str).gte("to_date", start_str).execute().data or []

        att_map = {a["att_date"]: a for a in att_rows}
        hol_map = {h["holiday_date"]: h for h in hol_rows}

        # தேதி வாரியாக விண்ணப்பங்களைப் பிரித்தல்
        req_by_date = {}
        approved_perm_units = 0
        for r in req_rows:
            r_status = str(r.get("status") or "PENDING").upper()
            rcat = str(r.get("request_category") or "LEAVE").upper()
            if r_status == "APPROVED" and str(r.get("from_date") or "")[:7] == pay_month:
                if rcat == "PERMISSION":
                    approved_perm_units += int(r.get("permission_units") or 1)
                elif rcat in ("LATE_EXCUSE", "EARLY_EXIT"):
                    approved_perm_units += 1

            try:
                d_cur = datetime.strptime(str(r["from_date"])[:10], "%Y-%m-%d")
                d_end = datetime.strptime(str(r.get("to_date") or r["from_date"])[:10], "%Y-%m-%d")
                while d_cur <= d_end:
                    ds = d_cur.strftime("%Y-%m-%d")
                    if start_str <= ds <= end_str:
                        req_by_date.setdefault(ds, []).append(r)
                    d_cur = d_cur + timedelta(days=1)
            except Exception:
                pass

        days_list = []
        present_cnt = 0
        week_off_cnt = 0
        holiday_cnt = 0
        paid_leave_cnt = 0
        absent_cnt = 0
        unapproved_late_early = 0

        for day_i in range(1, days_in_month + 1):
            dt_obj = datetime(yr, mo, day_i)
            d_str = dt_obj.strftime("%Y-%m-%d")
            is_future = d_str > today_str

            att = att_map.get(d_str)
            hol = hol_map.get(d_str)
            d_reqs = req_by_date.get(d_str, [])
            is_wo = _is_week_off_date(dt_obj, st.get("week_off_type"), st.get("alt_week_off_day"))

            # அந்த நாளின் ஒப்புதல் / நிலுவை விண்ணப்பங்கள்
            late_req = next((x for x in d_reqs if x.get("request_category") == "LATE_EXCUSE"), None)
            early_req = next((x for x in d_reqs if x.get("request_category") == "EARLY_EXIT"), None)
            perm_reqs = [x for x in d_reqs if x.get("request_category") == "PERMISSION"]
            leave_req = next((x for x in d_reqs if x.get("request_category") == "LEAVE" and x.get("status") != "REJECTED"), None)

            day_type = "FUTURE"
            badges = []

            if att and att.get("check_in_time"):
                present_cnt += 1
                if hol and hol.get("holiday_type") == "SHARED_HOLIDAY":
                    day_type = "SHARED_WORK"
                    badges.append({"text": "🤝 Shared Work (+1 Comp-Off)", "tone": "amber"})
                else:
                    day_type = "PRESENT"

                if att.get("is_late"):
                    lm = int(att.get("late_minutes") or 0)
                    if att.get("late_exempted") is True:
                        ex_rsn = str(att.get("exemption_reason") or "").strip()
                        lbl = f"✅ Late {lm}m (Admin விலக்கு{': ' + ex_rsn if ex_rsn else ''})"
                        badges.append({"text": lbl, "tone": "emerald"})
                    elif late_req and late_req.get("status") == "APPROVED":
                        badges.append({"text": f"✅ Late {lm}m (HQ Approved)", "tone": "teal"})
                    elif late_req and late_req.get("status") == "PENDING":
                        badges.append({"text": f"⏳ Late {lm}m (Pending)", "tone": "amber"})
                    else:
                        unapproved_late_early += 1
                        badges.append({"text": f"⚠️ Late {lm}m (அனுமதி இல்லை)", "tone": "rose"})

                if att.get("is_early_exit"):
                    em = int(att.get("early_exit_minutes") or 0)
                    if att.get("early_exempted") is True:
                        ex_rsn = str(att.get("exemption_reason") or "").strip()
                        lbl = f"✅ Early {em}m (Admin விலக்கு{': ' + ex_rsn if ex_rsn else ''})"
                        badges.append({"text": lbl, "tone": "emerald"})
                    elif early_req and early_req.get("status") == "APPROVED":
                        badges.append({"text": f"✅ Early {em}m (HQ Approved)", "tone": "teal"})
                    elif early_req and early_req.get("status") == "PENDING":
                        badges.append({"text": f"⏳ Early {em}m (Pending)", "tone": "amber"})
                    else:
                        unapproved_late_early += 1
                        badges.append({"text": f"⚠️ Early {em}m (அனுமதி இல்லை)", "tone": "rose"})

            elif hol:
                holiday_cnt += 1
                day_type = "HOLIDAY"
                h_lbl = "🔒 முழு விடுமுறை" if hol.get("holiday_type") == "FULL_HOLIDAY" else "🤝 பகிர்வு விடுமுறை"
                badges.append({"text": f"{h_lbl}: {hol.get('holiday_name')}", "tone": "purple"})
            elif is_wo:
                week_off_cnt += 1
                day_type = "WEEK_OFF"
                badges.append({"text": "🔵 வார விடுமுறை (Week Off)", "tone": "blue"})
            elif leave_req:
                lcode = str(leave_req.get("leave_type_code") or "PL").upper()
                lst = str(leave_req.get("status") or "PENDING").upper()
                if lcode == "COMP_OFF":
                    day_type = "LEAVE_COMP"
                    if lst == "APPROVED":
                        paid_leave_cnt += 1
                    badges.append({"text": f"🤝 Comp-Off ({lst})", "tone": "emerald" if lst == "APPROVED" else "amber"})
                elif lcode == "PL":
                    day_type = "LEAVE_PL"
                    if lst == "APPROVED":
                        paid_leave_cnt += 1
                    badges.append({"text": f"🗓️ சம்பள விடுப்பு PL ({lst})", "tone": "emerald" if lst == "APPROVED" else "amber"})
                else:
                    day_type = "LEAVE_LOP"
                    badges.append({"text": f"🔴 LOP விடுப்பு ({lst})", "tone": "rose"})
            elif not is_future:
                absent_cnt += 1
                day_type = "ABSENT"
                badges.append({"text": "🔴 வரவில்லை (Absent / LOP)", "tone": "rose"})

            # பெர்மிசன் விபரம் (வருகை இருந்தாலும் இல்லாவிட்டாலும் காட்டும்)
            for pr in perm_reqs:
                pst = str(pr.get("status") or "PENDING").upper()
                pu = int(pr.get("permission_units") or 1)
                pm = int(pr.get("duration_minutes") or 0)
                if pst == "APPROVED":
                    badges.append({"text": f"⏱️ Perm {pu}u / {pm}m (✅ HQ)", "tone": "amber"})
                elif pst == "PENDING":
                    badges.append({"text": f"⏱️ Perm {pu}u (⏳ Pending)", "tone": "amber"})
                else:
                    badges.append({"text": f"⏱️ Perm {pu}u (❌ Rejected)", "tone": "rose"})

            days_list.append({
                "day": day_i,
                "date": d_str,
                "day_type": day_type,
                "check_in_time": att.get("check_in_time") if att else None,
                "check_out_time": att.get("check_out_time") if att else None,
                "badges": badges
            })

        # ஞாயிறு = 0, திங்கள் = 1 ... சனி = 6
        first_weekday_sun0 = (datetime(yr, mo, 1).weekday() + 1) % 7

        return {
            "status": "success",
            "month": pay_month,
            "staff_name": st.get("full_name"),
            "first_weekday": first_weekday_sun0,
            "days_in_month": days_in_month,
            "summary": {
                "present_days": present_cnt,
                "week_off_days": week_off_cnt,
                "holiday_days": holiday_cnt,
                "paid_leave_days": paid_leave_cnt,
                "absent_days": absent_cnt,
                "approved_perm_units": approved_perm_units,
                "unapproved_late_early": unapproved_late_early
            },
            "days": days_list
        }
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"மாதக் கலண்டர் பிழை: {str(e)}")

# ==============================================================================
# 🗓️ HRMS MODULE — LEAVE BALANCE MANAGEMENT (CREDIT / SET PL & COMP-OFF)
# ==============================================================================

@app.get("/api/hrms/leave/balances")
def hrms_get_all_leave_balances(year: int = 0):
    """அனைத்துப் பணியாளர்களின் PL & Comp-Off விடுப்பு இருப்புப் பட்டியல்."""
    try:
        yr = year if year > 2000 else datetime.now(IST).year
        rows = supabase.table("hr_leave_balances").select("*").eq("year", yr).execute().data or []
        return {"status": "success", "year": yr, "data": rows}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@app.post("/api/hrms/leave/balance/save")
def hrms_save_staff_leave_balance(data: dict):
    """பணியாளருக்கு PL, Comp-Off & LOP இருப்பு சேர்த்தல் / புதுப்பித்தல்."""
    try:
        staff_id = int(data.get("staff_id"))
        yr = int(data.get("year") or datetime.now(IST).year)
        pl_credited = float(data.get("pl_credited") or 0)
        comp_credited = float(data.get("comp_credited") or 0)
        lop_credited = float(data.get("lop_credited") if data.get("lop_credited") is not None else 12)

        for code, cred_val in [("PL", pl_credited), ("COMP_OFF", comp_credited), ("LOP", lop_credited)]:
            ex = (
                supabase.table("hr_leave_balances")
                .select("*")
                .eq("staff_id", staff_id)
                .eq("leave_type_code", code)
                .eq("year", yr)
                .limit(1)
                .execute()
                .data or []
            )
            if ex:
                used = float(ex[0].get("used_days") or 0)
                bal = (cred_val - used) if code == "LOP" else max(0.0, cred_val - used)
                supabase.table("hr_leave_balances").update({
                    "credited_days": cred_val,
                    "balance_days": bal,
                    "updated_at": datetime.now(IST).isoformat()
                }).eq("id", ex[0]["id"]).execute()
            else:
                bal = cred_val if code == "LOP" else max(0.0, cred_val)
                supabase.table("hr_leave_balances").insert({
                    "staff_id": staff_id,
                    "leave_type_code": code,
                    "year": yr,
                    "credited_days": cred_val,
                    "used_days": 0.0,
                    "balance_days": bal,
                    "updated_at": datetime.now(IST).isoformat()
                }).execute()

        return {"status": "success", "message": f"✅ {yr} ஆண்டிற்கான விடுப்பு இருப்பு (PL: {pl_credited}, Comp-Off: {comp_credited}, LOP: {lop_credited}) சேமிக்கப்பட்டது!"}
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"விடுப்பு இருப்பு சேமிப்புப் பிழை: {str(e)}")

# ==============================================================================
# 🔐 TELEGRAM LOGIN OTP MODULE (SEND, VERIFY & ADMIN BYPASS SETTINGS)
# ==============================================================================
import os
import json
import random
import urllib.request

def _send_telegram_text(chat_id: str, text_msg: str):
    """Telegram Bot வழியாக OTP செய்தி அனுப்பும்."""
    bot_token = str(os.getenv("TELEGRAM_BOT_TOKEN") or "").strip()
    if not bot_token:
        raise HTTPException(status_code=500, detail="⚠️ Render-ல் TELEGRAM_BOT_TOKEN அமைக்கப்படவில்லை!")
    url = f"https://api.telegram.org/bot{bot_token}/sendMessage"
    payload = json.dumps({
        "chat_id": str(chat_id).strip(),
        "text": text_msg,
        "parse_mode": "HTML"
    }).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=payload,
        headers={"Content-Type": "application/json"},
        method="POST"
    )
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            if resp.status != 200:
                raise HTTPException(status_code=500, detail="Telegram OTP அனுப்புவதில் சிக்கல் ஏற்பட்டது.")
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"❌ Telegram செய்தி செல்லவில்லை! பணியாளர் Bot-ல் Start அழுத்தியுள்ளாரா மற்றும் Chat ID சரியா என்று பார்க்கவும். ({str(e)})")

@app.post("/api/auth/telegram-otp/send")
def auth_send_telegram_otp(data: dict):
    """லாகின் செய்யும்போது Password சரிபார்த்து Telegram OTP அனுப்பும் (Admin Bypass உட்பட)."""
    try:
        username = str(data.get("username") or "").strip()
        password = str(data.get("password") or "").strip()
        if not username or not password:
            raise HTTPException(status_code=400, detail="Username மற்றும் Password உள்ளிடவும்!")

        res = (
            supabase.table("mg_staff_users")
            .select("id, full_name, username, password, is_active, telegram_chat_id, bypass_login_otp")
            .eq("username", username)
            .limit(1)
            .execute()
            .data or []
        )
        if not res or str(res[0].get("password") or "") != password:
            raise HTTPException(status_code=401, detail="❌ தவறான Username அல்லது Password!")

        st = res[0]
        if st.get("is_active") is False:
            raise HTTPException(status_code=403, detail="⛔ உங்கள் கணக்கு முடக்கப்பட்டுள்ளது (Inactive). அட்மினைத் தொடர்பு கொள்ளவும்.")

        # Admin OTP விலக்கு (Bypass) அனுமதி அளித்திருந்தால் OTP தேவையில்லை
        if st.get("bypass_login_otp") is True:
            return {"status": "bypass", "staff_id": st["id"], "message": "✅ OTP விலக்கு அனுமதி உள்ளது."}

        chat_id = str(st.get("telegram_chat_id") or "").strip()
        if not chat_id:
            raise HTTPException(
                status_code=400,
                detail="⚠️ உங்கள் Telegram Chat ID இன்னும் இணைக்கப்படவில்லை! அட்மின் (MD)-ஐத் தொடர்பு கொள்ளவும்."
            )

        otp_code = f"{random.randint(100000, 999999)}"
        expires_at = (datetime.now(IST) + timedelta(minutes=5)).isoformat()

        supabase.table("mg_login_otps").insert({
            "staff_id": st["id"],
            "otp_code": otp_code,
            "expires_at": expires_at,
            "is_used": False
        }).execute()

        now_str = datetime.now(IST).strftime("%d-%m-%Y %I:%M %p")
        msg = (
            f"🔐 <b>MUTHUSISE GOLD — LOGIN OTP</b>\n\n"
            f"பணியாளர்: <b>{st.get('full_name') or username}</b>\n"
            f"உங்கள் OTP: <code>{otp_code}</code>\n\n"
            f"⏱️ இது 5 நிமிடங்களுக்கு மட்டுமே செல்லுபடியாகும்.\n"
            f"📅 நேரம்: {now_str}"
        )
        _send_telegram_text(chat_id, msg)

        return {
            "status": "otp_sent",
            "staff_id": st["id"],
            "message": "✅ உங்கள் Telegram-க்கு 6 இலக்க OTP அனுப்பப்பட்டுள்ளது!"
        }
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"OTP அனுப்பும் பிழை: {str(e)}")

def _notify_admins_wrong_otp(staff_id: int, entered_otp: str, reason_lbl: str = "தவறான OTP"):
    """தவறான OTP முயற்சி நடந்தால் உடனடியாக அட்மின் (MD) Telegram-க்கு எச்சரிக்கை அனுப்பும்."""
    try:
        st_rows = supabase.table("mg_staff_users").select("id, full_name, username, branch_id").eq("id", staff_id).limit(1).execute().data or []
        st = st_rows[0] if st_rows else {}
        st_name = st.get("full_name") or st.get("username") or f"Staff #{staff_id}"
        st_user = st.get("username") or "-"

        br_name = "-"
        if st.get("branch_id"):
            br_rows = supabase.table("mg_branches").select("branch_name").eq("id", st["branch_id"]).limit(1).execute().data or []
            if br_rows:
                br_name = br_rows[0].get("branch_name") or "-"

        # Telegram Chat ID உள்ள அட்மின்களை எடுத்தல்
        all_staff = supabase.table("mg_staff_users").select("id, role_key, can_manage_users, telegram_chat_id").execute().data or []
        admin_chats = set()
        for a in all_staff:
            role = str(a.get("role_key") or "").upper()
            cid = str(a.get("telegram_chat_id") or "").strip()
            if cid and (a.get("can_manage_users") is True or role in ("HQ_ADMIN", "ADMIN", "SUPER_ADMIN", "MD", "CEO")):
                admin_chats.add(cid)

        if not admin_chats:
            return

        now_str = datetime.now(IST).strftime("%d-%m-%Y %I:%M:%S %p")
        alert_msg = (
            f"🚨 <b>பாதுகாப்பு எச்சரிக்கை — {reason_lbl}!</b>\n\n"
            f"👤 பணியாளர்: <b>{st_name}</b> ({st_user})\n"
            f"🏢 கிளை: <b>{br_name}</b>\n"
            f"🔢 உள்ளிட்ட OTP: <code>{entered_otp}</code>\n"
            f"⏰ நேரம்: {now_str}"
        )
        for cid in admin_chats:
            try:
                _send_telegram_text(cid, alert_msg)
            except Exception:
                pass
    except Exception:
        pass

@app.post("/api/auth/telegram-otp/verify")
def auth_verify_telegram_otp(data: dict):
    """பணியாளர் உள்ளிடும் Telegram OTP-ஐச் சரிபார்க்கும் (தவறாகப் போட்டால் அட்மினுக்கு Alert)."""
    try:
        staff_id = int(data.get("staff_id") or 0)
        otp_code = str(data.get("otp_code") or "").strip()
        if not staff_id or not otp_code:
            raise HTTPException(status_code=400, detail="6 இலக்க OTP-ஐ உள்ளிடவும்!")

        rows = (
            supabase.table("mg_login_otps")
            .select("*")
            .eq("staff_id", staff_id)
            .eq("otp_code", otp_code)
            .eq("is_used", False)
            .order("id", desc=True)
            .limit(1)
            .execute()
            .data or []
        )
        if not rows:
            _notify_admins_wrong_otp(staff_id, otp_code, "தவறான Login OTP முயற்சி")
            raise HTTPException(status_code=400, detail="❌ தவறான OTP! மீண்டும் சரிபார்க்கவும்.")

        rec = rows[0]
        exp_str = str(rec.get("expires_at") or "").replace("Z", "+00:00")
        try:
            exp_dt = datetime.fromisoformat(exp_str)
            if datetime.now(exp_dt.tzinfo) > exp_dt:
                _notify_admins_wrong_otp(staff_id, otp_code, "காலாவதியான OTP முயற்சி")
                raise HTTPException(status_code=400, detail="⏳ OTP காலாவதியாகிவிட்டது! புதிய OTP பெறவும்.")
        except HTTPException:
            raise
        except Exception:
            pass

        supabase.table("mg_login_otps").update({"is_used": True}).eq("id", rec["id"]).execute()
        return {"status": "verified", "message": "✅ OTP சரிபார்க்கப்பட்டது!"}
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"OTP சரிபார்ப்புப் பிழை: {str(e)}")

@app.put("/api/hrms/staff/{staff_id}/telegram-settings")
def hrms_update_staff_telegram_settings(staff_id: int, data: dict):
    """பணியாளரின் Telegram Chat ID & OTP Bypass அனுமதி — Admin (MD) மட்டும்."""
    try:
        admin_id = int(data.get("admin_id") or 0)
        if not _is_super_admin_staff(admin_id):
            raise HTTPException(status_code=403, detail="⛔ அட்மின் (Admin / MD) மட்டுமே Telegram OTP அமைப்பை மாற்ற முடியும்!")

        chat_id = str(data.get("telegram_chat_id") or "").strip() or None
        bypass = bool(data.get("bypass_login_otp", False))

        supabase.table("mg_staff_users").update({
            "telegram_chat_id": chat_id,
            "bypass_login_otp": bypass
        }).eq("id", staff_id).execute()

        return {"status": "success", "message": "✅ Telegram OTP அமைப்புகள் வெற்றிகரமாகச் சேமிக்கப்பட்டன!"}
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Telegram அமைப்புப் பிழை: {str(e)}")

# ==============================================================================
# 📁 HRMS: பணியாளர் ஆவணங்கள் (HQ மட்டும்), பயிற்சி/சந்திப்பு & வளர்ச்சி/விருதுகள்
# ==============================================================================
from typing import List as _List, Optional as _Optional
from pydantic import BaseModel as _BaseModel

class _HrmsDocCreate(_BaseModel):
    staff_id: int
    doc_type: str
    doc_title: _Optional[str] = ""
    notes: _Optional[str] = ""
    file_data: str
    uploaded_by: _Optional[int] = 1
    is_hq_user: bool = False

class _HrmsMeetingCreate(_BaseModel):
    title: str
    event_type: str = "TRAINING"  # TRAINING / MEETING
    event_date: str
    conducted_by: _Optional[str] = ""
    notes: _Optional[str] = ""
    attendee_staff_ids: _List[int] = []
    created_by: _Optional[int] = 1

class _HrmsMilestoneCreate(_BaseModel):
    staff_id: int
    milestone_type: str  # INCREMENT / PROMOTION / AWARD
    effective_date: str
    title: str
    old_value: _Optional[str] = ""
    new_value: _Optional[str] = ""
    notes: _Optional[str] = ""
    photo_data: _Optional[str] = None
    created_by: _Optional[int] = 1

# 1. ஆவணங்கள் (தலைமையகம் / HR Staff மட்டும்)
@app.get("/api/hrms/documents/{staff_id}")
def get_hrms_employee_documents(staff_id: int, is_hq: int = 0):
    if is_hq != 1:
        raise HTTPException(status_code=403, detail="⛔ பணியாளர் ஆவணங்களைத் தலைமையகம் (HQ / HR) மட்டுமே பார்க்க முடியும்.")
    res = supabase.table("hrms_employee_documents").select("*").eq("staff_id", staff_id).order("created_at", desc=True).execute()
    return {"data": res.data or []}

@app.post("/api/hrms/documents/add")
def add_hrms_employee_document(payload: _HrmsDocCreate):
    if not payload.is_hq_user:
        raise HTTPException(status_code=403, detail="⛔ தலைமையகம் (HQ / HR) மட்டுமே ஆவணங்களைப் பதிவேற்ற முடியும்.")
    row = {
        "staff_id": payload.staff_id,
        "doc_type": payload.doc_type,
        "doc_title": payload.doc_title or payload.doc_type,
        "notes": payload.notes or "",
        "file_data": payload.file_data,
        "uploaded_by": payload.uploaded_by
    }
    res = supabase.table("hrms_employee_documents").insert(row).execute()
    return {"message": "✅ ஆவணம் பாதுகாப்பாகச் சேமிக்கப்பட்டது!", "data": res.data}

@app.delete("/api/hrms/documents/{doc_id}")
def delete_hrms_employee_document(doc_id: int, is_hq: int = 0):
    if is_hq != 1:
        raise HTTPException(status_code=403, detail="⛔ அனுமதி இல்லை.")
    supabase.table("hrms_employee_documents").delete().eq("id", doc_id).execute()
    return {"message": "✅ ஆவணம் நீக்கப்பட்டது!"}

# 2. நிறுவன சந்திப்பு & பயிற்சிப் பதிவுகள்
@app.get("/api/hrms/meetings")
def get_hrms_meetings(staff_id: _Optional[int] = None):
    res = supabase.table("hrms_meetings_trainings").select("*").order("event_date", desc=True).execute()
    rows = res.data or []
    if staff_id is not None:
        rows = [r for r in rows if staff_id in (r.get("attendee_staff_ids") or [])]
    return {"data": rows}

@app.post("/api/hrms/meetings/add")
def add_hrms_meeting(payload: _HrmsMeetingCreate):
    row = {
        "title": payload.title,
        "event_type": payload.event_type,
        "event_date": payload.event_date,
        "conducted_by": payload.conducted_by or "",
        "notes": payload.notes or "",
        "attendee_staff_ids": payload.attendee_staff_ids,
        "created_by": payload.created_by
    }
    res = supabase.table("hrms_meetings_trainings").insert(row).execute()
    return {"message": "✅ பயிற்சி / சந்திப்பு விபரம் பதிவு செய்யப்பட்டது!", "data": res.data}

@app.delete("/api/hrms/meetings/{meeting_id}")
def delete_hrms_meeting(meeting_id: int):
    supabase.table("hrms_meetings_trainings").delete().eq("id", meeting_id).execute()
    return {"message": "✅ பதிவு நீக்கப்பட்டது!"}

# 3. சம்பள உயர்வு, பதவி உயர்வு & பிசினஸ் விருதுகள் (தலைமையகம் & குறிப்பிட்ட பணியாளர்)
@app.get("/api/hrms/milestones/{staff_id}")
def get_hrms_milestones(staff_id: int):
    res = supabase.table("hrms_employee_milestones").select("*").eq("staff_id", staff_id).order("effective_date", desc=True).execute()
    return {"data": res.data or []}

@app.post("/api/hrms/milestones/add")
def add_hrms_milestone(payload: _HrmsMilestoneCreate):
    row = {
        "staff_id": payload.staff_id,
        "milestone_type": payload.milestone_type,
        "effective_date": payload.effective_date,
        "title": payload.title,
        "old_value": payload.old_value or "",
        "new_value": payload.new_value or "",
        "notes": payload.notes or "",
        "photo_data": payload.photo_data,
        "created_by": payload.created_by
    }
    res = supabase.table("hrms_employee_milestones").insert(row).execute()
    return {"message": "✅ வளர்ச்சி / விருது விபரம் பதிவு செய்யப்பட்டது!", "data": res.data}

@app.delete("/api/hrms/milestones/{milestone_id}")
def delete_hrms_milestone(milestone_id: int):
    supabase.table("hrms_employee_milestones").delete().eq("id", milestone_id).execute()
    return {"message": "✅ பதிவு நீக்கப்பட்டது!"}

@app.post("/api/hrms/attendance/exempt-late-early")
def hrms_admin_exempt_late_early(data: dict):
    """பிசினஸ் மீட்டிங் / சந்திப்புக்காக Late அல்லது Early Exit-க்கு Admin (MD) மட்டும் விலக்கு அளிக்கும் API."""
    try:
        admin_id = int(data.get("admin_id") or 0)
        if not _is_super_admin_staff(admin_id):
            raise HTTPException(status_code=403, detail="⛔ அட்மின் (Admin / MD) மட்டுமே Late / Early விலக்கு அளிக்க முடியும்!")

        staff_id = int(data.get("staff_id") or 0)
        att_date = str(data.get("att_date") or "").strip()[:10]
        exempt_type = str(data.get("exempt_type") or "BOTH").upper()
        reason = str(data.get("reason") or "").strip()

        if not staff_id or not att_date or not reason:
            raise HTTPException(status_code=400, detail="பணியாளர், தேதி மற்றும் காரணத்தை உள்ளிடவும்!")

        rec = (
            supabase.table("hr_attendance")
            .select("id")
            .eq("staff_id", staff_id)
            .eq("att_date", att_date)
            .limit(1)
            .execute()
            .data or []
        )
        if not rec:
            raise HTTPException(status_code=404, detail="இந்தத் தேதிக்கான வருகைப் பதிவு கிடைக்கவில்லை.")

        upd = {
            "exemption_reason": reason,
            "exempted_by": admin_id
        }
        if exempt_type in ("LATE", "BOTH"):
            upd["late_exempted"] = True
        if exempt_type in ("EARLY", "BOTH"):
            upd["early_exempted"] = True

        supabase.table("hr_attendance").update(upd).eq("id", rec[0]["id"]).execute()
        return {"status": "success", "message": f"✅ {att_date} தேதிக்கான விலக்கு (Admin Exemption) வெற்றிகரமாகப் பதிவானது!"}
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"விலக்கு சேமிப்புப் பிழை: {str(e)}")

# ==============================================================================
# 👤 HRMS: தானியங்கி Emp Code (SG1129+) & முழு பணியாளர் KYC / Bio-Data API
# ==============================================================================
import re as _re

def _generate_next_sg_emp_code() -> str:
    """டேட்டாபேஸில் உள்ள கடைசி SG எண்ணைக் கண்டறிந்து அடுத்த எண்ணை (எ.கா: SG1129) உருவாக்கும்."""
    rows = supabase.table("mg_staff_users").select("emp_code").execute().data or []
    max_num = 1128  # குறைந்தபட்சம் SG1129-லிருந்து தொடங்கும்
    for r in rows:
        code = str(r.get("emp_code") or "").strip().upper()
        m = _re.match(r"^SG(\d+)$", code)
        if m:
            num = int(m.group(1))
            if num > max_num:
                max_num = num
    return f"SG{max_num + 1}"

@app.get("/api/hrms/staff/next-emp-code")
def hrms_get_next_emp_code():
    try:
        return {"status": "success", "next_emp_code": _generate_next_sg_emp_code()}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@app.post("/api/hrms/staff/create-full")
def hrms_create_staff_full_kyc(data: dict):
    """முழு HR + KYC + குடும்பம் + கல்வி + பல அனுபவம் + 2 ரெஃபரன்ஸ் (முகவரியுடன்) + தானியங்கி SG Emp Code."""
    try:
        username = str(data.get("username") or "").strip()
        password = str(data.get("password") or "gold123").strip()
        full_name = str(data.get("full_name") or "").strip()
        mobile = str(data.get("mobile") or "").strip()

        if not username or not full_name or not mobile:
            raise HTTPException(status_code=400, detail="Username, முழு பெயர் மற்றும் மொபைல் எண் கட்டாயம்!")

        ex = supabase.table("mg_staff_users").select("id").eq("username", username).limit(1).execute().data
        if ex:
            raise HTTPException(status_code=400, detail=f"❌ '{username}' என்ற Username ஏற்கனவே உள்ளது!")

        next_code = _generate_next_sg_emp_code()
        basic = float(data.get("basic_salary") or 0)
        hra = float(data.get("hra_allowance") or 0)
        other = float(data.get("other_allowance") or 0)
        gross = basic + hra + other

        row = {
            "username": username,
            "password": password,
            "full_name": full_name,
            "mobile": mobile,
            "branch_id": int(data.get("branch_id") or 1),
            "role_key": str(data.get("role_key") or "BRANCH_STAFF"),
            "emp_code": next_code,
            "designation": str(data.get("designation") or "Staff").strip(),
            "joining_date": data.get("joining_date") or None,
            "shift_start_time": str(data.get("shift_start_time") or "09:30"),
            "shift_end_time": str(data.get("shift_end_time") or "18:30"),
            "grace_minutes": int(data.get("grace_minutes") if data.get("grace_minutes") is not None else 5),
            "week_off_type": str(data.get("week_off_type") or "EVERY_SUNDAY"),
            "alt_week_off_day": str(data.get("alt_week_off_day") or "TUESDAY"),
            "basic_salary": basic,
            "hra_allowance": hra,
            "other_allowance": other,
            "gross_salary": gross,
            "bank_name": str(data.get("bank_name") or "").strip(),
            "bank_account_no": str(data.get("bank_account_no") or "").strip(),
            "bank_ifsc": str(data.get("bank_ifsc") or "").strip().upper(),
            "probation_months": int(data.get("probation_months") if data.get("probation_months") is not None else 3),
            "is_active": True,
            "aadhaar_no": str(data.get("aadhaar_no") or "").strip(),
            "pan_no": str(data.get("pan_no") or "").strip().upper(),
            "dob": data.get("dob") or None,
            "emergency_contact": str(data.get("emergency_contact") or "").strip(),
            "address": str(data.get("address") or "").strip(),
            "photo_data": data.get("photo_data") or None,
            "education_details": data.get("education_details") or {},
            "experience_details": data.get("experience_details") or [],
            "family_details": data.get("family_details") or [],
            "references_details": data.get("references_details") or []
        }
        res = supabase.table("mg_staff_users").insert(row).execute()
        return {
            "status": "success",
            "emp_code": next_code,
            "message": f"✅ புதிய பணியாளர் '{full_name}' ({next_code}) முழு விவரங்களுடன் உருவாக்கப்பட்டார்!",
            "data": res.data
        }
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"பணியாளர் உருவாக்கப் பிழை: {str(e)}")

@app.put("/api/hrms/staff/{staff_id}/kyc-bio")
def hrms_update_staff_kyc_bio(staff_id: int, data: dict):
    """ஏற்கனவே உள்ள பணியாளரின் ஆதார், படம், குடும்பம், கல்வி, அனுபவம் & 2 ரெஃபரன்ஸ் விவரங்களைப் புதுப்பித்தல்."""
    try:
        upd = {
            "aadhaar_no": str(data.get("aadhaar_no") or "").strip(),
            "dob": data.get("dob") or None,
            "education_details": data.get("education_details") or {},
            "experience_details": data.get("experience_details") or {},
            "family_details": data.get("family_details") or [],
            "references_details": data.get("references_details") or []
        }
        if data.get("photo_data"):
            upd["photo_data"] = data.get("photo_data")
        if data.get("emergency_contact") is not None:
            upd["emergency_contact"] = str(data.get("emergency_contact") or "").strip()
        if data.get("address") is not None:
            upd["address"] = str(data.get("address") or "").strip()
        if data.get("pan_no") is not None:
            upd["pan_no"] = str(data.get("pan_no") or "").strip().upper()

        supabase.table("mg_staff_users").update(upd).eq("id", staff_id).execute()
        return {"status": "success", "message": "✅ பணியாளர் KYC & முழு Bio-Data விவரங்கள் சேமிக்கப்பட்டன!"}
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"KYC சேமிப்புப் பிழை: {str(e)}")
