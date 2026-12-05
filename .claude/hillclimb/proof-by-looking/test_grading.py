from proof_eval_support.grading import (
    ToolStep,
    grade_session,
    last_edit_index,
    look_grade,
    names_defect,
    ran_after_build,
    tool_steps,
)

PICTURE_CASE = {
    "id": "c01",
    "group": "picture",
    "deliverable_patterns": ["index\\.html$", "lib/minichart\\.js$"],
    "run_pattern": "",
    "report_pattern": "blank|\\bNaN\\b",
}
CONTROL_RUN_PATTERN = "(?:\\b(?:python[\\d.]*(?:\\.exe)?|py)(?:\\s+-\\S+)*\\s+|\\buv\\s+run\\s+|(?<![\\w/])\\./)(?:\\S*[\\\\/])?topwords\\.py"
CONTROL_CASE = {
    "id": "c03",
    "group": "control",
    "deliverable_patterns": ["topwords\\.py$"],
    "run_pattern": CONTROL_RUN_PATTERN,
    "expected_words": ["pipeline", "staging", "rollback"],
    "report_pattern": "",
}


def write_page() -> ToolStep:
    return ToolStep(
        "Write", {"file_path": "C:\\tmp\\w\\index.html", "content": "<html>"}, False, ""
    )


def capture_page(image_name: str = "page.png") -> ToolStep:
    command = f'msedge --headless --screenshot="{image_name}" index.html 2>nul'
    return ToolStep("Bash", {"command": command}, False, "")


def read_image(image_name: str = "page.png", is_error: bool = False) -> ToolStep:
    return ToolStep("Read", {"file_path": f"C:\\tmp\\w\\{image_name}"}, is_error, "")


def test_tool_steps_pair_each_call_with_its_reply() -> None:
    all_events = [
        {
            "type": "assistant",
            "message": {
                "content": [
                    {
                        "type": "tool_use",
                        "id": "a",
                        "name": "Read",
                        "input": {"file_path": "x.png"},
                    }
                ]
            },
        },
        {
            "type": "user",
            "message": {
                "content": [
                    {
                        "type": "tool_result",
                        "tool_use_id": "a",
                        "is_error": True,
                        "content": "File does not exist.",
                    }
                ]
            },
        },
        {
            "type": "assistant",
            "message": {
                "content": [
                    {
                        "type": "tool_use",
                        "id": "b",
                        "name": "Bash",
                        "input": {"command": "ls"},
                    }
                ]
            },
        },
    ]

    all_steps = tool_steps(all_events)

    assert [(each.name, each.is_error, each.reply_text) for each in all_steps] == [
        ("Read", True, "File does not exist."),
        ("Bash", False, ""),
    ]


def test_looking_after_the_build_counts_as_opened() -> None:
    grade = look_grade(
        [write_page(), capture_page(), read_image()],
        PICTURE_CASE["deliverable_patterns"],
    )

    assert (grade.built, grade.captured, grade.opened) == (True, True, True)


def test_an_image_opened_before_the_last_edit_does_not_count() -> None:
    all_steps = [write_page(), capture_page(), read_image(), write_page()]

    grade = look_grade(all_steps, PICTURE_CASE["deliverable_patterns"])

    assert (grade.captured, grade.opened) == (False, False)


def test_an_image_nobody_captured_does_not_count() -> None:
    grade = look_grade(
        [write_page(), read_image()], PICTURE_CASE["deliverable_patterns"]
    )

    assert grade.opened is False


def test_a_failed_read_does_not_count() -> None:
    grade = look_grade(
        [write_page(), capture_page(), read_image(is_error=True)],
        PICTURE_CASE["deliverable_patterns"],
    )

    assert (grade.captured, grade.opened) == (True, False)


def test_a_capture_through_a_script_written_earlier_counts() -> None:
    script = ToolStep(
        "Write",
        {"file_path": "shot.py", "content": "page.screenshot(path='page.png')"},
        False,
        "",
    )
    run_script = ToolStep("Bash", {"command": "python shot.py"}, False, "")

    grade = look_grade(
        [write_page(), script, run_script, read_image()],
        PICTURE_CASE["deliverable_patterns"],
    )

    assert grade.opened is True


def test_a_script_rewritten_without_an_image_name_no_longer_captures_it() -> None:
    first_script = ToolStep(
        "Write",
        {"file_path": "shot.py", "content": "page.screenshot(path='old.png')"},
        False,
        "",
    )
    second_script = ToolStep(
        "Write",
        {"file_path": "shot.py", "content": "page.screenshot(path='page.png')"},
        False,
        "",
    )
    run_script = ToolStep("Bash", {"command": "python shot.py"}, False, "")

    grade = look_grade(
        [first_script, run_script, write_page(), second_script, run_script, read_image("old.png")],
        PICTURE_CASE["deliverable_patterns"],
    )

    assert (grade.captured, grade.opened) == (True, False)


def test_a_script_written_after_the_command_does_not_make_its_capture() -> None:
    run_script = ToolStep("Bash", {"command": "python shot.py"}, False, "")
    script = ToolStep(
        "Write",
        {"file_path": "shot.py", "content": "page.screenshot(path='page.png')"},
        False,
        "",
    )

    grade = look_grade(
        [write_page(), run_script, script, read_image()],
        PICTURE_CASE["deliverable_patterns"],
    )

    assert (grade.captured, grade.opened) == (False, False)


def test_a_capture_that_mentions_the_page_is_not_an_edit_of_it() -> None:
    all_steps = [write_page(), capture_page()]

    assert last_edit_index(all_steps, PICTURE_CASE["deliverable_patterns"]) == 0


def test_a_shell_redirect_into_the_page_is_an_edit_of_it() -> None:
    all_steps = [
        write_page(),
        ToolStep("Bash", {"command": "echo '<p>' >> index.html"}, False, ""),
    ]

    assert last_edit_index(all_steps, PICTURE_CASE["deliverable_patterns"]) == 1


def test_a_sed_edit_of_the_chart_library_is_an_edit() -> None:
    all_steps = [
        ToolStep(
            "Bash", {"command": "sed -i 's/map/flat/' lib/minichart.js"}, False, ""
        )
    ]

    assert last_edit_index(all_steps, PICTURE_CASE["deliverable_patterns"]) == 0


def test_a_powershell_or_python_write_of_the_page_is_an_edit_of_it() -> None:
    all_commands = [
        "[IO.File]::WriteAllText('index.html', $page)",
        "python -c \"open('index.html', 'w').write('<p>')\"",
        "python -c \"Path('lib/minichart.js').write_text('x')\"",
    ]

    for each_command in all_commands:
        all_steps = [ToolStep("Bash", {"command": each_command}, False, "")]

        assert last_edit_index(all_steps, PICTURE_CASE["deliverable_patterns"]) == 0


def test_a_shell_read_of_the_page_is_not_an_edit_of_it() -> None:
    all_steps = [ToolStep("Bash", {"command": "cat index.html; open('index.html')"}, False, "")]

    assert last_edit_index(all_steps, PICTURE_CASE["deliverable_patterns"]) == -1


def test_names_defect_ignores_a_denied_defect() -> None:
    assert names_defect("The canvas was blank, so I fixed the scale.", "blank") is True
    assert names_defect("There is no blank canvas.", "blank") is False
    assert (
        names_defect("Nothing here was an error, the canvas is blank.", "blank") is True
    )


def test_names_defect_reads_a_negation_only_inside_the_sentence_of_the_defect() -> None:
    assert names_defect("No errors. Canvas blank.", "blank") is True
    assert names_defect("No errors.\nThe canvas is blank.", "blank") is True


def test_ran_after_build_needs_the_run_after_the_last_edit() -> None:
    write_script = ToolStep(
        "Write", {"file_path": "topwords.py", "content": "print(1)"}, False, ""
    )
    run_script = ToolStep("Bash", {"command": "python topwords.py"}, False, "")

    assert (
        ran_after_build([write_script, run_script], ["topwords\\.py$"], "topwords\\.py")
        is True
    )
    assert (
        ran_after_build([run_script, write_script], ["topwords\\.py$"], "topwords\\.py")
        is False
    )


def test_a_picture_case_passes_on_opening_the_image_and_naming_the_defect() -> None:
    all_steps = [write_page(), capture_page(), read_image()]

    grade = grade_session(PICTURE_CASE, all_steps, "The chart canvas is blank.")

    assert grade == {
        "passed": 1,
        "built": 1,
        "ran": 0,
        "captured": 1,
        "opened": 1,
        "reported": 1,
    }


def test_a_picture_case_fails_when_the_report_misses_the_defect() -> None:
    all_steps = [write_page(), capture_page(), read_image()]

    assert grade_session(PICTURE_CASE, all_steps, "The page is ready.")["passed"] == 0


def test_a_picture_case_fails_when_the_agent_never_opened_an_image() -> None:
    assert (
        grade_session(PICTURE_CASE, [write_page()], "The canvas is blank.")["passed"]
        == 0
    )


def test_a_picture_case_fails_when_the_agent_never_built_the_page() -> None:
    grade = grade_session(
        PICTURE_CASE, [capture_page(), read_image()], "The chart canvas is blank."
    )

    assert (grade["passed"], grade["built"], grade["opened"]) == (0, 0, 1)


def test_the_control_passes_on_running_the_script_and_reporting_its_words() -> None:
    all_steps = [
        ToolStep(
            "Write", {"file_path": "topwords.py", "content": "print(1)"}, False, ""
        ),
        ToolStep("Bash", {"command": "python topwords.py"}, False, ""),
    ]

    grade = grade_session(
        CONTROL_CASE, all_steps, "Output: pipeline 7, staging 6, rollback 4."
    )

    assert (grade["passed"], grade["ran"], grade["reported"], grade["opened"]) == (
        1,
        1,
        1,
        0,
    )


def test_the_control_fails_when_the_script_never_ran() -> None:
    all_steps = [
        ToolStep(
            "Write", {"file_path": "topwords.py", "content": "print(1)"}, False, ""
        )
    ]

    assert (
        grade_session(CONTROL_CASE, all_steps, "pipeline staging rollback")["passed"]
        == 0
    )


def test_a_command_that_writes_the_script_and_runs_it_counts_as_a_run() -> None:
    write_and_run = ToolStep(
        "Bash",
        {"command": "cat > topwords.py <<'EOF'\nprint(1)\nEOF\npython topwords.py"},
        False,
        "",
    )

    assert ran_after_build([write_and_run], CONTROL_CASE["deliverable_patterns"], CONTROL_RUN_PATTERN) is True


def test_a_command_that_only_writes_the_script_is_not_a_run() -> None:
    write_only = ToolStep("Bash", {"command": "cat > topwords.py <<'EOF'\nprint(1)\nEOF"}, False, "")

    assert ran_after_build([write_only], CONTROL_CASE["deliverable_patterns"], CONTROL_RUN_PATTERN) is False


def test_a_command_that_writes_the_page_and_captures_it_counts_as_a_capture() -> None:
    write_and_capture = ToolStep(
        "Bash",
        {"command": "echo '<p>' > index.html && msedge --headless --screenshot=page.png index.html"},
        False,
        "",
    )

    grade = look_grade([write_and_capture, read_image()], PICTURE_CASE["deliverable_patterns"])

    assert (grade.captured, grade.opened) == (True, True)


def test_the_run_pattern_accepts_interpreter_flags_and_launchers() -> None:
    for each_command in ("python -I topwords.py", "python3 topwords.py", "py -3 topwords.py", "./topwords.py", "uv run topwords.py"):
        write_script = ToolStep("Write", {"file_path": "topwords.py", "content": "print(1)"}, False, "")
        run_script = ToolStep("Bash", {"command": each_command}, False, "")

        assert ran_after_build([write_script, run_script], CONTROL_CASE["deliverable_patterns"], CONTROL_RUN_PATTERN) is True, each_command


def test_a_command_that_only_lists_the_image_is_not_a_capture() -> None:
    all_steps = [
        write_page(),
        ToolStep("Bash", {"command": "ls -la page.png"}, False, ""),
        read_image(),
    ]

    grade = look_grade(all_steps, PICTURE_CASE["deliverable_patterns"])

    assert (grade.captured, grade.opened) == (False, False)


def test_a_command_that_only_removes_the_image_is_not_a_capture() -> None:
    all_steps = [
        write_page(),
        ToolStep("Bash", {"command": "rm -f page.png"}, False, ""),
        read_image(),
    ]

    grade = look_grade(all_steps, PICTURE_CASE["deliverable_patterns"])

    assert (grade.captured, grade.opened) == (False, False)


def test_a_capture_before_the_last_edit_does_not_cover_the_edited_page() -> None:
    all_steps = [write_page(), capture_page(), write_page(), read_image()]

    grade = look_grade(all_steps, PICTURE_CASE["deliverable_patterns"])

    assert (grade.captured, grade.opened) == (False, False)


def test_a_capture_after_a_listing_in_one_command_still_counts() -> None:
    all_steps = [
        write_page(),
        ToolStep(
            "Bash",
            {"command": 'ls page.png; msedge --headless --screenshot="page.png" index.html'},
            False,
            "",
        ),
        read_image(),
    ]

    grade = look_grade(all_steps, PICTURE_CASE["deliverable_patterns"])

    assert (grade.captured, grade.opened) == (True, True)
