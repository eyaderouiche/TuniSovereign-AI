from decimal import Decimal

from django.test import SimpleTestCase, TestCase

from .funding import preview_budget
from .funding_skill import QuadraticFundingMathSkill
from .models import (
    BudgetEnvelope,
    CitizenProposal,
    Contribution,
    Municipality,
    StakeholderUser,
)


class QuadraticFundingMathSkillTests(SimpleTestCase):
    def setUp(self):
        self.skill = QuadraticFundingMathSkill()

    def test_two_people_giving_ten(self):
        result = self.skill.execute({"a": "10", "b": "10"})

        self.assertEqual(
            result["direct_contributions"],
            Decimal("20.000"),
        )
        self.assertEqual(
            result["theoretical_matching"],
            Decimal("20.000"),
        )
        self.assertEqual(result["contributors_count"], 2)

    def test_one_person_giving_twenty_has_no_matching(self):
        result = self.skill.execute({"a": "20"})

        self.assertEqual(
            result["theoretical_matching"],
            Decimal("0.000"),
        )

    def test_unequal_contributions(self):
        result = self.skill.execute({"a": "1", "b": "4"})

        self.assertEqual(
            result["theoretical_matching"],
            Decimal("4.000"),
        )

    def test_no_contributions(self):
        result = self.skill.execute({})

        self.assertEqual(
            result["direct_contributions"],
            Decimal("0.000"),
        )
        self.assertEqual(
            result["theoretical_matching"],
            Decimal("0.000"),
        )

    def test_invalid_amounts_are_rejected(self):
        for value in ["0", "-1", "NaN", "Infinity", "abc", "0.0001"]:
            with self.subTest(value=value):
                with self.assertRaises(ValueError):
                    self.skill.execute({"a": value})


class BudgetFundingPreviewTests(TestCase):
    def setUp(self):
        self.city = Municipality.objects.create(
            name="Ville de test",
            governorate="Test",
            code="ville-test",
        )

        self.people = [
            StakeholderUser.objects.create_user(
                username=name,
                municipality=self.city,
                role=StakeholderUser.Role.COOP_MEMBER,
            )
            for name in ["test_a", "test_b"]
        ]

    def make_budget(self, amount):
        return BudgetEnvelope.objects.create(
            municipality=self.city,
            year=2026,
            total_amount=Decimal(amount),
        )

    def make_proposal(self, budget, cost="100"):
        proposal = CitizenProposal.objects.create(
            title="Projet de test",
            description="Données de test.",
            municipality=self.city,
            author=self.people[0],
            budget=budget,
            estimated_cost=Decimal(cost),
        )

        for person in self.people:
            Contribution.objects.create(
                proposal=proposal,
                contributor=person,
                amount=Decimal("10.000"),
            )

        return proposal

    def test_budget_is_shared_between_projects(self):
        budget = self.make_budget("10")
        self.make_proposal(budget)
        self.make_proposal(budget)

        result = preview_budget(budget.pk)

        self.assertEqual(
            result["total_matching_simulated"],
            Decimal("10.000"),
        )
        self.assertTrue(all(
            row["simulated_matching"] == Decimal("5.000")
            for row in result["proposals"]
        ))

    def test_matching_does_not_exceed_project_need(self):
        budget = self.make_budget("1000")
        self.make_proposal(budget, cost="25")

        result = preview_budget(budget.pk)

        self.assertEqual(
            result["proposals"][0]["simulated_matching"],
            Decimal("5.000"),
        )
        self.assertEqual(
            result["proposals"][0]["simulated_total"],
            Decimal("25.000"),
        )

    def test_rounding_preserves_shared_budget(self):
        budget = self.make_budget("1")

        for _ in range(3):
            self.make_proposal(budget)

        result = preview_budget(budget.pk)

        self.assertEqual(
            result["total_matching_simulated"],
            Decimal("0.999"),
        )
        self.assertEqual(
            result["unallocated_pool"],
            Decimal("0.001"),
        )

    def test_overfunded_input_is_rejected(self):
        budget = self.make_budget("1000")
        self.make_proposal(budget, cost="15")

        with self.assertRaises(ValueError):
            preview_budget(budget.pk)

    def test_preview_is_repeatable_and_does_not_reserve_funds(self):
        budget = self.make_budget("1000")
        self.make_proposal(budget)

        first = preview_budget(budget.pk)
        second = preview_budget(budget.pk)

        self.assertEqual(first, second)

        budget.refresh_from_db()

        self.assertEqual(
            budget.total_amount,
            Decimal("1000.000"),
        )
        self.assertEqual(Contribution.objects.count(), 2)