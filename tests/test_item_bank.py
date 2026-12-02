"""Atomic, recoverable cross-run item banking without unlock bypasses."""
from dataclasses import FrozenInstanceError
import json
import multiprocessing
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from progression import ContentDefinition, ProfileError, ProfileStore, ProgressEvent, UnlockRule


CATALOGUE = (ContentDefinition("starter", "item", True),
             ContentDefinition("reward", "item", False, UnlockRule("win", 1)),
             ContentDefinition("weapon", "weapon", True))


def _claim_process(path, run_id, start, results):
    try:
        if not start.wait(5):
            raise RuntimeError("Claim process was not released")
        claim = ProfileStore(path, CATALOGUE, lock_timeout=5).claim_banked_item(run_id, {"starter"})
        results.put(None if claim is None else (claim.run_id, claim.receipt_id))
    except Exception as error:
        results.put((type(error).__name__, str(error)))


class ItemBankTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name) / "profile.json"
        self.store = ProfileStore(self.path, CATALOGUE)

    def document(self):
        return json.loads(self.path.read_text(encoding="utf-8"))

    def rewrite(self, document):
        self.path.write_text(json.dumps(document), encoding="utf-8")

    def test_missing_read_creates_no_directory_or_profile(self):
        path = self.path.parent / "missing" / "profile.json"
        self.assertIsNone(ProfileStore(path, CATALOGUE).read_banked_item())
        self.assertFalse(path.parent.exists())

    def test_bank_restart_claim_and_replay_after_claim_never_resurrects(self):
        banked = self.store.bank_item("bank-a", "winner", "starter")
        self.assertEqual(self.store.read_banked_item(), banked)
        with self.assertRaises(FrozenInstanceError):
            banked.item_id = "other"
        reopened = ProfileStore(self.path, CATALOGUE)
        claim = reopened.claim_banked_item("later-run", {"starter"})
        self.assertEqual((claim.bank_id, claim.source_run_id, claim.item_id, claim.run_id),
                         ("bank-a", "winner", "starter", "later-run"))
        self.assertTrue(claim.receipt_id)
        self.assertIsNone(reopened.read_banked_item())
        before = self.path.read_bytes()
        with patch("progression.os.replace", side_effect=AssertionError("Replay wrote profile")):
            self.assertEqual(reopened.claim_banked_item("later-run", set()), claim)
            self.assertEqual(reopened.bank_item("bank-a", "winner", "starter"), banked)
        self.assertEqual(self.path.read_bytes(), before)
        self.assertIsNone(reopened.read_banked_item())

    def test_cannot_overwrite_or_change_a_receipt_payload_even_after_claim(self):
        self.store.bank_item("bank-a", "winner", "starter")
        before = self.path.read_bytes()
        for arguments in (("bank-b", "winner", "starter"), ("bank-a", "other", "starter"),
                          ("bank-a", "winner", "reward")):
            with self.assertRaises(ProfileError):
                self.store.bank_item(*arguments)
            self.assertEqual(self.path.read_bytes(), before)
        self.store.claim_banked_item("later", {"starter"})
        with self.assertRaises(ProfileError):
            self.store.bank_item("bank-a", "different", "starter")
        self.assertIsNone(self.store.read_banked_item())

    def test_replayed_old_save_does_not_overwrite_a_new_pending_item(self):
        old = self.store.bank_item("first", "winner", "starter")
        first_claim = self.store.claim_banked_item("later", {"starter"})
        newer = self.store.bank_item("second", "second-winner", "starter")
        self.assertEqual(self.store.bank_item("first", "winner", "starter"), old)
        self.assertEqual(self.store.claim_banked_item("later", {"starter"}), first_claim)
        self.assertEqual(self.store.read_banked_item(), newer)

    def test_self_claim_and_current_run_pool_exclusion_retain_bank(self):
        pending = self.store.bank_item("bank", "winner", "starter")
        for run_id, eligible in (("winner", {"starter"}), ("later", set()), ("later", {"other"})):
            before = self.path.read_bytes()
            self.assertIsNone(self.store.claim_banked_item(run_id, eligible))
            self.assertEqual(self.store.read_banked_item(), pending)
            self.assertEqual(self.path.read_bytes(), before)

    def test_unknown_locked_weapon_and_disabled_items_cannot_be_banked(self):
        for item in ("missing", "reward", "weapon"):
            with self.assertRaises(ProfileError):
                self.store.bank_item("bank", "winner", item)
        self.assertFalse(self.path.exists())
        self.store.record(ProgressEvent("winner", 1, "win"))
        self.store.set_item_enabled("reward", False)
        before = self.path.read_bytes()
        with self.assertRaises(ProfileError):
            self.store.bank_item("bank", "winner", "reward")
        self.assertEqual(self.path.read_bytes(), before)

    def test_claim_disabled_locked_or_unknown_item_holds_pending_until_eligible(self):
        self.store.record(ProgressEvent("winner", 1, "win"))
        pending = self.store.bank_item("bank", "winner", "reward")
        self.store.set_item_enabled("reward", False)
        self.assertIsNone(self.store.claim_banked_item("later", {"reward"}))
        self.store.set_item_enabled("reward", True)
        without_item = ProfileStore(self.path, (CATALOGUE[0],))
        self.assertIsNone(without_item.claim_banked_item("later", {"reward"}))
        document = self.document()
        document["unlocked"] = []
        self.rewrite(document)
        self.assertIsNone(self.store.claim_banked_item("later", {"reward"}))
        self.assertEqual(self.store.read_banked_item(), pending)
        self.store.record(ProgressEvent("new-winner", 1, "win"))
        claim = self.store.claim_banked_item("later", {"reward"})
        self.assertEqual(claim.item_id, "reward")
        self.store.set_item_enabled("reward", False)
        self.assertEqual(self.store.claim_banked_item("later", set()), claim)

    def test_newly_default_item_ignores_legacy_disabled_flag_for_bank_and_claim(self):
        self.store.record(ProgressEvent("winner", 1, "win"))
        self.store.set_item_enabled("reward", False)
        promoted = ProfileStore(self.path, (CATALOGUE[0], ContentDefinition("reward", "item", True), CATALOGUE[2]))
        before = self.path.read_bytes()
        self.assertIn("reward", promoted.item_pool())
        self.assertEqual(self.path.read_bytes(), before)
        promoted.bank_item("bank", "winner", "reward")
        claim = promoted.claim_banked_item("later", {"reward"})
        self.assertEqual(claim.item_id, "reward")
        self.assertIn("reward", promoted.read().disabled_items)

    def test_bank_and_progress_writes_preserve_each_others_unknown_fields(self):
        self.store.record(ProgressEvent("winner", 1, "win"))
        document = self.document()
        document["future_setting"] = {"opaque": [1, 2, 3]}
        self.rewrite(document)
        self.store.bank_item("bank", "winner", "reward")
        bank = self.document()["item_bank"]
        self.store.record(ProgressEvent("later", 1, "other"))
        self.store.set_item_enabled("reward", False)
        self.assertEqual(self.document()["item_bank"], bank)
        self.store.set_item_enabled("reward", True)
        self.store.claim_banked_item("later", {"reward"})
        final = self.document()
        self.assertEqual(final["future_setting"], document["future_setting"])
        self.assertEqual(final["counters"], {"win": 1, "other": 1})
        self.assertIn("reward", final["unlocked"])

    def test_corrupt_bank_is_rejected_by_every_profile_path_without_writes(self):
        self.store.bank_item("bank", "winner", "starter")
        valid = self.document()
        for invalid in (None, [], {}, {"pending": None, "stored_receipts": [], "claims": {}},
                        {"pending": None, "stored_receipts": valid["item_bank"]["stored_receipts"], "claims": {}},
                        {"pending": {"bank_id": "missing"}, "stored_receipts": {}, "claims": {}}):
            self.rewrite({**valid, "item_bank": invalid})
            before = self.path.read_bytes()
            for operation in (self.store.read_banked_item, self.store.read,
                              lambda: self.store.bank_item("another", "winner", "starter"),
                              lambda: self.store.claim_banked_item("later", {"starter"}),
                              lambda: self.store.record(ProgressEvent("later", 1, "other"))):
                with self.assertRaises(ProfileError):
                    operation()
                self.assertEqual(self.path.read_bytes(), before)

    def test_failed_atomic_bank_and_claim_preserve_old_bytes_and_retry(self):
        self.store.record(ProgressEvent("winner", 1, "win"))
        before = self.path.read_bytes()
        with patch("progression.os.replace", side_effect=OSError("Simulated disk failure")):
            with self.assertRaises(ProfileError):
                self.store.bank_item("bank", "winner", "starter")
        self.assertEqual(self.path.read_bytes(), before)
        pending = self.store.bank_item("bank", "winner", "starter")
        before = self.path.read_bytes()
        with patch("progression.os.replace", side_effect=OSError("Simulated disk failure")):
            with self.assertRaises(ProfileError):
                self.store.claim_banked_item("later", {"starter"})
        self.assertEqual(self.path.read_bytes(), before)
        self.assertEqual(self.store.read_banked_item(), pending)
        claim = self.store.claim_banked_item("later", {"starter"})
        self.assertEqual(self.store.claim_banked_item("later", {"starter"}), claim)
        self.assertEqual(list(self.path.parent.glob(".profile.json.*.tmp")), [])

    def test_competing_processes_claim_once_and_same_run_replays_same_receipt(self):
        for shared_run in (False, True):
            with self.subTest(shared_run=shared_run):
                path = self.path.parent / f"race-{shared_run}.json"
                store = ProfileStore(path, CATALOGUE)
                store.bank_item("bank", "winner", "starter")
                context = multiprocessing.get_context("spawn")
                start, results = context.Event(), context.Queue()
                processes = [context.Process(target=_claim_process, args=(
                    str(path), "same-run" if shared_run else f"run-{index}", start, results)) for index in range(3)]
                try:
                    for process in processes:
                        process.start()
                    start.set()
                    messages = [results.get(timeout=15) for _ in processes]
                    for process in processes:
                        process.join(timeout=5)
                        self.assertEqual(process.exitcode, 0)
                    claims = [message for message in messages if message is not None]
                    self.assertEqual(len(claims), 3 if shared_run else 1)
                    self.assertEqual(len(set(claims)), 1)
                    self.assertTrue(claims[0][1].startswith("item-bank:"))
                    self.assertIsNone(store.read_banked_item())
                finally:
                    for process in processes:
                        if process.pid is not None:
                            if process.is_alive():
                                process.terminate()
                            process.join(timeout=5)
                    results.close()
                    results.join_thread()


if __name__ == "__main__":
    unittest.main()
