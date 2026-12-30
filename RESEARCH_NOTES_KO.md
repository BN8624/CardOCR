# 공개 연구 및 합성 시험 방향

- [KORIE 공개 한국어 영수증 OCR 연구](https://doi.org/10.3390/math14010187), [공개 저장소](https://github.com/MahmoudSalah/KORIE)의 필드 crop은 카드 명세서 정확도 대신 독립 공개 판독 성능 비교에 활용할 수 있습니다. 데이터/코드 라이선스는 각 제공자의 조건을 확인합니다.
- [RapidOCR 모델 목록](https://github.com/RapidAI/RapidOCR/blob/v3.10.1/python/rapidocr/default_models.yaml) 기준 한국어 PP-OCRv5 사용. OCR 합의·신뢰도·금액합 일치 단독으로는 정답 보장이 없습니다. 다른 모델의 독립 공개/합성 검증에서는 동일 오답과 음수 부호 누락도 발생할 수 있습니다. 대체 모델은 현재 포함하지 않습니다.
- [Tesseract 이미지 가이드](https://tesseract-ocr.github.io/tessdoc/ImproveQuality.html), [OpenCV 형태학 처리](https://docs.opencv.org/4.x/dd/dd7/tutorial_morph_lines_detection.html), [표 구조 연구](https://arxiv.org/abs/2402.07502): 원본 픽셀 보존, 명확한 행/열 경계와 일대일 대응을 구조 검증에 활용합니다. 기하/보간 처리로 원본의 사라진 정보를 추정해서는 안 됩니다.
- 공개/완전 가상 시험에만 O/0, 음수 부호, 0원·상쇄·할인 행, 누락/중복 페이지, 서로 다른 청구월/카드, 원문 무일자 및 역산 참고 정책을 포함합니다. 정확도, 행 완전성, 무검증 오통과, CPU 시간, 메모리, 오프라인 보안을 따로 측정합니다.
