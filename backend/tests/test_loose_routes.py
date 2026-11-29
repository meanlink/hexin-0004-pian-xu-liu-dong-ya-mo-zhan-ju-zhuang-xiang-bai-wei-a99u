import unittest
from contextlib import contextmanager
from unittest.mock import patch

from fastapi import HTTPException

from castfit import loose
from castfit.loose import ConfirmInput, LooseInput


CASTS = {
    "E-12": {"code": "E-12", "jaw": "L", "span_mm": 52, "depth_mm": 39,
             "crown_mm": 18, "heel_mm": 14, "title": "左弓拥挤示教"},
    "E-13": {"code": "E-13", "jaw": "L", "span_mm": 48, "depth_mm": 42,
             "crown_mm": 17, "heel_mm": 15, "title": "左弓旋转示教"},
    "E-14": {"code": "E-14", "jaw": "L", "span_mm": 53, "depth_mm": 41,
             "crown_mm": 21, "heel_mm": 13, "title": "左弓间隙复现"},
    "E-15": {"code": "E-15", "jaw": "L", "span_mm": 49, "depth_mm": 44,
             "crown_mm": 19, "heel_mm": 16, "title": "左弓基台模型"},
    "E-16": {"code": "E-16", "jaw": "L", "span_mm": 51, "depth_mm": 38,
             "crown_mm": 17, "heel_mm": 11, "title": "左弓扭转示教"},
    "E-23": {"code": "E-23", "jaw": "R", "span_mm": 51, "depth_mm": 45,
             "crown_mm": 18, "heel_mm": 12, "title": "右弓后牙功能"},
}


class FakeSession:
    def __init__(self, state):
        self.state = state

    def one(self, sql, params=()):
        sql = " ".join(sql.split())
        if sql.startswith("SELECT * FROM loose_finds WHERE code="):
            return self._find_code(params[0], lock="FOR UPDATE" in sql)
        if sql.startswith("SELECT code FROM loose_finds WHERE site="):
            site, cast = params
            for row in self.state["loose"].values():
                if (row["site"] == site and row["claimed_cast"] == cast
                        and row["state"] in ("claimed", "confirmed")):
                    return {"code": row["code"]}
            return None
        if sql.startswith("SELECT claimed_cast FROM loose_finds WHERE site="):
            site = params[0]
            return [{"claimed_cast": row["claimed_cast"]}
                    for row in self.state["loose"].values()
                    if row["site"] == site and row["state"] in ("claimed", "confirmed")]
        if sql.startswith("SELECT * FROM teaching_casts WHERE jaw="):
            return [dict(row) for row in CASTS.values() if row["jaw"] == params[0]]
        if sql.startswith("SELECT * FROM teaching_casts WHERE code="):
            return dict(CASTS[params[0]]) if params[0] in CASTS else None
        raise AssertionError("unexpected one(): " + sql)

    def all(self, sql, params=()):
        return self.one(sql, params)

    def execute(self, sql, params=()):
        sql = " ".join(sql.split())
        if sql.startswith("INSERT INTO loose_finds"):
            code = params[0]
            if code in self.state["loose"]:
                raise self.state["integrity"]
            row = dict(zip(loose.LOOSE_COLUMNS, params, strict=True))
            self._check_unique(row)
            self.state["loose"][code] = row
            return 1
        if sql.startswith("UPDATE loose_finds SET state='confirmed'"):
            cast_code, code = params
            row = self.state["loose"][code]
            for other in self.state["loose"].values():
                if (other["code"] != code and other["site"] == row["site"]
                        and other["claimed_cast"] == cast_code
                        and other["state"] in ("claimed", "confirmed")):
                    raise self.state["integrity"]
            row.update(state="confirmed", claimed_cast=cast_code, pending_reason=None)
            return 1
        if sql.startswith("UPDATE loose_finds SET state='withdrawn'"):
            row = self.state["loose"][params[0]]
            row.update(state="withdrawn", claimed_cast=None, pending_reason=None)
            return 1
        if sql.startswith("UPDATE loose_finds SET"):
            names = [part.split("=")[0].strip()
                     for part in sql.split("SET", 1)[1].split("WHERE")[0].split(",")
                     if "=" in part and "CURRENT_TIMESTAMP" not in part]
            values, code = params[:-1], params[-1]
            row = self.state["loose"][code]
            self._check_unique(dict(zip(names, values, strict=True)), ignore=code)
            row.update(zip(names, values, strict=True))
            return 1
        raise AssertionError("unexpected execute(): " + sql)

    def _find_code(self, code, lock):
        row = self.state["loose"].get(code)
        return dict(row) if row else None

    def _check_unique(self, row, ignore=None):
        if row.get("claimed_cast") is None or row.get("state") not in ("claimed", "confirmed"):
            return
        for other in self.state["loose"].values():
            if (other["code"] != ignore and other["site"] == row["site"]
                    and other["claimed_cast"] == row["claimed_cast"]
                    and other["state"] in ("claimed", "confirmed")):
                raise self.state["integrity"]


class IntegrityStub(Exception):
    pass


@contextmanager
def fake_tx(state):
    yield FakeSession(state)


def body(code, site="东城职校 14:30", jaw="L", **dims):
    defaults = {"span_mm": 52.2, "depth_mm": 39.1, "crown_mm": 18.0, "heel_mm": 14.1}
    defaults.update(dims)
    return LooseInput(code=code, site=site, jaw=jaw, **defaults)


class LooseRouteTests(unittest.TestCase):
    def setUp(self):
        self.state = {"loose": {}, "integrity": IntegrityStub()}
        patches = [
            patch("castfit.loose.tx", lambda: fake_tx(self.state)),
            patch("castfit.loose.MysqlIntegrityError", IntegrityStub),
            patch("castfit.loose.PgIntegrityError", IntegrityStub),
        ]
        for patcher in patches:
            patcher.start()
            self.addCleanup(patcher.stop)

    def test_register_auto_claims_and_retry_is_idempotent(self):
        first = loose.register_find(body("L-100"), user={"role": "operator"})
        self.assertEqual(first["state"], "claimed")
        self.assertEqual(first["claimed_cast"], "E-12")
        self.assertEqual(first["outcome"], "created")
        again = loose.register_find(body("L-100"), user={"role": "operator"})
        self.assertEqual(again["outcome"], "updated")
        self.assertEqual(len(self.state["loose"]), 1)

    def test_same_site_one_cast_only_even_for_two_finds(self):
        loose.register_find(body("L-100"), user={"role": "operator"})
        second = loose.register_find(body("L-101", span_mm=52.1), user={"role": "operator"})
        self.assertEqual(second["state"], "pending")
        self.assertIsNone(second["claimed_cast"])
        self.assertIn("核认", second["pending_reason"])
        owners = [r["claimed_cast"] for r in self.state["loose"].values()
                  if r["state"] == "claimed"]
        self.assertEqual(owners, ["E-12"])

    def test_same_cast_allowed_at_another_site(self):
        loose.register_find(body("L-100", site="东城职校 14:30"), user={"role": "operator"})
        other = loose.register_find(body("L-101", site="西城职校 10:00"),
                                    user={"role": "operator"})
        self.assertEqual(other["state"], "claimed")
        self.assertEqual(other["claimed_cast"], "E-12")

    def test_withdraw_frees_cast_and_retry_does_not_duplicate(self):
        loose.register_find(body("L-100"), user={"role": "operator"})
        withdrawn = loose.withdraw_find("L-100", user={"role": "admin"})
        self.assertEqual(withdrawn["state"], "withdrawn")
        self.assertIsNone(withdrawn["claimed_cast"])
        retried = loose.register_find(body("L-100"), user={"role": "operator"})
        self.assertEqual(retried["state"], "claimed")
        self.assertEqual(len(self.state["loose"]), 1)

    def test_withdrawn_retry_collides_with_new_owner(self):
        loose.register_find(body("L-100"), user={"role": "operator"})
        loose.withdraw_find("L-100", user={"role": "admin"})
        loose.register_find(body("L-200"), user={"role": "operator"})
        retried = loose.register_find(body("L-100"), user={"role": "operator"})
        self.assertEqual(retried["state"], "pending")
        self.assertIsNone(retried["claimed_cast"])

    def test_confirm_does_not_overwrite_existing_owner(self):
        loose.register_find(body("L-100"), user={"role": "operator"})
        collision = loose.register_find(body("L-101", span_mm=52.1),
                                        user={"role": "operator"})
        self.assertEqual(collision["state"], "pending")
        with self.assertRaises(HTTPException) as ctx:
            loose.confirm_find("L-101", ConfirmInput(cast_code="E-12"),
                               user={"role": "admin"})
        self.assertEqual(ctx.exception.status_code, 409)

    def test_confirm_after_withdraw_succeeds(self):
        loose.register_find(body("L-100"), user={"role": "operator"})
        loose.withdraw_find("L-100", user={"role": "admin"})
        reclaimed = loose.register_find(body("L-101", span_mm=52.1),
                                        user={"role": "operator"})
        self.assertEqual(reclaimed["state"], "claimed")
        confirmed = loose.confirm_find("L-101", ConfirmInput(cast_code="E-12"),
                                       user={"role": "admin"})
        self.assertEqual(confirmed["state"], "confirmed")
        self.assertEqual(confirmed["claimed_cast"], "E-12")

    def test_confirm_rejects_cross_jaw(self):
        loose.register_find(body("L-100"), user={"role": "operator"})
        with self.assertRaises(HTTPException) as ctx:
            loose.confirm_find("L-100", ConfirmInput(cast_code="E-23"),
                               user={"role": "admin"})
        self.assertEqual(ctx.exception.status_code, 409)

    def test_validation_requires_three_dimensions(self):
        with self.assertRaises(Exception):
            LooseInput(code="L-9", site="东城职校 14:30", jaw="L",
                       span_mm=52, depth_mm=39)


if __name__ == "__main__":
    unittest.main()
