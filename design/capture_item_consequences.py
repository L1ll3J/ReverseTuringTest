"""Capture item consequences UI using real widgets and offline service doubles."""
import argparse
from contextlib import ExitStack
import json
import os
from pathlib import Path
import random
import socket
import sys
import tempfile
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
if sys.platform == "win32":
    os.environ.setdefault("QT_QPA_FONTDIR", "C:/Windows/Fonts")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from PyQt5.QtCore import QCoreApplication, QEvent, QRect
from PyQt5.QtTest import QTest
from PyQt5.QtWidgets import QApplication, QGridLayout, QLabel, QVBoxLayout, QWidget

import main as game
from content import ITEM_UNLOCK_RULES
from item_ui import item_pixmap, item_sprite
from items import DraftState, ITEM_CATALOGUE
from night_decisions import NightPlan, NightReaction
from progression import ProgressEvent

SIZES = ((1280, 720), (1920, 1080), (2560, 1440))
NEW_ITEMS = ("straw_poll", "golden_handshake", "backwards_crown", "compulsory_attendance",
             "can_of_laughter", "borrowed_time", "pocket_dimension", "deepfake_photo")


def capture(output):
    output = output.resolve()
    root = Path(__file__).resolve().parents[1]
    if output == root or root in output.parents:
        raise ValueError("Capture output must be outside the source checkout")
    output.mkdir(parents=True, exist_ok=True)
    app = QApplication.instance() or QApplication(["Offline item consequences capture"])
    app.setQuitOnLastWindowClosed(False)
    report = {"screenshots": [], "measurements": [], "limitations": [
        "Model, microphone and media behavior are not exercised.",
        "Screen dimensions are logical Qt window sizes on the offscreen platform."]}

    def settle():
        app.processEvents()
        QTest.qWait(30)
        app.processEvents()

    def screen_size(width, height):
        return patch.object(type(window.screen()), "availableGeometry", return_value=QRect(0, 0, width, height))

    def save(widget, name):
        settle()
        destination = output / (name + ".png")
        if not widget.grab().save(str(destination)):
            raise OSError(f"Cannot save {destination}")
        report["screenshots"].append(str(destination))

    def fields_fit(page, prefixes):
        result = []
        for label in page.findChildren(QLabel):
            if label.objectName().startswith(prefixes) and not label.isHidden():
                required = label.heightForWidth(label.width())
                result.append({"name": label.objectName(), "size": [label.width(), label.height()],
                               "required_height": required})
                if required > label.height():
                    raise AssertionError(f"Clipped text: {label.objectName()}")
        return result

    def immediate(window, operation, on_success, status, *, guard=None, trace_task=None):
        if guard is None or guard():
            on_success(operation(None))

    sprite_sheet = QWidget()
    sprite_sheet.setStyleSheet("QWidget { background: #000; color: #eee; }")
    sprite_layout = QGridLayout(sprite_sheet)
    report["assets"] = {}
    for index, item in enumerate((*NEW_ITEMS, "watch_this_drive")):
        pixmap = item_pixmap(item)
        if pixmap.isNull():
            raise AssertionError(f"Missing sprite: {item}")
        image = pixmap.toImage()
        if not image.hasAlphaChannel():
            raise AssertionError(f"Sprite has no transparency: {item}")
        report["assets"][item] = {"size": [pixmap.width(), pixmap.height()], "alpha": True}
        cell = QWidget()
        column = QVBoxLayout(cell)
        column.addWidget(item_sprite(item, size=64))
        column.addWidget(QLabel(ITEM_CATALOGUE[item].name))
        sprite_layout.addWidget(cell, index // 3, index % 3)
    sprite_sheet.show()
    save(sprite_sheet, "sprites-at64px")
    sprite_sheet.close()
    sprite_sheet.deleteLater()

    with tempfile.TemporaryDirectory() as directory, ExitStack() as stack:
        stack.enter_context(patch.dict(os.environ, {
            "OPENAI_API_KEY": "", "ALIBAI_DEV_MODE": "0",
            "ALIBAI_PROFILE_PATH": str(Path(directory) / "profile.json"),
            "ALIBAI_SETTINGS_PATH": str(Path(directory) / "settings.ini")}))
        stack.enter_context(patch.object(socket.socket, "connect", side_effect=AssertionError("Offline capture")))
        stack.enter_context(patch.object(game, "QMediaPlayer"))
        stack.enter_context(patch.object(game.GameWindow, "maybe_prepare_next_turn"))
        stack.enter_context(patch.object(game.GameWindow, "run_conversation_loop"))
        stack.enter_context(patch.object(game.GameWindow, "run_single_response"))
        stack.enter_context(patch.object(game.GameWindow, "submit_night_decision", immediate))
        stack.enter_context(patch.object(game.AIRuntime, "plan_night", side_effect=lambda context, rooms, reserved_room=None, **kw:
            NightPlan((reserved_room,) if reserved_room else tuple(rooms))))
        stack.enter_context(patch.object(game.AIRuntime, "react_night", side_effect=lambda context, situation, **kw:
            NightReaction("leave", situation.destinations[0], True) if situation.must_leave else NightReaction("stay", None, False)))
        window = game.GameWindow()
        try:
            window.showNormal()
            window.show_menu_tab("items")
            for width, height in SIZES:
                window.resize(width, height)
                settle()
                panel = window.item_catalogue
                for item in ("borrowed_time", "deepfake_photo", "straw_poll"):
                    panel.scroll.ensureWidgetVisible(panel.cards[item])
                    panel._inspect(item)
                    save(window, f"catalogue-locked-{item}-{width}x{height}")
                report["measurements"].append({"screen": "catalogue-locked", "size": [width, height],
                    "horizontal_scroll": panel.scroll.horizontalScrollBar().maximum()})
            for sequence, event in enumerate(sorted({rule.event_type for rule in ITEM_UNLOCK_RULES.values()}), 1):
                window.profile_store.record(ProgressEvent("capture", sequence, event))
            window.load_profile()
            window.show_menu_tab("items")
            for width, height in SIZES:
                window.resize(width, height)
                settle()
                panel = window.item_catalogue
                for item in NEW_ITEMS:
                    panel.scroll.ensureWidgetVisible(panel.cards[item])
                    panel._inspect(item)
                    save(window, f"catalogue-{item}-{width}x{height}")
                    for label in (panel.detail_name, panel.detail_description, panel.detail_flavour, panel.detail_goal):
                        if not label.isHidden() and label.height() < label.heightForWidth(label.width()):
                            raise AssertionError(f"Clipped catalogue details: {item}")
            window.show_menu_tab("play")
            window.player_name_input.setText("Alex")
            with patch.object(game.NPCItemState, "allocate", return_value=game.NPCItemState()):
                window.start_game()
            window.phase = "conversation"
            window.round_number = 1
            window.advance_love_histories(discussion=True)
            legendaries = ("borrowed_time", "pocket_dimension", "backwards_crown")
            for count in (1, 2, 3):
                for width, height in SIZES:
                    window.resize(width, height)
                    window.run_item_pool = legendaries[:count]
                    window.item_drafts = DraftState(window.player_owner_id, window.run_item_pool, random.Random(0))
                    entry = window.inventory.grant("loan_shark")
                    with screen_size(width, height):
                        if not window.use_inventory_item(entry.instance_id):
                            raise AssertionError("Real Loan Shark use failed")
                    settle()
                    page = window._loan_page
                    if page is None or window.overlay_host.current_page is not page:
                        raise AssertionError("Loan Shark reward overlay did not open")
                    save(window.overlay_host, f"loan-{count}-choices-{width}x{height}")
                    report["measurements"].append({"screen": "loan", "size": [width, height], "choices": count,
                        "overlay_size": [window.overlay_host.width(), window.overlay_host.height()],
                        "horizontal_scroll": page.scroll.horizontalScrollBar().maximum(),
                        "vertical_scroll": page.scroll.verticalScrollBar().maximum(),
                        "fields": fields_fit(page, ("inlineItemName_", "inlineItemDescription_", "inlineItemFlavour_"))})
                    window.overlay_host.close_page()
            window.inventory.grant("banana")
            pocket = window.inventory.grant("pocket_dimension")
            window.inventory.grant("deepfake_photo")
            for width, height in SIZES:
                window.resize(width, height)
                with screen_size(width, height):
                    window.open_inventory()
                settle()
                page = window.inventory_page
                box = page.target_boxes[pocket.instance_id]
                if box.count() != 2:
                    raise AssertionError("Pocket Dimension must offer the other two inventory items")
                page.scroll.ensureWidgetVisible(page.use_buttons[pocket.instance_id])
                save(window.overlay_host, f"inventory-pocket-{width}x{height}")
                report["measurements"].append({"screen": "inventory", "size": [width, height],
                    "overlay_size": [window.overlay_host.width(), window.overlay_host.height()],
                    "horizontal_scroll": page.scroll.horizontalScrollBar().maximum(),
                    "fields": fields_fit(page, ("inventoryName_", "inventoryDescription_", "inventoryFlavour_"))})
                window.overlay_host.close_page()
            (output / "layout-report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
            print(output)
        finally:
            window.close()
            window.deleteLater()
            QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)
            app.processEvents()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=Path(tempfile.gettempdir()) / "alibai-consequences-ui-captures")
    capture(parser.parse_args().output)
