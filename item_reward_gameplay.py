"""Game-owned reward choices and win-only inventory carryover."""
from dataclasses import dataclass

from item_ui import InlineItemDraftPage
from items import ITEM_CATALOGUE, InventoryError
from progression import ProfileError


@dataclass(frozen=True)
class LoanContext:
    run_id: str
    day: int
    phase: str
    actor_body_id: str
    night_action: object = None


class ItemRewardGameplay:
    def pocket_slot_available(self):
        if self._pocket_pending is not None or self.pending_banked_rewards:
            return False
        try:
            return self.profile_store.read_banked_item() is None
        except ProfileError:
            return False

    def remember_reward_event(self, event):
        if event.event_type == "pocket_item_banked":
            self._pocket_pending = (event.event_id, self.run_id, event.message)
            self.record_history(
                f"You stored {ITEM_CATALOGUE[event.message].name} in Pocket Dimension. "
                "It will reach your next eligible run if you win this one.", display=True)
        elif event.event_type == "legendary_gift_granted":
            self.record_history(
                f"Golden Handshake gave you {ITEM_CATALOGUE[event.message].name}.", display=True)

    def begin_special_item_reward(self, events, night_action):
        if not any(event.event_type == "legendary_loan_offered" for event in events):
            return False
        self._loan_context = LoanContext(
            self.run_id, self.round_number, self.phase, self.body_id(self.player_name), night_action)
        self.show_loan_offer()
        return True

    def loan_offer_is_current(self, offer_id):
        context = self._loan_context
        offer = self.item_drafts.pending_offer if self.item_drafts is not None else None
        return (context is not None and not self.game_over and self.player_alive
                and (context.run_id, context.day, context.phase, context.actor_body_id) ==
                    (self.run_id, self.round_number, self.phase, self.body_id(self.player_name))
                and offer is not None and offer.source_kind == "loan" and offer.offer_id == offer_id)

    def show_loan_offer(self):
        offer = self.item_drafts.pending_offer
        if offer is None or not self.loan_offer_is_current(offer.offer_id):
            return
        page = InlineItemDraftPage(
            offer, ITEM_CATALOGUE, self.choose_loan_offer, self.reroll_loan_offer, self.skip_loan_offer,
            reroll_count=self.item_drafts.rerolls_remaining,
            can_reroll={slot: bool(self.item_drafts.reroll_alternatives(
                offer.offer_id, self.inventory.snapshot(), slot_index=slot))
                for slot in range(len(offer.options))},
            body_font=self.interject_input.font(), title_font=self.speaker_font,
            heading="Choose a Legendary",
            status_text=f"Accept one and forfeit two new-room rewards. Rerolls: {self.item_drafts.rerolls_remaining}.",
            leave_text="Decline the loan")
        page.help_button.hide()
        self._loan_page = page
        help_text = ("Only enabled, unlocked Legendaries in this run's frozen pool are offered. "
                     "Accepting one forfeits your next two first-visit room rewards. "
                     "Declining consumes Loan Shark but creates no debt.")
        host = self.overlay_host
        if host.current_page is None:
            opened = host.open_page(page, title="Loan Shark", help_text=help_text)
        else:
            opened = host.replace_page(page, title="Loan Shark", help_text=help_text)
        if not opened:
            page.deleteLater()
            self._loan_page = None
            self.skip_loan_offer(offer.offer_id)
            return
        bounds = self.screen().availableGeometry()
        host.resize(min(1440, max(320, bounds.width() - 40)),
                    min(860, max(320, bounds.height() - 60)))
        host.move(bounds.center() - host.rect().center())

    def choose_loan_offer(self, offer_id, slot):
        if not self.loan_offer_is_current(offer_id):
            return
        try:
            entry = self.item_drafts.choose(offer_id, slot, self.inventory)
        except InventoryError:
            return
        self.record_history(
            f"You borrowed {ITEM_CATALOGUE[entry.item_id].name}. "
            "Your next two new-room rewards repay the loan.", display=True)
        self.trace_action("legendary_loan_accepted", offer_id=offer_id, entry=entry)
        self.queue_progress("legendary_loan_accepted")
        self.finish_loan_offer()

    def reroll_loan_offer(self, offer_id, slot):
        if not self.loan_offer_is_current(offer_id):
            return
        try:
            self.item_drafts.reroll(offer_id, slot, self.inventory.snapshot())
        except InventoryError:
            return
        self.show_loan_offer()

    def skip_loan_offer(self, offer_id):
        if not self.loan_offer_is_current(offer_id):
            return
        self.item_drafts.skip(offer_id)
        self.record_history("You declined Loan Shark's offer.", display=True)
        self.finish_loan_offer()

    def finish_loan_offer(self):
        context = self._loan_context
        self._loan_context = None
        self._loan_page = None
        self.inventory_page = None
        if self.overlay_host.current_title == "Loan Shark":
            self.overlay_host.close_page()
        if context is None:
            return
        if context.night_action is not None:
            self.advance_reactive_world(
                context.night_action.ended_minute, lambda: self.finish_night_item(context.night_action))
        else:
            self.restore_conversation_decision()
            self.update_inventory_button()
            self.maybe_prepare_next_turn()
        self.overlay_host.resume_unlocks()

    def cancel_loan_offer(self):
        self._loan_context = None
        self._loan_page = None
        offer = self.item_drafts.pending_offer if self.item_drafts is not None else None
        if offer is not None and offer.source_kind == "loan":
            self.item_drafts.skip(offer.offer_id)
        if hasattr(self, "overlay_host") and self.overlay_host.current_title == "Loan Shark":
            self.overlay_host.close_page()

    def complete_pocket_run(self, won):
        pending = self._pocket_pending
        self._pocket_pending = None
        if pending is not None and won and pending not in self.pending_banked_rewards:
            self.pending_banked_rewards.append(pending)
        if won and len(self.inventory.snapshot().item_ids) >= 3:
            self.queue_progress("victory_three_unused_item_types")
        self.retry_pending_banked_rewards()

    def retry_pending_banked_rewards(self):
        while self.pending_banked_rewards:
            bank_id, run_id, item_id = self.pending_banked_rewards[0]
            try:
                self.profile_store.bank_item(bank_id, run_id, item_id)
            except ProfileError as error:
                self.show_profile_error(str(error))
                return False
            self.pending_banked_rewards.pop(0)
        return True

    def deliver_banked_reward(self):
        if (self.item_drafts is None or self.game_over
                or self.phase in {"start", "restarting", "closed", "game_over"}):
            return True
        if not self.retry_pending_banked_rewards():
            self._bank_delivery_pending = True
            return False
        try:
            held = self.inventory.snapshot().item_ids
            eligible = tuple(item_id for item_id in self.run_item_pool if item_id not in held)
            claim = self.profile_store.claim_banked_item(self.run_id, eligible)
        except ProfileError as error:
            self._bank_delivery_pending = True
            self.show_profile_error(str(error))
            return False
        self._bank_delivery_pending = False
        if claim is not None:
            before = self.inventory.snapshot().item_ids
            entry = self.inventory.grant_once(claim.receipt_id, claim.item_id)
            if entry.item_id not in before:
                self.record_history(
                    f"Pocket Dimension delivered {ITEM_CATALOGUE[entry.item_id].name}.", display=True)
        self.update_inventory_button()
        return True
