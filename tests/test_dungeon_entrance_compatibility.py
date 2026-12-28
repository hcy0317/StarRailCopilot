import json
import unittest
from collections import deque
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from module.config.config_generated import GeneratedConfig
from module.device.device import Device
from module.exception import RequestHumanTakeover
from module.ocr.ocr import OcrResultButton
from tasks.dungeon.keywords import DungeonList, KEYWORDS_DUNGEON_ENTRANCE, KEYWORDS_DUNGEON_LIST
from tasks.dungeon.keywords.classes import DungeonEntrance
from tasks.dungeon.ui import llist
from tasks.map.keywords import MapPlane


def ocr_row(keyword, box):
    result = SimpleNamespace(box=box, ocr_text=keyword.cn, score=1.0)
    return OcrResultButton(result, keyword)


class FakeDevice:
    def __init__(self):
        self.image = 0
        self.drags = []

    def screenshot(self):
        return self.image

    def click_record_clear(self):
        pass

    def click_record_remove(self, name):
        pass

    def drag(self, start, end, name):
        self.drags.append((start, end))
        if end[1] >= start[1]:
            raise AssertionError('The target is below the viewport, so the list must scroll down')
        self.image = 1


class FakeDungeonUI(llist.DungeonUIList):
    def __init__(self, device):
        self.device = device

    def dungeon_list_wait_list_end(self, skip_first_screenshot=True):
        return False

    def wait_until_stable(self, *args, **kwargs):
        pass


class TestDungeonEntranceCompatibility(unittest.TestCase):
    def test_moon_of_indulgence_weekly_keyword(self):
        target = KEYWORDS_DUNGEON_LIST.Echo_of_War_Moon_of_Indulgence
        self.assertEqual((target.dungeon_id, target.plane_id), (1310, 2057101))
        self.assertTrue(target.is_Echo_of_War)
        self.assertIs(DungeonList.find_dungeon_id(1310), target)
        self.assertIs(DungeonList.find('贪欢的月亮', lang='cn'), target)
        self.assertIs(DungeonList.find('Moon of Indulgence', lang='en'), target)
        self.assertFalse(hasattr(KEYWORDS_DUNGEON_LIST, 'Moon_of_Indulgence'))
        dungeons = [value for value in vars(KEYWORDS_DUNGEON_LIST).values()
                    if isinstance(value, DungeonList)]
        ids = sorted(d.id for d in dungeons)
        self.assertEqual(ids, list(range(1, len(dungeons) + 1)))
        for dungeon in dungeons:
            if dungeon.is_Echo_of_War:
                self.assertIs(DungeonList.find(dungeon.id), dungeon)

    def test_moon_of_indulgence_weekly_config_and_translations(self):
        root = Path(__file__).resolve().parents[1]
        weekly = 'Echo_of_War_Moon_of_Indulgence'
        echo_of_war = [d.name for d in DungeonList.instances.values() if d.is_Echo_of_War]
        latest = echo_of_war[0]
        self.assertEqual(KEYWORDS_DUNGEON_LIST.Echo_of_War_Moon_of_Indulgence.name, weekly)
        template = json.loads((root / 'config/template.json').read_text(encoding='utf-8'))
        args = json.loads((root / 'module/config/argument/args.json').read_text(encoding='utf-8'))
        selector = args['Weekly']['Weekly']['Name']
        self.assertEqual(template['Weekly']['Weekly']['Name'], latest)
        self.assertEqual(selector['value'], latest)
        self.assertEqual(GeneratedConfig.Weekly_Name, latest)
        self.assertEqual(selector['option'], echo_of_war)
        self.assertIn(weekly, selector['option'])
        self.assertIn('Echo_of_War_The_Comedy_of_Doom', selector['option'])

        for locale in ('en-US', 'es-ES', 'ja-JP', 'zh-CN', 'zh-TW'):
            with self.subTest(locale=locale):
                path = root / 'module/config/i18n' / f'{locale}.json'
                messages = json.loads(path.read_text(encoding='utf-8'))
                source = messages['Planner']['Item_Ravenous_Baby_Tooth']['name']
                weekly_label = messages['Weekly']['Name'][weekly]
                self.assertTrue(source)
                self.assertNotEqual(source, 'Unknown_Dungeon_Come_From')
                self.assertEqual(source, weekly_label)

    def test_weekly_scrolls_down_until_the_target_entrance_is_visible(self):
        first = KEYWORDS_DUNGEON_LIST.Echo_of_War_Destruction_Beginning
        second = KEYWORDS_DUNGEON_LIST.Echo_of_War_Moon_of_Indulgence
        target = KEYWORDS_DUNGEON_LIST.Echo_of_War_The_Comedy_of_Doom
        enter = KEYWORDS_DUNGEON_ENTRANCE.Enter

        def ocr_results(ocr, image, keyword_classes):
            if image == 0:
                rows = [
                    ocr_row(first, (590, 304, 693, 328)),
                    ocr_row(enter, (1092, 378, 1132, 401)),
                    ocr_row(second, (590, 455, 693, 478)),
                    ocr_row(enter, (1092, 528, 1132, 551)),
                ]
                if not ocr.limit_entrance:
                    rows.append(ocr_row(target, (590, 606, 691, 623)))
                return rows
            return [
                ocr_row(second, (590, 304, 693, 328)),
                ocr_row(enter, (1092, 378, 1132, 401)),
                ocr_row(target, (590, 455, 691, 478)),
                ocr_row(enter, (1092, 528, 1132, 551)),
            ]

        device = FakeDevice()
        dungeon_list = llist.DraggableDungeonList(
            'DungeonList', keyword_class=[DungeonList, DungeonEntrance, MapPlane],
            ocr_class=llist.OcrDungeonList, search_button=llist.OCR_DUNGEON_LIST,
        )
        with patch.object(llist, 'DUNGEON_LIST', dungeon_list), \
                patch.object(llist.OcrDungeonList, 'matched_ocr', new=ocr_results):
            FakeDungeonUI(device).dungeon_insight(target)

        self.assertEqual(len(device.drags), 1)
        self.assertTrue(any(row.matched_keyword == target for row in dungeon_list.teleports))

    def test_weekly_rejects_an_entrance_shared_with_another_row(self):
        other = KEYWORDS_DUNGEON_LIST.Echo_of_War_Destruction_Beginning
        target = KEYWORDS_DUNGEON_LIST.Echo_of_War_The_Comedy_of_Doom
        enter = KEYWORDS_DUNGEON_ENTRANCE.Enter

        def ocr_results(ocr, image, keyword_classes):
            if image == 0:
                return [
                    ocr_row(other, (590, 300, 693, 323)),
                    ocr_row(target, (590, 350, 691, 373)),
                    ocr_row(enter, (1092, 380, 1132, 400)),
                ]
            return [
                ocr_row(target, (590, 455, 691, 478)),
                ocr_row(enter, (1092, 528, 1132, 551)),
            ]

        device = FakeDevice()
        dungeon_list = llist.DraggableDungeonList(
            'DungeonList', keyword_class=[DungeonList, DungeonEntrance, MapPlane],
            ocr_class=llist.OcrDungeonList, search_button=llist.OCR_DUNGEON_LIST,
        )
        with patch.object(llist, 'DUNGEON_LIST', dungeon_list), \
                patch.object(llist.OcrDungeonList, 'matched_ocr', new=ocr_results):
            FakeDungeonUI(device).dungeon_insight(target)

        self.assertEqual(len(device.drags), 1)
        self.assertEqual(device.image, 1)

    def test_weekly_rejects_overlapping_detections_of_one_button(self):
        other = KEYWORDS_DUNGEON_LIST.Echo_of_War_Destruction_Beginning
        target = KEYWORDS_DUNGEON_LIST.Echo_of_War_The_Comedy_of_Doom
        enter = KEYWORDS_DUNGEON_ENTRANCE.Enter

        def ocr_results(ocr, image, keyword_classes):
            if image == 0:
                return [
                    ocr_row(other, (590, 300, 693, 323)),
                    ocr_row(target, (590, 360, 691, 383)),
                    ocr_row(enter, (1092, 383, 1132, 403)),
                    ocr_row(enter, (1092, 395, 1132, 415)),
                ]
            return [ocr_row(target, (590, 455, 691, 478)),
                    ocr_row(enter, (1092, 528, 1132, 551))]

        device = FakeDevice()
        dungeon_list = llist.DraggableDungeonList(
            'DungeonList', keyword_class=[DungeonList, DungeonEntrance, MapPlane],
            ocr_class=llist.OcrDungeonList, search_button=llist.OCR_DUNGEON_LIST,
        )
        with patch.object(llist, 'DUNGEON_LIST', dungeon_list), \
                patch.object(llist.OcrDungeonList, 'matched_ocr', new=ocr_results):
            self.assertTrue(FakeDungeonUI(device).dungeon_insight(target))

        self.assertEqual(len(device.drags), 1)
        self.assertEqual(device.image, 1)

    def test_weekly_ignores_the_previous_rows_navigation_button(self):
        target = KEYWORDS_DUNGEON_LIST.Echo_of_War_The_Comedy_of_Doom
        enter = KEYWORDS_DUNGEON_ENTRANCE.Enter
        navigate = KEYWORDS_DUNGEON_ENTRANCE.Navigate

        def ocr_results(ocr, image, keyword_classes):
            if image == 0:
                return [ocr_row(target, (590, 400, 691, 423)),
                        ocr_row(navigate, (1092, 380, 1132, 400))]
            return [ocr_row(target, (590, 455, 691, 478)),
                    ocr_row(enter, (1092, 528, 1132, 551))]

        device = FakeDevice()
        dungeon_list = llist.DraggableDungeonList(
            'DungeonList', keyword_class=[DungeonList, DungeonEntrance, MapPlane],
            ocr_class=llist.OcrDungeonList, search_button=llist.OCR_DUNGEON_LIST,
        )
        with patch.object(llist, 'DUNGEON_LIST', dungeon_list), \
                patch.object(llist.OcrDungeonList, 'matched_ocr', new=ocr_results):
            self.assertTrue(FakeDungeonUI(device).dungeon_insight(target))

        self.assertEqual(len(device.drags), 1)
        self.assertIsNotNone(dungeon_list.paired_entrance(target))

    def test_weekly_stops_when_its_own_navigation_button_is_visible(self):
        target = KEYWORDS_DUNGEON_LIST.Echo_of_War_The_Comedy_of_Doom
        navigate = KEYWORDS_DUNGEON_ENTRANCE.Navigate

        def ocr_results(ocr, image, keyword_classes):
            return [ocr_row(target, (590, 304, 693, 328)),
                    ocr_row(navigate, (1092, 378, 1132, 401))]

        device = FakeDevice()
        dungeon_list = llist.DraggableDungeonList(
            'DungeonList', keyword_class=[DungeonList, DungeonEntrance, MapPlane],
            ocr_class=llist.OcrDungeonList, search_button=llist.OCR_DUNGEON_LIST,
        )
        with patch.object(llist, 'DUNGEON_LIST', dungeon_list), \
                patch.object(llist.OcrDungeonList, 'matched_ocr', new=ocr_results):
            with self.assertRaises(RequestHumanTakeover):
                FakeDungeonUI(device).dungeon_insight(target)

        self.assertEqual(device.drags, [])

    def test_weekly_uses_the_original_enter_box_when_ocr_buttons_overlap(self):
        target = KEYWORDS_DUNGEON_LIST.Echo_of_War_The_Comedy_of_Doom
        enter = KEYWORDS_DUNGEON_ENTRANCE.Enter
        teleport = KEYWORDS_DUNGEON_ENTRANCE.Teleport

        def ocr_results(ocr, image, keyword_classes):
            return [
                ocr_row(target, (590, 300, 693, 323)),
                ocr_row(enter, (1092, 380, 1132, 400)),
                ocr_row(teleport, (1092, 430, 1132, 450)),
            ]

        device = FakeDevice()
        ui = FakeDungeonUI(device)
        dungeon_list = llist.DraggableDungeonList(
            'DungeonList', keyword_class=[DungeonList, DungeonEntrance, MapPlane],
            ocr_class=llist.OcrDungeonList, search_button=llist.OCR_DUNGEON_LIST,
        )
        dungeon_list.target_dungeon = target
        with patch.object(llist.OcrDungeonList, 'matched_ocr', new=ocr_results):
            dungeon_list.load_rows(main=ui)
            entrance = dungeon_list.paired_entrance(target)

        self.assertIsNotNone(entrance)
        self.assertEqual(entrance.button, (1092, 380, 1132, 400))

    def test_weekly_ignores_a_previous_rows_button_above_the_title(self):
        target = KEYWORDS_DUNGEON_LIST.Echo_of_War_The_Comedy_of_Doom
        enter = KEYWORDS_DUNGEON_ENTRANCE.Enter

        def ocr_results(ocr, image, keyword_classes):
            return [
                ocr_row(target, (590, 400, 691, 423)),
                ocr_row(enter, (1092, 380, 1132, 400)),
                ocr_row(enter, (1092, 490, 1132, 510)),
            ]

        device = FakeDevice()
        ui = FakeDungeonUI(device)
        dungeon_list = llist.DraggableDungeonList(
            'DungeonList', keyword_class=[DungeonList, DungeonEntrance, MapPlane],
            ocr_class=llist.OcrDungeonList, search_button=llist.OCR_DUNGEON_LIST,
        )
        dungeon_list.target_dungeon = target
        with patch.object(llist.OcrDungeonList, 'matched_ocr', new=ocr_results):
            dungeon_list.load_rows(main=ui)
            entrance = dungeon_list.paired_entrance(target)

        self.assertIsNotNone(entrance)
        self.assertEqual(entrance.button, (1092, 490, 1132, 510))

    def test_missing_entrance_stops_without_clicking_the_title(self):
        target = KEYWORDS_DUNGEON_LIST.Echo_of_War_The_Comedy_of_Doom

        class NoClickDevice(FakeDevice):
            def __init__(self):
                super().__init__()
                self.clicks = []

            def click(self, button):
                self.clicks.append(button.button)
                raise AssertionError('A dungeon title is not a clickable entrance')

        class EnterUI(FakeDungeonUI):
            def appear(self, button, **kwargs):
                return button is llist.page_guide.check_button

            def handle_popup_confirm(self):
                return False

            def appear_then_click(self, *args, **kwargs):
                return False

            def handle_ui_close(self, *args, **kwargs):
                return False

        def ocr_results(ocr, image, keyword_classes):
            return [ocr_row(target, (590, 606, 691, 623))]

        device = NoClickDevice()
        ui = EnterUI(device)
        dungeon_list = llist.DraggableDungeonList(
            'DungeonList', keyword_class=[DungeonList, DungeonEntrance, MapPlane],
            ocr_class=llist.OcrDungeonList, search_button=llist.OCR_DUNGEON_LIST,
        )
        dungeon_list.target_dungeon = target
        with patch.object(llist, 'DUNGEON_LIST', dungeon_list), \
                patch.object(llist.OcrDungeonList, 'matched_ocr', new=ocr_results):
            dungeon_list.load_rows(main=ui)
            with self.assertRaises(RequestHumanTakeover):
                ui._dungeon_enter(target)

        self.assertEqual(device.clicks, [])

    def test_visible_paired_entrance_is_clicked(self):
        enter = KEYWORDS_DUNGEON_ENTRANCE.Enter

        class ClickDevice(FakeDevice):
            def __init__(self):
                super().__init__()
                self.clicks = []

            def click(self, button):
                self.clicks.append(button.button)

            def screenshot_interval_set(self, *args):
                pass

        class EnterUI(FakeDungeonUI):
            def appear(self, button, **kwargs):
                if button is llist.COMBAT_PREPARE:
                    return bool(self.device.clicks)
                return button is llist.page_guide.check_button

            def handle_popup_confirm(self):
                return False

            def appear_then_click(self, *args, **kwargs):
                return False

            def handle_ui_close(self, *args, **kwargs):
                return False

            def interval_reset(self, *args):
                pass

        for target in (KEYWORDS_DUNGEON_LIST.Echo_of_War_The_Comedy_of_Doom,
                       KEYWORDS_DUNGEON_LIST.Echo_of_War_Moon_of_Indulgence):
            with self.subTest(target=target.name):
                def ocr_results(ocr, image, keyword_classes, expected=target):
                    return [
                        ocr_row(KEYWORDS_DUNGEON_LIST.Echo_of_War_Destruction_Beginning, (590, 304, 693, 328)),
                        ocr_row(enter, (1092, 378, 1132, 401)),
                        ocr_row(expected, (590, 455, 691, 478)),
                        ocr_row(enter, (1092, 528, 1132, 551)),
                    ]

                device = ClickDevice()
                ui = EnterUI(device)
                dungeon_list = llist.DraggableDungeonList(
                    'DungeonList', keyword_class=[DungeonList, DungeonEntrance, MapPlane],
                    ocr_class=llist.OcrDungeonList, search_button=llist.OCR_DUNGEON_LIST,
                )
                with patch.object(llist, 'DUNGEON_LIST', dungeon_list), \
                        patch.object(llist.OcrDungeonList, 'matched_ocr', new=ocr_results):
                    self.assertTrue(ui.dungeon_insight(target))
                    ui._dungeon_enter(target)

                self.assertEqual(device.clicks, [(1092, 528, 1132, 551)])

    def test_weekly_search_reverses_at_the_end_of_the_list(self):
        other = KEYWORDS_DUNGEON_LIST.Echo_of_War_Destruction_Beginning
        target = KEYWORDS_DUNGEON_LIST.Echo_of_War_The_Comedy_of_Doom
        enter = KEYWORDS_DUNGEON_ENTRANCE.Enter

        class ReverseDevice(FakeDevice):
            def drag(self, start, end, name):
                self.drags.append((start, end))
                if end[1] > start[1]:
                    self.image = 1

        def ocr_results(ocr, image, keyword_classes):
            keyword = target if image else other
            return [ocr_row(keyword, (590, 304, 693, 328)),
                    ocr_row(enter, (1092, 378, 1132, 401))]

        device = ReverseDevice()
        dungeon_list = llist.DraggableDungeonList(
            'DungeonList', keyword_class=[DungeonList, DungeonEntrance, MapPlane],
            ocr_class=llist.OcrDungeonList, search_button=llist.OCR_DUNGEON_LIST,
        )
        with patch.object(llist, 'DUNGEON_LIST', dungeon_list), \
                patch.object(llist.OcrDungeonList, 'matched_ocr', new=ocr_results):
            self.assertTrue(FakeDungeonUI(device).dungeon_insight(target))

        self.assertTrue(any(end[1] > start[1] for start, end in device.drags))
        self.assertIsNotNone(dungeon_list.paired_entrance(target))

    def test_weekly_long_scan_does_not_trip_repeated_drag_detection(self):
        other = KEYWORDS_DUNGEON_LIST.Echo_of_War_Destruction_Beginning
        target = KEYWORDS_DUNGEON_LIST.Echo_of_War_The_Comedy_of_Doom
        enter = KEYWORDS_DUNGEON_ENTRANCE.Enter

        class RecordedDevice(FakeDevice):
            click_record_add = Device.click_record_add
            click_record_check = Device.click_record_check
            click_record_clear = Device.click_record_clear
            click_record_remove = Device.click_record_remove

            def __init__(self):
                super().__init__()
                self.click_record = deque(maxlen=30)

            def drag(self, start, end, name):
                # The ADB fallback records the drag and its final click.
                for _ in range(2):
                    self.click_record_add(name)
                    self.click_record_check()
                self.drags.append((start, end))
                self.image += 1

        def ocr_results(ocr, image, keyword_classes):
            keyword = target if image >= 8 else other
            y = 200 + image * 10
            return [ocr_row(keyword, (590, y, 693, y + 23)),
                    ocr_row(enter, (1092, y + 74, 1132, y + 97))]

        device = RecordedDevice()
        dungeon_list = llist.DraggableDungeonList(
            'DungeonList', keyword_class=[DungeonList, DungeonEntrance, MapPlane],
            ocr_class=llist.OcrDungeonList, search_button=llist.OCR_DUNGEON_LIST,
        )
        with patch.object(llist, 'DUNGEON_LIST', dungeon_list), \
                patch.object(llist.OcrDungeonList, 'matched_ocr', new=ocr_results):
            self.assertTrue(FakeDungeonUI(device).dungeon_insight(target))

        self.assertEqual(len(device.drags), 8)
        self.assertIsNotNone(dungeon_list.paired_entrance(target))

    def test_weekly_checks_the_frame_after_the_last_upward_drag(self):
        other = KEYWORDS_DUNGEON_LIST.Echo_of_War_Destruction_Beginning
        target = KEYWORDS_DUNGEON_LIST.Echo_of_War_The_Comedy_of_Doom
        enter = KEYWORDS_DUNGEON_ENTRANCE.Enter

        class LongReverseDevice(FakeDevice):
            def drag(self, start, end, name):
                self.drags.append((start, end))
                if end[1] > start[1]:
                    self.image += 1

        def ocr_results(ocr, image, keyword_classes):
            keyword = target if image >= 20 else other
            y = 200 + image * 10
            return [ocr_row(keyword, (590, y, 693, y + 23)),
                    ocr_row(enter, (1092, y + 74, 1132, y + 97))]

        device = LongReverseDevice()
        dungeon_list = llist.DraggableDungeonList(
            'DungeonList', keyword_class=[DungeonList, DungeonEntrance, MapPlane],
            ocr_class=llist.OcrDungeonList, search_button=llist.OCR_DUNGEON_LIST,
        )
        with patch.object(llist, 'DUNGEON_LIST', dungeon_list), \
                patch.object(llist.OcrDungeonList, 'matched_ocr', new=ocr_results):
            self.assertTrue(FakeDungeonUI(device).dungeon_insight(target))

        self.assertEqual(device.image, 20)
        self.assertIsNotNone(dungeon_list.paired_entrance(target))

    def test_weekly_retries_transient_empty_ocr_before_scrolling(self):
        target = KEYWORDS_DUNGEON_LIST.Echo_of_War_The_Comedy_of_Doom
        enter = KEYWORDS_DUNGEON_ENTRANCE.Enter
        calls = []

        def ocr_results(ocr, image, keyword_classes):
            calls.append(1)
            if len(calls) < 3:
                return []
            return [ocr_row(target, (590, 304, 693, 328)),
                    ocr_row(enter, (1092, 378, 1132, 401))]

        device = FakeDevice()
        dungeon_list = llist.DraggableDungeonList(
            'DungeonList', keyword_class=[DungeonList, DungeonEntrance, MapPlane],
            ocr_class=llist.OcrDungeonList, search_button=llist.OCR_DUNGEON_LIST,
        )
        with patch.object(llist, 'DUNGEON_LIST', dungeon_list), \
                patch.object(llist.OcrDungeonList, 'matched_ocr', new=ocr_results):
            self.assertTrue(FakeDungeonUI(device).dungeon_insight(target))

        self.assertEqual(device.drags, [])
        self.assertEqual(len(calls), 3)

    def test_weekly_search_stops_when_ocr_finds_no_rows(self):
        target = KEYWORDS_DUNGEON_LIST.Echo_of_War_The_Comedy_of_Doom

        class EmptyDevice(FakeDevice):
            def drag(self, start, end, name):
                self.drags.append((start, end))

        device = EmptyDevice()
        dungeon_list = llist.DraggableDungeonList(
            'DungeonList', keyword_class=[DungeonList, DungeonEntrance, MapPlane],
            ocr_class=llist.OcrDungeonList, search_button=llist.OCR_DUNGEON_LIST,
        )
        with patch.object(llist, 'DUNGEON_LIST', dungeon_list), \
                patch.object(llist.OcrDungeonList, 'matched_ocr', return_value=[]):
            with self.assertRaises(RequestHumanTakeover):
                FakeDungeonUI(device).dungeon_insight(target)

        self.assertLessEqual(len(device.drags), 8)


if __name__ == '__main__':
    unittest.main()
