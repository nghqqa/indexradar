#!/usr/bin/env python3
"""
Google Search Console (GSC) Local / GitHub Actions Bridge Script

When your IndexRadar server cannot directly reach googleapis.com (e.g. deployed
in mainland China without an outbound proxy), run this script on your local machine
or in a scheduled GitHub Actions workflow to fetch real GSC clicks/impressions/queries/
pages/sitemaps and push them to your IndexRadar instance.

Dependencies:
    pip install google-auth requests httpx

Example:
    python scripts/sync_gsc_local.py \\
      --creds ./gsc-service-account.json \\
      --site sc-domain:example.com \\
      --hub https://radar.example.com \\
      --token <SC Ingest Token copied from IndexRadar Search Performance tab>
"""
from __future__ import annotations

import argparse
import datetime
import json
from urllib.parse import quote

import httpx
import requests
from google.auth.transport.requests import Request
from google.oauth2 import service_account

GSC_API_BASE = "https://www.googleapis.com/webmasters/v3"
GSC_SCOPES = ["https://www.googleapis.com/auth/webmasters.readonly"]


def main():
    parser = argparse.ArgumentParser(description="Sync Google Search Console stats to IndexRadar")
    parser.add_argument("--creds", required=True, help="Path to Google Cloud Service Account JSON file")
    parser.add_argument("--site", required=True, help="GSC property (e.g. sc-domain:example.com or https://example.com/)")
    parser.add_argument("--hub", required=True, help="IndexRadar base URL (e.g. https://radar.example.com)")
    parser.add_argument("--token", required=True, help="SC Ingest Token shown in IndexRadar")
    parser.add_argument("--days", type=int, default=90, help="Daily history window (default: 90)")
    args = parser.parse_args()

    sa_info = json.loads(open(args.creds, "r", encoding="utf-8").read())
    creds = service_account.Credentials.from_service_account_info(sa_info, scopes=GSC_SCOPES)
    creds.refresh(Request(session=requests.Session()))

    end_dt = datetime.date.today() - datetime.timedelta(days=2)
    start_daily = end_dt - datetime.timedelta(days=max(7, args.days) - 1)
    start_28 = end_dt - datetime.timedelta(days=27)
    encoded_site = quote(args.site, safe="")
    headers = {"Authorization": f"Bearer {creds.token}", "Content-Type": "application/json"}

    with httpx.Client(timeout=30.0) as client:
        r_daily = client.post(
            f"{GSC_API_BASE}/sites/{encoded_site}/searchAnalytics/query",
            headers=headers,
            json={"startDate": start_daily.isoformat(), "endDate": end_dt.isoformat(), "dimensions": ["date"], "rowLimit": 200},
        )
        r_daily.raise_for_status()
        r_query = client.post(
            f"{GSC_API_BASE}/sites/{encoded_site}/searchAnalytics/query",
            headers=headers,
            json={"startDate": start_28.isoformat(), "endDate": end_dt.isoformat(), "dimensions": ["query"], "rowLimit": 150},
        )
        r_query.raise_for_status()
        r_page = client.post(
            f"{GSC_API_BASE}/sites/{encoded_site}/searchAnalytics/query",
            headers=headers,
            json={"startDate": start_28.isoformat(), "endDate": end_dt.isoformat(), "dimensions": ["page"], "rowLimit": 150},
        )
        r_page.raise_for_status()
        r_sm = client.get(f"{GSC_API_BASE}/sites/{encoded_site}/sitemaps", headers=headers)

        root_dom = args.site.replace("sc-domain:", "").replace("https://", "").replace("http://", "").strip("/") or "example.com"
        payload = {
            "site_url": args.site,
            "daily": [
                {
                    "domain": root_dom,
                    "date": (row.get("keys") or [""])[0],
                    "clicks": row.get("clicks", 0),
                    "impressions": row.get("impressions", 0),
                    "ctr": row.get("ctr", 0.0),
                    "position": row.get("position", 0.0),
                }
                for row in (r_daily.json().get("rows") or [])
            ],
            "queries": [
                {
                    "domain": root_dom,
                    "query": (row.get("keys") or [""])[0],
                    "clicks": row.get("clicks", 0),
                    "impressions": row.get("impressions", 0),
                    "ctr": row.get("ctr", 0.0),
                    "position": row.get("position", 0.0),
                }
                for row in (r_query.json().get("rows") or [])
            ],
            "pages": [
                {
                    "page": (row.get("keys") or [""])[0],
                    "clicks": row.get("clicks", 0),
                    "impressions": row.get("impressions", 0),
                    "ctr": row.get("ctr", 0.0),
                    "position": row.get("position", 0.0),
                }
                for row in (r_page.json().get("rows") or [])
            ],
            "sitemaps": r_sm.json().get("sitemap", []) if r_sm.status_code == 200 else [],
        }

        push = client.post(
            f"{args.hub.rstrip('/')}/api/search-console/gsc/ingest",
            headers={"X-SC-Ingest-Token": args.token, "Content-Type": "application/json"},
            json=payload,
        )
        push.raise_for_status()
        print("GSC sync pushed successfully:", push.json())


if __name__ == "__main__":
    main()
