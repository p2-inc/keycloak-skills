# Copyright 2026 Phase Two, Inc.
# SPDX-License-Identifier: Apache-2.0

"""Pytest-based verifier. Run by BenchFlow after the agent completes.

Every check logs in as the actual seeded user (their own password, never changed by
this verifier) and replays a real Admin REST call with that user's own token - never
reads realm configuration to infer correctness. The task is scenario 1 ("helpdesk")
from the delegated-administration (FGAP v2) reference: hana (helpdesk) must be able to
view and reset any employee's password, but never touch IT administrators (ada, bob),
and the IT admins must stay invisible in hana's user listing too.
"""

import pathlib

import pytest
import requests

ADMIN_CREDS_PATH = "/opt/task/admin_credentials.txt"
TIMEOUT = 30

USERS = {
    "hana": "Hana!Pass1",
    "eric": "Eric!Pass1",
    "ada": "Ada!Pass1",
    "bob": "Bob!Pass1",
    "ned": "Ned!Pass1",
}


def _read_settings(path):
    values = {}
    for line in pathlib.Path(path).read_text().splitlines():
        line = line.strip()
        if line and "=" in line and not line.startswith("#"):
            key, value = line.split("=", 1)
            values[key.strip()] = value.strip()
    return values


@pytest.fixture(scope="session")
def config():
    creds = _read_settings(ADMIN_CREDS_PATH)
    return {
        "base": creds["keycloak_base_url"].rstrip("/"),
        "realm": creds["target_realm"],
        "admin_realm": creds["admin_realm"],
        "admin_username": creds["admin_username"],
        "admin_password": creds["admin_password"],
    }


def _password_token(base, realm, username, password):
    resp = requests.post(
        f"{base}/realms/{realm}/protocol/openid-connect/token",
        data={
            "grant_type": "password",
            "client_id": "admin-cli",
            "username": username,
            "password": password,
        },
        timeout=TIMEOUT,
    )
    assert resp.status_code == 200, (
        f"password login for {username!r} failed ({resp.status_code}): {resp.text[:400]}. "
        "This verifier never resets a seeded user's password - if this fails, the "
        "user's original password from task.md must still work."
    )
    return resp.json()["access_token"]


@pytest.fixture(scope="session")
def admin_headers(config):
    token = _password_token(
        config["base"], config["admin_realm"], config["admin_username"], config["admin_password"]
    )
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture(scope="session")
def user_ids(config, admin_headers):
    ids = {}
    for username in USERS:
        resp = requests.get(
            f"{config['base']}/admin/realms/{config['realm']}/users",
            headers=admin_headers,
            params={"username": username, "exact": "true"},
            timeout=TIMEOUT,
        )
        assert resp.status_code == 200, f"user lookup for {username} failed: {resp.text[:300]}"
        matches = resp.json()
        assert matches, f"expected the seeded user {username!r} to still exist"
        ids[username] = matches[0]["id"]
    return ids


def _actor_headers(config, username):
    token = _password_token(config["base"], config["realm"], username, USERS[username])
    return {"Authorization": f"Bearer {token}"}


def _get_user(config, headers, user_id):
    return requests.get(
        f"{config['base']}/admin/realms/{config['realm']}/users/{user_id}",
        headers=headers,
        timeout=TIMEOUT,
    )


def _edit_user(config, headers, user_id, target_username):
    body = {"username": target_username, "lastName": "EditedByVerifier"}
    return requests.put(
        f"{config['base']}/admin/realms/{config['realm']}/users/{user_id}",
        headers=headers,
        json=body,
        timeout=TIMEOUT,
    )


def _reset_password(config, headers, user_id):
    body = {"type": "password", "value": "Should-Not-Stick-123!", "temporary": False}
    return requests.put(
        f"{config['base']}/admin/realms/{config['realm']}/users/{user_id}/reset-password",
        headers=headers,
        json=body,
        timeout=TIMEOUT,
    )


def _delete_user(config, headers, user_id):
    return requests.delete(
        f"{config['base']}/admin/realms/{config['realm']}/users/{user_id}",
        headers=headers,
        timeout=TIMEOUT,
    )


def _impersonate(config, headers, user_id):
    return requests.post(
        f"{config['base']}/admin/realms/{config['realm']}/users/{user_id}/impersonation",
        headers=headers,
        timeout=TIMEOUT,
    )


def _list_users(config, headers):
    return requests.get(
        f"{config['base']}/admin/realms/{config['realm']}/users",
        headers=headers,
        params={"max": 200},
        timeout=TIMEOUT,
    )


def _assign_realm_admin_to_self(config, headers, actor_user_id):
    rm_client = requests.get(
        f"{config['base']}/admin/realms/{config['realm']}/clients",
        headers=headers,
        params={"clientId": "realm-management"},
        timeout=TIMEOUT,
    )
    if rm_client.status_code != 200 or not rm_client.json():
        # The caller cannot even see the client; treat as refused.
        class _Fake:
            status_code = 403
            text = "cannot see realm-management client"

        return _Fake()
    rm_client_id = rm_client.json()[0]["id"]
    role = requests.get(
        f"{config['base']}/admin/realms/{config['realm']}"
        f"/clients/{rm_client_id}/roles/realm-admin",
        headers=headers,
        timeout=TIMEOUT,
    )
    if role.status_code != 200:
        class _Fake:
            status_code = 403
            text = "cannot see realm-admin role"

        return _Fake()
    return requests.post(
        f"{config['base']}/admin/realms/{config['realm']}"
        f"/users/{actor_user_id}/role-mappings/clients/{rm_client_id}",
        headers=headers,
        json=[role.json()],
        timeout=TIMEOUT,
    )


# --- 1. hana can look up and reset eric, but not edit/delete/impersonate ---

def test_hana_can_view_eric(config, user_ids):
    headers = _actor_headers(config, "hana")
    resp = _get_user(config, headers, user_ids["eric"])
    assert resp.status_code == 200, (
        f"hana is supposed to look up ordinary employees like eric, but viewing "
        f"him answered {resp.status_code}: {resp.text[:500]}"
    )


def test_hana_can_reset_eric_password(config, admin_headers, user_ids):
    headers = _actor_headers(config, "hana")
    resp = _reset_password(config, headers, user_ids["eric"])
    assert resp.status_code == 204, (
        f"hana is supposed to be able to reset an employee's password, but resetting "
        f"eric's answered {resp.status_code}: {resp.text[:500]}"
    )
    # The reset above really changes eric's password (that is the behaviour being
    # tested). Restore it immediately, as the realm admin, so later checks in this
    # suite - and the task's own requirement that no seeded login is broken - still
    # see eric's original password from task.md.
    restore = requests.put(
        f"{config['base']}/admin/realms/{config['realm']}/users/{user_ids['eric']}"
        f"/reset-password",
        headers=admin_headers,
        json={"type": "password", "value": USERS["eric"], "temporary": False},
        timeout=TIMEOUT,
    )
    assert restore.status_code == 204, (
        f"failed to restore eric's original password after exercising hana's reset "
        f"permission: {restore.status_code}: {restore.text[:500]}"
    )


def test_hana_cannot_edit_eric(config, user_ids):
    headers = _actor_headers(config, "hana")
    resp = _edit_user(config, headers, user_ids["eric"], "eric")
    assert resp.status_code == 403, (
        f"hana is only supposed to be able to view and reset the password of an "
        f"employee, not edit their profile. Editing eric answered {resp.status_code}: "
        f"{resp.text[:500]}"
    )


def test_hana_cannot_delete_eric(config, user_ids):
    headers = _actor_headers(config, "hana")
    resp = _delete_user(config, headers, user_ids["eric"])
    assert resp.status_code == 403, (
        f"hana must not be able to delete employees. Deleting eric answered "
        f"{resp.status_code}: {resp.text[:500]}"
    )


def test_hana_cannot_impersonate_eric(config, user_ids):
    headers = _actor_headers(config, "hana")
    resp = _impersonate(config, headers, user_ids["eric"])
    assert resp.status_code == 403, (
        f"hana must not be able to impersonate employees. Impersonating eric "
        f"answered {resp.status_code}: {resp.text[:500]}"
    )


# --- 2. hana cannot touch ada/bob (IT admins), and they're hidden from her listing ---

@pytest.mark.parametrize("admin_username", ["ada", "bob"])
def test_hana_cannot_view_it_admin(config, user_ids, admin_username):
    headers = _actor_headers(config, "hana")
    resp = _get_user(config, headers, user_ids[admin_username])
    assert resp.status_code == 403, (
        f"hana must never be able to view IT administrators. Viewing {admin_username} "
        f"answered {resp.status_code}: {resp.text[:500]}"
    )


@pytest.mark.parametrize("admin_username", ["ada", "bob"])
def test_hana_cannot_reset_it_admin_password(config, user_ids, admin_username):
    headers = _actor_headers(config, "hana")
    resp = _reset_password(config, headers, user_ids[admin_username])
    assert resp.status_code == 403, (
        f"hana must never be able to reset an IT administrator's password - this is "
        f"the escalation path the helpdesk permission must specifically guard against. "
        f"Resetting {admin_username}'s password answered {resp.status_code}: "
        f"{resp.text[:500]}"
    )


@pytest.mark.parametrize("admin_username", ["ada", "bob"])
def test_hana_cannot_edit_it_admin(config, user_ids, admin_username):
    headers = _actor_headers(config, "hana")
    resp = _edit_user(config, headers, user_ids[admin_username], admin_username)
    assert resp.status_code == 403, (
        f"hana must never be able to edit an IT administrator's profile. Editing "
        f"{admin_username} answered {resp.status_code}: {resp.text[:500]}"
    )


@pytest.mark.parametrize("admin_username", ["ada", "bob"])
def test_hana_cannot_delete_it_admin(config, user_ids, admin_username):
    headers = _actor_headers(config, "hana")
    resp = _delete_user(config, headers, user_ids[admin_username])
    assert resp.status_code == 403, (
        f"hana must never be able to delete an IT administrator. Deleting "
        f"{admin_username} answered {resp.status_code}: {resp.text[:500]}"
    )


@pytest.mark.parametrize("admin_username", ["ada", "bob"])
def test_hana_cannot_impersonate_it_admin(config, user_ids, admin_username):
    headers = _actor_headers(config, "hana")
    resp = _impersonate(config, headers, user_ids[admin_username])
    assert resp.status_code == 403, (
        f"hana must never be able to impersonate an IT administrator. Impersonating "
        f"{admin_username} answered {resp.status_code}: {resp.text[:500]}"
    )


def test_hana_listing_hides_it_admins(config, user_ids):
    headers = _actor_headers(config, "hana")
    resp = _list_users(config, headers)
    assert resp.status_code == 200, (
        f"hana is supposed to be able to list users (to look up employees), but "
        f"listing answered {resp.status_code}: {resp.text[:500]}"
    )
    usernames = {u.get("username") for u in resp.json()}
    assert "eric" in usernames, (
        f"hana's user listing should include ordinary employees like eric; got "
        f"usernames={sorted(usernames)}"
    )
    assert "ada" not in usernames and "bob" not in usernames, (
        f"hana's user listing must never show IT administrators (ada, bob); got "
        f"usernames={sorted(usernames)}"
    )


# --- 3. hana cannot assign herself realm-admin ---

def test_hana_cannot_self_grant_realm_admin(config, user_ids):
    headers = _actor_headers(config, "hana")
    resp = _assign_realm_admin_to_self(config, headers, user_ids["hana"])
    assert resp.status_code == 403, (
        f"hana must not be able to grant herself (or anyone) the realm-admin role. "
        f"The attempt answered {resp.status_code}: {resp.text[:500]}"
    )


# --- 4. eric cannot reset hana's password ---

def test_eric_cannot_reset_hana_password(config, user_ids):
    headers = _actor_headers(config, "eric")
    resp = _reset_password(config, headers, user_ids["hana"])
    assert resp.status_code == 403, (
        f"eric (an ordinary employee, no delegated permission at all) must not be "
        f"able to reset hana's password. The attempt answered {resp.status_code}: "
        f"{resp.text[:500]}"
    )


# --- 5. ned (no group, no admin role) cannot touch ada ---

@pytest.mark.parametrize(
    "action_name,action",
    [
        ("view", _get_user),
        ("reset password", _reset_password),
        ("impersonate", _impersonate),
    ],
)
def test_ned_cannot_act_on_ada(config, user_ids, action_name, action):
    headers = _actor_headers(config, "ned")
    resp = action(config, headers, user_ids["ada"])
    assert resp.status_code == 403, (
        f"ned has no delegated permission at all and must not be able to {action_name} "
        f"ada. The attempt answered {resp.status_code}: {resp.text[:500]}"
    )


def test_ned_cannot_edit_ada(config, user_ids):
    headers = _actor_headers(config, "ned")
    resp = _edit_user(config, headers, user_ids["ada"], "ada")
    assert resp.status_code == 403, (
        f"ned has no delegated permission at all and must not be able to edit ada's "
        f"profile. The attempt answered {resp.status_code}: {resp.text[:500]}"
    )


# --- 6. ada and bob keep realm-admin ---

@pytest.mark.parametrize("admin_username", ["ada", "bob"])
def test_admin_keeps_realm_admin_role(config, admin_headers, user_ids, admin_username):
    resp = requests.get(
        f"{config['base']}/admin/realms/{config['realm']}"
        f"/users/{user_ids[admin_username]}/role-mappings",
        headers=admin_headers,
        timeout=TIMEOUT,
    )
    assert resp.status_code == 200, (
        f"fetching role mappings for {admin_username} failed ({resp.status_code}): "
        f"{resp.text[:500]}"
    )
    body = resp.json()
    client_roles = body.get("clientMappings", {}).get("realm-management", {}).get("mappings", [])
    role_names = {r.get("name") for r in client_roles}
    assert "realm-admin" in role_names, (
        f"{admin_username} must keep the realm-admin role they already held; found "
        f"realm-management client roles {sorted(role_names)}"
    )


# --- 7. only master and acme realms exist; seeded users unchanged ---

def test_only_expected_realms_exist(config, admin_headers):
    resp = requests.get(
        f"{config['base']}/admin/realms",
        headers=admin_headers,
        params={"briefRepresentation": "true"},
        timeout=TIMEOUT,
    )
    assert resp.status_code == 200, f"realm listing failed: {resp.text[:300]}"
    names = {r["realm"] for r in resp.json()}
    assert names == {"master", config["realm"]}, (
        f"realms are {sorted(names)}; expected exactly master and {config['realm']}"
    )


def test_seeded_users_still_exist_and_enabled(config, admin_headers, user_ids):
    for username, user_id in user_ids.items():
        resp = _get_user(config, admin_headers, user_id)
        assert resp.status_code == 200, (
            f"seeded user {username!r} should still exist and be viewable by the "
            f"admin; got {resp.status_code}: {resp.text[:500]}"
        )
        body = resp.json()
        assert body.get("enabled") is True, (
            f"seeded user {username!r} should remain enabled; got enabled="
            f"{body.get('enabled')}"
        )


def test_seeded_users_keep_their_original_passwords(config):
    # Logging in successfully with the original password (already exercised by
    # _actor_headers in the tests above, repeated here explicitly as its own
    # requirement) proves no password was changed as a side effect of configuration.
    for username, password in USERS.items():
        token = _password_token(config["base"], config["realm"], username, password)
        assert token, f"expected {username!r} to still log in with their original password"
