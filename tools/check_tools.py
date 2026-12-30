"""Check tool registration and the read-only status route in memory, without stdio or capture."""
import asyncio
import os
from pathlib import Path
import sys
import tempfile

async def check():
    from fastmcp import Client
    from native_realtime_mcp import mcp
    async with Client(mcp) as client:
        names = {t.name for t in await client.list_tools()}
        result = await client.call_tool("status", {})
        if not {"status", "discover", "bind", "observe", "stop"} <= names or result.data.get("bound") is not False:
            raise RuntimeError("Unexpected tools or initial status")
        print(f"{len(names)} tools; status: bound=false")
        print(", ".join(sorted(names)))

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
    with tempfile.TemporaryDirectory() as temp:
        os.environ.update(LOCALAPPDATA=temp, FASTMCP_CHECK_FOR_UPDATES="off")
        asyncio.run(check())
