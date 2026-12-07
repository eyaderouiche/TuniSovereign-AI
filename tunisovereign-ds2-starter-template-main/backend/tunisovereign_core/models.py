from decimal import Decimal

from django.conf import settings
from django.contrib.auth.models import AbstractUser, UserManager
from django.core.exceptions import ValidationError
from django.core.validators import MinValueValidator
from django.db import models
from django.core.validators import MaxValueValidator
from django.core.validators import MinValueValidator, MaxValueValidator
from django.utils import timezone


class Municipality(models.Model):
    name = models.CharField("Nom", max_length=120)
    governorate = models.CharField("Gouvernorat", max_length=64)
    code = models.SlugField("Code", max_length=32, unique=True)

    class Meta:
        ordering = ["name"]
        verbose_name = "Municipalité"
        verbose_name_plural = "Municipalités"

    def __str__(self):
        return self.name


class StakeholderUserManager(UserManager):
    def create_superuser(
        self, username, email=None, password=None, **extra_fields
    ):
        extra_fields.setdefault("role", "NATIONAL_ADMIN")

        return super().create_superuser(
            username, email, password, **extra_fields
        )


class StakeholderUser(AbstractUser):
    class Role(models.TextChoices):
        COOP_MEMBER = "COOP_MEMBER", "Citoyen"
        REGIONAL_AUDITOR = "REGIONAL_AUDITOR", "Auditeur municipal"
        NATIONAL_ADMIN = "NATIONAL_ADMIN", "Administrateur national"
        AGENT_SERVICE = "AGENT_SERVICE", "Compte agent"

    role = models.CharField(
        max_length=24,
        choices=Role.choices,
        default=Role.COOP_MEMBER,
    )

    municipality = models.ForeignKey(
        Municipality,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="users",
    )

    governorate = models.CharField(max_length=64, blank=True)
    wallet_address = models.CharField(max_length=42, blank=True)
    preferred_dialect = models.CharField(
        max_length=16,
        default="ar-TN",
    )

    objects = StakeholderUserManager()


class BudgetEnvelope(models.Model):
    municipality = models.ForeignKey(
        Municipality,
        on_delete=models.PROTECT,
        related_name="budget_envelopes",
        verbose_name="Municipalité",
    )

    year = models.PositiveSmallIntegerField("Année")

    total_amount = models.DecimalField(
        "Montant de l'enveloppe (TND)",
        max_digits=12,
        decimal_places=3,
        validators=[MinValueValidator(Decimal("0.001"))],
    )

    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-year", "municipality__name"]
        verbose_name = "Enveloppe budgétaire"
        verbose_name_plural = "Enveloppes budgétaires"

        constraints = [
            models.UniqueConstraint(
                fields=["municipality", "year"],
                name="unique_municipality_budget_year",
            ),
            models.CheckConstraint(
                condition=models.Q(total_amount__gt=0),
                name="budget_total_amount_positive",
            ),
        ]

    def __str__(self):
        return f"{self.municipality.name} - {self.year}"


class CitizenProposal(models.Model):
    class Status(models.TextChoices):
        SUBMITTED = "SUBMITTED", "Soumise"
        UNDER_REVIEW = "UNDER_REVIEW", "En étude"
        APPROVED = "APPROVED", "Approuvée"
        REJECTED = "REJECTED", "Refusée"

    municipality = models.ForeignKey(
        Municipality,
        on_delete=models.PROTECT,
        related_name="proposals",
    )

    author = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="proposals",
    )

    title = models.CharField("Titre", max_length=200)
    description = models.TextField("Description")

    location_description = models.CharField(
        "Lieu concerné",
        max_length=255,
        blank=True,
    )

    status = models.CharField(
        max_length=16,
        choices=Status.choices,
        default=Status.SUBMITTED,
    )

    budget = models.ForeignKey(
        BudgetEnvelope,
        on_delete=models.PROTECT,
        related_name="proposals",
        null=True,
        blank=True,
        verbose_name="Enveloppe budgétaire",
    )

    estimated_cost = models.DecimalField(
        "Coût estimé (TND)",
        max_digits=12,
        decimal_places=3,
        validators=[MinValueValidator(Decimal("0.001"))],
        null=True,
        blank=True,
    )

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]

        indexes = [
            models.Index(fields=["municipality", "status"]),
        ]

        verbose_name = "Proposition citoyenne"
        verbose_name_plural = "Propositions citoyennes"

    def clean(self):
        super().clean()

        if self.budget_id and self.municipality_id:
            matching_budget = BudgetEnvelope.objects.filter(
                pk=self.budget_id,
                municipality_id=self.municipality_id,
            ).exists()

            if not matching_budget:
                raise ValidationError({
                    "budget":
                        "Choisissez une enveloppe de la même municipalité."
                })

    def __str__(self):
        return self.title
class Contribution(models.Model):
    proposal = models.ForeignKey(
        CitizenProposal,
        on_delete=models.PROTECT,
        related_name="contributions",
        verbose_name="Proposition",
    )

    contributor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="contributions",
        verbose_name="Citoyen",
    )

    amount = models.DecimalField(
        "Contribution simulée (TND)",
        max_digits=12,
        decimal_places=3,
        validators=[MinValueValidator(Decimal("0.001"))],
    )

    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        verbose_name = "Contribution"
        verbose_name_plural = "Contributions"

        constraints = [
            models.UniqueConstraint(
                fields=["proposal", "contributor"],
                name="unique_proposal_contributor",
            ),
            models.CheckConstraint(
                condition=models.Q(amount__gt=0),
                name="contribution_amount_positive",
            ),
        ]

    def clean(self):
        super().clean()

        if not self.proposal_id or not self.contributor_id:
            return

        errors = {}

        if self.contributor.role != StakeholderUser.Role.COOP_MEMBER:
            errors["contributor"] = (
                "Sélectionnez un compte ayant le rôle Citoyen."
            )
        elif (
            self.contributor.municipality_id
            != self.proposal.municipality_id
        ):
            errors["contributor"] = (
                "Le citoyen doit appartenir à la même municipalité."
            )

        if (
            not self.proposal.budget_id
            or self.proposal.estimated_cost is None
        ):
            errors["proposal"] = (
                "Renseignez d'abord le budget et le coût estimé."
            )
        elif self.proposal.status == CitizenProposal.Status.REJECTED:
            errors["proposal"] = "Cette proposition a été refusée."

        if errors:
            raise ValidationError(errors)

    def __str__(self):
        return f"{self.contributor.username} - {self.amount} TND"
class WorksProject(models.Model):
    class Status(models.TextChoices):
        PLANNED = "PLANNED", "Planifié"
        IN_PROGRESS = "IN_PROGRESS", "En cours"
        COMPLETED = "COMPLETED", "Terminé"
        SUSPENDED = "SUSPENDED", "Suspendu"

    proposal = models.OneToOneField(
        CitizenProposal,
        on_delete=models.PROTECT,
        related_name="works_project",
        verbose_name="Proposition",
    )

    reference = models.SlugField(
        "Référence",
        max_length=40,
        unique=True,
    )

    status = models.CharField(
        "Statut",
        max_length=16,
        choices=Status.choices,
        default=Status.PLANNED,
    )

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]
        verbose_name = "Projet de travaux"
        verbose_name_plural = "Projets de travaux"

        indexes = [
            models.Index(fields=["status", "-created_at"]),
        ]

    def clean(self):
        super().clean()

        if self.proposal_id:
            if (
                not self.proposal.budget_id
                or self.proposal.estimated_cost is None
            ):
                raise ValidationError({
                    "proposal":
                        "Renseignez d'abord le budget et le coût estimé."
                })

            if (
                self._state.adding
                and self.proposal.status == CitizenProposal.Status.REJECTED
            ):
                raise ValidationError({
                    "proposal": "Cette proposition a été refusée."
                })

    def __str__(self):
        return f"{self.reference} - {self.proposal.title}"


class Milestone(models.Model):
    class Status(models.TextChoices):
        PLANNED = "PLANNED", "Planifié"
        SUBMITTED = "SUBMITTED", "À vérifier"
        APPROVED = "APPROVED", "Validé"
        REJECTED = "REJECTED", "Refusé"

    project = models.ForeignKey(
        WorksProject,
        on_delete=models.PROTECT,
        related_name="milestones",
        verbose_name="Projet",
    )

    title = models.CharField("Intitulé", max_length=160)

    sequence = models.PositiveSmallIntegerField(
        "Ordre",
        validators=[MinValueValidator(1)],
    )

    expected_progress = models.DecimalField(
        "Avancement global attendu (%)",
        max_digits=5,
        decimal_places=2,
        validators=[
            MinValueValidator(Decimal("0")),
            MaxValueValidator(Decimal("100")),
        ],
    )

    due_date = models.DateField(
        "Date prévue",
        null=True,
        blank=True,
    )

    status = models.CharField(
        "Statut",
        max_length=16,
        choices=Status.choices,
        default=Status.PLANNED,
    )

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["project", "sequence"]
        verbose_name = "Jalon"
        verbose_name_plural = "Jalons"

        constraints = [
            models.UniqueConstraint(
                fields=["project", "sequence"],
                name="unique_milestone_sequence",
            ),
            models.CheckConstraint(
                condition=models.Q(
                    expected_progress__gte=0,
                    expected_progress__lte=100,
                ),
                name="milestone_progress_valid",
            ),
            models.CheckConstraint(
                condition=models.Q(sequence__gte=1),
                name="milestone_sequence_positive",
            ),
        ]

    def __str__(self):
        return (
            f"{self.project.reference} - "
            f"{self.sequence}: {self.title}"
        )
class InspectionReport(models.Model):
    milestone = models.ForeignKey(
        Milestone,
        on_delete=models.PROTECT,
        related_name="inspections",
        verbose_name="Jalon inspecté",
    )

    reported_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="inspection_reports",
        verbose_name="Citoyen",
    )

    observed_at = models.DateTimeField(
        "Date de l'observation",
        default=timezone.now,
    )

    observed_progress = models.DecimalField(
        "Avancement global observé (%)",
        max_digits=5,
        decimal_places=2,
        validators=[
            MinValueValidator(Decimal("0")),
            MaxValueValidator(Decimal("100")),
        ],
    )

    latitude = models.DecimalField(
        "Latitude",
        max_digits=9,
        decimal_places=6,
        validators=[
            MinValueValidator(Decimal("-90")),
            MaxValueValidator(Decimal("90")),
        ],
    )

    longitude = models.DecimalField(
        "Longitude",
        max_digits=9,
        decimal_places=6,
        validators=[
            MinValueValidator(Decimal("-180")),
            MaxValueValidator(Decimal("180")),
        ],
    )

    description = models.TextField("Constat du citoyen")

    photo_url = models.URLField(
        "Lien vers une photo",
        max_length=500,
        blank=True,
    )

    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-observed_at"]
        verbose_name = "Inspection citoyenne"
        verbose_name_plural = "Inspections citoyennes"

        constraints = [
            models.CheckConstraint(
                condition=models.Q(
                    observed_progress__gte=0,
                    observed_progress__lte=100,
                ),
                name="inspection_progress_valid",
            ),
            models.CheckConstraint(
                condition=models.Q(latitude__gte=-90, latitude__lte=90),
                name="inspection_latitude_valid",
            ),
            models.CheckConstraint(
                condition=models.Q(longitude__gte=-180, longitude__lte=180),
                name="inspection_longitude_valid",
            ),
        ]

    def clean(self):
        super().clean()

        if not self.milestone_id or not self.reported_by_id:
            return

        municipality_id = (
            Milestone.objects
            .filter(pk=self.milestone_id)
            .values_list(
                "project__proposal__municipality_id",
                flat=True,
            )
            .first()
        )

        if municipality_id is None:
            return

        citizen_is_allowed = StakeholderUser.objects.filter(
            pk=self.reported_by_id,
            role=StakeholderUser.Role.COOP_MEMBER,
            municipality_id=municipality_id,
        ).exists()

        if not citizen_is_allowed:
            raise ValidationError({
                "reported_by": (
                    "Choisissez un citoyen de la municipalité du projet."
                ),
            })

    def __str__(self):
        return (
            f"Inspection du jalon {self.milestone_id}"
            f" - {self.observed_progress} %"
        )
class InspectionReview(models.Model):
    class Decision(models.TextChoices):
        VALIDATED = "VALIDATED", "Constat validé"
        REJECTED = "REJECTED", "Constat refusé"

    inspection = models.OneToOneField(
        InspectionReport,
        on_delete=models.PROTECT,
        related_name="review",
    )

    decision = models.CharField(
        max_length=10,
        choices=Decision.choices,
    )

    comment = models.TextField(
        "Commentaire de l'auditeur",
        max_length=2000,
    )

    reviewed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="inspection_reviews",
    )

    reviewed_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-reviewed_at"]
        verbose_name = "Vérification d'inspection"
        verbose_name_plural = "Vérifications d'inspections"

        constraints = [
            models.CheckConstraint(
                condition=models.Q(
                    decision__in=["VALIDATED", "REJECTED"],
                ),
                name="inspection_review_decision_valid",
            ),
        ]

    def __str__(self):
        return f"Inspection {self.inspection_id} : {self.decision}"
class ProposalSimilarityReview(models.Model):
    class Decision(models.TextChoices):
        CONFIRMED = "CONFIRMED", "Même besoin"
        DISTINCT = "DISTINCT", "Besoins distincts"

    proposal_a = models.ForeignKey(
        CitizenProposal,
        on_delete=models.PROTECT,
        related_name="similarity_reviews_a",
    )

    proposal_b = models.ForeignKey(
        CitizenProposal,
        on_delete=models.PROTECT,
        related_name="similarity_reviews_b",
    )

    decision = models.CharField(
        max_length=10,
        choices=Decision.choices,
    )

    comment = models.TextField(max_length=2000)

    reviewed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="proposal_similarity_reviews",
    )

    reviewed_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-reviewed_at"]

        constraints = [
            models.UniqueConstraint(
                fields=["proposal_a", "proposal_b"],
                name="unique_proposal_similarity_review",
            ),
            models.CheckConstraint(
                condition=models.Q(
                    proposal_a__lt=models.F("proposal_b"),
                ),
                name="proposal_review_pair_ordered",
            ),
            models.CheckConstraint(
                condition=models.Q(
                    decision__in=["CONFIRMED", "DISTINCT"],
                ),
                name="proposal_review_decision_valid",
            ),
        ]

    def clean(self):
        super().clean()

        if not self.proposal_a_id or not self.proposal_b_id:
            return

        towns = list(
            CitizenProposal.objects.filter(
                pk__in=[
                    self.proposal_a_id,
                    self.proposal_b_id,
                ],
            ).values_list("municipality_id", flat=True)
        )

        if len(towns) == 2 and towns[0] != towns[1]:
            raise ValidationError(
                "Les propositions doivent être de la même municipalité."
            )

        if towns and self.reviewed_by_id:
            allowed = StakeholderUser.objects.filter(
                pk=self.reviewed_by_id,
                role=StakeholderUser.Role.REGIONAL_AUDITOR,
                municipality_id=towns[0],
            ).exists()

            if not allowed:
                raise ValidationError(
                    "Choisissez un auditeur de cette municipalité."
                )

    def __str__(self):
        return (
            f"Propositions {self.proposal_a_id}/"
            f"{self.proposal_b_id}: {self.decision}"
        )
class QuadraticVote(models.Model):
    budget = models.ForeignKey(
        BudgetEnvelope,
        on_delete=models.PROTECT,
        related_name="quadratic_votes",
    )

    proposal = models.ForeignKey(
        CitizenProposal,
        on_delete=models.PROTECT,
        related_name="quadratic_votes",
    )

    voter = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="quadratic_votes",
    )

    votes = models.PositiveSmallIntegerField(
        validators=[
            MinValueValidator(1),
            MaxValueValidator(10),
        ],
    )

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["budget", "proposal", "voter"],
                name="unique_quadratic_vote_allocation",
            ),
            models.CheckConstraint(
                condition=models.Q(
                    votes__gte=1,
                    votes__lte=10,
                ),
                name="quadratic_vote_range_valid",
            ),
        ]

    def clean(self):
        super().clean()

        if not all([
            self.budget_id,
            self.proposal_id,
            self.voter_id,
        ]):
            return

        if self.proposal.budget_id != self.budget_id:
            raise ValidationError(
                "Cette proposition ne dépend pas de cette enveloppe."
            )

        if (
            self.proposal.municipality_id != self.budget.municipality_id
            or self.voter.municipality_id != self.budget.municipality_id
            or self.voter.role != StakeholderUser.Role.COOP_MEMBER
        ):
            raise ValidationError(
                "Le votant doit être un citoyen de cette municipalité."
            )

    def __str__(self):
        return (
            f"{self.voter_id} / proposition "
            f"{self.proposal_id}: {self.votes} voix"
        )
class MilestoneValidation(models.Model):
    milestone = models.OneToOneField(
        Milestone,
        on_delete=models.PROTECT,
        related_name="validation",
    )

    inspection = models.ForeignKey(
        InspectionReport,
        on_delete=models.PROTECT,
        related_name="milestone_validations",
    )

    validated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="milestone_validations",
    )

    comment = models.TextField(max_length=2000)

    validated_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"Validation du jalon {self.milestone_id}"
class ProjectFundingPlan(models.Model):
    project = models.OneToOneField(
        WorksProject,
        on_delete=models.PROTECT,
        related_name="funding_plan",
    )

    budget = models.ForeignKey(
        BudgetEnvelope,
        on_delete=models.PROTECT,
        related_name="funding_plans",
    )

    direct_amount = models.DecimalField(
        max_digits=12, decimal_places=3,
    )

    matching_amount = models.DecimalField(
        max_digits=12, decimal_places=3,
    )

    total_amount = models.DecimalField(
        max_digits=12, decimal_places=3,
    )

    schedule = models.JSONField(default=list)

    authorized_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="authorized_funding_plans",
    )

    created_at = models.DateTimeField(auto_now_add=True)
    simulation_only = models.BooleanField(
        default=True,
        editable=False,
    )

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=models.Q(
                    direct_amount__gte=0,
                    matching_amount__gte=0,
                    total_amount__gt=0,
                ),
                name="funding_plan_amounts_valid",
            ),
            models.CheckConstraint(
                condition=models.Q(
                    total_amount=(
                        models.F("direct_amount")
                        + models.F("matching_amount")
                    )
                ),
                name="funding_plan_total_valid",
            ),
        ]


class FundingTranche(models.Model):
    plan = models.ForeignKey(
        ProjectFundingPlan,
        on_delete=models.PROTECT,
        related_name="tranches",
    )

    validation = models.OneToOneField(
        MilestoneValidation,
        on_delete=models.PROTECT,
        related_name="funding_tranche",
    )

    amount = models.DecimalField(
        max_digits=12,
        decimal_places=3,
    )

    authorized_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="authorized_funding_tranches",
    )

    created_at = models.DateTimeField(auto_now_add=True)
    simulation_only = models.BooleanField(
        default=True,
        editable=False,
    )

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=models.Q(amount__gt=0),
                name="funding_tranche_amount_positive",
            ),
        ]
class MunicipalTelemetryReading(models.Model):
    event_id = models.UUIDField(primary_key=True, editable=False)
    milestone = models.ForeignKey(
        Milestone, on_delete=models.PROTECT,
        related_name="telemetry_readings",
    )
    reported_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT,
        related_name="telemetry_readings",
    )
    observed_at = models.DateTimeField(db_index=True)
    observed_progress = models.DecimalField(max_digits=5, decimal_places=2)
    simulated_disbursed_percent = models.DecimalField(max_digits=5, decimal_places=2)
    latitude = models.DecimalField(max_digits=9, decimal_places=6)
    longitude = models.DecimalField(max_digits=9, decimal_places=6)
    ground_truth_anomaly = models.BooleanField(default=False)
    scenario = models.CharField(max_length=32)
    payload_sha256 = models.CharField(max_length=64, editable=False)
    source = models.CharField(max_length=16, default="SIMULATOR", editable=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["observed_at", "event_id"]
        indexes = [models.Index(fields=["milestone", "observed_at"])]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(
                    observed_progress__gte=0, observed_progress__lte=100,
                    simulated_disbursed_percent__gte=0,
                    simulated_disbursed_percent__lte=100,
                ),
                name="telemetry_percentages_valid",
            ),
            models.CheckConstraint(
                condition=models.Q(
                    latitude__gte=-90, latitude__lte=90,
                    longitude__gte=-180, longitude__lte=180,
                ),
                name="telemetry_coordinates_valid",
            ),
        ]