"""Combine independently observed Godot release gates for the replay matrix."""


def summarize_matrix(functional, signing_and_recovery, warm_start, cold_start):
    checks = {"functional": functional, "signing_and_recovery": signing_and_recovery,
              "warm_start": warm_start, "cold_start": cold_start}
    states = set(checks.values())
    if states - {"PASS", "FAIL", "NOT_VERIFIED"}:
        raise ValueError("A release check requires PASS, FAIL or NOT_VERIFIED.")
    status = "FAIL" if "FAIL" in states else "NOT_VERIFIED" if "NOT_VERIFIED" in states else "PASS"
    return {"status": status, "release_ready": status == "PASS", "checks": checks,
            "unmet": [name for name, outcome in checks.items() if outcome != "PASS"],
            "exit_code": {"PASS": 0, "FAIL": 2, "NOT_VERIFIED": 3}[status]}
