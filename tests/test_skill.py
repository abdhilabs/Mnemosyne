import pathlib
import unittest


ROOT = pathlib.Path(__file__).resolve().parents[1]
SKILL = ROOT / "skills" / "mnemosyne-sync" / "SKILL.md"
GUIDE = ROOT / "AGENTS.md"


class MnemosyneSyncSkillTests(unittest.TestCase):
    def test_skill_metadata_and_completion_states(self):
        text = SKILL.read_text()
        frontmatter = text.split("---", 2)[1]
        self.assertIn("name: mnemosyne-sync", frontmatter)
        self.assertRegex(frontmatter, r"(?m)^description: .{1,60}$")
        for status in ("synced", "already covered", "updated", "not synced"):
            self.assertIn(f"`{status}`", text)

    def test_provider_neutral_and_readback_verified(self):
        text = SKILL.read_text().lower()
        self.assertIn("configured memory provider", text)
        self.assertIn("honcho is the default example, not a requirement", text)
        self.assertIn("verify by reading or searching the same provider again", text)
        self.assertIn("never write credentials", text)

    def test_privacy_scope_and_all_session_coverage(self):
        text = SKILL.read_text().lower()
        self.assertIn("person/project/shared scope", text)
        self.assertIn("end of every substantive session", text)
        self.assertIn("regardless of agent or domain", text)

    def test_public_repo_guidance_is_not_user_specific(self):
        text = GUIDE.read_text().lower()
        self.assertIn("does not assume a particular user, organization, agent product, or memory backend", text)


if __name__ == "__main__":
    unittest.main()
