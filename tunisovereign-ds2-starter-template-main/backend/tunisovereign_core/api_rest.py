"""
Django 6 REST API Layer (Django REST Framework + SimpleJWT)
Exposes:
- POST /api/auth/register/ and POST /api/auth/login/ (Custom JWT claims: role, governorate, wallet_address)
- GET/POST /api/v1/cooperatives/, /api/v1/telemetry/, /api/v1/anomalies/, /api/v1/zk-receipts/
- POST /api/v1/darja-intent/ (Ingests Tunisian Darja voice transcript or text and triggers LangGraph loop)
"""
from rest_framework import filters, permissions, serializers, viewsets
from rest_framework.exceptions import ValidationError

from .models import CitizenProposal, StakeholderUser


class CitizenProposalSerializer(serializers.ModelSerializer):
    municipality_name = serializers.CharField(
        source="municipality.name",
        read_only=True,
    )

    author_username = serializers.CharField(
        source="author.username",
        read_only=True,
    )

    class Meta:
        model = CitizenProposal

        fields = [
            "id",
            "title",
            "description",
            "location_description",
            "status",
            "municipality",
            "municipality_name",
            "author",
            "author_username",
            "created_at",
            "updated_at",
        ]

        read_only_fields = [
            "id",
            "status",
            "municipality",
            "author",
            "created_at",
            "updated_at",
        ]


class CanUseProposals(permissions.BasePermission):
    message = "Votre rôle ne permet pas cette opération."

    def has_permission(self, request, view):
        user = request.user

        if not user.is_authenticated:
            return False

        if request.method in permissions.SAFE_METHODS:
            return user.role in StakeholderUser.Role.values

        return (
            request.method == "POST"
            and user.role == StakeholderUser.Role.COOP_MEMBER
        )


class CitizenProposalViewSet(viewsets.ModelViewSet):
    serializer_class = CitizenProposalSerializer
    permission_classes = [CanUseProposals]

    http_method_names = ["get", "post", "head", "options"]

    filter_backends = [
        filters.SearchFilter,
        filters.OrderingFilter,
    ]
    search_fields = ["title", "description"]
    ordering_fields = ["created_at", "title"]

    def get_queryset(self):
        user = self.request.user

        queryset = CitizenProposal.objects.select_related(
            "municipality",
            "author",
        ).order_by("-created_at")

        if user.role == StakeholderUser.Role.NATIONAL_ADMIN:
            return queryset

        if user.municipality_id is None:
            return queryset.none()

        queryset = queryset.filter(
            municipality_id=user.municipality_id
        )

        if user.role == StakeholderUser.Role.COOP_MEMBER:
            return queryset.filter(author=user)

        if user.role in (
            StakeholderUser.Role.REGIONAL_AUDITOR,
            StakeholderUser.Role.AGENT_SERVICE,
        ):
            return queryset

        return queryset.none()

    def perform_create(self, serializer):
        user = self.request.user

        if user.municipality_id is None:
            raise ValidationError({
                "municipality":
                    "Votre compte doit être rattaché à une municipalité."
            })

        serializer.save(
            author=user,
            municipality=user.municipality,
        )