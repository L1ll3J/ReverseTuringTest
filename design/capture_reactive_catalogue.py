"""Capture the real expanded catalogue, paired inventory and rewards without services."""
import argparse
from contextlib import ExitStack
import json
import os
import random
from pathlib import Path
import socket
import sys
import tempfile
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
if sys.platform == "win32":
    os.environ.setdefault("QT_QPA_FONTDIR", "C:/Windows/Fonts")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from PyQt5.QtCore import QCoreApplication, QEvent
from PyQt5.QtGui import QPixmap
from PyQt5.QtTest import QTest
from PyQt5.QtWidgets import QApplication, QLabel

import main as game
from content import ITEM_UNLOCK_RULES
from items import DraftState
from night_decisions import NightPlan, NightReaction
from progression import ProgressEvent

NEW_ITEMS = ('cold_shower', 'proposal_ring', 'shortlist_stamp', 'show_of_hands', 'dowsing_rod', 'tin_can_chime', 'banana_peel', 'thunder_bottle', 'tea_service', 'long_stick', 'loan_shark', 'hot_potato', 'round_robin_bell', 'false_moustache')
SIZES = ((1280, 720), (1920, 1080), (2560, 1440))


def capture(output):
    output = output.resolve()
    root = Path(__file__).resolve().parents[1]
    if output == root or root in output.parents:
        raise ValueError("Capture output must be outside the source checkout")
    output.mkdir(parents=True, exist_ok=True)
    app = QApplication.instance() or QApplication(["Offline catalogue capture"])
    app.setQuitOnLastWindowClosed(False)
    report = {"screenshots": [], "sizes": [], "assets": {}}
    for item in NEW_ITEMS:
        path = root / "icons" / "items" / (item + ".png")
        pixmap = QPixmap(str(path))
        if pixmap.isNull():
            raise AssertionError(f"Missing catalogue sprite: {item}")
        report["assets"][item] = [pixmap.width(), pixmap.height()]

    def settle():
        app.processEvents()
        QTest.qWait(30)
        app.processEvents()

    def save(widget, name):
        settle()
        path = output / (name + ".png")
        if not widget.grab().save(str(path)):
            raise OSError(f"Cannot save {path}")
        report["screenshots"].append(str(path))

    def labels_fit(page, prefixes):
        return [{"name": label.objectName(), "width": label.width(), "height": label.height(),
                 "required_height": label.heightForWidth(label.width())}
                for label in page.findChildren(QLabel)
                if label.objectName().startswith(prefixes) and not label.isHidden()]

    def immediate(window, operation, on_success, status, *, guard=None, trace_task=None):
        if guard is None or guard():
            on_success(operation(None))

    with tempfile.TemporaryDirectory() as directory, ExitStack() as stack:
        stack.enter_context(patch.dict(os.environ, {"OPENAI_API_KEY": "", "ALIBAI_DEV_MODE": "0",
            "ALIBAI_PROFILE_PATH": str(Path(directory) / "profile.json"),
            "ALIBAI_SETTINGS_PATH": str(Path(directory) / "settings.ini")}))
        stack.enter_context(patch.object(socket.socket,"connect",side_effect=AssertionError("Offline capture")))
        stack.enter_context(patch.object(game,"QMediaPlayer"))
        stack.enter_context(patch.object(game.GameWindow,"maybe_prepare_next_turn"))
        stack.enter_context(patch.object(game.GameWindow,"run_conversation_loop"))
        stack.enter_context(patch.object(game.GameWindow,"submit_night_decision",immediate))
        stack.enter_context(patch.object(game.AIRuntime,"plan_night",side_effect=lambda context,rooms,reserved_room=None,**kw:
            NightPlan((reserved_room,) if reserved_room else tuple(rooms))))
        stack.enter_context(patch.object(game.AIRuntime,"react_night",side_effect=lambda context,situation,**kw:
            NightReaction("leave",situation.destinations[0],True) if situation.must_leave else NightReaction("stay",None,False)))
        window = game.GameWindow()
        try:
            window.showNormal()
            for sequence, event in enumerate(sorted({rule.event_type for rule in ITEM_UNLOCK_RULES.values()}),1):
                window.profile_store.record(ProgressEvent("capture",sequence,event))
            window.show_menu_tab("items")
            for width,height in SIZES:
                window.resize(width,height)
                settle()
                panel=window.item_catalogue
                for item in NEW_ITEMS:
                    panel.scroll.ensureWidgetVisible(panel.cards[item])
                    panel._inspect(item)
                    save(window,f"catalogue-{item}-{width}x{height}")
                    for label in (panel.detail_name,panel.detail_description,panel.detail_flavour,panel.detail_goal):
                        if not label.isHidden() and label.height() < label.heightForWidth(label.width()):
                            raise AssertionError(f"Clipped catalogue detail: {item}")
                report["sizes"].append({"width":width,"height":height,
                    "catalogue_horizontal_scroll":panel.scroll.horizontalScrollBar().maximum()})
            window.show_menu_tab("play")
            window.player_name_input.setText("Alex")
            with patch.object(game.NPCItemState,"allocate",return_value=game.NPCItemState()):
                window.start_game()
            bare = next(weapon for weapon in window.weapons if weapon["id"] == "bare")
            with patch.object(game, "DraftState", return_value=DraftState(
                    window.player_owner_id, ("blood_capsule", "thunder_bottle", "soul"), random.Random(0))):
                window.select_weapon_and_start(bare)
            for width,height in SIZES:
                window.resize(width,height)
                save(window,f"reward-playstyles-{width}x{height}")
                page=window.draft_page
                fields=labels_fit(page,("inlineItemName_","inlineItemDescription_","inlineItemFlavour_"))
                report["sizes"][SIZES.index((width,height))].update(
                    reward_horizontal_scroll=page.scroll.horizontalScrollBar().maximum(),
                    reward_vertical_scroll=page.scroll.verticalScrollBar().maximum(),reward_fields=fields,
                    reward_window_size=[window.width(),window.height()])
            if window.item_drafts.pending_offer is not None:
                window.skip_item_offer(window.item_drafts.pending_offer.offer_id)
            clock = window.tactical_night
            window.tactical_action("end", (window.run_id, window.round_number, clock.remaining, clock.location))
            if window.weapon_aftermath_panel is not None:
                window.keep_weapon_button.click()
            if window.phase != "conversation":
                raise AssertionError("Fixture did not reach the actual discussion")
            for item in NEW_ITEMS:
                window.inventory.grant(item)
            for width,height in SIZES:
                window.resize(width,height)
                window.open_inventory()
                settle()
                page=window.inventory_page
                if page is None or window.overlay_host.current_page is not page:
                    raise AssertionError("The real inventory did not open")
                for item in ("proposal_ring","shortlist_stamp"):
                    entry=next(entry for entry in window.inventory.entries if entry.item_id == item)
                    page.scroll.ensureWidgetVisible(page.use_buttons[entry.instance_id])
                    save(window.overlay_host,f"inventory-{item}-{width}x{height}")
                    if not page.secondary_target_boxes[entry.instance_id].count():
                        raise AssertionError("Pair controls lost second targets")
                report["sizes"][SIZES.index((width,height))].update(
                    inventory_horizontal_scroll=page.scroll.horizontalScrollBar().maximum(),
                    inventory_overlay_size=[window.overlay_host.width(),window.overlay_host.height()],
                    inventory_fields=labels_fit(page,("inventoryName_","inventoryDescription_","inventoryFlavour_")))
                window.overlay_host.close_page()
            (output / "layout-report.json").write_text(json.dumps(report,indent=2),encoding="utf-8")
            print(output)
        finally:
            window.close()
            window.deleteLater()
            QCoreApplication.sendPostedEvents(None,QEvent.DeferredDelete)
            app.processEvents()


if __name__ == "__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output",type=Path,default=Path(tempfile.gettempdir()) / "alibai-reactive-catalogue-captures")
    capture(parser.parse_args().output)
