# 니즈파인더 (needfinder)

유튜브 영상 댓글에서 **페인포인트(불편·불만·니즈) 신호어**를 수집·분석하는 도구.

## 웹 대시보드 (BYOK)

`app.py`는 Streamlit 웹 앱입니다. **BYOK(Bring Your Own Key)** 방식 —
사용자가 자신의 YouTube Data API 키를 직접 입력하면, 그 키로 수집합니다.
**키와 수집 결과는 서버에 저장되지 않으며**, 브라우저 세션에서만 유지됩니다.

```bash
pip install -r requirements.txt
streamlit run app.py
```

### API 키 발급 방법
1. [Google Cloud Console](https://console.cloud.google.com)에서 새 프로젝트 생성
2. `API 및 서비스 → 라이브러리`에서 **YouTube Data API v3** 검색 → 사용 설정
3. `사용자 인증 정보 → API 키` 생성
4. 발급된 `AIza...` 키를 앱 사이드바에 입력

무료 할당량은 하루 10,000 유닛(검색 약 100회)입니다.

## CLI 도구

- `needfinder_youtube.py` — 키워드로 영상 검색 → 댓글 수집 → 신호어 필터 → CSV 저장.
  키는 `.env`의 `YOUTUBE_API_KEY`로 설정 (`.env.example` 참고).
- `needfinder_merge.py` — 여러 번 수집한 CSV를 합쳐 신호어 빈도를 집계.

```bash
cp .env.example .env   # .env 에 실제 키 입력
python needfinder_youtube.py
python needfinder_merge.py
```
