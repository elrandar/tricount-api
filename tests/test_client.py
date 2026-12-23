from tricount.client import Credentials, Member, Tricount, TricountAPI


class Response:
    def raise_for_status(self):
        pass


def test_linking_sends_everyones_current_name(monkeypatch):
    api = TricountAPI(Credentials("app", "key"))
    api.user_id, api._authenticated = 1, True
    alex, bob = Member(1, "a", "Alex"), Member(2, "b", "Bob")

    def trip(members):
        return Tricount(7, "u", "Trip", "", "EUR", "tABC", members, [])

    # Since the caller read the tricount, Alex was renamed and Chloé added.
    latest = trip([Member(1, "a", "Alexandre"), bob, Member(3, "c", "Chloé")])
    monkeypatch.setattr(api, "get_tricount_by_id", lambda id: latest)
    sent = {}
    monkeypatch.setattr(api.session, "put", lambda url, json: sent.update(json) or Response())

    api.link_to_member(trip([alex, bob]), bob)

    assert sent["membership_uuid_active"] == "b"
    names = {m["uuid"]: m["alias"]["name"] for m in sent["memberships"]}
    assert names == {"a": "Alexandre", "b": "Bob", "c": "Chloé"}
