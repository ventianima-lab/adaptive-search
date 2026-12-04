# 쇼핑·중고차 검색 경로와 근거 확인

기준 확인일: 2026-12-05 (KST)

## 검색 경로

- 네이버 가격비교: [네이버 쇼핑 검색](https://search.shopping.naver.com/search/all). 모델·세대는 처음부터 과도하게 묶지 말고 짧은 표현으로 찾는다. 결과에서 상품 카탈로그와 판매처 오퍼를 분리하고 판매처 원문을 연다.
- 다나와: [다나와 통합검색](https://search.danawa.com/). 규격과 모델 번호가 있는 전자제품은 네이버와 별도 비교 경로로 사용한다. 로그인·구매 단계 없이 공개 검색과 상품 정보까지만 본다.
- 공식 판매처: 제조사·브랜드 공식몰의 공개 검색/상품 페이지를 별도로 확인한다. 마켓플레이스 카탈로그의 모델명만으로 정품·구성·재고를 확정하지 않는다.
- 엔카: [엔카 차량 검색](https://car.encar.com/list/car). 제조사·모델·세대·트림을 사이트 필터로 확인하고 개별 매물 페이지에서 차량 리포트와 판매 상태를 대조한다.
- K Car: [K Car 차량 검색](https://www.kcar.com/bc/search). 직영/직거래 구분과 개별 차량의 점검·보험 이력, 판매 상태를 확인한다.
- 필요하면 KB차차차, 보배드림, 당근 등 별도 마켓을 추가하되, 검색결과가 있다는 사실만으로 현재 판매 중이라고 단정하지 않는다.

## 후보를 같은 조건으로 맞추기

### 상품

모델/품번, 옵션·구성품, 용량·색상·규격, 신품/중고/리퍼 상태를 먼저 맞춘다. 본체·충전 케이스·좌우 이어버드·소모품처럼 검색어와 이름이 비슷한 별도 부품은 동일 상품으로 합치지 않는다. 판매처, 재고/판매 상태, 게시 시각, 배송비, 조건부 쿠폰·카드·멤버십 할인, 적립을 각각 기록한다. 공개된 기본가와 배송비가 모두 확정됐을 때만 두 값을 더해 표시한다. 쿠폰·카드·멤버십 적용가는 자격 조건을 확인하기 전까지 기본 총액과 분리한다. 가격 단가는 수량·중량·용량 등 분모가 같을 때만 비교한다.

### 중고차

차량별 개별 매물 URL을 기준으로 제조사/모델/세대, 연식과 최초등록일, 트림, 주행거리, 연료, 사고 및 보험 이력, 성능점검, 현재 판매/계약/판매완료 상태를 기록한다. 제목과 요약만 확인한 필드는 확인 완료로 올리지 않는다. 허위·미끼 의심은 증거가 있을 때만 표시하고, 여러 사이트의 복제 등록이나 사진·차량 식별정보가 일치하는 후보는 중복 가능성으로 묶는다. 등록·이전·탁송·보증 등 부대비용은 매물가에 임의 합산하지 않는다. 가격 범위는 같은 세대·연식·트림·연료·주행거리 구간·상태를 맞춘 실제 매물 표본의 관측 범위로만 보고하며, 일반적인 가격이나 시세로 승격하지 않는다.

## 구조화 데이터와 OSS 조사

- [Schema.org Product](https://schema.org/Product), [Offer](https://schema.org/Offer), [Car](https://schema.org/Car)는 공개 페이지에 구조화된 상품·오퍼·차량 필드를 넣기 위한 어휘다. 상품의 `sku`, `model`, `color`, `offers`, `price`, `availability`, `itemCondition`, `shippingDetails`와 차량의 `vehicleModelDate`, `vehicleConfiguration`, `mileageFromOdometer`, `fuelType`, `dateVehicleFirstRegistered`를 후보 필드로 쓴다. 사고/보험 이력, 실제 재고, 할인 자격, 등록·이전 비용은 Schema.org만으로 보장되지 않으므로 원문에서 확인한다.
- [extruct](https://github.com/scrapinghub/extruct)는 JSON-LD, Microdata, RDFa, OpenGraph 등을 추출하는 공개 Python OSS이며 [Scrapy 공식 추출 문서](https://docs.scrapy.org/en/latest/topics/extractors.html)에도 소개된다. 많은 페이지 형식을 처리할 때 적합하지만, 이 저장소는 새 런타임 의존성을 추가하지 않고 제공받은 HTML의 JSON-LD만 표준 라이브러리로 읽는다.
- [schemaorg/schemaorg](https://github.com/schemaorg/schemaorg)는 Schema.org 어휘의 공개 원본이다. [car 검색 스킬 예시](https://github.com/onpremisehuman/encar-search-skill) 및 [Daangn cars 공개 검색 스킬](https://github.com/cyber43/korea-skill/tree/main/daangn-cars-search)는 국내 매물 필드와 탐색 경로의 참고 사례로 검토했다. 이 구현에는 비공개 API 호출, 스크래핑 우회, 계정/키 기반 유료 API를 가져오지 않는다.

## 실제 공개 경로 확인

이 확인은 가격·매물의 지속성이나 전체 시장 품질을 측정한 벤치마크가 아니다. 로그인, 문의, 찜, 장바구니, 구매 없이 공개 페이지를 열었다.

| 경로와 질의 | 관측한 원문 | 판정과 한계 |
|---|---|---|
| [네이버 가격비교 `갤럭시 버즈3 프로`](https://search.shopping.naver.com/search/all?query=%EA%B0%A4%EB%9F%AD%EC%8B%9C%20%EB%B2%84%EC%A6%883%20%ED%94%84%EB%A1%9C) | 페이지 제목은 네이버 가격비교. 광고 목록에 `이어폰 미포함` 충전 케이스 85,500원 + 배송비 3,000원, 별도 오른쪽 이어폰 119,000원 + 3,000원이 보였다. 카탈로그 결과는 `SM-R630N`, 실버, 판매처 100, 최저 142,600원, 배송비 2,900원으로 보였고 판매처별 금액도 달랐다. | 같은 검색어의 저가순 후보가 완제품이 아닐 수 있음을 직접 확인. 품번/구성·판매처·배송비/혜택을 대조해야 한다. 표시값은 확인 당시 공개 화면의 표본이며 현재가 보증이 아니다. 네이버도 쇼핑몰 정보와 불일치할 수 있으니 판매처 원문 확인을 안내한다. |
| [엔카 현대 그랜저 목록](https://car.encar.com/list/car?page=1&search=%7B%22type%22%3A%22car%22%2C%22action%22%3A%22%28And.Hidden.N._.%28C.CarType.A._.%28C.Manufacturer.%ED%98%84%EB%8C%80._.ModelGroup.%EA%B7%B8%EB%9E%9C%EC%A0%80.%29%29%29%22%2C%22title%22%3A%22%22%2C%22toggle%22%3A%7B%7D%2C%22layer%22%3A%22%22%2C%22sort%22%3A%22MobileModifiedDate%22%7D) | 공개 목록에서 당시 10,612대가 표시됐고, 예시 매물은 `그랜저 IG 3.0 익스클루시브 스페셜`, 17/05식(18년형), 115,045km, 가솔린, 부산, 1,099만원이었다. 다른 행에는 `계약중` 표시도 있었다. | 검색 목록 행은 등록일/상세 이력/현재 상태의 충분한 근거가 아니다. 실제 구매 판단은 매물 상세 및 보고서를 다시 확인해야 한다. 목록 수와 예시 매물은 시점이 지나면 바뀐다. |
| [K Car 공개 차량 검색](https://www.kcar.com/bc/search) | 공개 검색 화면에서 직영/직거래 선택과 차종·제조사/모델 필터를 확인했다. | 필터 화면 확인이며 개별 차량의 특정 가격이나 이력 검증을 뜻하지 않는다. |

## 검색/검증 경계

`scripts/commerce.py`는 검색 UI로 연결할 URL과 사용자가 이미 열어 제공한 HTML의 구조화 데이터만 다룬다. 네트워크 수집, 로그인, CAPTCHA 우회, robots/접근 제한 우회, 가격·차량 API 직접 호출은 하지 않는다. 사이트가 막거나 구조화 데이터가 없으면 `미확인`으로 둔다. URL을 열었다는 사실과 개별 상세 페이지·보고서의 내용을 검증한 사실을 구분한다.

## CLI

검색 경로 JSON 출력:

```powershell
python scripts/commerce.py --query "갤럭시 버즈3 프로" --category product
python scripts/commerce.py --query "그랜저 GN7" --category vehicle
```

사용자가 직접 저장한 페이지 HTML을 로컬에서 파싱하려면:

```powershell
python scripts/commerce.py --html .\saved-listing.html --page-url "https://example.com/listing"
```

`--html`은 지정된 로컬 파일만 읽으며 URL을 가져오거나 네트워크 요청을 보내지 않는다. 가격 표본 함수는 ISO 4217 통화, 유한한 0 이상 가격, 동일한 차량/상품 식별 필드와 명시적인 `InStock`/`판매중` 상태만 표본에 넣는다. 판매완료·매진 행, NaN/Infinity·음수 가격, 통화 누락/오류, 계약중 또는 상태 미확인 행은 제외 이유와 함께 세고, 유효 행이 없으면 범위를 내지 않는다. 결과는 유효 행의 관측 범위일 뿐 일반 시세가 아니다.
