import importlib.util
import sys
import unittest


@unittest.skipUnless(importlib.util.find_spec("mcp"), "MCP extra required")
class Bridge(unittest.IsolatedAsyncioTestCase):
    async def test_stdio(self):
        from mcp import ClientSession, StdioServerParameters
        from mcp.client.stdio import stdio_client

        code = """
from glidepad import bridge
from PIL import Image
from unittest.mock import Mock
device=Mock()
device.capture.return_value=Image.new("RGB",(20,20))
bridge.Desktop=lambda:device
bridge.confirm=lambda *args:True
bridge.main()
"""
        async with (
            stdio_client(
                StdioServerParameters(command=sys.executable, args=["-c", code])
            ) as (read, write),
            ClientSession(read, write) as client,
        ):
            await client.initialize()
            self.assertEqual(
                {x.name for x in (await client.list_tools()).tools},
                {"observe", "act"},
            )
            response = await client.call_tool("observe", {})
            self.assertFalse(response.isError)
            import json

            token = json.loads(response.content[0].text)["token"]
            self.assertEqual(response.content[1].type, "image")
            args = {"token": token, "action": {"op": "click", "x": 10, "y": 10}}
            self.assertFalse((await client.call_tool("act", args)).isError)
            self.assertTrue((await client.call_tool("act", args)).isError)
