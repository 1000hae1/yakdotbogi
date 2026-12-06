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


if __name__ == "__main__":
    unittest.main()
