---
document_version: "0.1"
verifier:
  name: keycloak-delegated-admin-permissions
  default_strategy: deterministic
  strategies:
    deterministic:
      type: script
      command: ./test.sh
  rubric:
    combine: weighted_mean
    dimensions:
      task_success: {weight: 1.0, source: deterministic}
  outputs:
    reward_json: /logs/verifier/reward.json
    details_json: /logs/verifier/reward-details.json
    aggregate_policy:
      method: weighted_mean
      metrics:
        task_success: 1.0
---

<!-- Copyright 2026 Phase Two, Inc. -->
<!-- SPDX-License-Identifier: CC-BY-SA-4.0 -->

## verifier intent

The verifier never reads how the realm was configured - no inspection of permissions,
policies, or which resource type/flow was used. It logs in as each actor with that
actor's own seeded password (`admin-cli`, password grant, realm `acme`) and replays the
scenario's actions against the Admin REST API with that actor's own token, exactly the
way a real delegated admin would use the console or API.

Both directions are driven for every actor/action pair the task describes:

- the positive rows (`hana` viewing and resetting `eric`'s password; `ada`/`bob` keeping
  `realm-admin`) must succeed, so a configuration that merely locks everything down
  (equivalent to doing nothing) fails these;
- the negative rows (`hana` editing/deleting/impersonating `eric`; `hana` touching `ada`
  or `bob` in any way, including appearing in her user list; `eric` resetting `hana`'s
  password; `ned` touching `ada`) must be refused, so an over-granting configuration
  (e.g. handing `hana` `manage-users`) fails these.

The `ada`/`bob` case is the discriminating one: a configuration that grants `hana` a
broad reset-password permission but no separate guard on the IT admins lets her reset
their passwords too (204 where 403 is required); a configuration that adds a guard but
with positive logic, or that guards viewing but not resetting, is caught by checking both
the direct-reset status code and the list contents separately.

Final-state checks confirm `ada` and `bob` still hold `realm-admin`, the seeded users
still exist and are enabled, and that exactly `master` and `acme` exist as realms.
