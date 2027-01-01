package bridge

import (
	"encoding/json"
	"os"
	"path/filepath"
	"regexp"
	"runtime"
)

var portableMatcher = regexp.MustCompile(`^[-A-Za-z0-9_.*|()^$+?]+$`)

func TryManagedPreToolUse(claudeHome string, rawPayload []byte) (map[string]any, bool) {
	var payload map[string]any
	if json.Unmarshal(rawPayload, &payload) != nil || !managedToolCall(payload) {
		return nil, false
	}
	defaultCwd, err := os.Getwd()
	if err != nil {
		return nil, false
	}
	var firstWorkspace string
	if workspaces, ok := payload["workspacePaths"].([]any); ok {
		for _, path := range workspaces {
			if workspace, ok := path.(string); ok && workspace != "" {
				normalized := normalizeWindowsDrive(workspace)
				if _, statErr := os.Stat(filepath.Join(normalized, ".claude", "settings.json")); statErr == nil {
					return nil, false
				}
				if firstWorkspace == "" {
					firstWorkspace = normalized
				}
			}
		}
	}
	if firstWorkspace != "" {
		defaultCwd = firstWorkspace
	}
	defaultCwd = normalizeWindowsDrive(defaultCwd)
	groups, ok := readHookGroups(filepath.Join(claudeHome, "settings.json"), "PreToolUse")
	if !ok || !managedPreToolGroups(groups) || !sharesPythonTempDirectory() {
		return nil, false
	}
	sources := []settingsSource{{preToolGroups: groups}}
	return dispatchPreToolUse(payload, strOrEmpty(payload["conversationId"]), defaultCwd, sources, "", "", nil), 1 == 1
}

func sharesPythonTempDirectory() bool {
	nativeTemp := os.TempDir()
	var pythonFirstTemp string
	for _, variable := range []string{"TMPDIR", "TEMP", "TMP"} {
		if value := os.Getenv(variable); value != "" {
			pythonFirstTemp = value
			break
		}
	}
	if pythonFirstTemp == "" && runtime.GOOS != "windows" {
		pythonFirstTemp = "/tmp"
	}
	nativeInfo, nativeErr := os.Stat(nativeTemp)
	pythonInfo, pythonErr := os.Stat(pythonFirstTemp)
	if nativeErr != nil || pythonErr != nil || !os.SameFile(nativeInfo, pythonInfo) {
		return false
	}
	testFile, err := os.CreateTemp(nativeTemp, "cde-bridge-temp-")
	if err != nil {
		return false
	}
	closeErr := testFile.Close()
	removeErr := os.Remove(testFile.Name())
	return closeErr == nil && removeErr == nil
}

func managedToolCall(payload map[string]any) bool {
	if !optionalString(payload, "conversationId") || !optionalString(payload, "transcriptPath") {
		return false
	}
	tool, ok := payload["toolCall"].(map[string]any)
	if !ok {
		return false
	}
	args, ok := tool["args"].(map[string]any)
	if !ok {
		return false
	}
	switch tool["name"] {
	case "view_file":
		return optionalString(args, "AbsolutePath")
	case "run_command":
		return optionalString(args, "CommandLine") && optionalString(args, "Cwd")
	default:
		return false
	}
}

func optionalString(fields map[string]any, key string) bool {
	value, exists := fields[key]
	_, isString := value.(string)
	return !exists || isString
}

func managedPreToolGroups(groups []any) bool {
	for _, item := range groups {
		group, ok := item.(map[string]any)
		if !ok || !optionalString(group, "matcher") {
			return false
		}
		matcher := strOrEmpty(group["matcher"])
		if matcher == "" || matcher == "*" {
			continue
		}
		if !portableMatcher.MatchString(matcher) {
			return false
		}
		if _, err := regexp.Compile(matcher); err != nil {
			return false
		}
	}
	return 1 == 1
}
