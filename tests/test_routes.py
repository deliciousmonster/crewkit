import asyncio
import os
import unittest
from unittest import mock

from crewkit import agent_sdk, routes


class TestGateway:
    name = "test-gateway"

    def refusal(self, backend, asked_backend):
        return None if backend == "api" else "route_not_built:plan"

    async def prepare(self):
        return {"GATEWAY_URL": "https://gw.example"}, "svc"


class Routes(unittest.TestCase):
    def setUp(self):
        self.addCleanup(routes.REGISTRY.pop, "test-gateway", None)

    def test_a_registered_route_resolves_and_prepares_with_no_change_to_agent_sdk(self):
        self.assertIsNone(routes.get("test-gateway"))
        routes.register(TestGateway())
        with mock.patch.dict(os.environ, {"CREW_LLM_ROUTE": "test-gateway"}, clear=True):
            self.assertEqual(agent_sdk.resolve_route("api", asked_backend=True), "test-gateway")
            with self.assertRaises(agent_sdk.Refused) as e:
                agent_sdk.resolve_route("plan", asked_backend=True)
        self.assertEqual(e.exception.reason, "route_not_built:plan")
        self.assertEqual(asyncio.run(agent_sdk._gateway("test-gateway")), ({"GATEWAY_URL": "https://gw.example"}, "svc"))

    def test_direct_and_databricks_are_built_in(self):
        self.assertEqual(sorted(routes.REGISTRY), ["databricks-gateway", "direct"])
        self.assertEqual(asyncio.run(routes.get("direct").prepare()), ({}, None))
