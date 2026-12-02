"""Single-purpose MCP server for the local synthetic purchase ledger."""

import os
import stat
from pathlib import Path
from uuid import UUID

from mcp.server.fastmcp import FastMCP
from pydantic import ValidationError

from .purchases import PurchaseConflict, PurchaseMissing, PurchaseStore, SimulationApproval, SimulationResult
from .run_store import RunStore

TOOL_NAME = "apply_simulated_purchase"
JOURNAL_ENV = "OPSPILOT_SIMULATION_JOURNAL"


def main() -> None:
    path = Path(os.environ[JOURNAL_ENV])
    mode = path.lstat().st_mode
    if not path.is_absolute() or not stat.S_ISREG(mode) or mode & 0o077:
        raise SystemExit("The simulator requires an existing private local journal.")
    store = PurchaseStore(RunStore(path))
    server = FastMCP("OpsPilot purchase simulator")

    @server.tool(name=TOOL_NAME, structured_output=True)
    def apply_simulated_purchase(proposal_id: UUID, revision: int, payload_hash: str) -> SimulationResult:
        """Record a local simulation receipt for an existing approved proposal revision."""
        try:
            binding = SimulationApproval(proposal_id=proposal_id, revision=revision, payload_hash=payload_hash)
            return store.apply_simulation(binding)
        except (PurchaseMissing, PurchaseConflict, ValidationError):
            raise ValueError("No matching approved simulation was available.") from None

    server.run(transport="stdio")


if __name__ == "__main__":
    main()
