#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
app.py
유튜브 페인포인트 수집 & 조회 웹 대시보드 (Streamlit) — BYOK 버전.

BYOK(Bring Your Own Key):
  유저가 자기 YouTube Data API 키를 직접 입력 → 그 키(=그 유저의 할당량)로 수집.
  키와 결과는 서버에 저장하지 않음 — 브라우저 세션 안에서만 유지되고,
  새로고침/종료하면 사라짐. (필요하면 CSV로 내려받기)

로컬 실행:
  pip install -r requirements.txt
  streamlit run app.py

수집 로직은 needfinder_youtube.py 를 그대로 재사용합니다.
"""

from datetime import datetime
from pathlib import Path

import pandas as pd
import requests
import streamlit as st

import needfinder_youtube as nf  # 검증된 수집 로직 재사용

CSV_COLS = ["source", "video_id", "video_title", "comment_id",
            "author", "text", "like_count", "published_at",
            "matched_signals", "query", "collected_at"]


# ─────────────────────────────────────────────────────────────
# 수집 — needfinder_youtube 의 함수를 재사용, 키는 인자로 주입
# ─────────────────────────────────────────────────────────────

def collect(queries, max_videos, max_pages, key):
    """키워드 목록으로 수집해 페인포인트 행 리스트를 반환. 키는 저장 안 함."""
    nf.API_KEY = key  # 유저가 입력한 키를 런타임에만 주입 (디스크·전역 저장 없음)
    now = f"{datetime.now():%Y-%m-%d %H:%M}"
    rows = []
    seen = set()

    bar = st.progress(0.0, text="수집 준비 중…")
    for i, q in enumerate(queries):
        bar.progress(i / len(queries), text=f"🔍 검색: {q}")
        try:
            videos = nf.search_videos(q, max_videos)
        except nf.QuotaExceeded:
            st.warning("⚠️ 이 키의 검색 할당량이 소진됐습니다 — 지금까지 모은 것만 반영합니다.")
            break

        for video_id, title in videos:
            if video_id in seen:
                continue
            seen.add(video_id)
            try:
                comments = nf.get_comments(video_id, max_pages)
            except nf.QuotaExceeded:
                st.warning("⚠️ 할당량 소진 — 지금까지 모은 것만 반영합니다.")
                bar.empty()
                return rows

            for c in comments:
                sigs = nf.matched_signals(c["text"])
                if not sigs:
                    continue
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
                    "query": q,
                    "collected_at": now,
                })
    bar.empty()
    return rows


def signal_frequency(df):
    """matched_signals를 신호어 단위로 펼쳐 빈도 Series 반환."""
    if df.empty:
        return pd.Series(dtype=int)
    s = df["matched_signals"].dropna().str.split(", ").explode().str.strip()
    s = s[s != ""]
    return s.value_counts()


# ─────────────────────────────────────────────────────────────
# 화면
# ─────────────────────────────────────────────────────────────

st.set_page_config(page_title="니즈파인더", page_icon="🔍", layout="wide")
st.title("🔍 니즈파인더 — 유튜브 페인포인트 수집기")

# 세션 데이터 초기화 (유저별로 격리됨, 서버에 저장 안 됨)
if "data" not in st.session_state:
    st.session_state["data"] = pd.DataFrame(columns=CSV_COLS)

# ---- 사이드바: 내 키 입력 + 수집 컨트롤 ----
with st.sidebar:
    st.header("① 내 API 키")
    st.caption("🔒 입력한 키는 **저장되지 않습니다.** 이 브라우저 세션에서만 쓰이고, "
               "새로고침하면 다시 입력해야 합니다.")
    api_key = st.text_input("YouTube Data API 키", type="password",
                            placeholder="AIza...")

    with st.expander("❓ API 키 발급 방법"):
        st.markdown(
            "1. [Google Cloud Console](https://console.cloud.google.com) 접속\n"
            "2. 새 프로젝트 생성\n"
            "3. `API 및 서비스 → 라이브러리`에서 **YouTube Data API v3** 검색 → **사용** 클릭\n"
            "4. `사용자 인증 정보 → + 사용자 인증 정보 만들기 → API 키`\n"
            "5. 생성된 `AIza...` 키를 위에 붙여넣기\n\n"
            "무료 할당량은 **하루 10,000 유닛**(검색 약 100회)입니다."
        )

    st.header("② 수집하기")
    default_q = "\n".join(nf.QUERIES)
    query_text = st.text_area("검색 키워드 (한 줄에 하나씩)", value=default_q,
                              height=120)
    max_videos = st.slider("키워드당 영상 수", 1, 50, nf.MAX_VIDEOS_PER_QUERY)
    max_pages = st.slider("영상당 댓글 페이지 (100개/페이지)", 1, 10,
                          nf.MAX_COMMENT_PAGES)

    queries = [q.strip() for q in query_text.splitlines() if q.strip()]
    est = len(queries) * 100  # 검색은 키워드당 약 100유닛
    st.caption(f"예상 검색 할당량 소모: 약 {est} 유닛 (내 하루 한도 10,000)")

    if st.button("🚀 수집 시작", type="primary", disabled=not api_key):
        if not queries:
            st.warning("키워드를 최소 1개 입력하세요.")
        else:
            try:
                with st.spinner("수집 중… (키워드 수에 따라 수십 초 걸립니다)"):
                    new_rows = collect(queries, max_videos, max_pages, api_key)
                new_df = pd.DataFrame(new_rows, columns=CSV_COLS)
                # 이번 세션에 이미 모은 것과 합치고 중복 댓글 제거
                merged = pd.concat([st.session_state["data"], new_df],
                                   ignore_index=True)
                merged = merged.drop_duplicates(subset=["comment_id"],
                                                keep="last")
                st.session_state["data"] = merged
                st.success(f"✅ 신규 {len(new_df)}건 수집 (세션 누적 {len(merged)}건)")
            except requests.HTTPError as e:
                # 잘못된 키 등 → 앱이 죽지 않게 친절한 메시지로 처리
                st.error(f"API 요청 실패: 키가 올바른지, YouTube Data API가 "
                         f"활성화됐는지 확인하세요.\n\n({e})")
            except Exception as e:
                st.error(f"수집 중 오류가 발생했습니다: {e}")

# ---- 본문: 조회 대시보드 (세션 데이터 기준) ----
df = st.session_state["data"]

if df.empty:
    st.info("👈 왼쪽에 API 키와 키워드를 넣고 **수집 시작**을 누르면 결과가 여기 표시됩니다.")
    st.stop()

# 상단 요약 지표
c1, c2, c3 = st.columns(3)
c1.metric("총 페인포인트 댓글", f"{len(df):,}건")
c2.metric("수집한 키워드 수", df["query"].nunique())
c3.metric("영상 수", df["video_id"].nunique())

st.divider()

# 필터
fcol1, fcol2 = st.columns(2)
sel_q = fcol1.multiselect("키워드 필터", sorted(df["query"].dropna().unique()))
all_signals = sorted(signal_frequency(df).index.tolist())
sel_sig = fcol2.multiselect("신호어 필터", all_signals)

view = df.copy()
if sel_q:
    view = view[view["query"].isin(sel_q)]
if sel_sig:
    pattern = "|".join(sel_sig)  # 선택한 신호어 중 하나라도 포함된 댓글만
    view = view[view["matched_signals"].str.contains(pattern, na=False)]

# 신호어 빈도 차트
st.subheader("📊 신호어 빈도")
freq = signal_frequency(view)
if not freq.empty:
    st.bar_chart(freq.head(20))

# 댓글 표
st.subheader(f"📝 페인포인트 댓글 ({len(view):,}건)")
st.dataframe(
    view[["query", "matched_signals", "text", "like_count",
          "video_title", "published_at"]],
    use_container_width=True, hide_index=True,
)

# 다운로드 (세션 데이터를 유저가 직접 보관)
st.download_button(
    "⬇️ 현재 화면 CSV 다운로드",
    view.to_csv(index=False).encode("utf-8-sig"),
    file_name=f"needfinder_{datetime.now():%Y%m%d_%H%M}.csv",
    mime="text/csv",
)
