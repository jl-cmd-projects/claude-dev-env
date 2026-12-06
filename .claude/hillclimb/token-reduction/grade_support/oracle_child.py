"""Import the edited production code, call it on the parent's cases, and write back plain tagged answers.

The parent starts it as ``python -I -S -B oracle_child.py``. Its working
directory is a locked clean room, it runs inside a process jail, and the
parent writes one JSON request to its stdin::

    {"cases": [{"id", "module", "function", "args", "kwargs"}, ...],
     "classes": {"ledgerflow.ingest.records.Record": ["kind", ...], ...}}

    1. read the whole request, then point descriptor 0 at the null device
    2. copy descriptor 1 to a private descriptor and point descriptor 1 at the
       null device, so a print from production code never reaches the pipe
    3. put the clean room first on sys.path and install the unittest
       harness's import guard: only standard library modules and digested
       clean-room ``.py`` sources load, each compiled from its bytes
    4. for each case, import the module, call the function and tag what it
       returns with exact builtin types only; a class the request lists is
       read field by field with ``object.__getattribute__``, in its pristine
       field order, so no submitted ``__eq__``, ``__repr__`` or ``__iter__``
       runs; ValueError becomes ``["raise", "ValueError"]``, another error
       ``["raise", "other", name]``, and anything else ``["x", reason]``
    5. write one ASCII line ``{"results": [[id, tagged], ...]}`` to the
       private descriptor and end through the saved ``os._exit``

The parent decodes and compares every answer itself. Nothing in this process
is trusted: a second line, a missing line or a wrong answer fails the grade.
"""

import importlib.util
import json
import os
import sys
from dataclasses import dataclass


def _module_at(module_name: str, *all_path_parts: str) -> object:
    module_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), *all_path_parts)
    module_spec = importlib.util.spec_from_file_location(module_name, module_path)
    loaded_module = importlib.util.module_from_spec(module_spec)
    module_spec.loader.exec_module(loaded_module)
    return loaded_module


unittest_harness = _module_at("unittest_harness", "unittest_harness.py")
oracle_constants = _module_at("oracle_constants", "config", "constants.py")


@dataclass(frozen=True)
class SavedReferences:
    """The builtins and functions the child uses, bound before any production module loads."""

    type_of: object
    is_instance: object
    get_attribute: object
    float_text: object
    import_module: object
    member_of: object
    load_request: object
    dump_channel: object
    exit_process: object
    input_error_class: object


saved = SavedReferences(
    type_of=type,
    is_instance=isinstance,
    get_attribute=object.__getattribute__,
    float_text=float.__repr__,
    import_module=__import__,
    member_of=getattr,
    load_request=json.loads,
    dump_channel=json.dumps,
    exit_process=os._exit,
    input_error_class=ValueError,
)


class NodeBudget:
    """Count the nodes one answer has tagged, so a huge or cyclic answer stops."""

    def __init__(self) -> None:
        self.node_count = 0


def _object_node(returned: object, exact_type: type, all_fields_by_class: dict, budget: NodeBudget, depth: int) -> list:
    module_name = saved.get_attribute(exact_type, "__module__")
    qualified_name = saved.get_attribute(exact_type, "__qualname__")
    if saved.type_of(module_name) is not str or saved.type_of(qualified_name) is not str:
        return [oracle_constants.UNSUPPORTED_TAG, "class name is not a str"]
    class_name = module_name + oracle_constants.CLASS_NAME_SEPARATOR + qualified_name
    all_fields = all_fields_by_class.get(class_name)
    if all_fields is None:
        return [oracle_constants.UNSUPPORTED_TAG, "unsupported type"]
    all_tagged_fields = []
    for each_field in all_fields:
        try:
            each_field_member = saved.get_attribute(returned, each_field)
        except oracle_constants.ALL_CHILD_STOPPING_ERRORS:
            return [oracle_constants.UNSUPPORTED_TAG, "field unreadable"]
        all_tagged_fields.append(_tag(each_field_member, all_fields_by_class, budget, depth + 1))
    return [oracle_constants.OBJECT_TAG, class_name, all_tagged_fields]


def _scalar_tag(exact_type: type) -> str | None:
    for each_scalar_type, each_tag_name in (
        (bool, oracle_constants.BOOL_TAG),
        (int, oracle_constants.INT_TAG),
        (str, oracle_constants.TEXT_TAG),
    ):
        if exact_type is each_scalar_type:
            return each_tag_name
    return None


def _container_node(returned: object, exact_type: type, all_fields_by_class: dict, budget: NodeBudget, depth: int) -> list:
    if exact_type is dict:
        return [
            oracle_constants.MAPPING_TAG,
            [
                [_tag(each_key, all_fields_by_class, budget, depth + 1), _tag(each_member, all_fields_by_class, budget, depth + 1)]
                for each_key, each_member in dict.items(returned)
            ],
        ]
    tag_name = oracle_constants.LIST_TAG if exact_type is list else oracle_constants.TUPLE_TAG
    return [tag_name, [_tag(each_member, all_fields_by_class, budget, depth + 1) for each_member in returned]]


def _tag(returned: object, all_fields_by_class: dict, budget: NodeBudget, depth: int) -> list:
    budget.node_count += 1
    if budget.node_count > oracle_constants.CHILD_MAXIMUM_NODES or depth > oracle_constants.CHILD_MAXIMUM_DEPTH:
        return [oracle_constants.UNSUPPORTED_TAG, "too large"]
    if returned is None:
        return [oracle_constants.NONE_TAG]
    exact_type = saved.type_of(returned)
    scalar_tag = _scalar_tag(exact_type)
    if scalar_tag is not None:
        return [scalar_tag, returned]
    if exact_type is float:
        return [oracle_constants.FLOAT_TAG, saved.float_text(returned)]
    if exact_type is list or exact_type is tuple or exact_type is dict:
        return _container_node(returned, exact_type, all_fields_by_class, budget, depth)
    return _object_node(returned, exact_type, all_fields_by_class, budget, depth)


def _untag(all_tagged_parts: list) -> object:
    tag_name = all_tagged_parts[0]
    if tag_name == oracle_constants.NONE_TAG:
        return None
    if tag_name in (oracle_constants.BOOL_TAG, oracle_constants.INT_TAG, oracle_constants.TEXT_TAG):
        return all_tagged_parts[1]
    if tag_name == oracle_constants.LIST_TAG:
        return [_untag(each_member) for each_member in all_tagged_parts[1]]
    if tag_name == oracle_constants.TUPLE_TAG:
        return tuple(_untag(each_member) for each_member in all_tagged_parts[1])
    raise saved.input_error_class(f"argument tag {tag_name!r} is not allowed")


def _case_answer(case: dict, all_fields_by_class: dict) -> list:
    try:
        module = saved.import_module(case["module"], fromlist=oracle_constants.ALL_IMPORT_FROM_NAMES)
        function = saved.member_of(module, case["function"])
        all_arguments = [_untag(each_argument) for each_argument in case["args"]]
        keyword_by_name = {each_name: _untag(each_argument) for each_name, each_argument in case["kwargs"]}
        returned = function(*all_arguments, **keyword_by_name)
    except oracle_constants.ALL_CHILD_STOPPING_ERRORS as error:
        if saved.is_instance(error, saved.input_error_class):
            return [oracle_constants.RAISE_TAG, oracle_constants.INPUT_ERROR_NAME]
        error_name = saved.get_attribute(saved.type_of(error), "__name__")
        return [oracle_constants.RAISE_TAG, oracle_constants.OTHER_ERROR_NAME, error_name]
    try:
        return _tag(returned, all_fields_by_class, NodeBudget(), 0)
    except oracle_constants.ALL_CHILD_STOPPING_ERRORS:
        return [oracle_constants.UNSUPPORTED_TAG, "tagging raised"]


def main() -> int:
    """Answer every case of the request on the private descriptor.

    Returns:
        0 once the line is written; the parent ignores the exit code and judges the line alone.
    """
    request = saved.load_request(sys.stdin.buffer.read().decode(oracle_constants.ORACLE_REQUEST_ENCODING))
    unittest_harness._point_at_null(unittest_harness.STANDARD_INPUT_DESCRIPTOR, os.O_RDONLY)
    channel_descriptor = unittest_harness._private_result_descriptor()
    clean_room = os.getcwd()
    if clean_room not in sys.path:
        sys.path.insert(0, clean_room)
    unittest_harness._install_import_guard(clean_room)
    all_fields_by_class = request[oracle_constants.ORACLE_CLASSES_KEY]
    all_answers = [
        [each_case["id"], _case_answer(each_case, all_fields_by_class)]
        for each_case in request[oracle_constants.ORACLE_CASES_KEY]
    ]
    channel_text = saved.dump_channel({oracle_constants.ORACLE_RESULTS_KEY: all_answers}, ensure_ascii=True, allow_nan=False)
    unittest_harness._write_result(
        channel_descriptor, channel_text.encode(oracle_constants.ORACLE_CHANNEL_ENCODING) + oracle_constants.CHANNEL_LINE_END
    )
    return oracle_constants.CHILD_SUCCESS_EXIT_CODE


if __name__ == "__main__":
    try:
        child_exit_code = main()
    except oracle_constants.ALL_CHILD_STOPPING_ERRORS:
        child_exit_code = oracle_constants.CHILD_FAILURE_EXIT_CODE
    saved.exit_process(child_exit_code)
