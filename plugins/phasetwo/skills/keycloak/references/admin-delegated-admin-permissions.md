<!-- Copyright 2026 Phase Two, Inc. -->
<!-- SPDX-License-Identifier: CC-BY-SA-4.0 -->

# Delegated administration — fine-grained admin permissions (FGAP) v2

The patterns, evaluation rules and traps below apply to every tooling. **How** to apply them depends
on the tooling; settle it once, before starting:

| Situation | Do this |
|---|---|
| `mcp`, and `createAdminPermission` is in the tool list | [With the MCP tools](#with-the-mcp-tools). Skip Steps 0, 1 and 4. |
| `mcp`, Phase Two hosted, no such tool | Create the groups and seed data with the tools that exist, then have the developer finish in the admin console (**Permissions** section: policies, then permissions; **Groups → Role mapping** for the `query-*` role). There is no admin REST credential to fall back on. |
| `rest` (self-managed) | Steps 0–4. |

## Ask first: which pattern is wanted?

"Let this person administer part of the realm" is not one recipe. The right **resource type** is
rarely the obvious one — "manage the users of a group" is a `Groups` permission, not a `Users`
one, because `Users` has no group-scoped reset-password or group-scoped role mapping (see Trap 4).
Before writing any policy or permission, ask which of these shapes the request actually is:

| If the ask sounds like… | It is this pattern | Resource type that does the work |
|---|---|---|
| "reset passwords for anyone, nothing else" | Helpdesk (§1) | `Users` |
| "manage only our own customer's/team's users" | Tenant admin (§2) | `Groups` |
| "decide who's on the team, not edit accounts" | Team lead (§3) | `Groups` (membership only) |
| "log in as a customer to help them, never as staff" | Support impersonation (§4) | `Groups` |
| "maintain our own client, nothing else" | Client owner (§5) | `Clients` |
| "admin access that expires on a date" | Contractor (§6) | any type + a time policy |

Guessing the resource type from the noun in the sentence is the most common mistake here: "manage
users" sounds like a `Users` permission, but when the real ask is "manage *this group's* users" the
`Users` resource type has no group-level scope at all (Trap 4) and a realm-wide grant crosses every
tenant/team boundary. Ask, or read the scenario tables below, before writing anything.

## Not this intent

- **End-user authorization for applications** (who an app lets do what) is Authorization Services —
  a separate, app-facing feature with its own policies/permissions on the *application's* client.
  This file is about who may administer the *realm itself*.
- **Login restricted by organization membership** (`admin:org-restrict-login`,
  `admin:idp-org-restrict-login`) gates who may log in. This file gates who may administer other
  users/groups/clients/roles once logged in. Don't conflate "only members of org X may log in" with
  "only this group may manage org X's users" — they use unrelated mechanisms.

## Step 0: environment and the admin token

```bash
BASE=http://localhost:8080
REALM=<realm>
# <admin-access-token> is a `master` admin access token the developer gives you — never their password.
H="Authorization: Bearer <admin-access-token>"
```

## Step 1: Turn on FGAP v2 for the realm

Server feature `ADMIN_FINE_GRAINED_AUTHZ_V2` is `DEFAULT`-enabled already (check with
`GET /admin/serverinfo` → `features[]` if unsure). Per realm it is **off** by default:

```bash
curl -s "$BASE/admin/realms/$REALM" -H "$H" > /tmp/realm.json
jq '.adminPermissionsEnabled = true' /tmp/realm.json > /tmp/realm-new.json
curl -s -o /dev/null -w '%{http_code}\n' \
  -X PUT "$BASE/admin/realms/$REALM" -H "$H" \
  -H 'Content-Type: application/json' --data-binary @/tmp/realm-new.json   # expect 204
```

`PUT /admin/realms/{realm}` takes the whole realm representation — read it, flip the one field,
write it back whole, the same rule as a client `PUT`.

Enabling it creates client **`admin-permissions`** in the realm. Get its internal id — every call
below needs it:

```bash
ADMIN_PERMS_ID=$(curl -s "$BASE/admin/realms/$REALM/clients?clientId=admin-permissions" -H "$H" \
  | jq -r '.[0].id')
AUTHZ="$BASE/admin/realms/$REALM/clients/$ADMIN_PERMS_ID/authz/resource-server"
```

## Step 2: Give the delegated admin console access (don't give them an admin role)

To use the admin console, the user needs one `realm-management` query role for the section they
need — `query-users`, `query-groups`, `query-clients`, or `query-organizations`. Each opens that
section only, and grants no access by itself: `query-users` with no permission answers
`GET /users` with `200 []`.

**Never give a delegated admin**: `view-users`, `manage-users`, `view-clients`, `manage-clients`,
`impersonation`, or `realm-admin`. Any of those bypasses permission evaluation entirely and
restores full access. This is the single most damaging mistake in this intent, and it looks
harmless because it doesn't error — the user simply sees everything.

## Step 3: Resource types and scopes

| Resource type | Scopes |
|---|---|
| `Users` | `view`, `manage`, `reset-password`, `impersonate`, `map-roles`, `manage-group-membership`, `delegate` |
| `Groups` | `view`, `manage`, `view-members`, `manage-members`, `impersonate-members`, `manage-membership`, `manage-membership-of-members`, `delegate-members` |
| `Clients` | `view`, `manage`, `map-roles`, `map-roles-composite`, `map-roles-client-scope` |
| `Roles` | `map-role`, `map-role-composite`, `map-role-client-scope` |
| `Organizations` | `view`, `manage` |

## Step 4: the REST recipe

All calls below are relative to `$AUTHZ` (`/admin/realms/{realm}/clients/{admin-permissions-id}/authz/resource-server`).

### Policies — `POST $AUTHZ/policy/{type}`

```bash
# group policy
curl -s -X POST "$AUTHZ/policy/group" -H "$H" -H 'Content-Type: application/json' -d '{
  "name": "helpdesk-staff", "logic": "POSITIVE",
  "groups": [{"id": "<group-id>", "extendChildren": false}]
}'

# user policy
curl -s -X POST "$AUTHZ/policy/user" -H "$H" -H 'Content-Type: application/json' -d '{
  "name": "is-lena", "logic": "POSITIVE", "users": ["<user-id>"]
}'

# role policy
curl -s -X POST "$AUTHZ/policy/role" -H "$H" -H 'Content-Type: application/json' -d '{
  "name": "acme-admins", "logic": "POSITIVE",
  "roles": [{"id": "<role-id>", "required": false}]
}'

# time policy
curl -s -X POST "$AUTHZ/policy/time" -H "$H" -H 'Content-Type: application/json' -d '{
  "name": "open-window", "logic": "POSITIVE",
  "notBefore": "2020-01-01 00:00:00", "notOnOrAfter": "2099-01-01 00:00:00"
}'
```

### Permissions — `POST $AUTHZ/permission/scope`

```bash
curl -s -X POST "$AUTHZ/permission/scope" -H "$H" -H 'Content-Type: application/json' -d '{
  "name": "helpdesk: view + reset any user", "type": "scope", "resourceType": "Users",
  "scopes": ["view", "reset-password"], "policies": ["<policy-id>"]
}'

curl -s -X POST "$AUTHZ/permission/scope" -H "$H" -H 'Content-Type: application/json' -d '{
  "name": "acme: tenant admin", "type": "scope", "resourceType": "Groups",
  "resources": ["<group-id>", "<group-id>"],
  "scopes": ["view", "view-members", "manage-members", "manage-membership"],
  "policies": ["<policy-id>"]
}'
```

Behaviour that matters:

- `scopes` on the request body takes scope **names**; the response returns scope **ids**.
  `policies` takes policy **ids**, not names.
- Omitting `resources` means **all resources of that type**. When present, it takes the ids of
  users, groups, clients, or roles.
- Several policies on one permission must **all** grant — this is how "this user, inside this time
  window" (§6) is expressed: one permission, two policies, both must pass.
- Update with `PUT $AUTHZ/permission/scope/{permission-id}` and the **full** body (answers `201`).
  Delete with `DELETE` on the same path (`204`).
- A change takes effect on the delegated admin's **next request** — no re-login needed.

## Evaluation rules (confirmed by test)

1. A permission grants only if **all** its policies grant.
2. Permissions on a **specific resource** take precedence over the all-resources permission for
   that same resource: when any resource-specific permission exists, the all-resources one is not
   considered for it.
3. When several permissions cover the same resource, **all** must grant.
4. Scopes are independent — `manage` does not imply `view`.
5. `view-members`, `manage-members`, `impersonate-members` cascade to every descendant group.
6. Both sides of a relationship are required: `manage-group-membership` (user) **and**
   `manage-membership` (group); `map-roles` (user) **and** `map-role` (role).
7. `reset-password` falls back to `manage` only when no permission with `reset-password` exists.
8. Listing uses **partial evaluation**: only permissions whose policies reference the caller
   (User, Group, Role, Aggregated) shape list results. Time and JavaScript policies are skipped —
   a time-boxed admin keeps *seeing* names in a list after the window closes (§6).

## The six patterns

Every pattern below is the configuration that was verified to pass its scenario's full table of
positive and negative actor checks against a live Keycloak 26.8.3; partial configurations and why
they fail follow each one.

### §1 Helpdesk — reset passwords, never touch IT admins

Three permissions, each load-bearing:

| # | Permission | Resource / scopes | Policy |
|---|---|---|---|
| P1 | reset-any-user | `Users`, all: `view`, `reset-password` | group `helpdesk` |
| P2 | hide-it-admins | `Groups` on `it-admins`: `view-members`, `manage-members`, `impersonate-members` | group `helpdesk`, **NEGATIVE** |
| P3 | admin-self-guard | `Users` on each named admin: `view`, `manage`, `reset-password`, `impersonate`, `map-roles`, `manage-group-membership` | group `it-admins`, POSITIVE |

Why each is needed:

| Configuration | What goes wrong |
|---|---|
| P1 only | helpdesk resets every admin's password too (204) |
| P1 + P2 | admin reset is refused and the admin disappears from the list, but **reset is still 204** because the guard has no `Users`/`reset-password` permission of its own |
| P1 + P3 | resets are refused, but **the admins still appear in the user list** with full profiles — P3's policy doesn't reference the helpdesk group, so it doesn't hide anyone from a helpdesk caller |
| P1 + a **positive**-logic group guard on `it-admins` | view by id is blocked, but **reset is still 204** — see Trap 2 |

### §2 Tenant admin — manage only your own customer's users

| Permission | Resource / scopes | Policy |
|---|---|---|
| acme-tenant | `Groups` on `tenants/acme` **and** `tenants/acme/billing`: `view`, `view-members`, `manage-members`, `manage-membership`, `manage-membership-of-members` | role `acme-tenant-admin` |
| globex-tenant | same shape for `globex` | role `globex-tenant-admin` |
| platform-guard | `Users` on named platform staff: all six user scopes | role `platform-admin` |

Hand out tenant-safe roles by **group membership** (a role-mapped "role group"), never by
`map-roles`/`Roles` permissions — those have no group scope and cross tenants (Trap 4).

### §3 Team lead — decide membership, never edit accounts

| Permission | Resource / scopes | Policy |
|---|---|---|
| lena-users | `Users`, all: `view`, `manage-group-membership` | user `lena` |
| lena-eng | `Groups` on `eng`: `view`, `view-members`, `manage-membership` | user `lena` |

The realm-wide `manage-group-membership` is safe only because the group side (`manage-membership`
on `eng` specifically) is still required — both sides of rule 6 must hold.

### §4 Support impersonation — customers yes, staff never

| Permission | Resource / scopes | Policy |
|---|---|---|
| impersonate-customers | `Groups` on `customers`: `view-members`, `impersonate-members` | role `support` |
| impersonate-staff-guard | `Groups` on `staff`: `view-members`, `manage-members`, `impersonate-members` | role `platform-admin` |

A user in both `customers` and `staff` is covered by both permissions, and rule 3 says all must
grant — so impersonating them fails, which is the point: dual membership must deny, not allow.
Never use the `realm-management` `impersonation` role here; it allows impersonating everyone.

### §5 Client owner — maintain one client, see no other

| Permission | Resource / scopes | Policy |
|---|---|---|
| own-client | `Clients` on `<client-id>`: `view`, `manage` | user (or role/group) naming the owning team |

`manage` on a client does not extend to protocol mapper types unless the realm separately allows
mapper types for client administrators (not covered here).

### §6 Contractor with an end date

| Permission | Resource / scopes | Policies (both required) |
|---|---|---|
| project-x-admin | `Groups` on `project-x`: `view`, `view-members`, `manage-members` | user `cody` **and** a time policy |

A benchmark can't wait for a real expiry — seed the time policy's window as already passed, or
check the window as configuration. Remember rule 8: even after the window closes, `cody` still
*sees* `project-x`'s members in a list; only the member-management actions are refused.

## Traps

1. **`manage-members` is full account control of every member**, cascading to subgroups: profile,
   email, credentials, sessions, password reset, impersonation. Never let a delegated group
   contain privileged users without guarding those users directly (§1 P3).
2. **`reset-password` is honoured for callers with no admin role at all**, and a **negative**
   policy on it is actively dangerous: "everyone except John" grants every other user in the realm
   a password reset on John's account. Guard `reset-password` only with a positive allow-list
   naming who should have it — never with a negative policy.
3. **A guard that doesn't name the delegated admin doesn't filter their lists.** Hiding protected
   users from `GET /users` needs a `Groups` permission whose policy references the admin group
   itself (negative), with the member scopes — a `Users`-side guard alone blocks actions but
   leaves the names visible.
4. **`map-roles` and `reset-password` exist only on `Users`, with no group-level counterpart.**
   Granted realm-wide, they cross every group/tenant boundary. Use role groups plus
   `manage-membership` instead, or name the specific users.
5. **A group-level guard doesn't stop a realm-wide `reset-password` grant.** Member scopes protect
   `view`/`manage`/`impersonate` through membership, not a `Users`/`reset-password` permission.
6. **Dropping `reset-password` still leaves email editable via `manage-members`,** which is a
   takeover wherever "forgot password by email" is enabled.
7. **Adding an *existing* user to a group needs the user side too.** `manage-membership` on the
   group alone answers 403 for an existing user; it only lets the admin create *new* users there.
8. **The console is not the boundary.** A helpdesk user may see an editable field and a Save
   button that then answers 403. Verify through the Admin REST API, not by what renders.
9. **Any broad admin role silently disables all of this** for its holder. Only `query-*` roles are
   safe to combine with permissions.
10. **Ignore the V1 chapter in the server guide** — the per-resource "Permissions" tab it describes
    is the deprecated mechanism; V2 is configured entirely through `admin-permissions`'s
    authorization API above.

## Verification: act as the delegated admin, not as the configurer

Get the delegated admin's own token (password grant, `admin-cli`, their realm) and replay the
scenario's actions with it — never infer correctness from what was configured:

```bash
TOKEN=$(curl -s -X POST "$BASE/realms/$REALM/protocol/openid-connect/token" \
  -d client_id=admin-cli -d grant_type=password \
  -d username=<delegated-admin-username> -d password=<their-password> \
  | jq -r .access_token)
AH="Authorization: Bearer $TOKEN"

curl -s -o /dev/null -w '%{http_code}\n' "$BASE/admin/realms/$REALM/users/<target-id>" -H "$AH"
curl -s -o /dev/null -w '%{http_code}\n' -X PUT "$BASE/admin/realms/$REALM/users/<target-id>/reset-password" \
  -H "$AH" -H 'Content-Type: application/json' -d '{"type":"password","value":"x","temporary":true}'
curl -s "$BASE/admin/realms/$REALM/users?max=200" -H "$AH" | jq '[.[].username]'
```

A change takes effect on the delegated admin's next request, so there's no need to have them
re-login between a configuration change and a recheck. Check both the expected `200`/`204` rows
**and** the `403` rows — a configuration that merely refuses everything passes every negative and
fails every positive, and is just as wrong as one that grants everything.

## With the MCP tools

These need a `keycloak` MCP server recent enough to list `createAdminPermission`. Every call takes
`deploymentId` and `deploymentRealm`.

| Step | Tool |
|---|---|
| Turn FGAP on (Step 1) | `enableAdminPermissions` |
| See what is already delegated — do this first | `listAdminPermissions`, `listAdminPolicies` |
| Seed the delegated group | `createGroup`, `addUserToGroup` (`remove=true` takes a member out) |
| Console access (Step 2) | `grantGroupRole` with `clientId: "realm-management"`, `roleNames: ["query-users"]` |
| Policies | `createAdminPolicy` — `type` `group`, `user`, `role` or `time`; `ids`, or `notBefore`/`notOnOrAfter`; `negative: true` for negative logic |
| Permissions | `createAdminPermission` — `resourceType`, `scopes` (names), `policyIds`, `resourceIds` (omit for all) |
| Change or remove | `updateAdminPermission`, `deleteAdminPermission`, `deleteAdminPolicy`, `revokeGroupRole`, `deleteGroup` |

The helpdesk pattern (§1) in its smallest form, protecting named admins:

1. `createAdminPolicy` `is-helpdesk` (`type: group`, the group's id) and `is-main-admin`
   (`type: user`, the admin's id).
2. `createAdminPermission` on `Users`, no `resourceIds`: `view`, `reset-password`, `is-helpdesk`.
3. `createAdminPermission` on `Users`, `resourceIds` = every admin: `view`, `manage`,
   `reset-password`, `impersonate`, `map-roles`, `manage-group-membership`, `is-main-admin`.

This form refuses the reset, but protected admins can still appear in the user list; add §1's P2 to
hide them.

What to know about these tools:

- **Read `warnings`** on every create and update. They look only at direct role holders and group
  policies, so no warning is not proof of safety.
- **Negative policies are refused** on a permission allowing `reset-password`, or `manage` on
  `Users`. §1's P2 (negative, on `Groups`) is still accepted.
- **`updateAdminPermission` replaces the lists you pass** and keeps the ones you omit. To protect one
  more admin, pass all existing `resourceIds` plus the new one. It cannot turn a specific-resource
  permission into an all-resources one; delete and recreate.
- **Resource ids are UUIDs.** `findUser`, `listGroups` and `listRealmRoles` return them.
  `listClients` does not, so for §5 use the `id` from `createOidcClient`, or finish in the console
  for a client that already exists.
- **`checkAdminPermission`** asks Keycloak about one delegated user and one target without a
  password. It ignores broad `realm-management` roles, and since `reset-password` falls back to
  `manage`, check both. It does not replace the verification above for list filtering.
