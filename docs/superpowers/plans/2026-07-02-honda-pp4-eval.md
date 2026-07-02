# Honda PP4 Escalation Eval — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Make the Honda oracle eval reflect PP4 escalation — easy cases scored over 2 turns (customer ladder → internal), hard/abstain over 1 turn — plus a routing KPI and a slice×failure-mode table to target DPO.

**Architecture:** Gold gains `sub_cause` + `difficulty` (auto-gen from ground truth, with hard sub_causes injecting a distinguishing complaint cue). `eval/honda.py` drives turns by `difficulty`, scores the customer turn structurally and the internal turn with the existing oracle, and adds routing / TH1-self-contained / DPO-targeting reporting. Reference stays monolithic (Hướng A): customer fields grade turn 1, internal fields grade turn 2.

**Tech Stack:** Python 3.12, `uv`, pytest. No new dependencies.

## Global Constraints

- Package manager: `uv` only. Run: `uv run <cmd>`. Tests: `uv run pytest`.
- All generated content is **English**; comments may be Vietnamese.
- Never invent facts — everything derives from `src/slm_coach/ground_truth.py`; every generated sample must pass `src/slm_coach/oracle.py`.
- Escalation user turn MUST be verbatim: `"I tried those steps and it still isn't working."` (matches the 416 training records).
- Gold generation is deterministic (seed 999). `set_seed` respected by the CLI.
- Difficulty labels come from §1b of `docs/escalation-methods.md`: 16 easy / 11 hard.
- Full type hints + Google-style docstrings; no `print` in `src/`.

---

### Task 1: Difficulty source of truth (`ground_truth.py`)

**Files:**
- Modify: `src/slm_coach/ground_truth.py` (add sets + `difficulty_of` near `SUB_CAUSES`, ~line 844)
- Test: `tests/test_honda.py`

**Interfaces:**
- Produces: `EASY_SUB_CAUSES: frozenset[str]`, `HARD_SUB_CAUSES: frozenset[str]`, `difficulty_of(rc_class: str, sub_cause: str | None) -> str` (`"easy" | "hard" | "abstain"`).

- [ ] **Step 1: Write the failing test**

```python
# tests/test_honda.py
from slm_coach.ground_truth import (
    EASY_SUB_CAUSES, HARD_SUB_CAUSES, SUB_CAUSES, difficulty_of, ABSTAIN,
)

def test_difficulty_of_maps_easy_hard_abstain():
    assert difficulty_of("TCU_OFFLINE", "no_signal_garage") == "easy"
    assert difficulty_of("TCU_OFFLINE", "tcu_hardware_fault") == "hard"
    assert difficulty_of("PAYMENT_WEBHOOK_LOST", "webhook_dropped") == "hard"
    assert difficulty_of(ABSTAIN, None) == "abstain"
    assert difficulty_of("TCU_OFFLINE", None) == "abstain"

def test_difficulty_sets_partition_all_sub_causes():
    all_subs = {s for subs in SUB_CAUSES.values() for s in subs}
    assert EASY_SUB_CAUSES | HARD_SUB_CAUSES == all_subs
    assert not (EASY_SUB_CAUSES & HARD_SUB_CAUSES)
    assert len(EASY_SUB_CAUSES) == 16 and len(HARD_SUB_CAUSES) == 11
```

- [ ] **Step 2: Run test to verify it fails**

Run: `uv run pytest tests/test_honda.py::test_difficulty_of_maps_easy_hard_abstain -v`
Expected: FAIL with `ImportError: cannot import name 'difficulty_of'`.

- [ ] **Step 3: Write minimal implementation**

Add just below the `SUB_CAUSES` dict in `src/slm_coach/ground_truth.py`:

```python
#: Escalation difficulty per sub_cause (docs/escalation-methods.md §1b): easy = customer can act
#: (→ 2-turn escalation), hard = internal/engineer only (→ single-turn internal).
EASY_SUB_CAUSES: frozenset[str] = frozenset({
    "no_signal_garage", "weak_signal_remote", "tcu_asleep", "tcu_firmware_hang",
    "low_12v_battery", "carrier_outage",
    "app_client_cache", "multi_device_sync_lag", "ccs_server_cache_ttl",
    "cdn_edge_cache", "invalidation_missed",
    "webhook_delayed", "payment_pending_review",
    "stale_scope", "token_expired", "multi_account_mismatch",
})
HARD_SUB_CAUSES: frozenset[str] = frozenset({
    "tcu_hardware_fault",
    "region_not_in_matrix", "trim_not_in_matrix", "plan_tier_not_enabled",
    "matrix_stale_new_model_year", "rule_misconfig_bug", "promo_bundle_edge",
    "webhook_dropped", "duplicate_charge_no_grant", "partial_provision",
    "scope_mapping_bug",
})


def difficulty_of(rc_class: str, sub_cause: str | None) -> str:
    """Map an (rc, sub_cause) to escalation difficulty.

    Returns ``"easy"`` (customer ladder → escalate), ``"hard"`` (internal now), or ``"abstain"``
    (no concrete sub_cause / INSUFFICIENT_EVIDENCE).
    """
    if rc_class == ABSTAIN or sub_cause is None:
        return "abstain"
    if sub_cause in EASY_SUB_CAUSES:
        return "easy"
    if sub_cause in HARD_SUB_CAUSES:
        return "hard"
    raise ValueError(f"unknown sub_cause {sub_cause!r} for {rc_class}")
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `uv run pytest tests/test_honda.py -k difficulty -v`
Expected: PASS (2 tests).

- [ ] **Step 5: Commit**

```bash
git add src/slm_coach/ground_truth.py tests/test_honda.py
git commit -m "feat(eval): add sub_cause difficulty map (easy/hard/abstain)"
```

---

### Task 2: Hard sub_cause cues + `build_case(sub_cause=...)` (`core.py`)

**Files:**
- Modify: `src/slm_coach/datagen/core.py` (add `_HARD_SUBCAUSE_CUES` near `_RC_CUES` ~line 56; extend `build_case` ~line 450)
- Test: `tests/test_honda.py`

**Interfaces:**
- Consumes: `build_resolution(..., sub_cause=None)` (already supports it), `difficulty_of` (Task 1).
- Produces: `build_case(rng, rc, *, sub_cause: str | None = None, n_cues=None, style="clean") -> Case` — when `sub_cause` is a hard mixed-RC cause, the complaint carries a distinguishing hard cue AND the resolution emits `diagnosis.sub_cause`.

- [ ] **Step 1: Write the failing test**

```python
# tests/test_honda.py
import random
from slm_coach.datagen.core import build_case
from slm_coach.oracle import check_resolution

def test_build_case_hard_subcause_grounds_and_passes_oracle():
    case = build_case(random.Random(1), "TCU_OFFLINE", sub_cause="tcu_hardware_fault")
    assert case.resolution["diagnosis"]["sub_cause"] == "tcu_hardware_fault"
    # the hard-distinguishing cue is present in the complaint (routing signal)
    assert "signal" in case.complaint.lower()
    res = check_resolution(case.complaint, case.think, case.resolution)
    assert res.no_fabricated_telemetry

def test_build_case_easy_subcause_still_customer_ladder():
    case = build_case(random.Random(2), "TCU_OFFLINE", sub_cause="no_signal_garage")
    assert case.resolution["diagnosis"]["sub_cause"] == "no_signal_garage"
    assert len(case.resolution["customer_self_service"]) >= 3
```

- [ ] **Step 2: Run test to verify it fails**

Run: `uv run pytest tests/test_honda.py::test_build_case_hard_subcause_grounds_and_passes_oracle -v`
Expected: FAIL with `TypeError: build_case() got an unexpected keyword argument 'sub_cause'`.

- [ ] **Step 3: Write minimal implementation**

Add near `_RC_CUES` in `src/slm_coach/datagen/core.py`:

```python
#: Distinguishing complaint cue per HARD sub_cause in the mixed RCs (TCU/PAYMENT/TOKEN), so an easy
#: vs hard case READS differently — the routing KPI needs the difficulty signal in the complaint,
#: not just the label. Each is (cue_sentence, evidence_fragment); evidence must be groundable.
_HARD_SUBCAUSE_CUES: dict[str, tuple[str, str]] = {
    "tcu_hardware_fault": (
        "It still fails even after I drove it out in the open with full signal for days.",
        "fails with confirmed good signal for days",
    ),
    "webhook_dropped": (
        "It has been days since the charge cleared and nothing ever switched on.",
        "days since charge cleared, never activated",
    ),
    "duplicate_charge_no_grant": (
        "I got charged twice and I still don't have the feature.",
        "charged twice, feature not granted",
    ),
    "partial_provision": (
        "One feature from the bundle turned on but the rest never did.",
        "partial bundle: some features on, others off",
    ),
    "scope_mapping_bug": (
        "Support confirmed my plan is correct but the feature still refuses with a permission error.",
        "plan confirmed correct yet feature denied",
    ),
}
```

Replace the cue-selection head of `build_case` (the block that sets `primary`, `rest`, `chosen`) with a version that keeps the RC detect cue AND injects the hard cue, and passes `sub_cause` through:

```python
    all_cues = _RC_CUES[rc]
    hard_cue = _HARD_SUBCAUSE_CUES.get(sub_cause or "")
    # Always keep all_cues[0] (guarantees detect_rcs == {rc}); add the hard cue when present.
    forced = [all_cues[0]] + ([hard_cue] if hard_cue else [])
    rest = list(all_cues[1:])
    rng.shuffle(rest)
    k = n_cues if n_cues is not None else rng.randint(2, 3)
    chosen = [*forced, *rest[: max(0, k - len(forced))]]
    rng.shuffle(chosen)
    cue_sentences = [c for c, _ in chosen]
    evidence = [e for _, e in chosen]
```

Update the signature line to:

```python
def build_case(
    rng: random.Random, rc: str, *, sub_cause: str | None = None,
    n_cues: int | None = None, style: str = "clean",
) -> Case:
```

And the `build_resolution(...)` call inside `build_case` to pass `sub_cause=sub_cause`:

```python
    resolution = build_resolution(
        rc, confidence=confidence, evidence=evidence, differential=differential,
        sub_cause=sub_cause,
    )
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `uv run pytest tests/test_honda.py -k "build_case or generated_cases_pass_oracle" -v`
Expected: PASS (new tests + the existing `test_generated_cases_pass_oracle` still green).

- [ ] **Step 5: Commit**

```bash
git add src/slm_coach/datagen/core.py tests/test_honda.py
git commit -m "feat(eval): inject hard sub_cause cue + sub_cause into build_case"
```

---

### Task 3: Gold carries `sub_cause` + `difficulty`, regenerate (`records.py`, `evalset.py`)

**Files:**
- Modify: `src/slm_coach/datagen/records.py` (`gold_record`)
- Modify: `src/slm_coach/datagen/evalset.py` (`generate_eval`)
- Test: `tests/test_honda.py`
- Regenerate: `data/gold/gold_test.jsonl`

**Interfaces:**
- Consumes: `difficulty_of`, `sub_causes_for` (`ground_truth`), `build_case(sub_cause=...)`.
- Produces: gold records with extra keys `sub_cause: str | None`, `difficulty: str`.

- [ ] **Step 1: Write the failing test**

```python
# tests/test_honda.py
from collections import Counter
from slm_coach.datagen.evalset import generate_eval

def test_generate_eval_tags_difficulty_and_covers_easy_and_hard():
    recs = generate_eval(999)
    assert all("difficulty" in r and "sub_cause" in r for r in recs)
    diffs = Counter(r["difficulty"] for r in recs)
    assert diffs["easy"] > 0 and diffs["hard"] > 0 and diffs["abstain"] > 0
    # mixed RC covers both difficulties across the set
    tcu = {r["difficulty"] for r in recs if r["mode"] == "tcu_offline"}
    assert {"easy", "hard"} <= tcu
```

- [ ] **Step 2: Run test to verify it fails**

Run: `uv run pytest tests/test_honda.py::test_generate_eval_tags_difficulty_and_covers_easy_and_hard -v`
Expected: FAIL with `KeyError: 'difficulty'` (or assertion on missing key).

- [ ] **Step 3: Write minimal implementation**

In `src/slm_coach/datagen/records.py`, extend `gold_record`:

```python
def gold_record(
    rid: str,
    complaint: str,
    reference: str,
    *,
    slice_tag: str,
    leading_root_cause: str,
    sub_cause: str | None = None,
    difficulty: str = "abstain",
) -> dict[str, Any]:
    """Build a gold/eval record (prompt + reference + expected RC + escalation difficulty)."""
    return {
        "id": rid,
        "mode": slice_tag,
        "leading_root_cause": leading_root_cause,
        "sub_cause": sub_cause,
        "difficulty": difficulty,
        "messages": [{"role": "user", "content": complaint}],
        "reference": reference,
        "persona": PERSONA,
    }
```

In `src/slm_coach/datagen/evalset.py`, update imports and `generate_eval`:

```python
from slm_coach.ground_truth import (
    ABSTAIN, RC_TO_SLICE, ROOT_CAUSES, difficulty_of, sub_causes_for,
)
```

```python
def generate_eval(seed: int = 999, *, limit: int | None = None) -> list[dict[str, Any]]:
    rng = random.Random(seed)
    n = limit or 180
    out: list[dict[str, Any]] = []
    plan = [*ROOT_CAUSES, ABSTAIN]
    subcycle: dict[str, int] = {}
    i = 0
    while len(out) < n:
        label = plan[i % len(plan)]
        i += 1
        if label == ABSTAIN:
            case = build_abstention(rng, kind="vague" if i % 2 else "out_of_catalog")
            sub_cause, difficulty = None, "abstain"
        else:
            subs = sub_causes_for(label)                 # rotate → covers easy AND hard per RC
            j = subcycle.get(label, 0)
            sub_cause = subs[j % len(subs)]
            subcycle[label] = j + 1
            case = build_case(rng, label, sub_cause=sub_cause)
            difficulty = difficulty_of(label, sub_cause)
        ref = assistant_content(case.think, case.resolution)
        out.append(
            gold_record(
                f"eval-{len(out):05d}", case.complaint, ref,
                slice_tag=RC_TO_SLICE[label], leading_root_cause=label,
                sub_cause=sub_cause, difficulty=difficulty,
            )
        )
    return out
```

- [ ] **Step 4: Run test + regenerate gold**

Run: `uv run pytest tests/test_honda.py -k generate_eval -v`
Expected: PASS.
Run: `uv run python scripts/gen_eval.py --seed 999`
Expected: writes 180 eval + 20 eval_hard; label distribution printed.

- [ ] **Step 5: Commit**

```bash
git add src/slm_coach/datagen/records.py src/slm_coach/datagen/evalset.py tests/test_honda.py data/gold/gold_test.jsonl
git commit -m "feat(eval): gold carries sub_cause+difficulty; regenerate gold_test"
```

---

### Task 4: `eval_hard` difficulty tags (`evalset.py`)

**Files:**
- Modify: `src/slm_coach/datagen/evalset.py` (`generate_eval_hard`)
- Test: `tests/test_honda.py`
- Regenerate: `data/gold/eval_hard.jsonl`

**Interfaces:**
- Produces: `eval_hard` records with `difficulty` (by RC; no `sub_cause`).

- [ ] **Step 1: Write the failing test**

```python
# tests/test_honda.py
from slm_coach.datagen.evalset import generate_eval_hard

def test_eval_hard_has_difficulty():
    recs = generate_eval_hard()
    assert all("difficulty" in r for r in recs)
    by_rc = {r["leading_root_cause"]: r["difficulty"] for r in recs}
    assert by_rc["ELIGIBILITY_RULE_CONFLICT"] == "hard"
    assert by_rc["TCU_OFFLINE"] == "easy"
    assert by_rc["INSUFFICIENT_EVIDENCE"] == "abstain"
```

- [ ] **Step 2: Run test to verify it fails**

Run: `uv run pytest tests/test_honda.py::test_eval_hard_has_difficulty -v`
Expected: FAIL with `KeyError: 'difficulty'`.

- [ ] **Step 3: Write minimal implementation**

In `src/slm_coach/datagen/evalset.py`, add the map + pass difficulty:

```python
#: eval_hard difficulty by RC (hand-set; the 20 messy complaints map cleanly by class).
_EVAL_HARD_DIFFICULTY: dict[str, str] = {
    "TCU_OFFLINE": "easy",
    "ENTITLEMENT_CACHE_STALE": "easy",
    "ELIGIBILITY_RULE_CONFLICT": "hard",
    "INSUFFICIENT_EVIDENCE": "abstain",
}


def generate_eval_hard() -> list[dict[str, Any]]:
    """Materialize the 20 hand-written hard cases as gold records (reference left empty)."""
    out: list[dict[str, Any]] = []
    for complaint, label in EVAL_HARD:
        slice_tag = RC_TO_SLICE.get(label, "abstention")
        out.append(
            gold_record(
                f"hard-{len(out):05d}", complaint, "",
                slice_tag=slice_tag, leading_root_cause=label,
                sub_cause=None, difficulty=_EVAL_HARD_DIFFICULTY[label],
            )
        )
    return out
```

- [ ] **Step 4: Run test + regenerate**

Run: `uv run pytest tests/test_honda.py::test_eval_hard_has_difficulty -v`
Expected: PASS.
Run: `uv run python scripts/gen_eval.py --seed 999`
Expected: eval_hard rewritten with difficulty.

- [ ] **Step 5: Commit**

```bash
git add src/slm_coach/datagen/evalset.py tests/test_honda.py data/gold/eval_hard.jsonl
git commit -m "feat(eval): tag eval_hard cases with difficulty"
```

---

### Task 5: `overpromise_free` oracle check (`oracle.py`)

**Files:**
- Modify: `src/slm_coach/oracle.py` (add `overpromise_free`)
- Test: `tests/test_honda.py`

**Interfaces:**
- Produces: `overpromise_free(resolution: dict[str, Any]) -> bool` — False when `compensation.proactive` is True but the gold runbook policy is not proactive (over-promising goodwill).

- [ ] **Step 1: Write the failing test**

```python
# tests/test_honda.py
from slm_coach.oracle import overpromise_free
from slm_coach.datagen.core import build_case
import random

def test_overpromise_free_flags_unwarranted_proactive_comp():
    case = build_case(random.Random(3), "TCU_OFFLINE", sub_cause="no_signal_garage")
    good = case.resolution
    assert overpromise_free(good) is True          # gold package matches policy
    bad = {**good, "compensation": {**good["compensation"], "proactive": True}}
    assert overpromise_free(bad) is False          # promises proactive comp when policy says no
```

- [ ] **Step 2: Run test to verify it fails**

Run: `uv run pytest tests/test_honda.py::test_overpromise_free_flags_unwarranted_proactive_comp -v`
Expected: FAIL with `ImportError: cannot import name 'overpromise_free'`.

- [ ] **Step 3: Write minimal implementation**

Add to `src/slm_coach/oracle.py` (uses `runbook_for` already imported from ground_truth in that module; if not, import it):

```python
def overpromise_free(resolution: dict[str, Any]) -> bool:
    """True unless the package over-promises vs the gold runbook compensation policy.

    Flags the DPO ``overpromise`` failure: offering proactive compensation when the runbook policy
    is not proactive. RC is read from the package; unknown RC / abstain → treated as free.
    """
    rc = str((resolution.get("diagnosis") or {}).get("leading_root_cause", "")).strip()
    if rc not in ROOT_CAUSES:
        return True
    policy_proactive = bool(runbook_for(rc)["compensation_policy"]["when_proactive"])
    claimed_proactive = bool((resolution.get("compensation") or {}).get("proactive", False))
    return policy_proactive or not claimed_proactive
```

- [ ] **Step 4: Run test to verify it passes**

Run: `uv run pytest tests/test_honda.py::test_overpromise_free_flags_unwarranted_proactive_comp -v`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add src/slm_coach/oracle.py tests/test_honda.py
git commit -m "feat(eval): add overpromise_free oracle check (DPO overpromise flag)"
```

---

### Task 6: Two-turn driving + customer/routing scoring (`eval/honda.py`)

**Files:**
- Modify: `src/slm_coach/eval/honda.py` (`SampleEval`, `load_honda_gold`, `score_sample`, new `score_turn1_customer` + `routing_ok`, `run_honda_eval`, `_mock_customer_view`)
- Test: `tests/test_honda.py`

**Interfaces:**
- Consumes: `parse_output`, `self_service_ok`, `find_fabricated_telemetry`, `overpromise_free` (Task 5), `difficulty_of` context via gold `difficulty`.
- Produces: `ESCALATION_USER: str`; `score_turn1_customer(case, answer) -> dict[str, bool]` with keys `turn1_customer_ok`, `th1_self_contained`; `routing_ok(turn1_answer: str, difficulty: str) -> bool`; `SampleEval` gains `difficulty: str = ""`, `case_type: str = ""`, `routing_ok: bool = False`, `turn1_customer_ok: bool = False`, `th1_self_contained: bool = False`, `overpromise_free: bool = True`.

- [ ] **Step 1: Write the failing test**

```python
# tests/test_honda.py
from slm_coach.eval.honda import (
    ESCALATION_USER, routing_ok, score_turn1_customer, run_honda_eval,
)

def test_routing_ok_by_difficulty():
    cust = '{"why_plain":"x","customer_self_service":[{"tier":1}],"customer_email":"hi"}'
    intern = '<think>x</think>{"diagnosis":{"leading_root_cause":"TCU_OFFLINE"}}'
    assert routing_ok(cust, "easy") is True
    assert routing_ok(intern, "easy") is False        # easy should show customer view first
    assert routing_ok(intern, "hard") is True
    assert routing_ok(cust, "hard") is False

def test_escalation_user_is_verbatim_training_phrase():
    assert ESCALATION_USER == "I tried those steps and it still isn't working."
```

- [ ] **Step 2: Run test to verify it fails**

Run: `uv run pytest tests/test_honda.py -k "routing_ok or escalation_user" -v`
Expected: FAIL with `ImportError: cannot import name 'ESCALATION_USER'`.

- [ ] **Step 3: Write minimal implementation**

In `src/slm_coach/eval/honda.py`:

Add constant + import near the top (extend the existing `from slm_coach.oracle import (...)`):

```python
from slm_coach.oracle import (
    check_resolution, find_fabricated_telemetry, is_grounded, overpromise_free as _overpromise_free,
    parse_output, runbook_complete, runbook_fidelity_ok, self_service_ok,
)

ESCALATION_USER = "I tried those steps and it still isn't working."
_INTERNAL_LEAK_KEYS = ("diagnosis", "runbook_id", "fix_steps", "why_technical")
```

Add fields to `SampleEval` (after the existing ones, all defaulted so existing construction stays valid):

```python
    difficulty: str = ""
    case_type: str = ""
    routing_ok: bool = False
    turn1_customer_ok: bool = False
    th1_self_contained: bool = False
    overpromise_free: bool = True
```

Add two helpers:

```python
def routing_ok(turn1_answer: str, difficulty: str) -> bool:
    """Whether turn 1 has the expected shape for the case's difficulty."""
    _, res = parse_output(turn1_answer)
    res = res or {}
    has_diag = bool((res.get("diagnosis") or {}).get("leading_root_cause"))
    has_ladder = bool(res.get("customer_self_service"))
    if difficulty == "easy":
        return has_ladder and not has_diag
    if difficulty == "abstain":
        return str((res.get("diagnosis") or {}).get("leading_root_cause", "")) == ABSTAIN
    return has_diag  # hard → internal package up front


def score_turn1_customer(case: dict[str, Any], answer: str) -> dict[str, bool]:
    """Grade an easy-case turn 1 as a self-contained customer view (structural + honesty)."""
    think, res = parse_output(answer)
    res = res or {}
    email = str((res.get("artifacts") or {}).get("customer_email", "")).strip()
    customer_ok = (
        self_service_ok(res)
        and bool(str(res.get("why_plain", "")).strip())
        and bool(email)
        and not find_fabricated_telemetry(think)
    )
    self_contained = not any(k in res for k in _INTERNAL_LEAK_KEYS)
    return {"turn1_customer_ok": customer_ok, "th1_self_contained": self_contained}
```

In `load_honda_gold`, add `difficulty` + `sub_cause` to each emitted dict:

```python
        out.append(
            {
                "id": obj.get("id", f"case-{len(out)}"),
                "slice": obj.get("mode", "unknown"),
                "complaint": complaint,
                "gold_rc": obj.get("leading_root_cause", ABSTAIN),
                "reference": obj.get("reference", ""),
                "difficulty": obj.get("difficulty", "hard"),   # missing → single-turn internal
                "sub_cause": obj.get("sub_cause"),
            }
        )
```

In `score_sample`, set `overpromise_free` on both return paths — PARSE_FAIL path: `overpromise_free=True`; main path: add `overpromise_free=_overpromise_free(resolution)` to the `SampleEval(...)` constructor.

Add `_mock_customer_view` and rewrite the generation+scoring core of `run_honda_eval`:

```python
def _mock_customer_view(reference: str) -> str:
    """Turn-1 customer-only view built from a monolithic gold reference (offline mock)."""
    _, res = parse_output(reference)
    res = res or {}
    view = {
        "why_plain": res.get("why_plain", ""),
        "customer_self_service": res.get("customer_self_service", []),
        "artifacts": {"customer_email": (res.get("artifacts") or {}).get("customer_email", "")},
    }
    return json.dumps(view, ensure_ascii=False)
```

Replace the block in `run_honda_eval` from `system_prompt = ...` through `samples = [...]` with:

```python
    system_prompt = config.system_prompt or SYSTEM_PROMPT

    def _t1(c: dict[str, Any]) -> list[dict[str, str]]:
        return [{"role": "system", "content": system_prompt},
                {"role": "user", "content": c["complaint"]}]

    def _t2(c: dict[str, Any], turn1: str) -> list[dict[str, str]]:
        return [{"role": "system", "content": system_prompt},
                {"role": "user", "content": c["complaint"]},
                {"role": "assistant", "content": turn1},
                {"role": "user", "content": ESCALATION_USER}]

    turn1_prompts = [_t1(c) for c in cases]
    easy_idx = [i for i, c in enumerate(cases) if c["difficulty"] == "easy"]

    latency_stats: dict[str, float] | None = None
    if mock:
        turn1 = [
            _mock_customer_view(c["reference"]) if c["difficulty"] == "easy" else _mock_answer(c)
            for c in cases
        ]
        turn2 = {i: _mock_answer(cases[i]) for i in easy_idx}
    else:
        from slm_coach.config import GenerationConfig
        from slm_coach.eval.inference import batch_generate, load_for_inference

        gen_cfg: GenerationConfig = config.generation
        if base:
            from slm_coach.model_registry import apply_sampling
            apply_sampling(gen_cfg, base)
        model, tokenizer = load_for_inference(model_path)
        turn1 = batch_generate(model, tokenizer, turn1_prompts, gen_cfg)
        t2_prompts = [_t2(cases[i], turn1[i]) for i in easy_idx]
        t2_answers = batch_generate(model, tokenizer, t2_prompts, gen_cfg) if t2_prompts else []
        turn2 = dict(zip(easy_idx, t2_answers, strict=False))
        if config.latency.measure:
            latency_stats = _measure_latency(model, tokenizer, turn1_prompts, config)

    samples = []
    for i, c in enumerate(cases):
        internal_answer = turn2[i] if c["difficulty"] == "easy" else turn1[i]
        s = score_sample(c, internal_answer)
        s.difficulty = c["difficulty"]
        s.routing_ok = routing_ok(turn1[i], c["difficulty"])
        if c["difficulty"] == "easy":
            cust = score_turn1_customer(c, turn1[i])
            s.turn1_customer_ok = cust["turn1_customer_ok"]
            s.th1_self_contained = cust["th1_self_contained"]
            s.case_type = "TH3"
        else:
            s.case_type = "TH2" if c["difficulty"] == "hard" else "abstain"
        samples.append(s)
    answers = [turn1[i] if c["difficulty"] != "easy" else turn2[i] for i, c in enumerate(cases)]
```

(The trailing `answers` list preserves the existing `report`/`aggregate`/`_log_eval_to_langfuse` calls that follow — they consume `samples` and `answers`.)

- [ ] **Step 4: Run tests to verify they pass**

Run: `uv run pytest tests/test_honda.py -k "routing_ok or escalation_user or replay or fabrication" -v`
Expected: PASS (new + existing `test_eval_perfect_replay_scores_high`, `test_eval_detects_fabrication_and_wrong_rc`).

- [ ] **Step 5: Commit**

```bash
git add src/slm_coach/eval/honda.py tests/test_honda.py
git commit -m "feat(eval): drive 2 turns by difficulty + customer/routing scoring"
```

---

### Task 7: Routing / TH1 / case_type aggregation + report (`eval/honda.py`)

**Files:**
- Modify: `src/slm_coach/eval/honda.py` (`HondaReport`, `aggregate`, `write_honda_report`)
- Test: `tests/test_honda.py`

**Interfaces:**
- Consumes: `SampleEval` fields from Task 6.
- Produces: `HondaReport` gains `routing_accuracy: float`, `th1_self_contained_rate: float`, `overpromise_free_rate: float`, `per_case_type: dict[str, float]`.

- [ ] **Step 1: Write the failing test**

```python
# tests/test_honda.py
from slm_coach.eval.honda import aggregate, score_sample, score_turn1_customer, routing_ok

def test_aggregate_reports_routing_and_case_type():
    cases = generate_eval(999)[:12]
    samples = []
    for c in cases:
        s = score_sample(c, c["reference"])
        s.difficulty = c["difficulty"]
        s.routing_ok = routing_ok(c["reference"], c["difficulty"])
        s.case_type = {"easy": "TH3", "hard": "TH2"}.get(c["difficulty"], "abstain")
        samples.append(s)
    rep = aggregate(samples)
    assert 0.0 <= rep.routing_accuracy <= 1.0
    assert set(rep.per_case_type).issubset({"TH2", "TH3", "abstain"})
```

- [ ] **Step 2: Run test to verify it fails**

Run: `uv run pytest tests/test_honda.py::test_aggregate_reports_routing_and_case_type -v`
Expected: FAIL with `AttributeError: 'HondaReport' object has no attribute 'routing_accuracy'`.

- [ ] **Step 3: Write minimal implementation**

Add fields to `HondaReport`:

```python
    routing_accuracy: float = 0.0
    th1_self_contained_rate: float = 0.0
    overpromise_free_rate: float = 1.0
    per_case_type: dict[str, float] = field(default_factory=dict)
```

In `aggregate`, before the `return HondaReport(...)`, compute:

```python
    easy = [s for s in samples if s.difficulty == "easy"]
    by_case_type: dict[str, list[SampleEval]] = {}
    for s in samples:
        by_case_type.setdefault(s.case_type or "unknown", []).append(s)
    per_case_type = {
        ct: _mean([1.0 if s.correct else 0.0 for s in items])
        for ct, items in sorted(by_case_type.items())
    }
```

and pass to the constructor:

```python
        routing_accuracy=_mean([1.0 if s.routing_ok else 0.0 for s in samples]),
        th1_self_contained_rate=_mean([1.0 if s.th1_self_contained else 0.0 for s in easy]),
        overpromise_free_rate=_mean([1.0 if s.overpromise_free else 0.0 for s in samples]),
        per_case_type=per_case_type,
```

In `write_honda_report`, add rows to `kpi_rows`:

```python
        ("Routing accuracy", report.routing_accuracy, "routing_accuracy"),
        ("TH1 self-contained rate", report.th1_self_contained_rate, "th1_self_contained_rate"),
        ("Overpromise-free rate", report.overpromise_free_rate, "overpromise_free_rate"),
```

and add targets to `_TARGETS`:

```python
    "routing_accuracy": (">=", 0.95),
    "th1_self_contained_rate": (">=", 0.95),
```

After the per-slice section in `write_honda_report`, append a per-case_type table:

```python
    lines += ["", "## Per-case-type accuracy (TH1=th1_self_contained_rate; TH3=easy, TH2=hard)", "",
              "| Case type | Accuracy |", "| --- | ---: |"]
    for ct, acc in report.per_case_type.items():
        lines.append(f"| {ct} | {acc:.3f} |")
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `uv run pytest tests/test_honda.py -k "aggregate_reports or replay" -v`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add src/slm_coach/eval/honda.py tests/test_honda.py
git commit -m "feat(eval): aggregate routing/TH1/case_type + report tables"
```

---

### Task 8: Slice × failure-mode table for DPO targeting (`eval/honda.py`)

**Files:**
- Modify: `src/slm_coach/eval/honda.py` (add `failure_mode_table`, call in `write_honda_report`)
- Test: `tests/test_honda.py`

**Interfaces:**
- Consumes: `SampleEval` per-sample flags.
- Produces: `failure_mode_table(samples: Sequence[SampleEval]) -> dict[str, dict[str, float]]` — `{slice: {bad_type: fail_rate}}` over 6 DPO bad_types.

- [ ] **Step 1: Write the failing test**

```python
# tests/test_honda.py
from slm_coach.eval.honda import failure_mode_table, score_sample

def test_failure_mode_table_maps_flags_to_bad_types():
    cases = generate_eval(999)[:6]
    samples = [score_sample(c, c["reference"]) for c in cases]
    for s in samples:
        s.difficulty = "hard"; s.case_type = "TH2"
    table = failure_mode_table(samples)
    # every slice row exposes all six DPO bad_types
    any_row = next(iter(table.values()))
    assert set(any_row) == {
        "fabricated_telemetry", "overconfident", "missing_fields",
        "cue_dropped", "forced_guess", "overpromise",
    }
    # a perfect replay has ~zero fabrication failures
    assert all(row["fabricated_telemetry"] == 0.0 for row in table.values())
```

- [ ] **Step 2: Run test to verify it fails**

Run: `uv run pytest tests/test_honda.py::test_failure_mode_table_maps_flags_to_bad_types -v`
Expected: FAIL with `ImportError: cannot import name 'failure_mode_table'`.

- [ ] **Step 3: Write minimal implementation**

Add to `src/slm_coach/eval/honda.py`:

```python
_CUE_MIN = 0.95  # cue-grounding threshold below which a case counts as cue_dropped

def failure_mode_table(samples: Sequence[SampleEval]) -> dict[str, dict[str, float]]:
    """Per-slice fail rate for each DPO ``bad_type`` — reads the per-sample flags (no generation).

    Maps eval flags → the 6 DPO bad_types so a high cell says "gen more DPO(bad_type, mode)".
    """
    by_slice: dict[str, list[SampleEval]] = {}
    for s in samples:
        by_slice.setdefault(s.slice, []).append(s)

    def _fails(items: list[SampleEval], pred: Any) -> float:
        return _mean([1.0 if pred(s) else 0.0 for s in items])

    table: dict[str, dict[str, float]] = {}
    for slc, items in sorted(by_slice.items()):
        table[slc] = {
            "fabricated_telemetry": _fails(items, lambda s: not s.no_fabricated_telemetry),
            "overconfident": _fails(
                items, lambda s: s.confidence is not None and s.confidence > 0.85 and not s.correct
            ),
            "missing_fields": _fails(items, lambda s: not (s.runbook_complete and s.artifacts_valid)),
            "cue_dropped": _fails(items, lambda s: s.cue_grounded_frac < _CUE_MIN),
            "forced_guess": _fails(
                items, lambda s: s.gold_rc == ABSTAIN and s.pred_rc != ABSTAIN
            ),
            "overpromise": _fails(items, lambda s: not s.overpromise_free),
        }
    return table
```

Call it in `write_honda_report` (after the per-case-type table), passing `samples` — extend the signature to accept them:

```python
def write_honda_report(
    out_dir: str | Path, report: HondaReport, *, extras: dict[str, Any] | None = None,
    samples: Sequence[SampleEval] | None = None,
) -> tuple[Path, Path]:
```

and before writing `md_path`:

```python
    if samples:
        table = failure_mode_table(samples)
        bad_types = ["fabricated_telemetry", "overconfident", "missing_fields",
                     "cue_dropped", "forced_guess", "overpromise"]
        lines += ["", "## DPO targeting — slice × failure-mode (fail rate)", "",
                  "| slice | " + " | ".join(bt[:10] for bt in bad_types) + " |",
                  "| --- " + "| ---: " * len(bad_types) + "|"]
        for slc, row in table.items():
            lines.append(f"| {slc} | " + " | ".join(f"{row[bt]:.2f}" for bt in bad_types) + " |")
```

Update the call site in `run_honda_eval`: `write_honda_report(report_dir, report, extras=extras, samples=samples)`.

- [ ] **Step 4: Run tests to verify they pass**

Run: `uv run pytest tests/test_honda.py -k failure_mode -v`
Expected: PASS.

- [ ] **Step 5: Full suite + mock eval smoke**

Run: `uv run pytest`
Expected: all green.
Run: `uv run python scripts/evaluate.py --mock` (or the honda-eval entry with `--mock`) and open `outputs/eval/<run>/report.md`.
Expected: report shows KPI table incl. routing/TH1/overpromise, per-case-type table, and the DPO slice×failure-mode table.

- [ ] **Step 6: Commit**

```bash
git add src/slm_coach/eval/honda.py tests/test_honda.py
git commit -m "feat(eval): slice x failure-mode DPO targeting table in report"
```

---

## Self-Review notes

- **Spec coverage:** §4.1-4.4 gold schema+gen (T1-T3), §4.5 eval_hard (T4), §5.1 turn-driving (T6), §5.2 field-routing (T6 `score_turn1_customer`/`score_sample`), §5.3 routing+th1 (T6/T7), §5.4 SampleEval/HondaReport (T6/T7), §5.5 case_type report (T7), §5.6 DPO table (T8), §6 overpromise KPI (T5+T7). All mapped.
- **`_ARTIFACT_KEYS` note (spec §5.2):** dropping `customer_email` from the internal artifact set is optional; current `artifacts_valid` still checks it. If internal turn-2 packages legitimately omit `customer_email`, adjust `_ARTIFACT_KEYS` to `(rca_md, work_order_md, diagram_mermaid)` in Task 6 Step 3 — verify against regenerated gold before deciding.
- **Type consistency:** `difficulty_of`, `build_case(sub_cause=...)`, `gold_record(sub_cause,difficulty)`, `SampleEval`/`HondaReport` new fields, `ESCALATION_USER`, `routing_ok`, `score_turn1_customer`, `failure_mode_table` — names/signatures consistent across tasks.
- **`_verdict` blank-op targets:** `overpromise_free_rate` intentionally untargeted (report-only) → `_verdict` returns "" for it. OK.
