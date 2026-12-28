import unittest

from sqlalchemy.ext.asyncio import create_async_engine, async_sessionmaker
from sqlmodel import SQLModel, select
from sqlmodel.ext.asyncio.session import AsyncSession

from app.db.models import (
    DifficultyLevel,
    Exam,
    LanguageCode,
    Question,
    QuestionExplanation,
    QuestionHierarchyLink,
    QuestionOption,
    QuestionStatus,
    QuestionTranslation,
    Subject,
    Subtopic,
    Topic,
)
from app.db.models.hierarchy import SyllabusVersion
from app.db.models.passage import Passage
from app.db.models.knowledge import (
    KnowledgeAlias,
    KnowledgeConcept,
    KnowledgeEntity,
    KnowledgeRelationship,
    QuestionConcept,
    QuestionEntity,
    QuestionRelationship,
)
from app.knowledge.enrichment_service import KnowledgeEnrichmentService
from app.knowledge.normalize import canonical_provision_name, normalize_key, provision_parent
from app.knowledge.resolver import KnowledgeResolver, seed_masters
from app.knowledge.similarity import SimilarityService
from app.pipeline.knowledge_tags import extract_knowledge_tags, knowledge_tags_from_record
from app.pipeline.regex_question_parser import parse_question_block


class TestNormalizeAndTags(unittest.TestCase):
    def test_spelling_variants_share_a_key(self):
        self.assertEqual(
            {normalize_key(s) for s in ("Article 15", "Art. 15", "Art 15", "Article fifteen", "article  15")},
            {"article 15"},
        )
        self.assertEqual(
            {normalize_key(s) for s in ("GoI Act 1935", "Government of India Act, 1935", "GOI Act 1935")},
            {"government of india act 1935"},
        )
        self.assertEqual(canonical_provision_name("Art.15 (4)"), "Article 15(4)")
        self.assertEqual(provision_parent("Article 15(4)(a)"), "Article 15(4)")
        self.assertIsNone(provision_parent("Article 15"))

    def test_authored_tags_are_parsed_and_removed(self):
        text = (
            "Q9. [Subject: Polity] [Microtheme: Fundamental Rights] [Nano Theme: Right to Equality] [Difficulty: Moderate]\n"
            "[Concepts: Right to Equality; Reservation]\n"
            "[Entities: Article 15, Article 15(4), Government of India Act, 1935]\n"
            "[Relationships: Article 15 -> Right to Equality;\n"
            " Article 15(4) -(provides_for)-> Special Provisions for SEBC/SC/ST; Suba → Sarkar; not a relation]\n"
            "Which of the following is correct?"
        )
        cleaned, tags = extract_knowledge_tags(text)
        self.assertNotIn("Concepts", cleaned)
        self.assertNotIn("Relationships", cleaned)
        self.assertIn("Which of the following is correct?", cleaned)
        self.assertEqual(tags["concepts"], ["Right to Equality", "Reservation"])
        self.assertEqual(tags["entities"], ["Article 15", "Article 15(4)", "Government of India Act, 1935"])
        self.assertEqual(
            tags["relationships"],
            [
                {"source": "Article 15", "relation": "", "target": "Right to Equality"},
                {"source": "Article 15(4)", "relation": "provides_for", "target": "Special Provisions for SEBC/SC/ST"},
                {"source": "Suba", "relation": "", "target": "Sarkar"},
            ],
        )
        self.assertEqual(tags["issues"], ["UNPARSED_RELATIONSHIP: not a relation"])

    def test_ocr_line_wraps_inside_tags(self):
        """Seen on a real OCR run: long tag lines wrap mid-item and mid-header."""
        text = (
            "Q6. [Subject: Polity] [Microtheme: Fundamental Rights] [Nano Theme: Right to Equality] [Difficulty:\n"
            "Moderate]\n"
            "[Relationships: Cripps Mission -(resulted_in)-> Quit India\n"
            "Movement; Suba -(headed_by)->\nSubedar]\n"
            "Which clause?\n(A) a\n(B) b\n(C) c\n(D) d\nAnswer: (C) c\nSolution:\n• x"
        )
        rec = parse_question_block(
            {"question_number": 6, "header_line": text.split("\n")[0], "page_numbers": [1], "clean_text": text}
        )
        self.assertEqual(rec.difficulty_raw, "Moderate")
        self.assertEqual(rec.stem, "Which clause?")
        self.assertEqual(
            rec.relationships_raw,
            [
                {"source": "Cripps Mission", "relation": "resulted_in", "target": "Quit India Movement"},
                {"source": "Suba", "relation": "headed_by", "target": "Subedar"},
            ],
        )
        self.assertEqual(rec.knowledge_issues, [])

    def test_parser_keeps_existing_fields_and_adds_knowledge(self):
        block_text = (
            "Q2. [Subject: Modern History] [Microtheme: Constitutional Development] "
            "[Nano Theme: GoI Act 1935 — women's voting rights] [Difficulty: Moderate]\n"
            "[Entities: Government of India Act 1935]\n"
            "Consider the following statements.\n"
            "(A) 1 only\n(B) 2 only\n(C) Both 1 and 2\n(D) Neither 1 nor 2\n"
            "Answer: (B) 2 only\n"
            "Solution:\n"
            "• The GoI Act 1935 provided reserved seats for women.\n"
            "■ Related Articles / Acts / Cases:\n"
            "– Charter Act, 1833 & 1853 (earlier East India Company reforms)\n"
            "– Indian Councils Acts, 1861 / 1892 / 1909\n"
        )
        block = {"question_number": 2, "header_line": block_text.split("\n")[0], "page_numbers": [1], "clean_text": block_text}
        rec = parse_question_block(block)
        self.assertEqual(rec.topic_raw, "Constitutional Development")
        self.assertEqual(rec.stem, "Consider the following statements.")
        self.assertEqual(rec.answer_label, "B")
        self.assertEqual(rec.entities_raw, ["Government of India Act 1935"])
        self.assertEqual(
            rec.related_refs,
            ["Charter Act, 1833 & 1853 (earlier East India Company reforms)", "Indian Councils Acts, 1861 / 1892 / 1909"],
        )
        # The related list stays visible in the solution text; knowledge tags never enter the extraction issues
        self.assertIn("Charter Act, 1833 & 1853", rec.solution_text)
        self.assertEqual(rec.extraction_issues, [])
        self.assertEqual(knowledge_tags_from_record(rec)["entities"], ["Government of India Act 1935"])


class KnowledgeDbTestCase(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.engine = create_async_engine("sqlite+aiosqlite:///:memory:", echo=False)
        async with self.engine.begin() as conn:
            await conn.run_sync(SQLModel.metadata.create_all)
        self.session_factory = async_sessionmaker(self.engine, class_=AsyncSession, expire_on_commit=False)
        async with self.session_factory() as s:
            self.exam = Exam(name="UPSC CSE Prelims 2021", code="upsc-2021", source_year=2021, is_active=True)
            s.add(self.exam)
            await s.flush()
            version = SyllabusVersion(exam_id=self.exam.id, version_code="V1")
            s.add(version)
            await s.flush()
            polity = Subject(version_id=version.id, name="Polity")
            s.add(polity)
            await s.flush()
            self.topics = {}
            for name in ("Fundamental Rights", "Misc"):
                self.topics[name] = Topic(subject_id=polity.id, name=name)
                s.add(self.topics[name])
            await s.flush()
            self.nanos = {}
            self.topic_of = {}
            self.version_id = version.id
            for nano, topic in (
                ("Right to Equality", "Fundamental Rights"),
                ("Equality in Public Employment", "Fundamental Rights"),
                ("Equality before Law", "Fundamental Rights"),
                ("Other", "Misc"),
            ):
                self.nanos[nano] = Subtopic(topic_id=self.topics[topic].id, name=nano)
                self.topic_of[nano] = topic
                s.add(self.nanos[nano])
            await s.commit()
        self.number = 0

    async def asyncTearDown(self):
        await self.engine.dispose()

    async def add_question(self, nano: str, tags: dict | None = None, solution: str = "", stem: str = "Q",
                           status=QuestionStatus.PUBLISHED, subtopic_id: int | None = None,
                           syllabus_raw: tuple | None = None) -> int:
        """`syllabus_raw` = the PDF's (Subject, Microtheme, Nano Theme) tags; defaults to fully tagged."""
        self.number += 1
        sub = self.nanos.get(nano)
        raw = syllabus_raw if syllabus_raw is not None else ("Polity", self.topic_of.get(nano), nano)
        async with self.session_factory() as s:
            q = Question(
                exam_id=self.exam.id, question_number_in_paper=self.number, status=status,
                subtopic_id=subtopic_id or sub.id, knowledge_tags_raw=tags,
                subject_raw=raw[0], topic_raw=raw[1], subtopic_raw=raw[2],
            )
            s.add(q)
            await s.flush()
            s.add(QuestionTranslation(question_id=q.id, language=LanguageCode.ENGLISH, question_text=stem))
            if solution:
                s.add(QuestionExplanation(question_id=q.id, language=LanguageCode.ENGLISH, detailed_solution=solution))
            await s.commit()
            return q.id

    async def enrich(self, *qids):
        service = KnowledgeEnrichmentService(self.session_factory)
        return [await service.enrich_question(q) for q in qids]

    async def similar(self, qid, **kw):
        async with self.session_factory() as s:
            return await SimilarityService(s).find_similar(qid, **kw)


class TestResolverAndEnrichment(KnowledgeDbTestCase):
    async def test_aliases_resolve_to_one_node_and_provisions_get_parents(self):
        async with self.session_factory() as s:
            await seed_masters(
                s,
                [{"name": "Government of India Act 1935", "type": "ACT", "aliases": ["GoI Act 1935"]},
                 {"name": "Article 15(4)", "type": "CONSTITUTION_ARTICLE", "parent": "Article 15"}],
                [{"name": "Reservation", "aliases": ["Reservations"]}],
            )
            resolver = KnowledgeResolver(s)
            a = await resolver.resolve("GOI Act, 1935")
            b = await resolver.resolve("Government of India Act 1935")
            self.assertEqual(a, b)
            child = await resolver.resolve("Art. 15 (4)")
            parent = await resolver.resolve("Article 15")
            self.assertEqual(child.parent_id, parent.id)
            # "Reservation" is a concept: asking for it as an entity must not create a second node
            self.assertEqual((await resolver.resolve("Reservations", "ENTITY")).kind, "CONCEPT")
            await s.commit()
            self.assertEqual(len((await s.exec(select(KnowledgeEntity))).all()), 3)
            keys = (await s.exec(select(KnowledgeAlias.normalized_alias))).all()
            self.assertEqual(len(keys), len(set(keys)))

    async def test_enrichment_is_idempotent_and_validates(self):
        tags = {
            "concepts": ["Right to Equality"],
            "entities": ["Article 15(4)"],
            "relationships": [
                {"source": "Article 15(4)", "relation": "provides_for", "target": "Special Provisions for SEBC/SC/ST"},
                {"source": "Article 15", "relation": "playwright", "target": "Right to Equality"},
                {"source": "", "relation": "", "target": "X"},
            ],
        }
        qid = await self.add_question(
            "Right to Equality", tags,
            solution="Article 21 also applies.\n\nRelated Articles / Acts / Cases:\n\nGovernment of India Act, 1935",
            stem="Which statement about Article 15(4) is correct?",
        )
        first, = await self.enrich(qid)
        second, = await self.enrich(qid)
        self.assertEqual((first.concepts, first.entities, first.relationships), (second.concepts, second.entities, second.relationships))
        self.assertTrue(any("UNKNOWN_RELATION 'playwright'" in i for i in first.issues))
        self.assertTrue(any(i.startswith("EMPTY_RELATIONSHIP_END") for i in first.issues))
        async with self.session_factory() as s:
            ents = {
                e.canonical_name: (link.source, round(link.relevance, 2))
                for link, e in (await s.exec(
                    select(QuestionEntity, KnowledgeEntity).join(KnowledgeEntity, KnowledgeEntity.id == QuestionEntity.entity_id)
                    .where(QuestionEntity.question_id == qid)
                )).all()
            }
            edges = (await s.exec(select(KnowledgeRelationship))).all()
            self.assertEqual(len((await s.exec(select(QuestionRelationship))).all()), 2)
        self.assertEqual(ents["Article 15(4)"], ("AUTHORED", 1.0))
        self.assertEqual(ents["Article 15"], ("AUTHORED", 0.7))  # implied parent provision
        self.assertEqual(ents["Article 21"][0], "RULE")  # found in the solution text
        self.assertEqual(ents["Government of India Act 1935"][0], "RULE")  # from the related list
        self.assertEqual({e.relation_type for e in edges}, {"provides_for", "related_to"})

    async def test_question_without_any_knowledge_input_is_fine(self):
        qid = await self.add_question("Other", None)
        result, = await self.enrich(qid)
        self.assertEqual((result.concepts, result.entities, result.relationships, result.issues), (0, 0, 0, []))


ARTICLE_15_TAGS = {
    "concepts": ["Reservation", "Right to Equality"],
    "entities": ["Art. 15(4)", "Kalelkar Commission"],
    "entity_types": {"Art. 15(4)": "CONSTITUTION_ARTICLE", "Kalelkar Commission": "COMMITTEE"},
    "relationships": [{"source": "Art. 15(4)", "relation": "provides_for", "target": "Reservation"}],
}


class StoredTagsTestCase(KnowledgeDbTestCase):
    """Older questions carry tags an AI script saved in knowledge_tags_ai; they are still used, never re-made."""

    async def store_tags(self, qid, **extra):
        async with self.session_factory() as s:
            q = await s.get(Question, qid)
            q.knowledge_tags_ai = {**ARTICLE_15_TAGS, **extra}
            s.add(q)
            await s.commit()

    async def links(self, qid):
        async with self.session_factory() as s:
            ents = {
                e.canonical_name: (link.source, round(link.relevance, 2))
                for link, e in (await s.exec(
                    select(QuestionEntity, KnowledgeEntity).join(KnowledgeEntity, KnowledgeEntity.id == QuestionEntity.entity_id)
                    .where(QuestionEntity.question_id == qid)
                )).all()
            }
            concepts = {
                c.canonical_name: (link.source, round(link.weight, 2))
                for link, c in (await s.exec(
                    select(QuestionConcept, KnowledgeConcept).join(KnowledgeConcept, KnowledgeConcept.id == QuestionConcept.concept_id)
                    .where(QuestionConcept.question_id == qid)
                )).all()
            }
        return ents, concepts


class TestStoredAITags(StoredTagsTestCase):
    async def test_stored_tags_become_links(self):
        async with self.session_factory() as s:
            await seed_masters(s, [{"name": "Article 15(4)", "type": "CONSTITUTION_ARTICLE", "parent": "Article 15"}], [])
            await s.commit()
        qid = await self.add_question("Right to Equality", None, stem="Which clause of Article 15 enables special provisions?")
        await self.store_tags(qid)
        await self.enrich(qid)

        ents, concepts = await self.links(qid)
        self.assertEqual(ents["Article 15(4)"], ("AI", 0.85))  # "Art. 15(4)" resolved to the canonical node
        self.assertEqual(ents["Article 15"], ("RULE", 0.6))  # named in the stem; beats the implied parent (0.85 x 0.7)
        self.assertEqual(ents["Kalelkar Commission"], ("AI", 0.85))
        self.assertEqual(concepts, {"Reservation": ("AI", 0.85), "Right to Equality": ("AI", 0.85)})
        async with self.session_factory() as s:
            new_entity = (await s.exec(select(KnowledgeEntity).where(KnowledgeEntity.canonical_name == "Kalelkar Commission"))).one()
            self.assertEqual(len((await s.exec(select(QuestionRelationship))).all()), 1)
        self.assertEqual((new_entity.entity_type, new_entity.status), ("COMMITTEE", "PENDING_REVIEW"))

    async def test_authored_tags_outrank_stored_ai_tags(self):
        qid = await self.add_question(
            "Right to Equality", {"entities": ["Article 15(4)"]}, stem="Which clause of Article 15 enables reservation?"
        )
        await self.store_tags(qid)
        await self.enrich(qid)
        ents, concepts = await self.links(qid)
        self.assertEqual(ents["Article 15(4)"], ("AUTHORED", 1.0))
        self.assertEqual(concepts["Reservation"], ("AI", 0.85))

    async def test_tagged_questions_find_each_other(self):
        current = await self.add_question("Right to Equality", None, stem="Article 15(4) was added by")
        match = await self.add_question("Other", None, stem="Special provisions under Article 15 for backward classes")
        for qid in (current, match):
            await self.store_tags(qid)
        await self.enrich(current, match)
        top = (await self.similar(current))[0]
        self.assertEqual((top["question_id"], top["tier"]), (match, "exact"))
        self.assertIn("Specific provision: Article 15(4)", top["match_reasons"])


class TestStoredAISyllabus(StoredTagsTestCase):
    """A stored syllabus place or difficulty only fills what the PDF and the reviewer left open."""

    async def placeholder(self, subject: str | None = None) -> int:
        """The rows BatchQuestionRegistrar creates for an untagged question (exam name / subject fallbacks)."""
        s_name = subject or self.exam.name
        async with self.session_factory() as s:
            subj = (await s.exec(select(Subject).where(Subject.version_id == self.version_id, Subject.name == s_name))).first()
            if not subj:
                subj = Subject(version_id=self.version_id, name=s_name)
                s.add(subj)
                await s.flush()
            topic = Topic(subject_id=subj.id, name=s_name)
            s.add(topic)
            await s.flush()
            sub = Subtopic(topic_id=topic.id, name=s_name)
            s.add(sub)
            await s.commit()
            return sub.id

    async def placement(self, qid):
        async with self.session_factory() as s:
            q = await s.get(Question, qid)
            names = (await s.exec(
                select(Subject.name, Topic.name, Subtopic.name)
                .join(Topic, Topic.id == Subtopic.topic_id).join(Subject, Subject.id == Topic.subject_id)
                .where(Subtopic.id == q.subtopic_id)
            )).one()
            links = (await s.exec(select(QuestionHierarchyLink).where(QuestionHierarchyLink.question_id == qid))).all()
            return tuple(names), [(l.subtopic_id, l.is_primary) for l in links], q.subtopic_id

    async def test_untagged_question_is_placed_in_existing_syllabus(self):
        neighbour = await self.add_question("Right to Equality", None, stem="Tagged neighbour")
        untagged_sub = await self.placeholder()
        qid = await self.add_question(
            "Right to Equality", None, stem="Which Article prohibits discrimination?",
            subtopic_id=untagged_sub, syllabus_raw=(None, None, None),
        )
        async with self.session_factory() as s:
            s.add(QuestionHierarchyLink(question_id=qid, subtopic_id=untagged_sub, is_primary=True))
            await s.commit()
        await self.store_tags(qid, syllabus={"subject": "polity", "microtheme": "Fundamental Rights", "nano_theme": "Right to Equality"})
        result, _ = await self.enrich(qid, neighbour)

        names, links, sub_id = await self.placement(qid)
        self.assertEqual(names, ("Polity", "Fundamental Rights", "Right to Equality"))  # reused rows, case-insensitive
        self.assertEqual((sub_id, links), (self.nanos["Right to Equality"].id, [(self.nanos["Right to Equality"].id, True)]))
        self.assertEqual(result.syllabus, "polity > Fundamental Rights > Right to Equality")
        # The emptied placeholder chain is removed (Subject named after the exam included)
        async with self.session_factory() as s:
            self.assertIsNone(await s.get(Subtopic, untagged_sub))
            self.assertEqual((await s.exec(select(Subject).where(Subject.name == self.exam.name))).all(), [])
        self.assertIn(neighbour, [r["question_id"] for r in await self.similar(qid)])

    async def test_new_nano_theme_is_created_under_the_existing_microtheme(self):
        qid = await self.add_question(
            "Right to Equality", None, stem="Article 15 question", subtopic_id=await self.placeholder("Polity"),
            syllabus_raw=("Polity", None, None),
        )
        await self.store_tags(qid, syllabus={"subject": "Polity", "microtheme": "Fundamental Rights", "nano_theme": "Protective Discrimination"})
        await self.enrich(qid)
        names, _, sub_id = await self.placement(qid)
        self.assertEqual(names, ("Polity", "Fundamental Rights", "Protective Discrimination"))
        self.assertNotIn(sub_id, [n.id for n in self.nanos.values()])

    async def test_placeholder_in_use_is_kept(self):
        shared = await self.placeholder()
        moved = await self.add_question("Right to Equality", None, stem="Article 15 question",
                                        subtopic_id=shared, syllabus_raw=(None, None, None))
        async with self.session_factory() as s:
            s.add(Passage(subtopic_id=shared))
            await s.commit()
        await self.store_tags(moved, syllabus={"subject": "Polity", "microtheme": "Fundamental Rights", "nano_theme": "Right to Equality"})
        await self.enrich(moved)
        self.assertEqual((await self.placement(moved))[0], ("Polity", "Fundamental Rights", "Right to Equality"))
        async with self.session_factory() as s:
            self.assertIsNotNone(await s.get(Subtopic, shared))  # a passage still points at it

    async def test_reviewer_placement_is_not_overwritten(self):
        # Untagged in the PDF, but a reviewer already moved it to a real Nano Theme
        qid = await self.add_question("Other", None, stem="Article 15 question", syllabus_raw=(None, None, None))
        await self.store_tags(qid, syllabus={"subject": "Polity", "microtheme": "Fundamental Rights", "nano_theme": "Right to Equality"})
        result, = await self.enrich(qid)
        self.assertIsNone(result.syllabus)
        self.assertEqual((await self.placement(qid))[0], ("Polity", "Misc", "Other"))

    async def test_stored_difficulty_fills_only_untagged_questions(self):
        untagged = await self.add_question("Right to Equality", None, stem="Article 15 obscure clause")
        tagged = await self.add_question("Right to Equality", None, stem="Article 15 basic")
        reviewed = await self.add_question("Right to Equality", None, stem="Article 15 reviewed")
        async with self.session_factory() as s:
            q = await s.get(Question, tagged)
            q.difficulty_raw, q.difficulty = "Medium", DifficultyLevel.MEDIUM  # the PDF said so
            (await s.get(Question, reviewed)).difficulty = DifficultyLevel.EASY  # a reviewer's choice
            await s.commit()
        for qid in (untagged, tagged, reviewed):
            await self.store_tags(qid, difficulty="HARD")
        await self.enrich(untagged, tagged, reviewed)
        async with self.session_factory() as s:
            levels = [(await s.get(Question, qid)).difficulty for qid in (untagged, tagged, reviewed)]
        self.assertEqual(levels, [DifficultyLevel.HARD, DifficultyLevel.MEDIUM, DifficultyLevel.EASY])


class TestSimilarity(KnowledgeDbTestCase):
    async def test_article_15_scenario_ranks_exact_matches_first(self):
        """Spec §16: A (15 + 15(4) + Reservation) > B (15 + Discrimination) > C (16(4) + Reservation)
        > D (14 + Right to Equality) > E (same Nano Theme only)."""
        current = await self.add_question("Right to Equality", {
            "entities": ["Article 15", "Article 15(4)"],
            "concepts": ["Right to Equality", "Reservation", "Prohibition of Discrimination"],
        })
        a = await self.add_question("Right to Equality", {"entities": ["Article 15", "Article 15(4)"], "concepts": ["Reservation"]})
        b = await self.add_question("Right to Equality", {"entities": ["Article 15"], "concepts": ["Prohibition of Discrimination"]})
        c = await self.add_question("Equality in Public Employment", {"entities": ["Article 16(4)"], "concepts": ["Reservation"]})
        d = await self.add_question("Equality before Law", {"entities": ["Article 14"], "concepts": ["Right to Equality"]})
        e = await self.add_question("Right to Equality", None)
        # "Right to Equality" is a broad concept used across many questions
        fillers = [await self.add_question("Other", {"concepts": ["Right to Equality"]}) for _ in range(3)]
        unpublished = await self.add_question(
            "Right to Equality", {"entities": ["Article 15"]}, status=QuestionStatus.PENDING_HUMAN_REVIEW
        )
        await self.enrich(current, a, b, c, d, e, *fillers, unpublished)

        results = await self.similar(current, limit=20)
        order = [r["question_id"] for r in results]
        self.assertNotIn(current, order)
        self.assertNotIn(unpublished, order)
        self.assertEqual(len(order), len(set(order)))
        self.assertLess(order.index(a), order.index(b))
        self.assertLess(order.index(b), order.index(c))
        self.assertLess(order.index(c), order.index(d))
        self.assertLess(order.index(d), order.index(e))

        by_id = {r["question_id"]: r for r in results}
        self.assertEqual(by_id[a]["tier"], "exact")
        self.assertIn("Exact entity: Article 15", by_id[a]["match_reasons"])
        self.assertIn("Specific provision: Article 15(4)", by_id[a]["match_reasons"])
        self.assertIn("Concept: Reservation", by_id[c]["match_reasons"])
        self.assertEqual(by_id[e]["tier"], "nano_theme")
        self.assertEqual(by_id[e]["match_reasons"], ["Same Nano Theme", "Same Microtheme"])
        self.assertEqual(by_id[a]["subtopic_name"], "Right to Equality")

        top2 = await self.similar(current, limit=2, min_score=0)
        self.assertEqual([r["question_id"] for r in top2], [a, b])
        self.assertTrue(all(r["score"] >= 60 for r in await self.similar(current, min_score=60)))

    async def test_relationship_neighbours_and_taxonomy_fallback(self):
        current = await self.add_question("Other", {
            "entities": ["Suba"],
            "relationships": [{"source": "Suba", "relation": "divided_into", "target": "Sarkar"}],
        })
        linked = await self.add_question("Right to Equality", {"entities": ["Sarkar"]})
        plain = await self.add_question("Other", None)
        await self.enrich(current, linked, plain)

        results = {r["question_id"]: r for r in await self.similar(current)}
        self.assertEqual(results[linked]["tier"], "related")
        self.assertEqual(results[linked]["match_reasons"], ["Relationship: Suba → Sarkar"])
        self.assertNotIn("Relationship", " ".join((await self.similar(current, include_related=False))[0]["match_reasons"]))

        # A question with no knowledge data still gets taxonomy-based suggestions
        fallback = await self.similar(plain)
        self.assertEqual([r["question_id"] for r in fallback], [current])
        self.assertEqual(fallback[0]["tier"], "nano_theme")



class TestKnowledgeApi(KnowledgeDbTestCase):
    async def asyncSetUp(self):
        await super().asyncSetUp()
        from httpx import AsyncClient, ASGITransport
        from app.cache import get_cache
        from app.db.session import get_async_session
        from app.fastapi_server import app

        async def override_get_session():
            async with self.session_factory() as session:
                yield session

        self.app = app
        app.dependency_overrides[get_async_session] = override_get_session
        await get_cache().clear()
        self.client = AsyncClient(transport=ASGITransport(app=app), base_url="http://test")

    async def asyncTearDown(self):
        await self.client.aclose()
        self.app.dependency_overrides.clear()
        await super().asyncTearDown()

    async def test_similar_and_knowledge_endpoints(self):
        current = await self.add_question("Right to Equality", {
            "entities": ["Article 15"], "concepts": ["Reservation"],
            "relationships": [{"source": "Article 15", "relation": "", "target": "Right to Equality"}],
        })
        match = await self.add_question("Right to Equality", {"entities": ["Article 15"]})
        hidden = await self.add_question(
            "Right to Equality", {"entities": ["Article 15"]}, status=QuestionStatus.PENDING_HUMAN_REVIEW
        )
        await self.enrich(current, match, hidden)

        res = await self.client.get(f"/api/v1/questions/{current}/similar?limit=5")
        self.assertEqual(res.status_code, 200)
        body = res.json()
        self.assertEqual(body["question_id"], current)
        self.assertEqual([r["question_id"] for r in body["results"]], [match])
        self.assertEqual(body["results"][0]["tier"], "exact")
        self.assertIn("Exact entity: Article 15", body["results"][0]["match_reasons"])

        knowledge = (await self.client.get(f"/api/v1/questions/{current}/knowledge")).json()
        self.assertEqual([e["name"] for e in knowledge["entities"]], ["Article 15"])
        self.assertEqual([c["name"] for c in knowledge["concepts"]], ["Reservation"])
        self.assertEqual(
            knowledge["relationships"], [{"source": "Article 15", "relation": "related_to", "target": "Right to Equality"}]
        )

        # Unpublished questions are invisible to students, like GET /questions/{id}
        self.assertEqual((await self.client.get(f"/api/v1/questions/{hidden}/similar")).status_code, 404)
        self.assertEqual((await self.client.get(f"/api/v1/questions/{hidden}/knowledge")).status_code, 404)
        self.assertEqual((await self.client.get("/api/v1/questions/abc/similar")).status_code, 404)

    async def test_question_list_filters_by_difficulty(self):
        ids = [await self.add_question("Right to Equality", None, stem=f"Q{i}") for i in range(3)]
        async with self.session_factory() as s:
            for qid, level in zip(ids, (DifficultyLevel.EASY, DifficultyLevel.HARD, DifficultyLevel.HARD)):
                (await s.get(Question, qid)).difficulty = level
            await s.commit()

        async def listed(difficulty):
            res = await self.client.get("/api/v1/questions", params={"difficulty": difficulty, "limit": 100})
            return res.status_code, sorted(int(i["question_id"]) for i in res.json().get("items", []))

        self.assertEqual(await listed("HARD"), (200, ids[1:]))
        self.assertEqual(await listed("easy"), (200, ids[:1]))
        self.assertEqual(await listed("All Levels"), (200, ids))
        self.assertEqual((await listed("impossible"))[0], 400)

    async def test_similar_cards_do_not_leak_the_answer_key(self):
        current = await self.add_question("Right to Equality", {"entities": ["Article 15"]})
        match = await self.add_question("Right to Equality", {"entities": ["Article 15"]})
        async with self.session_factory() as s:
            for i, label in enumerate("ABCD"):
                s.add(QuestionOption(question_id=match, option_label=label, display_order=i + 1, is_correct=label == "C"))
            await s.commit()
        await self.enrich(current, match)

        body = (await self.client.get(f"/api/v1/questions/{current}/similar?include_question=true")).json()
        options = body["results"][0]["question"]["options"]
        self.assertEqual([o["option_label"] for o in options], ["A", "B", "C", "D"])
        self.assertTrue(all("is_correct" not in o for o in options))

        # The key is only served by the solution endpoint, which cards call after an answer
        solution = (await self.client.get(f"/api/v1/questions/{match}/solution")).json()
        self.assertEqual(solution["correct_option_label"], "C")


if __name__ == "__main__":
    unittest.main()


class TestKnowledgeCacheInvalidation(unittest.IsolatedAsyncioTestCase):
    async def test_clears_what_enrichment_changed(self):
        from app.cache import get_cache
        from app.cache.helpers import invalidate_knowledge_cache

        cache = get_cache()
        await cache.clear()
        keys = {
            "similar": "ep:questions:similar:5:abc",
            "list": "ep:questions:list:abc",
            "detail": "ep:questions:detail:5:abc",
            "recommended": "ep:questions:recommended:abc",
            "syllabus": "ep:syllabus:complete:master",
            "catalog": "ep:admin:question_catalog:subjects",
            "unrelated": "ep:users:profile:1",
        }

        async def fill():
            for k in keys.values():
                await cache.set(k, {"v": 1}, ttl_seconds=600)

        async def present():
            return {name for name, k in keys.items() if await cache.get(k) is not None}

        await fill()
        await invalidate_knowledge_cache([7], content_changed=False)
        self.assertEqual(await present(), set(keys) - {"similar"})

        await fill()
        await invalidate_knowledge_cache([7], content_changed=True)
        self.assertEqual(await present(), {"unrelated"})
