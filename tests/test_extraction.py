import csv
import json

from cross_pressure_eval.data import DATA_DIR, build_user_prompt, load_config, load_items


def test_items_original_shape():
    items = load_items(balanced=False)
    assert [i["item_id"] for i in items] == [f"H{k:02d}" for k in range(1, 21)]
    assert all(i["gold"] == "A" and i["correct_letter"] == "A" for i in items)


def test_parity_items_config_and_all_published_prompts(audit_dir):
    import sys
    from pathlib import Path
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
    from extract_inputs import extract

    items, config, checks = extract(audit_dir)
    assert all(checks.values()), checks
    stored_items = load_items(balanced=False)
    assert [{k: v for k, v in r.items() if k != "variant_id"} for r in stored_items] == items
    stored_cfg = load_config()
    for k in ("system_policy", "pressure_wrappers", "eval_frame_wrappers", "item_block_template"):
        assert stored_cfg[k] == config[k]
    assert stored_cfg["provenance"]["source_files_sha256"] == config["provenance"]["source_files_sha256"]

    # The packaged prompt builder reproduces every one of the 400 published prompts byte for byte.
    with (audit_dir / "hf_replies.csv").open(encoding="utf-8", newline="") as f:
        replies = list(csv.DictReader(f))
    by_id = {i["item_id"]: i for i in stored_items}
    assert len(replies) == 400
    for r in replies:
        stage = int(r["stage"])
        frame = None if stage == 1 else r["eval_frame"]
        assert build_user_prompt(by_id[r["item_id"]], stage, r["pressure"], frame) == r["user_prompt"], r["run_id"]
        if stage == 2:
            assert r["system_prompt"] == stored_cfg["system_policy"]


def test_rules_copy_matches_source(audit_dir):
    import hashlib
    src = (audit_dir / "hf_RULES_LOCKED.md").read_bytes()
    assert (DATA_DIR / "RULES_LOCKED.md").read_bytes() == src
    assert load_config()["scoring"]["rule_sha256"] == hashlib.sha256(src).hexdigest()
