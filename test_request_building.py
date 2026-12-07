"""Offline checks for requests built without an owner's saved captures."""

import importlib.util
import json
import sys
import types
import unittest
from pathlib import Path


COMPONENT = Path(__file__).parent / "custom_components" / "chery_arrizo8"
PACKAGE = "full_login_test_package"
package = types.ModuleType(PACKAGE)
package.__path__ = [str(COMPONENT)]
sys.modules[PACKAGE] = package


def load(name):
    spec = importlib.util.spec_from_file_location(f"{PACKAGE}.{name}", COMPONENT / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


const = load("const")
personal = load("personal")
signing = load("signing")
window_state = load("window_state")


class RequestBuildingTests(unittest.TestCase):
    def test_all_requests_derive_from_login_identity(self):
        vin = "L" + "A" * 16
        token = "header.payload.signature"
        requests = personal.requests_for_token(token, {
            personal.CONF_VIN: vin,
            personal.CONF_USER_ID: "user-from-login",
            personal.CONF_SUNROOF_TYPE: "1",
            personal.CONF_AIR_TYPE: "1",
        })
        self.assertEqual(requests[personal.CONF_VIN], vin)
        self.assertEqual(requests[personal.CONF_USER_ID], "user-from-login")
        self.assertEqual(set(requests[const.CONF_CONTROLS]), {
            "find_car", "unlock", "lock", "windows_open", "windows_vent",
            "windows_close", "engine_start", "sunroof_open",
            "sunroof_close", "sunroof_tilt", "air_on", "air_off",
        })
        engine = json.loads(json.loads(requests[const.CONF_CONTROLS]["engine_start"]["body"])["data"])
        self.assertEqual((engine["engineState"], engine["engineTime"]), ("1", 15))
        self.assertNotIn("trunk_close", requests[const.CONF_CONTROLS])
        self.assertNotIn("trunk_open", requests[const.CONF_CONTROLS])
        for request in (requests[const.CONF_CAPTURE], *requests[const.CONF_CONTROLS].values()):
            inner = json.loads(json.loads(request["body"])["data"])
            self.assertEqual(inner["vin"], vin)
            if request is requests[const.CONF_CAPTURE]:
                self.assertEqual(set(inner), {"vin"})
            else:
                self.assertEqual(inner["userId"], "user-from-login")
            self.assertEqual(request["headers"]["access_token"], token)
            self.assertEqual(request["headers"]["userId"], "user-from-login")
            signed = signing.sign_capture(request, personal.signing_key())
            envelope = json.loads(signed["body"])
            self.assertNotEqual(envelope["sign"], "pending")
            self.assertEqual(len(envelope["requestId"]), 32)
            self.assertEqual(len(signed["headers"]["nonce"]), 32)

    def test_no_old_capture_is_needed(self):
        self.assertFalse((COMPONENT / "private_templates.json").exists())
        request = personal.requests_for_token("a.b.c", {
            personal.CONF_VIN: "L" + "0" * 16,
            personal.CONF_USER_ID: "new-user",
        })
        self.assertNotIn("sunroof_open", request[const.CONF_CONTROLS])

    def test_air_temperature_is_signed_into_the_request(self):
        bundle = personal.requests_for_token("a.b.c", {
            personal.CONF_VIN: "L" + "0" * 16,
            personal.CONF_USER_ID: "new-user",
            personal.CONF_AIR_TYPE: "1",
        })
        base = bundle[const.CONF_CONTROLS]["air_on"]
        adjusted = personal.air_control_for_temperature(base, 24.5)
        inner = json.loads(json.loads(adjusted["body"])["data"])
        self.assertEqual(inner["airTemperature"], "24.5")
        self.assertEqual(inner["airTime"], "15")
        self.assertEqual(inner["airState"], 1)
        self.assertNotEqual(signing.sign_capture(base, personal.signing_key())["body"],
                            signing.sign_capture(adjusted, personal.signing_key())["body"])

    def test_window_switch_uses_all_four_reported_codes(self):
        closed = {key: "2" for key in window_state.WINDOW_KEYS}
        self.assertFalse(window_state.any_window_open(closed))
        self.assertTrue(window_state.any_window_open({**closed, "backRightWindowState": "1"}))
        self.assertIsNone(window_state.any_window_open({**closed, "backRightWindowState": None}))


if __name__ == "__main__":
    unittest.main()
