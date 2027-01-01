"""Real synchronous PyO3 client. No executor/fan-out substitution."""

API = 1


class Adapter:
    def __init__(self, variant):
        if variant != "V2cClient":
            raise ValueError("unknown public API")
        from trishul_snmp_rust import V2cClient

        self.client = V2cClient

    def supports(self, s):
        if s.get("batch") == "async32x20":
            return "no-public-async-single-session"
        if s["op"] != "get":
            return "not-admitted-rust-walk"
        if len(s["oids"]) != 1:
            return "no-single-pdu-multi-get"
        return None

    async def open(self, host, port, community, timeout, retries):
        self.m = self.client(host, port=port, community=community, timeout=timeout, retries=retries)

    def operation(self, s):
        oid = ".".join(map(str, s["oids"][0]))

        async def call():
            return self.m.get(oid)

        return call

    def rows(self, s, raw):
        oid, value = raw
        if type(value) is not int:
            raise ValueError("int required for fixture INTEGER")
        yield (tuple(int(x) for x in oid.strip(".").split(".")), "INTEGER", value)

    async def close(self):
        self.m.close()
