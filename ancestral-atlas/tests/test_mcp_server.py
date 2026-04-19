"""Tests for ancestral_atlas.mcp_server — MCP tool registration and dispatch."""

import json
from unittest.mock import MagicMock, patch

import pytest

from ancestral_graph.models import (
    Person,
    PersonName,
    Relationship,
    VitalEvent,
)
from ancestral_atlas.mcp_server import (
    genealogy_get_stats,
    genealogy_find_persons,
    genealogy_get_person,
    genealogy_get_family_group,
    genealogy_get_ancestors,
    genealogy_get_descendants,
    genealogy_get_paternal_line,
    genealogy_get_maternal_line,
    genealogy_find_relationship,
    genealogy_compute_cousinship,
    genealogy_find_common_ancestors,
    genealogy_build_context,
    genealogy_add_person,
    genealogy_update_person,
    genealogy_add_relationship,
    mcp,
)
from ancestral_graph.tree_store import TreeStore
from ancestral_graph.graph_engine import GraphEngine


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------


@pytest.fixture
def family_store():
    """Small family tree for MCP tool testing.

    Father -- Mother (spouse)
      |
    Child
    """
    store = TreeStore(":memory:")

    father = Person(
        id="father-id",
        name=PersonName(display="John Smith", given="John", surname="Smith"),
        gender="male",
        birth=VitalEvent(date="1850-01-01", location="Virginia, USA"),
        death=VitalEvent(date="1920-06-15"),
        lineages=["line1_smith"],
        generation_from_self=1,
    )
    mother = Person(
        id="mother-id",
        name=PersonName(display="Jane Doe", given="Jane", surname="Doe"),
        gender="female",
        birth=VitalEvent(date="1855-03-10"),
        lineages=["line2_doe"],
        generation_from_self=1,
    )
    child = Person(
        id="child-id",
        name=PersonName(display="Bob Smith", given="Bob", surname="Smith"),
        gender="male",
        birth=VitalEvent(date="1880-07-04"),
        lineages=["line1_smith", "line2_doe"],
        generation_from_self=0,
    )

    store.add_person(father)
    store.add_person(mother)
    store.add_person(child)

    store.add_relationship(
        Relationship(
            id="rel-father-child",
            type="parent_child",
            person1_id="father-id",
            person2_id="child-id",
            parent_type="biological",
        )
    )
    store.add_relationship(
        Relationship(
            id="rel-mother-child",
            type="parent_child",
            person1_id="mother-id",
            person2_id="child-id",
            parent_type="biological",
        )
    )
    store.add_relationship(
        Relationship(
            id="rel-spouse",
            type="spouse",
            person1_id="father-id",
            person2_id="mother-id",
        )
    )

    return store


@pytest.fixture
def family_engine(family_store):
    """GraphEngine built from family_store."""
    return GraphEngine(family_store)


@pytest.fixture
def mock_ctx(family_store, family_engine):
    """Mock MCP Context with lifespan state containing store and engine."""
    ctx = MagicMock()
    state = {"store": family_store, "engine": family_engine}
    ctx.request_context.lifespan_context = state
    return ctx


# ---------------------------------------------------------------------------
# Server registration
# ---------------------------------------------------------------------------


class TestServerRegistration:
    def test_server_name(self):
        assert mcp.name == "genealogy_mcp"

    def test_tool_count(self):
        """Server should register exactly 15 tools."""
        # Access registered tools via the internal tool manager
        tools = mcp._tool_manager._tools
        assert len(tools) == 15

    def test_read_tools_registered(self):
        tools = mcp._tool_manager._tools
        expected_read = {
            "genealogy_get_stats",
            "genealogy_find_persons",
            "genealogy_get_person",
            "genealogy_get_family_group",
            "genealogy_get_ancestors",
            "genealogy_get_descendants",
            "genealogy_get_paternal_line",
            "genealogy_get_maternal_line",
            "genealogy_find_relationship",
            "genealogy_compute_cousinship",
            "genealogy_find_common_ancestors",
            "genealogy_build_context",
        }
        assert expected_read.issubset(set(tools.keys()))

    def test_write_tools_registered(self):
        tools = mcp._tool_manager._tools
        expected_write = {
            "genealogy_add_person",
            "genealogy_update_person",
            "genealogy_add_relationship",
        }
        assert expected_write.issubset(set(tools.keys()))


# ---------------------------------------------------------------------------
# Read tools
# ---------------------------------------------------------------------------


class TestGetStats:
    @pytest.mark.asyncio
    async def test_returns_counts(self, mock_ctx):
        result = await genealogy_get_stats(mock_ctx)
        data = json.loads(result)
        assert data["person_count"] == 3
        assert data["relationship_count"] == 3


class TestFindPersons:
    @pytest.mark.asyncio
    async def test_find_by_surname(self, mock_ctx):
        result = await genealogy_find_persons(mock_ctx, surname="Smith")
        data = json.loads(result)
        assert isinstance(data, list)
        assert len(data) == 2  # father + child
        names = {p["name"] for p in data}
        assert "John Smith" in names
        assert "Bob Smith" in names

    @pytest.mark.asyncio
    async def test_find_by_lineage(self, mock_ctx):
        result = await genealogy_find_persons(mock_ctx, lineage="line2_doe")
        data = json.loads(result)
        assert isinstance(data, list)
        assert len(data) == 2  # mother + child

    @pytest.mark.asyncio
    async def test_find_no_match(self, mock_ctx):
        result = await genealogy_find_persons(mock_ctx, surname="Nonexistent")
        data = json.loads(result)
        assert "message" in data

    @pytest.mark.asyncio
    async def test_find_includes_summary(self, mock_ctx):
        result = await genealogy_find_persons(mock_ctx, surname="Smith")
        data = json.loads(result)
        assert all("summary" in p for p in data)


class TestGetPerson:
    @pytest.mark.asyncio
    async def test_found(self, mock_ctx):
        result = await genealogy_get_person(mock_ctx, person_id="father-id")
        data = json.loads(result)
        assert data["id"] == "father-id"
        assert data["name"] == "John Smith"
        assert "summary" in data

    @pytest.mark.asyncio
    async def test_not_found(self, mock_ctx):
        result = await genealogy_get_person(mock_ctx, person_id="nonexistent")
        data = json.loads(result)
        assert "error" in data


class TestGetFamilyGroup:
    @pytest.mark.asyncio
    async def test_child_family(self, mock_ctx):
        result = await genealogy_get_family_group(mock_ctx, person_id="child-id")
        data = json.loads(result)
        assert data["person"]["id"] == "child-id"
        assert data["father"]["id"] == "father-id"
        assert data["mother"]["id"] == "mother-id"

    @pytest.mark.asyncio
    async def test_father_family(self, mock_ctx):
        result = await genealogy_get_family_group(mock_ctx, person_id="father-id")
        data = json.loads(result)
        assert data["person"]["id"] == "father-id"
        # father has spouse and children
        assert len(data["spouses"]) == 1
        assert len(data["children"]) == 1

    @pytest.mark.asyncio
    async def test_not_found(self, mock_ctx):
        result = await genealogy_get_family_group(mock_ctx, person_id="nonexistent")
        data = json.loads(result)
        assert "error" in data


class TestGetAncestors:
    @pytest.mark.asyncio
    async def test_child_ancestors(self, mock_ctx):
        result = await genealogy_get_ancestors(mock_ctx, person_id="child-id")
        data = json.loads(result)
        assert isinstance(data, list)
        ids = {p["id"] for p in data}
        assert "father-id" in ids
        assert "mother-id" in ids

    @pytest.mark.asyncio
    async def test_no_ancestors(self, mock_ctx):
        result = await genealogy_get_ancestors(mock_ctx, person_id="father-id")
        data = json.loads(result)
        assert "message" in data


class TestGetDescendants:
    @pytest.mark.asyncio
    async def test_father_descendants(self, mock_ctx):
        result = await genealogy_get_descendants(mock_ctx, person_id="father-id")
        data = json.loads(result)
        # keyed by generation number
        assert "1" in data
        gen1_ids = {p["id"] for p in data["1"]}
        assert "child-id" in gen1_ids

    @pytest.mark.asyncio
    async def test_no_descendants(self, mock_ctx):
        result = await genealogy_get_descendants(mock_ctx, person_id="child-id")
        data = json.loads(result)
        assert "message" in data


class TestPaternalLine:
    @pytest.mark.asyncio
    async def test_child_paternal(self, mock_ctx):
        result = await genealogy_get_paternal_line(mock_ctx, person_id="child-id")
        data = json.loads(result)
        assert isinstance(data, list)
        assert len(data) == 1
        assert data[0]["id"] == "father-id"

    @pytest.mark.asyncio
    async def test_no_paternal(self, mock_ctx):
        result = await genealogy_get_paternal_line(mock_ctx, person_id="father-id")
        data = json.loads(result)
        assert "message" in data


class TestMaternalLine:
    @pytest.mark.asyncio
    async def test_child_maternal(self, mock_ctx):
        result = await genealogy_get_maternal_line(mock_ctx, person_id="child-id")
        data = json.loads(result)
        assert isinstance(data, list)
        assert len(data) == 1
        assert data[0]["id"] == "mother-id"


class TestFindRelationship:
    @pytest.mark.asyncio
    async def test_parent_child(self, mock_ctx):
        result = await genealogy_find_relationship(
            mock_ctx, person1_id="father-id", person2_id="child-id"
        )
        data = json.loads(result)
        assert data["person1_id"] == "father-id"
        assert data["person2_id"] == "child-id"
        assert isinstance(data["relationship"], str)
        assert len(data["relationship"]) > 0


class TestComputeCousinship:
    @pytest.mark.asyncio
    async def test_no_cousinship(self, mock_ctx):
        """Father and mother have no common ancestors in this tree."""
        result = await genealogy_compute_cousinship(
            mock_ctx, person1_id="father-id", person2_id="mother-id"
        )
        data = json.loads(result)
        # Engine returns CousinshipResult with degree=-1 when no common ancestor
        assert data["degree"] == -1
        assert data["description"] == "No common ancestor found"


class TestFindCommonAncestors:
    @pytest.mark.asyncio
    async def test_no_common(self, mock_ctx):
        result = await genealogy_find_common_ancestors(
            mock_ctx, person1_id="father-id", person2_id="mother-id"
        )
        data = json.loads(result)
        assert "message" in data


class TestBuildContext:
    @pytest.mark.asyncio
    async def test_basic_context(self, mock_ctx):
        result = await genealogy_build_context(mock_ctx, focus="test research")
        data = json.loads(result)
        assert data["focus"] == "test research"
        assert "stats" in data
        assert "persons" in data
        assert "relationships" in data
        assert data["stats"]["total_persons_in_tree"] == 3

    @pytest.mark.asyncio
    async def test_lineage_filter(self, mock_ctx):
        result = await genealogy_build_context(
            mock_ctx, focus="doe line", lineages=["line2_doe"]
        )
        data = json.loads(result)
        assert data["stats"]["persons_in_payload"] == 2  # mother + child

    @pytest.mark.asyncio
    async def test_write_file(self, mock_ctx, tmp_path):
        with patch("ancestral_atlas.mcp_server._PROJECT_ROOT", tmp_path):
            result = await genealogy_build_context(
                mock_ctx, focus="file test", write_file=True
            )
            data = json.loads(result)
            assert "_written_to" in data


# ---------------------------------------------------------------------------
# Write tools
# ---------------------------------------------------------------------------


class TestAddPerson:
    @pytest.mark.asyncio
    async def test_add_basic(self, mock_ctx, family_store):
        result = await genealogy_add_person(
            mock_ctx,
            display_name="New Person",
            given_name="New",
            surname="Person",
            gender="male",
            birth_date="1900-01-01",
        )
        data = json.loads(result)
        assert "id" in data
        assert data["message"] == "Person added successfully."
        # Verify in store
        person = family_store.get_person(data["id"])
        assert person is not None
        assert person.name.display == "New Person"

    @pytest.mark.asyncio
    async def test_add_with_lineages(self, mock_ctx, family_store):
        result = await genealogy_add_person(
            mock_ctx,
            display_name="Lineage Test",
            lineages=["line1_smith"],
        )
        data = json.loads(result)
        person = family_store.get_person(data["id"])
        assert person.lineages == ["line1_smith"]

    @pytest.mark.asyncio
    async def test_add_rebuilds_engine(self, mock_ctx):
        """After add, the engine should reflect the new person."""
        result = await genealogy_add_person(
            mock_ctx,
            display_name="Engine Test",
            surname="Enginetest",
        )
        json.loads(result)  # verify valid JSON
        # Engine should have been rebuilt
        engine = mock_ctx.request_context.lifespan_context["engine"]
        assert engine.person_count() == 4  # 3 original + 1 new


class TestUpdatePerson:
    @pytest.mark.asyncio
    async def test_update_name(self, mock_ctx, family_store):
        result = await genealogy_update_person(
            mock_ctx,
            person_id="father-id",
            display_name="Jonathan Smith",
        )
        data = json.loads(result)
        assert data["message"] == "Person updated successfully."
        person = family_store.get_person("father-id")
        assert person.name.display == "Jonathan Smith"
        # surname should be preserved
        assert person.name.surname == "Smith"

    @pytest.mark.asyncio
    async def test_update_not_found(self, mock_ctx):
        result = await genealogy_update_person(
            mock_ctx,
            person_id="nonexistent",
            display_name="Nope",
        )
        data = json.loads(result)
        assert "error" in data

    @pytest.mark.asyncio
    async def test_update_birth(self, mock_ctx, family_store):
        result = await genealogy_update_person(
            mock_ctx,
            person_id="father-id",
            birth_date="1851-02-14",
        )
        data = json.loads(result)
        assert data["message"] == "Person updated successfully."
        person = family_store.get_person("father-id")
        assert person.birth.date == "1851-02-14"
        # original location should be preserved
        assert person.birth.location == "Virginia, USA"

    @pytest.mark.asyncio
    async def test_update_lineages(self, mock_ctx, family_store):
        result = await genealogy_update_person(
            mock_ctx,
            person_id="child-id",
            lineages=["line1_smith", "line2_doe", "line3_new"],
        )
        json.loads(result)  # verify valid JSON
        person = family_store.get_person("child-id")
        assert "line3_new" in person.lineages


class TestAddRelationship:
    @pytest.mark.asyncio
    async def test_add_parent_child(self, mock_ctx, family_store):
        # Add a new person first
        new_person = Person(
            id="grandchild-id",
            name=PersonName(display="Grandchild Smith"),
        )
        family_store.add_person(new_person)

        result = await genealogy_add_relationship(
            mock_ctx,
            rel_type="parent_child",
            person1_id="child-id",
            person2_id="grandchild-id",
            parent_type="biological",
        )
        data = json.loads(result)
        assert "id" in data
        assert data["message"] == "Relationship added successfully."
        assert data["type"] == "parent_child"

    @pytest.mark.asyncio
    async def test_add_invalid_person(self, mock_ctx):
        result = await genealogy_add_relationship(
            mock_ctx,
            rel_type="parent_child",
            person1_id="nonexistent",
            person2_id="child-id",
        )
        data = json.loads(result)
        assert "error" in data

    @pytest.mark.asyncio
    async def test_add_rebuilds_engine(self, mock_ctx, family_store):
        new_person = Person(
            id="new-spouse-id",
            name=PersonName(display="New Spouse"),
        )
        family_store.add_person(new_person)

        await genealogy_add_relationship(
            mock_ctx,
            rel_type="spouse",
            person1_id="child-id",
            person2_id="new-spouse-id",
        )
        engine = mock_ctx.request_context.lifespan_context["engine"]
        assert engine.relationship_count() == 4  # 3 original + 1 new

    @pytest.mark.asyncio
    async def test_invalid_rel_type(self, mock_ctx):
        result = await genealogy_add_relationship(
            mock_ctx,
            rel_type="friend",
            person1_id="father-id",
            person2_id="child-id",
        )
        data = json.loads(result)
        assert "error" in data
        assert "friend" in data["error"]

    @pytest.mark.asyncio
    async def test_self_relationship(self, mock_ctx):
        result = await genealogy_add_relationship(
            mock_ctx,
            rel_type="spouse",
            person1_id="father-id",
            person2_id="father-id",
        )
        data = json.loads(result)
        assert "error" in data
        assert "different" in data["error"]

    @pytest.mark.asyncio
    async def test_invalid_parent_type(self, mock_ctx):
        result = await genealogy_add_relationship(
            mock_ctx,
            rel_type="parent_child",
            person1_id="father-id",
            person2_id="child-id",
            parent_type="guardian",
        )
        data = json.loads(result)
        assert "error" in data
        assert "guardian" in data["error"]

    @pytest.mark.asyncio
    async def test_invalid_confidence(self, mock_ctx):
        result = await genealogy_add_relationship(
            mock_ctx,
            rel_type="spouse",
            person1_id="father-id",
            person2_id="mother-id",
            confidence="maybe",
        )
        data = json.loads(result)
        assert "error" in data
        assert "maybe" in data["error"]


# ---------------------------------------------------------------------------
# Confidence validation on write tools
# ---------------------------------------------------------------------------


class TestConfidenceValidation:
    @pytest.mark.asyncio
    async def test_add_person_invalid_confidence(self, mock_ctx):
        result = await genealogy_add_person(
            mock_ctx,
            display_name="Bad Conf",
            confidence="definitely",
        )
        data = json.loads(result)
        assert "error" in data
        assert "definitely" in data["error"]

    @pytest.mark.asyncio
    async def test_update_person_invalid_confidence(self, mock_ctx):
        result = await genealogy_update_person(
            mock_ctx,
            person_id="father-id",
            confidence="bogus",
        )
        data = json.loads(result)
        assert "error" in data
        assert "bogus" in data["error"]
