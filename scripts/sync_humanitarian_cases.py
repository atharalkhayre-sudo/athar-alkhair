#!/usr/bin/env python3
"""
سكربت تحديث شبه آلي لحالات حملة "أثر الخير" في Supabase من مصدر إنساني رسمي (ReliefWeb API).
يُشغَّل عبر GitHub Actions أو يدويًا مع ضبط متغيرات البيئة التالية:
  - SUPABASE_URL: https://inrxanvpofwsnygonaln.supabase.co
  - SUPABASE_SERVICE_ROLE_KEY: المفتاح السري (service_role / sb_secret) يُحفظ في GitHub Secrets فقط
  - RELIEFWEB_APPNAME: اسم تطبيق مسجل لدى ReliefWeb API (مثال: athar-alkhair-campaign)
  - DRY_RUN: "true" لمعاينة الحالات دون إدخالها في قاعدة البيانات (الافتراضي: "false")
"""

import os
import sys
import json
import urllib.request
import urllib.parse
import urllib.error


def env_bool(name: str, default: bool = False) -> bool:
    val = os.environ.get(name, "").strip().lower()
    if not val:
        return default
    return val in ("1", "true", "yes", "on")


def classify_case(title: str, body: str) -> tuple[str, str, str]:
    text = f"{title} {body}".lower()
    if any(k in text for k in ["health", "medical", "hospital", "disease", "cholera", "outbreak", "medicine", "clinic"]):
        return ("علاج", "✚", "medical")
    if any(k in text for k in ["fire", "earthquake", "storm", "typhoon", "cyclone", "accident", "volcano", "landslide"]):
        return ("حوادث", "⌂", "fire")
    if any(k in text for k in ["food", "famine", "nutrition", "hunger", "agriculture", "harvest"]):
        return ("إغاثة", "＋", "food")
    if any(k in text for k in ["shelter", "displacement", "displaced", "refugee", "flood", "emergency", "relief"]):
        return ("إغاثة", "♡", "relief")
    return ("أسر", "☼", "family")


def fetch_reliefweb_reports(appname: str, limit: int = 5) -> list[dict]:
    params = {
        "appname": appname,
        "limit": str(limit),
        "preset": "latest",
        "fields[include][]": ["title", "url", "date.created", "country.name", "source.shortname"],
    }
    query = []
    for k, v in params.items():
        if isinstance(v, list):
            for item in v:
                query.append(f"{urllib.parse.quote(k)}={urllib.parse.quote(item)}")
        else:
            query.append(f"{urllib.parse.quote(k)}={urllib.parse.quote(v)}")
    url = "https://api.reliefweb.int/v1/reports?" + "&".join(query)
    req = urllib.request.Request(url, headers={"User-Agent": f"{appname}/1.0"})
    with urllib.request.urlopen(req, timeout=20) as resp:
        payload = json.loads(resp.read().decode("utf-8"))
    return payload.get("data", [])


def build_candidate_cases(reports: list[dict]) -> list[dict]:
    cases = []
    for item in reports:
        fields = item.get("fields", {})
        raw_title = (fields.get("title") or "").strip()
        if not raw_title:
            continue
        countries = [c.get("name", "") for c in fields.get("country", []) if c.get("name")]
        sources = [s.get("shortname", "") for s in fields.get("source", []) if s.get("shortname")]
        source_url = fields.get("url", "")
        region_txt = "، ".join(countries[:2]) if countries else "مناطق متأثرة"
        src_txt = " / ".join(sources[:2]) if sources else "تقارير إنسانية دولية"

        category, icon, style = classify_case(raw_title, region_txt)
        short_title = f"مساندة إنسانية ({region_txt}): {raw_title[:85]}"
        short_title = short_title[:140]

        description = (
            f"حالة مستلهمة من تقرير إنساني دولي ({src_txt}) يسلّط الضوء على احتياجات في {region_txt}: {raw_title}. "
            f"يُستقبل التحويل يدويًا على الرقم المعلن +201026679987 وفق قواعد الشفافية الخاصة بالحملة."
        )
        need = (
            f"توجيه المساهمات نحو دعم الاحتياجات الإنسانية ذات الأولوية في {region_txt} بعد المراجعة والتوثيق لدى إدارة الحملة."
            + (f" المرجع الإخباري: {source_url}" if source_url else "")
        )

        cases.append({
            "title": short_title,
            "category": category,
            "goal": 50000,
            "raised": 0,
            "icon": icon,
            "style": style,
            "description": description,
            "need": need,
            "image_url": "",
            "video_url": "",
            "active": False,  # تُنشأ كمسودة/غير منشورة ليراجعها المدير قبل النشر
        })
    return cases


def get_existing_titles(supabase_url: str, service_key: str) -> set[str]:
    endpoint = f"{supabase_url.rstrip('/')}/rest/v1/campaign_cases?select=title"
    req = urllib.request.Request(
        endpoint,
        headers={
            "apikey": service_key,
            "Authorization": f"Bearer {service_key}",
            "Accept": "application/json",
        },
    )
    with urllib.request.urlopen(req, timeout=20) as resp:
        rows = json.loads(resp.read().decode("utf-8"))
    return {(r.get("title") or "").strip().lower() for r in rows}


def insert_cases(supabase_url: str, service_key: str, rows: list[dict]) -> int:
    if not rows:
        return 0
    endpoint = f"{supabase_url.rstrip('/')}/rest/v1/campaign_cases"
    body = json.dumps(rows, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(
        endpoint,
        data=body,
        method="POST",
        headers={
            "apikey": service_key,
            "Authorization": f"Bearer {service_key}",
            "Content-Type": "application/json",
            "Prefer": "return=minimal",
        },
    )
    with urllib.request.urlopen(req, timeout=20) as resp:
        return len(rows) if resp.status in (200, 201, 204) else 0


def main() -> int:
    appname = os.environ.get("RELIEFWEB_APPNAME", "").strip()
    supabase_url = os.environ.get("SUPABASE_URL", "").strip()
    service_key = os.environ.get("SUPABASE_SERVICE_ROLE_KEY", "").strip()
    dry_run = env_bool("DRY_RUN", default=False)
    limit = int(os.environ.get("CASE_LIMIT", "3"))

    if not appname:
        print("خطأ: يجب ضبط متغير RELIEFWEB_APPNAME (اسم تطبيق معتمد لدى ReliefWeb API).", file=sys.stderr)
        return 1

    try:
        reports = fetch_reliefweb_reports(appname=appname, limit=max(1, min(limit, 10)))
    except urllib.error.HTTPError as e:
        print(f"فشل جلب البيانات من ReliefWeb (HTTP {e.code}): {e.reason}", file=sys.stderr)
        return 1
    except Exception as e:
        print(f"تعذر الاتصال بـ ReliefWeb: {e}", file=sys.stderr)
        return 1

    candidates = build_candidate_cases(reports)
    print(f"تم استخراج {len(candidates)} حالة مرشحة من التقارير.")

    if dry_run or not supabase_url or not service_key:
        if not dry_run:
            print("تنبيه: لم يتم ضبط SUPABASE_URL أو SUPABASE_SERVICE_ROLE_KEY؛ سيتم عرض الحالات دون إدخالها.")
        print(json.dumps(candidates, ensure_ascii=False, indent=2))
        return 0

    try:
        existing_titles = get_existing_titles(supabase_url, service_key)
        new_rows = [c for c in candidates if c["title"].strip().lower() not in existing_titles]
        inserted = insert_cases(supabase_url, service_key, new_rows)
        print(f"تمت إضافة {inserted} حالة جديدة إلى جدول campaign_cases (بحالة active=false للمراجعة).")
        return 0
    except urllib.error.HTTPError as e:
        err_body = e.read().decode("utf-8", errors="replace")
        print(f"فشل تحديث Supabase (HTTP {e.code}): {err_body}", file=sys.stderr)
        return 1
    except Exception as e:
        print(f"حدث خطأ أثناء تحديث Supabase: {e}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
