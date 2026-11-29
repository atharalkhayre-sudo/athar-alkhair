#!/usr/bin/env python3
"""
سكربت تحديث تلقائي لحالات حملة "أثر الخير" في Supabase كل 30 دقيقة من ReliefWeb والمصادر الرسمية.
يُشغَّل عبر GitHub Actions (.github/workflows/sync-cases.yml) أو يدويًا:
  - SUPABASE_URL
  - SUPABASE_SERVICE_ROLE_KEY
  - RELIEFWEB_APPNAME
  - CASE_LIMIT (الافتراضي: "5")
  - AUTO_PUBLISH ("true" لنشر الحالة مباشرة active=true، أو "false" لإضافتها كمسودة active=false)
  - DRY_RUN ("true" للمعاينة فقط دون إدخال في قاعدة البيانات)
"""

import os
import sys
import json
import re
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
    if any(k in text for k in ["child", "infant", "health", "medical", "hospital", "disease", "cholera", "outbreak", "medicine", "clinic", "patient", "علاج", "طفل", "صحة", "مستشفى"]):
        return ("علاج", "✚", "medical")
    if any(k in text for k in ["destroyed", "demolished", "home", "house", "shelter", "fire", "earthquake", "storm", "typhoon", "cyclone", "accident", "volcano", "landslide", "منزل", "مهدّم", "حريق", "زلزال"]):
        return ("حوادث", "⌂", "fire")
    if any(k in text for k in ["food", "famine", "nutrition", "hunger", "agriculture", "harvest", "flour", "bread", "غذاء", "جوع", "تغذية", "إغاثة"]):
        return ("إغاثة", "＋", "food")
    if any(k in text for k in ["displacement", "displaced", "refugee", "flood", "emergency", "relief", "gaza", "غزة", "نزوح"]):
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
            "image_url": "",
        })
    return results


def fetch_official_rss(rss_url: str, source_label: str, appname: str, limit: int = 5) -> list[dict]:
    req = urllib.request.Request(rss_url, headers={"User-Agent": f"{appname}/2.0"})
    with urllib.request.urlopen(req, timeout=20) as resp:
        xml_data = resp.read()
    root = ET.fromstring(xml_data)
    results = []
    for item in root.findall("./channel/item")[:limit]:
        title = (item.findtext("title") or "").strip()
        link = (item.findtext("link") or "").strip()
        desc = (item.findtext("description") or "").strip()
        if not title:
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

        region = "غزة والمناطق المتأثرة" if ("gaza" in f"{title} {desc}".lower() or "غزة" in f"{title} {desc}") else (
            title.split(":", 1)[0].strip() if ":" in title else "مناطق متأثرة"
        )
        results.append({
            "title": title,
            "url": link,
            "region": region[:60] or "مناطق متأثرة",
            "source": source_label,
            "image_url": img_url,
        })
    return results


def fetch_gaza_and_humanitarian_updates(appname: str, limit: int = 5) -> list[dict]:
    items = []
    try:
        items.extend(fetch_reliefweb_v2(appname=appname, limit=limit))
    except Exception as e:
        print(f"ملاحظة حول ReliefWeb API v2 ({e})، جارٍ استخدام تغذية ReliefWeb RSS الرسمية...")
        items.extend(fetch_official_rss("https://reliefweb.int/updates/rss.xml", "ReliefWeb", appname=appname, limit=limit))

    official_feeds = [
        ("https://www.unrwa.org/rss.xml", "UNRWA", 2),
        ("https://www.unocha.org/rss.xml", "OCHA", 2),
    ]
    for feed_url, label, feed_limit in official_feeds:
        try:
            feed_items = fetch_official_rss(feed_url, label, appname=appname, limit=feed_limit)
            items.extend(feed_items)
        except Exception as feed_err:
            print(f"تعذر جلب تغذية {label} ({feed_err})، يتم الاستمرار بباقي المصادر.")

    return items[: max(limit, 5)]


def build_candidate_cases(items: list[dict], active_flag: bool) -> list[dict]:
    cases = []
    for item in items:
        raw_title = item["title"]
        region_txt = item["region"]
        src_txt = item["source"]
        source_url = item["url"]
        image_url = item.get("image_url") or ""

        category, icon, style = classify_case(raw_title, region_txt)
        is_gaza = "gaza" in f"{raw_title} {region_txt}".lower() or "غزة" in f"{raw_title} {region_txt}"
        prefix = "تقرير واحتياجات غزة" if is_gaza else f"حالة إنسانية ({region_txt})"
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
    limit = max(1, min(int(os.environ.get("CASE_LIMIT", "5")), 15))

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
