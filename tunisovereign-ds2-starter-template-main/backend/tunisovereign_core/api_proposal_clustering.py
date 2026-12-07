from django.shortcuts import get_object_or_404

from rest_framework import permissions
from rest_framework.response import Response
from rest_framework.views import APIView

from .models import CitizenProposal, StakeholderUser
from .proposal_clustering import find_similar_proposals


class CanReadProposalSuggestions(permissions.BasePermission):
    message = "Votre rôle ne permet pas de consulter ces suggestions."

    def has_permission(self, request, view):
        user = request.user

        return bool(
            user
            and user.is_authenticated
            and user.role in {
                StakeholderUser.Role.REGIONAL_AUDITOR,
                StakeholderUser.Role.NATIONAL_ADMIN,
                StakeholderUser.Role.AGENT_SERVICE,
            }
        )


class SimilarProposalsView(APIView):
    permission_classes = [
        permissions.IsAuthenticated,
        CanReadProposalSuggestions,
    ]

    http_method_names = ["get", "head", "options"]

    def get(self, request, pk):
        user = request.user
        proposals = CitizenProposal.objects.all()

        if user.role != StakeholderUser.Role.NATIONAL_ADMIN:
            if user.municipality_id is None:
                proposals = proposals.none()
            else:
                proposals = proposals.filter(
                    municipality_id=user.municipality_id,
                )

        get_object_or_404(proposals, pk=pk)

        result = find_similar_proposals(
            pk,
            queryset=proposals,
        )

        return Response(result)