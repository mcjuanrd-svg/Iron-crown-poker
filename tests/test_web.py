"""Pruebas de integración: servidor HTTP real + base de datos temporal + motor real."""
import json
import os
import tempfile
import threading
import unittest
import urllib.error
import urllib.request

from poker_ai.web.server import serve


class WebTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp()
        cls.app, cls.server = serve(os.path.join(cls.tmp, "poker.db"), port=0)
        cls.base = f"http://127.0.0.1:{cls.server.server_address[1]}"
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()

    def call(self, path, body=None, method=None, expect=200):
        data = json.dumps(body).encode() if body is not None else None
        req = urllib.request.Request(self.base + path, data=data, method=method or ("POST" if data else "GET"),
                                     headers={"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=120) as res:
                status, payload = res.status, res.read()
        except urllib.error.HTTPError as err:
            status, payload = err.code, err.read()
        self.assertEqual(status, expect, payload[:300])
        return json.loads(payload) if payload[:1] in (b"{", b"[") else payload.decode()

    def wait_job(self, job_id):
        job = self.app.jobs.wait(timeout=300)
        self.assertEqual(job["id"], job_id)
        self.assertEqual(job["status"], "done", job.get("error"))
        return self.call("/api/job")["result"]

    def test_1_static_dashboard(self):
        html = self.call("/")
        for section in ("Panel principal", "Entrenador", "Cerebro", "Simulador", "Memoria",
                        "Estadísticas", "Propuestas de mejora", "Historial"):
            self.assertIn(section, html)
        self.assertIn("lineChart", self.call("/charts.js"))
        self.call("/../server.py", expect=404)  # no sale de la carpeta estática

    def test_2_trainer_flow(self):
        r = self.call("/api/teach", {"text": "Cuando tenga una pareja de ases quiero que juegues agresivamente."})
        self.assertEqual(r["status"], "saved")
        rule_id = r["rule"]["id"]
        self.assertEqual(self.call("/api/teach", {"text": "Juega bien"})["status"], "ambiguous")
        self.assertEqual(self.call("/api/teach", {"text": "Con pareja de ases sé conservador"})["status"], "conflict")
        self.call("/api/teach", {"text": ""}, expect=400)
        rules = self.call("/api/rules")["rules"]
        self.assertEqual([x["id"] for x in rules], [rule_id])
        self.assertEqual(self.call(f"/api/rules/{rule_id}", {"priority": 8})["priority"], 8)
        self.call(f"/api/rules/{rule_id}", {"priority": 99}, expect=400)
        self.call("/api/rules/9999", {"priority": 3}, expect=404)
        self.call("/api/policy", {"policy": "priority"})
        self.call("/api/policy", {"policy": "x"}, expect=400)
        mem = self.call("/api/memory")
        self.assertEqual(len(mem["instructions"]), 3)  # la memoria guarda también las no guardadas

    def test_3_brain_analysis_is_persisted(self):
        d = self.call("/api/analyze", {"hole": "As Ks", "position": "CO", "players": 3, "pot": 150,
                                       "to_call": 50, "stack": 1000, "history": "raise, call", "iterations": 500})
        self.assertIn(d["best"]["action"], {"FOLD", "CALL", "RAISE", "ALL_IN"})
        self.assertAlmostEqual(d["pot_odds"], 0.25)
        self.assertTrue(0 < d["equity"] < 1)
        self.assertIn("EXPLICACIÓN", d["report"])
        flop = self.call("/api/analyze", {"hole": "Ah 9h", "board": "Kh 5h 2c", "pot": 100, "to_call": 50,
                                          "stack": 1000, "iterations": 300})
        self.assertEqual(flop["outs"]["flush"], 9)
        self.call("/api/analyze", {"hole": "As As"}, expect=400)
        self.call(f"/api/decisions/{d['decision_id']}/error", {"note": "demasiado pasivo"})
        self.call("/api/decisions/9999/error", {}, expect=404)
        stats = self.call("/api/stats")
        self.assertTrue(any(e["source"] == "trainer" for e in stats["errors"]))
        mem = self.call("/api/memory?mode=analysis")
        self.assertGreaterEqual(len(mem["hands"]), 2)
        hand = self.call(f"/api/hands/{d['hand_id']}")
        self.assertEqual(hand["decisions"][0]["action"], d["best"]["action"].lower())

    def test_4_simulation_history_and_stats(self):
        job = self.call("/api/simulate", {"players": 4, "hands": 25, "opponents": ["conservador", "farolero"],
                                          "iterations": 40})["job"]
        self.call("/api/simulate", {"players": 4, "hands": 5}, expect=409)  # un trabajo a la vez
        r = self.wait_job(job)
        self.assertEqual([p["manos"] for p in r["players"]], [25] * 4)
        self.assertAlmostEqual(sum(p["fichas"] for p in r["players"]), 0)
        self.call("/api/simulate", {"players": 12}, expect=400)
        self.call("/api/simulate", {"opponents": ["tiburón"]}, expect=400)
        sims = self.call("/api/memory?mode=simulation")["hands"]
        self.assertEqual(len(sims), 25)
        hand = self.call(f"/api/hands/{sims[0]['id']}")
        self.assertEqual(len(hand["replay"]["names"]), 4)
        self.assertIn("Resultado", hand["history"])
        stats = self.call("/api/stats")
        self.assertEqual(stats["evolution"][-1]["hand"], 25)
        self.assertTrue(stats["by_position"])
        o = self.call("/api/overview")
        self.assertEqual(o["simulated_hands"], 25)

    def test_5_training_and_proposals(self):
        self.call("/api/teach", {"text": "Si estoy en el botón, siempre retírate", "priority": 5})
        job = self.call("/api/train", {"hands": 300, "deals": 20})["job"]
        r = self.wait_job(job)
        self.assertIn("motor + reglas", r["evaluation"])
        o = self.call("/api/overview")
        self.assertEqual(o["training_hands"], 300)
        self.assertGreater(o["q_states"], 0)
        props = self.call("/api/proposals")
        bad = [p for p in props["pending"] if "retírate" in p["current"] or "FOLD" in p["current"]]
        self.assertTrue(bad, props)
        pid = bad[0]["id"]
        self.call(f"/api/proposals/{pid}/accept", {})
        self.call(f"/api/proposals/{pid}/accept", {}, expect=400)
        self.assertIn(pid, [p["id"] for p in self.call("/api/proposals")["accepted"]])
        rule = next(x for x in self.call("/api/rules")["rules"] if x["id"] == bad[0]["rule_id"])
        self.assertFalse(rule["active"])  # solo cambió porque el entrenador aceptó

    def test_5b_training_at_full_table(self):
        job = self.call("/api/train", {"hands": 300, "deals": 20, "players": 6})["job"]
        r = self.wait_job(job)
        self.assertEqual(r["players"], 6)
        self.assertEqual(list(r["evaluation"]["motor + reglas"]), ["mesa de 6"])
        self.call("/api/train", {"players": 10}, expect=400)

    def test_6_unknown_route(self):
        self.call("/api/nada", expect=404)


if __name__ == "__main__":
    unittest.main()
