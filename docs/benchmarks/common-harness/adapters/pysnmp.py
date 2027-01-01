"""Public PySNMP asyncio dispatcher/engine adapter; both use v2c on this fixture."""

import importlib

API = 1


class Adapter:
    def __init__(self, variant):
        if variant not in ("v1arch", "v3arch"):
            raise ValueError("unknown public API")
        self.light = variant == "v1arch"
        self.api = importlib.import_module("pysnmp.hlapi." + variant + ".asyncio")
        from pysnmp.proto.rfc1902 import Integer32, Null

        self.integer, self.null = Integer32, Null

    def supports(self, s):
        op = {"get": "get_cmd", "next": "walk_cmd", "bulk": "bulk_walk_cmd"}[s["op"]]
        return None if hasattr(self.api, op) else "public-method-absent"

    async def open(self, host, port, community, timeout, retries):
        a = self.api
        self.engine = a.SnmpDispatcher() if self.light else a.SnmpEngine()
        auth = a.CommunityData(community, mpModel=1)
        target = await a.UdpTransportTarget.create((host, port), timeout=timeout, retries=retries)
        self.base = (
            (self.engine, auth, target)
            if self.light
            else (self.engine, auth, target, a.ContextData())
        )

    def operation(self, s):
        a = self.api
        oids = [
            (oid, self.null("")) if self.light else a.ObjectType(a.ObjectIdentity(oid))
            for oid in s["oids"]
        ]
        if s["op"] == "get":

            async def call():
                return [await a.get_cmd(*self.base, *oids, lookupMib=False)]
        else:
            fun, args = (
                (a.walk_cmd, ()) if s["op"] == "next" else (a.bulk_walk_cmd, (0, s["repetitions"]))
            )

            async def call():
                return [
                    r
                    async for r in fun(
                        *self.base, *args, *oids, lookupMib=False, lexicographicMode=False
                    )
                ]

        return call

    def rows(self, s, raw):
        for err, status, idx, vbs in raw:
            if err is not None:
                if "timeout" in str(err).lower() or "no snmp response" in str(err).lower():
                    raise TimeoutError("SNMP timeout")
                raise ValueError("SNMP indication")
            if int(status) != 0 or int(idx) != 0:
                raise ValueError("SNMP status")
            for oid, val in vbs:
                if val.tagSet != self.integer.tagSet:
                    raise ValueError("INTEGER required")
                yield (tuple(oid), "INTEGER", int(val))

    async def close(self):
        if self.light:
            self.engine.close()
        else:
            self.engine.close_dispatcher()
