from django.contrib import admin
from django.contrib.auth.admin import UserAdmin
from .models import BudgetEnvelope
from .models import Contribution
from .models import WorksProject, Milestone
from .models import InspectionReport

from .models import Municipality, StakeholderUser, CitizenProposal


@admin.register(Municipality)
class MunicipalityAdmin(admin.ModelAdmin):
    list_display = ("name", "governorate", "code")
    search_fields = ("name", "code")


@admin.register(StakeholderUser)
class StakeholderUserAdmin(UserAdmin):
    list_display = (
        "username", "email", "role", "municipality", "is_staff"
    )
    list_filter = ("role", "municipality", "is_staff")

    fieldsets = UserAdmin.fieldsets + (
        ("Profil Baladiya", {
            "fields": (
                "role",
                "municipality",
                "governorate",
                "wallet_address",
                "preferred_dialect",
            ),
        }),
    )

    add_fieldsets = UserAdmin.add_fieldsets + (
        ("Profil Baladiya", {
            "fields": ("role", "municipality", "governorate"),
        }),
    )


@admin.register(CitizenProposal)
class CitizenProposalAdmin(admin.ModelAdmin):
    list_display = (
        "title", "municipality", "author", "status", "created_at"
    )
    list_filter = ("status", "municipality")
    search_fields = ("title", "description")
    readonly_fields = ("created_at", "updated_at")
@admin.register(BudgetEnvelope)
class BudgetEnvelopeAdmin(admin.ModelAdmin):
    list_display = (
        "municipality",
        "year",
        "total_amount",
        "created_at",
    )

    list_filter = ("year", "municipality")
    search_fields = ("municipality__name",)
    readonly_fields = ("created_at",)
@admin.register(Contribution)
class ContributionAdmin(admin.ModelAdmin):
    list_display = (
        "proposal",
        "contributor",
        "amount",
        "created_at",
    )

    list_filter = ("proposal__municipality",)

    search_fields = (
        "proposal__title",
        "contributor__username",
    )

    readonly_fields = ("created_at",)
@admin.register(WorksProject)
class WorksProjectAdmin(admin.ModelAdmin):
    list_display = (
        "reference",
        "proposal",
        "status",
        "created_at",
    )

    list_filter = ("status", "proposal__municipality")
    search_fields = ("reference", "proposal__title")
    list_select_related = ("proposal",)
    readonly_fields = ("created_at", "updated_at")


@admin.register(Milestone)
class MilestoneAdmin(admin.ModelAdmin):
    list_display = (
        "project",
        "sequence",
        "title",
        "expected_progress",
        "due_date",
        "status",
    )

    list_filter = (
        "status",
        "project__proposal__municipality",
    )

    search_fields = ("title", "project__reference")
    list_select_related = ("project__proposal",)
    readonly_fields = ("created_at", "updated_at")
@admin.register(InspectionReport)
class InspectionReportAdmin(admin.ModelAdmin):
    list_display = (
        "milestone",
        "reported_by",
        "observed_progress",
        "observed_at",
    )

    list_filter = (
        "milestone__project__proposal__municipality",
    )

    search_fields = (
        "milestone__project__reference",
        "reported_by__username",
        "description",
    )

    list_select_related = (
        "milestone__project__proposal",
        "reported_by",
    )

    readonly_fields = ("created_at",)