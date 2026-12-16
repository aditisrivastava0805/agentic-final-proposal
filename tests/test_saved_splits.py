"""Saved splits (S-C, decisions 127, 128): named sets of a group's members,
offered as quick picks in add-outing step 4. Selection only, no money.

Saving the same name with the same people again returns the one already
saved, so a double-click makes one; the same name with other people is refused.
"""

import sqlite3

from test_app import client, db_path, group_id, people_ids  # noqa: F401


def url(client, group="Sushi crew"):
    return f"/api/groups/{group_id(client, group)}/saved-splits"


def body(client, name, *people):
    ids = people_ids(client)
    return {"name": name, "person_ids": [ids[p] for p in people]}


def count(db_path):
    conn = sqlite3.connect(db_path)
    try:
        return (conn.execute("SELECT COUNT(*) FROM saved_splits").fetchone()[0],
                conn.execute("SELECT COUNT(*) FROM saved_split_members").fetchone()[0])
    finally:
        conn.close()


def as_(client, name):
    return {"X-Viewer-Id": str(people_ids(client)[name])}


def test_save_list_and_repeat(client, db_path):
    ids = people_ids(client)
    assert client.get(url(client)).get_json() == []
    first = client.post(url(client), json=body(client, "Sake crew", "Gray", "Alex", "Blair"))
    assert first.status_code == 201
    saved = first.get_json()
    assert saved["name"] == "Sake crew"
    assert saved["person_ids"] == sorted([ids["Alex"], ids["Blair"], ids["Gray"]])

    # The same click arriving twice, in another order: one saved split.
    again = client.post(url(client), json=body(client, "Sake crew", "Blair", "Gray", "Alex"))
    assert again.status_code == 200
    assert again.get_json() == saved
    assert count(db_path) == (1, 3)
    assert client.get(url(client)).get_json() == [saved]


def test_same_name_other_people_is_refused(client, db_path):
    client.post(url(client), json=body(client, "Usual", "Alex", "Blair"))
    response = client.post(url(client), json=body(client, "Usual", "Alex", "Casey"))
    assert response.status_code == 409
    assert response.get_json()["error"] == "A saved split with this name already exists"
    assert count(db_path) == (1, 2)


def test_same_name_in_another_group_is_separate(client, db_path):
    client.post(url(client), json=body(client, "Usual", "Alex", "Blair"))
    other = client.post(url(client, "Pizza night"), json=body(client, "Usual", "Alex", "Bob"))
    assert other.status_code == 201
    assert count(db_path) == (2, 4)


def test_bad_saved_splits_write_nothing(client, db_path):
    bad = [
        body(client, "Solo", "Alex"),                    # fewer than 2 people
        body(client, "Outsider", "Alex", "Bob"),         # Bob isn't in Sushi crew
        body(client, "  ", "Alex", "Blair"),             # no name
        body(client, "x" * 41, "Alex", "Blair"),         # too long
        {**body(client, "Twice", "Alex", "Alex")},       # someone twice
        {"name": "Extra", "person_ids": [1, 2], "color": "red"},
    ]
    for b in bad:
        assert client.post(url(client), json=b).status_code == 400, b
    assert count(db_path) == (0, 0)


def test_writes_need_a_member(client, db_path):
    response = client.post(url(client), json=body(client, "Usual", "Alex", "Blair"),
                           headers=as_(client, "Bob"))
    assert response.status_code == 403
    saved = client.post(url(client), json=body(client, "Usual", "Alex", "Blair")).get_json()
    gid = group_id(client, "Sushi crew")
    refused = client.delete(f"/api/saved-splits/{saved['id']}?group_id={gid}",
                            headers=as_(client, "Bob"))
    assert refused.status_code == 403
    assert count(db_path) == (1, 2)


def test_delete_and_repeat(client, db_path):
    gid = group_id(client, "Sushi crew")
    saved = client.post(url(client), json=body(client, "Usual", "Alex", "Blair")).get_json()
    assert client.delete(f"/api/saved-splits/{saved['id']}?group_id={gid}").status_code == 200
    assert count(db_path) == (0, 0)
    again = client.delete(f"/api/saved-splits/{saved['id']}?group_id={gid}")
    assert again.status_code == 200
    assert client.get(url(client)).get_json() == []
    assert client.delete(f"/api/saved-splits/{saved['id']}").status_code == 404


def test_delete_through_the_wrong_group_is_refused(client, db_path):
    saved = client.post(url(client), json=body(client, "Usual", "Alex", "Blair")).get_json()
    pizza = group_id(client, "Pizza night")
    assert client.delete(f"/api/saved-splits/{saved['id']}?group_id={pizza}").status_code == 404
    assert count(db_path) == (1, 2)
