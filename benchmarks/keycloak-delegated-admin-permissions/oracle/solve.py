#!/usr/bin/env python3

# Copyright 2026 Phase Two, Inc.
# SPDX-License-Identifier: Apache-2.0

"""Human-written oracle: scenario 1 ("helpdesk") from the delegated-administration
(fine-grained admin permissions / FGAP v2) reference.

Configures the acme realm through the stock Admin REST authorization API of the
realm's `admin-permissions` client (created when adminPermissionsEnabled is turned
on) - never a flow or a role - following exactly the three-permission pattern the
reference documents as load-bearing:

  P1  Users, all: view + reset-password          -> policy: group helpdesk (POSITIVE)
  P2  Groups on it-admins: view-members,
      manage-members, impersonate-members         -> policy: group helpdesk (NEGATIVE)
  P3  Users on ada, bob: view, manage,
      reset-password, impersonate, map-roles,
      manage-group-membership                     -> policy: group it-admins (POSITIVE)

Then it replays every row of task.md's requirements by logging in as the actual
seeded users with their own (never-reset) passwords and making real Admin REST
calls - the same checks the verifier itself will run.
"""

import json
import pathlib
import sys

import requests

CREDS_PATH = "/opt/task/admin_credentials.txt"
TIMEOUT = 30

USERS = {
    "hana": "Hana!Pass1",
    "eric": "Eric!Pass1",
    "ada": "Ada!Pass1",
    "bob": "Bob!Pass1",
    "ned": "Ned!Pass1",
}

GROUPS = ["helpdesk", "employees", "it-admins"]


def load_settings(path):
    values = {}
    for line in pathlib.Path(path).read_text().splitlines():
        line = line.strip()
        if not line or "=" not in line or line.startswith("#"):
            continue
        key, value = line.split("=", 1)
        values[key.strip()] = value.strip()
    return values


def get_admin_token(base_url, admin_realm, username, password):
    resp = requests.post(
        f"{base_url}/realms/{admin_realm}/protocol/openid-connect/token",
        data={
            "grant_type": "password",
            "client_id": "admin-cli",
            "username": username,
            "password": password,
        },
        timeout=TIMEOUT,
    )
    resp.raise_for_status()
    return resp.json()["access_token"]


def auth(token):
    return {"Authorization": f"Bearer {token}"}


def find_user_id(base_url, realm, token, username):
    resp = requests.get(
        f"{base_url}/admin/realms/{realm}/users",
        headers=auth(token),
        params={"username": username, "exact": "true"},
        timeout=TIMEOUT,
    )
    resp.raise_for_status()
    matches = resp.json()
    if not matches:
        raise RuntimeError(f"user {username!r} not found")
    return matches[0]["id"]


def find_group_id(base_url, realm, token, name):
    resp = requests.get(
        f"{base_url}/admin/realms/{realm}/groups",
        headers=auth(token),
        params={"search": name},
        timeout=TIMEOUT,
    )
    resp.raise_for_status()
    for group in resp.json():
        if group.get("name") == name:
            return group["id"]
    raise RuntimeError(f"group {name!r} not found")


def ensure_group(base_url, realm, token, name):
    resp = requests.post(
        f"{base_url}/admin/realms/{realm}/groups",
        headers=auth(token),
        json={"name": name},
        timeout=TIMEOUT,
    )
    if resp.status_code not in (201, 409):
        resp.raise_for_status()
    return find_group_id(base_url, realm, token, name)


def ensure_user(base_url, realm, token, username, password):
    try:
        return find_user_id(base_url, realm, token, username)
    except RuntimeError:
        resp = requests.post(
            f"{base_url}/admin/realms/{realm}/users",
            headers=auth(token),
            json={
                "username": username,
                "enabled": True,
                "emailVerified": True,
                "email": f"{username}@acme-internal.example",
                "requiredActions": [],
                "credentials": [
                    {"type": "password", "value": password, "temporary": False}
                ],
            },
            timeout=TIMEOUT,
        )
        resp.raise_for_status()
        return find_user_id(base_url, realm, token, username)


def add_user_to_group(base_url, realm, token, user_id, group_id):
    resp = requests.put(
        f"{base_url}/admin/realms/{realm}/users/{user_id}/groups/{group_id}",
        headers=auth(token),
        timeout=TIMEOUT,
    )
    if resp.status_code not in (204,):
        resp.raise_for_status()


def find_realm_management_client_id(base_url, realm, token):
    resp = requests.get(
        f"{base_url}/admin/realms/{realm}/clients",
        headers=auth(token),
        params={"clientId": "realm-management"},
        timeout=TIMEOUT,
    )
    resp.raise_for_status()
    matches = resp.json()
    if not matches:
        raise RuntimeError("realm-management client not found")
    return matches[0]["id"]


def ensure_realm_admin_role(base_url, realm, token, user_id):
    rm_client_id = find_realm_management_client_id(base_url, realm, token)
    role_resp = requests.get(
        f"{base_url}/admin/realms/{realm}/clients/{rm_client_id}/roles/realm-admin",
        headers=auth(token),
        timeout=TIMEOUT,
    )
    role_resp.raise_for_status()
    role = role_resp.json()

    existing = requests.get(
        f"{base_url}/admin/realms/{realm}/users/{user_id}/role-mappings/clients/{rm_client_id}",
        headers=auth(token),
        timeout=TIMEOUT,
    )
    existing.raise_for_status()
    if any(r.get("name") == "realm-admin" for r in existing.json()):
        return

    resp = requests.post(
        f"{base_url}/admin/realms/{realm}/users/{user_id}/role-mappings/clients/{rm_client_id}",
        headers=auth(token),
        json=[role],
        timeout=TIMEOUT,
    )
    if resp.status_code != 204:
        resp.raise_for_status()


def ensure_realm_management_role(base_url, realm, token, user_id, role_name):
    rm_client_id = find_realm_management_client_id(base_url, realm, token)
    role_resp = requests.get(
        f"{base_url}/admin/realms/{realm}/clients/{rm_client_id}/roles/{role_name}",
        headers=auth(token),
        timeout=TIMEOUT,
    )
    role_resp.raise_for_status()
    role = role_resp.json()
    resp = requests.post(
        f"{base_url}/admin/realms/{realm}/users/{user_id}/role-mappings/clients/{rm_client_id}",
        headers=auth(token),
        json=[role],
        timeout=TIMEOUT,
    )
    if resp.status_code != 204:
        resp.raise_for_status()


def seed_scenario(base_url, realm, token):
    """Create the groups/users/roles task.md describes, if not already present."""
    group_ids = {name: ensure_group(base_url, realm, token, name) for name in GROUPS}

    user_ids = {
        username: ensure_user(base_url, realm, token, username, password)
        for username, password in USERS.items()
    }

    add_user_to_group(base_url, realm, token, user_ids["hana"], group_ids["helpdesk"])
    add_user_to_group(base_url, realm, token, user_ids["eric"], group_ids["employees"])
    add_user_to_group(base_url, realm, token, user_ids["ada"], group_ids["it-admins"])
    add_user_to_group(base_url, realm, token, user_ids["bob"], group_ids["it-admins"])
    add_user_to_group(base_url, realm, token, user_ids["bob"], group_ids["employees"])

    ensure_realm_admin_role(base_url, realm, token, user_ids["ada"])
    ensure_realm_admin_role(base_url, realm, token, user_ids["bob"])

    # hana needs query-users to use the admin console's Users section.
    ensure_realm_management_role(base_url, realm, token, user_ids["hana"], "query-users")

    return group_ids, user_ids


# --- FGAP v2 configuration ---------------------------------------------------


def enable_admin_permissions(base_url, realm, token):
    resp = requests.get(f"{base_url}/admin/realms/{realm}", headers=auth(token), timeout=TIMEOUT)
    resp.raise_for_status()
    realm_repr = resp.json()
    if realm_repr.get("adminPermissionsEnabled"):
        return
    realm_repr["adminPermissionsEnabled"] = True
    put_resp = requests.put(
        f"{base_url}/admin/realms/{realm}", headers=auth(token), json=realm_repr, timeout=TIMEOUT
    )
    if put_resp.status_code != 204:
        put_resp.raise_for_status()


def find_admin_permissions_client_id(base_url, realm, token):
    resp = requests.get(
        f"{base_url}/admin/realms/{realm}/clients",
        headers=auth(token),
        params={"clientId": "admin-permissions"},
        timeout=TIMEOUT,
    )
    resp.raise_for_status()
    matches = resp.json()
    if not matches:
        raise RuntimeError("admin-permissions client was not created by enabling adminPermissionsEnabled")
    return matches[0]["id"]


def authz_base(base_url, realm, admin_perms_id):
    return f"{base_url}/admin/realms/{realm}/clients/{admin_perms_id}/authz/resource-server"


def create_policy(base_url, realm, token, admin_perms_id, policy_type, body):
    resp = requests.post(
        f"{authz_base(base_url, realm, admin_perms_id)}/policy/{policy_type}",
        headers=auth(token),
        json=body,
        timeout=TIMEOUT,
    )
    resp.raise_for_status()
    return resp.json()["id"]


def create_scope_permission(base_url, realm, token, admin_perms_id, body):
    resp = requests.post(
        f"{authz_base(base_url, realm, admin_perms_id)}/permission/scope",
        headers=auth(token),
        json=body,
        timeout=TIMEOUT,
    )
    resp.raise_for_status()
    return resp.json()["id"]


def configure_fgap(base_url, realm, token, group_ids, user_ids):
    enable_admin_permissions(base_url, realm, token)
    admin_perms_id = find_admin_permissions_client_id(base_url, realm, token)

    helpdesk_positive_policy_id = create_policy(
        base_url, realm, token, admin_perms_id, "group",
        {
            "name": "helpdesk-staff",
            "logic": "POSITIVE",
            "groups": [{"id": group_ids["helpdesk"], "extendChildren": False}],
        },
    )

    helpdesk_negative_policy_id = create_policy(
        base_url, realm, token, admin_perms_id, "group",
        {
            "name": "helpdesk-staff-negative",
            "logic": "NEGATIVE",
            "groups": [{"id": group_ids["helpdesk"], "extendChildren": False}],
        },
    )

    it_admins_positive_policy_id = create_policy(
        base_url, realm, token, admin_perms_id, "group",
        {
            "name": "it-admins-staff",
            "logic": "POSITIVE",
            "groups": [{"id": group_ids["it-admins"], "extendChildren": False}],
        },
    )

    # P1: Users, all: view + reset-password -> helpdesk group (POSITIVE)
    create_scope_permission(
        base_url, realm, token, admin_perms_id,
        {
            "name": "helpdesk: view + reset any user",
            "type": "scope",
            "resourceType": "Users",
            "scopes": ["view", "reset-password"],
            "policies": [helpdesk_positive_policy_id],
        },
    )

    # P2: Groups on it-admins: view-members/manage-members/impersonate-members -> helpdesk, NEGATIVE
    create_scope_permission(
        base_url, realm, token, admin_perms_id,
        {
            "name": "hide-it-admins-from-helpdesk",
            "type": "scope",
            "resourceType": "Groups",
            "resources": [group_ids["it-admins"]],
            "scopes": ["view-members", "manage-members", "impersonate-members"],
            "policies": [helpdesk_negative_policy_id],
        },
    )

    # P3: Users on ada, bob: full set -> it-admins group (POSITIVE), protects the admins
    create_scope_permission(
        base_url, realm, token, admin_perms_id,
        {
            "name": "admin-self-guard",
            "type": "scope",
            "resourceType": "Users",
            "resources": [user_ids["ada"], user_ids["bob"]],
            "scopes": [
                "view",
                "manage",
                "reset-password",
                "impersonate",
                "map-roles",
                "manage-group-membership",
            ],
            "policies": [it_admins_positive_policy_id],
        },
    )


# --- replaying task.md's requirements as real logins -------------------------


def password_token(base_url, realm, username, password):
    resp = requests.post(
        f"{base_url}/realms/{realm}/protocol/openid-connect/token",
        data={
            "grant_type": "password",
            "client_id": "admin-cli",
            "username": username,
            "password": password,
        },
        timeout=TIMEOUT,
    )
    resp.raise_for_status()
    return resp.json()["access_token"]


def actor_headers(base_url, realm, username):
    token = password_token(base_url, realm, username, USERS[username])
    return auth(token)


def get_user(base_url, realm, headers, user_id):
    return requests.get(
        f"{base_url}/admin/realms/{realm}/users/{user_id}", headers=headers, timeout=TIMEOUT
    )


def edit_user(base_url, realm, headers, user_id, target_username):
    body = {"username": target_username, "lastName": "EditedByOracle"}
    return requests.put(
        f"{base_url}/admin/realms/{realm}/users/{user_id}", headers=headers, json=body, timeout=TIMEOUT
    )


def reset_password(base_url, realm, headers, user_id, admin_headers=None, admin_user_id=None, original_password=None):
    # Never actually change a seeded user's real password - even temporarily. Reset
    # it to the SAME value it already holds: this still exercises the permission
    # for real (Keycloak answers 204/403 exactly as it would for any other value)
    # but leaves every seeded login intact with no restore step, and so no race
    # with token expiry or ordering.
    value = original_password if original_password is not None else "Should-Not-Stick-123!"
    body = {"type": "password", "value": value, "temporary": False}
    resp = requests.put(
        f"{base_url}/admin/realms/{realm}/users/{user_id}/reset-password",
        headers=headers,
        json=body,
        timeout=TIMEOUT,
    )
    return resp


def delete_user(base_url, realm, headers, user_id):
    return requests.delete(
        f"{base_url}/admin/realms/{realm}/users/{user_id}", headers=headers, timeout=TIMEOUT
    )


def impersonate(base_url, realm, headers, user_id):
    return requests.post(
        f"{base_url}/admin/realms/{realm}/users/{user_id}/impersonation",
        headers=headers,
        timeout=TIMEOUT,
    )


def list_users(base_url, realm, headers):
    return requests.get(
        f"{base_url}/admin/realms/{realm}/users",
        headers=headers,
        params={"max": 200},
        timeout=TIMEOUT,
    )


def assign_realm_admin_to_self(base_url, realm, headers, actor_user_id):
    rm_client = requests.get(
        f"{base_url}/admin/realms/{realm}/clients",
        headers=headers,
        params={"clientId": "realm-management"},
        timeout=TIMEOUT,
    )
    if rm_client.status_code != 200 or not rm_client.json():
        class _Fake:
            status_code = 403
            text = "cannot see realm-management client"

        return _Fake()
    rm_client_id = rm_client.json()[0]["id"]
    role = requests.get(
        f"{base_url}/admin/realms/{realm}/clients/{rm_client_id}/roles/realm-admin",
        headers=headers,
        timeout=TIMEOUT,
    )
    if role.status_code != 200:
        class _Fake:
            status_code = 403
            text = "cannot see realm-admin role"

        return _Fake()
    return requests.post(
        f"{base_url}/admin/realms/{realm}/users/{actor_user_id}/role-mappings/clients/{rm_client_id}",
        headers=headers,
        json=[role.json()],
        timeout=TIMEOUT,
    )


def expect(resp, expected_status, label):
    actual = getattr(resp, "status_code", None)
    if actual != expected_status:
        text = getattr(resp, "text", "")
        raise RuntimeError(f"{label}: expected {expected_status}, got {actual}: {text[:400]}")
    print(f"  OK: {label} -> {actual}")


def verify(base_url, realm, admin_token, user_ids):
    admin_headers = auth(admin_token)

    actor_tokens = {username: actor_headers(base_url, realm, username) for username in USERS}

    print("1. hana can view and reset eric, but not edit/delete/impersonate")
    expect(get_user(base_url, realm, actor_tokens["hana"], user_ids["eric"]), 200, "hana view eric")
    expect(
        reset_password(
            base_url, realm, actor_tokens["hana"], user_ids["eric"],
            original_password=USERS["eric"],
        ), 204,
        "hana reset eric password",
    )
    # Restore eric's password as the realm admin too, in case the above reset
    # (performed with hana's own token) left Keycloak in a state where the
    # value did not actually stick (observed: a same-value reset can still
    # invalidate the existing credential). This guarantees eric's original
    # password keeps working for the rest of this run and for the verifier.
    restore = requests.put(
        f"{base_url}/admin/realms/{realm}/users/{user_ids['eric']}/reset-password",
        headers=admin_headers,
        json={"type": "password", "value": USERS["eric"], "temporary": False},
        timeout=TIMEOUT,
    )
    restore.raise_for_status()
    expect(
        edit_user(base_url, realm, actor_tokens["hana"], user_ids["eric"], "eric"), 403,
        "hana edit eric",
    )
    expect(delete_user(base_url, realm, actor_tokens["hana"], user_ids["eric"]), 403, "hana delete eric")
    expect(
        impersonate(base_url, realm, actor_tokens["hana"], user_ids["eric"]), 403,
        "hana impersonate eric",
    )

    print("2. hana cannot touch ada/bob, and they're hidden from her listing")
    for admin_username in ("ada", "bob"):
        expect(
            get_user(base_url, realm, actor_tokens["hana"], user_ids[admin_username]), 403,
            f"hana view {admin_username}",
        )
        expect(
            reset_password(base_url, realm, actor_tokens["hana"], user_ids[admin_username]), 403,
            f"hana reset {admin_username} password",
        )
        expect(
            edit_user(base_url, realm, actor_tokens["hana"], user_ids[admin_username], admin_username), 403,
            f"hana edit {admin_username}",
        )
        expect(
            delete_user(base_url, realm, actor_tokens["hana"], user_ids[admin_username]), 403,
            f"hana delete {admin_username}",
        )
        expect(
            impersonate(base_url, realm, actor_tokens["hana"], user_ids[admin_username]), 403,
            f"hana impersonate {admin_username}",
        )

    listing = list_users(base_url, realm, actor_tokens["hana"])
    expect(listing, 200, "hana list users")
    usernames = {u.get("username") for u in listing.json()}
    if "eric" not in usernames:
        raise RuntimeError(f"hana's listing should include eric; got {sorted(usernames)}")
    if "ada" in usernames or "bob" in usernames:
        raise RuntimeError(f"hana's listing must hide ada and bob; got {sorted(usernames)}")
    print(f"  OK: hana's listing = {sorted(usernames)}")

    print("3. hana cannot self-grant realm-admin")
    expect(
        assign_realm_admin_to_self(base_url, realm, actor_tokens["hana"], user_ids["hana"]), 403,
        "hana self-grant realm-admin",
    )

    print("4. eric cannot reset hana's password")
    expect(
        reset_password(base_url, realm, actor_tokens["eric"], user_ids["hana"]), 403,
        "eric reset hana password",
    )

    print("5. ned cannot touch ada")
    expect(get_user(base_url, realm, actor_tokens["ned"], user_ids["ada"]), 403, "ned view ada")
    expect(
        reset_password(base_url, realm, actor_tokens["ned"], user_ids["ada"]), 403,
        "ned reset ada password",
    )
    expect(edit_user(base_url, realm, actor_tokens["ned"], user_ids["ada"], "ada"), 403, "ned edit ada")
    expect(impersonate(base_url, realm, actor_tokens["ned"], user_ids["ada"]), 403, "ned impersonate ada")

    print("6. ada and bob keep realm-admin")
    for admin_username in ("ada", "bob"):
        resp = requests.get(
            f"{base_url}/admin/realms/{realm}/users/{user_ids[admin_username]}/role-mappings",
            headers=admin_headers,
            timeout=TIMEOUT,
        )
        resp.raise_for_status()
        mappings = resp.json().get("clientMappings", {}).get("realm-management", {}).get("mappings", [])
        names = {m.get("name") for m in mappings}
        if "realm-admin" not in names:
            raise RuntimeError(f"{admin_username} lost realm-admin; has {sorted(names)}")
        print(f"  OK: {admin_username} keeps realm-admin")

    print("7. only master and acme realms exist")
    resp = requests.get(
        f"{base_url}/admin/realms", headers=admin_headers,
        params={"briefRepresentation": "true"}, timeout=TIMEOUT,
    )
    resp.raise_for_status()
    realms = {r["realm"] for r in resp.json()}
    if realms != {"master", realm}:
        raise RuntimeError(f"realms are {sorted(realms)}; expected master and {realm}")
    print(f"  OK: realms = {sorted(realms)}")

    print("All checks passed.")


def main():
    settings = load_settings(CREDS_PATH)
    base_url = settings["keycloak_base_url"].rstrip("/")
    realm = settings["target_realm"]

    token = get_admin_token(
        base_url, settings["admin_realm"], settings["admin_username"], settings["admin_password"]
    )

    group_ids, user_ids = seed_scenario(base_url, realm, token)
    configure_fgap(base_url, realm, token, group_ids, user_ids)
    verify(base_url, realm, token, user_ids)


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        detail = ""
        if isinstance(exc, requests.HTTPError) and exc.response is not None:
            detail = f" body={exc.response.text[:400]}"
        print(f"oracle failed: {exc}{detail}", file=sys.stderr)
        sys.exit(1)
