"""python -m unittest discover -s tests"""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

from common import split_sentences, strip_html  # noqa: E402


class StripHtmlTest(unittest.TestCase):
    def test_keeps_less_than_sign(self):
        # 원본에 부등호가 생겨도 뒤 문장이 지워지면 안 된다
        t = "신부전 환자(크레아티닌 청소율 < 10mL/min)는 이 약을 복용하지 마십시오. 노인은 상의하십시오."
        self.assertEqual(strip_html(t), t)

    def test_keeps_less_than_without_space_and_greater_than(self):
        t = "청소율<30mL/min 또는 체중 >50kg 인 경우 복용하지 마십시오."
        self.assertEqual(strip_html(t), t)

    def test_removes_real_tags(self):
        self.assertEqual(strip_html("<p>복용하지 마십시오.</p>").strip(), "복용하지 마십시오.")
        self.assertEqual(strip_html("가<br/>나").split(), ["가", "나"])
        self.assertEqual(strip_html('<span style="x">주의</span>').strip(), "주의")
        self.assertEqual(strip_html("<P>대문자</P>").strip(), "대문자")

    def test_sentence_not_lost_after_split(self):
        t = "<p>신부전 환자(크레아티닌 청소율 < 10mL/min)는 이 약을 복용하지 마십시오.</p><p>임부는 상의하십시오.</p>"
        self.assertEqual(split_sentences(t), [
            "신부전 환자(크레아티닌 청소율 < 10mL/min)는 이 약을 복용하지 마십시오.",
            "임부는 상의하십시오.",
        ])


class SplitSentencesTest(unittest.TestCase):
    def test_period_between_words_is_not_a_sentence_end(self):
        # '발열.' 뒤에서 자르면 '상의하십시오'가 떨어져 나가 규칙에 안 걸린다 (14개 약)
        t = ("이 약을 복용하기 전에 만성 기침, 발열.발진이나 지속적인 두통이 동반되는 기침이 있는 사람은 "
             "의사 또는 약사와 상의하십시오.")
        self.assertEqual(split_sentences(t), [t])

    def test_other_word_periods(self):
        for t in ["만 7세 이하의 영.유아에게는 투여하지 않습니다.",
                  "어린이는 보호자의 지도.감독하에 복용하십시오."]:
            self.assertEqual(split_sentences(t), [t])

    def test_splits_at_sentence_ends_without_space(self):
        t = "투석 환자는 이 약을 복용하지 마십시오.이 약을 복용하기 전에 임부는 상의하십시오. 간손상을 일으킬 수 있습니다.사용잔액은 버리십시오."
        self.assertEqual(split_sentences(t), [
            "투석 환자는 이 약을 복용하지 마십시오.",
            "이 약을 복용하기 전에 임부는 상의하십시오.",
            "간손상을 일으킬 수 있습니다.",
            "사용잔액은 버리십시오.",
        ])

    def test_newline_in_middle_of_sentence_is_joined(self):
        # 원본(엘큐정): '…있는 환자\n는 이 약을 복용하지 마십시오.' → 한 문장이어야 금지 규칙에 걸린다
        t = "이 약에 과민증, 유전적인 문제가 있는 환자\n는 이 약을 복용하지 마십시오.\n\n이 약을 복용하기 전에 임부는 상의하십시오."
        self.assertEqual(split_sentences(t), [
            "이 약에 과민증, 유전적인 문제가 있는 환자는 이 약을 복용하지 마십시오.",
            "이 약을 복용하기 전에 임부는 상의하십시오.",
        ])
        t = "알레르기 반응 경험자\n, 중증의 간 환자는 이 약을 복용하지 마십시오."
        self.assertEqual(split_sentences(t), ["알레르기 반응 경험자, 중증의 간 환자는 이 약을 복용하지 마십시오."])

    def test_newline_after_sentence_end_without_period_splits(self):
        t = "의사 또는 약사와 상의하십시오\n3~4개월 사용하여도 증상이 좋아지지 않으면 중지하십시오."
        self.assertEqual(split_sentences(t), [
            "의사 또는 약사와 상의하십시오",
            "3~4개월 사용하여도 증상이 좋아지지 않으면 중지하십시오.",
        ])

    def test_no_split_before_closing_paren(self):
        t = "기침(의사와 상의할 것.), 알레르기 체질은 상의하십시오."
        self.assertEqual(split_sentences(t), [t])


if __name__ == "__main__":
    unittest.main()
