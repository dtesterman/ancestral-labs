"""Tests for ancestral_graph.exceptions — exception hierarchy."""

from ancestral_graph.exceptions import (
    DuplicatePersonError,
    DuplicateRelationshipError,
    PersonNotFoundError,
    TreeStoreError,
    ValidationError,
)


class TestTreeStoreError:
    def test_is_exception(self):
        assert issubclass(TreeStoreError, Exception)

    def test_message(self):
        err = TreeStoreError("something broke")
        assert str(err) == "something broke"


class TestDuplicatePersonError:
    def test_is_tree_store_error(self):
        assert issubclass(DuplicatePersonError, TreeStoreError)

    def test_person_id_attribute(self):
        err = DuplicatePersonError("duplicate", person_id="abc-123")
        assert err.person_id == "abc-123"
        assert str(err) == "duplicate"

    def test_ancestry_id_attribute(self):
        err = DuplicatePersonError("dup", ancestry_id="292540958478")
        assert err.ancestry_id == "292540958478"


class TestDuplicateRelationshipError:
    def test_is_tree_store_error(self):
        assert issubclass(DuplicateRelationshipError, TreeStoreError)

    def test_attributes(self):
        err = DuplicateRelationshipError(
            "dup rel",
            rel_type="parent_child",
            person1_id="a",
            person2_id="b",
        )
        assert err.rel_type == "parent_child"
        assert err.person1_id == "a"
        assert err.person2_id == "b"


class TestPersonNotFoundError:
    def test_is_tree_store_error(self):
        assert issubclass(PersonNotFoundError, TreeStoreError)

    def test_person_id_attribute(self):
        err = PersonNotFoundError("not found", person_id="xyz-789")
        assert err.person_id == "xyz-789"


class TestValidationError:
    def test_is_tree_store_error(self):
        assert issubclass(ValidationError, TreeStoreError)

    def test_field_and_value(self):
        err = ValidationError("bad gender", field="gender", value="unknown")
        assert err.field == "gender"
        assert err.value == "unknown"
