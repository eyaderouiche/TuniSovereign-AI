"""Read-only Strawberry gateway with JWT and request-local DataLoaders."""

import strawberry
from asgiref.sync import async_to_sync, sync_to_async
from strawberry.dataloader import DataLoader
from strawberry.types import Info

from rest_framework import permissions, serializers
from rest_framework.decorators import (
    api_view, authentication_classes, permission_classes,
)
from rest_framework.exceptions import PermissionDenied
from rest_framework.response import Response
from rest_framework_simplejwt.authentication import JWTAuthentication

from .models import CitizenProposal, Municipality, StakeholderUser


@strawberry.type
class AuthorNode:
    id: strawberry.ID
    username: str


@strawberry.type
class MunicipalityNode:
    id: strawberry.ID
    name: str
    governorate: str


@sync_to_async(thread_sensitive=True)
def author_batch(keys):
    rows = StakeholderUser.objects.filter(pk__in=keys).values("pk", "username")
    by_id = {
        row["pk"]: AuthorNode(id=strawberry.ID(str(row["pk"])), username=row["username"])
        for row in rows
    }
    return [by_id.get(key) for key in keys]


@sync_to_async(thread_sensitive=True)
def municipality_batch(keys):
    rows = Municipality.objects.filter(pk__in=keys).values("pk", "name", "governorate")
    by_id = {
        row["pk"]: MunicipalityNode(
            id=strawberry.ID(str(row["pk"])),
            name=row["name"], governorate=row["governorate"],
        )
        for row in rows
    }
    return [by_id.get(key) for key in keys]


@strawberry.type
class ProposalNode:
    id: strawberry.ID
    title: str
    status: str
    estimated_cost: str | None
    author_key: strawberry.Private[int]
    municipality_key: strawberry.Private[int]

    @strawberry.field
    async def author(self, info: Info) -> AuthorNode | None:
        return await info.context["authors"].load(self.author_key)

    @strawberry.field
    async def municipality(self, info: Info) -> MunicipalityNode | None:
        return await info.context["municipalities"].load(self.municipality_key)


def visible_proposals(user):
    queryset = CitizenProposal.objects.all()
    if user.role not in StakeholderUser.Role.values:
        return queryset.none()
    if user.role == StakeholderUser.Role.NATIONAL_ADMIN:
        return queryset
    if user.municipality_id is None:
        return queryset.none()
    queryset = queryset.filter(municipality_id=user.municipality_id)
    if user.role == StakeholderUser.Role.COOP_MEMBER:
        queryset = queryset.filter(author=user)
    return queryset


@sync_to_async(thread_sensitive=True)
def fetch_proposals(user, first, proposal_id=None):
    queryset = visible_proposals(user).order_by("pk")
    if proposal_id is not None:
        queryset = queryset.filter(pk=proposal_id)
    rows = queryset.values(
        "pk", "title", "status", "estimated_cost", "author_id", "municipality_id",
    )[:first]
    return [
        ProposalNode(
            id=strawberry.ID(str(row["pk"])), title=row["title"], status=row["status"],
            estimated_cost=str(row["estimated_cost"]) if row["estimated_cost"] is not None else None,
            author_key=row["author_id"], municipality_key=row["municipality_id"],
        )
        for row in rows
    ]


@strawberry.type
class Query:
    @strawberry.field
    def me(self, info: Info) -> AuthorNode:
        user = info.context["user"]
        return AuthorNode(id=strawberry.ID(str(user.pk)), username=user.username)

    @strawberry.field
    async def proposals(self, info: Info, first: int = 20) -> list[ProposalNode]:
        if not 1 <= first <= 100:
            raise ValueError("first doit être compris entre 1 et 100.")
        return await fetch_proposals(info.context["user"], first)

    @strawberry.field
    async def proposal(self, info: Info, id: strawberry.ID) -> ProposalNode | None:
        try:
            proposal_id = int(id)
        except (ValueError, TypeError):
            return None
        if not 1 <= proposal_id <= 2**63 - 1:
            return None
        rows = await fetch_proposals(info.context["user"], 1, proposal_id)
        return rows[0] if rows else None


schema = strawberry.Schema(query=Query)


class GraphQLRequest(serializers.Serializer):
    query = serializers.CharField(max_length=12000)
    variables = serializers.JSONField(default=dict, allow_null=True)
    operationName = serializers.CharField(required=False, allow_null=True)

    def validate_variables(self, value):
        if value is None:
            return {}
        if not isinstance(value, dict):
            raise serializers.ValidationError("variables doit être un objet JSON.")
        return value


async def execute_query(user, data):
    # New loaders for every execution: no cache shared between users.
    context = {
        "user": user,
        "authors": DataLoader(load_fn=author_batch),
        "municipalities": DataLoader(load_fn=municipality_batch),
    }
    result = await schema.execute(
        data["query"],
        variable_values=data["variables"],
        operation_name=data.get("operationName"),
        context_value=context,
    )
    response = {"data": result.data}
    if result.errors:
        response["errors"] = [error.formatted for error in result.errors]
    return response


@api_view(["POST"])
@authentication_classes([JWTAuthentication])
@permission_classes([permissions.IsAuthenticated])
def graphql_api(request):
    if request.user.role not in StakeholderUser.Role.values:
        raise PermissionDenied("Rôle non autorisé.")
    serializer = GraphQLRequest(data=request.data)
    serializer.is_valid(raise_exception=True)
    return Response(async_to_sync(execute_query)(request.user, serializer.validated_data))
