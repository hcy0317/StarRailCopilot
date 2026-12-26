import unittest

from module.ocr.ocr import Ocr
from tasks.assignment.ui import AssignmentOcr
from tasks.rogue.event.event import OcrRogueEventOption, OcrRogueEventTitle
from tasks.rogue.keywords import KEYWORDS_ROGUE_EVENT_TITLE


class TestUpstreamOcrCompatibility(unittest.TestCase):
    def test_ocr_correction_runs_before_keyword_matching(self):
        class CorrectedOcr(Ocr):
            OCR_REPLACE = {'cn': [('厘', '匣')]}
            OCR_MATCH = {
                'cn': [(KEYWORDS_ROGUE_EVENT_TITLE.Rock_Paper_Scissors, '^猜拳匣$')],
            }

        ocr = CorrectedOcr(None, lang='cn', name='test')

        self.assertEqual(ocr.after_process('猜拳厘'), '猜拳游戏')

    def test_assignment_text_is_corrected_in_chinese_and_english(self):
        cases = (
            ('cn', '黑冬的战士们当前持有:7781', '寒冬的战士们'),
            ('en', 'Born to ObeyCurrently Owned:7781', 'Born to Obey'),
        )
        for lang, result, expected in cases:
            with self.subTest(lang=lang):
                ocr = AssignmentOcr(None, lang=lang, name='test')
                self.assertEqual(ocr.after_process(result), expected)

    def test_rogue_event_text_and_options_remain_compatible(self):
        cases = (
            (OcrRogueEventTitle, 'cn', '卫戌', '卫戍'),
            (OcrRogueEventTitle, 'cn', '猜拳石头剪刀', '猜拳游戏'),
            (OcrRogueEventOption, 'cn', '存入250宇宙碎片。', '存入#2宇宙碎片。'),
            (OcrRogueEventOption, 'en', 'Deposit 50 Cosmic Fragments.', 'Deposit #2 Cosmic Fragments.'),
        )
        for ocr_class, lang, result, expected in cases:
            with self.subTest(ocr=ocr_class.__name__, lang=lang, result=result):
                ocr = ocr_class(None, lang=lang, name='test')
                self.assertEqual(ocr.after_process(result), expected)


if __name__ == '__main__':
    unittest.main()
