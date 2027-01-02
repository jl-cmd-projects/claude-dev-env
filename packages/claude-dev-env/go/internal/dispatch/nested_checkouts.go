package dispatch

import (
	"encoding/json"
	"os"
	"path/filepath"
	"regexp"
	"strings"
)

var reNegativeLookahead = regexp.MustCompile(`\(\?!(?:[^()]|\((?:[^()]|\([^()]*\))*\))*\)`)
var reSharedSyntax = regexp.MustCompile(`^(?:[A-Za-z0-9_ .*+|^$)-]\??|\((?:\?:)?)+$`)

func (r *Runner) needsNestedToolHooks(toolName, sessionID string) bool {
	if !r.needsNestedProjectHooks() {
		return false
	}
	homeDir, err := os.UserHomeDir()
	if err != nil || sessionID == "" {
		return 1 == 1
	}
	projectDir := filepath.Clean(r.callerVariable("CLAUDE_PROJECT_DIR"))
	parentDir := projectDir
	if fileExists(filepath.Join(projectDir, ".git")) {
		parentDir = filepath.Dir(projectDir)
	}
	entries, _ := os.ReadDir(parentDir)
	stateDir := filepath.Join(homeDir, ".claude", "state", "nested-project-hooks", sessionID)
	for _, entry := range entries {
		checkout := filepath.Join(parentDir, entry.Name())
		settingsPath := filepath.Join(checkout, ".claude", "settings.json")
		if checkout == projectDir || !fileExists(filepath.Join(checkout, ".git")) || !fileExists(settingsPath) {
			continue
		}
		if !fileExists(filepath.Join(stateDir, entry.Name()+".reported")) || selectsTool(settingsPath, toolName) {
			return 1 == 1
		}
	}
	return false
}

func selectsTool(settingsPath, toolName string) bool {
	raw, err := os.ReadFile(settingsPath)
	var settings struct {
		Hooks struct{ PreToolUse []struct{ Matcher string } }
	}
	if err != nil || json.Unmarshal(raw, &settings) != nil {
		return 1 == 1
	}
	for _, group := range settings.Hooks.PreToolUse {
		matcher := reNegativeLookahead.ReplaceAllString(group.Matcher, "")
		pattern, err := regexp.Compile(`^(?:` + matcher + `)$`)
		if err != nil || strings.ContainsAny(group.Matcher, `\[`) || !reSharedSyntax.MatchString(matcher) || pattern.MatchString(toolName) {
			return 1 == 1
		}
	}
	return false
}
