"""Offline tests for the main-menu catalogue and caller-owned pool updates."""

import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

os.environ["QT_QPA_PLATFORM"] = "offscreen"
if sys.platform == "win32":
    os.environ.setdefault("QT_QPA_FONTDIR", str(Path(os.environ.get("WINDIR", "C:/Windows")) / "Fonts"))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from PyQt5.QtCore import QCoreApplication, QEvent, QPoint, Qt
from PyQt5.QtGui import QFont, QFontDatabase, QFontInfo, QFontMetrics, QPalette, QPixmap
from PyQt5.QtWidgets import QApplication, QCheckBox, QLabel, QPushButton, QWidget

from content import CONTENT_CATALOGUE, UNLOCK_GOALS
from item_catalogue_ui import ItemCataloguePanel
from item_ui import InventoryPage, ItemDraftDialog, RARITY_COLORS
from items import ITEM_CATALOGUE, DraftOffer, InventoryEntry, ItemDefinition
from progression import ProfileError, ProfileSnapshot, ProfileStore, ProgressEvent


class ItemCatalogueTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication(["item-catalogue-tests"])
        cls.app.setQuitOnLastWindowClosed(False)
        if sys.platform == "win32" and cls.app.platformName() == "offscreen":
            QFont.insertSubstitution("Helvetica", "Segoe UI")

    def setUp(self):
        self.font = QFontDatabase.systemFont(QFontDatabase.GeneralFont)
        self.font.setPixelSize(18)
        self.callback = Mock()
        self.parent = QWidget()
        self.parent.setStyleSheet('QWidget { font-family: "Courier New"; font-size: 10px; background-color: black; }')
        self.panels = []

    def tearDown(self):
        self.parent.close()
        self.parent.deleteLater()
        QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)

    def panel(self, profile=None, **kwargs):
        panel = ItemCataloguePanel(ITEM_CATALOGUE, profile or ProfileSnapshot(), UNLOCK_GOALS,
                                   self.callback, self.font, self.parent, **kwargs)
        panel.resize(560, 480)
        self.parent.show()
        panel.show()
        self.app.processEvents()
        self.panels.append(panel)
        return panel

    def test_lists_defaults_and_locked_goal_without_optional_checkbox(self):
        panel = self.panel()
        for item_id, item in ITEM_CATALOGUE.items():
            if item.retired:
                continue
            self.assertEqual(panel.findChild(QLabel, f"itemName_{item_id}").text(), item.name)
            self.assertTrue(panel.findChild(QLabel, f"itemIcon_{item_id}").isVisible())
            expected = "" if item.default else "Locked"
            self.assertEqual(panel.findChild(QLabel, f"itemStatus_{item_id}").text(), expected)
            if not item.default:
                panel._inspect(item_id)
                self.assertEqual(panel.detail_goal.text(), "Unlock: " + UNLOCK_GOALS[item_id])
        panel._inspect("borrowed_time")
        self.assertEqual(panel.detail_goal.text(), "Unlock: " + UNLOCK_GOALS["borrowed_time"])
        self.assertFalse(panel.checkboxes)
        self.assertFalse(panel.findChildren(QCheckBox))
        self.callback.assert_not_called()

    def test_retired_items_are_absent_even_when_previously_unlocked(self):
        retired = {"majority_charter", "letter_of_introduction", "cold_feet", "coalition_contract",
                   "cold_shower", "shortlist_stamp", "round_robin_bell", "hot_potato"}
        active = {key for key, item in ITEM_CATALOGUE.items() if not item.retired}
        self.assertEqual({key for key, item in ITEM_CATALOGUE.items() if item.retired}, retired)
        for unlocked in (set(), retired):
            with self.subTest(unlocked=bool(unlocked)):
                panel = self.panel(ProfileSnapshot(unlocked=unlocked))
                self.assertEqual(set(panel.cards), active)
                panel.refresh(ProfileSnapshot(unlocked=set(ITEM_CATALOGUE)))
                self.assertEqual(set(panel.cards), active)
                for item_id in retired:
                    self.assertIsNone(panel.findChild(QPushButton, "itemCard_" + item_id))
                    self.assertIsNone(panel.findChild(QLabel, "itemName_" + item_id))
                    self.assertNotIn(item_id, panel.checkboxes)
                shown = [card for grid in panel.grids for card in grid.cards]
                self.assertEqual(set(shown), set(panel.cards.values()))
        self.callback.assert_not_called()

    def test_real_profile_unlock_and_pool_toggle_roundtrip_through_catalogue(self):
        with tempfile.TemporaryDirectory() as directory:
            store = ProfileStore(Path(directory) / "profile.json", CONTENT_CATALOGUE)
            panel = self.panel(store.read())
            self.assertEqual(len(panel.findChildren(QLabel, "itemName_occult_ritual")), 1)
            profile = store.record(ProgressEvent("run", 1, "reserved_room_kill")).profile
            panel.refresh(profile)
            self.assertEqual(set(panel.checkboxes), {"occult_ritual"})
            self.assertIn("occult_ritual", store.item_pool())
            self.callback.side_effect = store.set_item_enabled
            panel.checkboxes["occult_ritual"].setChecked(False)
            self.assertNotIn("occult_ritual", store.item_pool())
            reopened = ProfileStore(store.path, CONTENT_CATALOGUE)
            panel.refresh(reopened.read())
            self.assertFalse(panel.checkboxes["occult_ritual"].isChecked())
            self.assertNotIn("occult_ritual", reopened.item_pool())
            self.assertEqual(panel.findChild(QLabel, "itemStatus_occult_ritual").text(), "Disabled")

    def test_optional_checkbox_uses_returned_snapshot_and_refresh_does_not_write(self):
        profile = ProfileSnapshot(unlocked={"borrowed_time"})
        excluded = ProfileSnapshot(unlocked={"borrowed_time"}, disabled_items={"borrowed_time"})
        panel = self.panel(profile)
        self.assertEqual(set(panel.checkboxes), {"borrowed_time"})
        self.assertTrue(panel.checkboxes["borrowed_time"].isChecked())
        self.callback.return_value = excluded
        panel.checkboxes["borrowed_time"].setChecked(False)
        self.callback.assert_called_once_with("borrowed_time", False)
        self.assertIs(panel.profile, excluded)
        self.assertFalse(panel.checkboxes["borrowed_time"].isChecked())
        self.assertEqual(panel.findChild(QLabel, "itemStatus_borrowed_time").text(), "Disabled")
        panel.refresh(ProfileSnapshot())
        self.assertFalse(panel.checkboxes)
        self.assertEqual(self.callback.call_count, 1)

    def test_flavour_keeps_effect_text_and_refresh_does_not_duplicate_it(self):
        panel = self.panel()
        panel.refresh(ProfileSnapshot())
        for item_id, item in ITEM_CATALOGUE.items():
            if item.retired:
                continue
            panel._inspect(item_id)
            self.assertEqual(panel.detail_description.text(), item.description)
            self.assertEqual(panel.detail_flavour.text(), item.flavour)
            self.assertEqual(panel.detail_flavour.textFormat(), Qt.PlainText)
            self.assertEqual(panel.detail_flavour.isHidden(), not bool(item.flavour))
        self.assertEqual(ITEM_CATALOGUE["love_potion"].flavour, "Sweet on the tongue. Bitter by morning.")
        self.assertEqual(ITEM_CATALOGUE["lucky_coin"].flavour,
                         "A little weight in the hand. A great deal hanging in the balance.")
        self.assertEqual(ItemDefinition("id", "Name", "Effect", "self", True, True, True).flavour, "")
        self.callback.assert_not_called()

    def test_inspector_name_uses_rarity_color_and_defaults_show_only_tier(self):
        panel = self.panel()
        for item_id, definition in ITEM_CATALOGUE.items():
            if definition.retired:
                continue
            with self.subTest(item=item_id):
                panel._inspect(item_id)
                self.app.processEvents()
                self.assertEqual(panel.detail_name.palette().color(QPalette.WindowText).name(),
                                 RARITY_COLORS[definition.rarity])
                self.assertNotIn("Default", panel.detail_status.text())
                if definition.default:
                    self.assertNotIn(" / ", panel.detail_status.text())
                    self.assertTrue(panel.detail_goal.isHidden())

    def test_promoted_default_ignores_old_disabled_flag_in_catalogue(self):
        panel = self.panel(ProfileSnapshot(unlocked={"guardian_angel"}, disabled_items={"guardian_angel"}))
        panel._inspect("guardian_angel")
        self.app.processEvents()
        self.assertFalse(panel.cards["guardian_angel"].isCheckable())
        self.assertNotIn("guardian_angel", panel.checkboxes)
        self.assertEqual(panel.detail_status.text(), "Legendary")
        self.assertTrue(panel.detail_goal.isHidden())
        name = panel.findChild(QLabel, "itemName_guardian_angel")
        self.assertEqual(name.palette().color(QPalette.WindowText).name(), RARITY_COLORS["gold"])
        self.callback.assert_not_called()

    def test_profile_error_rolls_back_without_retrying_or_losing_snapshot(self):
        profile = ProfileSnapshot(unlocked={"borrowed_time"}, disabled_items={"borrowed_time"})
        panel = self.panel(profile)
        self.callback.side_effect = ProfileError("Could not save <local> preferences.")
        panel.checkboxes["borrowed_time"].setChecked(True)
        self.assertIs(panel.profile, profile)
        self.assertFalse(panel.checkboxes["borrowed_time"].isChecked())
        self.assertTrue(panel.error_label.isVisible())
        self.assertEqual(panel.error_label.text(), "Could not save <local> preferences.")
        self.assertEqual(panel.error_label.textFormat(), Qt.PlainText)
        self.callback.assert_called_once_with("borrowed_time", True)
        panel.refresh(profile)
        self.assertTrue(panel.error_label.isHidden())

    def test_loads_icons_from_supplied_directory_and_has_missing_icon_fallback(self):
        with tempfile.TemporaryDirectory() as directory:
            image = QPixmap(40, 20)
            image.fill(Qt.yellow)
            self.assertTrue(image.save(str(Path(directory) / "banana.png")))
            panel = self.panel(icon_root=directory)
            icon = panel.findChild(QLabel, "itemIcon_banana")
            self.assertFalse(icon.pixmap().isNull())
            self.assertEqual(icon.pixmap().size().width(), 64)
            self.assertEqual(icon.pixmap().size().height(), 32)
            missing = panel.findChild(QLabel, "itemIcon_muffle")
            self.assertEqual(missing.text(), "")
            self.assertEqual(missing.accessibleName(), "Muffle")
            self.assertEqual(missing.width(), 64)

    def test_soul_uses_its_full_display_name_and_existing_artwork(self):
        panel = self.panel()
        self.assertEqual(panel.findChild(QLabel, "itemName_soul").text(), "Soul Transfusion")
        icon = panel.findChild(QLabel, "itemIcon_soul")
        self.assertIsNotNone(icon.pixmap())
        self.assertFalse(icon.pixmap().isNull())
        expected = QPixmap(str(Path(__file__).resolve().parents[1]
                              / "icons" / "items" / "soul_transfusion.png"))
        expected = expected.scaled(64, 64, Qt.KeepAspectRatio, Qt.FastTransformation)
        self.assertEqual(icon.pixmap().toImage(), expected.toImage())

    def test_all_text_resolves_to_readable_font_despite_parent_style(self):
        panel = self.panel(ProfileSnapshot(unlocked={"borrowed_time"}))
        expected = QFontInfo(self.font).family()
        for widget in panel.findChildren(QLabel) + panel.findChildren(QCheckBox):
            with self.subTest(widget=widget.objectName()):
                self.assertEqual(QFontInfo(widget.font()).family(), expected)
                self.assertEqual(widget.font().pixelSize(), 18)
                if isinstance(widget, QLabel):
                    self.assertEqual(widget.textFormat(), Qt.PlainText)
                    if not widget.objectName().startswith("itemIcon_"):
                        self.assertTrue(widget.wordWrap())

    def test_optional_title_font_survives_parent_styles_and_refresh_without_changing_body(self):
        title_font = QFont("Courier New")
        title_font.setPixelSize(12)
        panel = self.panel(title_font=title_font)
        panel.refresh(ProfileSnapshot())
        self.app.processEvents()
        for label in panel.findChildren(QLabel):
            if (label.objectName().startswith("itemName_") or label is panel.detail_name
                    or label in panel.group_headings):
                self.assertEqual(QFontInfo(label.font()).family(), QFontInfo(title_font).family())
                self.assertEqual(QFontInfo(label.font()).pixelSize(), 12)
            elif label is not panel.detail_name and not label.objectName().startswith("itemIcon_"):
                self.assertEqual(QFontInfo(label.font()).family(), QFontInfo(self.font).family())
                self.assertEqual(QFontInfo(label.font()).pixelSize(), 18)

    def test_pixel_names_fit_each_card_at_small_and_bounded_large_widths(self):
        font_id = QFontDatabase.addApplicationFont(str(
            Path(__file__).resolve().parents[1] / "fonts" / "PressStart2P-Regular.ttf"))
        self.assertNotEqual(font_id, -1)
        title_font = QFont(QFontDatabase.applicationFontFamilies(font_id)[0])
        title_font.setPixelSize(12)
        panel = self.panel(title_font=title_font)
        for width in (760, 1240, 1440):
            panel.resize(width, 580)
            self.app.processEvents()
            for item_id, definition in ITEM_CATALOGUE.items():
                if definition.retired:
                    continue
                with self.subTest(width=width, item=item_id):
                    label = panel.cards[item_id].findChild(QLabel, f"itemName_{item_id}")
                    metrics = QFontMetrics(label.font())
                    longest = max(max(metrics.horizontalAdvance(word), metrics.boundingRect(word).width())
                                  for word in definition.name.split())
                    self.assertLessEqual(longest, label.contentsRect().width())
                    self.assertLessEqual(label.heightForWidth(label.width()), label.height())
                    self.assertEqual(label.font().pixelSize(), 12)

    def test_inspector_toggle_is_explicit_and_hover_never_writes_preferences(self):
        profile = ProfileSnapshot(unlocked={"borrowed_time"})
        panel = self.panel(profile)
        for item_id, item in ITEM_CATALOGUE.items():
            if not item.retired:
                panel._inspect(item_id)
        self.callback.assert_not_called()
        panel._inspect("borrowed_time")
        checkbox = panel.findChild(QCheckBox, "itemPoolToggle")
        self.assertTrue(checkbox.isVisible())
        self.assertTrue(checkbox.isChecked())
        self.callback.return_value = ProfileSnapshot(unlocked={"borrowed_time"}, disabled_items={"borrowed_time"})
        checkbox.click()
        self.callback.assert_called_once_with("borrowed_time", False)
        self.assertFalse(panel.checkboxes["borrowed_time"].isChecked())
        panel._inspect("banana")
        self.assertTrue(checkbox.isHidden())
        checkbox.click()
        self.assertEqual(self.callback.call_count, 1)
        panel._inspect("occult_ritual")
        self.assertTrue(checkbox.isHidden())
        self.assertFalse(panel.cards["occult_ritual"].isCheckable())

    def test_real_details_fit_without_an_internal_scroll_at_normal_browser_sizes(self):
        panel = self.panel()
        for width, height in ((1180, 660), (1700, 900)):
            panel.resize(width, height)
            self.app.processEvents()
            for item_id, item in ITEM_CATALOGUE.items():
                if item.retired:
                    continue
                panel._inspect(item_id)
                self.app.processEvents()
                self.assertEqual(panel.details_scroll.verticalScrollBar().maximum(), 0, (width, item_id))
                self.assertEqual(panel.details_scroll.horizontalScrollBar().maximum(), 0)
        self.callback.assert_not_called()

    def test_locked_art_is_gray_and_unlock_restores_colour_without_replacing_cards(self):
        panel = self.panel()
        card = panel.cards["borrowed_time"]
        icon = card.findChild(QLabel, "itemIcon_borrowed_time")
        locked = icon.pixmap().toImage()
        painted = [locked.pixelColor(x, y) for x in range(locked.width()) for y in range(locked.height())
                   if locked.pixelColor(x, y).alpha() > 20]
        self.assertTrue(painted)
        self.assertTrue(all(colour.red() == colour.green() == colour.blue() for colour in painted))
        panel.refresh(ProfileSnapshot(unlocked={"borrowed_time"}))
        self.assertIs(panel.cards["borrowed_time"], card)
        colour = icon.pixmap().toImage()
        self.assertTrue(any(colour.pixelColor(x, y).red() != colour.pixelColor(x, y).blue()
                            for x in range(colour.width()) for y in range(colour.height())))
        self.assertIn(card, panel.grids[0].cards)
        self.assertNotIn(card, panel.grids[1].cards)
        self.callback.assert_not_called()

    def test_packaged_resource_root_and_shared_dialog_sprites_keep_callbacks(self):
        with tempfile.TemporaryDirectory() as directory:
            icons = Path(directory) / "icons" / "items"
            icons.mkdir(parents=True)
            image = QPixmap(8, 8)
            image.fill(Qt.green)
            for item_id in ITEM_CATALOGUE:
                self.assertTrue(image.save(str(icons / f"{item_id}.png")))
            self.assertTrue(image.save(str(icons / "soul_transfusion.png")))
            choose, reroll, skip, use = Mock(), Mock(), Mock(), Mock()
            with patch.object(sys, "_MEIPASS", directory, create=True):
                offer = DraftOffer("offer", "", ("banana", "muffle", "spare_paper"), night_number=1)
                draft = ItemDraftDialog(offer, ITEM_CATALOGUE, 1, True,
                                        choose, reroll, skip, self.font, self.parent)
                inventory = InventoryPage((InventoryEntry("instance", "banana"),), ITEM_CATALOGUE,
                                          (("body", "Dave"),), use, body_font=self.font, parent=self.parent)
                for dialog, expected_count in ((draft, 3), (inventory, 1)):
                    sprites = [label for label in dialog.findChildren(QLabel)
                               if label.objectName().startswith("itemIcon_")]
                    self.assertEqual(len(sprites), expected_count)
                    for sprite in sprites:
                        self.assertFalse(sprite.pixmap().isNull())
                        self.assertEqual(sprite.pixmap().width(), 64)
                next(button for button in draft.findChildren(QPushButton) if button.text() == "Take").click()
                choose.assert_called_once_with("offer", 0)
                next(button for button in draft.findChildren(QPushButton) if button.text() == "Reroll").click()
                reroll.assert_called_once_with("offer", 0)
                next(button for button in inventory.findChildren(QPushButton) if button.text() == "Use").click()
                use.assert_called_once_with("instance", "body")
                draft.resolve()
                skip.assert_not_called()

    def test_card_text_and_checkbox_show_card_background_under_parent_black_style(self):
        panel = self.panel(ProfileSnapshot(unlocked={"borrowed_time"}))
        name = panel.findChild(QLabel, "itemName_banana")
        checkbox = panel.checkboxes["borrowed_time"]
        for widget in (name, checkbox):
            with self.subTest(widget=widget.objectName()):
                panel.scroll.ensureWidgetVisible(widget)
                self.app.processEvents()
                point = widget.mapTo(panel, QPoint(widget.width() - 2, widget.height() - 2))
                image = panel.grab().toImage()
                self.assertEqual(image.pixelColor(point).name(), "#0b0b0b")
        self.callback.side_effect = ProfileError("Could not save preferences.")
        checkbox.setChecked(False)
        self.app.processEvents()
        self.assertTrue(panel.error_label.isVisible())
        self.assertEqual(panel.error_label.palette().color(QPalette.WindowText).name(), "#ffb3a9")


if __name__ == "__main__":
    unittest.main()
