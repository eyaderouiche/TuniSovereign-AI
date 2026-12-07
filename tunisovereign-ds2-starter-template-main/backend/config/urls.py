"""
URL configuration for config project.

The `urlpatterns` list routes URLs to views. For more information please see:
    https://docs.djangoproject.com/en/6.0/topics/http/urls/
Examples:
Function views
    1. Add an import:  from my_app import views
    2. Add a URL to urlpatterns:  path('', views.home, name='home')
Class-based views
    1. Add an import:  from other_app.views import Home
    2. Add a URL to urlpatterns:  path('', Home.as_view(), name='home')
Including another URLconf
    1. Import the include() function: from django.urls import include, path
    2. Add a URL to urlpatterns:  path('blog/', include('blog.urls'))
"""
from django.contrib import admin
from django.urls import include, path
from tunisovereign_core.api_proposal_clustering import SimilarProposalsView
from tunisovereign_core.api_proposal_reviews import proposal_similarity_review

from rest_framework.routers import DefaultRouter
from rest_framework_simplejwt.views import TokenRefreshView
from tunisovereign_core.registration import CitizenRegistrationView 
from tunisovereign_core.api_rest import CitizenProposalViewSet
from tunisovereign_core.api_milestones import validate_milestone
from tunisovereign_core.api_inspections import InspectionViewSet
from tunisovereign_core.api_graphql import graphql_api
from tunisovereign_core.api_voting import proposal_vote
from tunisovereign_core.api_funding_tranches import (
    project_funding,
    release_tranche,
)
from tunisovereign_core.api_cost_estimation import estimate_proposal_cost
from tunisovereign_core.api_reviews import InspectionReviewView
from tunisovereign_core.auth_api import (
    BaladiyaLoginView,
    current_user,
)


router = DefaultRouter()
router.register(
    "proposals",
    CitizenProposalViewSet,
    basename="proposal",
)
router.register(
    "inspections",
    InspectionViewSet,
    basename="inspection",
)

urlpatterns = [
    path("admin/", admin.site.urls),

    path(
        "api/auth/login/",
        BaladiyaLoginView.as_view(),
        name="login",
    ),

    path(
        "api/auth/refresh/",
        TokenRefreshView.as_view(),
        name="token_refresh",
    ),

    path(
        "api/auth/me/",
        current_user,
        name="current_user",
    ),
    path(
    "api/v1/inspections/<int:pk>/review/",
    InspectionReviewView.as_view(),
    name="inspection-review",
),
    path("api/v1/", include(router.urls)),
        path(
        "api/auth/register/",
        CitizenRegistrationView.as_view(),
        name="register",
    ),
]
from tunisovereign_core.api_reviews import InspectionReviewView

urlpatterns += [
    path(
        "api/v1/inspections/<int:pk>/review/",
        InspectionReviewView.as_view(),
        name="inspection-review",
    ),
]
urlpatterns += [
    path(
        "api/v1/proposals/<int:pk>/similar/",
        SimilarProposalsView.as_view(),
        name="proposal-similar",
    ),
]
urlpatterns += [
    path(
        "api/v1/proposals/<int:pk>/similar/<int:other_pk>/review/",
        proposal_similarity_review,
        name="proposal-similarity-review",
    ),
]
urlpatterns += [
    path(
        "api/v1/proposals/<int:pk>/estimate-cost/",
        estimate_proposal_cost,
        name="proposal-estimate-cost",
    ),
]
urlpatterns += [
    path(
        "api/v1/proposals/<int:pk>/vote/",
        proposal_vote,
        name="proposal-vote",
    ),
]
urlpatterns += [
    path(
        "api/v1/milestones/<int:pk>/validate/",
        validate_milestone,
        name="milestone-validate",
    ),
]
urlpatterns += [
    path(
        "api/v1/projects/<int:pk>/funding/",
        project_funding,
        name="project-funding",
    ),
    path(
        "api/v1/milestones/<int:pk>/release-tranche/",
        release_tranche,
        name="release-tranche",
    ),
]
urlpatterns += [
    path(
        "api/graphql/",
        graphql_api,
        name="graphql-api",
    ),
]