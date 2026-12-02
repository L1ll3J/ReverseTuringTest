"""Canonical tier names reach visual, keyboard and screen-reader item surfaces."""
import os
from pathlib import Path
import sys
import unittest
from unittest.mock import Mock

os.environ["QT_QPA_PLATFORM"] = "offscreen"
if sys.platform == "win32":
    os.environ.setdefault("QT_QPA_FONTDIR", "C:/Windows/Fonts")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from PyQt5.QtCore import QCoreApplication, QEvent, Qt
from PyQt5.QtGui import QColor, QFont, QPalette
from PyQt5.QtWidgets import QApplication, QLabel

from content import UNLOCK_GOALS
from item_catalogue_ui import ItemCataloguePanel
from item_ui import InlineItemDraftPage, InventoryPage, RARITY_COLORS
from items import DraftOffer, InventoryEntry, ITEM_CATALOGUE, RARITY_WEIGHTS
from progression import ProfileSnapshot
from rarity import RARITY_NAMES, rarity_name
from unlock_ui import UnlockPage, UnlockPresentation, unlock_presentation


class RarityPresentationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication(["rarity-presentation"])
        cls.app.setQuitOnLastWindowClosed(False)

    def setUp(self):
        self.widgets = []
        self.body = QFont("Segoe UI")
        self.body.setPixelSize(18)
        self.title = QFont("Courier New")
        self.title.setPixelSize(12)
        self.cases = (("banana", "Common"), ("throw_voice", "Uncommon"),
                      ("blood_capsule", "Epic"), ("guardian_angel", "Legendary"))

    def tearDown(self):
        for widget in self.widgets:
            widget.close()
            widget.deleteLater()
        QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)

    def test_canonical_names_keep_the_existing_storage_tiers_and_weights(self):
        self.assertEqual(dict(RARITY_NAMES), {"green": "Common", "blue": "Uncommon",
                                            "purple": "Epic", "gold": "Legendary"})
        self.assertEqual(dict(RARITY_WEIGHTS), {"green": 40, "blue": 30, "purple": 20, "gold": 10})
        with self.assertRaises(KeyError):
            rarity_name("unknown")

    def test_catalogue_inspector_and_accessible_cards_use_names_for_all_tiers(self):
        panel = ItemCataloguePanel(ITEM_CATALOGUE, ProfileSnapshot(), UNLOCK_GOALS, Mock(),
                                   self.body, title_font=self.title)
        self.widgets.append(panel)
        panel.resize(1280, 720)
        panel.show()
        self.app.processEvents()
        for item_id, name in self.cases:
            with self.subTest(item=item_id):
                panel._inspect(item_id)
                self.assertEqual(panel.detail_status.text(), name)
                self.assertTrue(panel.detail_status.isVisible())
                self.assertNotIn("Default", panel.detail_status.text())
                self.assertTrue(panel.cards[item_id].accessibleDescription().startswith(name + " tier."))
                self.assertNotIn(ITEM_CATALOGUE[item_id].rarity.capitalize() + " /", panel.detail_status.text())

    def test_inventory_reveals_the_same_tier_names_without_replacing_effect_text(self):
        entries = tuple(InventoryEntry(item, item) for item, _ in self.cases)
        page = InventoryPage(entries, ITEM_CATALOGUE, (("dave", "Dave"),), Mock(),
                             body_font=self.body, title_font=self.title)
        self.widgets.append(page)
        for item_id, name in self.cases:
            with self.subTest(item=item_id):
                tier = page.findChild(QLabel, "inventoryRarity_" + item_id)
                self.assertEqual(tier.text(), name)
                self.assertEqual(tier.textFormat(), Qt.PlainText)
                self.assertEqual(page.findChild(QLabel, "inventoryDescription_" + item_id).text(),
                                 ITEM_CATALOGUE[item_id].description)

    def test_unlock_celebration_uses_named_item_rarity_and_keeps_weapon_category(self):
        for item_id, name in self.cases:
            with self.subTest(item=item_id):
                presentation = unlock_presentation(item_id, (), ITEM_CATALOGUE)
                page = UnlockPage(presentation, Mock(), body_font=self.body, title_font=self.title)
                self.widgets.append(page)
                self.assertEqual(presentation.category, "Item")
                self.assertEqual(page.findChild(QLabel, "unlockCategory").text(), name + " Item")
        weapon = UnlockPage(UnlockPresentation("bare", "Weapon", "Bare Hands", "Effect.", ""), Mock())
        self.widgets.append(weapon)
        self.assertEqual(weapon.findChild(QLabel, "unlockCategory").text(), "Weapon")

    def test_unlock_explains_the_completed_challenge_and_rarity_colour(self):
        for item_id in ('thunder_bottle', 'presidential_decree', 'backwards_crown'):
            with self.subTest(item=item_id):
                presentation = unlock_presentation(item_id, (), ITEM_CATALOGUE)
                page = UnlockPage(presentation, Mock(), body_font=self.body, title_font=self.title)
                self.widgets.append(page)
                page.resize(620, 520)
                page.show()
                self.app.processEvents()
                self.assertEqual(presentation.unlock_goal, UNLOCK_GOALS[item_id])
                self.assertEqual(page.challenge_label.text(), UNLOCK_GOALS[item_id])
                self.assertEqual(page.findChild(QLabel, 'unlockChallengeHeading').text(), 'Challenge completed')
                self.assertNotEqual(page.challenge_label.parent(), page.effect_label.parent())
                status = page.findChild(QLabel, 'unlockAvailability')
                self.assertNotEqual(status.parent(), page.challenge_label.parent())
                self.assertNotEqual(status.parent(), page.effect_label.parent())
                self.assertEqual(page.challenge_label.textFormat(), Qt.PlainText)
                expected = QColor(RARITY_COLORS[presentation.rarity])
                self.assertEqual(page.name_label.palette().color(QPalette.WindowText), expected)
                self.assertEqual(page.sprite.accent, expected)
                self.assertEqual(page.scroll.horizontalScrollBar().maximum(), 0)
                self.assertTrue(page.rect().contains(page.continue_button.geometry()))
        weapon = unlock_presentation('knife', ({'id': 'knife', 'name': 'Knife',
            'desc': 'Effect.', 'image': ''},), {})
        self.assertEqual(weapon.unlock_goal, UNLOCK_GOALS['knife'])

    def test_reward_footer_and_reroll_explain_the_same_named_rarity(self):
        for item_id, name in self.cases:
            with self.subTest(item=item_id):
                options = (item_id, "muffle", "spare_paper")
                page = InlineItemDraftPage(DraftOffer("offer-" + item_id, "", options, night_number=1),
                    ITEM_CATALOGUE, Mock(), Mock(), Mock(), reroll_count=1, can_reroll=True,
                    body_font=self.body, title_font=self.title)
                self.widgets.append(page)
                page.resize(1280, 650)
                page.show()
                self.app.processEvents()
                tier = page.findChild(QLabel, "inlineItemRarity_0")
                self.assertEqual(tier.text(), name)
                self.assertTrue(tier.isVisible())
                self.assertTrue(page.take_buttons[0].accessibleDescription().startswith(name + " item."))
                self.assertIn("another " + name + " item", page.reroll_buttons[0].toolTip())
                self.assertIn("same rarity", page.help_label.text())
                self.assertNotIn("green", page.help_label.text().lower())
                self.assertEqual(page.scroll.horizontalScrollBar().maximum(), 0)
                self.assertEqual(page.scroll.verticalScrollBar().maximum(), 0)
                self.assertGreaterEqual(tier.width(), tier.fontMetrics().horizontalAdvance(name))


if __name__ == "__main__":
    unittest.main()
