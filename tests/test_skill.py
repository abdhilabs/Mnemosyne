import pathlib
import unittest


ROOT = pathlib.Path(__file__).resolve().parents[1]
SKILL = ROOT / "skills" / "mnemosyne-sync" / "SKILL.md"


class MnemosyneSyncSkillTests(unittest.TestCase):
    def test_skill_has_valid_metadata_and_completion_states(self):
        text = SKILL.read_text()
        self.assertTrue(text.startswith("---\n"))
        self.assertIn("name: mnemosyne-sync\n", text)
        self.assertIn("description: Use for Honcho session sync and coverage checks.\n", text)
        for status in ("synced", "already covered", "updated", "not synced"):
            self.assertIn(f"`{status}`", text)

    def test_family_privacy_and_verified_readback_are_required(self):
        text = SKILL.read_text().lower()
        self.assertIn("person scope", text)
        self.assertIn("shared scope", text)
        self.assertIn("verify by reading or searching honcho again", text)
        self.assertIn("never write credentials", text)

    def test_covers_non_coding_sessions_and_end_of_session(self):
        text = SKILL.read_text().lower()
        self.assertIn("not just coding", text)
        self.assertIn("end of every substantive session", text)
        self.assertIn("coding agents", text)
        self.assertIn("nouride", text)


if __name__ == "__main__":
    unittest.main()
