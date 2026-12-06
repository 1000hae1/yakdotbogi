"""python -m unittest discover -s tests"""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

from common import CONDITIONS_PATH, load_json  # noqa: E402
from match import find_all, term_variants  # noqa: E402

CONDS = {c["id"]: c for c in load_json(CONDITIONS_PATH)["conditions"]}


def cond_hits(sent: str, cond_id: str) -> list[str]:
    """match.py의 상태 매칭과 같은 방식 (exclude와 겹치면 뺌)"""
    c = CONDS[cond_id]
    ex = [sp for x in c["exclude"] for sp in find_all(sent, x)]
    return [sent[s:e] for t in term_variants(c["terms"]) for s, e in find_all(sent, t)
            if not any(s < xe and xs < e for xs, xe in ex)]


class ConditionMatchTest(unittest.TestCase):
    def test_joined_form_of_spaced_term(self):
        # 사전엔 '신장 장애'만 있지만 원문은 '신장장애' (부루펜정200밀리그램)
        self.assertIn("신장장애", cond_hits("심한 간장애, 심한 신장장애, 심한 심장기능부전", "kidney"))
        self.assertIn("심장장애", cond_hits("심장장애 환자는 상의하십시오.", "heart"))

    def test_sentence_spaces_not_removed(self):
        # '간질 환자'는 간 질환이 아니고, 경련(간질)으로는 걸려야 한다
        self.assertEqual(cond_hits("간질 환자는 상의하십시오.", "liver"), [])
        self.assertIn("간질", cond_hits("간질 환자는 상의하십시오.", "seizure"))

    def test_kidney_words(self):
        self.assertTrue(cond_hits("간‧신질환 환자는 상의하십시오.", "kidney"))
        self.assertTrue(cond_hits("신장결석 경험자는 상의하십시오.", "kidney"))
        self.assertEqual(cond_hits("정신질환 환자는 상의하십시오.", "kidney"), [])
        self.assertIn("신장", cond_hits("간장, 신장, 심장, 갑상선질환 환자는 상의하십시오.", "kidney"))


if __name__ == "__main__":
    unittest.main()
