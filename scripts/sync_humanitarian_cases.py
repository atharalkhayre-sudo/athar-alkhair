#!/usr/bin/env python3
"""
سكربت تحديث شبه آلي لحالات حملة "أثر الخير" في Supabase من مصدر إنساني رسمي (ReliefWeb API v2 + RSS Fallback).
"""

import os
import sys
import json
import urllib.request
import urllib.parse
import urllib.error
import xml.etree.ElementTree as ET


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


def fetch_reliefweb_v2(appname: str, limit: int = 5) -> list[dict]:
    url = f"https://api.reliefweb.int/v2/reports?appname={urllib.parse.quote(appname)}"
    body = json.dumps({
        "limit": limit,
        "preset": "latest",
        "fields": {
            "include": ["title", "url", "date.created", "country.name", "source.shortname"]
        }
    }).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=body,
        method="POST",
        headers={
            "User-Agent": f"{appname}/2.0",
            "Content-Type": "application/json",
            "Accept": "application/json",
        },
    )
    with urllib.request.urlopen(req, timeout=20) as resp:
        payload = json.loads(resp.read().decode("utf-8"))
    results = []
    for item in payload.get("data", []):
        fields = item.get("fields", {})
        title = (fields.get("title") or "").strip()
        if not title:
            continue
        countries = [c.get("name", "") for c in fields.get("country", []) if c.get("name")]
        sources = [s.get("shortname", "") for s in fields.get("source", []) if s.get("shortname")]
        results.append({
            "title": title,
            "url": fields.get("url", ""),
            "region": "، ".join(countries[:2]) if countries else "مناطق متأثرة",
            "source": " / ".join(sources[:2]) if sources else "تقارير إنسانية دولية",
        })
    return results


def fetch_reliefweb_rss(appname: str, limit: int = 5) -> list[dict]:
    rss_url = "https://reliefweb.int/updates/rss.xml"
    req = urllib.request.Request(rss_url, headers={"User-Agent": f"{appname}/2.0"})
    with urllib.request.urlopen(req, timeout=20) as resp:
        xml_data = resp.read()
    root = ET.fromstring(xml_data)
    results = []
    for item in root.findall("./channel/item")[:limit]:
        title = (item.findtext("title") or "").strip()
        link = (item.findtext("link") or "").strip()
        if not title:
            continue
        region = title.split(":", 1)[0].strip() if ":" in title else "مناطق متأثرة"
        results.append({
            "title": title,
            "url": link,
            "region": region[:60] or "مناطق متأثرة",
            "source": "ReliefWeb",
        })
    return results


def build_candidate_cases(items: list[dict]) -> list[dict]:
    cases = []
    for item in items:
        raw_title = item["title"]
        region_txt = item["region"]
        src_txt = item["source"]
        source_url = item["url"]

        category, icon, style = classify_case(raw_title, region_txt)
        short_title = f"مساندة إنسانية ({region_txt}): {raw_title[:85]}"[:140]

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
            "active": False,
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
    appname = os.environ.get("RELIEFWEB_APPNAME", "athar-alkhair-campaign").strip() or "athar-alkhair-campaign"
    supabase_url = os.environ.get("SUPABASE_URL", "").strip()
    service_key = os.environ.get("SUPABASE_SERVICE_ROLE_KEY", "").strip()
    dry_run = env_bool("DRY_RUN", default=False)
    limit = max(1, min(int(os.environ.get("CASE_LIMIT", "3")), 10))

    items = []
    try:
        items = fetch_reliefweb_v2(appname=appname, limit=limit)
        print("تم جلب التقارير عبر ReliefWeb API v2.")
    except Exception as e:
        print(f"تعذر الاتصال بـ API v2 ({e})، جارٍ التحويل إلى تغذية ReliefWeb RSS...")
        try:
            items = fetch_reliefweb_rss(appname=appname, limit=limit)
            print("تم جلب التقارير عبر تغذية ReliefWeb RSS الرسمية.")
        except Exception as rss_err:
            print(f"فشل جلب البيانات من ReliefWeb: {rss_err}", file=sys.stderr)
            return 1

    candidates = build_candidate_cases(items)
    print(f"تم استخراج {len(candidates)} حالة مرشحة من التقارير.")

    if dry_run or not supabase_url or not service_key:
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
