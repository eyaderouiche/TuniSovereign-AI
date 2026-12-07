from decimal import Decimal, ROUND_DOWN

from django.db import transaction
from django.db.models import Sum
from django.shortcuts import get_object_or_404

from rest_framework import permissions
from rest_framework.decorators import api_view, permission_classes
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.response import Response

from .funding import preview_budget
from .models import (
    BudgetEnvelope, CitizenProposal, FundingTranche, InspectionReview,
    Milestone, MilestoneValidation, ProjectFundingPlan,
    StakeholderUser, WorksProject,
)


ZERO = Decimal("0.000")


def sum_amount(queryset, field):
    total = queryset.aggregate(total=Sum(field))["total"] or ZERO
    return total.quantize(Decimal("0.001"))


def project_scope(user):
    if user.role not in StakeholderUser.Role.values:
        raise PermissionDenied("Rôle non autorisé.")
    projects = WorksProject.objects.all()
    if user.role != StakeholderUser.Role.NATIONAL_ADMIN:
        if user.municipality_id is None:
            return projects.none()
        projects = projects.filter(proposal__municipality_id=user.municipality_id)
        if user.role == StakeholderUser.Role.COOP_MEMBER:
            projects = projects.filter(proposal__author=user)
    return projects


def require_financial_authority(request):
    if request.user.role != StakeholderUser.Role.NATIONAL_ADMIN:
        raise PermissionDenied("L'administrateur national doit autoriser cette opération.")
    if request.data:
        raise ValidationError("Envoyez un objet vide : les montants sont calculés par le serveur.")


def milestone_schedule(project):
    return [
        {"milestone_id": pk, "sequence": sequence, "progress": str(progress)}
        for pk, sequence, progress in Milestone.objects.filter(project=project)
        .order_by("sequence").values_list("pk", "sequence", "expected_progress")
    ]


def plan_data(plan):
    paid = sum_amount(plan.tranches.all(), "amount")
    return {
        "project_id": plan.project_id,
        "budget_id": plan.budget_id,
        "direct_amount": str(plan.direct_amount),
        "matching_amount": str(plan.matching_amount),
        "total_amount": str(plan.total_amount),
        "released_simulated": str(paid),
        "remaining": str(plan.total_amount - paid),
        "simulation_only": True,
    }


@api_view(["GET", "POST"])
@permission_classes([permissions.IsAuthenticated])
def project_funding(request, pk):
    if request.method == "POST":
        require_financial_authority(request)
    candidate = get_object_or_404(project_scope(request.user).select_related("proposal"), pk=pk)
    if request.method == "GET":
        return Response(plan_data(get_object_or_404(ProjectFundingPlan, project=candidate)))

    existing_plan = ProjectFundingPlan.objects.filter(project=candidate).first()
    if existing_plan:
        return Response(plan_data(existing_plan))

    if candidate.proposal.budget_id is None:
        raise ValidationError("Associez une enveloppe au projet.")
    with transaction.atomic():
        budget = BudgetEnvelope.objects.select_for_update().get(pk=candidate.proposal.budget_id)
        project = WorksProject.objects.select_for_update().get(pk=pk)
        proposal = get_object_or_404(
            CitizenProposal.objects.select_for_update(),
            pk=project.proposal_id, budget=budget, municipality_id=budget.municipality_id,
            status=CitizenProposal.Status.APPROVED,
        )
        existing_plan = ProjectFundingPlan.objects.filter(project=project).first()
        if existing_plan:
            return Response(plan_data(existing_plan))
        if project.status == WorksProject.Status.SUSPENDED:
            raise ValidationError("Le projet est suspendu.")
        schedule = milestone_schedule(project)
        progress = [Decimal(row["progress"]) for row in schedule]
        if not progress or progress[-1] != 100 or any(
            current <= previous for previous, current in zip([Decimal(0)] + progress[:-1], progress)
        ):
            raise ValidationError("Prévoyez des jalons strictement croissants, terminant à 100 %.")
        try:
            preview = preview_budget(budget.pk)
        except ValueError as error:
            raise ValidationError(str(error)) from error
        row = next((row for row in preview["proposals"] if row["proposal_id"] == proposal.pk), None)
        if row is None or row["simulated_total"] < proposal.estimated_cost:
            raise ValidationError("Financement insuffisant : le projet doit être entièrement couvert.")
        direct = row["direct_contributions"]
        matching = proposal.estimated_cost - direct
        reserved = sum_amount(ProjectFundingPlan.objects.filter(budget=budget), "matching_amount")
        if reserved + matching > budget.total_amount:
            raise ValidationError("L'enveloppe restante ne permet pas cette réservation.")
        plan = ProjectFundingPlan(
            project=project, budget=budget, direct_amount=direct,
            matching_amount=matching, total_amount=proposal.estimated_cost,
            schedule=schedule, authorized_by=request.user,
        )
        plan.full_clean()
        plan.save()
    return Response(plan_data(plan), status=201)


@api_view(["POST"])
@permission_classes([permissions.IsAuthenticated])
def release_tranche(request, pk):
    require_financial_authority(request)
    milestone = get_object_or_404(Milestone, pk=pk)
    candidate = get_object_or_404(project_scope(request.user), pk=milestone.project_id)
    initial_plan = get_object_or_404(ProjectFundingPlan, project=candidate)

    with transaction.atomic():
        budget = BudgetEnvelope.objects.select_for_update().get(pk=initial_plan.budget_id)
        project = WorksProject.objects.select_for_update().get(pk=candidate.pk)
        plan = ProjectFundingPlan.objects.select_for_update().get(pk=initial_plan.pk)
        milestone = get_object_or_404(Milestone.objects.select_for_update(), pk=pk, project=project)
        existing_tranche = FundingTranche.objects.filter(
            plan=plan, validation__milestone=milestone,
        ).first()
        if existing_tranche:
            result = plan_data(plan)
            result.update({
                "milestone_id": milestone.pk,
                "tranche_amount": str(existing_tranche.amount),
                "already_recorded": True,
            })
            return Response(result)
        if project.status == WorksProject.Status.SUSPENDED:
            raise ValidationError("Le projet est suspendu.")
        if milestone_schedule(project) != plan.schedule:
            raise ValidationError("Les jalons ont changé depuis l'approbation du financement.")
        if project.proposal.budget_id != budget.pk:
            raise ValidationError("L'enveloppe du projet a changé.")
        reserved = sum_amount(ProjectFundingPlan.objects.filter(budget=budget), "matching_amount")
        if reserved > budget.total_amount:
            raise ValidationError("L'enveloppe ne couvre plus les réservations.")
        validation = MilestoneValidation.objects.filter(milestone=milestone).select_related("inspection").first()
        if validation is None or milestone.status != Milestone.Status.APPROVED:
            raise ValidationError("Ce jalon doit être validé avant la tranche.")
        if (
            validation.inspection.milestone_id != milestone.pk
            or validation.inspection.observed_progress < milestone.expected_progress
            or not InspectionReview.objects.filter(
                inspection=validation.inspection, decision=InspectionReview.Decision.VALIDATED,
            ).exists()
        ):
            raise ValidationError("Le constat vérifié ne permet plus de justifier ce jalon.")
        previous = Milestone.objects.filter(project=project, sequence__lt=milestone.sequence)
        if previous.filter(validation__funding_tranche__isnull=True).exists():
            raise ValidationError("Enregistrez les tranches précédentes d'abord.")
        paid = sum_amount(plan.tranches.all(), "amount")
        target = (plan.total_amount * milestone.expected_progress / Decimal(100)).quantize(
            Decimal("0.001"), rounding=ROUND_DOWN,
        )
        amount = target - paid
        if amount <= 0 or paid + amount > plan.total_amount:
            raise ValidationError("Montant de tranche incohérent.")
        tranche = FundingTranche(
            plan=plan, validation=validation, amount=amount,
            authorized_by=request.user,
        )
        tranche.full_clean()
        tranche.save()
        result = plan_data(plan)
        result.update({
            "milestone_id": milestone.pk,
            "tranche_amount": str(amount),
            "already_recorded": False,
        })
    return Response(result, status=201)
