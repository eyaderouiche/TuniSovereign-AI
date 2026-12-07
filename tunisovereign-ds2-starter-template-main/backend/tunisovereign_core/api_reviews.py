from django.db import transaction
from django.shortcuts import get_object_or_404

from rest_framework import permissions, serializers
from rest_framework.exceptions import PermissionDenied
from rest_framework.response import Response
from rest_framework.views import APIView

from .models import (
    InspectionReport,
    InspectionReview,
    StakeholderUser,
)


class ReviewPermission(permissions.BasePermission):
    def has_permission(self, request, view):
        user = request.user

        if not user or not user.is_authenticated:
            return False

        if request.method in permissions.SAFE_METHODS:
            return user.role in StakeholderUser.Role.values

        return (
            request.method == "POST"
            and user.role == StakeholderUser.Role.REGIONAL_AUDITOR
        )


class InspectionReviewSerializer(serializers.ModelSerializer):
    reviewer_username = serializers.CharField(
        source="reviewed_by.username",
        read_only=True,
    )

    comment = serializers.CharField(
        min_length=10,
        max_length=2000,
    )

    class Meta:
        model = InspectionReview

        fields = [
            "id",
            "inspection",
            "decision",
            "comment",
            "reviewed_by",
            "reviewer_username",
            "reviewed_at",
        ]

        read_only_fields = [
            "id",
            "inspection",
            "reviewed_by",
            "reviewer_username",
            "reviewed_at",
        ]


class InspectionReviewView(APIView):
    permission_classes = [
        permissions.IsAuthenticated,
        ReviewPermission,
    ]

    def get_inspection(self, request, pk, lock=False):
        user = request.user
        queryset = InspectionReport.objects.all()

        if user.role != StakeholderUser.Role.NATIONAL_ADMIN:
            if user.municipality_id is None:
                queryset = queryset.none()
            else:
                queryset = queryset.filter(
                    milestone__project__proposal__municipality_id=(
                        user.municipality_id
                    ),
                )

            if user.role == StakeholderUser.Role.COOP_MEMBER:
                queryset = queryset.filter(reported_by=user)

        if lock:
            queryset = queryset.select_for_update(of=("self",))

        return get_object_or_404(queryset, pk=pk)

    def get(self, request, pk):
        inspection = self.get_inspection(request, pk)

        review = get_object_or_404(
            InspectionReview.objects.select_related("reviewed_by"),
            inspection=inspection,
        )

        return Response(InspectionReviewSerializer(review).data)

    def post(self, request, pk):
        with transaction.atomic():
            inspection = self.get_inspection(
                request,
                pk,
                lock=True,
            )

            if inspection.reported_by_id == request.user.pk:
                raise PermissionDenied(
                    "Vous ne pouvez pas vérifier votre propre constat."
                )

            if InspectionReview.objects.filter(
                inspection=inspection,
            ).exists():
                return Response(
                    {"detail": "Cette inspection a déjà été vérifiée."},
                    status=409,
                )

            serializer = InspectionReviewSerializer(
                data=request.data,
            )
            serializer.is_valid(raise_exception=True)

            serializer.save(
                inspection=inspection,
                reviewed_by=request.user,
            )

        return Response(serializer.data, status=201)