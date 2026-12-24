"""The reduced panel's helpers (#369): what `pruned` deletes, and how a path is read back.

`scenet check` reports a fault, deletes it from a copy of the panel and checks the rest, so
these decide which places later findings point at. Pinned here, not only in doctests, which
do not run inside the mutation tests.
"""

import copy

from scenet.frontends.common import Loc, Pruned, _inside, _sort_key, pruned, value_at


def _script(count: int) -> dict[str, object]:
    return {"script": [{"verb": "say", "by": f"a{index}"} for index in range(count)]}


class TestWhere:
    def test_a_path_is_kept_when_no_list_lost_an_item(self) -> None:
        assert Pruned({}).where(("script", 3, "say", "by")) == ("script", 3, "say", "by")

    def test_each_index_left_reads_back_as_written(self) -> None:
        left = pruned(_script(5), [("script", 0), ("script", 2)])
        assert left.kept == {("script",): (1, 3, 4)}
        assert [left.where(("script", index)) for index in range(3)] == [
            ("script", 1),
            ("script", 3),
            ("script", 4),
        ]

    def test_an_index_past_the_items_left_is_not_read_back(self) -> None:
        left = pruned(_script(5), [("script", 0), ("script", 2)])
        assert left.where(("script", 3)) == ("script", 3)
        assert left.where(("script", 2)) == ("script", 4)

    def test_a_negative_index_is_not_read_back(self) -> None:
        left = pruned(_script(3), [("script", 0)])
        assert left.where(("script", -1)) == ("script", -1)

    def test_a_key_is_never_read_as_an_index(self) -> None:
        left = pruned({"cast": {"a": {}, "b": {}}, "staging": ["x", "y"]}, [("staging", 0)])
        assert left.where(("cast", "a")) == ("cast", "a")
        assert left.where(("staging", 0)) == ("staging", 1)

    def test_a_list_inside_a_list_reads_back_by_its_own_path_as_written(self) -> None:
        document = {"rows": [["a", "b"], ["c", "d", "e"], ["f", "g"]]}
        left = pruned(document, [("rows", 0), ("rows", 1, 0)])
        assert left.document == {"rows": [["d", "e"], ["f", "g"]]}
        assert left.where(("rows", 0, 0)) == ("rows", 1, 1)
        assert left.where(("rows", 1, 0)) == ("rows", 2, 0)

    def test_the_rest_of_a_path_goes_through_unchanged(self) -> None:
        left = pruned(_script(3), [("script", 1)])
        assert left.where(("script", 1, "say", "by")) == ("script", 2, "say", "by")


class TestPruned:
    def test_the_deepest_place_there_is_deleted(self) -> None:
        left = pruned({"cast": {"a": {"pose": 5, "reference": "x"}}}, [("cast", "a", "pose")])
        assert left.document == {"cast": {"a": {"reference": "x"}}}
        assert left.removed == (("cast", "a", "pose"),)

    def test_a_missing_key_deletes_what_it_is_missing_from(self) -> None:
        left = pruned({"cast": {"a": {"pose": "x"}}}, [("cast", "a", "reference")])
        assert left.document == {"cast": {}}
        assert left.removed == (("cast", "a"),)

    def test_a_script_verb_is_passed_over(self) -> None:
        left = pruned(_script(2), [("script", 0, "say", "by")])
        assert left.document == {"script": [{"verb": "say"}, {"verb": "say", "by": "a1"}]}
        assert left.removed == (("script", 0, "say", "by"),)

    def test_a_verb_the_entry_does_not_hold_stops_the_walk(self) -> None:
        left = pruned(_script(2), [("script", 0, "caption", "by")])
        assert left.document == {"script": [{"verb": "say", "by": "a1"}]}
        assert left.removed == (("script", 0),)

    def test_a_stand_in_keeps_every_script_entry_where_it_was(self) -> None:
        left = pruned(
            {**_script(4), "staging": ["x", "y"]},
            [("script", 0), ("script", 2, "caption"), ("script", 3, "say", "by"), ("staging", 0)],
            stand_in=lambda _: {"verb": "caption"},
        )
        assert left.document == {
            "script": [
                {"verb": "caption"},
                {"verb": "say", "by": "a1"},
                {"verb": "caption"},
                {"verb": "say"},
            ],
            "staging": ["y"],
        }
        assert left.removed == (
            ("script", 0),
            ("script", 2),
            ("script", 3, "say", "by"),
            ("staging", 0),
        )
        assert left.kept == {("staging",): (1,)}
        assert left.where(("script", 3, "say")) == ("script", 3, "say")

    def test_a_stand_in_is_for_an_entry_not_for_the_whole_script(self) -> None:
        document = {**_script(2), "cast": {"a": {}}}
        left = pruned(document, [("script",)], stand_in=lambda _: {"verb": "x"})
        assert left.document == {"cast": {"a": {}}}

    def test_the_document_given_is_not_changed_by_a_stand_in(self) -> None:
        document = _script(2)
        pruned(document, [("script", 0)], stand_in=lambda _: {"verb": "caption"})
        assert document == _script(2)

    def test_a_fault_at_the_root_leaves_nothing(self) -> None:
        for loc in [(), ("nowhere",)]:
            left = pruned({"cast": {}}, [loc])
            assert left.document == {}
            assert left.removed == ((),)

    def test_a_place_inside_another_goes_with_it(self) -> None:
        orders: list[list[Loc]] = [
            [("cast", "a"), ("cast", "a", "pose")],
            [("cast", "a", "pose"), ("cast", "a")],
        ]
        for order in orders:
            left = pruned({"cast": {"a": {"pose": 1}, "b": {}}}, order)
            assert left.document == {"cast": {"b": {}}}
            assert left.removed == (("cast", "a"),)

    def test_each_place_once(self) -> None:
        left = pruned(_script(3), [("script", 1), ("script", 1)])
        assert left.removed == (("script", 1),)
        assert left.kept == {("script",): (0, 2)}

    def test_places_are_deleted_in_sorted_order(self) -> None:
        left = pruned(
            {"staging": ["x", "y"], "cast": {"b": {}, "a": {}}, "script": _script(11)["script"]},
            [("staging", 1), ("script", 10), ("cast", "b"), ("script", 2), ("cast", "a")],
        )
        assert left.removed == (
            ("cast", "a"),
            ("cast", "b"),
            ("script", 2),
            ("script", 10),
            ("staging", 1),
        )

    def test_the_document_given_is_not_changed(self) -> None:
        document = {"cast": {"a": {"pose": 5}}, "script": _script(2)["script"]}
        before = copy.deepcopy(document)
        pruned(document, [("cast", "a", "pose"), ("script", 0)])
        assert document == before

    def test_nothing_to_delete_keeps_everything(self) -> None:
        left = pruned(_script(2), [])
        assert left == Pruned(_script(2))


def _in_order(*paths: Loc) -> bool:
    """Whether `pruned` sorts these paths in the order given, from either order.

    From both, for a key that ties them would leave each order as it was.
    """
    backwards = list(paths)
    backwards.reverse()
    return sorted(paths, key=_sort_key) == list(paths) == sorted(backwards, key=_sort_key)


class TestSortKey:
    def test_an_index_sorts_before_a_key(self) -> None:
        assert _in_order((0,), ("a",))
        assert _in_order(("script", 9), ("script", "say"))

    def test_indexes_sort_by_value(self) -> None:
        assert _in_order((2,), (10,))

    def test_keys_sort_by_text(self) -> None:
        assert _in_order(("cast",), ("script",))

    def test_a_shorter_path_sorts_before_the_paths_under_it(self) -> None:
        assert _in_order(("cast",), ("cast", "a"))


class TestInside:
    def test_a_mapping_gives_what_it_holds_at_a_key(self) -> None:
        assert _inside({"a": None}, "a") == (None,)
        assert _inside({"a": 1}, "b") is None

    def test_a_list_gives_its_items_from_the_first_to_the_last(self) -> None:
        items = ["x", "y", "z"]
        assert [_inside(items, index) for index in range(3)] == [("x",), ("y",), ("z",)]
        assert _inside(items, 3) is None
        assert _inside(items, -1) is None
        assert _inside([], 0) is None

    def test_a_key_into_a_list_or_any_step_into_a_scalar_gives_nothing(self) -> None:
        assert _inside(["x"], "0") is None
        assert _inside("text", 0) is None
        assert _inside(5, "a") is None


class TestValueAt:
    def test_the_value_written_at_a_path(self) -> None:
        document = {"script": [{"say": {"by": "a"}}]}
        assert value_at(document, ("script", 0, "say", "by")) == ("a",)

    def test_the_empty_path_is_the_document(self) -> None:
        assert value_at({"a": 1}, ()) == ({"a": 1},)

    def test_a_null_written_is_told_from_nothing_written(self) -> None:
        assert value_at({"a": None}, ("a",)) == (None,)
        assert value_at({"a": None}, ("b",)) is None

    def test_a_path_past_what_is_there_gives_nothing(self) -> None:
        assert value_at({"a": {"b": 1}}, ("a", "b", "c")) is None
        assert value_at({"a": [1]}, ("a", 1)) is None
