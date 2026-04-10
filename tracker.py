#!/usr/bin/env python3
"""
YouTube Lo-Fi BGM Channel Tracker
毎週、収益化条件を満たすLo-Fi BGMチャンネルを検索してGoogle Sheetsに記録する
"""

import os
import json
import datetime
from googleapiclient.discovery import build
from googleapiclient.errors import HttpError
from google.oauth2 import service_account
from googleapiclient.discovery import build as sheets_build

# ── 設定 ────────────────────────────────────────────────
YOUTUBE_API_KEY    = os.environ.get("YOUTUBE_API_KEY", "")
SPREADSHEET_ID     = os.environ.get("SPREADSHEET_ID", "")
SHEET_NAME         = os.environ.get("SHEET_NAME", "BGMチャンネルリスト")
SERVICE_ACCOUNT_JSON = os.environ.get("SERVICE_ACCOUNT_JSON", "")  # JSON文字列 or ファイルパス

SEARCH_QUERIES = [
    "lofi hip hop bgm",
    "lofi study music channel",
    "作業用bgm lofi",
    "勉強用bgm lofi",
    "lofi chill bgm",
    "lofi jazz bgm",
    "lofi piano bgm",
    "chillhop bgm channel",
    "ambient study music",
    "lofi beats channel",
]

MIN_SUBSCRIBERS = 1000
RESULTS_PER_QUERY = 20
DAYS_BACK = 30
# ────────────────────────────────────────────────────────


def build_youtube():
    return build("youtube", "v3", developerKey=YOUTUBE_API_KEY)


def build_sheets():
    scopes = ["https://www.googleapis.com/auth/spreadsheets"]
    if os.path.isfile(SERVICE_ACCOUNT_JSON):
        creds = service_account.Credentials.from_service_account_file(
            SERVICE_ACCOUNT_JSON, scopes=scopes
        )
    else:
        info = json.loads(SERVICE_ACCOUNT_JSON)
        creds = service_account.Credentials.from_service_account_info(info, scopes=scopes)
    return sheets_build("sheets", "v4", credentials=creds)


def search_channels(youtube, query):
    """キーワードでチャンネルを検索してチャンネルIDリストを返す"""
    try:
        res = youtube.search().list(
            q=query,
            type="channel",
            part="snippet",
            maxResults=RESULTS_PER_QUERY,
            relevanceLanguage="ja",
            order="relevance",
        ).execute()
        ids = [item["snippet"]["channelId"] for item in res.get("items", [])]

        # 英語クエリも追加
        res_en = youtube.search().list(
            q=query,
            type="channel",
            part="snippet",
            maxResults=RESULTS_PER_QUERY,
            order="relevance",
        ).execute()
        ids += [item["snippet"]["snippet"]["channelId"]
                if "snippet" in item.get("snippet", {})
                else item["snippet"]["channelId"]
                for item in res_en.get("items", [])]
        return list(set(ids))
    except HttpError as e:
        print(f"[WARN] search error for '{query}': {e}")
        return []


def get_channel_details(youtube, channel_ids):
    """チャンネルIDリストから詳細情報を取得"""
    results = []
    for i in range(0, len(channel_ids), 50):
        batch = channel_ids[i:i+50]
        try:
            res = youtube.channels().list(
                id=",".join(batch),
                part="snippet,statistics,status,brandingSettings",
            ).execute()
            results.extend(res.get("items", []))
        except HttpError as e:
            print(f"[WARN] channels.list error: {e}")
    return results


def get_recent_videos(youtube, channel_id, days=DAYS_BACK):
    """直近N日の動画一覧と平均再生数を返す"""
    since = (datetime.datetime.utcnow() - datetime.timedelta(days=days)).strftime(
        "%Y-%m-%dT%H:%M:%SZ"
    )
    try:
        res = youtube.search().list(
            channelId=channel_id,
            type="video",
            part="id",
            publishedAfter=since,
            maxResults=50,
            order="date",
        ).execute()
        video_ids = [item["id"]["videoId"] for item in res.get("items", [])]
        if not video_ids:
            return 0, 0

        stats_res = youtube.videos().list(
            id=",".join(video_ids),
            part="statistics",
        ).execute()
        views = [
            int(v["statistics"].get("viewCount", 0))
            for v in stats_res.get("items", [])
        ]
        avg_views = int(sum(views) / len(views)) if views else 0
        return len(video_ids), avg_views
    except HttpError as e:
        print(f"[WARN] video fetch error for {channel_id}: {e}")
        return 0, 0


def check_monetization(channel):
    """
    収益化の間接的な確認。
    - メンバーシップ・スパチャは外部からAPI取得不可のため、
      チャンネル説明・ブランディング情報から推定し「未確認」か「可能性あり」を返す
    """
    subs = int(channel["statistics"].get("subscriberCount", 0))
    view_count = int(channel["statistics"].get("viewCount", 0))
    video_count = int(channel["statistics"].get("videoCount", 0))

    # 登録者1000人以上 + 視聴時間の代理指標として総再生数を使用
    # 収益化には4000時間視聴が必要。平均5分/動画と仮定すると約48000再生が目安
    MONETIZATION_VIEW_THRESHOLD = 48000

    if subs >= MIN_SUBSCRIBERS and view_count >= MONETIZATION_VIEW_THRESHOLD:
        return "収益化条件達成の可能性あり"
    elif subs >= MIN_SUBSCRIBERS:
        return "登録者条件のみ達成（視聴時間要確認）"
    else:
        return "未達成"


def summarize_channel(channel):
    """チャンネルの特徴・強みを要約"""
    desc = channel["snippet"].get("description", "")[:200]
    title = channel["snippet"].get("title", "")
    keywords = channel.get("brandingSettings", {}).get("channel", {}).get("keywords", "")
    subs = int(channel["statistics"].get("subscriberCount", 0))
    videos = int(channel["statistics"].get("videoCount", 0))

    traits = []
    desc_lower = (desc + " " + keywords).lower()
    if any(k in desc_lower for k in ["lofi", "lo-fi", "lo fi"]):
        traits.append("Lo-Fi特化")
    if any(k in desc_lower for k in ["study", "勉強", "作業"]):
        traits.append("作業・勉強用")
    if any(k in desc_lower for k in ["jazz", "ジャズ"]):
        traits.append("Jazzテイスト")
    if any(k in desc_lower for k in ["piano", "ピアノ"]):
        traits.append("ピアノ系")
    if any(k in desc_lower for k in ["chill", "relax", "ambient"]):
        traits.append("チル・リラックス系")
    if any(k in desc_lower for k in ["24/7", "live", "livestream"]):
        traits.append("24時間配信")
    if videos >= 100:
        traits.append(f"動画豊富({videos}本以上)")

    if not traits:
        traits.append("BGMチャンネル")

    return " / ".join(traits) if traits else "Lo-Fi BGM"


def ensure_sheet_header(sheets_svc):
    """シートにヘッダー行がなければ追加"""
    header = [[
        "チャンネル名", "登録者数", "月間投稿本数", "平均再生数",
        "チャンネルの特徴・強み", "URL", "収益化状況", "調査日"
    ]]
    try:
        res = sheets_svc.spreadsheets().values().get(
            spreadsheetId=SPREADSHEET_ID,
            range=f"{SHEET_NAME}!A1:H1",
        ).execute()
        if not res.get("values"):
            sheets_svc.spreadsheets().values().update(
                spreadsheetId=SPREADSHEET_ID,
                range=f"{SHEET_NAME}!A1",
                valueInputOption="RAW",
                body={"values": header},
            ).execute()
            print("[INFO] ヘッダー行を追加しました")
    except HttpError as e:
        print(f"[WARN] header check error: {e}")


def get_existing_urls(sheets_svc):
    """既存のURLリストを取得して重複チェックに使用"""
    try:
        res = sheets_svc.spreadsheets().values().get(
            spreadsheetId=SPREADSHEET_ID,
            range=f"{SHEET_NAME}!F:F",
        ).execute()
        return set(row[0] for row in res.get("values", []) if row)
    except HttpError:
        return set()


def append_rows(sheets_svc, rows):
    """スプレッドシートに行を追記"""
    if not rows:
        return
    sheets_svc.spreadsheets().values().append(
        spreadsheetId=SPREADSHEET_ID,
        range=f"{SHEET_NAME}!A1",
        valueInputOption="USER_ENTERED",
        insertDataOption="INSERT_ROWS",
        body={"values": rows},
    ).execute()


def main():
    print("=" * 60)
    print("YouTube Lo-Fi BGM Channel Tracker 起動")
    print(f"実行日時: {datetime.datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    print("=" * 60)

    if not YOUTUBE_API_KEY:
        raise ValueError("環境変数 YOUTUBE_API_KEY が設定されていません")
    if not SPREADSHEET_ID:
        raise ValueError("環境変数 SPREADSHEET_ID が設定されていません")
    if not SERVICE_ACCOUNT_JSON:
        raise ValueError("環境変数 SERVICE_ACCOUNT_JSON が設定されていません")

    youtube = build_youtube()
    sheets_svc = build_sheets()

    # ヘッダー確認
    ensure_sheet_header(sheets_svc)

    # 既存URLを取得（重複防止）
    existing_urls = get_existing_urls(sheets_svc)
    print(f"[INFO] 既存登録チャンネル数: {len(existing_urls)}")

    # チャンネルIDを収集
    all_channel_ids = set()
    for query in SEARCH_QUERIES:
        print(f"[INFO] 検索中: '{query}'")
        ids = search_channels(youtube, query)
        all_channel_ids.update(ids)
        print(f"       → {len(ids)} チャンネル発見（累計: {len(all_channel_ids)}）")

    print(f"\n[INFO] 合計 {len(all_channel_ids)} チャンネルを詳細取得中...")
    channels = get_channel_details(youtube, list(all_channel_ids))

    today = datetime.date.today().strftime("%Y-%m-%d")
    new_rows = []
    skipped_low_subs = 0
    skipped_duplicate = 0
    unconfirmed_count = 0

    for ch in channels:
        subs = int(ch["statistics"].get("subscriberCount", 0))
        if subs < MIN_SUBSCRIBERS:
            skipped_low_subs += 1
            continue

        ch_id = ch["id"]
        url = f"https://www.youtube.com/channel/{ch_id}"

        if url in existing_urls:
            skipped_duplicate += 1
            continue

        name = ch["snippet"]["title"]
        monthly_videos, avg_views = get_recent_videos(youtube, ch_id)
        monetization = check_monetization(ch)
        summary = summarize_channel(ch)

        if "未確認" in monetization or "要確認" in monetization:
            unconfirmed_count += 1

        row = [
            name,
            subs,
            monthly_videos,
            avg_views,
            summary,
            url,
            monetization,
            today,
        ]
        new_rows.append(row)
        print(f"  ✓ {name} | 登録者:{subs:,} | 月間:{monthly_videos}本 | 平均:{avg_views:,}再生")

    print(f"\n[INFO] 追記対象: {len(new_rows)} チャンネル")
    print(f"[INFO] スキップ（登録者不足）: {skipped_low_subs}")
    print(f"[INFO] スキップ（重複）: {skipped_duplicate}")

    if new_rows:
        append_rows(sheets_svc, new_rows)
        print(f"[INFO] Google Sheetsへの書き込み完了")

    print("\n" + "=" * 60)
    print("実行サマリー")
    print(f"  新規追記チャンネル数 : {len(new_rows)}")
    print(f"  収益化「未確認」     : {unconfirmed_count}")
    print(f"  スキップ（重複）     : {skipped_duplicate}")
    print(f"  スキップ（登録者不足）: {skipped_low_subs}")
    print("=" * 60)


if __name__ == "__main__":
    main()
