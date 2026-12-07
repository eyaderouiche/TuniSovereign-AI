from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import transaction
from django.shortcuts import get_object_or_404

from rest_framework import permissions, serializers
from rest_framework.decorators import api_view, permission_classes
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.response import Response

from .models import (
    BudgetEnvelope,
    CitizenProposal,
    QuadraticVote,
    StakeholderUser,
)


CREDIT_LIMIT = 100


class VoteInput(serializers.Serializer):
    votes = serializers.IntegerField(
        min_value=0,
        max_value=10,
    )


@api_view(["GET", "POST"])
@permission_classes([permissions.IsAuthenticated])
def proposal_vote(request, pk):
    user = request.user

    if user.role != StakeholderUser.Role.COOP_MEMBER:
        raise PermissionDenied(
            "Seul un compte citoyen peut voter."
        )

    if user.municipality_id is None:
        raise PermissionDenied(
            "Votre compte doit avoir une municipalité."
        )

    source = get_object_or_404(
        CitizenProposal,
        pk=pk,
        municipality_id=user.municipality_id,
        status=CitizenProposal.Status.APPROVED,
    )

    if source.budget_id is None:
        raise ValidationError(
            "Associez d'abord une enveloppe à la proposition."
        )

    with transaction.atomic():
        budget = get_object_or_404(
            BudgetEnvelope.objects.select_for_update(),
            pk=source.budget_id,
            municipality_id=user.municipality_id,
        )

        proposal = get_object_or_404(
            CitizenProposal.objects.select_for_update(),
            pk=pk,
            budget=budget,
            municipality_id=user.municipality_id,
            status=CitizenProposal.Status.APPROVED,
        )

        allocations = QuadraticVote.objects.filter(
            budget=budget,
            voter=user,
        )

        existing = allocations.filter(
            proposal=proposal,
        ).first()

        other_votes = (
            allocations
            .exclude(proposal=proposal)
            .values_list("votes", flat=True)
        )

        spent_elsewhere = sum(
            count * count
            for count in other_votes
        )

        votes = existing.votes if existing else 0

        if request.method == "POST":
            serializer = VoteInput(data=request.data)
            serializer.is_valid(raise_exception=True)

            votes = serializer.validated_data["votes"]

            if spent_elsewhere + votes * votes > CREDIT_LIMIT:
                raise ValidationError({
                    "votes": (
                        "Crédits insuffisants dans cette enveloppe."
                    )
                })

            if votes == 0:
                if existing:
                    existing.delete()
            else:
                allocation = existing or QuadraticVote(
                    budget=budget,
                    proposal=proposal,
                    voter=user,
                )

                allocation.votes = votes

                try:
                    allocation.full_clean()
                except DjangoValidationError as error:
                    details = getattr(
                        error,
                        "message_dict",
                        {"non_field_errors": error.messages},
                    )
                    raise ValidationError(details) from error

                allocation.save()

        total_used = spent_elsewhere + votes * votes

    return Response({
        "proposal_id": proposal.pk,
        "budget_id": budget.pk,
        "votes": votes,
        "credits_spent_on_proposal": votes * votes,
        "credits_used_total": total_used,
        "credits_remaining": CREDIT_LIMIT - total_used,
        "credits_limit": CREDIT_LIMIT,
    })