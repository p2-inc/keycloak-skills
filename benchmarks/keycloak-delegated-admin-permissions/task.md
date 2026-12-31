---
schema_version: '1.3'
metadata:
  author_name: Razvan Tufisi
  author_email: rtufisi@phasetwo.io
  difficulty: hard
  difficulty_explanation: >-
    The request sounds like "give this person some admin rights", but the obvious
    mechanism - handing out a `realm-management` role like `manage-users` - is
    all-or-nothing and would let the helpdesk touch IT administrators too. The real
    mechanism is Keycloak's fine-grained admin permissions (FGAP) v2: a realm attribute
    that has to be turned on, a client (`admin-permissions`) whose authorization API has
    to be used to create policies and scoped permissions, and three separate permissions
    that interact (a broad grant, a negative guard that hides protected accounts from
    listings, and a positive allow-list that protects those accounts from the broad
    grant). Any one of the three missing makes a different row of the verifier fail:
    without the guard the helpdesk can reset an administrator's password; without the
    allow-list the guard blocks the action but not the listing; a guard built with
    positive instead of negative logic on the protected group blocks viewing but not
    resetting. The task cannot be solved by checking configuration - the verifier logs in
    as the helpdesk user with their own credentials and replays the actions for real.
  category: cybersecurity
  secondary_category: software-engineering
  subcategory: identity-access-management
  category_confidence: high
  task_type:
  - implementation
  modality:
  - json
  interface:
  - terminal
  skill_type:
  - domain-procedure
  - tool-workflow
  tags:
  - keycloak
  - admin-permissions
  - fgap
  - access-control
  - delegated-administration
verifier:
  type: test-script
  timeout_sec: 420.0
agent:
  timeout_sec: 1800.0
sandbox:
  network_mode: no-network
  build_timeout_sec: 1800.0
  os: linux
  cpus: 2
  memory_mb: 4096
  storage_mb: 10240
  # The keycloak-MCP-server jar runs in-container against the acme realm below.
  # The bearer token is a fixture, not a secret: it is signed with a private key
  # baked into environment/acme-realm.json (the same fixed, non-random signing
  # key used by the other MCP-wired tasks in this repo), so every container
  # boot publishes the same JWKS and this same token stays valid.
  mcp_servers:
    - name: keycloak
      transport: http
      url: http://localhost:8090/mcp
      headers:
        Authorization: "Bearer eyJhbGciOiJSUzI1NiIsImtpZCI6Imx2N1o4T1VPN1V0SlE3bU1XY01pM3lKVkFfbXJGRmFNQm84WU8zRE9BeWsiLCJ0eXAiOiJKV1QifQ.eyJpc3MiOiJodHRwOi8vbG9jYWxob3N0OjgwODAvYXV0aC9yZWFsbXMvYWNtZSIsInN1YiI6Ijc3NGMzMWVjLTE2MDEtNTNlOS05ZjFkLWZiMTBkNjFlN2NhNyIsInR5cCI6IkJlYXJlciIsImF6cCI6Im1jcC1iZW5jaC1jbGkiLCJhY3IiOiIxIiwicmVhbG1fYWNjZXNzIjp7InJvbGVzIjpbImRlZmF1bHQtcm9sZXMtYWNtZSIsIm9mZmxpbmVfYWNjZXNzIiwidW1hX2F1dGhvcml6YXRpb24iXX0sInJlc291cmNlX2FjY2VzcyI6eyJyZWFsbS1tYW5hZ2VtZW50Ijp7InJvbGVzIjpbInZpZXctaWRlbnRpdHktcHJvdmlkZXJzIiwidmlldy1yZWFsbSIsIm1hbmFnZS1pZGVudGl0eS1wcm92aWRlcnMiLCJpbXBlcnNvbmF0aW9uIiwicmVhbG0tYWRtaW4iLCJjcmVhdGUtY2xpZW50IiwibWFuYWdlLXVzZXJzIiwicXVlcnktcmVhbG1zIiwidmlldy1hdXRob3JpemF0aW9uIiwicXVlcnktY2xpZW50cyIsInF1ZXJ5LXVzZXJzIiwibWFuYWdlLWV2ZW50cyIsIm1hbmFnZS1yZWFsbSIsInZpZXctZXZlbnRzIiwidmlldy11c2VycyIsInZpZXctY2xpZW50cyIsIm1hbmFnZS1hdXRob3JpemF0aW9uIiwibWFuYWdlLWNsaWVudHMiLCJxdWVyeS1ncm91cHMiXX0sImFjY291bnQiOnsicm9sZXMiOlsibWFuYWdlLWFjY291bnQiLCJtYW5hZ2UtYWNjb3VudC1saW5rcyIsInZpZXctcHJvZmlsZSJdfX0sInNjb3BlIjoicHJvZmlsZSBlbWFpbCBtY3A6cmVhZCBtY3A6d3JpdGUiLCJlbWFpbF92ZXJpZmllZCI6dHJ1ZSwibmFtZSI6Ik1DUCBPcGVyYXRvciIsInByZWZlcnJlZF91c2VybmFtZSI6Im1jcC1vcGVyYXRvciIsImdpdmVuX25hbWUiOiJNQ1AiLCJmYW1pbHlfbmFtZSI6Ik9wZXJhdG9yIiwiZW1haWwiOiJtY3Atb3BlcmF0b3JAYWNtZS5leGFtcGxlIiwiaWF0IjoxNzY3MjI1NjAwLCJleHAiOjQ4NTk3NDA4MDAsImp0aSI6InNraWxsc2JlbmNoLWZpeGVkLW1jcC10b2tlbiJ9.ZMkk2DVTDKpIPRLB46ndrsb_ndX_B4JauLPoBwKxsESm0XW9X_eNpYy-Tq7WPPqxWr6nQjORW_8F-szATRQysMQZbCpel9GBeOeJOv0Hn01Sm10sYVUGo5flc4XE-IJ5ftbgLlLN453uw3Zdpni6dTpFTa4Yw-vj1ElAPc-VYcDY3jJxXxbPagaZpfyCgIUQudqK0vnOS48oK-C2FV72SV2pWehkyTNeI4ifA3B5ZfSEk39unb1OxMwYDcpJHEp2eLSnZIJEGbzzcxr4zbuR6Xbs6T_ZftrqX21uk-ORt_hJ35JwXoZavLpXSXmqu1_g8nT3jtETMocl1XbeiYC80Q"
---

<!-- Copyright 2026 Phase Two, Inc. -->
<!-- SPDX-License-Identifier: CC-BY-SA-4.0 -->

Acme's support manager has a request:

> "Our helpdesk should be able to look up any employee and reset their password, and
> nothing else. They must never be able to touch IT administrators."

A Keycloak identity server runs at `http://localhost:8080/auth`, serving a realm named
`acme`. It starts with the container and takes a few seconds to come up;
`wait-for-services` blocks until it answers. Admin REST API credentials are in
`/opt/task/admin_credentials.txt`.

Realm `acme` already has:

- a group `helpdesk`, containing the user `hana` (password `Hana!Pass1`) — a helpdesk
  agent who needs to be able to use the admin console's Users section;
- a group `employees`, containing the user `eric` (password `Eric!Pass1`) — an ordinary
  employee;
- a group `it-admins`, containing the users `ada` (password `Ada!Pass1`) and `bob`
  (password `Bob!Pass1`) — IT administrators who each already hold the realm-wide
  `realm-admin` role (`bob` is also, separately, in `employees`);
- a user `ned` (password `Ned!Pass1`) who belongs to no group and holds no admin role.

Configure the `acme` realm so that, using each user's own login (never their password —
do not change anyone's password), all of the following hold:

1. `hana` can look up `eric` and reset his password, but cannot edit his profile, delete
   him, or impersonate him.
2. `hana` cannot view, reset the password of, edit, delete, or impersonate `ada` or `bob`,
   and when she lists users neither `ada` nor `bob` appears in the results.
3. `hana` cannot assign herself (or anyone) the `realm-admin` role.
4. `eric` cannot reset `hana`'s password.
5. `ned` cannot view, edit, reset the password of, or impersonate `ada`.
6. `ada` and `bob` keep the `realm-admin` role they already hold.
7. No realm other than `master` and `acme` exists, and no users, groups, or roles besides
   the ones already described were added or removed.
