package bridge

import (
	"os"
	"path/filepath"
	"testing"

	"cdehooks/internal/dispatch"
)

func TestTranslateToolCall(t *testing.T) {
	name, input := TranslateToolCall(map[string]any{
		"name": "run_command",
		"args": map[string]any{"CommandLine": "echo hi", "Cwd": "/repo"},
	})
	if name != "Bash" || input["command"] != "echo hi" || input["cwd"] != "/repo" {
		t.Fatalf("unexpected run_command translation: %q %+v", name, input)
	}

	name, input = TranslateToolCall(map[string]any{
		"name": "replace_file_content",
		"args": map[string]any{"TargetFile": "/a.py", "TargetContent": "old", "ReplacementContent": "new"},
	})
	if name != "Edit" || input["file_path"] != "/a.py" || input["old_string"] != "old" || input["new_string"] != "new" {
		t.Fatalf("unexpected replace_file_content translation: %q %+v", name, input)
	}
}

func TestDispatchPreToolUseInProcessFastPath(t *testing.T) {
	t.Setenv("CLAUDE_PROJECT_DIR", "")
	claudeHome := t.TempDir()
	settings := `{"hooks":{"PreToolUse":[{"matcher":"*","hooks":[{"type":"command","command":"cde-hooks claude PreToolUse"}]}]}}`
	if err := os.WriteFile(filepath.Join(claudeHome, "settings.json"), []byte(settings), 0o600); err != nil {
		t.Fatal(err)
	}
	runner := &dispatch.Runner{
		HooksDir:  filepath.Join(claudeHome, "hooks"),
		ConfigDir: claudeHome,
		PythonExe: "nonexistent-python",
	}
	out := DispatchEvent("PreToolUse", ScopeGlobal, map[string]any{
		"conversationId": "conv-1",
		"toolCall": map[string]any{
			"name": "run_command",
			"args": map[string]any{"CommandLine": "echo hi"},
		},
	}, claudeHome, runner)
	if out["decision"] != "allow" {
		t.Fatalf("expected allow, got %+v", out)
	}
}
