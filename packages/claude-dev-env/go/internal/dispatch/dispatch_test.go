package dispatch

import (
	"encoding/binary"
	"os"
	"path/filepath"
	"testing"
)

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
