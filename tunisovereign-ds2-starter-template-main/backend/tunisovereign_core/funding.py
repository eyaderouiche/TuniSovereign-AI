from decimal import Decimal, ROUND_DOWN, localcontext

from .funding_skill import MILLI, QuadraticFundingMathSkill
from .models import BudgetEnvelope, CitizenProposal


def preview_budget(budget_id):
    budget = BudgetEnvelope.objects.get(pk=budget_id)

    if not budget.total_amount.is_finite() or budget.total_amount <= 0:
        raise ValueError("L'enveloppe doit être strictement positive.")

    proposals = (
        CitizenProposal.objects.filter(
            budget=budget,
            estimated_cost__isnull=False,
        )
        .exclude(status=CitizenProposal.Status.REJECTED)
        .prefetch_related("contributions")
        .order_by("pk")
    )

    skill = QuadraticFundingMathSkill()

    with localcontext() as context:
        context.prec = 50
        rows = []

        for proposal in proposals:
            if proposal.municipality_id != budget.municipality_id:
                raise ValueError(
                    f"Budget incohérent pour la proposition {proposal.pk}."
                )

            if (
                not proposal.estimated_cost.is_finite()
                or proposal.estimated_cost <= 0
            ):
                raise ValueError(
                    f"Coût non positif pour la proposition {proposal.pk}."
                )

            # Regrouper les contributions par compte.
            totals = {}

            for contribution in proposal.contributions.all():
                person = contribution.contributor_id
                totals[person] = (
                    totals.get(person, Decimal("0"))
                    + contribution.amount
                )

            result = skill.execute(totals)
            direct = result["direct_contributions"]

            if direct > proposal.estimated_cost:
                raise ValueError(
                    f"Les contributions dépassent le coût "
                    f"de la proposition {proposal.pk}."
                )

            # Limiter le complément au besoin restant du projet.
            claim = min(
                result["theoretical_matching"],
                proposal.estimated_cost - direct,
            )

            rows.append({
                "proposal_id": proposal.pk,
                "title": proposal.title,
                "estimated_cost": proposal.estimated_cost,
                **result,
                "_claim": claim,
            })

        total_claims = sum(
            (row["_claim"] for row in rows),
            Decimal("0"),
        )

        # Partager proportionnellement une enveloppe insuffisante.
        factor = (
            min(Decimal("1"), budget.total_amount / total_claims)
            if total_claims
            else Decimal("0")
        )

        for row in rows:
            matching = (row.pop("_claim") * factor).quantize(
                MILLI,
                rounding=ROUND_DOWN,
            )

            row["simulated_matching"] = matching
            row["simulated_total"] = (
                row["direct_contributions"] + matching
            )
            row["funding_gap"] = (
                row["estimated_cost"] - row["simulated_total"]
            )

        matching_total = sum(
            (row["simulated_matching"] for row in rows),
            Decimal("0.000"),
        )

        return {
            "status": "SIMULATION_ONLY",
            "budget_id": budget.pk,
            "matching_pool": budget.total_amount,
            "total_matching_simulated": matching_total,
            "unallocated_pool": budget.total_amount - matching_total,
            "proposals": rows,
        }