"""ADN vocal des personnages et routeur de voix avec repli (aucun appel réseau, aucune synthèse)."""
import json
import time
import unittest
import urllib.error
from pathlib import Path

from helpers import SandboxCase
from video_kit import voice_dna as D
from video_kit.core import Paths

PROVIDERS = {
    "locale-pub": {"disponible": True, "languages": ["fr", "en"], "publishable": True,
                   "commercial_status": "CONDITIONAL", "local_or_remote": "local"},
    "locale-pub-2": {"disponible": True, "languages": ["fr"], "publishable": True,
                     "commercial_status": "VERIFIED", "local_or_remote": "local"},
    "maquette": {"disponible": True, "languages": ["fr"], "publishable": False,
                 "commercial_status": "RESTRICTED", "local_or_remote": "local"},
    "distante": {"disponible": True, "languages": ["fr"], "publishable": True,
                 "commercial_status": "CONDITIONAL", "local_or_remote": "remote"},
    "absente": {"disponible": False, "disponibilite_detail": "poids absents", "languages": ["fr"],
                "publishable": True, "commercial_status": "VERIFIED", "local_or_remote": "local"},
    "anglais": {"disponible": True, "languages": ["en"], "publishable": True,
                "commercial_status": "VERIFIED", "local_or_remote": "local"},
}


def info(pid):
    return {"provider_id": pid, **PROVIDERS[pid]}


def dna(pref, *alts, **kw):
    return D.new_dna("narrateur", "Narrateur", "fr", "voix grave, posée", pref, alternatives=list(alts), **kw)


class DNATests(SandboxCase):
    def test_validation_rejects_bad_dna(self):
        self.assertIn("champ manquant : description", D.validate({"schema": D.SCHEMA, "id": "x", "nom": "X",
                                                                   "langue": "fr", "fournisseur": {"provider_id": "a"}}))
        with self.assertRaises(D.VoiceDNAError):
            D.new_dna("Mauvais Id", "X", "fr", "d", {"provider_id": "a"})
        with self.assertRaises(D.VoiceDNAError):
            D.new_dna("x", "X", "fr", "d", {"provider_id": "a"}, vitesse=3)
        errs = D.validate({**dna({"provider_id": "locale-pub"}), "fournisseur": {"provider_id": "a", "clone": True}})
        self.assertTrue(any("consentement" in e for e in errs), errs)
        ok = dna({"provider_id": "locale-pub", "clone": True, "voix_synthetique": True})
        self.assertEqual(D.validate(ok), [], "clone d'une voix synthétique conçue : pas de consentement requis")

    def test_fingerprint_is_identity_not_delivery(self):
        a = {"provider_id": "p", "modele": "m1", "voix": "v", "reference_sha256": "r"}
        self.assertEqual(D.identity_fingerprint(a), D.identity_fingerprint({**a, "vitesse": 1.3}))
        for k, v in (("modele", "m2"), ("voix", "w"), ("reference_sha256", "s"), ("provider_id", "q")):
            self.assertNotEqual(D.identity_fingerprint(a), D.identity_fingerprint({**a, k: v}), k)

    def test_save_load_and_validation_needs_a_listener(self):
        d = dna({"provider_id": "locale-pub", "voix": "v1"})
        with self.assertRaises(D.VoiceDNAError):
            D.mark_validated(d, "ech.wav", "abc", "  ")
        v = D.mark_validated(d, "ech.wav", "abc", "Imran")
        self.assertEqual(v["statut"], "valide")
        self.assertEqual(v["empreinte_validee"], D.identity_fingerprint(d["fournisseur"]))
        folder = self.tmp / "projet" / "voix"
        D.save(v, folder)
        self.assertEqual(D.load_cast(folder)["narrateur"]["empreinte_validee"], v["empreinte_validee"])


class RouterTests(SandboxCase):
    def setUp(self):
        super().setUp()
        self.paths = Paths()

    def route(self, d, usage, **kw):
        return D.route(d, usage, paths=self.paths, provider_info=info, **kw)

    def test_mockup_falls_back_automatically_and_says_why(self):
        d = dna({"provider_id": "absente", "voix": "x"}, {"provider_id": "maquette", "voix": "y"})
        r = self.route(d, "maquette")
        self.assertEqual(r["statut"], "REPLI_AUTOMATIQUE")
        self.assertEqual(r["choix"]["provider_id"], "maquette")
        self.assertEqual(r["rejets"][0]["code"], "modele_absent")

    def test_publication_never_swaps_validated_voice_silently(self):
        d = D.mark_validated(dna({"provider_id": "absente", "voix": "x"},
                                 {"provider_id": "locale-pub-2", "voix": "autre"}), "e.wav", "h", "Imran")
        r = self.route(d, "publication")
        self.assertEqual(r["statut"], "VALIDATION_REQUISE")
        self.assertEqual(r["choix"]["provider_id"], "locale-pub-2")
        self.assertNotEqual(r["choix"]["empreinte"], r["empreinte_validee"])

    def test_publication_ok_with_validated_voice_and_refuses_mockup_voice(self):
        d = D.mark_validated(dna({"provider_id": "locale-pub", "voix": "x"}), "e.wav", "h", "Imran")
        self.assertEqual(self.route(d, "publication")["statut"], "OK")
        m = dna({"provider_id": "maquette", "voix": "y"})
        r = self.route(m, "publication")
        self.assertEqual(r["statut"], "AUCUNE_VOIX")
        self.assertEqual(r["rejets"][0]["code"], "licence_incompatible")
        self.assertEqual(self.route(m, "maquette")["statut"], "OK")

    def test_blocked_account_is_remembered_then_cleared(self):
        d = dna({"provider_id": "distante", "voix": "x"}, {"provider_id": "locale-pub", "voix": "y"})
        e = D.record_failure("distante", RuntimeError("subscription status past_due: failed payment"), self.paths)
        self.assertEqual(e["code"], "compte_bloque")
        r = self.route(d, "maquette", confirme_distant=True)
        self.assertEqual(r["rejets"][0]["code"], "compte_bloque")
        self.assertEqual(r["choix"]["provider_id"], "locale-pub")
        self.assertTrue(D.clear_failure("distante", self.paths))
        self.assertEqual(self.route(d, "maquette", confirme_distant=True)["statut"], "OK")

    def test_observed_failure_expires(self):
        D.record_failure("distante", "quota exceeded", self.paths)
        self.assertIsNotNone(D.observed_failure("distante", self.paths))
        self.assertIsNone(D.observed_failure("distante", self.paths, now=time.time() + D.ETAT_TTL_S + 1))

    def test_remote_needs_confirmation_and_budget(self):
        d = dna({"provider_id": "distante", "voix": "x", "cout_estime_eur": 2.0}, {"provider_id": "locale-pub"})
        self.assertIn("accord", self.route(d, "maquette", budget_restant=10)["rejets"][0]["detail"])
        r = self.route(d, "maquette", budget_restant=1.0, confirme_distant=True)
        self.assertEqual(r["rejets"][0]["code"], "budget_insuffisant")
        self.assertEqual(self.route(d, "maquette", budget_restant=5.0, confirme_distant=True)["statut"], "OK")

    def test_language_and_consent_checks(self):
        d = dna({"provider_id": "anglais", "voix": "x"})
        self.assertEqual(self.route(d, "maquette")["rejets"][0]["code"], "langue_non_supportee")
        d2 = dna({"provider_id": "locale-pub", "clone": True, "voix_synthetique": True},
                 consentement={"preuve": "contrat.pdf"})
        self.assertEqual(self.route(d2, "publication")["statut"], "VALIDATION_REQUISE", "jamais validée")

    def test_router_refuses_real_clone_without_consent(self):
        d = dna({"provider_id": "locale-pub"})
        d["alternatives"] = [{"provider_id": "locale-pub-2", "clone": True}]
        with self.assertRaises(D.VoiceDNAError):
            self.route(d, "maquette")

    def test_classify_failure(self):
        cases = {
            "compte_bloque": "Your subscription has a failed or incomplete payment",
            "credit_epuise": "quota_exceeded: character limit reached",
            "budget_insuffisant": "VoicePermissionError: budget insuffisant",
            "langue_non_supportee": "language 'fr' not supported",
        }
        for code, msg in cases.items():
            self.assertEqual(D.classify_failure(msg), code, msg)
        self.assertEqual(D.classify_failure(urllib.error.URLError("timed out")), "erreur_reseau")
        self.assertEqual(D.classify_failure(FileNotFoundError("model.onnx")), "modele_absent")
        self.assertEqual(D.classify_failure("HTTP 503"), "fournisseur_indisponible")

    def test_line_cache_key_follows_text_voice_speed_lexicon(self):
        c = {"provider_id": "p", "voix": "v"}
        k = D.line_cache_key("Bonjour.", c)
        self.assertEqual(k, D.line_cache_key("Bonjour.", dict(c)))
        for other in (D.line_cache_key("Bonsoir.", c), D.line_cache_key("Bonjour.", {**c, "voix": "w"}),
                      D.line_cache_key("Bonjour.", c, 1.1), D.line_cache_key("Bonjour.", c, 1.0, {"GIF": "jif"})):
            self.assertNotEqual(k, other)
        lines = [{"id": "s1", "cle_voix": k}, {"id": "s2", "cle_voix": "ancienne"}]
        self.assertEqual(D.stale_lines(lines, {"s1": k, "s2": k}), ["s2"])


class CliTests(SandboxCase):
    def run_cli(self, *args):
        import io
        from contextlib import redirect_stdout
        from video_kit.cli import main
        out = io.StringIO()
        with redirect_stdout(out):
            rc = main(list(args))
        return rc, out.getvalue()

    def test_adn_choisir_echec(self):
        folder = self.tmp / "voix"
        d = D.new_dna("narrateur", "N", "fr", "posée", {"provider_id": "elevenlabs", "voix": "abc"},
                      alternatives=[{"provider_id": "say", "voix": "Thomas"}])
        D.save(d, folder)
        (folder / "casse.json").write_text(json.dumps({"schema": D.SCHEMA}), encoding="utf-8")
        rc, out = self.run_cli("voix", "adn", str(folder))
        self.assertEqual(rc, 1)
        self.assertIn("✓ narrateur.json", out)
        rc, out = self.run_cli("voix", "echec", "elevenlabs", "--message", "failed or incomplete payment")
        self.assertIn("compte_bloque", out)
        rc, out = self.run_cli("voix", "choisir", str(folder / "narrateur.json"), "--usage", "publication", "--json")
        res = json.loads(out)
        self.assertEqual(res["rejets"][0]["code"], "compte_bloque")
        self.assertNotEqual(res["statut"], "OK", "say n'est jamais retenue pour publier")
        self.assertIn(rc, (1, 3))
        self.run_cli("voix", "echec", "elevenlabs", "--effacer")
        self.assertIsNone(D.observed_failure("elevenlabs", Paths()))


if __name__ == "__main__":
    unittest.main()
