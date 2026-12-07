from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import transaction
from django.shortcuts import get_object_or_404

from rest_framework import permissions, serializers
from rest_framework.decorators import api_view, permission_classes
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.response import Response

from .models import (
    InspectionReport,
    InspectionReview,
    Milestone,
    MilestoneValidation,
    StakeholderUser,
    WorksProject,
)


class MilestoneValidationInput(serializers.Serializer):
    inspection_id = serializers.IntegerField(min_value=1)
    comment = serializers.CharField(min_length=10, max_length=2000)


def validation_data(validation):
    return {
        "milestone_id": validation.milestone_id,
        "milestone_status": validation.milestone.status,
        "project_status": validation.milestone.project.status,
        "inspection_id": validation.inspection_id,
        "validated_by": validation.validated_by.username,
        "comment": validation.comment,
        "validated_at": validation.validated_at,
    }


@api_view(["GET", "POST"])
@permission_classes([permissions.IsAuthenticated])
def validate_milestone(request, pk):
    user = request.user

    if user.role not in StakeholderUser.Role.values:
        raise PermissionDenied("Rôle non autorisé.")

    if (
        request.method == "POST"
        and user.role != StakeholderUser.Role.REGIONAL_AUDITOR
    ):
        raise PermissionDenied(
            "Seul un auditeur municipal peut valider un jalon."
        )

    milestones = Milestone.objects.select_related(
        "project__proposal"
    )

    if user.role != StakeholderUser.Role.NATIONAL_ADMIN:
        if user.municipality_id is None:
            milestones = milestones.none()
        else:
            milestones = milestones.filter(
                project__proposal__municipality_id=(
                    user.municipality_id
                ),
            )

        if user.role == StakeholderUser.Role.COOP_MEMBER:
            milestones = milestones.filter(
                project__proposal__author=user,
            )

    candidate = get_object_or_404(milestones, pk=pk)

    if request.method == "GET":
        validation = get_object_or_404(
            MilestoneValidation.objects.select_related(
                "milestone__project",
                "validated_by",
            ),
            milestone=candidate,
        )
        return Response(validation_data(validation))

    serializer = MilestoneValidationInput(data=request.data)
    serializer.is_valid(raise_exception=True)
    data = serializer.validated_data

    with transaction.atomic():
        project = WorksProject.objects.select_for_update().get(
            pk=candidate.project_id,
        )

        milestone = get_object_or_404(
            milestones.select_for_update(of=("self",)),
            pk=pk,
            project=project,
        )

        if MilestoneValidation.objects.filter(
            milestone=milestone,
        ).exists():
            return Response(
                {"detail": "Ce jalon a déjà été validé."},
                status=409,
            )

        if project.status == WorksProject.Status.SUSPENDED:
            raise ValidationError("Le projet est suspendu.")

        previous = Milestone.objects.filter(
            project=project,
            sequence__lt=milestone.sequence,
        )

        if previous.exclude(
            status=Milestone.Status.APPROVED,
            validation__isnull=False,
        ).exists():
            raise ValidationError(
                "Validez les jalons précédents d'abord."
            )

        inspection = get_object_or_404(
            InspectionReport.objects.select_for_update(),
            pk=data["inspection_id"],
            milestone=milestone,
        )

        verified = InspectionReview.objects.filter(
            inspection=inspection,
            decision=InspectionReview.Decision.VALIDATED,
        ).exists()

        if not verified:
            raise ValidationError(
                "Le constat doit d'abord être validé par un auditeur."
            )

        if inspection.observed_progress < milestone.expected_progress:
            raise ValidationError(
                "L'avancement observé est insuffisant pour ce jalon."
            )

        validation = MilestoneValidation(
            milestone=milestone,
            inspection=inspection,
            validated_by=user,
            comment=data["comment"],
        )

        try:
            validation.full_clean()
        except DjangoValidationError as error:
            details = getattr(
                error,
                "message_dict",
                {"non_field_errors": error.messages},
            )
            raise ValidationError(details) from error

        validation.save()

        milestone.status = Milestone.Status.APPROVED
        milestone.save(update_fields=["status", "updated_at"])

        all_milestones = Milestone.objects.filter(project=project)

        completed = (
            not all_milestones.exclude(
                status=Milestone.Status.APPROVED,
                validation__isnull=False,
            ).exists()
            and all_milestones.filter(
                expected_progress=100,
            ).exists()
        )

        project.status = (
            WorksProject.Status.COMPLETED
            if completed
            else WorksProject.Status.IN_PROGRESS
        )

        project.save(update_fields=["status", "updated_at"])

        milestone.project = project
        validation.milestone = milestone

    return Response(validation_data(validation), status=201)