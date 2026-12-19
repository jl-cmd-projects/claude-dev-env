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
)

const pythonCallLogVariable = "CDE_TEST_PYTHON_CALL_LOG"

func TestMain(m *testing.M) {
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

func TestImageExceedsCap(t *testing.T) {
	tmp := t.TempDir()
	small := filepath.Join(tmp, "small.png")
	large := filepath.Join(tmp, "large.png")
	txt := filepath.Join(tmp, "notes.md")
	writeTinyPNG(t, small, 256, 512)
	writeTinyPNG(t, large, 1440, 2560)
	_ = os.WriteFile(txt, []byte("hello"), 0o600)

	if imageExceedsCap(small) {
		t.Fatalf("256x512 must pass cap")
	}
	if !imageExceedsCap(large) {
		t.Fatalf("1440x2560 must exceed cap")
	}
	if imageExceedsCap(txt) {
		t.Fatalf("non-image file must pass")
	}
}

func TestFastPathPredicates(t *testing.T) {
	if bashCommandNeedsDispatcher("echo hello") {
		t.Fatalf("echo hello should stay on fast path")
	}
	if !bashCommandNeedsDispatcher("gh auth switch") {
		t.Fatalf("gh auth switch must trigger dispatcher")
	}
	if !bashCommandNeedsDispatcher("git show origin/main:.claude/settings.json") {
		t.Fatalf("git command must trigger dispatcher")
	}
	if !bashCommandNeedsDispatcher("claude -p test") {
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
