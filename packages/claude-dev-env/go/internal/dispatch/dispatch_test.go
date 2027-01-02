package dispatch

import (
	"encoding/binary"
	"encoding/json"
	"errors"
	"fmt"
	"os"
	"os/exec"
	"path/filepath"
	"strings"
	"testing"
	"time"

	"cdehooks/internal/policy"
)

const pythonCallLogVariable = "CDE_TEST_PYTHON_CALL_LOG"

func TestMain(m *testing.M) {
	if os.Getenv("CDE_TEST_ECHO_CWD_ENV") == "1" {
		wd, _ := os.Getwd()
		_, _ = fmt.Fprintf(os.Stdout, "%s|%s", wd, os.Getenv("CDE_CALLER_MARKER"))
		os.Exit(0)
	}
	if callLogPath := os.Getenv(pythonCallLogVariable); callLogPath != "" {
		os.Exit(runLoggedPython(callLogPath, os.Args[1:]))
	}
	os.Exit(m.Run())
}

func runLoggedPython(callLogPath string, pythonArguments []string) int {
	exitCode := runPython(pythonArguments)
	callLog, err := os.OpenFile(callLogPath, os.O_APPEND|os.O_CREATE|os.O_WRONLY, 0o600)
	if err != nil {
		return 1
	}
	_, _ = fmt.Fprintf(callLog, "%s exit=%d\n", strings.Join(pythonArguments, " "), exitCode)
	_ = callLog.Close()
	return exitCode
}

func runPython(pythonArguments []string) int {
	pythonPath, err := exec.LookPath("python3")
	if err != nil {
		pythonPath, err = exec.LookPath("python")
		if err != nil {
			return 1
		}
	}
	command := exec.Command(pythonPath, pythonArguments...)
	command.Env = os.Environ()
	command.Stdin = os.Stdin
	command.Stdout = os.Stdout
	command.Stderr = os.Stderr
	var exitError *exec.ExitError
	if err := command.Run(); errors.As(err, &exitError) {
		return exitError.ExitCode()
	} else if err != nil {
		return 1
	}
	return 0
}

func writeTinyPNG(t *testing.T, path string, w uint32, h uint32) {
	t.Helper()
	buf := make([]byte, 24)
	copy(buf[:8], []byte{0x89, 'P', 'N', 'G', '\r', '\n', 0x1a, '\n'})
	copy(buf[12:16], []byte("IHDR"))
	binary.BigEndian.PutUint32(buf[16:20], w)
	binary.BigEndian.PutUint32(buf[20:24], h)
	if err := os.WriteFile(path, buf, 0o600); err != nil {
		t.Fatal(err)
	}
}

func writeTinyBMP(t *testing.T, path string, w int32, h int32) {
	t.Helper()
	buf := make([]byte, 26)
	buf[0] = 'B'
	buf[1] = 'M'
	binary.LittleEndian.PutUint32(buf[18:22], uint32(w))
	binary.LittleEndian.PutUint32(buf[22:26], uint32(h))
	if err := os.WriteFile(path, buf, 0o600); err != nil {
		t.Fatal(err)
	}
}

func TestManagedReadImageUsesSharedPolicy(t *testing.T) {
	tmp := t.TempDir()
	smallPNG := filepath.Join(tmp, "small.png")
	largePNG := filepath.Join(tmp, "large.png")
	extensionlessPNG := filepath.Join(tmp, "large image with no suffix")
	disguisedPNG := filepath.Join(tmp, "disguised.bmp")
	largeBMP := filepath.Join(tmp, "large.bmp")
	txt := filepath.Join(tmp, "notes.md")
	writeTinyPNG(t, smallPNG, 256, 512)
	writeTinyPNG(t, largePNG, 1440, 2560)
	writeTinyPNG(t, extensionlessPNG, 513, 512)
	writeTinyPNG(t, disguisedPNG, 800, 600)
	writeTinyBMP(t, largeBMP, 800, 600)
	_ = os.WriteFile(txt, []byte("hello"), 0o600)

	check := func(path string) bool {
		payload, _ := json.Marshal(map[string]any{
			"tool_name":  "Read",
			"tool_input": map[string]any{"file_path": path},
		})
		return ManagedHookIsQuiet("read-image", payload)
	}
	if !check(smallPNG) {
		t.Fatalf("256x512 PNG must be quiet")
	}
	if check(largePNG) {
		t.Fatalf("1440x2560 PNG must not be quiet")
	}
	if check(extensionlessPNG) {
		t.Fatalf("extensionless 513x512 PNG must not be quiet")
	}
	if check(disguisedPNG) {
		t.Fatalf("oversized PNG disguised with .bmp extension must not be quiet")
	}
	if !check(largeBMP) {
		t.Fatalf("800x600 BMP must be quiet because Python fallback ignores BMP")
	}
	if !check(txt) {
		t.Fatalf("non-image file must be quiet")
	}
}

func TestDispatchCoversRestoredAndPreviouslyMissingEntries(t *testing.T) {
	t.Setenv("CLAUDE_PROJECT_DIR", "")
	t.Setenv("CLAUDE_TURN_REVIEW_REPOSITORIES", "")
	testBinaryPath, err := os.Executable()
	if err != nil {
		t.Fatal(err)
	}

	allScripts := []string{
		"blocking/haiku_spawn_slim_gate.py",
		"routing/agent_quota_throttle_hook.py",
		"routing/subagent_effort_route_hook.py",
		"routing/spawn_readiness_hook.py",
		"routing/spawn_oversight_hook.py",
		"routing/thread_spawn_pace_hook.py",
		"blocking/pr_lifecycle_skill_gate.py",
		"blocking/pull_request_judge.py",
		"advisory/owning_pull_request_note.py",
		"advisory/pieces_per_level_note.py",
		"blocking/merge_review_gate.py",
		"blocking/pr_babysit_model_gate.py",
		"session/artifact_template_pointer.py",
		"blocking/ask_judge.py",
		"blocking/operator_route_message_gate.py",
		"blocking/text_art_gate.py",
		"blocking/deferred_pull_request_gate.py",
		"blocking/edit_marker_gate.py",
		"blocking/handoff_packet_gate.py",
		"blocking/send_user_file_worktree_root_gate.py",
		"blocking/sent_file_question_gate.py",
		"blocking/plain_language_post_gate.py",
		"blocking/chosen_account_gate.py",
		"session/tracking_nudge.py",
		"session/child_session_logs_prompt.py",
		"session/smallest_change_note.py",
		"lifecycle/push_review_record.py",
		"blocking/final_reply_gate.py",
		"blocking/open_tasks_stop_gate.py",
		"blocking/auto_mode_refusal_stop_gate.py",
		"blocking/agent_status_refresh_stop_gate.py",
		"blocking/bash_post_call_dispatcher.py",
	}

	cases := []struct {
		event   string
		payload string
		want    []string
	}{
		{"PreToolUse", `{"tool_name":"Agent","tool_input":{}}`, []string{
			"blocking/haiku_spawn_slim_gate.py",
			"routing/agent_quota_throttle_hook.py",
			"routing/subagent_effort_route_hook.py",
			"routing/spawn_readiness_hook.py",
			"routing/spawn_oversight_hook.py",
		}},
		{"PreToolUse", `{"tool_name":"Skill","tool_input":{}}`, []string{
			"blocking/pr_babysit_model_gate.py",
			"session/artifact_template_pointer.py",
		}},
		{"PreToolUse", `{"tool_name":"mcp__hearthbot__start_thread_session","tool_input":{}}`, []string{
			"blocking/handoff_packet_gate.py",
			"blocking/haiku_spawn_slim_gate.py",
			"routing/thread_spawn_pace_hook.py",
			"routing/spawn_readiness_hook.py",
			"routing/spawn_oversight_hook.py",
		}},
		{"PreToolUse", `{"tool_name":"mcp__github__create_pull_request","tool_input":{}}`, []string{
			"blocking/pr_lifecycle_skill_gate.py",
			"blocking/pull_request_judge.py",
			"advisory/owning_pull_request_note.py",
			"advisory/pieces_per_level_note.py",
			"blocking/merge_review_gate.py",
		}},
		{"PreToolUse", `{"tool_name":"mcp__github__actions_run_trigger","tool_input":{}}`, []string{
			"routing/spawn_readiness_hook.py",
			"routing/spawn_oversight_hook.py",
			"blocking/pr_lifecycle_skill_gate.py",
			"blocking/pull_request_judge.py",
			"advisory/owning_pull_request_note.py",
		}},
		{"PreToolUse", `{"tool_name":"mcp__github__subscribe_pr_activity","tool_input":{}}`, []string{
			"blocking/pr_babysit_model_gate.py",
		}},
		{"PreToolUse", `{"tool_name":"AskUserQuestion","tool_input":{}}`, []string{
			"blocking/ask_judge.py",
			"blocking/operator_route_message_gate.py",
			"blocking/text_art_gate.py",
			"blocking/deferred_pull_request_gate.py",
		}},
		{"PreToolUse", `{"tool_name":"SendUserFile","tool_input":{}}`, []string{
			"blocking/handoff_packet_gate.py",
			"blocking/send_user_file_worktree_root_gate.py",
			"blocking/sent_file_question_gate.py",
		}},
		{"PreToolUse", `{"tool_name":"mcp__hearthbot__update_message","tool_input":{}}`, []string{
			"blocking/ask_judge.py",
			"blocking/operator_route_message_gate.py",
			"blocking/text_art_gate.py",
			"blocking/deferred_pull_request_gate.py",
			"blocking/edit_marker_gate.py",
			"blocking/handoff_packet_gate.py",
			"blocking/plain_language_post_gate.py",
		}},
		{"PreToolUse", `{"tool_name":"mcp__other__noop","tool_input":{}}`, nil},
		{"PreToolUse", `{"tool_name":"Read","tool_input":{"file_path":"/repo/app.py"}}`, nil},
		{"PreToolUse", `{"tool_name":"Read","tool_input":{"file_path":"/h/playbooks/Babysit.md"}}`, []string{
			"blocking/pr_babysit_model_gate.py",
		}},
		{"PostToolUse", `{"tool_name":"Bash","tool_input":{"command":"ls | wc -l"}}`, nil},
		{"PostToolUse", `{"tool_name":"Bash","tool_input":{"command":"touch x"}}`, []string{
			"blocking/bash_post_call_dispatcher.py",
		}},
		{"UserPromptSubmit", `{"prompt":"hello"}`, []string{
			"blocking/chosen_account_gate.py",
			"session/tracking_nudge.py",
			"session/child_session_logs_prompt.py",
			"session/smallest_change_note.py",
		}},
		{"SubagentStop", `{}`, []string{"lifecycle/push_review_record.py"}},
		{"Stop", `{}`, []string{
			"blocking/final_reply_gate.py",
			"blocking/deferred_pull_request_gate.py",
			"blocking/open_tasks_stop_gate.py",
			"blocking/auto_mode_refusal_stop_gate.py",
			"blocking/agent_status_refresh_stop_gate.py",
		}},
	}

	for _, tc := range cases {
		hooksDir := t.TempDir()
		callLogPath := filepath.Join(hooksDir, "calls.log")
		t.Setenv(pythonCallLogVariable, callLogPath)
		for _, script := range allScripts {
			stubPath := filepath.Join(hooksDir, filepath.FromSlash(script))
			if mkErr := os.MkdirAll(filepath.Dir(stubPath), 0o700); mkErr != nil {
				t.Fatal(mkErr)
			}
			if wrErr := os.WriteFile(stubPath, []byte(""), 0o600); wrErr != nil {
				t.Fatal(wrErr)
			}
		}
		runner := &Runner{HooksDir: hooksDir, ConfigDir: hooksDir, PythonExe: testBinaryPath}
		res := runner.Dispatch(tc.event, []byte(tc.payload))
		if res.ExitCode != 0 {
			t.Errorf("%s %s exited %d (stderr=%q)", tc.event, tc.payload, res.ExitCode, res.Stderr)
		}
		if len(tc.want) == 0 {
			if _, statErr := os.Stat(callLogPath); !os.IsNotExist(statErr) {
				t.Errorf("%s %s expected no hook calls, got log file", tc.event, tc.payload)
			}
			continue
		}
		loggedBytes, readErr := os.ReadFile(callLogPath)
		if readErr != nil {
			t.Fatalf("%s %s missing call log: %v", tc.event, tc.payload, readErr)
		}
		lines := strings.Split(strings.TrimSpace(strings.ReplaceAll(string(loggedBytes), `\`, "/")), "\n")
		var got []string
		for _, line := range lines {
			if !strings.HasSuffix(line, " exit=0") {
				t.Errorf("%s %s had non-zero hook call: %q", tc.event, tc.payload, line)
				continue
			}
			prefix := strings.TrimSuffix(line, " exit=0")
			rel, relErr := filepath.Rel(hooksDir, filepath.FromSlash(prefix))
			if relErr != nil {
				t.Fatalf("filepath.Rel(%q, %q): %v", hooksDir, prefix, relErr)
			}
			got = append(got, filepath.ToSlash(rel))
		}
		if strings.Join(got, "|") != strings.Join(tc.want, "|") {
			t.Errorf("%s %s got calls:\n  %v\nwant exact order:\n  %v", tc.event, tc.payload, got, tc.want)
		}
	}
}

func TestFastPathPredicates(t *testing.T) {
	if policy.NeedsPythonBashDispatcher("echo hello") {
		t.Fatalf("echo hello should stay on fast path")
	}
	if !policy.NeedsPythonBashDispatcher("gh auth switch") {
		t.Fatalf("gh auth switch must trigger dispatcher")
	}
	if !policy.NeedsPythonBashDispatcher("git push origin main") {
		t.Fatalf("git push must trigger dispatcher")
	}
	if !policy.NeedsPythonBashDispatcher("claude -p test") {
		t.Fatalf("claude -p must trigger dispatcher")
	}
	if isContextBudgetCandidate("Edit", map[string]any{"file_path": "/tmp/app.py"}, "/tmp") {
		t.Fatalf("app.py should not trigger context budget")
	}
	if !isContextBudgetCandidate("Edit", map[string]any{"file_path": "/tmp/AGENTS.md"}, "/tmp") {
		t.Fatalf("AGENTS.md must trigger context budget")
	}
	if grepGlobNeedsTranscriptGate(map[string]any{"path": "/dev/repo/src"}, "/dev/repo") {
		t.Fatalf("ordinary repo path must not trigger transcript gate")
	}
	if !grepGlobNeedsTranscriptGate(map[string]any{"path": "C:/Users/example/.claude/projects"}, "/dev/repo") {
		t.Fatalf("projects path must trigger transcript gate")
	}
}

func TestClaudeFastPathAllowZeroSpawns(t *testing.T) {
	t.Setenv("CLAUDE_PROJECT_DIR", "")
	runner := &Runner{
		HooksDir:  t.TempDir(),
		ConfigDir: t.TempDir(),
		PythonExe: "nonexistent-python-binary-for-test",
	}
	res := runner.Dispatch("PreToolUse", []byte(`{"tool_name":"Bash","tool_input":{"command":"echo hello"}}`))
	if res.ExitCode != 0 || res.Stdout != "" || res.Stderr != "" {
		t.Fatalf("expected clean fast-path allow, got %+v", res)
	}
}

func TestQuestionAfterLongBriefIsNotRefused(t *testing.T) {
	homeDir := t.TempDir()
	t.Setenv("HOME", homeDir)
	t.Setenv("USERPROFILE", homeDir)
	projectDir := filepath.Join(homeDir, "project")
	if err := os.Mkdir(projectDir, 0o700); err != nil {
		t.Fatal(err)
	}
	t.Setenv("CLAUDE_PROJECT_DIR", projectDir)
	stepNotesDir := filepath.Join(homeDir, ".claude")
	if err := os.Mkdir(stepNotesDir, 0o700); err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(filepath.Join(stepNotesDir, ".step-notes-on"), nil, 0o600); err != nil {
		t.Fatal(err)
	}
	callLogPath := filepath.Join(homeDir, "python-calls.log")
	t.Setenv(pythonCallLogVariable, callLogPath)
	testBinaryPath, err := os.Executable()
	if err != nil {
		t.Fatal(err)
	}
	hooksDir, err := filepath.Abs(filepath.Join("..", "..", "..", "hooks"))
	if err != nil {
		t.Fatal(err)
	}
	questionInput := map[string]any{"questions": []any{map[string]any{
		"question":    "Which layout should the parser use?",
		"header":      "Layout",
		"multiSelect": false,
		"options": []any{
			map[string]any{"label": "One module", "description": "The parser and writer share one file."},
			map[string]any{"label": "Two modules", "description": "The parser and writer stay apart."},
		},
	}}}
	longBrief := strings.Repeat("The release plan moves the parser and the writer into one module. ", 60)
	transcriptLines := []any{
		map[string]any{"type": "user", "message": map[string]any{"role": "user", "content": "Plan the parser layout."}},
		map[string]any{"type": "assistant", "message": map[string]any{"role": "assistant", "content": []any{
			map[string]any{"type": "text", "text": longBrief},
			map[string]any{"type": "tool_use", "id": "toolu_long_brief_question", "name": "AskUserQuestion", "input": questionInput},
		}}},
	}
	var transcript strings.Builder
	for _, eachLine := range transcriptLines {
		encoded, encodeErr := json.Marshal(eachLine)
		if encodeErr != nil {
			t.Fatal(encodeErr)
		}
		transcript.Write(encoded)
		transcript.WriteString("\n")
	}
	transcriptPath := filepath.Join(homeDir, "session.jsonl")
	if writeErr := os.WriteFile(transcriptPath, []byte(transcript.String()), 0o600); writeErr != nil {
		t.Fatal(writeErr)
	}
	payload, err := json.Marshal(map[string]any{
		"hook_event_name": "PreToolUse",
		"tool_name":       "AskUserQuestion",
		"tool_use_id":     "toolu_long_brief_question",
		"tool_input":      questionInput,
		"transcript_path": transcriptPath,
	})
	if err != nil {
		t.Fatal(err)
	}
	runner := &Runner{HooksDir: hooksDir, ConfigDir: homeDir, PythonExe: testBinaryPath}
	res := runner.Dispatch("PreToolUse", payload)
	if res.ExitCode != 0 || strings.Contains(res.Stdout, `"deny"`) || strings.Contains(res.Stdout, `"block"`) {
		t.Fatalf("expected the question to pass, got %+v", res)
	}
	callLog, err := os.ReadFile(callLogPath)
	if err != nil {
		t.Fatal(err)
	}
	for _, eachScript := range []string{"nested_project_hooks.py", "step_note_gate.py"} {
		ranCleanly := false
		for _, eachCall := range strings.Split(string(callLog), "\n") {
			if strings.Contains(eachCall, eachScript) && strings.HasSuffix(eachCall, " exit=0") {
				ranCleanly = true
			}
		}
		if !ranCleanly {
			t.Fatalf("expected the dispatcher to run %s with exit 0, ran:\n%s", eachScript, callLog)
		}
	}
}

func TestRunScriptUsesCallerCwdAndEnv(t *testing.T) {
	hooksDir := t.TempDir()
	scriptRel := "echo_env.py"
	if err := os.WriteFile(filepath.Join(hooksDir, scriptRel), []byte("# stub\n"), 0o600); err != nil {
		t.Fatal(err)
	}
	callerDir := t.TempDir()
	testBin, err := os.Executable()
	if err != nil {
		t.Fatal(err)
	}
	runner := &Runner{
		HooksDir: hooksDir,
		Cwd:      callerDir,
		Env: map[string]string{
			"CDE_TEST_ECHO_CWD_ENV": "1",
			"CDE_CALLER_MARKER":     "from-caller",
			pythonCallLogVariable:   "",
		},
	}
	res := runner.runScript(testBin, scriptRel, nil, nil)
	if res.ExitCode != 0 {
		t.Fatalf("expected exit 0, got %+v", res)
	}
	wantWd, _ := filepath.EvalSymlinks(callerDir)
	gotParts := strings.SplitN(strings.TrimSpace(res.Stdout), "|", 2)
	if len(gotParts) != 2 || gotParts[1] != "from-caller" {
		t.Fatalf("expected caller env, got %q", res.Stdout)
	}
	gotWd, _ := filepath.EvalSymlinks(gotParts[0])
	if !strings.EqualFold(gotWd, wantWd) {
		t.Fatalf("expected caller cwd %q, got %q", wantWd, gotWd)
	}
}

func TestIsAntigravityBridgePrefersRequestEnvOverProcessEnv(t *testing.T) {
	t.Setenv("ANTIGRAVITY_HOOK_BRIDGE", "1")
	claudeReq := &Runner{Env: map[string]string{"PATH": "/usr/bin"}}
	if claudeReq.isAntigravityBridge() {
		t.Fatalf("expected Claude request env without ANTIGRAVITY_HOOK_BRIDGE to stay false even when daemon env has it")
	}
	agReq := &Runner{Env: map[string]string{"PATH": "/usr/bin", "ANTIGRAVITY_HOOK_BRIDGE": "1"}}
	if !agReq.isAntigravityBridge() {
		t.Fatalf("expected Antigravity request env with ANTIGRAVITY_HOOK_BRIDGE=1 to be true")
	}
	emptyEnvReq := &Runner{}
	if !emptyEnvReq.isAntigravityBridge() {
		t.Fatalf("expected empty request env to fall back to process env")
	}
}

func writeHooks(t *testing.T, sources map[string]string) *Runner {
	t.Helper()
	pythonPath, err := exec.LookPath("python3")
	if err != nil {
		if pythonPath, err = exec.LookPath("python"); err != nil {
			t.Fatal(err)
		}
	}
	hooksDir := t.TempDir()
	for rel, source := range sources {
		path := filepath.Join(hooksDir, filepath.FromSlash(rel))
		if err := os.MkdirAll(filepath.Dir(path), 0o700); err != nil {
			t.Fatal(err)
		}
		if err := os.WriteFile(path, []byte(source), 0o600); err != nil {
			t.Fatal(err)
		}
	}
	return &Runner{HooksDir: hooksDir, ConfigDir: hooksDir, PythonExe: pythonPath}
}

const blockingStopHook = `import json; print(json.dumps({"decision": "block", "reason": "from its own process"}))`

func TestStopRunsItsScriptsInOneHost(t *testing.T) {
	t.Setenv("CLAUDE_TURN_REVIEW_REPOSITORIES", "")
	runner := writeHooks(t, map[string]string{
		"blocking/final_reply_gate.py": blockingStopHook,
		"hook_batch_host.py":           `import json, sys; print(json.dumps([{"exit": 0, "stdout": ""}, {"exit": 0, "stdout": json.dumps({"decision": "block", "reason": " ".join(sys.argv[1:3])})}]))`,
	})
	if got := runner.Dispatch("Stop", []byte(`{}`)).Stdout; !strings.Contains(got, "stop-on-deny blocking/final_reply_gate.py") {
		t.Fatalf("want the host's block, got %q", got)
	}
}

func TestStopRunsEachScriptWhenTheHostFails(t *testing.T) {
	t.Setenv("CLAUDE_TURN_REVIEW_REPOSITORIES", "")
	runner := writeHooks(t, map[string]string{
		"blocking/final_reply_gate.py": blockingStopHook,
		"hook_batch_host.py":           `raise SystemExit(1)`,
	})
	if got := runner.Dispatch("Stop", []byte(`{}`)).Stdout; !strings.Contains(got, "from its own process") {
		t.Fatalf("want the script's own block, got %q", got)
	}
}

func TestStopDoesNotWaitForTheTurnReview(t *testing.T) {
	t.Setenv("CLAUDE_TURN_REVIEW_REPOSITORIES", "acme/widgets")
	runner := writeHooks(t, map[string]string{
		"blocking/turn_review_gate.py": `import pathlib, sys, time
root = pathlib.Path(__file__).parent
payload = sys.stdin.read()
while not (root / "release").exists(): time.sleep(0.01)
(root / "partial").write_text(payload)
(root / "partial").rename(root / "reviewed")`,
	})
	runner.Dispatch("Stop", []byte(`{"session_id":"s"}`))
	reviewed := filepath.Join(runner.HooksDir, "blocking", "reviewed")
	if fileExists(reviewed) {
		t.Fatal("the review ended before the test released it")
	}
	if err := os.WriteFile(filepath.Join(runner.HooksDir, "blocking", "release"), nil, 0o600); err != nil {
		t.Fatal(err)
	}
	for deadline := time.Now().Add(10 * time.Second); !fileExists(reviewed); time.Sleep(10 * time.Millisecond) {
		if time.Now().After(deadline) {
			t.Fatal("the detached review never finished")
		}
	}
	if payload, _ := os.ReadFile(reviewed); string(payload) != `{"session_id":"s"}` {
		t.Fatalf("the review read %q", payload)
	}
}
