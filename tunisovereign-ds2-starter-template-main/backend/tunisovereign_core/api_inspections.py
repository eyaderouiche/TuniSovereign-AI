from django.core.exceptions import ValidationError as DjangoValidationError

from rest_framework import permissions, serializers, viewsets

from .models import InspectionReport, Milestone, StakeholderUser


class InspectionPermission(permissions.BasePermission):
    message = "Vous ne pouvez pas effectuer cette opération."

    def has_permission(self, request, view):
        user = request.user

        if not user or not user.is_authenticated:
            return False

        known_roles = {
            StakeholderUser.Role.COOP_MEMBER,
            StakeholderUser.Role.REGIONAL_AUDITOR,
            StakeholderUser.Role.NATIONAL_ADMIN,
            StakeholderUser.Role.AGENT_SERVICE,
        }

        if user.role not in known_roles:
            return False

        if request.method in permissions.SAFE_METHODS:
            return True

        return (
            request.method == "POST"
            and user.role == StakeholderUser.Role.COOP_MEMBER
            and user.municipality_id is not None
        )


class InspectionSerializer(serializers.ModelSerializer):
    reported_by_username = serializers.CharField(
        source="reported_by.username",
        read_only=True,
    )

    milestone_title = serializers.CharField(
        source="milestone.title",
        read_only=True,
    )

    milestone = serializers.PrimaryKeyRelatedField(
        queryset=Milestone.objects.none(),
    )

    class Meta:
        model = InspectionReport

        fields = [
            "id",
            "milestone",
            "milestone_title",
            "reported_by",
            "reported_by_username",
            "observed_at",
            "observed_progress",
            "latitude",
            "longitude",
            "description",
            "photo_url",
            "created_at",
        ]

        read_only_fields = [
            "id",
            "reported_by",
            "reported_by_username",
            "milestone_title",
            "created_at",
        ]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)

        request = self.context.get("request")

        if request and request.user.is_authenticated:
            municipality_id = request.user.municipality_id

            if municipality_id is not None:
                self.fields["milestone"].queryset = (
                    Milestone.objects.filter(
                        project__proposal__municipality_id=municipality_id,
                    )
                )

    def create(self, validated_data):
        inspection = InspectionReport(**validated_data)

        try:
            inspection.full_clean()
        except DjangoValidationError as error:
            details = getattr(
                error,
                "message_dict",
                {"non_field_errors": error.messages},
            )
            raise serializers.ValidationError(details) from error

        inspection.save()
        return inspection


class InspectionViewSet(viewsets.ModelViewSet):
    serializer_class = InspectionSerializer
    permission_classes = [
        permissions.IsAuthenticated,
        InspectionPermission,
    ]

    http_method_names = ["get", "post", "head", "options"]

    def get_queryset(self):
        user = self.request.user

        queryset = InspectionReport.objects.select_related(
            "milestone__project__proposal",
            "reported_by",
        )

        if user.role == StakeholderUser.Role.NATIONAL_ADMIN:
            return queryset

        if user.municipality_id is None:
            return queryset.none()

        queryset = queryset.filter(
            milestone__project__proposal__municipality_id=(
                user.municipality_id
            ),
        )

        if user.role == StakeholderUser.Role.COOP_MEMBER:
            return queryset.filter(reported_by=user)

        return queryset

    def perform_create(self, serializer):
        serializer.save(reported_by=self.request.user)