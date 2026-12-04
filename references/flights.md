# 한국 출발 항공권 최저가 비교

검색 담당 Codex가 네이버 항공권·Google Flights·항공사/OTA의 공개 화면에서 후보와 판매처 표시가를 직접 찾고, 관측값을 입력해 이 기능으로 비교한다. 사용자는 여행 조건만 제시하면 되며 직접 검색하거나 가격을 수집할 필요가 없다. 허용된 공개 검색 경로에 접근할 수 없으면 다른 공개 경로를 확인하고, 계속 확인되지 않는 값은 미확인으로 보고한다. 예약·결제·가격 보장은 하지 않는다.

## 실제 공개 검색 smoke test

2026-12-05에 `인천 오사카 항공권`을 Google 공개 검색과 네이버 항공 검색에서 확인했다. Google 검색은 Google Flights 진입 페이지를 반환했고, 네이버 `where=airflight` 공개 검색 화면에는 Trip.com과 Skyscanner 판매 후보 링크가 노출됐다. 이 확인은 결과 후보와 링크가 공개 검색 UI에서 보인다는 smoke test다. 특정 날짜·인원·수하물로 검색한 확정 견적, 최저가 정확성, 로그인 뒤 가격, 판매처 결제 단계의 재확인은 수행하지 않았다.

Google Flights 도움말은 항공사·OTA 등 300여 파트너의 제안을 표시하고 선택 뒤 판매처로 이동한다고 설명한다. 네이버 검색 화면의 OTA/광고 링크도 예약 후보의 출발점일 뿐, 네이버 표시가나 광고 문구를 최종 결제 총액으로 보지 않는다. 이 smoke test에서 확인한 외부 판매처로 이동하는 링크도 결제나 예약을 완료하는 데까지 사용하지 않았다.

## 검색·판매 경로와 접근 경계

1. 빠른 탐색은 한국 출발/도착 공항, 날짜, 성인 인원만으로 시작할 수 있다. 성인 정확한 나이·결제수단·수하물 세부값은 링크를 받기 위해 요구하지 않는다. 왕복과 편도는 별도 검색이다.
2. 검색 시작점: 조건이 적용된 경우 [네이버 항공권 공개 결과](https://flight.naver.com/flights/international/ICN:airport-KIX:airport-20261210?adult=1&isDirect=false&fareType=Y), [Google Flights](https://www.google.com/travel/flights?hl=ko), [대한항공 공식 항공권 검색](https://www.koreanair.com/flights/ko-kr/). 검색 담당 Codex가 공개 UI에서 조건을 적용하고, 공개 검색 결과는 후보 탐색용으로 기록한다.
3. 후보의 운영 항공사, 편명, 각 구간 현지 출·도착시각과 시간대, 경유 공항, 자가환승 여부, 운임 종류를 기록한다. 인근 공항과 다른 날짜에서 나온 결과는 독립 비교군으로 둔다.
4. Google/Naver에서 후보를 발견하면 원래 검색 결과의 판매처 링크를 연다. 항공사 직접 판매와 OTA 판매는 서로 다른 판매 조건으로 기록한다. 사이트를 열거나 오퍼를 조회하는 것까지만 한다. 예약/발권 버튼, 결제 화면 제출, 개인정보·여권 입력은 이 CLI의 동작 범위가 아니다.
5. 판매처에서 같은 승객·수하물·결제수단으로 최종 금액과 운임 규정을 다시 표시한 때에만 `reconfirmed` 관측으로 저장한다. 재확인 가격도 판매처가 주문을 받아들이기 전의 가격 보장이나 예약 확정은 아니다.

검색 담당 Codex는 설치된 브라우저 도구로 공개 화면을 조회하고 후보/판매처에서 보이는 값만 JSON 관측으로 입력한다. Ego/browser나 제3자 API로 로그인·CAPTCHA·인증을 넘기지 않는다. 비공개/세션 전용 엔드포인트를 역공학하지 않고, 사이트 HTML을 긁거나 호출 제한을 우회하지 않는다. 비교 CLI 자체는 오프라인 계산기이며 end user에게 값 수집을 요구하지 않는다.

## 같은 조건과 총액

빠른 탐색 링크와 조건 확정 총액 비교는 구분한다. 총액 비교 키에는 출발/도착 공항, 각 여행 날짜(왕복 여부 포함), 승객 수와 구분, 필요한 소아/유아 나이, 객실, 수하물의 인당 수량과 각 가방 무게, 결제수단, 표시 통화, IANA 시간대, 공항 범위, 추가 검색 제약이 있어야 한다. 성인의 정확한 나이는 요청하지 않으며, 입력돼도 비교 키에서 무시한다. 필요한 조건이 빠진 총액은 `unrankable`이다. 날짜가 바뀌거나 주변 공항을 허용한 결과는 다른 키가 되어 서로의 최저가로 섞이지 않는다.

관측에는 `total_amount` 하나만 입력하며 이는 전체 승객의 요청 수하물과 선택 결제수단 수수료를 포함한 총액이어야 한다. 검색의 수하물 조건에는 `per_passenger: true`, `cabin_pieces`, `cabin_weight_kg_per_piece`, `checked_pieces`, `checked_weight_kg_per_piece`를 명시한다. 가방이 0개면 무게는 생략할 수 있다. 관측의 수하물 상태와 결제 수수료 상태는 각각 `included`, `added`, `unknown`이다. 미포함 비용이 총액에 반영됐는지, 결제수단, 인당 수하물 무게, 자가환승 여부 중 하나라도 확인되지 않으면 순위에서 빼고 `unrankable`로 반환한다. `self_transfer`에는 `true`/`false` JSON boolean만 유효하다. 정수 0/1은 받지 않는다. 알 수 없는 비용을 0원으로 보정하지 않는다. 총액의 통화는 검색에서 요청한 ISO 4217 통화와 같아야 한다. 환산 환율을 사용해 다른 통화 가격을 섞지 않는다.

가격 시점도 별도 비교군이다.

- `cached`: 과거 저장 또는 공급자 캐시 가격
- `displayed`: 현재 검색 결과/판매 제안 화면에 표시된 가격
- `reconfirmed`: 후보를 판매처에서 다시 조회한 가격; 예약을 의미하지 않음

서로 다른 시점의 가격은 한 최저가로 섞지 않는다. 동일 검색·시점·수하물/결제 조건·자가환승 상태인 관측끼리만 비교하며, 동률이면 모두 돌려준다. 검색한 결과가 없다는 것은 해당 조건의 항공편이 존재하지 않는다는 증거가 아니다.

## CLI

Python 3.10+ 표준 라이브러리만 쓴다. 프로젝트 루트(`adaptive-search`)에서 명령을 실행한다.

```powershell
python scripts/flights.py links search.json
python scripts/flights.py compare observations.json
python scripts/flights.py compare observations.json --mode displayed
python -m unittest discover -s tests -p "test_flights.py"
```

`links`는 공항·날짜·성인 인원만으로도 실행할 수 있는 빠른 탐색 링크를 출력한다. 네이버 공개 경로에는 정확 공항·날짜·성인 수를 인코딩한다. 소아/유아 수와 나이, 주변 공항, 비이코노미 좌석처럼 경로에 적용됐다고 검증하지 않은 조건은 미적용 목록에 표시하며, 검색 담당 Codex는 표시 조건을 화면에서 완료하기 전 해당 가격을 비교 입력에 넣지 않는다. 주변 공항을 쓰거나 성인 수가 없으면 네이버 홈 링크로 강등한다. 수하물과 결제는 빠른 탐색 링크에서 지정하지 않으며 별도 확정 대상이다. 시험한 Google Flights `#flt` URL 조각은 실제 조건을 반영하지 않아 조건 딥링크로 가장하지 않고 홈 링크와 미적용 조건을 출력한다. 대화 중 검색 담당 Codex가 공개 링크에서 실제 검색해 관측 JSON을 작성하고, `compare --mode displayed`는 동일 조건·결제 자격·자가환승 상태의 현재 화면가를 순위화한다. `compare` 기본값과 `--mode total`은 모든 수하물/결제 조건이 확인된 총액만 순위화한다.

### 입력 예시

`search.json`:

```json
{
  "origin": "ICN",
  "destination": "KIX",
  "departure_date": "2027-04-14",
  "return_date": "2027-04-18",
  "passengers": [{"type": "adult"}, {"type": "child", "age": 8}],
  "cabin": "economy",
  "baggage": {
    "per_passenger": true, "cabin_pieces": 1, "cabin_weight_kg_per_piece": 10,
    "checked_pieces": 1, "checked_weight_kg_per_piece": 23
  },
  "payment_method": "visa_credit",
  "currency": "KRW",
  "timezone": "Asia/Seoul",
  "airport_scope": "exact",
  "included_airports": ["ICN", "KIX"]
}
```

`observations.json`은 최상위 `observations` 배열을 사용한다. 아래 레코드에 다른 판매처 관측을 추가한다.

```json
{
  "observations": [{
    "source": "항공사 직접 판매",
    "candidate_url": "https://www.google.com/travel/flights?hl=ko",
    "seller_url": "https://www.koreanair.com/flights/ko-kr/",
    "observed_at": "2026-12-05T09:30:00+09:00",
    "price_state": "displayed",
    "search": {
      "origin": "ICN", "destination": "KIX",
      "departure_date": "2027-04-14", "return_date": "2027-04-18",
      "passengers": [{"type": "adult"}, {"type": "child", "age": 8}],
      "cabin": "economy",
      "baggage": {
        "per_passenger": true, "cabin_pieces": 1, "cabin_weight_kg_per_piece": 10,
        "checked_pieces": 1, "checked_weight_kg_per_piece": 23
      },
      "payment_method": "visa_credit", "currency": "KRW", "timezone": "Asia/Seoul",
      "airport_scope": "exact", "included_airports": ["ICN", "KIX"]
    },
    "currency": "KRW", "total_amount": "410000",
    "total_covers_search_conditions": true,
    "baggage_state": "included", "payment_fee_state": "included",
    "self_transfer": false,
    "itinerary": {"outbound_segments": 1, "inbound_segments": 1}
  }]
}
```

예시는 입력 형식만 보인다. 실제 가격·판매 재고가 아니다. 기본 탐색 예시는 `passengers: [{"type":"adult"}]`만 지정해 성인 정확한 나이, 수하물, 결제수단 없이 `links`를 실행한다. 그 입력을 기본 `compare`에 재사용하면 조건 확정 총액을 만들 수 없으므로 `unrankable`이 정상이다. README에 연결할 때 표시가와 확정 총액 명령을 분리해 안내한다.

### 공개 검색에서 확보한 실표시가 smoke test

2026-12-05 네이버 항공권 공개 결과를 **ICN→KIX, 2026-12-10 편도, 성인 1명, 일반석, KRW**로 조회했다. 동일 검색화면에서 아래 두 후보가 `성인/모든 결제수단`, 직항으로 표시됐다.

| 운항사/표시 출발→도착 (현지시각) | 화면 표시가 | 조건 |
|---|---:|---|
| 에어부산 15:05 ICN → 17:00 KIX | 166,348원부터 | 직항, 1시간 55분, 모든 결제수단 |
| 제주항공 08:05 ICN → 09:50 KIX | 175,802원부터 | 직항, 1시간 45분, 모든 결제수단 |

공개 네이버 [검색 결과 URL](https://flight.naver.com/flights/international/ICN:airport-KIX:airport-20261210?adult=1&isDirect=false&fareType=Y)에서 확인한 **현재 표시 후보**이며, 이 검색 결과의 두 관측으로만 표시가 순위를 매긴다. 화면에는 `원~`로 표시되며, 수하물 허용량/수수료, 좌석 운임 규칙, 판매처 최종가가 확정되지 않았다. 따라서 166,348원은 조건 확정 총액 최저가가 아니다.

운항사 [에어부산 공식 예매 화면](https://www.airbusan.com/web/individual/booking/flightsAvail)에서 같은 ICN→KIX, 2026-12-10 편도, 성인 1명 조건으로 확인한 표시는 BX331 12:40→14:40과 BX373 15:05→17:00에 실속 90,000원, 일반 120,000원이었다. 특가 항목은 마감으로 보였고 화면의 특가 항목 설명은 무료 위탁수하물 미제공이다. 이 표는 운임 선택 화면이라 결제 전 발권 총액·세금/수수료 구성을 확정한 값이 아니며 네이버의 `원~` 표시가와 같은 가격 기준인지 확인하지 못했다. 그래서 90,000원을 네이버 검색 표시가와 한 최저가 그룹으로 섞지 않았다. 추가 승객 개인정보나 결제 정보를 입력하지 않았고, 예약/발권은 진행하지 않았다.

## 데이터 경로 비교

| 경로 | 공개/공식 근거 | 쓸 수 있는 것 | 한계와 이 구현의 경계 |
|---|---|---|---|
| 네이버 항공권 | [공개 항공 검색 UI](https://flight.naver.com/) | 한국어 후보 탐색 및 원래 판매처로 이동 | 이 조사에서 문서화된 공개 항공권 가격 API/SDK를 확인하지 못함. UI 표시를 API로 가장하거나 스크래핑하지 않고, 검색 담당 Codex가 공개 화면에서 실제 확인한 관측만 입력 |
| Google Flights | [Google 여행 도움말](https://support.google.com/travel/answer/2475306?hl=ko) | 항공사/OTA 파트너 결과, 후보 비교 후 판매처 이동 | 공개 개발자용 실시간 항공권 검색 API는 이 범위에서 확인되지 않음. 가격·위탁수하물은 후보/운임에 따라 달라지고 판매처 재확인이 필요 |
| 항공사 직접 판매 | [대한항공 항공권 검색](https://www.koreanair.com/flights/ko-kr/) 및 실제 운항사 사이트 | 직접 판매 운임·운임규정·최종 구매 단계 확인 | 같은 편명이어도 OTA 운임과 수수료/변경조건이 다를 수 있음. 최종 가격 확인을 검색표시가와 구분 |
| Duffel API 및 공식 SDK | [Offer requests](https://duffel.com/docs/api/offer-requests), [offer 재조회/가격](https://duffel.com/docs/api/offers), [공식 Python SDK](https://github.com/duffel/duffel-api-python) | 공급자 오퍼·승객 나이·수하물 데이터, 최신 오퍼 조회와 결제수단별 가격 요청을 애플리케이션에서 구현할 수 있음 | Bearer 인증, 계정·공급자 커버리지·상업 조건 필요. Offer 재조회도 판매 가능성을 보장하지 않음. CLI에서는 호출하지 않고 예약/주문 API를 사용하지 않음 |
| [fast-flights](https://github.com/AWeirdDev/flights) 오픈소스 | [저장소 README](https://github.com/AWeirdDev/flights), [릴리스](https://github.com/AWeirdDev/flights/releases), [공식 이슈 목록](https://github.com/AWeirdDev/flights/issues) | Google Flights 공개 화면을 기준으로 편도/왕복, 성인·소아 인원, 통화, 기내/위탁 가방 수량, 자가환승 숨김, 시간·경유 필터를 입력하고 후보 운임/구간을 정형화하는 Python 라이브러리. 저장소의 현재 태그 v3.1.0은 필터와 타입 개선을 포함 | Google 내부의 base64 Protobuf/페이지 JavaScript·HTML 형태에 의존하는 스크레이퍼다. Google 공개 견적 API/SDK가 아니며 응답 구조 변경 시 파서 회귀가 보고되어 있다. 성인/소아 승객수와 가방 개수는 받지만 인당 가방 무게·실제 결제수단 수수료 반영 총액의 보장을 대신하지 않는다. 유지보수 활동은 보이나 open issue에 Best-flight 파싱, 셀프환승 분류, 날짜/승객 Protobuf 처리 회귀가 있어 자동 최저가 근거의 단일 경로로 채택하지 않음. 이 작업에서는 설치·실행·내부 endpoint 호출을 하지 않음 |
| Amadeus Self-Service | [공식 카탈로그 공지](https://developers.amadeus.com/api-catalog), [공식 FAQ](https://admin.developers.amadeus.com/self-service/apis-docs/guides/developer-guides/faq/) | 과거 Flight Offers Search/Price 흐름을 설명하는 문서 | 카탈로그는 Self-Service 포털이 2026-07-17 종료됐다고 알림. 신규 기능의 실행 가능한 기본 연결점으로 간주하지 않음; 현재 엔터프라이즈 접근은 별도 문의/검증 필요 |
| OpenFlights 오픈 데이터 | [공식 데이터 저장소](https://github.com/jpatokal/openflights/tree/master/data), [데이터 형식·연혁](https://openflights.org/data.php) | 공항/항공사/과거 노선 관계를 정적 샘플이나 코드 표준화에 보조 | 노선 요금·좌석·판매 재고·현재 운항을 주지 않으며 저장소 데이터는 스냅샷, 노선 공급은 2014년 이후 업데이트가 멈춘 자료라고 안내. 가격 검색의 근거로 사용하지 않음 |
| OpenSky | [공식 데이터 범위](https://opensky-network.org/data), [이용 약관](https://opensky-network.org/about/terms-of-use) | ADS-B 위치/항공 교통 연구 | 실시간/과거 위치 데이터이지 가격/상업 일정표가 아님. 운영 API는 서면 라이선스가 필요하다고 명시. 항공권 가격에 사용하지 않음 |

Duffel은 비교 후보 중 활성 문서가 가장 구체적인 오퍼 API지만, 무료·익명·범용 최저가 크롤러는 아니다. Amadeus 링크와 SDK를 고정하기 전에 Self-Service 종료 공지를 확인해야 한다. OpenFlights/OpenSky는 노선 단서나 실제 운임 검색을 대체하지 않는다. Google/Naver 검색 결과를 직접 긁어 가격을 만들지 않고, 첫 공개 링크와 판매처 URL은 출처 정보로 보존한다.

### fast-flights 검토 결과

저장소 README 기준 검색 조건은 노선별 날짜/출발·도착 공항, 성인/소아/유아 인원, 객실, 통화, `max_stops`, 출발/도착 시간창, 최대 운항/경유 시간, 연결공항, carry-on/checked bag 수, 별도발권·자가환승 숨김이다. 코드는 설치하지 않고 README·태그·공개 이슈만 검토했다. GitHub 릴리스에는 v3.1.0이 보이고 2026년 중 필터/typing 변경이 있어 프로젝트가 방치됐다고 볼 근거는 없다. 다만 저장소는 스스로 Google Flights scraper라 부르며, Google이 공개 검색 API를 종료했다는 배경과 프로토콜/페이지 응답을 분석한 동작을 설명한다. GitHub에는 Best Flights 누락/불안정 파싱, 검색 구조 변화, 자가환승/별도발권 구분, 승객 코드·날짜 관련 이슈가 계속 보고됐다. 그러므로 이 프로젝트를 이 CLI의 핵심 provider로 채택하지 않는다. 검색어 구조의 참고는 가능하지만, 검색 UI에서 직접 확인한 표시가와 판매처 재확인을 증거로 남기는 현재 경계가 유지된다.

## 회귀 기준과 한계

공개 smoke test는 공개 UI의 실제 표시 후보와 판매처 링크를 열어 보는 범위로 수행했다. 별도 가격 수집기, 지불, 예약, 운임 보장은 구현하지 않았다. 비교기가 통과한 테스트는 관측값이 같은 조건으로 주어졌을 때에만 최저가를 선별하는 검증이다. 판매처가 실제로 같은 운임을 발권하는지, OTA 서비스 품질이 같은지, 모든 전 세계 공급자를 열거하는지는 보증하지 않는다.
