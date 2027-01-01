"""Show profile capabilities without importing any participant."""

import json
import sys

from configuration import load_config, public
from contract import CASES, FAMILIES, VERSION

if __name__ == "__main__":
    c = load_config(sys.argv[1])
    print(
        json.dumps(
            {
                "contract": VERSION,
                "families": FAMILIES,
                "runnable_cases": list(CASES),
                "participants": public(c)["participants"],
            },
            indent=2,
        )
    )
