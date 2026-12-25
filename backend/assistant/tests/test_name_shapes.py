"""How a typed name is read: answered only when the record holds each word
typed, otherwise offered. The model is never sent the recorded full name."""
from unittest.mock import patch

from rest_framework.test import APITestCase

from accounts.models import Role
from assistant import redact, services
from assistant.models import AssistantSetting

from .test_redact import ASK, Request, child, person


class NameShapesTest(APITestCase):
    def setUp(self):
        self.sw = person("sw@racco1.gov.ph", Role.STAFF)
        child("Genoveva", "Ulep", sw=self.sw)
        child("Ana", "Reyes", sw=self.sw, middle="Santos")
        cfg = AssistantSetting.load()
        cfg.enabled = True
        cfg.save()
        self.client.force_authenticate(self.sw)

    def check(self, want, *questions):
        for question in questions:
            with self.subTest(question):
                sent = []

                def choose(_client, masked, *args, **kwargs):
                    sent.append(masked)
                    return "get_child_summary", {"name": "CHILD"}

                with patch.object(services.OllamaClient, "choose_tool", choose):
                    data = self.client.post(ASK, {"question": question},
                                            format="json").data
                result = data["result"]
                got = "near" if result.get("near") else result["match"]
                self.assertEqual(want, got, (sent, data))
                # The recorded name never leaves, and what stayed in the text
                # goes back with the name once.
                for full in ("genoveva ulep", "ana reyes"):
                    self.assertNotIn(full, sent[0].lower())
                if want == "near":
                    said = result["name"].lower().split()
                    self.assertEqual(len(said), len(set(said)), result["name"])

    def test_an_initial_where_the_first_name_goes(self):
        self.check("near", "Tell me about K. Ulep", "tell me about k. ulep",
                   "K. Ulep", "How is K Ulep", "Tell me about K. Reyes")
        self.check("one", "Tell me about G. Ulep", "g. ulep", "G Ulep",
                   "Tell me about S. Reyes", "Can I see Ulep", "What's Ulep's status?")

    def test_kay_after_an_english_preposition_is_a_first_name(self):
        self.check("near", "tell me about kay ulep", "status of kay ulep")
        self.check("one", "kumusta kay ulep", "balita kay ulep")

    def test_baby_boy_girl_as_a_name(self):
        self.check("near", "Tell me about Baby Ulep", "Kumusta si Boy Ulep",
                   "tell me about baby ulep", "kumusta si girl ulep")
        self.check("one", "Tell me about the baby girl Ulep", "is baby ulep ok",
                   "What about the girl Ulep")

    def test_a_word_before_a_full_name(self):
        self.check("near", "tell me about kim genoveva ulep",
                   "kim genoveva ulep status", "Kim Genoveva Ulep")
        self.check("one", *(f"{verb} genoveva ulep" for verb in (
            "discuss", "describe", "explain", "brief", "share", "pull up", "bring up",
            "display", "send", "recap", "review", "analyze", "background", "profile",
            "kwento", "balita", "wat abt", "need", "quick", "assess", "schedule",
            "open", "status")))

    def test_a_lower_case_name_asked_after(self):
        self.check("near", "kumusta kim genoveva ulep",
                   "how is kim genoveva ulep", "how's kim genoveva ulep",
                   "who is kim genoveva ulep", "hello po, kamusta kim genoveva ulep")
        self.check("one", "kumusta genoveva ulep", "how is genoveva ulep",
                   "kumusta naman genoveva ulep", "how is poor genoveva ulep",
                   *(f"{opening} genoveva ulep" for opening in (
                       "kumusta yata", "kumusta na po", "kumusta ang lagay ni",
                       "who is handling", "who is assigned to", "who is seeing",
                       "how is our", "kumusta po si", "how is the case of")))

    def test_a_pet_name_that_is_also_a_name_is_somebody_else(self):
        self.check("near", "tell me about Tito Reyes", "how is tito reyes",
                   "Tell me about Inday Ulep", "Kumusta si Neneng Ulep",
                   "Tell me about Nene Reyes", "Tell me about Kaya Ulep",
                   "Tell me about Lola Ulep", "Kumusta si Totoy Reyes",
                   "Tell me about Tita Reyes", "Tell me about Sweet Ulep",
                   "Tell me about Master Ulep", "Tell me about Bebe Reyes",
                   "Tell me about Tito Genoveva Ulep",
                   "tell me about tito genoveva ulep", "Tito Ana Santos Reyes")

    def test_more_ways_of_asking_after_somebody(self):
        self.check("near", *(f"{opening} kim genoveva ulep" for opening in (
            "kumusta na", "kumusta po", "kumusta na po", "kumusta naman",
            "kamusta na", "kmusta", "hows", "how was", "good pm po kumusta",
            "good day kumusta", "magandang umaga kumusta")),
            # Ends like a verb, and is a name.
            "how is alfred genoveva ulep", "how is mohamed genoveva ulep")
        self.check("one", *(f"kumusta {word} genoveva ulep" for word in (
            "itong", "tong", "aking", "ating", "pong", "nmn", "bagong",
            "bunsong", "makulit", "bebe", "tito", "sitwasyon")),
            *(f"how is {word} genoveva ulep" for word in (
                "resident", "transferee", "adoptee", "newcomer", "sick", "shy",
                "happy", "lovely", "precious", "dearest", "therapy")),
            "kumusta naman si genoveva ulep")

    def test_the_word_after_a_name_is_not_part_of_it(self):
        self.check("one", *(f"tell me about genoveva ulep {word}" for word in (
            "before", "after", "later", "mamaya", "maya", "bago", "noong",
            "nung", "say", "soon")))

    def test_a_name_that_is_also_an_ordinary_word(self):
        self.check("one", "what did ulep say", "genoveva ulep maya",
                   "genoveva ulep bago ang session", "ulep later")
        for first, last in (("Pedro", "Say"), ("Liza", "Soon"), ("Marco", "Bago")):
            child(first, last, sw=self.sw)
        self.check("near", "Tell me about Reyes, Maya", "Tell me about Ulep, Maya",
                   "Tell me about Reyes Maya", "Kumusta si Reyes, Maya",
                   "Can you open Reyes, Maya", "status reyes, maya",
                   "how is reyes maya", "tell me about ulep maya",
                   "Tell me about Genoveva Ulep Say", "Status of Ana Reyes Bago",
                   "Sino si Genoveva Ulep Bago",
                   "Tell me about Genoveva Ulep Soon")

    def test_an_underscore_before_another_name_is_not_hers(self):
        self.check("none", "tell me about ulep_kim")

    def test_an_everyday_noun_before_a_full_name(self):
        self.check("one", *(f"how is {word} genoveva ulep" for word in (
            "school", "grades", "pasok", "court", "hearing", "health", "mood",
            "behavior", "placement", "adoption", "papers", "attendance",
            "toddler", "guardian", "mother", "lawyer")),
            "kumusta kalusugan genoveva ulep", "kumusta pakiramdam genoveva ulep",
            "kumusta sila genoveva ulep", "kumusta nanay genoveva ulep")
        self.check("near", "how is kim ana reyes", "who is ken genoveva ulep",
                   "how is joan ana reyes")

    def test_an_underscore_does_not_hide_a_name(self):
        for question in ("kumusta genoveva_ulep", "kumusta_genoveva_ulep",
                         "Ana_Santos_Reyes status"):
            with self.subTest(question):
                request = Request(self.sw)
                masked, mapping = redact.mask(question, request)
                for part in ("genoveva", "ulep", "ana", "santos", "reyes"):
                    self.assertNotIn(part, masked.lower())
                self.assertEqual(1, len(mapping), masked)
        self.check("one", "kumusta genoveva_ulep", "genoveva_ulep")

    def test_a_whole_middle_word_the_record_does_not_have(self):
        self.check("near", "Tell me about Genoveva Zamora Ulep",
                   "genoveva zamora ulep", "Tell me about Ana Zamora Reyes")
        self.check("one", "Tell me about Genoveva Z. Ulep", "genoveva z ulep",
                   "Tell me about Ana Santos Reyes", "Ana S. Reyes")

    def test_an_ordinary_word_before_a_full_name(self):
        self.check("one", *(f"{word} genoveva ulep" for word in (
            "hanap", "Hanap", "pakihanap", "gusto ko makita", "search", "lookup",
            "assessment", "pre-assessment", "full name", "social worker", "kmusta",
            "kumusta yata", "sumary", "summry", "c", "C", "kumusta c",
            "who handles", "when am i meeting", "teenager", "both")),
            "Will Genoveva Ulep attend?",
            "will genoveva ulep come today", "tell me abot genoveva ulep",
            "tell me about ma'am genoveva ulep", "kumusta si ate genoveva ulep",
            "kumusta si baby genoveva ulep", "tell me about kay genoveva ulep",
            "how is little genoveva ulep", "C Ulep", "Kumusta C Ulep")

    def test_a_capital_pet_word_or_kay_opening_the_question(self):
        self.check("near", "Baby Ulep", "Boy Ulep", "Baby Reyes status",
                   "Kay Reyes status", "Kay Ana Reyes", "tell me about baby boy ulep",
                   "tell me about KAY ulep", "status of KAY ULEP",
                   "TELL ME ABOUT KAY ULEP")

    def test_an_initial_typed_without_a_space(self):
        for question in ("tell me about k.ulep", "K.Ulep"):
            with self.subTest(question):
                def echo(_client, masked, *args, **kwargs):
                    return "get_child_summary", {"name": masked.split()[-1]}

                with patch.object(services.OllamaClient, "choose_tool", echo):
                    result = self.client.post(
                        ASK, {"question": question}, format="json").data["result"]
                self.assertEqual(question.split()[-1].lower(), result["name"].lower())
                self.assertTrue(result.get("near"))

