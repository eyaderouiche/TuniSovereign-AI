from .models import CitizenProposal
from .proposal_clusterer_skill import DarjaProposalClustererSkill


def find_similar_proposals(proposal_id, threshold=0.60, queryset=None):
    proposals = (
        CitizenProposal.objects.all()
        if queryset is None
        else queryset
    )

    fields = [
        "id",
        "title",
        "municipality_id",
        "location_description",
    ]

    source = proposals.values(*fields).get(pk=proposal_id)

    candidates = (
        proposals
        .filter(municipality_id=source["municipality_id"])
        .exclude(pk=proposal_id)
        .exclude(status=CitizenProposal.Status.REJECTED)
        .values(*fields)
    )

    return DarjaProposalClustererSkill().execute(
        source,
        list(candidates),
        threshold=threshold,
    )