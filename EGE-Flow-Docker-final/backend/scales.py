"""Official EGE-2026 conversion, table 6 (p.4); reference only for short practice.
Source: https://obrnadzor.gov.ru/wp-content/uploads/2026/04/tabliczy-sootvetstviya-pervichnyh-i-testovyh-ballov-ege.pdf
SHA256 of source PDF: 55979227b850b7939299e49fafa266e54d777debc1de06daece46ca09d26d62a
No 2027 scale is asserted or fabricated.
"""
SOURCE_URL = 'https://obrnadzor.gov.ru/wp-content/uploads/2026/04/tabliczy-sootvetstviya-pervichnyh-i-testovyh-ballov-ege.pdf'
SCORE_YEAR = 2026
SCORES = {'02': [0, 6, 11, 17, 22, 27, 34, 40, 46, 52, 58, 64, 70, 72, 74, 76, 78, 80, 82, 84, 86, 88, 90, 92, 94, 95, 96, 97, 98, 99, 100, 100, 100], '25': [0, 7, 14, 20, 27, 34, 40, 43, 46, 48, 51, 54, 56, 59, 62, 64, 67, 70, 72, 75, 78, 80, 83, 85, 88, 90, 93, 95, 98, 100]}
THRESHOLDS = {'02': 5, '25': 6}


def official_scales():
    return [dict(exam_type='EGE',subject_code=code,exam_year=SCORE_YEAR,
        scale_type='primary_to_test',points=[{'primary':p,'test':score} for p,score in enumerate(scores)],
        conditions=[],scale_version=1,valid_from='2026-01-01T00:00:00+00:00')
        for code,scores in SCORES.items()]
