#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
needfinder_youtube.py
유튜브 영상 댓글에서 페인 포인트(불편/불만/니즈)를 수집하는 스크립트.

동작:
  1) 키워드로 영상 검색 (search.list, 검색 버킷 하루 ~100회 제한)
  2) 각 영상의 댓글 수집 (commentThreads.list, 1 unit/100개)
  3) 페인 포인트 신호어가 들어간 댓글만 필터
  4) CSV로 저장 (needfinder_merge.py로 여러 실행분을 합쳐 빈도 집계 가능)

사용법:
  pip install requests python-dotenv
  같은 폴더에 .env 파일을 만들고 아래 한 줄을 넣으세요:
      YOUTUBE_API_KEY=발급받은_API_키
  python needfinder_youtube.py

주의:
  - search는 아껴 쓸 것 (하루 ~100회). 키워드당 1~2회면 충분.
  - 댓글 수집은 저렴하니 영상 수를 늘려서 커버리지를 확보하는 게 유리.
"""

import csv
import os
import time
import requests
from datetime import datetime
from pathlib import Path
from dotenv import load_dotenv

# ─────────────────────────────────────────────────────────────
# 1. 설정 — 여기만 수정하면 됩니다
# ─────────────────────────────────────────────────────────────

# 이 스크립트와 같은 폴더의 .env를 읽음 (다른 경로에서 실행해도 안전)
load_dotenv(Path(__file__).with_name(".env"))
API_KEY = os.getenv("YOUTUBE_API_KEY", "")

# 검색할 키워드 목록 (각 키워드당 search.list 1회 = 검색버킷 1 소모)
QUERIES = [
    "압축팩 후기",
    "이불 압축팩 단점",
    "옷 정리 수납 불편",
]

MAX_VIDEOS_PER_QUERY = 15   # 키워드당 가져올 영상 수 (최대 50)
MAX_COMMENT_PAGES = 3       # 영상당 댓글 페이지 수 (1페이지=댓글 100개=1 unit)
RELEVANCE_LANGUAGE = "ko"   # 한국어 우선. 영어면 "en", 전체면 None
OUTPUT_CSV = f"youtube_painpoints_{datetime.now():%Y%m%d_%H%M}.csv"

# 페인 포인트 신호어 — 이게 들어간 댓글만 수집됨. 도메인에 맞게 자유롭게 추가하세요.
# 주의: 부분 문자열 매칭이라 짧고 흔한 단어(너무/왜/문제 등)는 긍정문까지 잡는 오탐이 큼.
#       압축팩/수납 도메인 기준으로 오탐 유발 단어는 빼고, 실제 불만 신호 위주로 구성함.
PAIN_SIGNALS = [
    # 한국어 — 일반 불만/부정
    "짜증", "불편", "실망", "별로", "아쉽", "고장", "환불", "후회",
    "최악", "힘들", "어렵", "불량", "비추", "구매 후회",
    # 한국어 — 압축팩/수납 도메인 특화 (실제 리뷰에서 반복되는 불만)
    "바람 빠", "바람이 빠", "부풀", "새는", "새어", "찢어", "터졌", "터짐",
    "터져", "냄새", "곰팡이", "지퍼", "밸브", "펌프", "부피",
    "자리 차지", "공간 차지", "무거워", "안 들어가",
    # 한국어 — 니즈/질문 신호
    "찾고", "추천 좀", "없을까", "방법 없",
    # 영어
    "hate", "annoying", "problem", "broken", "disappointed",
    "frustrating", "doesn't work", "does not work", "refund", "waste",
    "terrible", "issue", "anyone know", "how do i", "struggle",
]

# ─────────────────────────────────────────────────────────────
# 2. API 엔드포인트
# ─────────────────────────────────────────────────────────────

SEARCH_URL = "https://www.googleapis.com/youtube/v3/search"
COMMENTS_URL = "https://www.googleapis.com/youtube/v3/commentThreads"


class QuotaExceeded(Exception):
    """하루 할당량 소진 — 태평양시간 자정에 리셋됨."""
    pass


def _get(url, params):
    """공통 GET. quota 초과와 일반 에러를 구분해서 처리."""
    params = dict(params)
    params["key"] = API_KEY
    r = requests.get(url, params=params, timeout=20)

    if r.status_code == 403:
        reason = ""
        try:
            reason = r.json()["error"]["errors"][0].get("reason", "")
        except Exception:
            pass
        if reason == "quotaExceeded":
            raise QuotaExceeded()
        if reason == "commentsDisabled":
            return None  # 이 영상은 댓글이 꺼져 있음 → 건너뜀
        # 그 외 403 (키 제한 잘못됨 등)
        raise RuntimeError(f"403 에러 (reason={reason}): {r.text[:300]}")

    if r.status_code == 429:
        # 분당 속도 제한 → 잠깐 쉬고 재시도
        time.sleep(5)
        return _get(url, params)

    r.raise_for_status()
    return r.json()


def search_videos(query, max_results):
    """키워드로 영상을 검색해 (video_id, title) 리스트 반환."""
    data = _get(SEARCH_URL, {
        "part": "snippet",
        "q": query,
        "type": "video",
        "maxResults": min(max_results, 50),
        "order": "relevance",
        "relevanceLanguage": RELEVANCE_LANGUAGE,
    })
    videos = []
    for item in data.get("items", []):
        videos.append((
            item["id"]["videoId"],
            item["snippet"]["title"],
        ))
    return videos


def get_comments(video_id, max_pages):
    """한 영상의 댓글을 max_pages만큼 수집. commentsDisabled면 빈 리스트."""
    comments = []
    page_token = None
    for _ in range(max_pages):
        params = {
            "part": "snippet",
            "videoId": video_id,
            "maxResults": 100,
            "order": "relevance",
            "textFormat": "plainText",
        }
        if page_token:
            params["pageToken"] = page_token

        data = _get(COMMENTS_URL, params)
        if data is None:      # 댓글 꺼진 영상
            break

        for item in data.get("items", []):
            top = item["snippet"]["topLevelComment"]["snippet"]
            comments.append({
                "comment_id": item["id"],
                "author": top.get("authorDisplayName", ""),
                "text": top.get("textDisplay", ""),
                "like_count": top.get("likeCount", 0),
                "published_at": top.get("publishedAt", ""),
            })

        page_token = data.get("nextPageToken")
        if not page_token:
            break
    return comments


def matched_signals(text):
    """댓글에 포함된 신호어 목록 반환 (없으면 빈 리스트)."""
    low = text.lower()
    return [s for s in PAIN_SIGNALS if s.lower() in low]


# ─────────────────────────────────────────────────────────────
# 3. 메인
# ─────────────────────────────────────────────────────────────

def main():
    if not API_KEY:
        print("❌ .env 파일에 YOUTUBE_API_KEY를 설정해주세요.")
        return

    rows = []
    seen_video_ids = set()

    try:
        for query in QUERIES:
            print(f"\n🔍 검색: {query}")
            try:
                videos = search_videos(query, MAX_VIDEOS_PER_QUERY)
            except QuotaExceeded:
                print("⚠️ 검색 할당량 소진. 지금까지 모은 것만 저장합니다.")
                break

            for video_id, title in videos:
                if video_id in seen_video_ids:
                    continue
                seen_video_ids.add(video_id)

                comments = get_comments(video_id, MAX_COMMENT_PAGES)
                hits = 0
                for c in comments:
                    sigs = matched_signals(c["text"])
                    if not sigs:
                        continue
                    hits += 1
                    rows.append({
                        "source": "youtube",
                        "video_id": video_id,
                        "video_title": title,
                        "comment_id": c["comment_id"],
                        "author": c["author"],
                        "text": c["text"].replace("\n", " ").strip(),
                        "like_count": c["like_count"],
                        "published_at": c["published_at"],
                        "matched_signals": ", ".join(sigs),
                    })
                print(f"   • {title[:40]:<40} 페인포인트 {hits}건")
                time.sleep(0.2)  # 예의상 살짝 쉼

    except QuotaExceeded:
        print("⚠️ 할당량 소진. 지금까지 모은 것만 저장합니다.")

    # CSV 저장
    fields = ["source", "video_id", "video_title", "comment_id",
              "author", "text", "like_count", "published_at", "matched_signals"]
    with open(OUTPUT_CSV, "w", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(f, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)

    # 신호어별 빈도 요약 (어떤 불만이 많은지 한눈에)
    freq = {}
    for row in rows:
        for s in row["matched_signals"].split(", "):
            freq[s] = freq.get(s, 0) + 1
    top = sorted(freq.items(), key=lambda x: -x[1])[:15]

    print(f"\n✅ 완료: 페인포인트 댓글 {len(rows)}건 → {OUTPUT_CSV}")
    print("\n📊 신호어 빈도 TOP:")
    for sig, cnt in top:
        print(f"   {cnt:>4}  {sig}")


if __name__ == "__main__":
    main()
