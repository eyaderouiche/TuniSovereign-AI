from unittest import TestCase

from tunisovereign_core.proposal_clusterer_skill import (
    DarjaProposalClustererSkill,
)


class ProposalClustererTests(TestCase):
    def setUp(self):
        self.skill = DarjaProposalClustererSkill()

        self.source = {
            "id": 1,
            "municipality_id": 1,
            "title": (
                "Installation d'éclairage public dans le quartier"
            ),
        }

    def candidate(self, title, municipality_id=1, identifier=2):
        return {
            "id": identifier,
            "municipality_id": municipality_id,
            "title": title,
        }

    def test_french_variation(self):
        candidate = self.candidate(
            "Installer des lampadaires dans notre quartier"
        )

        result = self.skill.execute(self.source, [candidate])

        self.assertEqual(len(result["matches"]), 1)

    def test_darja_arabic(self):
        candidate = self.candidate(
            "نحبو نزيدو ضو في الحومة"
        )

        result = self.skill.execute(self.source, [candidate])

        self.assertEqual(len(result["matches"]), 1)

    def test_unrelated_proposal(self):
        candidate = self.candidate(
            "Réparation de la route du quartier"
        )

        result = self.skill.execute(self.source, [candidate])

        self.assertEqual(result["matches"], [])

    def test_other_municipality(self):
        candidate = self.candidate(
            self.source["title"],
            municipality_id=2,
        )

        result = self.skill.execute(self.source, [candidate])

        self.assertEqual(result["matches"], [])

    def test_self_is_excluded(self):
        result = self.skill.execute(
            self.source,
            [self.source],
        )

        self.assertEqual(result["matches"], [])

    def test_empty_title(self):
        result = self.skill.execute(
            self.source,
            [self.candidate("")],
        )

        self.assertEqual(result["matches"], [])

    def test_invalid_threshold(self):
        for threshold in [0, -1, 2, float("nan")]:
            with self.subTest(threshold=threshold):
                with self.assertRaises(ValueError):
                    self.skill.execute(
                        self.source,
                        [],
                        threshold=threshold,
                    )