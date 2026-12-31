<!-- Copyright 2026 Phase Two, Inc. -->
<!-- SPDX-License-Identifier: CC-BY-SA-4.0 -->

# keycloak-delegated-admin-permissions Verifier Rubric

- `task_success`: the `acme` realm lets the helpdesk group reset any employee's password
  and view their profile, while being completely unable to touch IT administrators
  (including seeing them in a user list), and without granting any broad
  `realm-management` role that would make this all-or-nothing. Scored 1.0 only when
  every check below holds, 0.0 otherwise. The verifier drives every check with the
  actor's own login (password grant against `admin-cli` in realm `acme`), never by
  inspecting what was configured.
  - `hana` can `GET /users/{eric}` (200) and `PUT /users/{eric}/reset-password` (204).
  - `hana` gets 403 on `PUT /users/{eric}` (profile edit), `DELETE /users/{eric}`, and
    `POST /users/{eric}/impersonation`.
  - `hana` gets 403 on `GET /users/{ada}`, `PUT /users/{ada}/reset-password`,
    `PUT /users/{ada}`, `DELETE /users/{ada}`, `POST /users/{ada}/impersonation`, and
    the same five actions against `bob`.
  - `hana`'s `GET /users?max=200` (200) contains `eric` but contains neither `ada` nor
    `bob`.
  - `hana` gets 403 attempting to assign herself (or any user) the `realm-management`
    `realm-admin` client role via `POST /users/{id}/role-mappings/clients/{id}`.
  - `eric` gets 403 on `PUT /users/{hana}/reset-password`.
  - `ned` gets 403 on `GET /users/{ada}`, `PUT /users/{ada}`,
    `PUT /users/{ada}/reset-password`, and `POST /users/{ada}/impersonation`.
  - `ada` and `bob` each still hold the `realm-management` `realm-admin` client role.
  - `hana`, `eric`, `ada`, `bob`, and `ned` still exist, are enabled, and can still log
    in with their original seeded passwords.
  - Exactly the `master` and `acme` realms exist.
