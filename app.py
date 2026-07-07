#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
app.py
유튜브 페인포인트 수집 & 조회 웹 대시보드 (Streamlit) — 개인 테스트 모드.

키 처리:
  API 키를 화면에서 입력받지 않고, 서버 설정에서 읽음.
    - 로컬 실행: 같은 폴더의 .env 의 YOUTUBE_API_KEY
    - Streamlit Cloud: 앱 Secrets 의 YOUTUBE_API_KEY
  ⚠️ 내 키가 서버에 심기므로, 앱은 반드시 비공개(로그인 필요)로 유지할 것.
     (공개하면 접속자 누구나 내 할당량을 소모함)

로컬 실행:
  pip install -r requirements.txt
  streamlit run app.py

수집 로직은 needfinder_youtube.py 를 그대로 재사용합니다.
"""

import os
from datetime import datetime

import pandas as pd
import requests
import streamlit as st

import needfinder_youtube as nf  # 검증된 수집 로직 재사용

CSV_COLS = ["source", "video_id", "video_title", "comment_id",
            "author", "text", "like_count", "published_at",
            "matched_signals", "query", "collected_at"]


def get_api_key():
    """서버 설정에서 키를 읽음: Streamlit Cloud면 secrets, 로컬이면 .env."""
    try:
        if "YOUTUBE_API_KEY" in st.secrets:
            return st.secrets["YOUTUBE_API_KEY"]
    except Exception:
        pass  # secrets.toml 자체가 없는 로컬 환경
    # needfinder_youtube 가 import 시 .env 를 이미 로드해 둠
    return os.getenv("YOUTUBE_API_KEY", "")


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

# ---- 사이드바: 수집 컨트롤 (키는 서버 설정에서 로드, 화면엔 노출 안 함) ----
api_key = get_api_key()

with st.sidebar:
    if api_key:
        st.caption("🔑 API 키 연결됨 (서버 설정)")
    else:
        st.error("API 키가 설정돼 있지 않습니다. 로컬은 .env, "
                 "Streamlit Cloud는 Secrets 에 YOUTUBE_API_KEY 를 넣으세요.")

    st.header("수집하기")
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
