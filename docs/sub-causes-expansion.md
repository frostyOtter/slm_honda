# Sub-cause expansion — 10 sub-causes per root cause

> Mở rộng `SUB_CAUSES` trong [`src/slm_coach/ground_truth.py`](../src/slm_coach/ground_truth.py)
> để **mỗi root cause có đúng 10 sub-cause**, giữ nguyên các sub-cause hiện có và thêm mới từ đó.
>
> **Fidelity rule (không đổi):** `owner_team`, `support_contact`, `escalation`, `runbook_id`
> khoá theo **class** (lấy từ `RUNBOOKS`). Chỉ các field sau thay đổi theo sub-cause:
> `why_technical`, `fix_steps`, `severity`, `eta_ttr`, `escalate_note`.
>
> Nội dung train/runbook viết **tiếng Anh** (spec §0); giải thích/chú thích tiếng Việt.
> Mọi sub-cause vẫn phải qua oracle: không bịa telemetry, cue-grounding, RC↔cue match.

## Tổng quan số lượng

| Root cause | Runbook | Hiện có | Thêm mới | Tổng |
|---|---|---:|---:|---:|
| `TCU_OFFLINE` | RB-TCU-04 | 7 | 3 | 10 |
| `ENTITLEMENT_CACHE_STALE` | RB-CACHE-02 | 5 | 5 | 10 |
| `ELIGIBILITY_RULE_CONFLICT` | RB-ELIG-05 | 6 | 4 | 10 |
| `PAYMENT_WEBHOOK_LOST` | RB-PAY-01 | 5 | 5 | 10 |
| `TOKEN_SCOPE` | RB-IAM-03 | 4 | 6 | 10 |

Ký hiệu: 🟢 = đã có trong code · 🆕 = thêm mới.

---

## 1. TCU_OFFLINE (RB-TCU-04 · HG Connected Vehicle Team)

| # | key | why_technical | severity |
|---|---|---|---|
| 1 🟢 | `no_signal_garage` | TCU ở khu underground/garage không có sóng cellular → push không tới. | S4 |
| 2 🟢 | `weak_signal_remote` | TCU ở vùng phủ sóng yếu (rural) → push chập chờn, đôi khi fail. | S4 |
| 3 🟢 | `tcu_asleep` | TCU vào low-power sleep sau thời gian idle dài → không nghe push. | S4 |
| 4 🟢 | `tcu_firmware_hang` | TCU online nhưng telematics stack bị treo → không xử lý push dù sóng tốt. | S3 |
| 5 🟢 | `tcu_hardware_fault` | TCU nghi lỗi phần cứng: không kết nối dù đã có sóng tốt kéo dài. | S3 |
| 6 🟢 | `low_12v_battery` | Ắc-quy 12V yếu (idle lâu) làm TCU đói điện, không giữ được kết nối. | S4 |
| 7 🟢 | `carrier_outage` | Sự cố cellular vùng làm push không tới được TCU. | S3 |
| 8 🆕 | `esim_provisioning_lapsed` | The vehicle's embedded SIM data plan lapsed/deprovisioned, so the TCU cannot attach to the network to receive the push. | S3 |
| 9 🆕 | `antenna_obstruction` | An aftermarket accessory or metal/foil-lined enclosure is blocking the TCU antenna, so signal is attenuated and the push does not deliver. | S4 |
| 10 🆕 | `roaming_not_enabled` | The customer drove across a border and the TCU's cellular roaming is not enabled for that region, so it is offline to the network. | S4 |

### Sub-cause mới (chi tiết, sẵn sàng đưa vào code)

```python
"esim_provisioning_lapsed": {
    "why_technical": "the vehicle's embedded SIM data plan lapsed or was deprovisioned, so the TCU cannot attach to the network to receive the push.",
    "fix_steps": ["Confirm the entitlement is active", "Check the TCU's embedded-SIM provisioning status", "Reprovision / reactivate the data plan", "Re-push the entitlement", "Verify acknowledgement"],
    "severity": "S3",
    "eta_ttr": "About 1 hour once the SIM is reprovisioned",
    "escalate_note": "if the car still cannot connect after moving to open sky, contact support — the vehicle's data line may need reprovisioning on our side.",
},
"antenna_obstruction": {
    "why_technical": "an aftermarket accessory or a metal/foil-lined enclosure is blocking the TCU antenna, so signal is attenuated and the push does not deliver.",
    "fix_steps": ["Confirm the entitlement is active", "Ask the customer to remove obstructions / park away from metal enclosures", "Re-push the entitlement", "Verify acknowledgement"],
    "severity": "S4",
    "eta_ttr": "Under 15 minutes once the obstruction is cleared",
    "escalate_note": "if signal stays poor after clearing obstructions, contact support to check the vehicle antenna.",
},
"roaming_not_enabled": {
    "why_technical": "the customer drove across a border and the TCU's cellular roaming is not enabled for that region, so it is offline to the network.",
    "fix_steps": ["Confirm the entitlement is active", "Confirm the vehicle is in a roaming region", "Enable roaming for the TCU line", "Re-push the entitlement", "Verify acknowledgement"],
    "severity": "S4",
    "eta_ttr": "Under 1 hour once roaming is enabled",
    "escalate_note": "if you have traveled to another region and the car is offline, contact support to enable roaming for the vehicle.",
},
```

---

## 2. ENTITLEMENT_CACHE_STALE (RB-CACHE-02 · Entitlement Platform Team)

| # | key | why_technical | severity |
|---|---|---|---|
| 1 🟢 | `app_client_cache` | App điện thoại giữ local cache cũ → render feature là off. | S3 |
| 2 🟢 | `ccs_server_cache_ttl` | CCS server cache TTL chưa hết hạn → phục vụ view cũ dù client đã mới. | S3 |
| 3 🟢 | `cdn_edge_cache` | Node edge/CDN phục vụ response cache cũ trong vùng của customer. | S3 |
| 4 🟢 | `multi_device_sync_lag` | Một thiết bị giữ view cũ trong khi các thiết bị khác đúng — per-device lag. | S4 |
| 5 🟢 | `invalidation_missed` | Đổi plan không trigger cache invalidation → view cũ tồn tại. | S3 |
| 6 🆕 | `app_version_outdated` | An outdated app build caches an old feature-flag/entitlement schema, so it renders the feature as off even after a server sync. | S3 |
| 7 🆕 | `feature_flag_cache_stale` | The feature-flag service (not the entitlement) is serving a cached "off" value, so the client hides an active feature. | S3 |
| 8 🆕 | `read_replica_lag` | The entitlement read-replica in the customer's region is lagging the primary, so the app reads a not-yet-active row. | S3 |
| 9 🆕 | `os_background_refresh_off` | The OS has background app refresh disabled, so the client never re-fetches and keeps a stale cached view. | S4 |
| 10 🆕 | `sticky_session_pinned` | The client session is pinned to a stale cache node behind the load balancer, so refreshes keep hitting the old view. | S3 |

### Sub-cause mới (chi tiết)

```python
"app_version_outdated": {
    "why_technical": "an outdated app build caches an old feature-flag/entitlement schema, so it renders the feature as off even after a server sync.",
    "fix_steps": ["Confirm the entitlement is active for the VIN", "Ask the customer to update the app to the latest version", "Refresh / re-login", "Verify the app shows the feature"],
    "severity": "S3",
    "eta_ttr": "Minutes; immediate after updating the app",
    "escalate_note": "if updating the app and re-login still do not help, contact support to refresh it server-side.",
},
"feature_flag_cache_stale": {
    "why_technical": "the feature-flag service (not the entitlement) is serving a cached off value, so the client hides an active feature.",
    "fix_steps": ["Confirm the entitlement is active", "Invalidate the feature-flag cache for the account", "Re-sync to the client", "Verify"],
    "severity": "S3",
    "eta_ttr": "Under 30 minutes after a flag-cache refresh",
    "escalate_note": "if a reinstall does not help, contact support — a feature-flag cache refresh may be needed on our side.",
},
"read_replica_lag": {
    "why_technical": "the entitlement read-replica in the customer's region is lagging the primary, so the app reads a not-yet-active row.",
    "fix_steps": ["Confirm the entitlement is active on the primary", "Wait for replica catch-up or force a read from primary", "Re-sync to the client", "Verify"],
    "severity": "S3",
    "eta_ttr": "Usually minutes as the replica catches up",
    "escalate_note": "if it persists beyond a short wait, contact support to force a fresh read.",
},
"os_background_refresh_off": {
    "why_technical": "the OS has background app refresh disabled, so the client never re-fetches and keeps a stale cached view.",
    "fix_steps": ["Confirm the entitlement is active", "Ask the customer to foreground the app and pull-to-refresh (or enable background refresh)", "Verify the app updates"],
    "severity": "S4",
    "eta_ttr": "Minutes after a manual refresh",
    "escalate_note": "if a manual refresh still does not update the app, contact support.",
},
"sticky_session_pinned": {
    "why_technical": "the client session is pinned to a stale cache node behind the load balancer, so refreshes keep hitting the old view.",
    "fix_steps": ["Confirm the entitlement is active", "Reset the customer's session / rebalance off the stale node", "Force cache invalidation on that node", "Verify"],
    "severity": "S3",
    "eta_ttr": "Under 30 minutes after the session is reset",
    "escalate_note": "if refreshing and re-login do not help, contact support to reset your session server-side.",
},
```

---

## 3. ELIGIBILITY_RULE_CONFLICT (RB-ELIG-05 · Entitlement Platform Team)

| # | key | why_technical | severity |
|---|---|---|---|
| 1 🟢 | `region_not_in_matrix` | Region thiếu trong eligibility matrix → combo bị reject, không tạo entitlement. | S3 |
| 2 🟢 | `trim_not_in_matrix` | Trim xe thiếu trong matrix → combo bị reject. | S3 |
| 3 🟢 | `plan_tier_not_enabled` | Plan tier chưa enable cho combo trong matrix → activation bị chặn. | S3 |
| 4 🟢 | `matrix_stale_new_model_year` | Model year mới chưa vào matrix → khách hợp lệ bị reject nhầm. | S2 |
| 5 🟢 | `rule_misconfig_bug` | Logic rule eligibility cấu hình sai, reject nhầm combo hợp lệ; cần code fix. | S2 |
| 6 🟢 | `promo_bundle_edge` | Purchase promo/bundle rơi vào edge case eligibility → không tạo entitlement. | S3 |
| 7 🆕 | `vin_region_mismatch` | The VIN is registered to a different region than the account, so the matrix is keyed on the wrong region and rejects the valid combo. | S3 |
| 8 🆕 | `plan_change_conflict` | An upgrade/downgrade left the account on a plan combo the current rule rejects, so activation of the new plan was blocked. | S3 |
| 9 🆕 | `dealer_option_trim_mismatch` | A dealer-installed option changed the vehicle's effective trim, which is not reflected in the matrix, so the combo is rejected. | S3 |
| 10 🆕 | `fleet_account_ruleset` | The customer is on a fleet/business account whose eligibility ruleset differs and wrongly blocks a consumer feature. | S2 |

### Sub-cause mới (chi tiết) — lưu ý `escalate_note` giữ nguyên tinh thần "do not repay"

```python
"vin_region_mismatch": {
    "why_technical": "the VIN is registered to a different region than the account, so the matrix is keyed on the wrong region and rejects the valid combo.",
    "fix_steps": ["Fetch the eligibility decision for the VIN", "Confirm the VIN region is mis-keyed vs the account", "Correct the VIN/region mapping", "Replay entitlement creation", "Verify"],
    "severity": "S3",
    "eta_ttr": "2-3 hours for a mapping correction plus replay",
    "escalate_note": "do not repay — your vehicle's region is mis-mapped on our side; we will correct it and apply a credit.",
},
"plan_change_conflict": {
    "why_technical": "an upgrade or downgrade left the account on a plan combo the current rule rejects, so activation of the new plan was blocked.",
    "fix_steps": ["Fetch the eligibility decision", "Confirm the post-change combo should be eligible", "Enable the combo / clear the conflicting rule", "Replay entitlement creation", "Verify"],
    "severity": "S3",
    "eta_ttr": "2-3 hours for a config change plus replay",
    "escalate_note": "do not repay — your plan change was blocked by a rule on our side; we will fix it and apply a credit.",
},
"dealer_option_trim_mismatch": {
    "why_technical": "a dealer-installed option changed the vehicle's effective trim, which is not reflected in the matrix, so the combo is rejected.",
    "fix_steps": ["Fetch the eligibility decision", "Confirm the effective trim after the dealer option", "Update the trim mapping in the matrix", "Replay entitlement creation", "Verify"],
    "severity": "S3",
    "eta_ttr": "2-3 hours for a matrix change plus replay",
    "escalate_note": "do not repay — your trim needs updating on our side; we will fix it and apply a credit.",
},
"fleet_account_ruleset": {
    "why_technical": "the customer is on a fleet/business account whose eligibility ruleset differs and wrongly blocks a consumer feature.",
    "fix_steps": ["Fetch the eligibility decision", "Confirm the fleet ruleset wrongly excludes the feature", "Adjust the fleet-account rule for the combo", "Replay entitlement creation", "Verify and audit same-fleet accounts"],
    "severity": "S2",
    "eta_ttr": "Up to one business day; may affect multiple fleet accounts",
    "escalate_note": "do not repay — a business-account rule is blocking this; we will fix it and apply a credit.",
},
```

---

## 4. PAYMENT_WEBHOOK_LOST (RB-PAY-01 · DSD Payments Team)

| # | key | why_technical | severity |
|---|---|---|---|
| 1 🟢 | `webhook_delayed` | Event payment→entitlement bị delay trong retry cho purchase rất mới; thường tự settle. | S4 |
| 2 🟢 | `webhook_dropped` | Event bị drop (không chỉ delay) → entitlement không bao giờ được tạo. | S3 |
| 3 🟢 | `payment_pending_review` | Payment pending/under review → chưa settle, activation chưa bắt đầu. | S3 |
| 4 🟢 | `duplicate_charge_no_grant` | Khách bị charge (có thể 2 lần) nhưng không được grant do activation fail. | S3 |
| 5 🟢 | `partial_provision` | Order đã tạo nhưng bước entitlement chưa xong → partial provision. | S3 |
| 6 🆕 | `webhook_signature_reject` | The webhook arrived but failed signature validation, so it was discarded and the entitlement was never created. | S3 |
| 7 🆕 | `idempotency_key_collision` | An idempotency-key collision caused the activation event to be deduped as already-processed, so no entitlement was created. | S3 |
| 8 🆕 | `event_queue_backlog` | The activation event is stuck behind a queue backlog during a peak, so the entitlement has not been created yet. | S4 |
| 9 🆕 | `retry_exhausted_gateway_timeout` | Repeated payment-gateway timeouts exhausted the event's retries, so the activation stopped before creating the entitlement. | S3 |
| 10 🆕 | `refund_reversal_race` | A refund/reversal raced with activation and canceled the grant, so the paid customer ended up with no entitlement. | S3 |

### Sub-cause mới (chi tiết)

```python
"webhook_signature_reject": {
    "why_technical": "the webhook arrived but failed signature validation, so it was discarded and the entitlement was never created.",
    "fix_steps": ["Confirm the payment was captured", "Confirm the webhook was rejected on signature", "Re-verify with the correct signing key and replay the event", "Verify the entitlement is created"],
    "severity": "S3",
    "eta_ttr": "About 1 hour to re-verify and replay",
    "escalate_note": "your payment is fine and you should not repay — contact support to replay the activation.",
},
"idempotency_key_collision": {
    "why_technical": "an idempotency-key collision caused the activation event to be deduped as already-processed, so no entitlement was created.",
    "fix_steps": ["Confirm the payment was captured", "Confirm no entitlement exists despite an already-processed marker", "Replay with a fresh idempotency key", "Verify"],
    "severity": "S3",
    "eta_ttr": "About 1 hour to replay",
    "escalate_note": "your payment is fine — contact support to replay the activation; no need to repay.",
},
"event_queue_backlog": {
    "why_technical": "the activation event is stuck behind a queue backlog during a peak, so the entitlement has not been created yet.",
    "fix_steps": ["Confirm the payment was captured", "Confirm the event is queued behind a backlog", "Allow the queue to drain or prioritize the event", "Verify the entitlement is created"],
    "severity": "S4",
    "eta_ttr": "Usually within the hour as the backlog drains",
    "escalate_note": "your payment is fine — please give it a little time; contact support if it does not switch on shortly.",
},
"retry_exhausted_gateway_timeout": {
    "why_technical": "repeated payment-gateway timeouts exhausted the event's retries, so the activation stopped before creating the entitlement.",
    "fix_steps": ["Confirm the payment was captured", "Confirm the retries were exhausted on gateway timeout", "Manually replay the payment-to-entitlement event", "Verify"],
    "severity": "S3",
    "eta_ttr": "About 1 hour to replay the activation",
    "escalate_note": "your payment is fine and you should not repay — contact support to replay the activation.",
},
"refund_reversal_race": {
    "why_technical": "a refund/reversal raced with activation and canceled the grant, so the paid customer ended up with no entitlement.",
    "fix_steps": ["Confirm the current charge/refund state", "Confirm the grant was canceled by the reversal race", "Re-grant the entitlement for the valid charge", "Verify"],
    "severity": "S3",
    "eta_ttr": "About 1 hour to reconcile and re-grant",
    "escalate_note": "do not repay — contact support; we will reconcile the charge and grant your feature.",
},
```

---

## 5. TOKEN_SCOPE (RB-IAM-03 · HG Identity Team)

| # | key | why_technical | severity |
|---|---|---|---|
| 1 🟢 | `stale_scope` | Token cấp trước entitlement → thiếu feature scope cho tới khi refresh. | S3 |
| 2 🟢 | `token_expired` | Session token hết hạn và app không refresh → endpoint trả 403. | S3 |
| 3 🟢 | `scope_mapping_bug` | Mapping entitlement→scope sai → refresh token vẫn thiếu scope; cần fix + reissue. | S2 |
| 4 🟢 | `multi_account_mismatch` | Feature ở một account nhưng khách đăng nhập account khác → session thiếu scope. | S3 |
| 5 🆕 | `refresh_token_revoked` | The refresh token was revoked (e.g. a security event), so silent refresh fails and the feature stays at 403 until a full re-auth. | S3 |
| 6 🆕 | `clock_skew_rejection` | The device clock is skewed, so the token is validated as not-yet-valid/expired and the feature returns 403. | S3 |
| 7 🆕 | `scope_cache_stale` | The IAM scope cache holds a stale entry, so a refreshed token still resolves without the feature scope until the cache is invalidated. | S3 |
| 8 🆕 | `partial_scope_grant` | The token was issued with some but not all required scopes, so the feature endpoint returns 403 for the missing scope. | S3 |
| 9 🆕 | `wrong_iam_realm` | The token was issued against the wrong regional IAM realm, so it does not carry the feature scope in the realm serving the request. | S2 |
| 10 🆕 | `mfa_step_up_required` | The feature requires a step-up (MFA) auth level the current token does not carry, so it is blocked with a permission error. | S3 |

### Sub-cause mới (chi tiết)

```python
"refresh_token_revoked": {
    "why_technical": "the refresh token was revoked (e.g. a security event), so silent refresh fails and the feature stays at 403 until a full re-auth.",
    "fix_steps": ["Confirm the entitlement is active", "Confirm the refresh token was revoked", "Ask the customer to fully sign out and sign back in", "Verify the 403 clears"],
    "severity": "S3",
    "eta_ttr": "Under 1 hour; immediate after a full re-auth",
    "escalate_note": "if a full sign-out and sign-in does not clear the permission error, contact support to reset your session.",
},
"clock_skew_rejection": {
    "why_technical": "the device clock is skewed, so the token is validated as not-yet-valid or expired and the feature returns 403.",
    "fix_steps": ["Confirm the entitlement is active", "Ask the customer to enable automatic date/time on the device", "Re-authenticate", "Verify"],
    "severity": "S3",
    "eta_ttr": "Under 30 minutes once the device time is corrected",
    "escalate_note": "if setting the device clock automatically and re-login does not help, contact support.",
},
"scope_cache_stale": {
    "why_technical": "the IAM scope cache holds a stale entry, so a refreshed token still resolves without the feature scope until the cache is invalidated.",
    "fix_steps": ["Confirm the entitlement is active", "Invalidate the IAM scope cache for the account", "Force a token/scope refresh", "Verify the 403 clears"],
    "severity": "S3",
    "eta_ttr": "Under 1 hour after the scope cache is invalidated",
    "escalate_note": "if signing out and back in does not clear the error, contact support to refresh the permission cache on our side.",
},
"partial_scope_grant": {
    "why_technical": "the token was issued with some but not all required scopes, so the feature endpoint returns 403 for the missing scope.",
    "fix_steps": ["Confirm the entitlement is active", "Confirm which required scope is missing", "Reissue the token with the full scope set", "Verify"],
    "severity": "S3",
    "eta_ttr": "Under 1 hour after reissue",
    "escalate_note": "if a re-login does not restore access, contact support — we will reissue your access with the full permissions.",
},
"wrong_iam_realm": {
    "why_technical": "the token was issued against the wrong regional IAM realm, so it does not carry the feature scope in the realm serving the request.",
    "fix_steps": ["Confirm the entitlement is active", "Confirm the token realm vs the serving realm", "Reissue the token in the correct realm", "Verify"],
    "severity": "S2",
    "eta_ttr": "Hours; needs a realm correction and reissue",
    "escalate_note": "since it persists after re-login, contact support — your access needs reissuing in the correct region on our side.",
},
"mfa_step_up_required": {
    "why_technical": "the feature requires a step-up (MFA) auth level the current token does not carry, so it is blocked with a permission error.",
    "fix_steps": ["Confirm the entitlement is active", "Confirm the feature requires step-up auth", "Ask the customer to complete the step-up (MFA) prompt", "Verify access"],
    "severity": "S3",
    "eta_ttr": "Under 30 minutes once step-up is completed",
    "escalate_note": "please complete the additional verification prompt; contact support if the step-up does not appear.",
},
```

---

## Ghi chú triển khai (bước tiếp theo, chưa làm)

1. **Code**: chèn các block sub-cause mới vào `SUB_CAUSES` trong `ground_truth.py`. `sub_causes_for()`
   và `resolve_sub_cause()` không cần đổi — chúng đọc động từ dict.
2. **Oracle / datagen**: kiểm tra generator có phân bổ đều trên nhiều sub-cause hơn không, và oracle
   vẫn chấp nhận sub-cause mới (chỉ cần key hợp lệ theo class — không hardcode danh sách).
3. **Cân bằng dataset**: nhiều sub-cause hơn → cân nhắc tăng số sample để mỗi sub-cause đủ đại diện.
4. **Test**: cập nhật/chạy `tests/test_honda.py`, `tests/test_schema.py` nếu có assert cứng số lượng
   sub-cause.
5. **Fidelity check**: các sub-cause S2 (`fleet_account_ruleset`, `wrong_iam_realm`, ...) vẫn dùng
   `escalation` của class — xác nhận `render_runbook` phản ánh đúng severity note.
