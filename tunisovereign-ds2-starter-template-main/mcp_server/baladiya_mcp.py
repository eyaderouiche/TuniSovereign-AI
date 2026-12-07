import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")

import django

django.setup()

from asgiref.sync import sync_to_async
from django.core.serializers.json import DjangoJSONEncoder
from mcp.server.fastmcp import FastMCP

from tunisovereign_core.funding import preview_budget
from tunisovereign_core.models import BudgetEnvelope, CitizenProposal

mcp = FastMCP("BaladiyaTreasuryMCP", log_level="WARNING")


def plain_json(data):
    return json.loads(json.dumps(data, cls=DjangoJSONEncoder))


def load_budget(code, year):
    budget = BudgetEnvelope.objects.select_related("municipality").get(
        municipality__code=code,
        year=year,
    )

    return {
        "budget_id": budget.pk,
        "municipality": budget.municipality.name,
        "year": budget.year,
        "matching_pool": str(budget.total_amount),
        "proposals_count": budget.proposals.count(),
    }


def load_proposal(proposal_id):
    proposal = CitizenProposal.objects.select_related("municipality").get(
        pk=proposal_id,
    )

    return {
        "proposal_id": proposal.pk,
        "title": proposal.title,
        "municipality": proposal.municipality.name,
        "status": proposal.status,
        "budget_id": proposal.budget_id,
        "estimated_cost": (
            str(proposal.estimated_cost)
            if proposal.estimated_cost is not None else None
        ),
        "contributors_count": (
            proposal.contributions
            .values("contributor_id")
            .distinct()
            .count()
        ),
    }


def simulate_budget(code, year):
    budget = BudgetEnvelope.objects.get(
        municipality__code=code,
        year=year,
    )
    return plain_json(preview_budget(budget.pk))


def analyze_proposal(proposal_id):
    proposal = CitizenProposal.objects.get(pk=proposal_id)

    if proposal.budget_id is None:
        raise ValueError(
            "Cette proposition doit être associée à un budget."
        )

    report = preview_budget(proposal.budget_id)

    for row in report["proposals"]:
        if row["proposal_id"] == proposal.pk:
            return plain_json({
                "status": report["status"],
                "matching_pool": report["matching_pool"],
                **row,
            })

    raise ValueError(
        "Vérifiez le coût estimé et le statut de cette proposition."
    )


@mcp.resource(
    "baladiya://municipality/{code}/budget/{year}",
    mime_type="application/json",
)
async def municipal_budget(code: str, year: int) -> str:
    """Lire l'enveloppe d'une municipalité."""
    data = await sync_to_async(
        load_budget,
        thread_sensitive=True,
    )(code, year)

    return json.dumps(data, ensure_ascii=False)


@mcp.resource(
    "baladiya://proposal/{proposal_id}",
    mime_type="application/json",
)
async def proposal_summary(proposal_id: int) -> str:
    """Lire les métadonnées et le coût d'une proposition."""
    data = await sync_to_async(
        load_proposal,
        thread_sensitive=True,
    )(proposal_id)

    return json.dumps(data, ensure_ascii=False)


@mcp.tool()
async def simulate_quadratic_funding(
    municipality_code: str,
    year: int = 2026,
) -> dict:
    """Simuler le financement de toute une enveloppe."""
    return await sync_to_async(
        simulate_budget,
        thread_sensitive=True,
    )(municipality_code, year)


@mcp.tool()
async def analyze_proposal_funding(proposal_id: int) -> dict:
    """Analyser un projet dans son enveloppe partagée."""
    return await sync_to_async(
        analyze_proposal,
        thread_sensitive=True,
    )(proposal_id)


@mcp.prompt()
def review_municipal_proposal(
    proposal_title: str,
    municipality_code: str,
) -> str:
    return (
        f"Analyse la proposition '{proposal_title}' "
        f"dans '{municipality_code}'. "
        "Consulte son résumé et le budget, puis utilise "
        "les outils de simulation. "
        "Explique les contributions, le complément "
        "et le besoin restant. "
        "Distingue une simulation d'une décision autorisée. "
        "Demande les vérifications d'éligibilité "
        "et la validation avant tout règlement."
    )


if __name__ == "__main__":
    mcp.run(transport="stdio")