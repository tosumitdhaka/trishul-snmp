"""Public async pure-Python manager, numeric OIDs, no MIBs."""

API = 1


class Adapter:
    def __init__(self, variant):
        if variant != "manager":
            raise ValueError("unknown public API")
        from trishul_snmp import IntegerValue, V2cManager

        self.integer, self.manager = IntegerValue, V2cManager

    def supports(self, spec):
        return None

    async def open(self, host, port, community, timeout, retries):
        self.m = self.manager(
            host=host, port=port, community=community, timeout=timeout, retries=retries
        )
        await self.m.open()

    def operation(self, s):
        if s["op"] == "get":

            async def call():
                return await self.m.get(*s["oids"])
        else:

            async def call():
                return await self.m.walk(
                    s["oids"][0], bulk=s["op"] == "bulk", max_repetitions=s["repetitions"]
                )

        return call

    def rows(self, s, raw):
        if s["op"] == "get":
            if int(raw.error_status) != 0 or int(raw.error_index) != 0:
                raise ValueError("SNMP status")
            raw = raw.varbinds
        for vb in raw:
            if type(vb.value) is not self.integer:
                raise ValueError("INTEGER required")
            yield (tuple(vb.oid), "INTEGER", vb.value.value)

    async def close(self):
        await self.m.close()
