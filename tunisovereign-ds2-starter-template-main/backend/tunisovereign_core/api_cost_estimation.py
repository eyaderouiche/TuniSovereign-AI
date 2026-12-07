from decimal import Decimal, ROUND_HALF_UP

from django.shortcuts import get_object_or_404

from rest_framework import permissions, serializers
from rest_framework.decorators import api_view, permission_classes
from rest_framework.response import Response

from .api_proposal_clustering import CanReadProposalSuggestions
from .models import CitizenProposal, StakeholderUser


class CostEstimationInput(serializers.Serializer):
    work_type = serializers.ChoiceField(
        choices=["LIGHTING", "ROAD"],
    )

    quantity = serializers.DecimalField(
        max_digits=9,
        decimal_places=3,
        min_value=Decimal("0.001"),
    )

    unit_price = serializers.DecimalField(
        max_digits=12,
        decimal_places=3,
        min_value=Decimal("0.001"),
    )

    price_reference = serializers.CharField(
        min_length=3,
        max_length=200,
    )

    def validate(self, data):
        if data["work_type"] == "LIGHTING":
            quantity = data["quantity"]

            if quantity != quantity.to_integral_value():
                raise serializers.ValidationError({
                    "quantity": "Le nombre de lampadaires doit être entier."
                })

        return data


@api_view(["POST"])
@permission_classes([
    permissions.IsAuthenticated,
    CanReadProposalSuggestions,
])
def estimate_proposal_cost(request, pk):
    proposals = CitizenProposal.objects.all()
    user = request.user

    if user.role != StakeholderUser.Role.NATIONAL_ADMIN:
        if user.municipality_id is None:
            proposals = proposals.none()
        else:
            proposals = proposals.filter(
                municipality_id=user.municipality_id,
            )

    proposal = get_object_or_404(proposals, pk=pk)

    serializer = CostEstimationInput(data=request.data)
    serializer.is_valid(raise_exception=True)
    data = serializer.validated_data

    estimated_cost = (
        data["quantity"] * data["unit_price"]
    ).quantize(
        Decimal("0.001"),
        rounding=ROUND_HALF_UP,
    )

    units = {
        "LIGHTING": "lampadaire",
        "ROAD": "m2",
    }

    return Response({
        "proposal_id": proposal.pk,
        "status": "PREVIEW_ONLY",
        "work_type": data["work_type"],
        "quantity": str(data["quantity"]),
        "unit": units[data["work_type"]],
        "unit_price": str(data["unit_price"]),
        "price_reference": data["price_reference"],
        "estimated_cost": str(estimated_cost),
        "currency": "TND",
        "requires_human_validation": True,
    })