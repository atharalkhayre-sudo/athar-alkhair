#!/usr/bin/env python3
"""
سكربت تحديث تلقائي لحالات حملة "أثر الخير" في Supabase كل 30 دقيقة
مع تخصيص تقارير واحتياجات غزة والحالات الطبية والإنسانية من ReliefWeb وUNRWA وOCHA وWHO/EMRO وUNHCR وIFRC.
"""

import os
import sys
import json
import re
import urllib.request
import urllib.parse
import urllib.error
import xml.etree.ElementTree as ET


OFFICIAL_RSS_FEEDS = [
    ("https://reliefweb.int/updates/rss.xml", "ReliefWeb"),
    ("https://www.unrwa.org/rss.xml", "UNRWA"),
    ("https://www.unocha.org/rss.xml", "OCHA"),
    ("https://www.who.int/rss-feeds/news-releases.xml", "WHO"),
    ("https://www.emro.who.int/index.php?format=feed&type=rss", "WHO EMRO"),
    ("https://www.unhcr.org/rss/news.xml", "UNHCR"),
    ("https://www.ifrc.org/rss.xml", "IFRC"),
]


def env_bool(name: str, default: bool = False) -> bool:
    val = os.environ.get(name, "").strip().lower()
    if not val:
        return default
    return val in ("1", "true", "yes", "on")


def is_gaza_text(text: str) -> bool:
    t = (text or "").lower()
    return any(k in t for k in [
        "gaza", "غزة", "palestine", "فلسطين",
        "rafah", "رفح", "khan yunis", "خان يونس", "jabalia", "جباليا"
    ])


def is_egypt_text(text: str) -> bool:
    t = (text or "").lower()
    return any(k in t for k in ["egypt", "مصر", "cairo", "القاهرة", "57357", "5757"])


def is_medical_text(text: str) -> bool:
    t = (text or "").lower()
    return any(k in t for k in [
        "cancer", "oncology", "tumor", "child", "infant", "health", "medical",
        "hospital", "disease", "cholera", "outbreak", "medicine", "clinic", "patient",
        "سرطان", "أورام", "علاج", "طفل", "صحة", "مستشفى", "57357", "5757"
    ])


def classify_case(title: str, body: str) -> tuple[str, str, str]:
    text = f"{title} {body}".lower()
    if is_medical_text(text):
        return ("علاج", "✚", "medical")
    if any(k in text for k in [
        "destroyed", "demolished", "home", "house", "shelter", "fire", "earthquake",
        "storm", "typhoon", "cyclone", "accident", "volcano", "landslide",
        "منزل", "مهدّم", "حريق", "زلزال"
    ]):
        return ("حوادث", "⌂", "fire")
    if any(k in text for k in [
        "food", "famine", "nutrition", "hunger", "agriculture", "harvest", "flour", "bread",
        "غذاء", "جوع", "تغذية", "إغاثة"
    ]):
        return ("إغاثة", "＋", "food")
    if any(k in text for k in [
        "displacement", "displaced", "refugee", "flood", "emergency", "relief", "gaza", "غزة", "نزوح"
    ]):
        return ("إغاثة", "♡", "relief")
    return ("أسر", "☼", "family")


def post_json(url: str, payload: dict, appname: str) -> dict:
    body = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=body,
        method="POST",
        headers={
            "User-Agent": f"{appname}/2.1",
            "Content-Type": "application/json",
            "Accept": "application/json",
        },
    )
    with urllib.request.urlopen(req, timeout=20) as resp:
        return json.loads(resp.read().decode("utf-8"))


def fetch_reliefweb_gaza_v2(appname: str, limit: int = 3) -> list[dict]:
    url = f"https://api.reliefweb.int/v2/reports?appname={urllib.parse.quote(appname)}"
    payload = {
        "limit": limit,
        "preset": "latest",
        "query": {
            "value": "(Gaza OR Palestine) AND (humanitarian OR aid OR shelter OR food OR medical OR health OR displacement)",
            "operator": "AND",
        },
        "fields": {
            "include": ["title", "url", "date.created", "country.name", "source.shortname"]
        },
    }
    data = post_json(url, payload, appname)
    results = []
    for item in data.get("data", []):
        fields = item.get("fields", {})
        title = (fields.get("title") or "").strip()
        if not title:
            continue
        sources = [s.get("shortname", "") for s in fields.get("source", []) if s.get("shortname")]
        results.append({
            "title": title,
            "url": fields.get("url", ""),
            "region": "قطاع غزة",
            "source": " / ".join(sources[:2]) if sources else "ReliefWeb",
            "image_url": "",
            "force_gaza": True,
        })
    return results


def fetch_reliefweb_general_v2(appname: str, limit: int = 3) -> list[dict]:
    url = f"https://api.reliefweb.int/v2/reports?appname={urllib.parse.quote(appname)}"
    payload = {
        "limit": limit,
        "preset": "latest",
        "fields": {
            "include": ["title", "url", "date.created", "country.name", "source.shortname"]
        },
    }
    data = post_json(url, payload, appname)
    results = []
    for item in data.get("data", []):
        fields = item.get("fields", {})
        title = (fields.get("title") or "").strip()
        if not title:
            continue
        countries = [c.get("name", "") for c in fields.get("country", []) if c.get("name")]
        sources = [s.get("shortname", "") for s in fields.get("source", []) if s.get("shortname")]
        region = "، ".join(countries[:2]) if countries else "مناطق متأثرة"
        if is_gaza_text(f"{title} {region}"):
            region = "قطاع غزة"
        elif is_egypt_text(f"{title} {region}"):
            region = "مصر"
        results.append({
            "title": title,
            "url": fields.get("url", ""),
            "region": region,
            "source": " / ".join(sources[:2]) if sources else "تقارير إنسانية دولية",
            "image_url": "",
            "force_gaza": is_gaza_text(f"{title} {region}"),
        })
    return results


def fetch_official_rss(
    rss_url: str,
    source_label: str,
    appname: str,
    limit: int = 3,
    gaza_only: bool = False,
    medical_only: bool = False,
) -> list[dict]:
    req = urllib.request.Request(rss_url, headers={"User-Agent": f"{appname}/2.1"})
    with urllib.request.urlopen(req, timeout=20) as resp:
        xml_data = resp.read()
    root = ET.fromstring(xml_data)
    results = []
    for item in root.findall(".//item"):
        title = (item.findtext("title") or "").strip()
        link = (item.findtext("link") or "").strip()
        desc = (item.findtext("description") or "").strip()
        if not title:
            continue
        combined_txt = f"{title} {desc}"
        gaza_hit = is_gaza_text(combined_txt)
        egypt_hit = is_egypt_text(combined_txt)
        medical_hit = is_medical_text(combined_txt)

        if gaza_only and not gaza_hit:
            continue
        if medical_only and not (medical_hit or "WHO" in source_label):
            continue

        img_url = ""
        for elem in item.iter():
            tag = elem.tag.split("}")[-1].lower()
            if tag in ("content", "thumbnail", "enclosure"):
                candidate = (elem.attrib.get("url") or "").strip()
                mime = (elem.attrib.get("type") or "").lower()
                if candidate and (mime.startswith("image/") or re.search(r"\.(jpe?g|png|webp)(\?|$)", candidate, re.I)):
                    img_url = candidate
                    break
        if not img_url and desc:
            m = re.search(r'<img[^>]+src=["\']([^"\']+)["\']', desc, re.I)
            if m:
                img_url = m.group(1).strip()

        if gaza_hit:
            region = "قطاع غزة"
        elif egypt_hit:
            region = "مصر"
        else:
            region = title.split(":", 1)[0].strip() if ":" in title else "مناطق متأثرة"

        results.append({
            "title": title,
            "url": link,
            "region": region[:60] or "مناطق متأثرة",
            "source": source_label,
            "image_url": img_url,
            "force_gaza": gaza_hit,
        })
        if len(results) >= limit:
            break
    return results


def fetch_gaza_and_humanitarian_updates(appname: str, limit: int = 6) -> list[dict]:
    gaza_items = []
    general_items = []

    gaza_quota = max(2, limit // 2)
    try:
        gaza_items.extend(fetch_reliefweb_gaza_v2(appname=appname, limit=gaza_quota))
    except Exception as e:
        print(f"ملاحظة حول بحث غزة في ReliefWeb API v2 ({e})، جارٍ المحاولة عبر التغذيات الرسمية...")

    if len(gaza_items) < gaza_quota:
        for feed_url, label in OFFICIAL_RSS_FEEDS:
            try:
                got = fetch_official_rss(
                    feed_url,
                    label,
                    appname=appname,
                    limit=gaza_quota - len(gaza_items),
                    gaza_only=True,
                )
                gaza_items.extend(got)
                if len(gaza_items) >= gaza_quota:
                    break
            except Exception as err:
                print(f"تعذر جلب تغذية غزة من {label} ({err}).")

    general_quota = max(1, limit - len(gaza_items))
    try:
        general_items.extend(fetch_reliefweb_general_v2(appname=appname, limit=general_quota))
    except Exception as e:
        print(f"ملاحظة حول التقارير العامة في ReliefWeb API v2 ({e})، جارٍ استخدام المصادر البديلة...")

    if len(general_items) < general_quota:
        for feed_url, label in OFFICIAL_RSS_FEEDS:
            if len(general_items) >= general_quota:
                break
            try:
                got = fetch_official_rss(
                    feed_url,
                    label,
                    appname=appname,
                    limit=general_quota - len(general_items),
                    gaza_only=False,
                    medical_only=("WHO" in label),
                )
                general_items.extend(got)
            except Exception as rss_err:
                print(f"تعذر جلب التحديثات من {label} ({rss_err}).")

    combined = gaza_items + general_items
    if not combined:
        raise RuntimeError("تعذر الوصول إلى أي مصدر رسمي في هذه الدورة")
    print(f"تم تجهيز {len(gaza_items)} تقرير/احتياج خاص بقطاع غزة و {len(general_items)} حالة/تقرير إنساني أو طبي إضافي.")
    return combined[:limit]


def build_candidate_cases(items: list[dict], active_flag: bool) -> list[dict]:
    cases = []
    for item in items:
        raw_title = item["title"]
        region_txt = item["region"]
        src_txt = item["source"]
        source_url = item["url"]
        image_url = item.get("image_url") or ""
        gaza_case = bool(item.get("force_gaza") or is_gaza_text(f"{raw_title} {region_txt}"))

        category, icon, style = classify_case(raw_title, region_txt)
        prefix = "تقرير واحتياجات غزة" if gaza_case else f"حالة إنسانية ({region_txt})"
        short_title = f"{prefix}: {raw_title[:85]}"[:140]

        description = (
            f"تقرير وحالة محدثة تلقائيًا من مصدر رسمي ({src_txt}) حول الاحتياجات في {region_txt}: {raw_title}. "
            f"يُستقبل التحويل يدويًا على الرقم المعلن +201026679987 وفق قواعد الشفافية الخاصة بالحملة."
        )
        need = (
            f"دعم الاحتياجات الإنسانية العاجلة في {region_txt} وفق التقرير الموثق لدى {src_txt}."
            + (f" المرجع الرسمي: {source_url}" if source_url else "")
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
            "image_url": image_url,
            "video_url": "",
            "active": active_flag,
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
    auto_publish = env_bool("AUTO_PUBLISH", default=True)
    limit = max(2, min(int(os.environ.get("CASE_LIMIT", "6")), 15))

    try:
        items = fetch_gaza_and_humanitarian_updates(appname=appname, limit=limit)
    except Exception as e:
        print(f"فشل جلب البيانات من المصادر الرسمية: {e}", file=sys.stderr)
        return 1

    candidates = build_candidate_cases(items, active_flag=auto_publish)
    print(f"تم استخراج {len(candidates)} حالة/تقرير من المصادر المعتمدة (حالة النشر التلقائي active={auto_publish}).")

    if dry_run or not supabase_url or not service_key:
        print(json.dumps(candidates, ensure_ascii=False, indent=2))
        return 0

    try:
        existing_titles = get_existing_titles(supabase_url, service_key)
        new_rows = [c for c in candidates if c["title"].strip().lower() not in existing_titles]
        inserted = insert_cases(supabase_url, service_key, new_rows)
        status_label = "منشور (active=true)" if auto_publish else "مخفي (active=false)"
        print(f"تمت إضافة {inserted} حالة/تقرير جديد إلى جدول campaign_cases بحالة {status_label}.")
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
