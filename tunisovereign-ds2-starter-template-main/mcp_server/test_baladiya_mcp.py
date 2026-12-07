import asyncio
import json
import os
import sys
from pathlib import Path

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from pydantic import AnyUrl


ROOT = Path(__file__).resolve().parents[1]


def tool_data(result):
    if result.isError:
        raise RuntimeError(str(result.content))

    if result.structuredContent is not None:
        return result.structuredContent

    for block in result.content:
        if block.type == "text":
            return json.loads(block.text)

    raise RuntimeError("Aucun résultat JSON reçu.")


async def main():
    environment = {
        key: os.environ[key]
        for key in ("PYTHONPATH", "DJANGO_SETTINGS_MODULE")
        if key in os.environ
    }

    parameters = StdioServerParameters(
        command=sys.executable,
        args=[
            "-u",
            str(ROOT / "mcp_server" / "baladiya_mcp.py"),
        ],
        cwd=str(ROOT),
        env=environment,
    )

    async with stdio_client(parameters) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()

            tools = await session.list_tools()
            templates = await session.list_resource_templates()

            print(
                "Outils disponibles :",
                [tool.name for tool in tools.tools],
            )
            print(
                "Resources disponibles :",
                len(templates.resourceTemplates),
            )

            budget_resource = await session.read_resource(
                AnyUrl(
                    "baladiya://municipality/sbeitla/budget/2026"
                )
            )

            budget = json.loads(budget_resource.contents[0].text)
            print("Enveloppe municipale :", budget["matching_pool"])

            result = await session.call_tool(
                "simulate_quadratic_funding",
                {
                    "municipality_code": "sbeitla",
                    "year": 2026,
                },
            )

            report = tool_data(result)

            if not report["proposals"]:
                raise RuntimeError(
                    "Ajoutez une proposition avec budget et coût estimé."
                )

            proposal_id = report["proposals"][0]["proposal_id"]

            await session.read_resource(
                AnyUrl(f"baladiya://proposal/{proposal_id}")
            )

            result = await session.call_tool(
                "analyze_proposal_funding",
                {"proposal_id": proposal_id},
            )

            proposal = tool_data(result)

            print("Projet testé :", proposal["title"])
            print(
                "Contributions :",
                proposal["direct_contributions"],
            )
            print(
                "Complément simulé :",
                proposal["simulated_matching"],
            )

            prompt = await session.get_prompt(
                "review_municipal_proposal",
                arguments={
                    "proposal_title": proposal["title"],
                    "municipality_code": "sbeitla",
                },
            )

            if not prompt.messages:
                raise RuntimeError("Le prompt MCP est vide.")

            print("TEST MCP REUSSI")


if __name__ == "__main__":
    asyncio.run(main())