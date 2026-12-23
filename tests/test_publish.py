import unittest
from unittest.mock import patch
import publish


class Publish(unittest.TestCase):
    @patch("publish.api")
    def test_preview_local(self, api):
        publish.publish("tester")
        api.assert_not_called()

    @patch("publish.api")
    def test_account_mismatch(self, api):
        api.return_value = {"login":"other"}
        with self.assertRaises(SystemExit):
            publish.publish("tester", True)
        self.assertEqual(api.call_count, 1)

    @patch("publish.api")
    def test_name_collision(self, api):
        api.side_effect = [{"login":"tester"}, {"fork": False}]
        with self.assertRaises(SystemExit):
            publish.publish("tester", True)
        self.assertEqual(api.call_count, 2)

    @patch("publish.time.sleep")
    @patch("publish.api")
    def test_fork_and_new_ref(self, api, sleep):
        repo = dict(full_name="tester/gflow-cli", permissions={"push":True}, size=12,
                    fork=True, parent={"full_name":publish.UPSTREAM})
        api.side_effect = [{"login":"tester"}, None, {}, repo, None, {"object":{"sha":"base"}},
                           {"sha":"tree"}, {"sha":"commit"}, {}, {"object":{"sha":"commit"}}]
        publish.publish("tester", True)
        calls = api.call_args_list
        self.assertEqual(calls[2].args[0],"repos/ffroliva/gflow-cli/forks")
        tree = calls[6].args[1]
        self.assertEqual({f["path"] for f in tree["tree"]}, set(publish.FILES))
        self.assertNotIn("base_tree", tree)
        self.assertEqual(calls[8].args[1],{"ref":"refs/heads/handu-flow-ui","sha":"commit"})
