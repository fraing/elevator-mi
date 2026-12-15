# 시도 경계 (V0.9 Regional Analysis)

- 파일: `kor_adm1_ne10m.geojson` (약 80 KB, 17개 피처)
- 원천: Natural Earth 1:10m Admin 1 – States, Provinces
  - 저장소 https://github.com/nvkelso/natural-earth-vector (커밋 `ca96624a56bd078437bca8184e78163e5039ad19`)
  - 파일 `geojson/ne_10m_admin_1_states_provinces.geojson`, sha256 `22d0e3ad85eb3e27f17cabf8ba2d50e554fbc27a87796ff891d958185da62fb5`
  - 추출: `adm0_a3 = KOR` 17개 피처. 좌표 소수 3자리(약 100 m) 반올림·연속 중복점 제거, Polygon → MultiPolygon
- 라이선스: Public Domain — https://www.naturalearthdata.com/about/terms-of-use/
  ("Made with Natural Earth" 표기는 의무가 아니지만 화면 하단에 출처를 남긴다)
- GPT 정의서가 추천한 geoBoundaries gbOpen KOR ADM1 단순화본은 같은 Natural Earth 원천의 파생본이다. 이 작업 환경에서 geoboundaries.org 접속이 막혀 Natural Earth 원본을 직접 썼다.
- 통계 시각화용 경계다. 최신 고시 행정경계와 차이가 있을 수 있다(확인 필요).
- 시도 매핑은 `config/region_standard.csv`, 빌드 시 `scripts/region_geo.py`가 검증해 HTML에 넣는다. 전남광주(2026-07-01 통합)는 KR-29 + KR-46 도형을 한 피처로 합친다.
