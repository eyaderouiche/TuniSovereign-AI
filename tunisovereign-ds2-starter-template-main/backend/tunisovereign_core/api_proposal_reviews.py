from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import transaction
from django.shortcuts import get_object_or_404

from rest_framework import permissions, serializers
from rest_framework.decorators import api_view, permission_classes
from rest_framework.exceptions import (
    NotFound,
    PermissionDenied,
    ValidationError,
)
from rest_framework.response import Response

from .api_proposal_clustering import CanReadProposalSuggestions
from .models import (
    CitizenProposal,
    ProposalSimilarityReview,
    StakeholderUser,
)


class ProposalSimilarityReviewSerializer(serializers.ModelSerializer):
    reviewer_username = serializers.CharField(
        source="reviewed_by.username",
        read_only=True,
    )

    comment = serializers.CharField(
        min_length=10,
        max_length=2000,
    )

    class Meta:
        model = ProposalSimilarityReview

        fields = [
            "id",
            "proposal_a",
            "proposal_b",
            "decision",
            "comment",
            "reviewed_by",
            "reviewer_username",
            "reviewed_at",
        ]

        read_only_fields = [
            "id",
            "proposal_a",
            "proposal_b",
            "reviewed_by",
            "reviewer_username",
            "reviewed_at",
        ]


@api_view(["GET", "POST"])
@permission_classes([
    permissions.IsAuthenticated,
    CanReadProposalSuggestions,
])
def proposal_similarity_review(request, pk, other_pk):
    user = request.user

    if (
        request.method == "POST"
        and user.role != StakeholderUser.Role.REGIONAL_AUDITOR
    ):
        raise PermissionDenied(
            "Seul un auditeur municipal peut prendre cette décision."
        )

    if pk == other_pk:
        raise ValidationError(
            "Choisissez deux propositions différentes."
        )

    proposals = CitizenProposal.objects.all()

    if user.role != StakeholderUser.Role.NATIONAL_ADMIN:
        if user.municipality_id is None:
            proposals = proposals.none()
        else:
            proposals = proposals.filter(
                municipality_id=user.municipality_id,
            )

    with transaction.atomic():
        pair = proposals.filter(
            pk__in=[pk, other_pk],
        ).order_by("pk")

        if request.method == "POST":
            pair = pair.select_for_update()

        pair = list(pair)

        if len(pair) != 2:
            raise NotFound(
                "Propositions introuvables ou inaccessibles."
            )

        first, second = pair

        if first.municipality_id != second.municipality_id:
            raise ValidationError(
                "Les propositions doivent être de la même municipalité."
            )

        reviews = ProposalSimilarityReview.objects.filter(
            proposal_a=first,
            proposal_b=second,
        )

        if request.method == "GET":
            review = get_object_or_404(
                reviews.select_related("reviewed_by")
            )

        else:
            if reviews.exists():
                return Response(
                    {
                        "detail": (
                            "Une décision existe déjà "
                            "pour ces deux propositions."
                        )
                    },
                    status=409,
                )

            serializer = ProposalSimilarityReviewSerializer(
                data=request.data,
            )
            serializer.is_valid(raise_exception=True)

            review = ProposalSimilarityReview(
                proposal_a=first,
                proposal_b=second,
                reviewed_by=user,
                **serializer.validated_data,
            )

            try:
                review.full_clean()
            except DjangoValidationError as error:
                details = getattr(
                    error,
                    "message_dict",
                    {"non_field_errors": error.messages},
                )
                raise ValidationError(details) from error

            review.save()

    return Response(
        ProposalSimilarityReviewSerializer(review).data,
        status=201 if request.method == "POST" else 200,
    )