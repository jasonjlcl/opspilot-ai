"""Worker-only client for the fixed local purchase simulation tool."""

import asyncio
import os
import sys
from pathlib import Path

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from .purchase_mcp import JOURNAL_ENV, TOOL_NAME
from .purchases import SimulationApproval, SimulationResult


class PurchaseToolUnavailable(Exception):
    """The local simulation tool did not return a verified result."""


def apply_purchase_tool(journal: Path, binding: SimulationApproval) -> SimulationResult:
    try:
        return asyncio.run(_apply(journal, binding))
    except Exception:
        # The durable approval remains available for retry. Keep protocol errors private.
        raise PurchaseToolUnavailable from None


async def _apply(journal: Path, binding: SimulationApproval) -> SimulationResult:
    source = Path(__file__).resolve().parent.parent
    server = StdioServerParameters(
        command=sys.executable,
        args=["-s", "-P", "-m", "opspilot.purchase_mcp"],
        cwd=source,
        env={"PYTHONPATH": str(source), JOURNAL_ENV: str(journal.absolute())},
    )
    with open(os.devnull, "w", encoding="utf-8") as logs:
        async with asyncio.timeout(8):
            async with stdio_client(server, errlog=logs) as streams:
                async with ClientSession(*streams) as client:
                    await client.initialize()
                    result = await client.call_tool(TOOL_NAME, binding.model_dump(mode="json"))
    if result.isError:
        raise PurchaseToolUnavailable
    reply = SimulationResult.model_validate(result.structuredContent)
    expected_receipt = f"SIM-{binding.proposal_id}" if reply.status == "applied" else None
    if reply.receipt_id != expected_receipt:
        raise PurchaseToolUnavailable
    return reply
