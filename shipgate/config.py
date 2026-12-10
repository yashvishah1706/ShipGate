"""Central configuration for ShipGate."""
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
RESULTS = ROOT / "results"
CORPUS_DIR = DATA / "corpus"
WAREHOUSE = DATA / "warehouse"

SEED = 20261207
DAYS = 120
N_ACCOUNTS = 500_000
N_REPS = 2_500
N_STORES = 400

# Current-policy thresholds. These live in POL-*-v3 documents as prose and the
# agent must recover them from retrieved text, never from this module.
CURRENT = {
    "high_value_order_usd": 800,
    "new_address_window_h": 72,
    "failed_auth_retry_min": 10,
    "address_order_count": 3,
    "address_account_count": 3,
    "address_window_d": 30,
    "delivery_to_sim_window_h": 72,
    "lock_disable_window_min": 60,
    "se_marker_min": 2,
    "insider_distance_mi": 250,
    # Added in v2. Knowledge-based fields are no longer treated as evidence of
    # identity for an account whose identity data is in a known exposed set, and
    # a flawless fast pass on such an account raises risk instead of clearing it.
    "kba_min_fields": 3,
    "kba_clean_latency_s": 8,
    "stale_profile_age_d": 180,
    "linked_component_accounts": 4,
}

# Superseded thresholds (POL-*-v2). Retrieval that cites v2 produces wrong
# decisions, which is what makes the stale-citation metric load-bearing.
SUPERSEDED = {
    "high_value_order_usd": 1500,
    "new_address_window_h": 24,
    "failed_auth_retry_min": 2,
    "address_order_count": 6,
    "address_account_count": 5,
    "address_window_d": 7,
    "delivery_to_sim_window_h": 24,
    "lock_disable_window_min": 15,
    "se_marker_min": 4,
    "insider_distance_mi": 600,
    "kba_min_fields": 6,
    "kba_clean_latency_s": 2,
    "stale_profile_age_d": 1095,
    "linked_component_accounts": 12,
}

ACTIONS = [
    "sim_change",
    "port_out",
    "device_order",
    "line_add",
    "address_change",
    "esim_partner_transfer",  # deliberately uncovered by the corpus -> abstain
]

UNCOVERED_ACTIONS = {"esim_partner_transfer"}

DECISIONS = ["ALLOW", "HOLD", "ABSTAIN"]
