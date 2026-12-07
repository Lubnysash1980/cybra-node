import unittest
from modules.smart_dump.map_guard import Component, Task, plan

class MapGuardTests(unittest.TestCase):
    def setUp(self):
        self.components = {
            "core": Component(0, frozenset({"test"})),
            "worker": Component(2, frozenset({"test"}), "core"),
            "service": Component(3, frozenset({"test"}), "core"),
        }
        self.grants = {
            "a": {("core", "test")},
            "b": {("worker", "test")},
            "c": {("service", "test")},
        }
    def test_inheritance_and_wait(self):
        tasks = {"top": Task("core","test","a",("low",)),
                 "low": Task("worker","test","b")}
        result = plan(self.components,tasks,self.grants)
        self.assertEqual(result["priority"]["low"],0)
        self.assertEqual(result["ready"],["low"])
        self.assertEqual(result["blocked"]["top"],"waiting_dependency")
        self.assertEqual(plan(self.components,tasks,self.grants,completed=["low"])["ready"],["top"])
    def test_grants_not_inherited(self):
        tasks = {"top": Task("core","test","b")}
        self.assertEqual(plan(self.components,tasks,self.grants)["blocked"]["top"],"permission_denied")
    def test_independent(self):
        tasks = {"x": Task("worker","test","b"),
                 "y": Task("service","test","c")}
        self.assertEqual(plan(self.components,tasks,self.grants)["ready"],["x","y"])
    def test_conflict(self):
        tasks = {"x": Task("worker","test","b",resources=("file",)),
                 "y": Task("service","test","c",resources=("file",))}
        result = plan(self.components,tasks,self.grants)
        self.assertEqual(result["ready"],["x"])
        self.assertEqual(result["blocked"]["y"],"resource_busy")
    def test_cycle_isolated(self):
        tasks = {"x": Task("core","test","a",("y",)),
                 "y": Task("worker","test","b",("x",)),
                 "z": Task("service","test","c")}
        result = plan(self.components,tasks,self.grants)
        self.assertEqual(result["ready"],["z"])
        self.assertEqual(result["blocked"]["x"],"cyclic_or_blocked_dependency")
    def test_unknown_component(self):
        self.assertEqual(plan(self.components,{"x":Task("missing","test","a")},self.grants)["blocked"]["x"],"unknown_component")
    def test_unknown_dependency(self):
        self.assertEqual(plan(self.components,{"x":Task("core","test","a",("missing",))},self.grants)["blocked"]["x"],"unknown_dependency")
    def test_hierarchy(self):
        self.components["service"] = Component(3,frozenset({"test"}),"service")
        self.assertEqual(plan(self.components,{"x":Task("service","test","c")},self.grants)["blocked"]["x"],"invalid_hierarchy")
if __name__ == "__main__":
    unittest.main()
