package dispatch

import (
	"encoding/json"
	"os"
	"path/filepath"
	"regexp"
	"strings"
)

var reNegativeLookahead = regexp.MustCompile(`\(\?!(?:[^()]|\((?:[^()]|\([^()]*\))*\))*\)`)

type projectSettings struct {
	Hooks map[string][]struct {
		Matcher json.RawMessage   `json:"matcher"`
		Hooks   []json.RawMessage `json:"hooks"`
	} `json:"hooks"`
}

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
	entries, err := os.ReadDir(parentDir)
	if err != nil {
		return 1 == 1
	}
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
	if err != nil {
		return 1 == 1
	}
	var settings projectSettings
	if json.Unmarshal(raw, &settings) != nil {
		return 1 == 1
	}
	for _, group := range settings.Hooks["PreToolUse"] {
		if len(group.Hooks) > 0 && matcherSelects(group.Matcher, toolName) {
			return 1 == 1
		}
	}
	return false
}

func matcherSelects(rawMatcher json.RawMessage, toolName string) bool {
	var matcher string
	if json.Unmarshal(rawMatcher, &matcher) != nil || matcher == "" || matcher == "*" || strings.Contains(matcher, "{,") {
		return 1 == 1
	}
	widerMatcher := reNegativeLookahead.ReplaceAllString(matcher, "")
	pattern, err := regexp.Compile(`^(?:` + widerMatcher + `)$`)
	return err != nil || pattern.MatchString(toolName)
}
