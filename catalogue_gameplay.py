"""Discussion item observations and private emotional stages owned by minds."""
from dataclasses import replace

from ai_context import CurrentFeeling, FeelingKind, MemoryRecord
from love_potion import LovePotionHistory
from private_experiences import PrivateExperienceStage, PrivateExperienceStore


def finish_open_stages(store, day):
    for stage in store.stages:
        if stage.closed_round is None:
            store = store.finish(stage.stage_id, day)
    return store


class CatalogueGameplay:
    def apply_catalogue_event(self, event, personal_data, personal_handle):
        if event.event_type in {"spite_applied", "love_potion_applied"} and personal_data is not None:
            store = personal_data.get("spite_history", PrivateExperienceStore())
            personal_data["spite_history"] = finish_open_stages(store, event.day)
            if event.event_type == "spite_applied":
                love = personal_data.get("love_history", LovePotionHistory())
                personal_data["love_history"] = replace(
                    love, experiences=finish_open_stages(love.experiences, event.day), pending=None)
                personal_data["spite_history"] = personal_data["spite_history"].start(PrivateExperienceStage(
                    event.event_id + ":spite", event.day, CurrentFeeling(FeelingKind.SPITE, event.subject_name),
                    f"You felt intense resentment towards {event.subject_name}. The feeling later subsided; you remember experiencing it.",
                    event.subject_body_id))
            self.invalidate_prepared_turn("current_feelings_changed", changed=True)
        elif event.event_type == "spite_expired" and personal_data is not None:
            personal_data["spite_history"] = finish_open_stages(
                personal_data.get("spite_history", PrivateExperienceStore()), event.day)
            self.invalidate_prepared_turn("current_feelings_changed", changed=True)
        elif event.event_type in {"public_punch", "public_kiss", "people_introduced"}:
            self.ensure_identity_state()
            subject_data = self.mind_data.get(event.subject_mind_id)
            subject_handle = self.label_for_mind(event.subject_mind_id)
            if event.event_type == "people_introduced":
                if personal_data is not None:
                    self.remember_private(personal_data, personal_handle, "disposition",
                        f"You were introduced to {event.subject_name} and feel a little warmer towards them.")
                if subject_data is not None:
                    self.remember_private(subject_data, subject_handle, "disposition",
                        f"You were introduced to {event.target_name} and feel a little warmer towards them.")
            else:
                verb = "punched" if event.event_type == "public_punch" else "kissed"
                if personal_data is not None:
                    self.remember_private(personal_data, personal_handle, "experience",
                        f"You felt an overwhelming impulse and {verb} {event.subject_name} in front of the group.")
                if subject_data is not None:
                    self.remember_private(subject_data, subject_handle, "experience",
                        f"{event.target_name} abruptly {verb} you in front of the group.")
        elif event.event_type == "bloodstain_cleared":
            self.invalidate_prepared_turn("visible_condition_changed", changed=True)

    def visible_catalogue_conditions(self):
        return tuple(MemoryRecord(self.round_number, "public_event",
                                  f"{self.perceived_name(body_id)}'s clothes are visibly bloodstained.",
                                  "Visible condition")
                     for body_id in self.item_rules.bloodstained_body_ids
                     if any(body.body_id == body_id and body.alive for body in self.body_states()))
