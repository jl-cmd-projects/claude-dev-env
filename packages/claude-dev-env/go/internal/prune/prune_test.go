package prune

import (
	"os"
	"path/filepath"
	"testing"
)

func TestPrunePermissionsMap(t *testing.T) {
	existingWT := filepath.Join(t.TempDir(), ".claude", "worktrees", "alive-wt")
	if err := os.MkdirAll(existingWT, 0o755); err != nil {
		t.Fatal(err)
	}
	missingWT := filepath.Join(t.TempDir(), ".claude", "worktrees", "gone-wt")

	settings := map[string]any{
		"permissions": map[string]any{
			"allow": []any{
				"Edit(**/.claude/worktrees/**)",
				"Edit(" + filepath.ToSlash(existingWT) + "/**)",
				"Edit(" + filepath.ToSlash(missingWT) + "/**)",
				"Bash(git status)",
			},
			"deny": []any{
				"Edit(**/.claude/worktrees/**/.claude/hooks/**)",
				"Edit(" + filepath.ToSlash(missingWT) + "/.claude/hooks/**)",
			},
			"additionalDirectories": []any{
				filepath.ToSlash(missingWT),
				filepath.ToSlash(existingWT),
			},
		},
	}

	report := PrunePermissionsMap(settings)
	if report.AllowRemoved != 2 || report.DenyRemoved != 1 || report.AdditionalDirectoriesRemoved != 1 {
		t.Fatalf("unexpected prune report: %+v", report)
	}
	perms := settings["permissions"].(map[string]any)
	if len(perms["allow"].([]any)) != 2 {
		t.Fatalf("allow kept count = %d, want 2", len(perms["allow"].([]any)))
	}
	if len(perms["deny"].([]any)) != 1 {
		t.Fatalf("deny kept count = %d, want 1", len(perms["deny"].([]any)))
	}
	if len(perms["additionalDirectories"].([]any)) != 1 {
		t.Fatalf("additionalDirectories kept count = %d, want 1", len(perms["additionalDirectories"].([]any)))
	}
}
