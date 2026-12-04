# KorQuAD 1.0 한국어 후보 검색

기본값을 고정한 후 공식 train 파일에서 개발 세트와 겹치는 제목·단락·질문을 뺐다. 남은 단락의 SHA-256을 정렬해 첫 961개를 선택하고 5,946개 질문에서 다시 검색했다. 모델 훈련에는 두 세트를 사용하지 않았다. 문자 방식의 Hit@1 **94.05%**, Hit@10 **99.19%**, MRR@10 **0.96096**이었다. 단어 기준선은 각각 80.00%, 91.78%, 0.84349였다. 합산 방식은 91.68%, 98.84%, 0.94474였다. 같은 데이터 출처의 분리 표본이며 다른 도메인이나 포털 실검색에서 이 비율이 재현된다는 의미는 아니다.

재실행은 같은 커밋의 train·dev 파일로 `python benchmarks/korean/holdout.py KorQuAD_v1.0_train.json KorQuAD_v1.0_dev.json`을 사용한다. 생성된 표본 SHA-256은 `c288a3aa19696806b14c42f5cc59171d56767634a3bfe0e1240463b079c63d06`이다. 두 실험은 scikit-learn 1.9.1과 NumPy 2.5.3에서 실행했다.

공개 개발 세트의 질문 5,774개로 중복 제거한 원문 단락 961개 중 출제 단락을 검색했다. 질의는 질문 문자열 그대로, 후보는 context만 사용했다. 질문의 정답 문자열, 정답 위치, 문서 제목은 검색 입력에서 제외했다. 각 질문은 출제 단락 한 건만 정답으로 채점한다. 동일 질문에 답할 수 있는 다른 단락은 채점되지 않을 수 있다. 공식 KorQuAD 독해 리더보드와 별도의 검색 응용 평가다.

| 검색 방법 | Hit@1 | Hit@10 | MRR@10 |
|---|---:|---:|---:|
| 단어 TF-IDF | 0.74697 | 0.91323 | 0.80644 |
| 문자 2~4그램 TF-IDF | **0.87755** | **0.98822** | **0.92097** |
| 단어 35% + 문자 65% | 0.84950 | 0.98008 | 0.89907 |

세 방법을 같은 입력으로 실행한 후 문자 방식을 한국어 후보 재정렬 CLI 기본값으로 선택했다. 이 표는 그 선택에 사용한 개발 점수다. 실제 포털의 색인·원문 접근·댓글 회수율은 별도로 확인해야 한다.

재현에는 Python, scikit-learn, NumPy가 필요하다. 공식 저장소의 [데이터 파일](https://raw.githubusercontent.com/korquad/korquad.github.io/ce5e185aea759ff898673b29abd959978330ff47/dataset/KorQuAD_v1.0_dev.json)을 로컬에 저장한 뒤 실행한다. SHA-256은 `25ffeb51e6c51ec02c071b60a10188e10005c144110f0d876b26079d80a35bdf`이다.

```sh
python benchmarks/korean/evaluate.py KorQuAD_v1.0_dev.json
```

[KorQuAD 공식 저장소](https://github.com/korquad/korquad.github.io) · [scikit-learn TF-IDF](https://scikit-learn.org/stable/modules/generated/sklearn.feature_extraction.text.TfidfVectorizer.html)
