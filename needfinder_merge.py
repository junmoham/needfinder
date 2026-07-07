#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
needfinder_merge.py
여러 번 나눠 실행한 유튜브 수집 결과 CSV를 하나로 합치고, 페인포인트 신호어 빈도를 집계하는 스크립트.

전제:
  - 같은 폴더에 needfinder_youtube.py 가 만든 youtube_painpoints_*.csv 파일이 있음.
    (키워드 세션을 여러 번 나눠 돌렸다면 파일이 여러 개 생김 → 그걸 다 합침)
  - CSV는 최소한 아래 2개 컬럼을 가지고 있어야 함:
        text              (댓글 본문)
        matched_signals   (걸린 신호어를 ", "로 이어붙인 문자열)

사용법:
  pip install pandas
  python needfinder_merge.py

산출물(같은 폴더):
  merged_painpoints_YYYYMMDD_HHMM.csv   → 실행분들을 그대로 합친 통합본
  signal_frequency_YYYYMMDD_HHMM.csv    → 신호어별 빈도 집계
"""

import sys
from datetime import datetime
from pathlib import Path

import pandas as pd

# ─────────────────────────────────────────────────────────────
# 1. 설정
# ─────────────────────────────────────────────────────────────

HERE = Path(__file__).parent

INPUT_PATTERN = "youtube_painpoints_*.csv"

# 집계에 반드시 필요한 컬럼
REQUIRED_COLS = ["text", "matched_signals"]

STAMP = f"{datetime.now():%Y%m%d_%H%M}"
MERGED_CSV = HERE / f"merged_painpoints_{STAMP}.csv"
FREQ_CSV = HERE / f"signal_frequency_{STAMP}.csv"


# ─────────────────────────────────────────────────────────────
# 2. CSV 읽어서 합치기
# ─────────────────────────────────────────────────────────────

def load_all():
    """패턴에 맞는 CSV를 모두 읽어 하나의 DataFrame으로 합쳐 반환."""
    files = sorted(HERE.glob(INPUT_PATTERN))
    if not files:
        print("❌ 합칠 CSV가 없습니다. 먼저 needfinder_youtube.py 를 실행하세요.")
        print(f"   찾는 패턴: {INPUT_PATTERN}")
        sys.exit(1)

    frames = []
    for f in files:
        df = pd.read_csv(f)
        # 어느 파일에서 왔는지 추적용 컬럼 (디버깅에 유용)
        df["_source_file"] = f.name
        frames.append(df)
        print(f"   • {f.name}: {len(df)}행")

    merged = pd.concat(frames, ignore_index=True, sort=False)

    # 같은 댓글이 여러 검색에 걸려 중복될 수 있으니 comment_id 기준으로 제거
    if "comment_id" in merged.columns:
        before = len(merged)
        merged = merged.drop_duplicates(subset=["comment_id"])
        if before != len(merged):
            print(f"   (중복 댓글 {before - len(merged)}건 제거)")

    missing = [c for c in REQUIRED_COLS if c not in merged.columns]
    if missing:
        print(f"❌ 필수 컬럼이 없습니다: {missing}")
        print(f"   실제 컬럼: {list(merged.columns)}")
        sys.exit(1)

    return merged


# ─────────────────────────────────────────────────────────────
# 3. 신호어 빈도 집계
# ─────────────────────────────────────────────────────────────

def build_frequency(merged):
    """matched_signals를 신호어 단위로 펼쳐 빈도 표(Series)를 만든다."""
    # 신호어가 비어 있는 행은 제외하고, "불편, 새는" → ["불편", "새는"] 로 펼침
    signals = (
        merged["matched_signals"].dropna()
        .str.split(", ").explode().str.strip()
    )
    signals = signals[signals != ""]
    return signals.value_counts()


def main():
    print("🔗 유튜브 수집분 병합 중…")
    merged = load_all()

    merged.to_csv(MERGED_CSV, index=False, encoding="utf-8-sig")
    print(f"\n✅ 통합본 저장: {MERGED_CSV.name} (총 {len(merged)}행)")

    freq = build_frequency(merged)
    freq.to_csv(FREQ_CSV, encoding="utf-8-sig", header=["count"])
    print(f"✅ 신호어 빈도 저장: {FREQ_CSV.name}")

    print("\n📊 신호어 빈도 TOP 20:")
    for sig, cnt in freq.head(20).items():
        print(f"   {cnt:>4}  {sig}")


if __name__ == "__main__":
    main()
